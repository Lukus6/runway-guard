"""Decision engine: diagnose -> plan -> simulate -> verify.

All scores, labels and decisions computed here are Runway Guard's own,
not CoinGecko fields. Market inputs come from the CoinGecko API;
authority inputs are cross-checked against Solana RPC where available.

Exitability model
-----------------
For a constant-product pool whose total reserve is L USD, the quote side
is roughly L/2. Selling tokens worth x USD at spot into that pool yields
about (L/2) * x / (L/2 + x) before fees, so the price-impact haircut is
x / (L/2 + x). This is an approximation, stated as such in every report;
it is deliberately conservative for concentrated-liquidity pools near the
current tick and optimistic far from it, which is why tranches are also
capped by a share of 24h volume.
"""
from __future__ import annotations

import math
from typing import Optional

from .models import Finding, Plan, Policy, Position, Tranche


def quote_reserve_usd(pos: Position) -> Optional[float]:
    if pos.pool_liquidity_usd and pos.pool_liquidity_usd > 0:
        return pos.pool_liquidity_usd / 2.0
    return None


def impact_pct(pos: Position, gross_usd: float) -> Optional[float]:
    q = quote_reserve_usd(pos)
    if q is None or gross_usd <= 0:
        return None
    return 100.0 * gross_usd / (q + gross_usd)


def proceeds_usd(pos: Position, gross_usd: float, fee_pct: float) -> float:
    """Estimated stablecoin proceeds of one clip, after impact and fees."""
    q = quote_reserve_usd(pos)
    if q is None:
        # No pool data: assume a punitive 15% haircut rather than pretending.
        gross = gross_usd * 0.85
    else:
        gross = q * gross_usd / (q + gross_usd)
    return gross * (1.0 - fee_pct / 100.0)


def max_clip_usd(pos: Position, policy: Policy) -> float:
    """Largest single clip respecting the impact cap and the volume cap."""
    caps: list[float] = []
    q = quote_reserve_usd(pos)
    if q is not None:
        i = policy.max_impact_pct / 100.0
        caps.append(q * i / (1.0 - i))
    if pos.volume_24h_usd and pos.volume_24h_usd > 0:
        caps.append(pos.volume_24h_usd * policy.daily_volume_cap_pct / 100.0)
    if not caps:
        return max(50.0, (pos.value_usd or 0.0) * 0.02)
    return max(25.0, min(caps))


def days_to_exit(pos: Position, policy: Policy) -> Optional[float]:
    if not pos.valued:
        return None
    clip = max_clip_usd(pos, policy)
    return pos.value_usd / clip if clip > 0 else None


def risk_score(pos: Position) -> float:
    """0 (calm) .. 100 (exit first). Our own heuristic, inputs cited."""
    if pos.is_stable:
        return 0.0
    score = 0.0
    if pos.mint_authority:
        score += 25.0
    if pos.freeze_authority:
        score += 20.0
    if pos.gt_score is not None:
        score += max(0.0, (70.0 - pos.gt_score)) * 0.4
    else:
        score += 10.0
    if pos.top10_holder_pct is not None:
        score += max(0.0, pos.top10_holder_pct - 30.0) * 0.35
    if pos.valued and pos.pool_liquidity_usd:
        ratio = pos.value_usd / pos.pool_liquidity_usd
        score += min(25.0, ratio * 60.0)
    elif pos.valued:
        score += 15.0
    if pos.change_24h_pct is not None and pos.change_24h_pct < -15:
        score += 8.0
    return min(100.0, score)


def totals(positions: list[Position]) -> dict:
    valued = [p for p in positions if p.valued]
    total = sum(p.value_usd for p in valued)
    stable = sum(p.value_usd for p in valued if p.is_stable)
    unvalued = [p for p in positions if not p.valued]
    hhi = 0.0
    if total > 0:
        hhi = sum((p.value_usd / total) ** 2 for p in valued)
    return {
        "total_usd": total,
        "stable_usd": stable,
        "stable_pct": (100.0 * stable / total) if total else 0.0,
        "valued_count": len(valued),
        "unvalued_count": len(unvalued),
        "hhi": hhi,
    }


def diagnose(positions: list[Position], policy: Policy) -> list[Finding]:
    t = totals(positions)
    total, stable = t["total_usd"], t["stable_usd"]
    findings: list[Finding] = []
    if total <= 0:
        return [Finding("critical", "EMPTY", "No valued holdings",
                        "Nothing in this wallet could be valued.")]
    runway = stable / policy.monthly_burn_usd if policy.monthly_burn_usd else math.inf
    if runway < policy.target_runway_months:
        findings.append(Finding(
            "critical", "RUNWAY",
            f"Stable runway is {runway:.1f} months, policy wants {policy.target_runway_months:.0f}",
            f"${stable:,.0f} in stables against ${policy.monthly_burn_usd:,.0f}/month burn. "
            f"Shortfall to target: ${max(0.0, policy.monthly_burn_usd * policy.target_runway_months - stable):,.0f}.",
            evidence=["wallet balances (CoinGecko API)"]))
    if t["stable_pct"] < policy.min_stable_pct:
        findings.append(Finding(
            "warn", "STABLE_SHARE",
            f"Stables are {t['stable_pct']:.1f}% of treasury, policy floor is {policy.min_stable_pct:.0f}%",
            "A drawdown in the volatile sleeve would force selling into thin pools.",
            evidence=["wallet balances (CoinGecko API)"]))
    for p in sorted((x for x in positions if x.valued), key=lambda x: -x.value_usd):
        pct = 100.0 * p.value_usd / total
        if pct > policy.max_single_pct and not p.is_stable:
            findings.append(Finding(
                "critical" if pct > policy.max_single_pct * 1.5 else "warn",
                "CONCENTRATION",
                f"{p.symbol} is {pct:.1f}% of the treasury",
                f"${p.value_usd:,.0f} in one volatile asset; policy cap is {policy.max_single_pct:.0f}%.",
                symbol=p.symbol, evidence=p.sources))
        if p.mint_authority:
            findings.append(Finding(
                "warn", "MINT_AUTHORITY",
                f"{p.symbol} mint authority is still live",
                f"Authority {p.mint_authority[:8]}… can mint new supply and dilute this position.",
                symbol=p.symbol, evidence=p.sources))
        if p.freeze_authority:
            findings.append(Finding(
                "warn", "FREEZE_AUTHORITY",
                f"{p.symbol} freeze authority is still live",
                f"Authority {p.freeze_authority[:8]}… can freeze token accounts, including this wallet's.",
                symbol=p.symbol, evidence=p.sources))
        if p.gt_score is not None and p.gt_score < 50 and not p.is_stable:
            findings.append(Finding(
                "warn", "GT_SCORE",
                f"{p.symbol} GT Score is {p.gt_score:.0f}/100",
                "CoinGecko's trust score for this token is in the bottom half.",
                symbol=p.symbol, evidence=p.sources))
        if p.valued and p.pool_liquidity_usd and not p.is_stable:
            ratio = p.value_usd / p.pool_liquidity_usd
            if ratio > 0.20:
                d = days_to_exit(p, policy)
                findings.append(Finding(
                    "critical" if ratio > 0.5 else "warn",
                    "EXITABILITY",
                    f"{p.symbol} position is {ratio * 100:.0f}% of its pool liquidity",
                    f"${p.value_usd:,.0f} held vs ${p.pool_liquidity_usd:,.0f} pool reserve. "
                    f"At ≤{policy.max_impact_pct:.1f}% impact per clip, a full exit takes "
                    f"about {d:.1f} clips/days. Spot value is not exit value.",
                    symbol=p.symbol, evidence=p.sources))
        if p.top10_holder_pct is not None and p.top10_holder_pct > 50 and not p.is_stable:
            findings.append(Finding(
                "warn", "HOLDER_CONCENTRATION",
                f"Top 10 wallets hold {p.top10_holder_pct:.0f}% of {p.symbol}",
                "A single holder exiting ahead of this treasury can erase the pool.",
                symbol=p.symbol, evidence=p.sources))
    for p in positions:
        if not p.valued and p.balance > 0:
            findings.append(Finding(
                "info", "UNVALUED",
                f"{p.symbol} could not be valued",
                f"{p.balance:,.4g} units with no reliable price — possible look-alike or dead token. "
                "Excluded from every total in this report.",
                symbol=p.symbol, evidence=p.sources))
    order = {"critical": 0, "warn": 1, "info": 2}
    return sorted(findings, key=lambda f: order[f.severity])


def _tail_schedule(tail: list[Position], policy: Policy) -> dict:
    rows = []
    for p in sorted(tail, key=lambda x: -risk_score(x)):
        clip = max_clip_usd(p, policy)
        days = math.ceil(p.value_usd / clip) if clip else None
        # Full-exit proceeds if sold clip by clip at the impact cap.
        full, left = 0.0, p.value_usd
        while left > 0.01:
            c = min(left, clip)
            full += proceeds_usd(p, c, policy.swap_fee_pct)
            left -= c
        rows.append({"symbol": p.symbol, "spot_usd": round(p.value_usd, 2),
                     "clip_usd": round(clip, 2), "days": days,
                     "est_exit_proceeds_usd": round(full, 2),
                     "haircut_pct": round(100 * (1 - full / p.value_usd), 1)
                     if p.value_usd else None})
    return {"positions": rows,
            "spot_usd": round(sum(r["spot_usd"] for r in rows), 2),
            "est_exit_proceeds_usd": round(
                sum(r["est_exit_proceeds_usd"] for r in rows), 2)}


def _sell_rank(pos: Position, total: float, policy: Policy) -> float:
    pct = 100.0 * (pos.value_usd or 0) / total if total else 0.0
    excess = max(0.0, pct - policy.max_single_pct)
    return excess * 2.0 + risk_score(pos)


def build_plan(positions: list[Position], policy: Policy) -> Plan:
    t = totals(positions)
    total, stable = t["total_usd"], t["stable_usd"]
    target = min(total, max(policy.min_stable_pct / 100.0 * total,
                             policy.monthly_burn_usd * policy.target_runway_months))
    need = max(0.0, target - stable)
    plan = Plan(target_stable_usd=target, raise_needed_usd=need)
    if need <= 0:
        plan.notes.append("Policy already satisfied; no sales planned.")
        return plan

    # Two lanes. Lane A raises runway from positions that can actually be
    # exited in clips; Lane B schedules the trapped tail separately and
    # never counts it toward the runway target.
    volatile = [p for p in positions if p.valued and not p.is_stable]
    candidates = [p for p in volatile if max_clip_usd(p, policy) >= 2_000]
    tail = [p for p in volatile if p not in candidates and risk_score(p) >= 35]
    candidates.sort(key=lambda p: -_sell_rank(p, total, policy))
    plan.tail_exit = _tail_schedule(tail, policy)
    if tail:
        trapped = sum(p.value_usd for p in tail)
        plan.notes.append(
            f"Lane B (trapped tail): {', '.join(p.symbol for p in tail)} "
            f"hold ${trapped:,.0f} spot value that cannot exit in "
            f"≥$2,000 clips at ≤{policy.max_impact_pct:.1f}% impact; "
            "scheduled separately below and excluded from the runway math.")

    # Agent loop: plan -> simulate proceeds -> if short, gross up and replan.
    gross_target = need * 1.02
    for iteration in range(1, 6):
        plan.iterations = iteration
        plan.tranches = []
        remaining = gross_target
        day_cursor: dict[str, int] = {}
        for p in candidates:
            if remaining <= 0:
                break
            sell = min(p.value_usd, remaining)
            clip_cap = max_clip_usd(p, policy)
            left = sell
            day = day_cursor.get(p.mint, 1)
            while left > 0.01:
                clip = min(left, clip_cap)
                imp = impact_pct(p, clip)
                plan.tranches.append(Tranche(
                    day=day, symbol=p.symbol, mint=p.mint,
                    gross_usd=round(clip, 2),
                    est_proceeds_usd=round(proceeds_usd(p, clip, policy.swap_fee_pct), 2),
                    est_impact_pct=round(imp, 3) if imp is not None else -1.0,
                    est_fee_usd=round(clip * policy.swap_fee_pct / 100.0, 2)))
                left -= clip
                day += 1
            day_cursor[p.mint] = day
            remaining -= sell
        if plan.proceeds_usd >= need:
            break
        shortfall = need - plan.proceeds_usd
        sellable = sum(p.value_usd for p in candidates)
        if plan.gross_usd >= sellable - 0.01:
            plan.feasible = False
            plan.notes.append(
                f"Even selling the whole volatile sleeve nets about "
                f"${plan.proceeds_usd:,.0f}, short of the ${need:,.0f} target. "
                "Policy target is unreachable from this treasury alone.")
            break
        gross_target += shortfall * 1.05
    plan.tranches.sort(key=lambda x: (x.day, -x.gross_usd))
    if plan.feasible and plan.tranches:
        plan.notes.append(
            f"{len(plan.tranches)} clips over {plan.days} day(s); each clip respects "
            f"≤{policy.max_impact_pct:.1f}% estimated impact and "
            f"≤{policy.daily_volume_cap_pct:.0f}% of 24h volume where data exists.")
    return plan


def post_plan_state(positions: list[Position], plan: Plan, policy: Policy) -> dict:
    t = totals(positions)
    sold: dict[str, float] = {}
    for tr in plan.tranches:
        sold[tr.mint] = sold.get(tr.mint, 0.0) + tr.gross_usd
    after: list[Position] = []
    for p in positions:
        if p.valued and p.mint in sold:
            q = Position(**{**p.__dict__})
            q.value_usd = max(0.0, p.value_usd - sold[p.mint])
            after.append(q)
        elif p.valued:
            after.append(p)
    stable_after = t["stable_usd"] + plan.proceeds_usd
    total_after = sum(p.value_usd for p in after if not p.is_stable) + stable_after
    biggest = max((p for p in after if not p.is_stable and p.value_usd > 0),
                  key=lambda p: p.value_usd, default=None)
    return {
        "stable_usd": round(stable_after, 2),
        "total_usd": round(total_after, 2),
        "stable_pct": round(100.0 * stable_after / total_after, 1) if total_after else 0.0,
        "runway_months": round(stable_after / policy.monthly_burn_usd, 1)
        if policy.monthly_burn_usd else None,
        "largest_volatile": ({"symbol": biggest.symbol,
                              "pct": round(100.0 * biggest.value_usd / total_after, 1)}
                             if biggest and total_after else None),
        "execution_cost_usd": round(plan.gross_usd - plan.proceeds_usd, 2),
    }
