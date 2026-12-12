"""MCP server (stdio, JSON-RPC 2.0) exposing Runway Guard as agent tools.

Tools: audit_treasury, plan_rebalance. Read-only; paper plans only.
Data by CoinGecko API.
"""
from __future__ import annotations

import json
import sys

from .agent import RunwayGuard
from .models import Policy
from .server import load_dotenv

TOOLS = [
    {
        "name": "audit_treasury",
        "description": ("Audit a Solana treasury wallet: concentration, "
                        "stablecoin runway, mint/freeze authority risk and "
                        "per-position exitability through DEX pools. "
                        "Omit wallet for the labelled demo treasury."),
        "inputSchema": {"type": "object", "properties": {
            "wallet": {"type": "string"},
            "monthly_burn_usd": {"type": "number", "default": 25000},
            "target_runway_months": {"type": "number", "default": 12}}},
    },
    {
        "name": "plan_rebalance",
        "description": ("Simulate a tranche rebalance into stables that "
                        "respects per-clip price-impact and volume caps. "
                        "Paper plan only; nothing is signed or sent."),
        "inputSchema": {"type": "object", "properties": {
            "wallet": {"type": "string"},
            "monthly_burn_usd": {"type": "number", "default": 25000},
            "max_impact_pct": {"type": "number", "default": 1.0}}},
    },
]


def handle(req: dict, guard: RunwayGuard) -> dict | None:
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "runway-guard", "version": "0.1.0"}}}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params", {})
        args = params.get("arguments", {}) or {}
        policy = Policy(
            monthly_burn_usd=float(args.get("monthly_burn_usd", 25_000)),
            target_runway_months=float(args.get("target_runway_months", 12)),
            max_impact_pct=float(args.get("max_impact_pct", 1.0)))
        result = guard.run(args.get("wallet") or None, policy)
        if params.get("name") == "plan_rebalance":
            payload = {"plan": result["plan"], "post_plan": result["post_plan"],
                       "mode": result["mode"],
                       "attribution": result["attribution"]}
        else:
            payload = {k: result[k] for k in
                       ("mode", "wallet", "attribution", "totals",
                        "runway_months_now", "findings", "positions")}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text",
                         "text": json.dumps(payload, indent=2)}]}}
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": f"unknown method {method}"}}


def main() -> int:
    load_dotenv()
    guard = RunwayGuard()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line), guard)
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32603, "message": str(e)}}
        if resp is not None:
            print(json.dumps(resp), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
