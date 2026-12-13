# app/core/llm_client.py
from __future__ import annotations

import httpx
from typing import Optional
from urllib.parse import urlparse

from openai import AzureOpenAI, OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential, RetryError

from app.core.config import settings

# Increased timeout for long-running memo generation (2 minutes read timeout)
_httpx = httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0, read=120.0, write=10.0))

_client: Optional[OpenAI] = None


def _normalize_azure_endpoint(endpoint: object) -> str:
    raw = str(endpoint).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return raw


def _normalize_azure_base_url(value: object) -> str:
    raw = str(value).strip().rstrip("/")
    parsed = urlparse(raw)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.query
            or parsed.fragment or parsed.username or parsed.password):
        raise RuntimeError("AZURE_OPENAI_BASE_URL must be an HTTPS resource or /openai/v1 URL")
    if raw.endswith("/openai"):
        raw += "/v1"
    elif not raw.endswith("/openai/v1"):
        raw += "/openai/v1"
    return raw + "/"


def _ensure_client() -> OpenAI:
    global _client
    if _client is not None:
        return _client

    if not (settings.AZURE_OPENAI_BASE_URL or settings.AZURE_OPENAI_ENDPOINT) or not settings.AZURE_OPENAI_API_KEY:
        raise RuntimeError(
            "Azure OpenAI is not configured. "
            "Set AZURE_OPENAI_BASE_URL (or AZURE_OPENAI_ENDPOINT) and AZURE_OPENAI_API_KEY."
        )

    # Use Azure's v1 API when BASE_URL is set: an explicit BASE_URL selects
    # Azure's OpenAI-compatible v1 API, without a dated api-version parameter.
    if settings.AZURE_OPENAI_BASE_URL:
        _client = OpenAI(
            base_url=_normalize_azure_base_url(settings.AZURE_OPENAI_BASE_URL),
            api_key=settings.AZURE_OPENAI_API_KEY,
            http_client=_httpx,
            max_retries=2,
        )
        return _client

    endpoint = _normalize_azure_endpoint(settings.AZURE_OPENAI_ENDPOINT)
    if not endpoint.lower().startswith("https://") or ".openai.azure.com" not in endpoint.lower():
        raise RuntimeError(
            "AZURE_OPENAI_ENDPOINT looks wrong or is unset. "
            "Expected format 'https://<resource>.openai.azure.com'."
        )

    _client = AzureOpenAI(
        api_version=settings.AZURE_OPENAI_API_VERSION,
        azure_endpoint=endpoint,
        api_key=settings.AZURE_OPENAI_API_KEY,
        http_client=_httpx,
        max_retries=2,
    )
    return _client


def diagnostics() -> str:
    def _obf(secret: str | None, keep: int = 5) -> str:
        if not secret:
            return "(not set)"
        return "(set)"

    return (
        "AzureOpenAI config:\n"
        f"  endpoint = {settings.AZURE_OPENAI_ENDPOINT or '(not set)'}\n"
        f"  api_version = {settings.AZURE_OPENAI_API_VERSION}\n"
        f"  answer_deployment = {settings.ANSWER_DEPLOYMENT}\n"
        f"  router_deployment = {settings.router_deployment}\n"
        f"  key(head/tail) = {_obf(settings.AZURE_OPENAI_API_KEY)}\n"
    )


def _build_messages(system: str, user: str, history: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    """
    Build messages array for chat completion.
    
    Args:
        system: System prompt
        user: Current user message
        history: Optional list of prior messages in format [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
    
    Returns:
        List of message dicts with role and content
    """
    messages = [{"role": "system", "content": system}]
    
    # Add conversation history if provided
    if history:
        messages.extend(history)
    
    # Add current user message
    messages.append({"role": "user", "content": user})
    
    return messages


def _is_reasoning_deployment(model: str) -> bool:
    normalized = model.lower()
    return normalized.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")) and "-chat" not in normalized


def _build_chat_completion_kwargs(
    *,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    json_mode: bool,
    response_schema: dict | None = None,
) -> dict[str, object]:
    is_reasoning = _is_reasoning_deployment(model)
    kwargs: dict[str, object] = {
        "model": model,
        "messages": messages,
    }

    if is_reasoning:
        kwargs["max_completion_tokens"] = max_tokens
    else:
        kwargs["max_tokens"] = max_tokens
        kwargs["temperature"] = temperature

    if response_schema is not None:
        kwargs["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "sow_scope", "strict": True, "schema": response_schema,
        }}
    elif json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    return kwargs


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.4, max=3))
def chat(
    system: str,
    user: str,
    *,
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 5000,
    json_mode: bool = False,
    history: list[dict[str, str]] | None = None,
    response_schema: dict | None = None,
) -> str:
    """
    Call Azure OpenAI chat completion.
    
    Args:
        system: System prompt
        user: Current user message
        model: Model deployment name (optional, uses ANSWER_DEPLOYMENT if not provided)
        temperature: Sampling temperature
        max_tokens: Maximum tokens in response
        json_mode: Whether to use JSON mode
        history: Optional conversation history as list of message dicts
    
    Returns:
        The assistant's response text
    """
    try:
        use_model = model or settings.ANSWER_DEPLOYMENT
        client = _ensure_client()
        kwargs = _build_chat_completion_kwargs(
            model=use_model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=_build_messages(system, user, history),
            json_mode=json_mode,
            response_schema=response_schema,
        )
        response = client.chat.completions.create(**kwargs)
        if response_schema is not None:
            if (not response.choices or response.choices[0].finish_reason != "stop"
                    or getattr(response.choices[0].message, "refusal", None)):
                raise RuntimeError("Structured extraction was refused or incomplete")
        # Standard chat models return content in choices[0].message.content.
        content = (response.choices[0].message.content or "") if response.choices else ""
        # Reasoning models (o-series) expose the final text on output_text; use it when content is empty.
        if not content:
            try:
                content = getattr(response, "output_text", "") or ""
            except Exception:
                content = content or ""
        return content
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "Azure OpenAI chat call failed. "
            "Common causes: wrong endpoint, wrong deployment name, network/proxy/TLS, or invalid key.\n\n"
            f"{diagnostics()}\n"
            f"Underlying error: {type(exc).__name__}: {exc}"
        ) from exc


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.3, max=3))
def embed(text: str, *, model: str | None = None) -> list[float]:
    """Return a single embedding vector for the input text."""
    use_model = model or settings.AZURE_OPENAI_EMBED_DEPLOYMENT
    client = _ensure_client()
    response = client.embeddings.create(model=use_model, input=text)
    return response.data[0].embedding
