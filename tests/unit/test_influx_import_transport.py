from concurrent.futures import CancelledError
from gzip import decompress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import time_ns

import pytest

from kai_bridge_inspection.domain.models import TelemetryPoint
from kai_bridge_inspection.settings.influx import InfluxConnection
from kai_bridge_inspection.telemetry.influx_repository import InfluxTelemetryRepository


def test_legacy_import_reuses_connection_and_replays_an_identical_body() -> None:
    requests: list[tuple[int, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            header = self.headers.get("Content-Length")
            assert header is not None
            assert self.headers["Content-Encoding"] == "gzip"
            body = decompress(self.rfile.read(int(header)))
            requests.append((self.client_address[1], body))
            if len(requests) == 1:
                # Simulate a peer closing after reading an ambiguously committed body.
                self.close_connection = True
                return
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            repository = InfluxTelemetryRepository(InfluxConnection(
                f"http://127.0.0.1:{server.server_port}", "dev", "telemetry", "test-token",
            ))
            now = time_ns()
            point = TelemetryPoint(
                now, now + 1, "device", "ACC/X", 1.0, "g", "good", {}, "topic", 0, False, "node_red",
            )
            acknowledged: list[int] = []
            repository.write_legacy_batches(
                ((f"{index:032x}", (point,)) for index in range(11)), acknowledged.append,
            )
            assert acknowledged == [5, 5, 1]
            assert [len(body.splitlines()) for _, body in requests] == [5, 5, 5, 1]
            assert requests[0][1] == requests[1][1]
            assert requests[0][0] != requests[1][0]
            assert requests[1][0] == requests[2][0] == requests[3][0]

            def cancelled_batches():
                for index in range(6):
                    yield f"{index + 100:032x}", (point,)
                raise CancelledError

            acknowledged.clear()
            with pytest.raises(CancelledError):
                repository.write_legacy_batches(cancelled_batches(), acknowledged.append)
            assert acknowledged == [5]
        finally:
            server.shutdown()
            thread.join()
