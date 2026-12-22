import json
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


BASE_URL = "http://localhost:8000"
TICKET = {
    "ticket_id": "TK-00042",
    "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
}
EXPECTED_RESPONSES = json.loads(
    Path(__file__).with_name("expected_responses.json").read_text(encoding="utf-8")
)


class HelpdeskContractTests(unittest.TestCase):
    def assert_post(self, path, payload, expected_status, response_key):
        request = Request(
            f"{BASE_URL}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            response = urlopen(request, timeout=35)
        except HTTPError as error:
            response = error

        with response:
            body = response.read()
            self.assertEqual(response.status, expected_status, body.decode("utf-8"))
            self.assertEqual(json.loads(body), EXPECTED_RESPONSES[response_key])

    def test_classification(self):
        self.assert_post("/tickets/classification", TICKET, 200, "classification")

    def test_classification_rejects_empty_text(self):
        self.assert_post(
            "/tickets/classification",
            {**TICKET, "text": ""},
            422,
            "classification_empty_text",
        )

    def test_reply_suggestion(self):
        self.assert_post("/tickets/reply-suggestion", TICKET, 200, "reply_suggestion")

    def test_reply_suggestion_requires_ticket_id(self):
        self.assert_post(
            "/tickets/reply-suggestion",
            {"text": TICKET["text"]},
            422,
            "reply_suggestion_missing_ticket_id",
        )

    def test_topics_report(self):
        self.assert_post(
            "/reports/topics",
            {"start": "2026-08-01", "end": "2026-08-01"},
            200,
            "topics_report",
        )

    def test_topics_report_rejects_reversed_dates(self):
        self.assert_post(
            "/reports/topics",
            {"start": "2026-08-02", "end": "2026-08-01"},
            422,
            "topics_report_reversed_dates",
        )

    def test_extraction(self):
        self.assert_post("/tickets/extraction", TICKET, 200, "extraction")

    def test_extraction_rejects_empty_ticket_id(self):
        self.assert_post(
            "/tickets/extraction",
            {**TICKET, "ticket_id": ""},
            422,
            "extraction_empty_ticket_id",
        )
