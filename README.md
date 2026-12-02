# Bot Track Record

A forward record of every paper-trading bot I run, measured against simply holding SPY.
Dashboard: `docs/index.html` (GitHub Pages, served from `docs/`).

| Bot | Status | Started | Starting money | Rules |
|---|---|---|---|---|
| Original Bot | live | 2026-11-24 | $2,500 | four market types (trend x volatility), one buy rule per type on S&P 500 stocks, pauses after sharp drops |
| Fully optimized bot | live | 2026-12 | $4,000 | same market types, tuned settings, 20% buys, idle money in SPY above its 200-day average, market-on-close orders |
| Stacked core bot | live, experiment | 2026-12 | $4,000 | 35% SSO / 17.5% IEF / 17.5% GLD / 30% QQQ, core reset quarterly, split yearly |
| Judgment bot | live, experiment | 2026-12 | $4,000 | no rules: a language model reads news and filings daily and decides, inside hard limits |
| RSI dip bot | retired 2026-11-25 | 2026-11-17 | $500 | 2-day RSI dip buying (below 10, sell above 55 or -10%); kept so nothing that traded is hidden |

All trading is on Alpaca **paper** accounts: simulated fills at real prices, no real money. Not investment advice.
The research that led to these bots, including every design that failed, is in [STUDY.md](STUDY.md).

## Why this record can be trusted

1. **Published before the fill.** Each bot's GitHub Actions run pushes its book to this repository right after it
   sends its orders. Orders sent after the close fill at the next open; market-on-close orders are sent about 40
   minutes before the close. `bots/<bot>/book.json` lists the orders still waiting to fill and when they were published.
2. **Independent timestamps.** Every publication writes `proofs/<time>-<bot>.sha256`, the SHA-256 of each file just
   published, and stamps it with [OpenTimestamps](https://opentimestamps.org) (anchored in the Bitcoin blockchain).
   A rewritten git history cannot backdate an order that has a proof.
3. **Everything stays.** Losing and retired bots are never removed. Fees (IBKR Pro Tiered) are in every number.

### Check it yourself

```bash
pip install opentimestamps-client
ots verify proofs/<time>-original.sha256.ots      # proves the fingerprint existed at that time
git show <commit>:bots/original/orders.csv | sha256sum   # compare with the line in the .sha256 file
```

## Files

| Path | What |
|---|---|
| `bots/<bot>/equity.csv` | account value each session, with SPY's close and fees paid so far |
| `bots/<bot>/orders.csv` | every order: sent (`note=submitted`), then filled; `order_ref` is a hash of the broker's order id |
| `bots/<bot>/trades.csv` | closed trades (stock bots) |
| `bots/<bot>/config.json` | the bot's settings in force at each run; any change shows in the history |
| `bots/<bot>/book.json` | cash, positions and orders waiting to fill, with the time they were published |
| `bots/<bot>/decisions.jsonl` | Judgment bot only: each day's decision with the model's reasoning, published before the orders are sent |
| `proofs/` | fingerprints and OpenTimestamps proofs |
| `docs/data.json` | numbers the dashboard reads, rebuilt by `.github/workflows/build.yml` |
| `publish.py`, `ci/publish.sh` | the publishing code the bots run |

## How the numbers are worked out

- **Benchmark:** the bot's starting money put into SPY at the close of its first session, dividends reinvested,
  one IBKR fee paid.
- **After German tax:** 26.375% (Abgeltungsteuer + Soli, no church tax) on the gain if everything were sold today.
  SPY is treated as an equity ETF (30% Teilfreistellung); the bots get no exemption. The €1,000 allowance and the
  Vorabpauschale are left out.
- **Sharpe and t-value** (daily returns, annualised) are shown only after 60 sessions. Anything under 12 months is
  mostly noise.
