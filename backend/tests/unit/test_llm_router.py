import pytest

from app.core.config import settings
from app.services.llm.base import LLMError, LLMRequest, Message
from app.services.llm.router import ModelRouter, estimate_cost
from tests.conftest import FakeProvider


class Paid(FakeProvider):
    name = "openai"
    is_local = False


class Groq(Paid):
    name = "groq"


async def test_rewrites_only_use_groq_then_openai(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_first")
    local, openai, groq = FakeProvider(), Paid(), Groq()
    router = ModelRouter({"ollama": local, "groq": groq, "openai": openai, "compat": Paid()})
    request = req(task="paper_rewrite")
    assert (await router.complete(request, allow_paid=True)).provider == "groq"
    assert not openai.calls

    async def unavailable(*args):
        raise LLMError("Unavailable", retryable=False)

    monkeypatch.setattr(groq, "complete", unavailable)
    assert (await router.complete(request, allow_paid=True)).provider == "openai"
    monkeypatch.setattr(openai, "complete", unavailable)
    with pytest.raises(LLMError):
        await router.complete(request, allow_paid=True)
    with pytest.raises(LLMError):
        await router.complete(request, allow_paid=False)
    monkeypatch.setattr(settings, "llm_routing_policy", "local_only")
    with pytest.raises(LLMError):
        await router.complete(request, allow_paid=True)
    assert not local.calls and not router.providers["compat"].calls


class Failing(FakeProvider):
    async def complete(self, req, model):
        raise LLMError("down", retryable=False)


def req(**kw):
    return LLMRequest(messages=[Message("user", "hi")], **kw)


async def test_local_first_and_paid_never_used_without_consent(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_first")
    monkeypatch.setattr(settings, "llm_allow_paid_fallback", True)
    local, paid = FakeProvider(), Paid()
    r = ModelRouter(providers={"ollama": local, "openai": paid})
    assert (await r.complete(req())).provider == "ollama"
    assert [c.provider.name for c in r.candidates("heavy", allow_paid=False)] == ["ollama"]


async def test_fallback_to_paid_only_when_allowed(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_first")
    monkeypatch.setattr(settings, "llm_allow_paid_fallback", True)
    r = ModelRouter(providers={"ollama": Failing(), "openai": Paid()})
    assert (await r.complete(req(), allow_paid=True)).provider == "openai"
    with pytest.raises(LLMError):
        await r.complete(req(), allow_paid=False)


async def test_prefer_paid_only_reorders_when_paid_allowed(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_first")
    monkeypatch.setattr(settings, "llm_allow_paid_fallback", True)
    r = ModelRouter(providers={"ollama": FakeProvider(), "openai": Paid()})
    assert (await r.complete(req(prefer_paid=True), allow_paid=True)).provider == "openai"
    assert (await r.complete(req(prefer_paid=True), allow_paid=False)).provider == "ollama"


async def test_local_only_policy_blocks_paid(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_only")
    r = ModelRouter(providers={"ollama": Failing(), "openai": Paid()})
    with pytest.raises(LLMError):
        await r.complete(req(), allow_paid=True)


def test_local_models_cost_nothing():
    assert estimate_cost(FakeProvider(), "qwen2.5:7b", 10_000, 10_000) == 0


async def test_streaming_collects_usage():
    r = ModelRouter(providers={"ollama": FakeProvider()})
    holder = []
    text = "".join([t async for t in r.stream(req(), result_holder=holder)])
    assert text and holder[0].usage.completion_tokens == 50
