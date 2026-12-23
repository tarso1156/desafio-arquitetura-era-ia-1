import json
import unittest
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


BASE_URL = "http://localhost:8000"
PROVIDER_URL = "http://localhost:8090"
TICKET = {
    "ticket_id": "TK-00042",
    "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente",
}
EXPECTED_RESPONSES = json.loads(
    Path(__file__).with_name("expected_responses.json").read_text(encoding="utf-8")
)


def post_request(url, payload):
    return Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )


class InspectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HelpdeskContractTests(unittest.TestCase):
    def assert_post(self, path, payload, expected_status, response_key):
        request = post_request(f"{BASE_URL}{path}", payload)
        start = monotonic()
        try:
            response = urlopen(request, timeout=35)
        except HTTPError as error:
            response = error

        with response:
            body = response.read()
            self.assertEqual(response.status, expected_status, body.decode("utf-8"))
            self.assertEqual(json.loads(body), EXPECTED_RESPONSES[response_key])
        return monotonic() - start

    def set_provider_failure(self, provider, mode):
        request = post_request(f"{PROVIDER_URL}/admin/failures", {"provider": provider, "mode": mode})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)

    def read_suggestion(self):
        started = monotonic()
        entries = []
        event_name = "message"
        data = None
        request = post_request(f"{BASE_URL}/tickets/reply-suggestion", TICKET)
        with urlopen(request, timeout=25) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "text/event-stream")
            for raw_line in response:
                line = raw_line.decode("utf-8").rstrip("\r\n")
                if line.startswith("event:"):
                    event_name = line[6:].strip()
                elif line.startswith("data:"):
                    data = json.loads(line[5:])
                elif not line and data is not None:
                    entries.append((event_name, data, monotonic() - started))
                    event_name, data = "message", None
        return entries, monotonic() - started

    def start_report(self, start, end):
        request = post_request(f"{BASE_URL}/reports/topics", {"start": start, "end": end})
        started = monotonic()
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 202)
            location = response.headers["Location"]
            self.assertTrue(location.startswith("/reports/topics/status/"))
            interval = int(response.headers["Retry-After"])
            response.read()
        elapsed = monotonic() - started
        self.assertLessEqual(elapsed, 1)
        self.assertGreater(interval, 0)
        return location, interval, elapsed

    def wait_report(self, location, interval):
        opener = build_opener(InspectRedirects())
        deadline = monotonic() + 59
        while monotonic() < deadline:
            try:
                response = opener.open(f"{BASE_URL}{location}", timeout=5)
            except HTTPError as redirect:
                with redirect:
                    self.assertEqual(redirect.code, 303)
                    result = redirect.headers["Location"]
                    self.assertEqual(result, f"/reports/topics/{location.rsplit('/', 1)[-1]}")
                with urlopen(f"{BASE_URL}{result}", timeout=5) as report:
                    self.assertEqual(report.status, 200)
                    return "done", json.load(report)
            with response:
                self.assertEqual(response.status, 200)
                body = json.load(response)
                if body["state"] == "failed":
                    return "failed", body
                self.assertIn(body["state"], {"pending", "running"})
            sleep(interval)
        self.fail("O relatório não chegou a done ou failed dentro de 60 segundos")

    def topic_calls(self):
        with urlopen(f"{PROVIDER_URL}/admin/calls?last=100", timeout=5) as response:
            return {
                call["id"]: call for call in json.load(response)
                if call["task"] == "topics"
            }

    def test_classification(self):
        elapsed = self.assert_post("/tickets/classification", TICKET, 200, "classification")
        self.assertLessEqual(elapsed, 3)

    def test_classification_survives_provider_timeout(self):
        self.set_provider_failure("openai", "timeout")
        self.addCleanup(self.set_provider_failure, "openai", "normal")
        elapsed = self.assert_post("/tickets/classification", TICKET, 200, "classification")
        self.assertLessEqual(elapsed, 15)

    def test_classification_rejects_empty_text(self):
        self.assert_post(
            "/tickets/classification",
            {**TICKET, "text": ""},
            422,
            "classification_empty_text",
        )

    def test_reply_suggestion(self):
        entries, elapsed = self.read_suggestion()
        self.assertEqual(entries[-1][:2], ("end", {"ticket_id": TICKET["ticket_id"]}))
        chunks = entries[:-1]
        self.assertTrue(chunks)
        self.assertTrue(all(name == "message" for name, _, _ in chunks))
        self.assertEqual(
            "".join(data["chunk"] for _, data, _ in chunks),
            EXPECTED_RESPONSES["reply_suggestion"]["suggestion"],
        )
        self.assertLessEqual(chunks[0][2], 1.5)
        self.assertLess(chunks[0][2], elapsed / 2)

    def test_reply_suggestion_reports_midstream_error(self):
        self.set_provider_failure("anthropic", "midstream_error")
        self.addCleanup(self.set_provider_failure, "anthropic", "normal")
        entries, _ = self.read_suggestion()
        self.assertGreater(len(entries), 1)
        self.assertTrue(all(name == "message" for name, _, _ in entries[:-1]))
        self.assertEqual(entries[-1][:2], ("error", {
            "ticket_id": TICKET["ticket_id"],
            "message": "A geração foi interrompida",
        }))

    def test_reply_suggestion_requires_ticket_id(self):
        self.assert_post(
            "/tickets/reply-suggestion",
            {"text": TICKET["text"]},
            422,
            "reply_suggestion_missing_ticket_id",
        )

    def test_topics_report(self):
        location, interval, _ = self.start_report("2026-08-01", "2026-08-01")
        state, result = self.wait_report(location, interval)
        self.assertEqual(state, "done")
        self.assertEqual(result, EXPECTED_RESPONSES["topics_report"])

    def test_monthly_topics_report(self):
        before = self.topic_calls()
        started = monotonic()
        location, interval, accepted = self.start_report("2026-08-01", "2026-08-31")
        state, result = self.wait_report(location, interval)
        self.assertEqual(state, "done")
        self.assertEqual((result["start"], result["end"]), ("2026-08-01", "2026-08-31"))
        self.assertEqual(result["total_tickets"], 5000)
        self.assertEqual(sum(topic["count"] for topic in result["topics"]), 5000)
        after = self.topic_calls()
        successes = [after[key] for key in after.keys() - before.keys() if after[key]["status"] == 200]
        self.assertEqual(len(successes), 34)
        print(f"\nRelatório mensal aceito em {accepted:.3f} s e obtido em {monotonic() - started:.3f} s.")

    def test_topics_report_fails_when_providers_are_unavailable(self):
        for provider in ("openai", "anthropic"):
            self.set_provider_failure(provider, "error_500")
            self.addCleanup(self.set_provider_failure, provider, "normal")
        started = monotonic()
        location, interval, _ = self.start_report("2026-08-01", "2026-08-31")
        state, result = self.wait_report(location, interval)
        self.assertEqual(state, "failed")
        self.assertTrue(result["reason"])
        self.assertLessEqual(monotonic() - started, 60)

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
