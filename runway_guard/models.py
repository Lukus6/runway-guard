from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
WSOL_MINT = "So11111111111111111111111111111111111111112"
NATIVE_SOL = "11111111111111111111111111111111"
STABLE_MINTS = {USDC_MINT, USDT_MINT}
STABLE_SYMBOLS = {"USDC", "USDT", "PYUSD", "USDS", "USDG"}


@dataclass
class Position:
    mint: str
    symbol: str
    name: str = ""
    balance: float = 0.0
    price_usd: Optional[float] = None
    value_usd: Optional[float] = None
    change_24h_pct: Optional[float] = None
    pool_liquidity_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    gt_score: Optional[float] = None
    mint_authority: Optional[str] = None
    freeze_authority: Optional[str] = None
    top10_holder_pct: Optional[float] = None
    pnl_usd: Optional[float] = None
    sources: list[str] = field(default_factory=list)

    @property
    def is_stable(self) -> bool:
        return self.mint in STABLE_MINTS or self.symbol.upper() in STABLE_SYMBOLS

    @property
    def valued(self) -> bool:
        return self.value_usd is not None and self.value_usd > 0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["is_stable"] = self.is_stable
        return d


@dataclass
class Policy:
    monthly_burn_usd: float = 25_000.0
    target_runway_months: float = 12.0
    min_stable_pct: float = 40.0
    max_single_pct: float = 35.0
    max_impact_pct: float = 1.0
    daily_volume_cap_pct: float = 10.0
    swap_fee_pct: float = 0.25


@dataclass
class Finding:
    severity: str  # critical | warn | info
    code: str
    title: str
    detail: str
    symbol: str = ""
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Tranche:
    day: int
    symbol: str
    mint: str
    gross_usd: float
    est_proceeds_usd: float
    est_impact_pct: float
    est_fee_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Plan:
    target_stable_usd: float
    raise_needed_usd: float
    tranches: list[Tranche] = field(default_factory=list)
    iterations: int = 0
    feasible: bool = True
    notes: list[str] = field(default_factory=list)
    tail_exit: dict = field(default_factory=dict)

    @property
    def gross_usd(self) -> float:
        return sum(t.gross_usd for t in self.tranches)

    @property
    def proceeds_usd(self) -> float:
        return sum(t.est_proceeds_usd for t in self.tranches)

    @property
    def days(self) -> int:
        return max((t.day for t in self.tranches), default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_stable_usd": round(self.target_stable_usd, 2),
            "raise_needed_usd": round(self.raise_needed_usd, 2),
            "gross_usd": round(self.gross_usd, 2),
            "est_proceeds_usd": round(self.proceeds_usd, 2),
            "days": self.days,
            "iterations": self.iterations,
            "feasible": self.feasible,
            "notes": self.notes,
            "tail_exit": self.tail_exit,
            "tranches": [t.to_dict() for t in self.tranches],
        }
