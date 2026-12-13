# app/core/config.py
from __future__ import annotations

import os
from typing import List, Optional

from pydantic import AliasChoices, AnyHttpUrl, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Optional custom .env loader
try:
    from app.core.env import load_environment
    load_environment()
except Exception:
    # fallback: rely on default dotenv search
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ---- CORS / Frontend -----------------------------------------------------
    BACKEND_ALLOWED_ORIGINS: str = os.getenv(
        "BACKEND_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173",
    )

    # ---- Azure OpenAI (Router) ----------------------------------------------
    # Made optional to allow non-LLM features (SOW generation, health checks, etc.) to work without Azure OpenAI
    AZURE_OPENAI_ENDPOINT: Optional[AnyHttpUrl] = None
    AZURE_OPENAI_BASE_URL: Optional[AnyHttpUrl] = None  # optional Azure /openai/v1 route
    AZURE_OPENAI_API_KEY: Optional[str] = None
    AZURE_OPENAI_API_VERSION: str = "2024-12-01-preview"
    # Optional: Images (DALL·E 3) deployment name for Azure OpenAI Images API
    AZURE_OPENAI_IMAGE_DEPLOYMENT: Optional[str] = None

    # Deployment **names** in your Azure OpenAI resource (not model names)
    ANSWER_DEPLOYMENT: str = Field(
        default="gpt-5-chat",
        validation_alias=AliasChoices("ANSWER_DEPLOYMENT", "AZURE_OPENAI_DEPLOYMENT"),
    )
    SOW_SCOPE_MODE: str = "deterministic"  # Word generation always uses deterministic headings
    SOW_SCOPE_DEPLOYMENT: Optional[str] = None  # defaults to ANSWER_DEPLOYMENT
    ROUTER_DEPLOYMENT: Optional[str] = None  # falls back to ANSWER_DEPLOYMENT
    AZURE_OPENAI_EMBED_DEPLOYMENT: str = "text-embedding-3-large"

    # ---- Azure Cognitive Search (used by search_agent) ----------------------
    AZ_SEARCH_ENDPOINT: AnyHttpUrl | None = None
    AZ_SEARCH_API_KEY: Optional[str] = None
    AZ_SEARCH_INDEX: Optional[str] = "your-search-index"
    AZ_SEARCH_SEMANTIC_CONFIG: Optional[str] = None

    # ---- Voice Live (Realtime) — AI Foundry resource ------------------------
    AZURE_VOICELIVE_API_KEY: Optional[str] = None
    AZURE_VOICELIVE_ENDPOINT: AnyHttpUrl | None = None
    VOICELIVE_MODEL: Optional[str] = None
    VOICELIVE_VOICE: Optional[str] = None

    # ---- Speech (Avatar) — Speech resource ----------------------------------
    SPEECH_KEY: Optional[str] = None
    SPEECH_REGION: Optional[str] = None

    # ---- Avatar defaults -----------------------------------------------------
    AZURE_AVATAR_ID: Optional[str] = None
    AZURE_AVATAR_VOICE: Optional[str] = None
    AZURE_AVATAR_STYLE: Optional[str] = None

    # ---- Chat Mode Configuration ---------------------------------------------
    # instant: Fast responses (search enabled, no gatekeeper) - 3-6 seconds
    # thinking: Full pipeline (search + gatekeeper) with progressive streaming - 7-13 seconds
    CHAT_MODE: str = Field(default="instant", description="Chat mode: 'instant' or 'thinking'")

    # ---- Web Search & Research API Keys --------------------------------------
    FIRECRAWL_API_KEY: Optional[str] = None
    GOOGLE_API_KEY: Optional[str] = None
    GOOGLE_SEARCH_ENGINE_ID: Optional[str] = None
    BING_SEARCH_API_KEY: Optional[str] = None
    SERPAPI_API_KEY: Optional[str] = None
    HUGGINGFACE_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None

    # -------- convenience properties / validators ----------------------------

    @field_validator("ANSWER_DEPLOYMENT", "SOW_SCOPE_DEPLOYMENT", "ROUTER_DEPLOYMENT", mode="before")
    @classmethod
    def _normalize_deployment(cls, value):
        return value.strip().removeprefix("azure/") if isinstance(value, str) else value

    @property
    def allowed_origins_list(self) -> List[str]:
        raw = self.BACKEND_ALLOWED_ORIGINS or "*"
        origins = [item.strip() for item in raw.split(",") if item.strip()]
        return origins or ["*"]

    @property
    def router_deployment(self) -> str:
        return self.ROUTER_DEPLOYMENT or self.ANSWER_DEPLOYMENT

    @property
    def is_instant_mode(self) -> bool:
        """Instant mode: search enabled, no gatekeeper (3-6s response)"""
        return self.CHAT_MODE.lower() == "instant"

    @property
    def is_thinking_mode(self) -> bool:
        """Thinking mode: search + gatekeeper with progressive streaming (7-13s response)"""
        return self.CHAT_MODE.lower() == "thinking"

    @property
    def enable_gatekeeper(self) -> bool:
        """Gatekeeper runs only in thinking mode"""
        return self.is_thinking_mode

    @property
    def enable_search(self) -> bool:
        """Search always enabled (connected to your database)"""
        return True

    @field_validator("AZURE_OPENAI_ENDPOINT", mode="before")
    @classmethod
    def _strip_trailing_slash(cls, v: str):
        if isinstance(v, str):
            return v.rstrip("/")
        return v

    @field_validator("AZ_SEARCH_ENDPOINT", mode="before")
    @classmethod
    def _handle_empty_search_url(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return v.rstrip("/")
        return v

    @field_validator("AZURE_VOICELIVE_ENDPOINT", mode="before")
    @classmethod
    def _handle_empty_voicelive_url(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return v.rstrip("/")
        return v


settings = Settings()
