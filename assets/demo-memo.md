# Treasury guard memo — demo-treasury (fixture, not a real wallet)

Mode: **demo** · Data by CoinGecko API · paper plan, nothing signed.

## Where the treasury stands
- Total valued: $1,377,192 across 10 positions (2 unvalued, excluded).
- Stables: $108,150 (7.9%) = 4.3 months of burn at $25,000/month.

## Findings (worst first)
- **[critical] Stable runway is 4.3 months, policy wants 12** — $108,150 in stables against $25,000/month burn. Shortfall to target: $191,850.
- **[critical] MEW position is 73% of its pool liquidity** — $69,920 held vs $96,000 pool reserve. At ≤1.0% impact per clip, a full exit takes about 144.2 clips/days. Spot value is not exit value.
- **[warn] Stables are 7.9% of treasury, policy floor is 40%** — A drawdown in the volatile sleeve would force selling into thin pools.
- **[warn] MEW mint authority is still live** — Authority 9xQeWvG8… can mint new supply and dilute this position.
- **[warn] MEW GT Score is 44/100** — CoinGecko's trust score for this token is in the bottom half.
- **[warn] Top 10 wallets hold 58% of MEW** — A single holder exiting ahead of this treasury can erase the pool.
- **[warn] PNUT freeze authority is still live** — Authority 7xKXtg2C… can freeze token accounts, including this wallet's.
- **[warn] PNUT position is 33% of its pool liquidity** — $59,640 held vs $180,000 pool reserve. At ≤1.0% impact per clip, a full exit takes about 65.6 clips/days. Spot value is not exit value.
- **[warn] Top 10 wallets hold 55% of PNUT** — A single holder exiting ahead of this treasury can erase the pool.
- **[info] USDC could not be valued** — 2.5e+05 units with no reliable price — possible look-alike or dead token. Excluded from every total in this report.
- **[info] TAIL could not be valued** — 8.4e+06 units with no reliable price — possible look-alike or dead token. Excluded from every total in this report.

## Rebalance plan (simulated, not executed)
Raise $442,727 into stables: sell $451,581 gross in 57 clips over 29 day(s), estimated proceeds $446,013 after impact and fees (1 simulation iteration(s)).

| Day | Sell | Gross | Est. proceeds | Est. impact |
|---|---|---|---|---|
| 1 | WIF | $15,657 | $15,461 | 1.00% |
| 1 | BONK | $12,121 | $11,970 | 1.00% |
| 1 | POPCAT | $2,071 | $2,045 | 1.00% |
| 2 | WIF | $15,657 | $15,461 | 1.00% |
| 2 | BONK | $12,121 | $11,970 | 1.00% |
| 2 | POPCAT | $2,071 | $2,045 | 1.00% |
| 3 | WIF | $15,657 | $15,461 | 1.00% |
| 3 | BONK | $12,121 | $11,970 | 1.00% |
| 3 | POPCAT | $2,071 | $2,045 | 1.00% |
| 4 | WIF | $15,657 | $15,461 | 1.00% |
| 4 | BONK | $12,121 | $11,970 | 1.00% |
| 4 | POPCAT | $2,071 | $2,045 | 1.00% |
| 5 | WIF | $15,657 | $15,461 | 1.00% |
| 5 | BONK | $12,121 | $11,970 | 1.00% |
| 5 | POPCAT | $2,071 | $2,045 | 1.00% |
| 6 | WIF | $15,657 | $15,461 | 1.00% |
| 6 | BONK | $12,121 | $11,970 | 1.00% |
| 6 | POPCAT | $2,071 | $2,045 | 1.00% |
| 7 | WIF | $15,657 | $15,461 | 1.00% |
| 7 | BONK | $12,121 | $11,970 | 1.00% |
| … | 37 more clips in JSON | | | |
- Lane B (trapped tail): MEW, PNUT hold $129,560 spot value that cannot exit in ≥$2,000 clips at ≤1.0% impact; scheduled separately below and excluded from the runway math.
- 57 clips over 29 day(s); each clip respects ≤1.0% estimated impact and ≤10% of 24h volume where data exists.

## Lane B — trapped tail (excluded from runway math)
Spot $129,560 would net about $127,947 exited clip by clip:
- MEW: spot $69,920, clips of $485 over ~145 days, est. proceeds $69,049 (1.2% haircut).
- PNUT: spot $59,640, clips of $909 over ~66 days, est. proceeds $58,898 (1.2% haircut).

## After the plan (simulated)
- Stables $554,163 (40.4%), runway 22.2 months.
- Largest volatile position: JUP at 24.4%.
- Total execution cost (impact + fees): $5,568.

_Paper plan only. No transactions are signed or sent. Impact figures are constant-product estimates, not quotes. Scores and decisions are Runway Guard's own, not CoinGecko fields._
