import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import api


class RouteTests(unittest.TestCase):
    """The routes, called directly, no sockets."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "test.sqlite3")
        self.app = api.App(self.db)

    def tearDown(self):
        self.dir.cleanup()

    def post(self, path, payload):
        return self.app.handle("POST", path, json.dumps(payload).encode())

    def test_health(self):
        self.assertEqual(self.app.handle("GET", "/health"), (200, {"ok": True}))

    def test_creating_a_vehicle_returns_it(self):
        status, body = self.post("/vehicles", {"name": "Honda Shine", "reg_no": "KA 15 EA 1234"})
        self.assertEqual(status, 201)
        self.assertEqual(body["vehicle"]["name"], "Honda Shine")
        self.assertEqual(body["vehicle"]["odometer_km"], 0)

    def test_a_vehicle_without_a_name_is_a_400_with_a_reason(self):
        status, body = self.post("/vehicles", {"reg_no": "KA 15 EA 1234"})
        self.assertEqual(status, 400)
        self.assertIn("name", body["error"])

    def test_an_unknown_vehicle_is_a_404(self):
        status, body = self.app.handle("GET", "/vehicles/42")
        self.assertEqual(status, 404)
        self.assertIn("42", body["error"])

    def test_a_service_is_added_and_listed(self):
        _, created = self.post("/vehicles", {"name": "Honda Shine"})
        vehicle_id = created["vehicle"]["id"]
        status, body = self.post(
            f"/vehicles/{vehicle_id}/services",
            {"date": "2026-12-01", "odometer_km": 12000, "cost": 850.5, "notes": "oil and filter"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["service"]["cost"], 850.5)
        status, listed = self.app.handle("GET", f"/vehicles/{vehicle_id}/services")
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["services"]), 1)

    def test_a_service_with_a_bad_date_is_a_400(self):
        _, created = self.post("/vehicles", {"name": "Honda Shine"})
        vehicle_id = created["vehicle"]["id"]
        status, body = self.post(
            f"/vehicles/{vehicle_id}/services",
            {"date": "01-12-2026", "odometer_km": 1000, "cost": 100},
        )
        self.assertEqual(status, 400)
        self.assertIn("YYYY-MM-DD", body["error"])

    def test_the_summary_route_reports_costs(self):
        _, created = self.post("/vehicles", {"name": "Honda Shine"})
        vehicle_id = created["vehicle"]["id"]
        self.post(f"/vehicles/{vehicle_id}/services", {"date": "2026-01-10", "odometer_km": 10000, "cost": 600})
        self.post(f"/vehicles/{vehicle_id}/services", {"date": "2026-06-10", "odometer_km": 12500, "cost": 900})
        status, body = self.app.handle("GET", f"/vehicles/{vehicle_id}/summary?interval_km=2000")
        self.assertEqual(status, 200)
        self.assertEqual(body["total_cost"], 1500)
        self.assertEqual(body["cost_per_km"], 0.6)
        self.assertEqual(body["next_due_km"], 14500)

    def test_a_body_that_is_not_json_is_a_400(self):
        status, body = self.app.handle("POST", "/vehicles", b"{not json")
        self.assertEqual(status, 400)
        self.assertIn("JSON", body["error"])

    def test_an_unknown_route_is_a_404(self):
        self.assertEqual(self.app.handle("GET", "/bikes")[0], 404)

    def test_the_wrong_method_is_a_405(self):
        status, body = self.app.handle("DELETE", "/vehicles")
        self.assertEqual(status, 405)


class HttpTests(unittest.TestCase):
    """One trip over a real socket, to prove the adapter works."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), api.make_handler(api.App(os.path.join(self.dir.name, "http.sqlite3")))
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.dir.cleanup()

    def request(self, method, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_a_vehicle_round_trip_over_http(self):
        status, body = self.request("POST", "/vehicles", {"name": "Honda Shine"})
        self.assertEqual(status, 201)
        vehicle_id = body["vehicle"]["id"]
        status, listed = self.request("GET", "/vehicles")
        self.assertEqual(status, 200)
        self.assertEqual([v["name"] for v in listed["vehicles"]], ["Honda Shine"])
        status, body = self.request(
            "POST", f"/vehicles/{vehicle_id}/services",
            {"date": "2026-12-01", "odometer_km": 12000, "cost": 850},
        )
        self.assertEqual(status, 201)
        status, summary = self.request("GET", f"/vehicles/{vehicle_id}/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["services"], 1)


if __name__ == "__main__":
    unittest.main()
