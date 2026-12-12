"""CoinGecko API client (Analyst plan) and Solana JSON-RPC verifier.

Data by CoinGecko API. The API key is read from the environment only and
is never logged, returned, or written to disk by this module.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

from .models import NATIVE_SOL, Position, WSOL_MINT

Transport = Callable[[str, dict, Optional[bytes]], tuple[int, bytes]]


def _urllib_transport(url: str, headers: dict, body: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class CoinGecko:
    """REST client. Pro base + x-cg-pro-api-key when a key is present."""

    def __init__(self, api_key: Optional[str] = None,
                 transport: Transport = _urllib_transport):
        self.api_key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY", "")
        self.transport = transport
        self.base = ("https://pro-api.coingecko.com/api/v3" if self.api_key
                     else "https://api.coingecko.com/api/v3")
        self.calls: list[str] = []

    @property
    def live(self) -> bool:
        return bool(self.api_key)

    def get(self, path: str, params: Optional[dict] = None) -> Any:
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"accept": "application/json", "User-Agent": "runway-guard/0.1"}
        if self.api_key:
            headers["x-cg-pro-api-key"] = self.api_key
        self.calls.append(path)
        for attempt in range(3):
            status, raw = self.transport(url, headers, None)
            if status == 429 and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if status != 200:
                raise RuntimeError(f"CoinGecko {path} -> HTTP {status}: {raw[:200]!r}")
            return json.loads(raw)
        raise RuntimeError(f"CoinGecko {path} -> rate limited")

    # -- endpoints used by the agent -------------------------------------
    def wallet_balances(self, wallet: str) -> list[Position]:
        """GET /onchain/wallets/{address}/balances?networks=solana (Analyst+)."""
        data = self.get(f"/onchain/wallets/{wallet}/balances",
                        {"networks": "solana"})
        rows = data.get("data") or data.get("balances") or []
        out: list[Position] = []
        for row in rows:
            a = row.get("attributes", row)
            mint = a.get("address") or a.get("token_address") or ""
            if mint == NATIVE_SOL:
                mint = WSOL_MINT
            out.append(Position(
                mint=mint,
                symbol=(a.get("symbol") or "?").upper(),
                name=a.get("name") or "",
                balance=float(a.get("balance") or a.get("amount") or 0),
                price_usd=_f(a.get("price_usd")),
                value_usd=_f(a.get("value_usd")),
                change_24h_pct=_f(a.get("price_change_percentage_24h")
                                  or a.get("change_24h")),
                pool_liquidity_usd=_f(a.get("liquidity_usd")
                                      or a.get("pool_liquidity_usd")),
                sources=["CoinGecko GET /onchain/wallets/{address}/balances"],
            ))
        return out

    def enrich_token(self, pos: Position) -> Position:
        """GET /onchain/networks/solana/tokens/{address}/info + top pools."""
        try:
            info = self.get(f"/onchain/networks/solana/tokens/{pos.mint}/info")
            a = (info.get("data") or {}).get("attributes", {})
            pos.gt_score = _f(a.get("gt_score"))
            pos.mint_authority = a.get("mint_authority")
            pos.freeze_authority = a.get("freeze_authority")
            holders = a.get("holders") or {}
            dist = holders.get("distribution_percentage") or {}
            pos.top10_holder_pct = _f(dist.get("top_10"))
            if a.get("symbol"):
                pos.symbol = a["symbol"].upper()
            pos.sources.append(
                "CoinGecko GET /onchain/networks/solana/tokens/{address}/info")
        except Exception as e:  # enrichment is best-effort, never fatal
            pos.sources.append(f"token info unavailable: {e}")
        try:
            tok = self.get(f"/onchain/networks/solana/tokens/{pos.mint}",
                           {"include": "top_pools"})
            included = tok.get("included") or []
            pools = [i.get("attributes", {}) for i in included
                     if i.get("type") == "pool"]
            if pools:
                best = max(pools, key=lambda p: _f(p.get("reserve_in_usd")) or 0)
                pos.pool_liquidity_usd = _f(best.get("reserve_in_usd")) \
                    or pos.pool_liquidity_usd
                vol = best.get("volume_usd") or {}
                pos.volume_24h_usd = _f(vol.get("h24")) or pos.volume_24h_usd
                pos.sources.append(
                    "CoinGecko GET /onchain/networks/solana/tokens/{address}?include=top_pools")
        except Exception as e:
            pos.sources.append(f"top pools unavailable: {e}")
        return pos

    def wallet_pnl(self, wallet: str) -> dict[str, float]:
        """GET /onchain/wallets/{address}/pnl?networks=solana (Analyst+)."""
        try:
            data = self.get(f"/onchain/wallets/{wallet}/pnl",
                            {"networks": "solana"})
        except Exception:
            return {}
        rows = data.get("data") or []
        out = {}
        for row in rows:
            a = row.get("attributes", row)
            mint = a.get("address") or a.get("token_address")
            pnl = _f(a.get("total_pnl_usd") or a.get("realized_pnl_usd"))
            if mint and pnl is not None:
                out[mint] = pnl
        return out


def _f(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


class SolanaRPC:
    """Read-only Solana JSON-RPC. No keys, no signing, no transactions."""

    def __init__(self, url: Optional[str] = None,
                 transport: Transport = _urllib_transport):
        self.url = url or os.environ.get(
            "SOLANA_RPC_URL", "https://solana-rpc.publicnode.com")
        self.transport = transport
        self.calls: list[str] = []

    def call(self, method: str, params: list) -> Any:
        self.calls.append(method)
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                           "params": params}).encode()
        status, raw = self.transport(
            self.url, {"Content-Type": "application/json"}, body)
        if status != 200:
            raise RuntimeError(f"Solana RPC {method} -> HTTP {status}")
        data = json.loads(raw)
        if "error" in data:
            raise RuntimeError(f"Solana RPC {method} -> {data['error']}")
        return data["result"]

    def sol_balance(self, wallet: str) -> float:
        return self.call("getBalance", [wallet])["value"] / 1e9

    def token_account_count(self, wallet: str) -> int:
        res = self.call("getTokenAccountsByOwner", [
            wallet,
            {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
            {"encoding": "jsonParsed"}])
        return len(res.get("value", []))

    def mint_authorities(self, mint: str) -> tuple[Optional[str], Optional[str]]:
        """Parse the SPL mint account directly from chain.

        Layout: mint_authority COption<Pubkey> (4 + 32 bytes), supply u64,
        decimals u8, is_initialized bool, freeze_authority COption<Pubkey>.
        """
        import base64
        res = self.call("getAccountInfo", [mint, {"encoding": "base64"}])
        value = res.get("value")
        if not value:
            return None, None
        raw = base64.b64decode(value["data"][0])
        if len(raw) < 82:
            return None, None

        def opt_pubkey(off: int) -> Optional[str]:
            tag = int.from_bytes(raw[off:off + 4], "little")
            if tag == 0:
                return None
            return b58encode(raw[off + 4:off + 36])

        return opt_pubkey(0), opt_pubkey(46)


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * pad + out
