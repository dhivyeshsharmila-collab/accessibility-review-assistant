"""AI provider interface (modular) + offline mock + OpenAI-compatible HTTP provider.

Add a new provider by subclassing ``AIProvider`` and returning it from ``get_provider``.
The rest of the app only sees ``generate(system_prompt, user_message) -> str``.

Settings are read from environment variables (never hardcoded):
    AI_PROVIDER          none | mock | openai_compatible        (default: none)
    AI_API_KEY           secret key for the provider            (never stored in the repo)
    AI_BASE_URL          e.g. https://api.openai.com/v1 or a local server such as http://localhost:11434/v1
    AI_MODEL             model name understood by the provider
    AI_TIMEOUT_SECONDS   request timeout (default 20)
    AI_TEMPERATURE       default 0.0
    AI_MAX_TOKENS        default 2000
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import socket
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from .security import read_env

BEGIN_RE = re.compile(r"<<<BEGIN_UNTRUSTED_HTML id=([0-9a-f]+)>>>\n")


class AIProviderError(Exception):
    code = "AI_PROVIDER_ERROR"


class AIProviderTimeout(AIProviderError):
    code = "AI_TIMEOUT"


class AIProviderNotConfigured(AIProviderError):
    code = "AI_NOT_CONFIGURED"


@dataclass(frozen=True)
class ProviderSettings:
    provider: str = "none"
    base_url: Optional[str] = None
    model: Optional[str] = None
    timeout_seconds: float = 20.0
    temperature: float = 0.0
    max_tokens: int = 2000

    @staticmethod
    def from_env(provider_override: Optional[str] = None) -> "ProviderSettings":
        def num(name, default, cast):
            try:
                return cast(read_env(name, str(default)))
            except (TypeError, ValueError):
                return default

        return ProviderSettings(
            provider=(provider_override or read_env("AI_PROVIDER", "none") or "none").lower(),
            base_url=read_env("AI_BASE_URL"),
            model=read_env("AI_MODEL"),
            timeout_seconds=num("AI_TIMEOUT_SECONDS", 20.0, float),
            temperature=num("AI_TEMPERATURE", 0.0, float),
            max_tokens=num("AI_MAX_TOKENS", 2000, int),
        )


class AIProvider(ABC):
    name = "abstract"
    mode = "ai_assisted"  # value reported in AccessibilityReport.analysis_mode

    @abstractmethod
    def generate(self, system_prompt: str, user_message: str, timeout: float) -> str:
        """Return the raw text of the model's answer. May raise AIProviderError."""


class MockAIProvider(AIProvider):
    """Offline stand-in for a model. It reads the delimited HTML and answers in the
    contract format using the deterministic engine. Lets the full AI pipeline
    (prompt -> JSON -> validation -> merge) be demonstrated without any API key."""

    name = "mock"
    mode = "local_mock_ai"

    def generate(self, system_prompt: str, user_message: str, timeout: float) -> str:
        from .fallback_engine import compute_score, run_engine
        from .html_parser import parse_html

        m = BEGIN_RE.search(user_message)
        if not m:
            raise AIProviderError("mock provider could not find the delimited HTML")
        end_marker = f"\n<<<END_UNTRUSTED_HTML id={m.group(1)}>>>"
        end = user_message.rfind(end_marker)
        if end == -1:
            raise AIProviderError("mock provider could not find the end marker")
        html = user_message[m.end():end]
        res = run_engine(parse_html(html))
        payload = {
            "status": "success",
            "overall_score": compute_score(res.issues),
            "summary": f"Mock review found {len(res.issues)} possible accessibility finding(s).",
            "issues": [i.model_dump() for i in res.issues],
            "recommendations": sorted({i.recommendation for i in res.issues})[:10],
            "uncertainties": res.uncertainties[:10],
            "limitations": ["Mock provider: results come from the local rule engine, not a language model."],
        }
        return json.dumps(payload)


class OpenAICompatibleProvider(AIProvider):
    """Calls any server that implements POST {base_url}/chat/completions (OpenAI-style)."""

    name = "openai_compatible"
    mode = "ai_assisted"

    def __init__(self, settings: ProviderSettings):
        self.settings = settings

    def generate(self, system_prompt: str, user_message: str, timeout: float) -> str:
        api_key = read_env("AI_API_KEY")
        s = self.settings
        if not s.base_url or not s.model:
            raise AIProviderNotConfigured("AI_BASE_URL and AI_MODEL are required")
        if not s.base_url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise AIProviderNotConfigured("base URL must be https (or localhost for local models)")
        body = json.dumps({
            "model": s.model,
            "temperature": s.temperature,
            "max_tokens": s.max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(s.base_url.rstrip("/") + "/chat/completions", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked above)
                data = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
            return data["choices"][0]["message"]["content"]
        except (socket.timeout, TimeoutError):
            raise AIProviderTimeout("request timed out")
        except urllib.error.URLError as exc:
            if isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)):
                raise AIProviderTimeout("request timed out")
            raise AIProviderError("network error")
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise AIProviderError("unexpected response shape")


def get_provider(settings: Optional[ProviderSettings] = None) -> Optional[AIProvider]:
    """Return a provider or None (None = deterministic engine only)."""
    settings = settings or ProviderSettings.from_env()
    if settings.provider in ("none", "", "local", "rules"):
        return None
    if settings.provider == "mock":
        return MockAIProvider()
    if settings.provider in ("openai_compatible", "openai"):
        return OpenAICompatibleProvider(settings)
    raise AIProviderNotConfigured(f"unknown provider {settings.provider!r}")


def call_with_deadline(provider: AIProvider, system_prompt: str, user_message: str, timeout: float) -> str:
    """Hard wall-clock deadline around any provider (protects against hung SDKs)."""
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(provider.generate, system_prompt, user_message, timeout)
    try:
        return future.result(timeout=timeout + 1.0)
    except concurrent.futures.TimeoutError:
        raise AIProviderTimeout("deadline exceeded")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
