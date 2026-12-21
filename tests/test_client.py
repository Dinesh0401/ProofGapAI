import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import unittest
from proofgap.client import ProofGapClient, ProofGapError, invoke_and_assure


@contextmanager
def server_for(status, result, headers=None):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def handle_request(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            seen.append((self.command, self.path, self.headers.get("Authorization"),
                         json.loads(body) if body else None))
            encoded = json.dumps(result).encode()
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        do_GET = do_POST = handle_request

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", seen
        finally:
            server.shutdown()
            thread.join()


TOKEN = "example-only-" * 3


class ClientTests(unittest.TestCase):
    def test_capabilities_and_structured_assurance(self):
        with server_for(200, {"task_id": "demo", "conditions": ["file-content"]}) as (origin, seen):
            client = ProofGapClient(origin, TOKEN)
            self.assertEqual(client.capabilities()["conditions"], ["file-content"])
            self.assertEqual(seen, [("GET", "/agent/capabilities", "Bearer " + TOKEN, None)])

        result = {"task_id": "demo", "claims": {"file-content": True},
                  "assessment": {"decision": "UNKNOWN"}}
        with server_for(200, result) as (origin, seen):
            client = ProofGapClient(origin, TOKEN)
            self.assertEqual(client.assure("demo", {"file-content": True}, budget=0), result)
            self.assertEqual(seen, [("POST", "/agent/assure", "Bearer " + TOKEN, {
                "task_id": "demo", "claims": [{"condition": "file-content", "satisfied": True}],
                "budget": 0,
            })])

    def test_errors_are_not_verdicts_and_redirects_are_not_followed(self):
        with server_for(200, {"task_id": "demo", "claims": {"file-content": False},
                              "assessment": {"decision": "VERIFIED"}}) as (origin, _):
            with self.assertRaises(ProofGapError):
                ProofGapClient(origin, TOKEN).assure("demo", {"file-content": True})
        with server_for(401, {"detail": "do not trust body"}) as (origin, _):
            with self.assertRaisesRegex(ProofGapError, "HTTP 401"):
                ProofGapClient(origin, TOKEN).capabilities()
        with server_for(302, {}, {"Location": "/redirected"}) as (origin, seen):
            with self.assertRaisesRegex(ProofGapError, "HTTP 302"):
                ProofGapClient(origin, TOKEN).capabilities()
            self.assertEqual(len(seen), 1)

    def test_client_input_validation(self):
        for origin in ("http://example.com", "https://example.com/path", "https://user@example.com",
                       "file:///secret", "https://example.com?token=x"):
            with self.assertRaises(ValueError):
                ProofGapClient(origin, TOKEN)
        client = ProofGapClient("http://127.0.0.1:8000", TOKEN)
        for claims in ({}, {"file-content": "yes"}, {"file-content": 1}):
            with self.assertRaises(ValueError):
                client.assure("demo", claims)
        with self.assertRaises(ValueError):
            client.assure("demo", {"file-content": True}, budget=True)

    def test_framework_neutral_wrapper_invokes_then_assures(self):
        result = {"task_id": "demo", "claims": {"file-content": True},
                  "assessment": {"decision": "DISPROVED"}}

        class Runnable:
            def invoke(self, value):
                return {"completed": value}

        with server_for(200, result) as (origin, seen):
            report = invoke_and_assure(Runnable(), True, ProofGapClient(origin, TOKEN), "demo",
                                       lambda output: {"file-content": output["completed"]})
            self.assertEqual(report["output"], {"completed": True})
            self.assertEqual(report["verification"]["assessment"]["decision"], "DISPROVED")
            self.assertEqual(len(seen), 1)
