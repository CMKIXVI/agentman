from __future__ import annotations

import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
from auth_helpers import configure_test_access
from fastapi.testclient import TestClient

from app.execution import ProviderError, ProviderRequest
from app.main import create_app
from app.openai_provider import OpenAICompatibleProvider


def request():
    return ProviderRequest(
        provider_id="provider.openai",
        model_id="example-model",
        objective="Answer accurately",
        user_input={"question": "hello"},
        max_output_tokens=64,
    )


class FakeHTTPResponse:
    def __init__(self, document: dict):
        self.body = json.dumps(document).encode()
    def __enter__(self):
        return self
    def __exit__(self, *_args):
        return None
    def read(self, size=-1):
        return self.body[:size]


def test_invokes_chat_completions_and_reports_usage_and_configured_cost(monkeypatch):
    captured = {}
    def fake_urlopen(http_request, timeout):
        captured["url"] = http_request.full_url
        captured["headers"] = dict(http_request.header_items())
        captured["ordinary_headers"] = dict(http_request.headers)
        captured["unredirected_headers"] = dict(http_request.unredirected_hdrs)
        captured["timeout"] = timeout
        captured["body"] = json.loads(http_request.data)
        return FakeHTTPResponse({
            "choices": [{"message": {"content": "Hello from provider"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })
    monkeypatch.setattr("app.openai_provider.urlopen", fake_urlopen)
    adapter = OpenAICompatibleProvider(
        "secret-token",
        input_cost_per_million=2.0,
        output_cost_per_million=8.0,
    )
    result = adapter.invoke(request(), 12)
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["timeout"] == 12
    assert captured["headers"]["Authorization"] == "Bearer secret-token"
    assert "Authorization" not in captured["ordinary_headers"]
    assert captured["unredirected_headers"]["Authorization"] == "Bearer secret-token"
    assert captured["body"]["model"] == "example-model"
    assert captured["body"]["messages"][0]["content"] == "Answer accurately"
    assert captured["body"]["messages"][1]["content"] == '{"question":"hello"}'
    assert result.output == "Hello from provider"
    assert result.input_tokens == 10
    assert result.output_tokens == 5
    assert result.cost_usd == pytest.approx(0.00006)


def test_cost_is_unknown_when_rates_are_not_configured(monkeypatch):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: FakeHTTPResponse({
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }),
    )
    result = OpenAICompatibleProvider("secret").invoke(request(), 5)
    assert result.cost_usd is None


def test_http_error_is_sanitized_and_does_not_expose_response_body(monkeypatch):
    def fail(*_args, **_kwargs):
        raise HTTPError("https://example.test", 429, "rate limited", {}, io.BytesIO(b"secret"))
    monkeypatch.setattr("app.openai_provider.urlopen", fail)
    with pytest.raises(ProviderError, match="HTTP status 429") as error:
        OpenAICompatibleProvider("secret").invoke(request(), 5)
    assert "secret" not in str(error.value)


def test_transport_failure_is_reported_without_secret(monkeypatch):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(URLError("network down")),
    )
    with pytest.raises(ProviderError, match="failed or timed out"):
        OpenAICompatibleProvider("secret").invoke(request(), 5)


def test_rejects_invalid_provider_urls_and_rates():
    with pytest.raises(ValueError):
        OpenAICompatibleProvider("secret", "file:///tmp/provider")
    with pytest.raises(ValueError):
        OpenAICompatibleProvider("secret", "https://user:pass@example.test/v1")
    with pytest.raises(ValueError):
        OpenAICompatibleProvider("secret", input_cost_per_million=-1)


def test_environment_configuration_is_optional_and_does_not_require_credentials(monkeypatch):
    monkeypatch.delenv("AGENTMAN_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert OpenAICompatibleProvider.from_environment() is None


def test_environment_configuration_loads_provider_without_printing_secret(monkeypatch):
    monkeypatch.setenv("AGENTMAN_OPENAI_API_KEY", "env-secret")
    monkeypatch.setenv("AGENTMAN_OPENAI_BASE_URL", "https://gateway.example/v1")
    adapter = OpenAICompatibleProvider.from_environment()
    assert adapter is not None
    assert adapter.base_url == "https://gateway.example/v1"
    assert adapter.api_key == "env-secret"


@pytest.mark.parametrize("timeout", [0, 3601, True, 1.5, "5"])
def test_rejects_timeout_outside_supported_bounds(timeout):
    adapter = OpenAICompatibleProvider("secret")
    with pytest.raises(ProviderError, match="timeout"):
        adapter.invoke(request(), timeout)


def test_rejects_boolean_token_pricing_rate():
    with pytest.raises(TypeError, match="not boolean"):
        OpenAICompatibleProvider("secret", input_cost_per_million=True)



def test_configured_openai_provider_is_registered_and_execution_cost_stays_unknown(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AGENTMAN_OPENAI_API_KEY", "test-only-secret")
    monkeypatch.delenv("AGENTMAN_OPENAI_INPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("AGENTMAN_OPENAI_OUTPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return None
        def read(self, _size=-1):
            return json.dumps({
                "choices": [{"message": {"content": "provider result"}}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
            }).encode()

    monkeypatch.setattr("app.openai_provider.urlopen", lambda *_args, **_kwargs: Response())
    app = configure_test_access(create_app(str(tmp_path / "provider.sqlite3")))
    client = TestClient(app)

    manifest_path = Path(__file__).resolve().parents[2] / "examples" / "agent-manifest-v1.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["agent_id"] = "runtime.test"
    manifest["model_binding"]["provider_id"] = "provider.openai"
    manifest["tools"] = []
    created = client.post("/v1/agents", json={"manifest": manifest})
    assert created.status_code == 201

    response = client.post(
        "/v1/agents/runtime.test/versions/1.0.0/executions",
        headers={"Idempotency-Key": "provider-integration-1"},
        json={"input": {"prompt": "test"}, "max_output_tokens": 32},
    )
    assert response.status_code == 201
    result = response.json()["result"]
    assert result["output"] == "provider result"
    assert result["usage"]["input_tokens"] == 7
    assert result["usage"]["output_tokens"] == 3
    assert result["usage"]["cost_usd"] is None


@pytest.mark.parametrize("usage", [
    {"prompt_tokens": -1, "completion_tokens": 1},
    {"prompt_tokens": 1.5, "completion_tokens": 1},
    {"prompt_tokens": True, "completion_tokens": 1},
    {"prompt_tokens": "10", "completion_tokens": 1},
])
def test_rejects_non_integer_or_negative_token_usage(monkeypatch, usage):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: FakeHTTPResponse({
            "choices": [{"message": {"content": "ok"}}],
            "usage": usage,
        }),
    )
    with pytest.raises(ProviderError, match="invalid token usage"):
        OpenAICompatibleProvider("secret").invoke(request(), 5)


def test_rejects_usage_cost_overflow(monkeypatch):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: FakeHTTPResponse({
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 10**1000, "completion_tokens": 1},
        }),
    )
    adapter = OpenAICompatibleProvider(
        "secret", input_cost_per_million=1.0, output_cost_per_million=1.0
    )
    with pytest.raises(ProviderError, match="cost bounds"):
        adapter.invoke(request(), 5)


@pytest.mark.parametrize("content", [None, 42, {"text": "not a string"}])
def test_rejects_non_string_message_content(monkeypatch, content):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: FakeHTTPResponse({
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }),
    )
    with pytest.raises(ProviderError, match="invalid message content"):
        OpenAICompatibleProvider("secret").invoke(request(), 5)


def test_rejects_nonstandard_json_numeric_constants(monkeypatch):
    class NonStandardJSONResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _size=-1):
            return b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":NaN}}'

    monkeypatch.setattr(
        "app.openai_provider.urlopen", lambda *_args, **_kwargs: NonStandardJSONResponse()
    )
    with pytest.raises(ProviderError, match="invalid JSON"):
        OpenAICompatibleProvider("secret").invoke(request(), 5)


@pytest.mark.parametrize("document", [
    [],
    {"choices": {}},
    {"choices": []},
    {"choices": ["not-an-object"]},
    {"choices": [{"message": []}]},
    {"choices": [{"message": {"content": "ok"}}], "usage": ["not-an-object"]},
    {"choices": [{"message": {"content": "ok"}}], "usage": []},
])
def test_rejects_malformed_response_structures(monkeypatch, document):
    monkeypatch.setattr(
        "app.openai_provider.urlopen",
        lambda *_args, **_kwargs: FakeHTTPResponse(document),
    )
    with pytest.raises(ProviderError, match="chat-completions contract"):
        OpenAICompatibleProvider("secret").invoke(request(), 5)


def test_rejects_oversized_serialized_provider_request(monkeypatch):
    def unexpected_request(*_args, **_kwargs):
        pytest.fail("oversized request must not reach the network adapter")

    monkeypatch.setattr("app.openai_provider.urlopen", unexpected_request)
    oversized = ProviderRequest(
        provider_id="provider.openai",
        model_id="example-model",
        objective="Answer accurately",
        user_input="x" * (OpenAICompatibleProvider.MAX_REQUEST_BYTES + 1),
        max_output_tokens=64,
    )
    with pytest.raises(ProviderError, match="request exceeded"):
        OpenAICompatibleProvider("secret").invoke(oversized, 5)


def test_rejects_invalid_unicode_before_network_call(monkeypatch):
    def unexpected_request(*_args, **_kwargs):
        pytest.fail("invalid Unicode must not reach the network adapter")

    monkeypatch.setattr("app.openai_provider.urlopen", unexpected_request)
    invalid_unicode = ProviderRequest(
        provider_id="provider.openai",
        model_id="example-model",
        objective="Answer accurately",
        user_input=chr(0xD800),
        max_output_tokens=64,
    )
    with pytest.raises(ProviderError, match="request could not be encoded"):
        OpenAICompatibleProvider("secret").invoke(invalid_unicode, 5)


@pytest.mark.parametrize("invalid_value", [float("nan"), float("inf"), float("-inf")])
def test_rejects_non_finite_json_request_values(monkeypatch, invalid_value):
    def unexpected_request(*_args, **_kwargs):
        pytest.fail("non-finite JSON values must not reach the network adapter")

    monkeypatch.setattr("app.openai_provider.urlopen", unexpected_request)
    invalid_request = ProviderRequest(
        provider_id="provider.openai",
        model_id="example-model",
        objective="Answer accurately",
        user_input={"measurement": invalid_value},
        max_output_tokens=64,
    )
    with pytest.raises(ProviderError, match="could not be serialized"):
        OpenAICompatibleProvider("secret").invoke(invalid_request, 5)
