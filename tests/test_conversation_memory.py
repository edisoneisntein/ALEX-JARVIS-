from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from alex_jarvis.contracts import DataClassification
from alex_jarvis.conversation import ConversationService
from alex_jarvis.orchestrator import Orchestrator
from alex_jarvis.router import (
    ModelRouter,
    OpenAICompatibleProvider,
    ProviderResult,
    RemoteConsent,
)


class RecordingProvider:
    provider_id = "ollama"
    destination = "local-test"
    model = "recording"

    def __init__(self) -> None:
        self.requests = []

    def is_available(self) -> bool:
        return True

    def generate(self, request) -> ProviderResult:
        self.requests.append(request)
        return ProviderResult(json.dumps({
            "kind": "file.create",
            "parameters": {"path": "memoria.txt", "content": "resultado"},
        }))


class RecordingRemoteProvider(OpenAICompatibleProvider):
    def __init__(self, consent: RemoteConsent) -> None:
        super().__init__(
            "remote-test",
            base_url="https://example.com",
            api_key_env="UNUSED",
            consent=consent,
        )
        self.requests = []

    def is_available(self) -> bool:
        return True

    def generate(self, request) -> ProviderResult:
        self.requests.append(request)
        return ProviderResult(json.dumps({
            "kind": "file.create",
            "parameters": {"path": "remoto.txt", "content": "resultado"},
        }))


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.alex = Orchestrator(self.root, Path(self.temp.name) / "data")

    def tearDown(self) -> None:
        self.alex.close()
        self.temp.cleanup()

    def test_memory_is_not_sent_by_default_and_is_explicitly_opt_in(self) -> None:
        service = ConversationService(ModelRouter(RecordingProvider()), self.alex)
        service.memory.remember(
            "El nombre del proyecto es ALEX",
            sensitivity=DataClassification.PUBLIC,
        )
        provider = service.router.provider

        service.act("usa el nombre del proyecto", use_memory=False)
        self.assertNotIn("El nombre del proyecto es ALEX", provider.requests[-1].prompt)

        result = service.act("usa el nombre del proyecto", use_memory=True)
        self.assertIn("El nombre del proyecto es ALEX", provider.requests[-1].prompt)
        self.assertIn("memorias_no_confiables", provider.requests[-1].prompt)
        self.assertTrue(result.memory["used"])
        self.assertGreaterEqual(result.memory["count"], 1)

    def test_remote_context_excludes_local_only_and_secret(self) -> None:
        consent = RemoteConsent(
            True,
            "https://example.com",
            frozenset({DataClassification.PUBLIC}),
        )
        provider = RecordingRemoteProvider(consent)
        service = ConversationService(ModelRouter(provider), self.alex)
        service.memory.remember("Dato publico del proyecto", sensitivity=DataClassification.PUBLIC)
        service.memory.remember("Dato privado del proyecto", sensitivity=DataClassification.LOCAL_ONLY)
        self.alex.memory.save(
            "project",
            "password=secreto-del-proyecto",
            provenance="test",
            sensitivity=DataClassification.SECRET,
        )

        result = service.act("usa datos del proyecto", data_classification=DataClassification.PUBLIC, use_memory=True)
        prompt = provider.requests[-1].prompt
        self.assertIn("Dato publico del proyecto", prompt)
        self.assertNotIn("Dato privado del proyecto", prompt)
        self.assertNotIn("password=secreto-del-proyecto", prompt)
        self.assertGreaterEqual(result.memory["excluded"], 2)

    def test_memory_raises_remote_classification_to_required_level(self) -> None:
        consent = RemoteConsent(
            True,
            "https://example.com",
            frozenset({DataClassification.PERSONAL}),
        )
        provider = RecordingRemoteProvider(consent)
        service = ConversationService(ModelRouter(provider), self.alex)
        service.memory.remember("Preferencia personal", sensitivity=DataClassification.PERSONAL)
        service.act(
            "usa mi preferencia",
            data_classification=DataClassification.PUBLIC,
            use_memory=True,
        )
        self.assertEqual(provider.requests[-1].data_classification, DataClassification.PERSONAL)

    def test_offline_use_memory_stays_inactive(self) -> None:
        service = ConversationService(ModelRouter.offline(), self.alex)
        service.memory.remember("Recuerdo local")
        result = service.act("usa mi recuerdo", use_memory=True)
        self.assertFalse(result.memory["used"])
        self.assertEqual(result.task, None)


if __name__ == "__main__":
    unittest.main()
