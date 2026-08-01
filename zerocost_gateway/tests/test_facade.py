"""Behavioral smoke test for the zerocost_gateway.server facade — the real entrypoint.

This is the coverage the generated suite lacks. The generated tests/test_router.py
only exercises Router in isolation; it never touches the facade
(create_server -> initialize_router -> config.enabled_providers() -> registry ->
Router) that a real user calls.

This test:
  * registers a fake (network-free) provider into PROVIDER_REGISTRY,
  * builds a Config that enables it,
  * stands up the real ThreadingHTTPServer via create_server() on a random port,
  * drives real HTTP requests against the live socket and asserts the
    OpenAI-compatible behavior of every public endpoint:
      - POST /v1/chat/completions  (happy path + 'auto' model + bad request)
      - GET  /v1/models            (lists ProviderConfig.models)
      - GET  /healthz

Run standalone (no pytest needed):
    PYTHONPATH=. python3 tests/test_facade.py
or via pytest:
    PYTHONPATH=. pytest tests/test_facade.py -v
"""

from __future__ import annotations

import json
import threading
import urllib.request
import urllib.error

from zerocost_gateway import server as server_mod
from zerocost_gateway.server import create_server, ZGWRequestHandler
from zerocost_gateway.config import Config, ProviderConfig
from zerocost_gateway.base import ChatResult
import zerocost_gateway.providers as providers_pkg


# --- A fake provider: no network, records the model it was asked for. ---
class FakeProvider:
    name = "fake"
    cost_rank = 0
    last_model = None  # class-level so the test can inspect it

    def __init__(self) -> None:
        # Mirrors the real contract: provider constructed with NO args.
        pass

    def chat(self, messages, *, model=None, max_tokens=1024,
             temperature=0.7, timeout=60) -> ChatResult:
        FakeProvider.last_model = model
        user = next((m.get("content", "") for m in reversed(messages)
                     if m.get("role") == "user"), "")
        return ChatResult(
            text=f"echo: {user}",
            usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
            cost_usd=0.0,
            provider=self.name,
            model=model or "fake-default-model",
        )


def _build_config() -> Config:
    return Config(
        providers=[
            ProviderConfig(
                name="fake",
                enabled=True,
                cost_rank=0,
                models=["fake-default-model", "fake-mini"],
            ),
            # A disabled provider must NOT show up anywhere.
            ProviderConfig(name="nope", enabled=False, cost_rank=0,
                           models=["should-not-appear"]),
        ]
    )


def _serve():
    """Start a real server on an OS-assigned port; return (server, base_url, thread)."""
    # Register the fake provider and reset any prior router state.
    providers_pkg.PROVIDER_REGISTRY["fake"] = FakeProvider
    ZGWRequestHandler.reset()
    FakeProvider.last_model = None

    server = create_server(config=_build_config(), host="127.0.0.1", port=0)
    host, port = server.server_address[:2]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, base, t


def _post_json(url, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def _get_json(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def run_all():
    server, base, _t = _serve()
    try:
        # 1. /healthz
        status, body = _get_json(base + "/healthz")
        assert status == 200, status
        assert body["status"] == "ok", body

        # 2. /v1/chat/completions happy path — OpenAI-compatible shape.
        status, body = _post_json(base + "/v1/chat/completions", {
            "model": "fake-mini",
            "messages": [{"role": "user", "content": "ping"}],
        })
        assert status == 200, (status, body)
        assert body["object"] == "chat.completion", body
        assert body["choices"][0]["message"]["role"] == "assistant"
        assert body["choices"][0]["message"]["content"] == "echo: ping", body
        assert body["provider"] == "fake", body
        assert body["cost_usd"] == 0.0, body
        assert body["model"] == "fake-mini", body
        assert FakeProvider.last_model == "fake-mini"

        # 3. model="auto" must NOT be forwarded literally — provider sees None
        #    and falls back to its default model (README-documented contract).
        status, body = _post_json(base + "/v1/chat/completions", {
            "model": "auto",
            "messages": [{"role": "user", "content": "hi"}],
        })
        assert status == 200, (status, body)
        assert FakeProvider.last_model is None, FakeProvider.last_model
        assert body["model"] == "fake-default-model", body

        # 4. Bad request: missing 'messages' -> 400.
        status, body = _post_json(base + "/v1/chat/completions", {"model": "x"})
        assert status == 400, (status, body)
        assert body["error"]["type"] == "invalid_request_error", body

        # 5. /v1/models lists the enabled ProviderConfig's models, owned_by name,
        #    and excludes the disabled provider's models.
        status, body = _get_json(base + "/v1/models")
        assert status == 200, (status, body)
        ids = {m["id"] for m in body["data"]}
        assert ids == {"fake-default-model", "fake-mini"}, ids
        assert "should-not-appear" not in ids
        assert all(m["owned_by"] == "fake" for m in body["data"]), body

        # 6. Unknown route -> 404.
        status, body = _get_json(base + "/v1/bogus")
        assert status == 404, status

        print("test_facade: ALL PASS")
    finally:
        server.shutdown()
        server.server_close()


# --- pytest entry points (each asserts a slice of the facade) ---
def test_facade_end_to_end():
    run_all()


if __name__ == "__main__":
    run_all()
