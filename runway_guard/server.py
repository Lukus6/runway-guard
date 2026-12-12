"""Zero-dependency HTTP server + CLI. Data by CoinGecko API."""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .agent import RunwayGuard
from .models import Policy

STATIC = Path(__file__).parent / "static" / "index.html"


def load_dotenv(path: str = ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def policy_from(q: dict) -> Policy:
    def f(name, default):
        try:
            return float(q.get(name, [default])[0])
        except (TypeError, ValueError):
            return default
    return Policy(
        monthly_burn_usd=f("burn", 25_000),
        target_runway_months=f("runway", 12),
        min_stable_pct=f("min_stable", 40),
        max_single_pct=f("max_single", 35),
        max_impact_pct=f("max_impact", 1.0),
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep judge terminal clean
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self._send(200, STATIC.read_bytes(), "text/html; charset=utf-8")
        elif u.path == "/api/run":
            q = parse_qs(u.query)
            wallet = (q.get("wallet", [""])[0] or "").strip() or None
            try:
                result = RunwayGuard().run(wallet, policy_from(q))
                self._send(200, json.dumps(result).encode(),
                           "application/json")
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}).encode(),
                           "application/json")
        elif u.path == "/health":
            self._send(200, b'{"ok": true}', "application/json")
        else:
            self._send(404, b"not found", "text/plain")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="runway-guard")
    ap.add_argument("--wallet", help="Solana treasury wallet (live mode needs COINGECKO_API_KEY)")
    ap.add_argument("--burn", type=float, default=25_000, help="monthly burn USD")
    ap.add_argument("--runway", type=float, default=12, help="target runway months")
    ap.add_argument("--json", action="store_true", help="print JSON instead of memo")
    ap.add_argument("--serve", type=int, metavar="PORT", help="serve the web UI")
    args = ap.parse_args(argv)
    load_dotenv()
    if args.serve:
        print(f"Runway Guard UI on http://127.0.0.1:{args.serve} "
              f"({'live key set' if os.environ.get('COINGECKO_API_KEY') else 'demo fixture mode'})")
        ThreadingHTTPServer(("127.0.0.1", args.serve), Handler).serve_forever()
        return 0
    result = RunwayGuard().run(
        args.wallet, Policy(monthly_burn_usd=args.burn,
                            target_runway_months=args.runway))
    print(json.dumps(result, indent=2) if args.json else result["memo_md"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
