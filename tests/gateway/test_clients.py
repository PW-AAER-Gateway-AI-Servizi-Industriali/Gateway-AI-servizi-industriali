import json
import unittest
from unittest.mock import patch

import httpx

from gateway.clients import ModelClient, ServiceClient
from gateway.config import Settings
from gateway.policy import Rejected


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings("unused", "s" * 32, 60, 5, 900, 60, "http://ollama",
                                 "test-model", {"erp_ordini": "http://erp"}, 5)
        self.real_client = httpx.Client

    def transport(self, handler):
        return patch("gateway.clients.httpx.Client",
                     side_effect=lambda **kw: self.real_client(transport=httpx.MockTransport(handler), **kw))

    def test_model_receives_rules_and_untrusted_text(self):
        def handler(request):
            self.assertEqual(str(request.url), "http://ollama/api/chat")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "test-model")
            self.assertIn("regola di prova", body["messages"][0]["content"])
            self.assertEqual(json.loads(body["messages"][1]["content"]),
                             {"ruolo": "Commerciale", "domanda": "Stato OC-0142?"})
            return httpx.Response(200, json={"message": {"content": json.dumps({"azione": "blocca"})}})

        with self.transport(handler):
            result = ModelClient(self.settings, "regola di prova").evaluate("Stato OC-0142?", "Commerciale")
        self.assertEqual(result, {"azione": "blocca"})

    def test_service_receives_only_validated_codes(self):
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.host, "erp")
            self.assertEqual(request.url.path, "/input")
            self.assertEqual(dict(request.url.params), {})
            self.assertEqual(json.loads(request.content), {
                "id_richiesta": "request-123", "parametri": {"ordine_cliente": "OC-0142"}
            })
            return httpx.Response(200, json={"risposta": {"stato": "Spedito"}})

        with self.transport(handler):
            result = ServiceClient(self.settings).consult("erp_ordini", {"ordine_cliente": "OC-0142"}, "request-123")
        self.assertEqual(result, {"stato": "Spedito"})

    def test_redirect_is_not_followed(self):
        def handler(request):
            self.assertEqual(request.url.host, "erp")
            return httpx.Response(302, headers={"Location": "http://other/"})

        with self.transport(handler), self.assertRaises(Rejected) as caught:
            ServiceClient(self.settings).consult("erp_ordini", {"ordine_cliente": "OC-0142"}, "request-123")
        self.assertEqual(caught.exception.reason, "SERVIZIO_NON_DISPONIBILE")

    def test_missing_data_and_invalid_model(self):
        with self.transport(lambda request: httpx.Response(404)), self.assertRaises(Rejected) as caught:
            ServiceClient(self.settings).consult("erp_ordini", {"ordine_cliente": "OC-0142"}, "request-123")
        self.assertEqual(caught.exception.reason, "NESSUN_DATO")
        with self.transport(lambda request: httpx.Response(200, json={"message": {"content": "invalid"}})):
            with self.assertRaises(Rejected) as caught:
                ModelClient(self.settings, "regole").evaluate("Stato?", "Commerciale")
        self.assertEqual(caught.exception.reason, "VALUTATORE_NON_DISPONIBILE")
