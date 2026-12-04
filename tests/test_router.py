from __future__ import annotations

import json
import os
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from alex_jarvis.contracts import DataClassification
from alex_jarvis.router import (
    ModelRequest,
    ModelRouter,
    OllamaProvider,
    OpenAICompatibleProvider,
    RemoteConsent,
    RouterStatus,
)


class Handler(BaseHTTPRequestHandler):
    requests = []
    active = 0
    max_active = 0
    lock = threading.Lock()

    def do_GET(self) -> None:
        if self.path == "/api/tags":
            self._json({"models": []})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).requests.append((self.path, body, dict(self.headers)))
        if self.path == "/api/generate":
            with type(self).lock:
                type(self).active += 1
                type(self).max_active = max(type(self).max_active, type(self).active)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                for value in (
                    {"response": "hola", "done": False},
                    {"response": " mundo", "done": False},
                    {"response": "", "done": True, "eval_count": 5, "eval_duration": 500000000},
                ):
                    time.sleep(0.03)
                    self.wfile.write(json.dumps(value).encode() + b"\n")
                    self.wfile.flush()
            finally:
                with type(self).lock:
                    type(self).active -= 1
            return
        if self.path == "/v1/chat/completions":
            self._json(
                {
                    "choices": [{"message": {"content": "remoto"}}],
                    "usage": {"completion_tokens": 7},
                }
            )
            return
        self.send_error(404)

    def _json(self, value) -> None:
        payload = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        pass


class RouterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self) -> None:
        Handler.requests = []
        Handler.active = 0
        Handler.max_active = 0
        os.environ.pop("ALEX_TEST_REMOTE_KEY", None)

    def remote_provider(self, consent: RemoteConsent | None = None) -> OpenAICompatibleProvider:
        return OpenAICompatibleProvider(
            "remote-model",
            base_url=self.base,
            api_key_env="ALEX_TEST_REMOTE_KEY",
            consent=consent or RemoteConsent(True, self.base),
            allow_insecure_loopback=True,
        )

    def test_offline_default_does_not_call_any_provider(self) -> None:
        response = ModelRouter().route(ModelRequest("input-secret"))
        self.assertEqual(response.status, RouterStatus.OFFLINE)
        self.assertFalse(response.active)
        self.assertIn("no activa", response.message)
        self.assertEqual(Handler.requests, [])
        self.assertNotIn("input-secret", str(response.to_public_dict()))

    def test_ollama_streaming_and_metrics(self) -> None:
        provider = OllamaProvider("test-model", base_url=self.base)
        response = ModelRouter(provider).route(ModelRequest("hola"))
        self.assertEqual(response.status, RouterStatus.ACTIVE, response.message)
        self.assertEqual(response.text, "hola mundo")
        self.assertIsNotNone(response.metrics["ttft_ms"])
        self.assertEqual(response.metrics["tokens"], 5)
        self.assertEqual(response.metrics["tokens_per_second"], 10)
        self.assertEqual(response.destination, self.base)

    def test_ollama_unavailable_is_explicit(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        provider = OllamaProvider("test", base_url=f"http://127.0.0.1:{port}", timeout_seconds=0.1)
        response = ModelRouter(provider).route(ModelRequest("hola"))
        self.assertEqual(response.status, RouterStatus.UNAVAILABLE)
        self.assertFalse(response.active)

    def test_remote_success_never_exposes_key(self) -> None:
        os.environ["ALEX_TEST_REMOTE_KEY"] = "secret-test-key"
        response = ModelRouter(self.remote_provider()).route(
            ModelRequest("hola", data_classification=DataClassification.PUBLIC)
        )
        self.assertEqual(response.status, RouterStatus.ACTIVE, response.message)
        self.assertEqual(response.text, "remoto")
        self.assertEqual(response.metrics["tokens"], 7)
        self.assertIsNone(response.metrics["ttft_ms"])
        self.assertIn("Bearer secret-test-key", Handler.requests[-1][2]["Authorization"])
        self.assertNotIn("secret-test-key", str(response.to_public_dict()))

    def test_sensitive_remote_data_is_blocked_before_http(self) -> None:
        os.environ["ALEX_TEST_REMOTE_KEY"] = "secret-test-key"
        router = ModelRouter(self.remote_provider())
        for classification in (
            DataClassification.CONFIDENTIAL,
            DataClassification.SECRET,
            DataClassification.LOCAL_ONLY,
        ):
            with self.subTest(classification=classification):
                response = router.route(ModelRequest("sensible", data_classification=classification))
                self.assertEqual(response.status, RouterStatus.BLOCKED)
        self.assertEqual(Handler.requests, [])

    def test_remote_requires_consent_for_classification(self) -> None:
        os.environ["ALEX_TEST_REMOTE_KEY"] = "secret-test-key"
        response = ModelRouter(self.remote_provider()).route(
            ModelRequest("personal", data_classification=DataClassification.PERSONAL)
        )
        self.assertEqual(response.status, RouterStatus.BLOCKED)
        self.assertEqual(Handler.requests, [])

        denied = RemoteConsent(False, self.base)
        response = ModelRouter(self.remote_provider(denied)).route(
            ModelRequest("hola", data_classification=DataClassification.PUBLIC)
        )
        self.assertEqual(response.status, RouterStatus.BLOCKED)

    def test_remote_destination_and_https_validation(self) -> None:
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(
                "model",
                base_url="http://example.com",
                api_key_env="KEY",
                consent=RemoteConsent(True, "http://example.com"),
            )
        with self.assertRaises(ValueError):
            self.remote_provider(RemoteConsent(True, "https://other.example"))

    def test_remote_missing_key_is_unavailable_without_http(self) -> None:
        response = ModelRouter(self.remote_provider()).route(
            ModelRequest("hola", data_classification=DataClassification.PUBLIC)
        )
        self.assertEqual(response.status, RouterStatus.UNAVAILABLE)
        self.assertEqual(Handler.requests, [])

    def test_router_serializes_calls(self) -> None:
        router = ModelRouter(OllamaProvider("test-model", base_url=self.base))
        threads = [
            threading.Thread(target=lambda: router.route(ModelRequest("hola")))
            for _ in range(3)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(Handler.max_active, 1)


if __name__ == "__main__":
    unittest.main()
