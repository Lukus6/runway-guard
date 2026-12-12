import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runway_guard import engine
from runway_guard.agent import RunwayGuard
from runway_guard.clients import CoinGecko, SolanaRPC, b58encode
from runway_guard.fixtures import demo_positions
from runway_guard.mcp_server import handle
from runway_guard.models import Policy, Position, USDC_MINT


def pos(symbol, value, liq=None, vol=None, **kw):
    return Position(mint=kw.pop("mint", symbol + "Mint111111111111111111111111111"),
                    symbol=symbol, balance=1, price_usd=value, value_usd=value,
                    pool_liquidity_usd=liq, volume_24h_usd=vol, **kw)


class EngineTest(unittest.TestCase):
    def test_impact_math(self):
        p = pos("AAA", 10_000, liq=200_000)  # quote reserve 100k
        self.assertAlmostEqual(engine.impact_pct(p, 10_000), 100 * 10_000 / 110_000)
        self.assertLess(engine.proceeds_usd(p, 10_000, 0.25), 10_000)

    def test_clip_respects_impact_and_volume_caps(self):
        policy = Policy(max_impact_pct=1.0, daily_volume_cap_pct=10.0)
        p = pos("AAA", 500_000, liq=2_000_000, vol=50_000)
        clip = engine.max_clip_usd(p, policy)
        self.assertLessEqual(clip, 5_000)  # volume cap binds
        self.assertLessEqual(engine.impact_pct(p, clip), 1.0 + 1e-9)

    def test_no_pool_data_punitive_haircut(self):
        p = pos("AAA", 10_000)
        self.assertAlmostEqual(engine.proceeds_usd(p, 10_000, 0), 8_500)

    def test_demo_diagnosis_finds_runway_and_trapped_tail(self):
        findings = engine.diagnose(demo_positions(), Policy())
        codes = {f.code for f in findings}
        self.assertIn("RUNWAY", codes)
        self.assertIn("EXITABILITY", codes)
        self.assertIn("MINT_AUTHORITY", codes)
        self.assertIn("UNVALUED", codes)
        self.assertEqual(findings[0].severity, "critical")

    def test_plan_reaches_target_and_separates_tail(self):
        policy = Policy()
        positions = demo_positions()
        plan = engine.build_plan(positions, policy)
        self.assertTrue(plan.feasible)
        self.assertGreaterEqual(plan.proceeds_usd, plan.raise_needed_usd)
        sold = {t.symbol for t in plan.tranches}
        self.assertNotIn("MEW", sold)   # trapped tail, Lane B
        self.assertNotIn("PNUT", sold)
        tail = {r["symbol"] for r in plan.tail_exit["positions"]}
        self.assertEqual(tail, {"MEW", "PNUT"})
        after = engine.post_plan_state(positions, plan, policy)
        self.assertGreaterEqual(after["stable_pct"], 40.0)
        self.assertGreater(after["runway_months"], 12)

    def test_plan_already_satisfied(self):
        positions = [Position(mint=USDC_MINT, symbol="USDC", balance=500_000,
                              price_usd=1, value_usd=500_000)]
        plan = engine.build_plan(positions, Policy())
        self.assertEqual(plan.tranches, [])
        self.assertEqual(plan.raise_needed_usd, 0)

    def test_infeasible_policy_reported_not_faked(self):
        positions = [
            Position(mint=USDC_MINT, symbol="USDC", balance=1_000,
                     price_usd=1, value_usd=1_000),
            pos("AAA", 5_000, liq=1_000_000, vol=1_000_000),
        ]
        plan = engine.build_plan(positions, Policy(monthly_burn_usd=100_000))
        self.assertFalse(plan.feasible)
        self.assertTrue(any("unreachable" in n for n in plan.notes))

    def test_unvalued_excluded_from_totals(self):
        t = engine.totals(demo_positions())
        self.assertEqual(t["unvalued_count"], 2)
        self.assertEqual(t["valued_count"], 10)


class ClientTest(unittest.TestCase):
    def test_coingecko_balances_parse_and_key_header(self):
        seen = {}

        def transport(url, headers, body):
            seen["url"], seen["headers"] = url, headers
            payload = {"data": [{"attributes": {
                "address": USDC_MINT, "symbol": "usdc", "name": "USD Coin",
                "balance": 100, "price_usd": 1.0, "value_usd": 100.0}}]}
            return 200, json.dumps(payload).encode()

        cg = CoinGecko(api_key="test-key", transport=transport)
        rows = cg.wallet_balances("SomeWallet1111111111111111111111111111111")
        self.assertEqual(rows[0].symbol, "USDC")
        self.assertTrue(rows[0].is_stable)
        self.assertEqual(seen["headers"]["x-cg-pro-api-key"], "test-key")
        self.assertIn("pro-api.coingecko.com", seen["url"])
        self.assertNotIn("test-key", seen["url"])

    def test_coingecko_429_retries(self):
        calls = {"n": 0}

        def transport(url, headers, body):
            calls["n"] += 1
            if calls["n"] < 3:
                return 429, b"{}"
            return 200, b'{"data": []}'

        cg = CoinGecko(api_key="k", transport=transport)
        self.assertEqual(cg.wallet_balances("W"), [])
        self.assertEqual(calls["n"], 3)

    def test_mint_authority_parse(self):
        import base64
        raw = bytearray(82)
        raw[0:4] = (1).to_bytes(4, "little")
        raw[4:36] = bytes(range(32))
        # freeze authority tag 0 at offset 46
        def transport(url, headers, body):
            payload = {"jsonrpc": "2.0", "id": 1, "result": {"value": {
                "data": [base64.b64encode(bytes(raw)).decode(), "base64"]}}}
            return 200, json.dumps(payload).encode()

        rpc = SolanaRPC(url="http://rpc.test", transport=transport)
        ma, fa = rpc.mint_authorities("SomeMint11111111111111111111111111111111")
        self.assertEqual(ma, b58encode(bytes(range(32))))
        self.assertIsNone(fa)

    def test_b58_known_vector(self):
        self.assertEqual(b58encode(b"\x00" * 32), "1" * 32)


class AgentTest(unittest.TestCase):
    def test_demo_run_end_to_end(self):
        r = RunwayGuard(cg=CoinGecko(api_key="")).run()
        self.assertEqual(r["mode"], "demo")
        self.assertEqual(r["attribution"], "Data by CoinGecko API")
        self.assertIn("Lane B", r["memo_md"])
        phases = [s["phase"] for s in r["decision_log"]]
        self.assertEqual(phases, ["observe", "diagnose", "plan", "simulate"])

    def test_wallet_without_key_falls_back_labelled(self):
        r = RunwayGuard(cg=CoinGecko(api_key="")).run("SomeWallet1111111111111111111111111111111")
        self.assertEqual(r["mode"], "demo")

    def test_mcp_tools(self):
        guard = RunwayGuard(cg=CoinGecko(api_key=""))
        init = handle({"method": "initialize", "id": 1}, guard)
        self.assertEqual(init["result"]["serverInfo"]["name"], "runway-guard")
        listed = handle({"method": "tools/list", "id": 2}, guard)
        self.assertEqual(len(listed["result"]["tools"]), 2)
        called = handle({"method": "tools/call", "id": 3, "params": {
            "name": "plan_rebalance", "arguments": {}}}, guard)
        payload = json.loads(called["result"]["content"][0]["text"])
        self.assertIn("tail_exit", payload["plan"])


if __name__ == "__main__":
    unittest.main()
