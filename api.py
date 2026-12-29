"""A small JSON API for the service log, on http.server from the standard library.

Routing lives in App.handle, which takes a method, a path and a body and returns a
status and a dict. That keeps the interesting part testable without sockets, and
the HTTP handler below stays a thin adapter.
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import store

VEHICLES = re.compile(r"^/vehicles$")
VEHICLE = re.compile(r"^/vehicles/(\d+)$")
SERVICES = re.compile(r"^/vehicles/(\d+)/services$")
SUMMARY = re.compile(r"^/vehicles/(\d+)/summary$")


class App:
    """The routes, with no HTTP in sight."""

    def __init__(self, db_path=":memory:"):
        self.db_path = db_path

    def handle(self, method, path, body=None):
        url = urlparse(path)
        route = url.path.rstrip("/") or "/"
        query = parse_qs(url.query)

        try:
            if route == "/health" and method == "GET":
                return 200, {"ok": True}

            if VEHICLES.match(route):
                if method == "GET":
                    with store.connect(self.db_path) as conn:
                        return 200, {"vehicles": store.list_vehicles(conn)}
                if method == "POST":
                    data = self._body(body)
                    with store.connect(self.db_path) as conn:
                        vehicle_id = store.add_vehicle(
                            conn,
                            data.get("name"),
                            data.get("reg_no"),
                            data.get("odometer_km", 0),
                        )
                        return 201, {"vehicle": store.get_vehicle(conn, vehicle_id)}
                return 405, {"error": f"{method} is not allowed on {route}"}

            match = VEHICLE.match(route)
            if match:
                vehicle_id = int(match.group(1))
                if method != "GET":
                    return 405, {"error": f"{method} is not allowed on {route}"}
                with store.connect(self.db_path) as conn:
                    return 200, {"vehicle": store.get_vehicle(conn, vehicle_id)}

            match = SERVICES.match(route)
            if match:
                vehicle_id = int(match.group(1))
                if method == "GET":
                    with store.connect(self.db_path) as conn:
                        return 200, {"services": store.list_services(conn, vehicle_id)}
                if method == "POST":
                    data = self._body(body)
                    with store.connect(self.db_path) as conn:
                        service_id = store.add_service(
                            conn,
                            vehicle_id,
                            data.get("date"),
                            data.get("odometer_km"),
                            data.get("cost"),
                            data.get("notes", ""),
                        )
                        rows = store.list_services(conn, vehicle_id)
                        return 201, {"service": next(r for r in rows if r["id"] == service_id)}
                return 405, {"error": f"{method} is not allowed on {route}"}

            match = SUMMARY.match(route)
            if match:
                if method != "GET":
                    return 405, {"error": f"{method} is not allowed on {route}"}
                interval = query.get("interval_km", [store.DEFAULT_SERVICE_INTERVAL_KM])[0]
                with store.connect(self.db_path) as conn:
                    return 200, store.summary(conn, int(match.group(1)), int(interval))

            return 404, {"error": f"no route for {route}"}

        except store.NotFound as error:
            return 404, {"error": str(error)}
        except store.InvalidInput as error:
            return 400, {"error": str(error)}
        except (TypeError, ValueError) as error:
            return 400, {"error": str(error)}

    @staticmethod
    def _body(body):
        if body is None or body == b"" or body == "":
            return {}
        if isinstance(body, dict):
            return body
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise store.InvalidInput("the request body is not valid JSON") from None
        if not isinstance(data, dict):
            raise store.InvalidInput("the request body must be a JSON object")
        return data


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _run(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            status, payload = app.handle(method, self.path, body)
            raw = json.dumps(payload, indent=2).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def log_message(self, fmt, *args):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    return Handler


def serve(db_path="service_log.sqlite3", host="127.0.0.1", port=8000):
    app = App(db_path)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"service log on http://{host}:{server.server_port} (database {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    serve(*sys.argv[1:2])
