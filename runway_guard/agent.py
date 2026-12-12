"""The agent loop: observe -> diagnose -> plan -> simulate -> verify -> memo.

Every number in the memo is traceable: market inputs cite the CoinGecko
endpoint (or the demo fixture), authority inputs cite Solana RPC where
cross-checked, and computed figures cite the model in engine.py.
"""
from __future__ import annotations

import time
from typing import Optional

from . import engine
from .clients import CoinGecko, SolanaRPC
from .fixtures import DEMO_WALLET_LABEL, demo_positions
from .models import Policy, Position


class RunwayGuard:
    def __init__(self, cg: Optional[CoinGecko] = None,
                 rpc: Optional[SolanaRPC] = None):
        self.cg = cg or CoinGecko()
        self.rpc = rpc or SolanaRPC()
        self.log: list[dict] = []

    def _step(self, phase: str, detail: str) -> None:
        self.log.append({"t": round(time.time(), 3), "phase": phase,
                         "detail": detail})

    # -- observe ----------------------------------------------------------
    def observe(self, wallet: Optional[str]) -> tuple[list[Position], str, dict]:
        meta: dict = {"mode": "demo", "wallet": DEMO_WALLET_LABEL,
                      "rpc": None, "cg_calls": []}
        if wallet and self.cg.live:
            self._step("observe", f"CoinGecko wallet balances for {wallet[:8]}…")
            positions = self.cg.wallet_balances(wallet)
            meta.update(mode="live", wallet=wallet)
            valued = sorted((p for p in positions if p.valued),
                            key=lambda p: -p.value_usd)[:12]
            for p in valued:
                if not p.is_stable:
                    self.cg.enrich_token(p)
            pnl = self.cg.wallet_pnl(wallet)
            for p in positions:
                if p.mint in pnl:
                    p.pnl_usd = pnl[p.mint]
            self._step("observe",
                       f"{len(positions)} holdings, {len(valued)} enriched, "
                       f"{len(pnl)} PnL rows")
        else:
            if wallet and not self.cg.live:
                self._step("observe",
                           "wallet given but no COINGECKO_API_KEY; "
                           "falling back to labelled demo fixture")
            positions = demo_positions()
            self._step("observe", f"demo fixture: {len(positions)} holdings")
        meta["cg_calls"] = list(self.cg.calls)
        return positions, meta["mode"], meta

    def verify_onchain(self, wallet: Optional[str],
                       positions: list[Position]) -> dict:
        """Cross-check against Solana RPC. Read-only; failures are reported,
        never hidden."""
        out: dict = {"rpc_url": self.rpc.url, "checked": False}
        if not wallet:
            out["reason"] = "demo fixture mode; RPC cross-check runs in live mode"
            return out
        try:
            if wallet:
                out["sol_balance"] = self.rpc.sol_balance(wallet)
                out["token_accounts"] = self.rpc.token_account_count(wallet)
            checked = []
            for p in sorted((x for x in positions if x.valued and not x.is_stable),
                            key=lambda x: -x.value_usd)[:5]:
                if len(p.mint) < 32:  # fixture mints are not real accounts
                    continue
                ma, fa = self.rpc.mint_authorities(p.mint)
                checked.append({"symbol": p.symbol, "mint": p.mint,
                                "rpc_mint_authority": ma,
                                "rpc_freeze_authority": fa,
                                "coingecko_mint_authority": p.mint_authority,
                                "agree": (ma is None) == (p.mint_authority is None)})
                if ma and not p.mint_authority:
                    p.mint_authority = ma
                    p.sources.append("Solana RPC getAccountInfo (mint account)")
                if fa and not p.freeze_authority:
                    p.freeze_authority = fa
                    p.sources.append("Solana RPC getAccountInfo (mint account)")
            out["authority_checks"] = checked
            out["checked"] = True
            self._step("verify",
                       f"Solana RPC: {len(checked)} mint authorities cross-checked")
        except Exception as e:
            out["error"] = str(e)
            self._step("verify", f"Solana RPC unavailable: {e}")
        out["rpc_calls"] = list(self.rpc.calls)
        return out

    # -- full run ---------------------------------------------------------
    def run(self, wallet: Optional[str] = None,
            policy: Optional[Policy] = None) -> dict:
        policy = policy or Policy()
        self.log = []
        positions, mode, meta = self.observe(wallet)
        meta["rpc"] = self.verify_onchain(wallet if mode == "live" else None,
                                          positions)
        t = engine.totals(positions)
        runway = (t["stable_usd"] / policy.monthly_burn_usd
                  if policy.monthly_burn_usd else None)
        self._step("diagnose",
                   f"total ${t['total_usd']:,.0f}, stables "
                   f"{t['stable_pct']:.1f}%, runway "
                   f"{runway:.1f} months" if runway is not None else "diagnose")
        findings = engine.diagnose(positions, policy)
        plan = engine.build_plan(positions, policy)
        self._step("plan",
                   f"raise ${plan.raise_needed_usd:,.0f} via "
                   f"{len(plan.tranches)} clips over {plan.days} day(s), "
                   f"{plan.iterations} simulation iteration(s)")
        after = engine.post_plan_state(positions, plan, policy)
        self._step("simulate",
                   f"post-plan stables {after['stable_pct']}%, runway "
                   f"{after['runway_months']} months, execution cost "
                   f"${after['execution_cost_usd']:,.0f}")
        result = {
            "agent": "Runway Guard",
            "mode": mode,
            "wallet": meta["wallet"],
            "attribution": "Data by CoinGecko API",
            "policy": policy.__dict__,
            "totals": {k: (round(v, 4) if isinstance(v, float) else v)
                       for k, v in t.items()},
            "runway_months_now": round(runway, 1) if runway is not None else None,
            "positions": [
                {**p.to_dict(),
                 "weight_pct": round(100 * p.value_usd / t["total_usd"], 2)
                 if p.valued and t["total_usd"] else None,
                 "risk_score": round(engine.risk_score(p), 1),
                 "days_to_exit": (round(engine.days_to_exit(p, policy), 1)
                                  if engine.days_to_exit(p, policy) else None)}
                for p in sorted(positions,
                                key=lambda x: -(x.value_usd or 0))],
            "findings": [f.to_dict() for f in findings],
            "plan": plan.to_dict(),
            "post_plan": after,
            "onchain_verification": meta["rpc"],
            "decision_log": self.log,
            "disclaimer": ("Paper plan only. No transactions are signed or sent. "
                           "Impact figures are constant-product estimates, "
                           "not quotes. Scores and decisions are Runway "
                           "Guard's own, not CoinGecko fields."),
        }
        result["memo_md"] = render_memo(result)
        return result


def _money(v: Optional[float]) -> str:
    return f"${v:,.0f}" if v is not None else "—"


def render_memo(r: dict) -> str:
    lines = [
        f"# Treasury guard memo — {r['wallet']}",
        "",
        f"Mode: **{r['mode']}** · {r['attribution']} · paper plan, nothing signed.",
        "",
        "## Where the treasury stands",
        f"- Total valued: {_money(r['totals']['total_usd'])} across "
        f"{r['totals']['valued_count']} positions "
        f"({r['totals']['unvalued_count']} unvalued, excluded).",
        f"- Stables: {_money(r['totals']['stable_usd'])} "
        f"({r['totals']['stable_pct']:.1f}%) = {r['runway_months_now']} months "
        f"of burn at {_money(r['policy']['monthly_burn_usd'])}/month.",
        "",
        "## Findings (worst first)",
    ]
    for f in r["findings"]:
        lines.append(f"- **[{f['severity']}] {f['title']}** — {f['detail']}")
    plan = r["plan"]
    lines += ["", "## Rebalance plan (simulated, not executed)"]
    if plan["tranches"]:
        lines.append(
            f"Raise {_money(plan['raise_needed_usd'])} into stables: sell "
            f"{_money(plan['gross_usd'])} gross in {len(plan['tranches'])} clips "
            f"over {plan['days']} day(s), estimated proceeds "
            f"{_money(plan['est_proceeds_usd'])} after impact and fees "
            f"({plan['iterations']} simulation iteration(s)).")
        lines += ["", "| Day | Sell | Gross | Est. proceeds | Est. impact |",
                  "|---|---|---|---|---|"]
        for tr in plan["tranches"][:20]:
            imp = f"{tr['est_impact_pct']:.2f}%" if tr["est_impact_pct"] >= 0 else "n/a"
            lines.append(f"| {tr['day']} | {tr['symbol']} | "
                         f"{_money(tr['gross_usd'])} | "
                         f"{_money(tr['est_proceeds_usd'])} | {imp} |")
        if len(plan["tranches"]) > 20:
            lines.append(f"| … | {len(plan['tranches']) - 20} more clips in JSON | | | |")
    else:
        lines.append("No sales needed; policy already satisfied.")
    for n in plan["notes"]:
        lines.append(f"- {n}")
    tail = plan.get("tail_exit") or {}
    if tail.get("positions"):
        lines += ["", "## Lane B — trapped tail (excluded from runway math)",
                  f"Spot {_money(tail['spot_usd'])} would net about "
                  f"{_money(tail['est_exit_proceeds_usd'])} exited clip by clip:"]
        for row in tail["positions"]:
            lines.append(
                f"- {row['symbol']}: spot {_money(row['spot_usd'])}, clips of "
                f"{_money(row['clip_usd'])} over ~{row['days']} days, est. "
                f"proceeds {_money(row['est_exit_proceeds_usd'])} "
                f"({row['haircut_pct']}% haircut).")
    a = r["post_plan"]
    lines += ["", "## After the plan (simulated)",
              f"- Stables {_money(a['stable_usd'])} ({a['stable_pct']}%), "
              f"runway {a['runway_months']} months.",
              f"- Largest volatile position: "
              f"{a['largest_volatile']['symbol']} at {a['largest_volatile']['pct']}%."
              if a["largest_volatile"] else "- No volatile positions left.",
              f"- Total execution cost (impact + fees): "
              f"{_money(a['execution_cost_usd'])}.",
              "", f"_{r['disclaimer']}_"]
    return "\n".join(lines) + "\n"
