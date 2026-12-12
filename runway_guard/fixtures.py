"""Deterministic demo treasury used when no CoinGecko API key is set.

Every figure here is a fixture, labelled as such in the UI and reports.
It exists so a judge can run the full agent loop with zero setup; it is
never presented as live market data.
"""
from __future__ import annotations

from .models import USDC_MINT, USDT_MINT, WSOL_MINT, Position

SRC = "demo fixture (no API key set)"


def demo_positions() -> list[Position]:
    rows = [
        # mint, symbol, name, balance, price, value, chg24h, liquidity, vol24h,
        # gt, mint_auth, freeze_auth, top10%
        (USDC_MINT, "USDC", "USD Coin", 86_400, 1.0, 86_400, 0.0,
         48_000_000, 9_400_000, 99, None, None, 18),
        (USDT_MINT, "USDT", "Tether USD", 21_750, 1.0, 21_750, 0.0,
         31_000_000, 6_100_000, 98, None, None, 22),
        (WSOL_MINT, "SOL", "Wrapped SOL", 1_240, 212.40, 263_376, -3.8,
         92_000_000, 41_000_000, 99, None, None, 9),
        ("JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "JUP", "Jupiter",
         412_000, 0.812, 334_544, -6.2, 6_800_000, 1_900_000, 88, None, None, 31),
        ("EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm", "WIF", "dogwifhat",
         148_000, 1.94, 287_120, -11.4, 3_100_000, 980_000, 74, None, None, 38),
        ("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "BONK", "Bonk",
         4_900_000_000, 0.0000312, 152_880, -8.9, 2_400_000, 760_000, 71,
         None, None, 42),
        ("7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr", "POPCAT", "Popcat",
         96_500, 0.612, 59_058, -17.6, 410_000, 118_000, 63, None, None, 47),
        ("MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5", "MEW", "cat in a dogs world",
         38_000_000, 0.00184, 69_920, -4.1, 96_000, 21_000, 44,
         "9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin", None, 58),
        ("2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump", "PNUT", "Peanut the Squirrel",
         210_000, 0.284, 59_640, -22.3, 180_000, 64_000, 52, None,
         "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU", 55),
        ("orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE", "ORCA", "Orca",
         18_400, 2.31, 42_504, 1.8, 1_250_000, 210_000, 85, None, None, 34),
        ("LookAlike1111111111111111111111111111111111", "USDC", "USD Coin (unverified)",
         250_000, None, None, None, None, None, None, None, None, None),
        ("DeadTail11111111111111111111111111111111111", "TAIL", "Dead Tail Token",
         8_400_000, None, None, None, None, None, 12, None, None, 91),
    ]
    out = []
    for (mint, sym, name, bal, price, value, chg, liq, vol, gt,
         ma, fa, top10) in rows:
        out.append(Position(
            mint=mint, symbol=sym, name=name, balance=bal, price_usd=price,
            value_usd=value, change_24h_pct=chg, pool_liquidity_usd=liq,
            volume_24h_usd=vol, gt_score=gt, mint_authority=ma,
            freeze_authority=fa, top10_holder_pct=top10, sources=[SRC]))
    return out


DEMO_WALLET_LABEL = "demo-treasury (fixture, not a real wallet)"
