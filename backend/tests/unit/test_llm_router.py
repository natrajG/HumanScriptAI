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


@pytest.mark.parametrize(("status", "headers", "seconds"), [
    (200, {"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "24h0m0s"}, 86400),
    (200, {"x-ratelimit-remaining-requests": "1", "x-ratelimit-reset-requests": "24h0m0s"}, None),
    (429, {"retry-after": "2.5"}, 3),
    (429, {"retry-after": "unknown", "x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "1m2s"}, 62),
    (429, {}, 60),
])
async def test_review_quota_headers_survive_editorial_gateway(status, headers, seconds):
    import httpx
    import respx

    from app.services.llm.base import ProviderRateLimit
    from app.services.llm.providers import OpenAICompatibleProvider
    from app.services.llm.router import editorial_call

    provider = OpenAICompatibleProvider("groq", "https://example.org", "test", {"standard": "review"})
    with respx.mock() as mock:
        mock.post("https://example.org/chat/completions").mock(return_value=httpx.Response(
            status, headers=headers, json={"choices": [{"message": {"content": "{}"}}]}))
        if status == 429:
            with pytest.raises(ProviderRateLimit) as exc:
                await editorial_call(provider, req(), "review")
            assert exc.value.retry_after == seconds
        else:
            assert (await editorial_call(provider, req(), "review")).retry_after == seconds


async def test_rate_limit_retries_same_writer_before_fallback(monkeypatch):
    import asyncio

    writer, reviewer = Paid(), Groq()
    router = ModelRouter({"openai": writer, "groq": reviewer})
    original = writer.complete
    attempts = []

    async def limited(request, model):
        attempts.append(model)
        if len(attempts) == 1:
            raise LLMError("HTTP 429", retryable=True)
        return await original(request, model)

    delays = []

    async def wait(seconds):
        delays.append(seconds)

    monkeypatch.setattr(settings, "llm_max_retries", 1)
    monkeypatch.setattr(writer, "complete", limited)
    monkeypatch.setattr(asyncio, "sleep", wait)
    response = await router.complete(req(task="paper_rewrite"), allow_paid=True)
    assert response.provider == "openai" and not reviewer.calls
    assert delays == [1] and attempts == [response.model, response.model]


async def test_rewrites_only_use_openai_then_groq(monkeypatch):
    monkeypatch.setattr(settings, "llm_routing_policy", "local_first")
    local, openai, groq = FakeProvider(), Paid(), Groq()
    router = ModelRouter({"ollama": local, "groq": groq, "openai": openai, "compat": Paid()})
    request = req(task="paper_rewrite")
    assert (await router.complete(request, allow_paid=True)).provider == "openai"
    assert not groq.calls

    async def unavailable(*args):
        raise LLMError("Unavailable", retryable=False)

    monkeypatch.setattr(openai, "complete", unavailable)
    assert (await router.complete(request, allow_paid=True)).provider == "groq"
    monkeypatch.setattr(groq, "complete", unavailable)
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


async def test_editorial_budget_and_timeout(monkeypatch):
    import asyncio

    async def slow(*args):
        await asyncio.sleep(2)

    monkeypatch.setattr(settings, "llm_max_tokens", 321)
    monkeypatch.setattr(settings, "llm_language_model", "configured-editor")
    monkeypatch.setattr(settings, "llm_timeout", 0.01)
    monkeypatch.setattr(settings, "llm_max_retries", 0)
    writer, fallback = Paid(), Groq()
    router = ModelRouter({"openai": writer, "groq": fallback})
    assert (await router.complete(req(task="paper_rewrite"), allow_paid=True)).model == "configured-editor"
    assert writer.calls[-1].max_tokens == 321
    monkeypatch.setattr(writer, "complete", slow)
    assert (await router.complete(req(task="paper_rewrite"), allow_paid=True)).provider == "groq"
    with pytest.raises(LLMError):
        await router.complete(req(task="rewrite_analysis"), allow_paid=False)


def test_custom_endpoint_requires_its_own_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "https://example.invalid/v1")
    monkeypatch.setattr(settings, "llm_model", "example")
    monkeypatch.setattr(settings, "openai_api_key", "test-only")
    with pytest.raises(ValueError, match="Incomplete editorial"):
        ModelRouter()
    monkeypatch.setattr(settings, "llm_api_key", "editorial-test-only")
    router = ModelRouter()
    assert router.editorial_provider("openai").model_for("standard") == "example"
    assert router.providers["openai"].model_for("standard") != "example"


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
