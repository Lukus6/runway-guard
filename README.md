# Runway Guard

**Spot value is not exit value.** Runway Guard is an autonomous guard agent
for Solana treasuries that hold long-tail tokens. It audits concentration,
stablecoin runway, mint/freeze authority risk and — the part spot prices
hide — whether each position can actually be *exited* through its DEX pool.
Then it plans a tranche rebalance into stables, simulates it, verifies the
post-plan state, and writes a memo in which every number cites its source.

Built 12 Dec 2026 for the Superteam × CoinGecko **Long Tail** hackathon,
**AI Agents** track. Data by CoinGecko API.

![Overview](assets/screenshot-1.png)

## The problem

A DAO or startup treasury on Solana often holds a long tail of memecoins and
small-cap tokens next to its stables. Dashboards show spot value. They do
not show that a $70k position sitting in a $96k pool cannot be sold this
month at anything near spot, that the mint authority is still live, or that
stable runway is 4.3 months against a 12-month policy. Runway Guard is the
agent that checks this on a schedule and proposes a sized, simulated plan
before a drawdown forces a fire sale.

## What the agent does

1. **Observe** — wallet balances, token info (GT Score, mint/freeze
   authority, holder distribution), top-pool liquidity/volume and wallet
   PnL from the CoinGecko API.
2. **Verify onchain** — cross-checks SOL balance, token-account count and
   mint/freeze authorities directly against Solana JSON-RPC by parsing SPL
   mint accounts. Read-only; no keys, no signing.
3. **Diagnose** — runway vs policy, concentration, live authorities,
   holder concentration, exitability (position vs pool reserve, days to
   exit at a capped impact per clip), unvalued look-alike tokens excluded
   from every total.
4. **Plan (two lanes)** — Lane A raises runway from positions that can
   actually exit in clips, each clip capped by estimated price impact
   (constant-product model) and by a share of 24h volume. Lane B schedules
   the trapped tail separately and never counts it toward the runway
   target.
5. **Simulate & self-correct** — estimates proceeds after impact and fees;
   if proceeds fall short of target it grosses up and replans (bounded
   loop), and if the policy target is unreachable it says so instead of
   faking a plan.
6. **Report** — web UI, CLI memo (Markdown), JSON, and an MCP server so
   other agents can call `audit_treasury` / `plan_rebalance` as tools.

![Positions](assets/screenshot-2.png)
![Plan](assets/screenshot-3.png)

Demo run (fixture data, labelled): treasury $1,377,192, stables 7.9%,
runway 4.3 months → 57 clips over 29 days → stables 40.4%, runway
22.2 months, simulated execution cost $5,568. Full output:
[`assets/demo-memo.md`](assets/demo-memo.md),
[`assets/demo-run.json`](assets/demo-run.json),
video [`assets/demo.mp4`](assets/demo.mp4) (83s).

## Setup

Zero dependencies — Python 3.10+ standard library only.

```bash
git clone <this-repo> && cd runway-guard

# 1) Demo mode (no key, deterministic fixture, labelled everywhere)
python3 app.py                 # CLI memo
python3 app.py --serve 8791    # web UI at http://127.0.0.1:8791

# 2) Live mode
cp .env.example .env           # put your CoinGecko Analyst key in .env
python3 app.py --wallet <SOLANA_TREASURY_WALLET> --burn 25000
python3 app.py --serve 8791    # then paste the wallet in the UI

# 3) Tests
python3 -m unittest discover -s tests -v

# 4) MCP server (stdio) for other agents
python3 -m runway_guard.mcp_server
```

## How CoinGecko API is used

CoinGecko data is the product's core input; without it there is no audit.
Analyst-plan REST endpoints (base `https://pro-api.coingecko.com/api/v3`,
header `x-cg-pro-api-key`, key read from `.env` only, never logged):

| Endpoint | What it drives |
|---|---|
| `GET /onchain/wallets/{address}/balances?networks=solana` | holdings, prices, values, 24h change, pool liquidity; null `value_usd` flags unvalued look-alikes |
| `GET /onchain/networks/solana/tokens/{address}/info` | GT Score, mint/freeze authority, top-10 holder share |
| `GET /onchain/networks/solana/tokens/{address}?include=top_pools` | deepest pool reserve + 24h volume → exitability and clip sizing |
| `GET /onchain/wallets/{address}/pnl?networks=solana` | realised/unrealised PnL per token |

Attribution: "Data by CoinGecko API" appears in the UI, CLI memo, JSON and
video. Scores, labels and decisions computed by Runway Guard are its own,
not CoinGecko fields, and are labelled as such.

## How Solana is used

- **Onchain data**: all token/pool/wallet data is Solana-network data via
  the CoinGecko onchain API (network id `solana`).
- **Direct chain verification**: the agent reads the wallet's SOL balance
  and token accounts, and parses SPL mint accounts (mint/freeze authority
  COptions) over Solana JSON-RPC (`getBalance`,
  `getTokenAccountsByOwner`, `getAccountInfo`), cross-checking the
  CoinGecko authority fields against chain state. Disagreements are
  reported, and chain state wins.
- **No custody**: read-only. The rebalance is a paper plan with simulated
  proceeds; nothing is signed, sent, or traded. A multisig (e.g. Squads)
  can execute the clip schedule after human approval.

## Model honesty

- Impact uses a constant-product approximation: selling x USD into a pool
  with reserve L yields about (L/2)·x/(L/2+x) before fees. It is an
  estimate, not a quote, and clips are additionally capped by 24h volume.
- Positions with no pool data get a punitive 15% haircut assumption rather
  than a pretend price.
- Demo mode uses a deterministic fixture treasury and says so in every
  output. Live numbers only appear with a real key and wallet.

## Layout

```
app.py                        entry point (CLI + --serve)
runway_guard/
  agent.py                    observe→diagnose→plan→simulate→verify loop + memo
  engine.py                   exitability model, findings, two-lane planner
  clients.py                  CoinGecko REST + Solana JSON-RPC (read-only)
  fixtures.py                 labelled demo treasury
  server.py                   zero-dependency HTTP UI/API
  mcp_server.py               MCP tools: audit_treasury, plan_rebalance
  static/index.html           web UI
tests/test_runway_guard.py    15 tests, mocked transports
tools/make_assets.py          regenerates screenshots + demo video
assets/                       screenshots, demo.mp4, demo memo/JSON
```

## License

MIT. Data by CoinGecko API.
