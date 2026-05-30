#!/usr/bin/env python3
"""Standalone BSC token screener CLI for use as an AI agent skill.

Usage:
    python3 screener_cli.py --token 0xADDRESS [--rpc https://...] [--json]

Exit codes:
    0 = token passed all checks
    1 = token failed / skipped
    2 = usage error
"""
import argparse
import json
import sys
import time


def _goplus(token: str) -> dict:
    import requests
    try:
        r = requests.get(
            "https://api.gopluslabs.io/api/v1/token_security/56",
            params={"contract_addresses": token.lower()},
            timeout=10,
        )
        r.raise_for_status()
        result = r.json().get("result", {})
        return result.get(token.lower()) or result.get(token) or {}
    except Exception:
        return {}


def _dexscreener(token: str) -> dict:
    import requests
    try:
        r = requests.get(
            f"https://api.dexscreener.com/latest/dex/tokens/{token}",
            timeout=8,
        )
        r.raise_for_status()
        pairs = [p for p in (r.json().get("pairs") or []) if p.get("chainId") == "bsc"]
        if not pairs:
            return {}
        pair = max(pairs, key=lambda p: float((p.get("volume") or {}).get("h24", 0) or 0))
        pc = pair.get("priceChange", {})
        txns = pair.get("txns", {})
        h1 = txns.get("h1", {})
        h24 = txns.get("h24", {})
        return {
            "symbol": (pair.get("baseToken") or {}).get("symbol", ""),
            "name": (pair.get("baseToken") or {}).get("name", ""),
            "price_usd": float(pair.get("priceUsd", 0) or 0),
            "liquidity_usd": float((pair.get("liquidity") or {}).get("usd", 0) or 0),
            "volume_h1": float((pair.get("volume") or {}).get("h1", 0) or 0),
            "volume_h24": float((pair.get("volume") or {}).get("h24", 0) or 0),
            "price_change_h1": float(pc.get("h1", 0) or 0),
            "price_change_h24": float(pc.get("h24", 0) or 0),
            "buys_h1": int(h1.get("buys", 0) or 0),
            "sells_h1": int(h1.get("sells", 0) or 0),
            "buys_h24": int(h24.get("buys", 0) or 0),
            "sells_h24": int(h24.get("sells", 0) or 0),
            "pair_created_at": pair.get("pairCreatedAt", 0),
        }
    except Exception:
        return {}


def _binance_listed(symbol: str) -> tuple[bool, float]:
    import requests
    if not symbol:
        return False, 0.0
    try:
        r = requests.get(
            "https://api.binance.com/api/v3/ticker/24hr",
            params={"symbol": f"{symbol.upper()}USDT"},
            timeout=5,
        )
        if r.status_code == 200:
            vol = float(r.json().get("quoteVolume", 0))
            return True, vol
        return False, 0.0
    except Exception:
        return False, 0.0


def _has_code(token: str, rpc: str) -> bool:
    import requests
    try:
        r = requests.post(rpc, json={
            "jsonrpc": "2.0", "method": "eth_getCode",
            "params": [token, "latest"], "id": 1,
        }, timeout=5)
        code = r.json().get("result", "0x")
        return len(code) > 4
    except Exception:
        return True  # assume safe if RPC unreachable


def screen(token: str, rpc: str = "https://bsc.publicnode.com",
           min_liq: float = 15000, min_vol_h1: float = 1000,
           max_concentration: float = 0.50, min_holders: int = 50,
           min_score: float = 40, max_tax: float = 0.15,
           require_verified: bool = False) -> dict:

    result = {
        "token": token,
        "symbol": "",
        "name": "",
        "passed": False,
        "score": 0.0,
        "skip_reason": "",
        "checks": {},
        "pair_data": {},
    }

    # 1. Address format
    if not (token.startswith("0x") and len(token) == 42):
        result["skip_reason"] = "invalid_address"
        return result

    # 2. Contract code
    if not _has_code(token, rpc):
        result["skip_reason"] = "unsafe"
        return result

    # 3–12. GoPlus security
    sec = _goplus(token)
    if sec:
        if str(sec.get("is_honeypot", "1")) == "1":
            result["skip_reason"] = "honeypot"
            return result
        result["score"] += 20

        buy_tax = float(sec.get("buy_tax", 0) or 0)
        sell_tax = float(sec.get("sell_tax", 0) or 0)
        result["checks"]["buy_tax"] = buy_tax
        result["checks"]["sell_tax"] = sell_tax
        if buy_tax > max_tax or sell_tax > max_tax:
            result["skip_reason"] = f"high_tax:buy={buy_tax:.0%}sell={sell_tax:.0%}"
            return result
        if buy_tax == 0 and sell_tax == 0:
            result["score"] += 5

        if str(sec.get("is_mintable", "0")) == "1":
            result["skip_reason"] = "mintable"
            return result
        result["score"] += 5

        if str(sec.get("is_blacklisted", "0")) == "1":
            result["skip_reason"] = "blacklist_function"
            return result
        result["score"] += 5

        verified = str(sec.get("is_open_source", "0")) == "1"
        result["checks"]["verified"] = verified
        if verified:
            result["score"] += 10
        elif require_verified:
            result["skip_reason"] = "not_verified"
            return result

        result["checks"]["owner_renounced"] = str(sec.get("owner_address", "x")) in (
            "0x0000000000000000000000000000000000000000", "")
        result["checks"]["creator_pct"] = float(sec.get("creator_percent", 0) or 0)

    else:
        result["score"] += 15  # GoPlus unavailable, skip with reduced score

    # DexScreener
    pair = _dexscreener(token)
    result["pair_data"] = pair
    result["symbol"] = pair.get("symbol", "")
    result["name"] = pair.get("name", "")

    liquidity = pair.get("liquidity_usd", 0.0)
    if liquidity < min_liq:
        result["skip_reason"] = f"low_liquidity:{liquidity:.0f}"
        return result
    result["score"] += 15
    if liquidity >= 50000:
        result["score"] += 5
    if liquidity >= 200000:
        result["score"] += 5

    pair_age_ms = pair.get("pair_created_at", 0) or 0
    pair_age_s = (time.time() * 1000 - pair_age_ms) / 1000 if pair_age_ms else 9999
    token_is_new = pair_age_s < 600

    volume_h1 = pair.get("volume_h1", 0.0)
    if not token_is_new and volume_h1 < min_vol_h1:
        result["skip_reason"] = f"low_volume:{volume_h1:.0f}"
        return result
    result["score"] += 15
    if volume_h1 >= 10000:
        result["score"] += 5

    buys_h1 = pair.get("buys_h1", 0)
    sells_h1 = pair.get("sells_h1", 0)
    total = buys_h1 + sells_h1
    if total > 0:
        buy_ratio = buys_h1 / total
        result["checks"]["buy_ratio"] = round(buy_ratio, 3)
        if buy_ratio < 0.2:
            result["skip_reason"] = f"dump_pattern:buy_ratio={buy_ratio:.2f}"
            return result
        if buy_ratio >= 0.6:
            result["score"] += 5

    if sec:
        holders = sec.get("holders", [])
        dead = {"0x0000000000000000000000000000000000000000",
                "0x000000000000000000000000000000000000dead"}
        real = [h for h in holders if h.get("address", "").lower() not in dead]
        conc = sum(float(h.get("percent", 0)) for h in real[:10]) if real else 1.0
        conc = min(conc, 1.0)
        result["checks"]["concentration_top10"] = round(conc, 4)
        if conc > max_concentration:
            result["skip_reason"] = f"concentrated:{conc:.1%}"
            return result
        result["score"] += 10
        if conc <= 0.30:
            result["score"] += 5

        holder_count = int(sec.get("holder_count", 0))
        result["checks"]["holder_count"] = holder_count
        if 0 < holder_count < min_holders:
            result["skip_reason"] = f"few_holders:{holder_count}"
            return result
        if holder_count >= 200:
            result["score"] += 5

    # Binance listing bonus
    listed, binance_vol = _binance_listed(result["symbol"])
    result["checks"]["binance_listed"] = listed
    result["checks"]["binance_volume_24h"] = binance_vol
    if listed:
        result["score"] += 15

    if result["score"] < min_score:
        result["skip_reason"] = f"low_score:{result['score']:.0f}"
        return result

    result["passed"] = True
    return result


def main():
    parser = argparse.ArgumentParser(description="BSC token screener")
    parser.add_argument("--token", required=True, help="Token contract address (0x...)")
    parser.add_argument("--rpc", default="https://bsc.publicnode.com", help="BSC RPC URL")
    parser.add_argument("--min-liq", type=float, default=15000)
    parser.add_argument("--min-vol", type=float, default=1000)
    parser.add_argument("--max-concentration", type=float, default=0.50)
    parser.add_argument("--min-holders", type=int, default=50)
    parser.add_argument("--min-score", type=float, default=40)
    parser.add_argument("--max-tax", type=float, default=0.15)
    parser.add_argument("--require-verified", action="store_true")
    args = parser.parse_args()

    result = screen(
        token=args.token,
        rpc=args.rpc,
        min_liq=args.min_liq,
        min_vol_h1=args.min_vol,
        max_concentration=args.max_concentration,
        min_holders=args.min_holders,
        min_score=args.min_score,
        max_tax=args.max_tax,
        require_verified=args.require_verified,
    )

    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
