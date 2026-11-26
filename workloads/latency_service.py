"""A minimal HTTP service standing in for a real latency-sensitive
service, plus a load-generating client that measures p50/p99 response
time while a batch job runs alongside it. Deliberately dependency-light
(stdlib http.server + urllib only) so it runs the same way in every
environment without extra install steps.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # silence default per-request access log
        pass

    def do_GET(self):
        # A little real CPU work per request, standing in for actual
        # request handling (serialization, templating, etc.).
        total = 0.0
        for i in range(20_000):
            total += (i * 1.0001) ** 0.5
        body = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _join_cgroup(cgroup_path: str) -> None:
    with open(os.path.join(cgroup_path, "cgroup.procs"), "w") as f:
        f.write(str(os.getpid()))


def serve(port: int, cgroup_path: str | None) -> None:
    if cgroup_path:
        _join_cgroup(cgroup_path)
        print(f"Joined cgroup: {cgroup_path}")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Latency-sensitive service on http://127.0.0.1:{port}, pid={os.getpid()}")
    server.serve_forever()


def load_generate(port: int, duration: float, rate_per_sec: float) -> dict:
    """Hit the service at a fixed rate and return p50/p99 latency (ms)."""
    latencies = []
    interval = 1.0 / rate_per_sec
    end = time.monotonic() + duration
    url = f"http://127.0.0.1:{port}/"
    while time.monotonic() < end:
        start = time.perf_counter()
        try:
            urllib.request.urlopen(url, timeout=2).read()
            latencies.append((time.perf_counter() - start) * 1000)
        except Exception:
            latencies.append(2000.0)  # a failed/timed-out request counts as a bad sample
        time.sleep(max(0.0, interval - (time.perf_counter() - start)))
    if not latencies:
        return {"p50_ms": 0.0, "p99_ms": 0.0, "count": 0}
    latencies.sort()
    return {
        "p50_ms": round(statistics.median(latencies), 2),
        "p99_ms": round(latencies[max(0, int(len(latencies) * 0.99) - 1)], 2),
        "count": len(latencies),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Latency-sensitive demo service")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cgroup-path", default=None)
    args = parser.parse_args()
    serve(args.port, args.cgroup_path)


if __name__ == "__main__":
    main()
