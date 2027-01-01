"""Bedrock provider contracts without paid model calls."""

import asyncio
import json
import threading

import pytest

from services.glassbox.providers.bedrock import BedrockEmbeddingProvider, BedrockLLMProvider
from services.glassbox.providers.factory import get_embedding_provider, get_llm_provider
from services.glassbox.providers.fake import FakeEmbeddingProvider, FakeLLMProvider


class Body:
    def __init__(self, value):
        self.value = value

    def read(self):
        return json.dumps(self.value).encode()


class StubClient:
    def __init__(self):
        self.embedding_requests = []
        self.generation_requests = []

    def invoke_model(self, **kwargs):
        self.embedding_requests.append(kwargs)
        text = json.loads(kwargs["body"])["inputText"]
        return {"body": Body({"embedding": [float(len(text))] * 512})}

    def converse_stream(self, **kwargs):
        self.generation_requests.append(kwargs)
        return {
            "stream": iter(
                [
                    {"messageStart": {"role": "assistant"}},
                    {"contentBlockDelta": {"delta": {"text": "Hello"}}},
                    {"contentBlockDelta": {"delta": {"text": " world"}}},
                    {"metadata": {"usage": {"inputTokens": 5, "outputTokens": 2}}},
                ]
            )
        }


@pytest.mark.asyncio
async def test_titan_v2_requests_512_normalized_dimensions_and_preserves_order():
    client = StubClient()
    provider = BedrockEmbeddingProvider(client=client, model_id="amazon.titan-embed-text-v2:0")

    assert await provider.embed([]) == []
    assert [vector[0] for vector in await provider.embed(["a", "alphabet"])] == [1.0, 8.0]
    assert len(client.embedding_requests) == 2
    for request in client.embedding_requests:
        assert request["modelId"] == "amazon.titan-embed-text-v2:0"
        assert json.loads(request["body"]) == {
            "inputText": json.loads(request["body"])["inputText"],
            "dimensions": 512,
            "normalize": True,
        }


@pytest.mark.asyncio
async def test_titan_rejects_malformed_vector():
    class BadClient(StubClient):
        def invoke_model(self, **kwargs):
            return {"body": Body({"embedding": [0.1]})}

    with pytest.raises(ValueError, match="512"):
        await BedrockEmbeddingProvider(client=BadClient()).embed(["question"])


@pytest.mark.asyncio
async def test_haiku_streams_deltas_with_bounded_tokens_and_grounding_instruction():
    client = StubClient()
    provider = BedrockLLMProvider(
        client=client, model_id="us.anthropic.claude-haiku-4-5-20251001-v1:0"
    )

    assert [part async for part in provider.generate("Source [1]: text", max_tokens=50)] == [
        "Hello",
        " world",
    ]
    request = client.generation_requests[0]
    assert request["modelId"] == provider.model_id
    assert request["inferenceConfig"]["maxTokens"] == 50
    # Prompt v17: deterministic decoding (was 0.2).
    assert request["inferenceConfig"]["temperature"] == 0.0
    assert request["messages"] == [{"role": "user", "content": [{"text": "Source [1]: text"}]}]
    assert "bracketed citation markers" in request["system"][0]["text"].lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("model_id", ["us.moonshotai.kimi-k3.1", "us.anthropic.claude-haiku-5-5"])
async def test_a_model_without_a_temperature_setting_is_not_sent_one(model_id):
    client = StubClient()
    provider = BedrockLLMProvider(client=client, model_id=model_id)
    parts = [part async for part in provider.generate("q", max_tokens=50, temperature=0.7)]
    assert parts == ["Hello", " world"]
    assert client.generation_requests[0]["inferenceConfig"] == {"maxTokens": 50}


@pytest.mark.asyncio
async def test_generate_uses_system_override_when_given():
    client = StubClient()
    provider = BedrockLLMProvider(client=client)
    parts = [part async for part in provider.generate("q", max_tokens=60, system="Rewrite only.")]
    assert parts == ["Hello", " world"]
    assert client.generation_requests[0]["system"] == [{"text": "Rewrite only."}]


@pytest.mark.asyncio
async def test_generate_rejects_more_than_600_output_tokens():
    with pytest.raises(ValueError, match="600"):
        await anext(BedrockLLMProvider(client=StubClient()).generate("prompt", max_tokens=601))


@pytest.mark.asyncio
async def test_generate_accepts_the_answer_cap_the_api_passes():
    # The API's answer cap and the provider guard must not drift apart again: a cap
    # above the guard passes the fake-provider run and fails every live answer.
    from services.glassbox.api.ask import _ANSWER_MAX_TOKENS

    assert _ANSWER_MAX_TOKENS == 600
    client = StubClient()
    provider = BedrockLLMProvider(client=client)
    parts = [part async for part in provider.generate("q", max_tokens=_ANSWER_MAX_TOKENS)]
    assert parts == ["Hello", " world"]
    assert client.generation_requests[0]["inferenceConfig"]["maxTokens"] == 600


def test_provider_factory_defaults_to_fake_and_rejects_unknown_mode(monkeypatch):
    monkeypatch.delenv("GLASSBOX_PROVIDER", raising=False)
    assert isinstance(get_embedding_provider(), FakeEmbeddingProvider)
    assert isinstance(get_llm_provider(), FakeLLMProvider)
    monkeypatch.setenv("GLASSBOX_PROVIDER", "invalid")
    with pytest.raises(ValueError, match="GLASSBOX_PROVIDER"):
        get_embedding_provider()


def test_provider_factory_selects_bedrock(monkeypatch):
    monkeypatch.setenv("GLASSBOX_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0")
    monkeypatch.setenv("BEDROCK_LLM_MODEL_ID", "us.amazon.nova-lite-v1:0")
    assert isinstance(get_embedding_provider(), BedrockEmbeddingProvider)
    assert isinstance(get_llm_provider(), BedrockLLMProvider)


def test_llm_model_default_is_nova_lite_like_production(monkeypatch):
    # Owner decision 2026-10-05: stay on Nova Lite, skip Haiku; the code default
    # matches k8s/base/configmap-app.yaml.
    monkeypatch.setenv("GLASSBOX_PROVIDER", "bedrock")
    monkeypatch.delenv("BEDROCK_LLM_MODEL_ID", raising=False)
    assert get_llm_provider().model_id == "us.amazon.nova-lite-v1:0"


class ClosableStream:
    def __init__(self, events):
        self.events = iter(events)
        self.closed = threading.Event()

    def __iter__(self):
        return self

    def __next__(self):
        return next(self.events)

    def close(self):
        self.closed.set()


class SlowOpeningClient(StubClient):
    """converse_stream blocks (like a cold call waiting for headers) until released."""

    def __init__(self):
        super().__init__()
        self.release = threading.Event()
        self.stream = ClosableStream([{"contentBlockDelta": {"delta": {"text": "late"}}}])

    def converse_stream(self, **kwargs):
        self.generation_requests.append(kwargs)
        assert self.release.wait(5)
        return {"stream": self.stream}


@pytest.mark.asyncio
async def test_stream_that_arrives_after_cancellation_is_closed():
    """DESIGN-002 §6.2: a Stop during a cold call must not leave generation running."""
    client = SlowOpeningClient()
    generator = BedrockLLMProvider(client=client).generate("q", max_tokens=50)
    task = asyncio.create_task(anext(generator))
    await asyncio.sleep(0.05)
    assert client.generation_requests, "the call is in flight"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not client.stream.closed.is_set()
    client.release.set()  # The response headers arrive only now.
    await asyncio.to_thread(client.stream.closed.wait, 2)
    assert client.stream.closed.is_set()


@pytest.mark.asyncio
async def test_stream_is_closed_when_the_consumer_stops_early():
    client = SlowOpeningClient()
    client.release.set()
    generator = BedrockLLMProvider(client=client).generate("q", max_tokens=50)
    assert await anext(generator) == "late"
    await generator.aclose()
    assert client.stream.closed.is_set()


@pytest.mark.asyncio
async def test_generate_reports_measured_usage_from_stream_metadata():
    provider = BedrockLLMProvider(client=StubClient())
    usage = {}
    parts = [part async for part in provider.generate("q", max_tokens=50, usage=usage)]
    assert parts == ["Hello", " world"]
    assert usage == {"inputTokens": 5, "outputTokens": 2}
    assert provider.reports_usage


class ScriptedStreamClient:
    """converse_stream returns the given text deltas, then the given stop reason."""

    def __init__(self, deltas, stop_reason):
        self.deltas = deltas
        self.stop_reason = stop_reason

    def converse_stream(self, **kwargs):
        events = [{"messageStart": {"role": "assistant"}}]
        events += [{"contentBlockDelta": {"delta": {"text": d}}} for d in self.deltas]
        events.append({"messageStop": {"stopReason": self.stop_reason}})
        return {"stream": iter(events)}


async def _collect(provider):
    parts = []
    async for part in provider.generate("q", max_tokens=50):
        parts.append(part)
    return parts


@pytest.mark.asyncio
async def test_content_filter_stop_raises_typed_error_and_hides_the_notice():
    from services.glassbox.providers.base import ContentFilteredError

    client = ScriptedStreamClient(
        [" - The generated text has ", "been blocked by our content filters."],
        "content_filtered",
    )
    shown = []
    with pytest.raises(ContentFilteredError):
        async for part in BedrockLLMProvider(client=client).generate("q", max_tokens=50):
            shown.append(part)
    assert shown == []


@pytest.mark.asyncio
async def test_answer_starting_like_the_notice_is_released_in_full():
    client = ScriptedStreamClient(["The ", "gateway ", "is Traefik."], "end_turn")
    assert "".join(await _collect(BedrockLLMProvider(client=client))) == "The gateway is Traefik."
    short = ScriptedStreamClient(["The"], "end_turn")
    assert await _collect(BedrockLLMProvider(client=short)) == ["The"]


@pytest.mark.asyncio
async def test_other_stop_reasons_still_raise_runtime_error():
    from services.glassbox.providers.base import ContentFilteredError

    client = ScriptedStreamClient(["Hi"], "guardrail_intervened")
    with pytest.raises(RuntimeError) as caught:
        await _collect(BedrockLLMProvider(client=client))
    assert not isinstance(caught.value, ContentFilteredError)
