---
name: bsc-token-screener
description: >
  Multi-layer BSC token security screener. Use when the user wants to evaluate,
  screen, check, or audit a BNB Chain token address before trading or investing.
  Runs honeypot detection, tax analysis, supply concentration, holder count,
  liquidity, volume, and Binance listing checks in a single pipeline.
  Returns a pass/fail decision with a composite score (0–100) and per-check details.
metadata:
  version: 1.0.0
  author: community
  chain: bsc
  requires_auth: false
---

# BSC Token Screener

Screen any BNB Chain token address through a 10-layer security and quality
pipeline before trading. No API keys required — all data sources are free.

## Data Sources

| Source | Purpose | Auth |
|--------|---------|------|
| GoPlus Security API | Honeypot, taxes, mintable, blacklist, holders, concentration | None |
| DexScreener | Liquidity, 1h volume, buy/sell ratio, pair age | None |
| Binance Public API | CEX listing check + 24h volume bonus | None |
| On-chain (BSC RPC) | Contract code existence | None |

## Quick Start

```bash
python3 screener_cli.py --token 0xTOKEN_ADDRESS
```

**Output:**
```json
{
  "token": "0x...",
  "symbol": "TOKEN",
  "passed": true,
  "score": 75,
  "skip_reason": "",
  "checks": {
    "buy_tax": 0.0,
    "sell_tax": 0.0,
    "concentration_top10": 0.23,
    "holder_count": 412,
    "verified": true,
    "buy_ratio": 0.68,
    "binance_listed": false,
    "binance_volume_24h": 0
  },
  "pair_data": {
    "liquidity_usd": 48200,
    "volume_h1": 3100,
    "price_usd": 0.00042
  }
}
```

## Screening Pipeline

Checks run in order. The pipeline short-circuits on the first failure.

| # | Check | Source | Blocks | Score |
|---|-------|--------|--------|-------|
| 1 | Valid address format | local | yes | — |
| 2 | Contract has deployed code | BSC RPC | yes | — |
| 3 | Honeypot detection | GoPlus | yes | +20 |
| 4 | Buy/sell tax ≤ 15% | GoPlus | yes | +5 if 0% |
| 5 | No mint function | GoPlus | yes | +5 |
| 6 | No blacklist function | GoPlus | yes | +5 |
| 7 | Min liquidity ($15k default) | DexScreener | yes | +15–25 |
| 8 | Min 1h volume ($1k, waived <10min) | DexScreener | yes | +15–20 |
| 9 | Buy ratio ≥ 20% | DexScreener | yes | +5 |
| 10 | Top-10 holders < 50% supply | GoPlus | yes | +10–15 |
| 11 | Min holder count (50 default) | GoPlus | yes | +5 |
| 12 | Open source / verified | GoPlus | optional | +10 |
| 13 | Binance listing | Binance API | no (bonus) | +15 |

**Minimum passing score** (default): 40

## Skip Reasons

| Reason | Meaning |
|--------|---------|
| `invalid_address` | Not a valid EVM address |
| `unsafe` | No contract code at address |
| `honeypot` | GoPlus flags as honeypot |
| `high_tax` | Buy or sell tax > 15% |
| `mintable` | Creator can inflate supply |
| `blacklist_function` | Contract can block wallets from selling |
| `low_liquidity:<amount>` | Liquidity below minimum |
| `low_volume:<amount>` | 1h volume below minimum (token > 10min old) |
| `dump_pattern:buy_ratio=X` | < 20% of txns are buys |
| `concentrated:<pct>` | Top-10 holders own > 50% of supply |
| `few_holders:<count>` | Fewer than 50 holders |
| `not_verified` | Contract unverified (only if REQUIRE_VERIFIED=true) |
| `low_score:<score>` | Passed all checks but composite score < MIN_SCORE |

## Thresholds (all configurable)

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MIN_LIQ` | 15000 | Minimum liquidity in USD |
| `MIN_VOLUME_H1` | 1000 | Minimum 1h volume in USD |
| `MAX_CONCENTRATION` | 0.50 | Max top-10 holder share (0–1) |
| `MIN_HOLDERS` | 50 | Minimum holder count |
| `MIN_SCORE` | 40 | Minimum composite score to buy |
| `MAX_TAX` | 0.15 | Max buy or sell tax (0–1) |
| `REQUIRE_VERIFIED` | false | Require verified contract source |

## Agent Instructions

When the user asks to screen, check, evaluate, or audit a BSC token:

1. Extract the token address from the user's message (0x... format, 42 chars)
2. Run: `python3 screener_cli.py --token <address>`
3. Parse the JSON output and present a clear summary:
   - **PASS** → show score, symbol, key metrics (liquidity, volume, holders)
   - **FAIL** → show skip reason in plain English with the specific value that failed

### Response format (PASS)
```
✅ TOKEN passed screening (score: 75/100)

Liquidity: $48,200 | 1h Volume: $3,100 | Holders: 412
Buy ratio: 68% | Tax: 0% buy / 0% sell
Top-10 concentration: 23% | Contract verified: yes
Binance listed: no
```

### Response format (FAIL)
```
❌ TOKEN failed: mintable

The contract has a mint function — the creator can inflate the token supply at any time.
```

### Never do
- Do NOT proceed to buy/trade based solely on a PASS — this is a screening tool, not a buy signal
- Do NOT ignore a FAIL result or suggest the user override it without understanding the risk
- Do NOT fabricate check results if the script errors — report the error instead
