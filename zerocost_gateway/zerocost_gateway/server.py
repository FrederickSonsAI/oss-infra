"""zgw.server — stdlib HTTP server exposing OpenAI-compatible endpoints.

Endpoints:
  POST /v1/chat/completions  — chat completion (OpenAI request/response shape)
  GET  /v1/models            — list available models across enabled providers
  GET  /healthz              — health check

Uses ThreadingHTTPServer for concurrent request handling.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Any, Optional
from urllib.parse import urlparse

from zerocost_gateway.config import Config, load_config
from zerocost_gateway.router import Router
from zerocost_gateway.providers import (
    PROVIDER_REGISTRY,
    ProviderError,
    ChatResult,
)


class ZGWRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for ZGW endpoints."""

    router: Router
    config: Config
    _router_lock = threading.Lock()
    _router_initialized = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

    @classmethod
    def initialize_router(cls, config: Config) -> None:
        """Initialize the router with enabled providers from config."""
        with cls._router_lock:
            if cls._router_initialized:
                return
            cls.config = config
            providers = []
            # enabled_providers() is a method returning ProviderConfig objects
            # (cheapest first). Look up the registry by the provider *name*.
            for pcfg in config.enabled_providers():
                provider_cls = PROVIDER_REGISTRY.get(pcfg.name)
                if provider_cls is None:
                    print(f"Warning: Unknown provider '{pcfg.name}'", file=sys.stderr)
                    continue
                try:
                    # Providers read their own config from the environment
                    # (e.g. NousProvider reads ZGW_NOUS_TOKEN). Constructor
                    # takes no arguments.
                    provider_instance = provider_cls()
                    providers.append(provider_instance)
                except Exception as e:
                    print(f"Warning: Failed to initialize provider '{pcfg.name}': {e}", file=sys.stderr)
            if not providers:
                raise RuntimeError("No providers successfully initialized")
            cls.router = Router(providers)
            cls._router_initialized = True

    @classmethod
    def reset(cls) -> None:
        """Reset router state. Primarily for tests that build multiple servers."""
        with cls._router_lock:
            cls._router_initialized = False
            cls.router = None  # type: ignore[assignment]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/healthz":
            self._handle_healthz()
        elif path == "/v1/models":
            self._handle_models()
        else:
            self._send_json(404, {"error": {"message": "Not found", "type": "not_found_error"}})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/v1/chat/completions":
            self._handle_chat_completions()
        else:
            self._send_json(404, {"error": {"message": "Not found", "type": "not_found_error"}})

    def _handle_healthz(self) -> None:
        """Health check endpoint."""
        self._send_json(200, {"status": "ok", "timestamp": time.time()})

    def _handle_models(self) -> None:
        """List available models across all enabled providers.

        The model list lives on each ProviderConfig (config-declared), not on the
        live provider instance — provider instances expose no `models` attribute.
        """
        models = []
        for pcfg in self.config.enabled_providers():
            # Only list providers that actually initialized in the router.
            if pcfg.name not in {p.name for p in self.router.providers}:
                continue
            for model in pcfg.models:
                models.append({
                    "id": model,
                    "object": "model",
                    "created": int(time.time()),
                    "owned_by": pcfg.name,
                })
        self._send_json(200, {"object": "list", "data": models})

    def _handle_chat_completions(self) -> None:
        """Handle chat completions request (OpenAI compatible)."""
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            self._send_json(400, {"error": {"message": "Empty request body", "type": "invalid_request_error"}})
            return

        try:
            body = self.rfile.read(content_length).decode("utf-8")
            request_data = json.loads(body)
        except json.JSONDecodeError as e:
            self._send_json(400, {"error": {"message": f"Invalid JSON: {e}", "type": "invalid_request_error"}})
            return

        # Validate required fields
        messages = request_data.get("messages")
        if not messages or not isinstance(messages, list):
            self._send_json(400, {"error": {"message": "'messages' is required and must be a list", "type": "invalid_request_error"}})
            return

        # Extract parameters with defaults
        model = request_data.get("model")
        max_tokens = request_data.get("max_tokens", 1024)
        temperature = request_data.get("temperature", 0.7)
        stream = request_data.get("stream", False)

        if stream:
            self._send_json(501, {"error": {"message": "Streaming not yet implemented", "type": "not_implemented_error"}})
            return

        try:
            result: ChatResult = self.router.route(
                messages,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=self.config.request_timeout,
            )
        except ProviderError as e:
            self._send_json(502, {"error": {"message": str(e), "type": "provider_error"}})
            return
        except Exception as e:
            self._send_json(500, {"error": {"message": f"Internal error: {e}", "type": "internal_error"}})
            return

        # Build OpenAI-compatible response
        response = {
            "id": f"chatcmpl-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": result.model,
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": result.text,
                },
                "finish_reason": "stop",
            }],
            "usage": result.usage,
            "provider": result.provider,
            "cost_usd": result.cost_usd,
        }
        self._send_json(200, response)

    def _send_json(self, status: int, data: dict) -> None:
        """Send JSON response with appropriate headers."""
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        """Handle CORS preflight requests."""
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        """Override to customize log format."""
        sys.stderr.write(f"[{self.log_date_time_string()}] {format % args}\n")


def create_server(config: Optional[Config] = None, host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    """Create and configure the HTTP server."""
    if config is None:
        config = load_config()

    ZGWRequestHandler.initialize_router(config)

    server = ThreadingHTTPServer((host, port), ZGWRequestHandler)
    return server


def main() -> None:
    """Entry point for running the server."""
    config = load_config()
    host = os.environ.get("ZGW_HOST", "0.0.0.0")
    port = int(os.environ.get("ZGW_PORT", "8080"))

    server = create_server(config, host, port)

    enabled = ", ".join(p.name for p in config.enabled_providers()) or "(none)"
    print(f"Starting ZGW server on {host}:{port}", file=sys.stderr)
    print(f"Enabled providers: {enabled}", file=sys.stderr)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...", file=sys.stderr)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
