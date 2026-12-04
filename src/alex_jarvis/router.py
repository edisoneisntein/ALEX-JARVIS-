"""Enrutador de modelos desacoplado, offline por defecto y serializado."""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol
from urllib.parse import urlsplit

from .contracts import DataClassification

SENSITIVE_REMOTE = {
    DataClassification.CONFIDENTIAL,
    DataClassification.SECRET,
    DataClassification.LOCAL_ONLY,
}


class RouterStatus(str, Enum):
    ACTIVE = "active"
    OFFLINE = "offline"
    UNAVAILABLE = "unavailable"
    BLOCKED = "blocked"
    ERROR = "error"


class ProviderUnavailable(RuntimeError):
    pass


class ProviderError(RuntimeError):
    pass


class PrivacyBlock(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ModelRequest:
    prompt: str
    data_classification: DataClassification = DataClassification.LOCAL_ONLY
    max_tokens: int = 512
    temperature: float = 0.1

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or not self.prompt.strip() or len(self.prompt) > 100_000:
            raise ValueError("prompt vacío o demasiado largo.")
        if isinstance(self.max_tokens, bool) or not 1 <= self.max_tokens <= 4096:
            raise ValueError("max_tokens debe estar entre 1 y 4096.")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 1:
            raise ValueError("temperature debe estar entre 0 y 1.")


@dataclass(frozen=True, slots=True)
class ProviderResult:
    text: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ModelResponse:
    status: RouterStatus
    provider: str
    destination: str
    model: str | None = None
    text: str | None = None
    message: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return self.status == RouterStatus.ACTIVE and self.text is not None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "active": self.active,
            "provider": self.provider,
            "destination": self.destination,
            "model": self.model,
            "text": self.text,
            "message": self.message,
            "metrics": self.metrics,
        }


class ModelProvider(Protocol):
    provider_id: str
    destination: str
    model: str

    def is_available(self) -> bool: ...

    def generate(self, request: ModelRequest) -> ProviderResult: ...


def _json_request(url: str, payload: dict[str, Any], timeout: float, headers: dict[str, str] | None = None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _loopback(url: str) -> bool:
    return urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}


class OllamaProvider:
    def __init__(
        self,
        model: str,
        *,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 120,
    ) -> None:
        if not model or len(model) > 200:
            raise ValueError("Modelo local no válido.")
        parsed = urlsplit(base_url)
        if parsed.scheme != "http" or not _loopback(base_url):
            raise ValueError("Ollama solo permite HTTP loopback en V1.")
        self.model = model
        self.provider_id = "ollama"
        self.destination = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        try:
            with urllib.request.urlopen(self.destination + "/api/tags", timeout=0.35) as response:
                return response.status == 200
        except (OSError, urllib.error.URLError):
            return False

    def generate(self, request: ModelRequest) -> ProviderResult:
        started = time.monotonic()
        ttft_ms: int | None = None
        fragments: list[str] = []
        final: dict[str, Any] = {}
        try:
            response = _json_request(
                self.destination + "/api/generate",
                {
                    "model": self.model,
                    "prompt": request.prompt,
                    "stream": True,
                    "options": {
                        "num_predict": request.max_tokens,
                        "temperature": request.temperature,
                    },
                },
                self.timeout_seconds,
            )
            with response:
                for raw_line in response:
                    chunk = json.loads(raw_line)
                    fragment = chunk.get("response", "")
                    if fragment:
                        if ttft_ms is None:
                            ttft_ms = int((time.monotonic() - started) * 1000)
                        fragments.append(fragment)
                    if chunk.get("done"):
                        final = chunk
        except urllib.error.HTTPError as error:
            raise ProviderError(f"Ollama devolvió HTTP {error.code}.") from error
        except (OSError, ValueError, json.JSONDecodeError) as error:
            raise ProviderUnavailable("Ollama no está disponible o devolvió un protocolo inválido.") from error

        total_ms = int((time.monotonic() - started) * 1000)
        eval_count = final.get("eval_count")
        eval_duration = final.get("eval_duration")
        tokens_per_second = None
        if isinstance(eval_count, int) and isinstance(eval_duration, (int, float)) and eval_duration > 0:
            tokens_per_second = eval_count / (eval_duration / 1_000_000_000)
        return ProviderResult(
            "".join(fragments),
            {
                "total_ms": total_ms,
                "ttft_ms": ttft_ms,
                "tokens": eval_count if isinstance(eval_count, int) else None,
                "tokens_per_second": tokens_per_second,
                "tokens_per_second_basis": "ollama_eval_duration" if tokens_per_second is not None else None,
            },
        )


@dataclass(frozen=True, slots=True)
class RemoteConsent:
    granted: bool
    destination: str
    allowed_classifications: frozenset[DataClassification] = frozenset({DataClassification.PUBLIC})

    def allows(self, classification: DataClassification) -> bool:
        return (
            self.granted
            and classification in self.allowed_classifications
            and classification not in SENSITIVE_REMOTE
        )


class OpenAICompatibleProvider:
    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        api_key_env: str,
        consent: RemoteConsent,
        allow_insecure_loopback: bool = False,
        timeout_seconds: float = 120,
    ) -> None:
        if not model or not api_key_env:
            raise ValueError("Modelo y nombre de variable de clave son obligatorios.")
        parsed = urlsplit(base_url)
        if parsed.scheme == "http" and not (allow_insecure_loopback and _loopback(base_url)):
            raise ValueError("El proveedor remoto exige HTTPS, salvo loopback de pruebas.")
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Esquema de proveedor remoto no válido.")
        self.model = model
        self.provider_id = "openai-compatible"
        self.destination = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.consent = consent
        self.timeout_seconds = timeout_seconds
        if consent.destination.rstrip("/") != self.destination:
            raise ValueError("El consentimiento debe coincidir con el destino exacto.")

    def assert_allowed(self, request: ModelRequest) -> None:
        if request.data_classification in SENSITIVE_REMOTE:
            raise PrivacyBlock("La clasificación de esta tarea prohíbe salida remota.")
        if not self.consent.allows(request.data_classification):
            raise PrivacyBlock("No existe consentimiento para este destino y clasificación.")

    def is_available(self) -> bool:
        return bool(os.environ.get(self.api_key_env))

    def generate(self, request: ModelRequest) -> ProviderResult:
        self.assert_allowed(request)
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise ProviderUnavailable("La variable de clave remota no está configurada.")
        started = time.monotonic()
        try:
            response = _json_request(
                self.destination + "/v1/chat/completions",
                {
                    "model": self.model,
                    "messages": [{"role": "user", "content": request.prompt}],
                    "max_tokens": request.max_tokens,
                    "temperature": request.temperature,
                    "stream": False,
                },
                self.timeout_seconds,
                {"Authorization": f"Bearer {api_key}"},
            )
            with response:
                payload = json.load(response)
            text = payload["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise ValueError("Contenido remoto no textual.")
        except urllib.error.HTTPError as error:
            raise ProviderError(f"Proveedor remoto devolvió HTTP {error.code}.") from error
        except (OSError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise ProviderError("Respuesta remota inválida o no disponible.") from error

        total_ms = int((time.monotonic() - started) * 1000)
        usage = payload.get("usage", {})
        tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
        tokens_per_second = tokens / (total_ms / 1000) if isinstance(tokens, int) and total_ms > 0 else None
        return ProviderResult(
            text,
            {
                "total_ms": total_ms,
                "ttft_ms": None,
                "tokens": tokens,
                "tokens_per_second": tokens_per_second,
                "tokens_per_second_basis": "total_response_time" if tokens_per_second is not None else None,
            },
        )


class ModelRouter:
    """Un único proveedor y una única inferencia activa a la vez."""

    def __init__(self, provider: ModelProvider | None = None) -> None:
        self.provider = provider
        self._lock = threading.Lock()

    @classmethod
    def offline(cls) -> ModelRouter:
        return cls()

    def route(self, request: ModelRequest) -> ModelResponse:
        if self.provider is None:
            return ModelResponse(
                RouterStatus.OFFLINE,
                "offline",
                "local",
                message="Síntesis por IA no activa; las funciones locales siguen disponibles.",
            )
        provider = self.provider
        with self._lock:
            try:
                if isinstance(provider, OpenAICompatibleProvider):
                    provider.assert_allowed(request)
            except PrivacyBlock as error:
                return ModelResponse(
                    RouterStatus.BLOCKED,
                    provider.provider_id,
                    provider.destination,
                    provider.model,
                    message=str(error),
                )
            if not provider.is_available():
                return ModelResponse(
                    RouterStatus.UNAVAILABLE,
                    provider.provider_id,
                    provider.destination,
                    provider.model,
                    message="Modelo no disponible; síntesis por IA no activa.",
                )
            try:
                result = provider.generate(request)
            except PrivacyBlock as error:
                return ModelResponse(
                    RouterStatus.BLOCKED,
                    provider.provider_id,
                    provider.destination,
                    provider.model,
                    message=str(error),
                )
            except ProviderUnavailable as error:
                return ModelResponse(
                    RouterStatus.UNAVAILABLE,
                    provider.provider_id,
                    provider.destination,
                    provider.model,
                    message=str(error),
                )
            except (ProviderError, OSError, ValueError) as error:
                return ModelResponse(
                    RouterStatus.ERROR,
                    provider.provider_id,
                    provider.destination,
                    provider.model,
                    message=str(error),
                )
            return ModelResponse(
                RouterStatus.ACTIVE,
                provider.provider_id,
                provider.destination,
                provider.model,
                text=result.text,
                metrics=result.metrics,
            )
