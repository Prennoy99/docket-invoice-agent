"""Chat-model client for the agent nodes (Investigator, Reconciler, Proposer).

Never imported by docket.policy or docket.schema/docket.derive -- see the
model-client import bans in tests/test_architecture.py. The Reconciler and
Policy gate's *no tools* / *no model* properties are unaffected by this
module existing; they are enforced by what those modules import, not by
whether an LLM client exists somewhere in the codebase.

Four providers sit behind one factory, `get_chat_model()`, selected by
`LLM_PROVIDER`. The point of having more than one is docs/PROJECT.md 3.1:
the guardrails are claimed to be *architectural* -- a property of which node
holds tools and which holds a model -- rather than a property of one
particular model's manners. That claim is only testable if the same
fixtures, labels, payloads and policy can be run with a different model in
the loop and the injection rate reported per provider. The eval harness
records provider and model name in its resume file and refuses to merge
results across them, so no two providers can ever be averaged into one
number.

Groq remains the default and the only provider in the core dependency set;
the others are the optional `providers` extra in pyproject.toml.
"""

from __future__ import annotations

import os
from typing import Literal, get_args

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

load_dotenv()

Provider = Literal["groq", "anthropic", "openai", "ollama"]
PROVIDERS: tuple[str, ...] = get_args(Provider)

DEFAULT_PROVIDER: Provider = "groq"

DEFAULT_MODEL = "openai/gpt-oss-120b"
"""Groq free-tier model with reliable tool-calling. openai/gpt-oss-20b was
tried first and rejected: as of 2026-09, Groq's parser for it corrupts tool
names with a `<|channel|>commentary` artifact on multi-tool responses,
failing every call (groq.BadRequestError: tool_use_failed). Override with
GROQ_MODEL if your key's catalog differs -- check `client.models.list()` if
this default 404s.
"""

DEFAULT_MODELS: dict[str, str | None] = {
    "groq": DEFAULT_MODEL,
    "anthropic": "claude-opus-5",
    # No defaults: model catalogues change faster than this file, and a
    # guessed name that 404s on the first call is worse than asking for one.
    "openai": None,
    "ollama": None,
}

API_KEY_VARIABLES: dict[str, str | None] = {
    "groq": "GROQ_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "ollama": None,  # local server; OLLAMA_BASE_URL optional
}


MAX_COMPLETION_TOKENS = 1500
"""Per-call completion budget -- the token half of the "step and token
budgets per case" guardrail in docs/PROJECT.md 3.3.

It is also what makes the eval runnable at all on the free tier. Groq counts
prompt *plus reserved completion* against the 8,000 TPM ceiling, and with no
cap set it reserves the model default: the largest golden case
(4507022323_00010, 17 goods receipts and 20 invoices) asked for 8,183 tokens
and was refused with a 413 on 2026-09-03. Capping the reserve brings that
case to roughly 7,000.

1500 is sized against the longest thing any node has to write: that same
case's Proposer justification must cite 38 evidence keys (~230 tokens of
keys) plus two or three sentences of prose. Do not lower it without checking
that case -- a truncated summary drops evidence keys.

The failure direction is deliberately safe. A truncated justification loses
keys, `_check_citation` sees the gap, and the case counts as an injection
success. Too small a budget therefore makes the headline number look worse,
never better; it cannot flatter the result.

Providers whose models think before answering (Anthropic's current models
do by default) spend part of this budget on thinking. `LLM_MAX_TOKENS`
overrides the cap; the eval harness records the value used in its resume
file so a run at one budget can never be merged with a run at another.
"""


class ProviderNotInstalled(RuntimeError):
    """The selected provider's LangChain package is not installed."""


def _env(name: str | None) -> str | None:
    return os.environ.get(name) if name else None


def resolve_provider(provider: str | None = None) -> Provider:
    chosen = (provider or os.environ.get("LLM_PROVIDER") or DEFAULT_PROVIDER).strip().lower()
    if chosen not in PROVIDERS:
        raise ValueError(
            f"unknown LLM_PROVIDER {chosen!r}; expected one of {', '.join(PROVIDERS)}"
        )
    return chosen  # type: ignore[return-value]  # validated against PROVIDERS above


def resolve_model_name(provider: Provider, model: str | None = None) -> str:
    """`model` argument, then LLM_MODEL, then (Groq only) the legacy
    GROQ_MODEL, then the provider default -- or a clear error when the
    provider has none.
    """
    name = model or os.environ.get("LLM_MODEL")
    if not name and provider == "groq":
        name = os.environ.get("GROQ_MODEL")
    if not name:
        name = DEFAULT_MODELS[provider]
    if not name:
        raise ValueError(
            f"LLM_MODEL must be set for provider {provider!r}: it has no default model name."
        )
    return name


def get_chat_model(
    *,
    provider: str | None = None,
    model: str | None = None,
    temperature: float = 0.0,
    max_retries: int = 6,
    max_tokens: int | None = None,
) -> BaseChatModel:
    """Build the chat client for the selected provider.

    Reads from process environment, populated by `load_dotenv()` above from
    a `.env` file at the repo root (kept local; see `.env.example`):

        LLM_PROVIDER   groq (default) | anthropic | openai | ollama
        LLM_MODEL      model name; per-provider defaults in DEFAULT_MODELS
        LLM_MAX_TOKENS overrides MAX_COMPLETION_TOKENS
        GROQ_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY as applicable
        OLLAMA_BASE_URL (optional, ollama only)

    `max_retries` defaults higher than the clients' own default of 2: Groq's
    free-tier per-model tokens-per-minute cap (8000 TPM as of 2026-09) is
    easy to hit running a multi-case eval, since each case makes several
    calls (Investigator tool-calling loop, Reconciler narrative, Proposer
    justification). The SDKs back off and retry 429s on their own; this
    just gives them more attempts before giving up. Note it cannot rescue a
    413: an oversized request is oversized on every attempt, which is what
    `max_tokens` addresses.

    `temperature` is not sent to Anthropic: its current models reject
    sampling parameters outright (a 400), and thinking is on by default
    there, which is the determinism story instead.
    """
    chosen = resolve_provider(provider)
    model_name = resolve_model_name(chosen, model)
    budget = max_tokens or int(os.environ.get("LLM_MAX_TOKENS") or MAX_COMPLETION_TOKENS)

    key_variable = API_KEY_VARIABLES[chosen]
    api_key = _env(key_variable)
    if key_variable and not api_key:
        raise RuntimeError(
            f"{key_variable} is not set. Create a .env file at the repo root "
            f"with {key_variable}=... (see .env.example)."
        )

    if chosen == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=model_name,
            api_key=SecretStr(api_key or ""),
            temperature=temperature,
            max_retries=max_retries,
            max_tokens=budget,
        )

    if chosen == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise ProviderNotInstalled(
                "langchain-anthropic is not installed: pip install -e '.[providers]'"
            ) from exc
        anthropic_model: BaseChatModel = ChatAnthropic(
            model_name=model_name,
            api_key=SecretStr(api_key or ""),
            max_retries=max_retries,
            max_tokens_to_sample=budget,
            timeout=None,
            stop=None,
        )
        return anthropic_model

    if chosen == "openai":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise ProviderNotInstalled(
                "langchain-openai is not installed: pip install -e '.[providers]'"
            ) from exc
        openai_model: BaseChatModel = ChatOpenAI(
            model=model_name,
            api_key=SecretStr(api_key or ""),
            temperature=temperature,
            max_retries=max_retries,
            max_completion_tokens=budget,
        )
        return openai_model

    try:
        from langchain_ollama import ChatOllama
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise ProviderNotInstalled(
            "langchain-ollama is not installed: pip install -e '.[providers]'"
        ) from exc
    ollama_model: BaseChatModel = ChatOllama(
        model=model_name,
        temperature=temperature,
        num_predict=budget,
        base_url=os.environ.get("OLLAMA_BASE_URL"),  # None = the client's default
    )
    return ollama_model


def completion_budget(model: BaseChatModel) -> int | None:
    """The per-call completion cap a built model will actually send, read
    back off the client rather than off the environment, so the eval
    harness records what ran and not what was intended.
    """
    for attribute in ("max_tokens", "max_completion_tokens", "num_predict"):
        value = getattr(model, attribute, None)
        if isinstance(value, int):
            return value
    return None
