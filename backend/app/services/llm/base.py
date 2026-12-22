from __future__ import annotations

import abc
import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal

Tier = Literal["light", "standard", "heavy"]
Role = Literal["system", "user", "assistant"]


@dataclass
class Message:
    role: Role
    content: str


@dataclass
class LLMRequest:
    messages: list[Message]
    tier: Tier = "standard"
    temperature: float = 0.4
    max_tokens: int = 2048
    json_mode: bool = False
    task: str = "generic"
    prefer_paid: bool = False  # try paid providers first (when allowed), e.g. for long batch jobs


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: Usage = field(default_factory=Usage)
    latency_ms: int = 0
    cost_usd: float = 0.0
    retry_after: int | None = None

    def json(self) -> dict | list:
        return parse_json_loose(self.text)


class LLMError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class ProviderRateLimit(LLMError):
    def __init__(self, seconds: int):
        super().__init__("Provider request limit reached", retryable=True)
        self.retry_after = seconds


class StreamResult:
    """Collects usage/metadata while a provider stream is consumed."""

    def __init__(self, provider: str, model: str):
        self.provider = provider
        self.model = model
        self.usage = Usage()
        self.text_parts: list[str] = []

    @property
    def text(self) -> str:
        return "".join(self.text_parts)


class LLMProvider(abc.ABC):
    name: str
    is_local: bool = False

    @abc.abstractmethod
    def configured(self) -> bool: ...

    @abc.abstractmethod
    def model_for(self, tier: Tier) -> str | None: ...

    @abc.abstractmethod
    async def complete(self, req: LLMRequest, model: str) -> LLMResponse: ...

    @abc.abstractmethod
    def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]: ...

    async def health(self) -> bool:
        return self.configured()


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json_loose(text: str) -> dict | list:
    """Parse JSON emitted by an LLM, tolerating markdown fences and leading prose."""
    candidates = [text.strip()]
    m = _FENCE.search(text)
    if m:
        candidates.insert(0, m.group(1).strip())
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start, end = text.find(open_ch), text.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("Model did not return valid JSON", retryable=True)
