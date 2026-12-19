"""Runtime API-surface checks for the pinned provider SDKs.

These tests never contact OpenAI or Stripe. They verify that the exact SDK
versions installed by CI expose every API method used by NEXA adapters.
"""
from __future__ import annotations

import asyncio
import json
from functools import partial

import anthropic
import httpx2
import pytest
from openai import AsyncOpenAI
import stripe

from app.billing.stripe_provider import StripeBillingProvider
from app.config.settings import Settings
from app.image_generation.openai_provider import OpenAIImageGenerationProvider
from app.models.chat import ChatMessage, ChatRole
from app.models.errors import ModelError
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.openai_provider import OpenAIProvider
from app.vision.openai_provider import OpenAIVisionProvider


async def test_anthropic_adapter_offline(monkeypatch):
    """Run the pinned client's request encoding, JSON and SSE parsers offline."""
    message = {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "test-model",
        "content": [], "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 2, "output_tokens": 0},
    }

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/messages"
        assert body["system"] == "Brief"
        assert body["model"] == "test-model"
        if body["messages"] == [{"role": "user", "content": "reject"}]:
            return httpx2.Response(400, json={"type": "error", "error": {
                "type": "invalid_request_error", "message": "invalid input",
            }})
        assert body["messages"] == [{"role": "user", "content": "hello"}]
        if not body.get("stream"):
            return httpx2.Response(200, json={**message, "content": [{"type": "text", "text": "OK"}]})
        events = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "OK"}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
             "usage": {"output_tokens": 1}},
            {"type": "message_stop"},
        ]
        data = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=data)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as http:
        monkeypatch.setattr(anthropic, "AsyncAnthropic", partial(
            anthropic.AsyncAnthropic, http_client=http, base_url="https://test.invalid",
        ))
        provider = AnthropicProvider(api_key="offline-test", model="test-model")
        system = ChatMessage(role=ChatRole.SYSTEM, content="Brief")
        turns = [system, ChatMessage(role=ChatRole.USER, content="hello")]
        assert await provider.generate(turns) == "OK"
        assert [text async for text in provider.stream(turns)] == ["OK"]
        with pytest.raises(ModelError, match="invalid input"):
            await provider.generate([system, ChatMessage(role=ChatRole.USER, content="reject")])


def test_openai_sdk_exposes_all_methods_used_by_nexa() -> None:
    client = AsyncOpenAI(api_key="sk-test-not-a-real-key")
    try:
        assert callable(client.chat.completions.create)
        assert callable(client.images.generate)
        assert callable(client.images.edit)
        assert callable(client.models.list)
    finally:
        asyncio.run(client.close())


def test_nexa_openai_adapters_construct_with_pinned_sdk() -> None:
    text = OpenAIProvider(api_key="sk-test-not-a-real-key")
    vision = OpenAIVisionProvider(api_key="sk-test-not-a-real-key")
    image = OpenAIImageGenerationProvider(api_key="sk-test-not-a-real-key")
    assert text.model_name
    assert vision._model
    assert image._model
    asyncio.run(text._client.close())
    asyncio.run(vision._client.close())
    asyncio.run(image._client.close())


def test_stripe_sdk_exposes_all_methods_used_by_nexa() -> None:
    provider = StripeBillingProvider(
        Settings(
            _env_file=None,
            STRIPE_SECRET_KEY="sk_test_not_a_real_key",
            STRIPE_WEBHOOK_SECRET="whsec_test_not_a_real_secret",
        )
    )
    sdk = provider._client()
    assert callable(sdk.Customer.create)
    assert callable(sdk.checkout.Session.create)
    assert callable(sdk.billing_portal.Session.create)
    assert callable(sdk.Subscription.modify)
    assert callable(sdk.Subscription.cancel)
    assert callable(sdk.Subscription.retrieve)
    assert callable(sdk.PaymentMethod.list)
    assert callable(sdk.PaymentMethod.detach)
    assert callable(sdk.Webhook.construct_event)
