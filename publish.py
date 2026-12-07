#!/usr/bin/env python3
"""
Public track record of the paper-trading bots.

  python publish.py ingest SLUG STATE_DIR [--repo DIR]
      Run by each bot's own workflow right after it has placed its orders (before they fill).
      Copies the bot's book (and decisions.jsonl, if the bot writes one) into bots/SLUG/ with nothing private in it (Alpaca order ids are replaced by a
      short hash, no keys or account numbers exist in these files), and writes proofs/DATE-SLUG.sha256, a
      fingerprint of what was published that can be timestamped with OpenTimestamps.

  python publish.py build [--repo DIR] [--dividends PAPER_TRADER/data/dividends.csv]
      Rebuilds docs/data.json (read by the dashboard docs/index.html) from bots/*/equity.csv.

Only the standard library is used, so it runs in any workflow without installing anything.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

TAX = 0.26375            # 25% Abgeltungsteuer + 5.5% Soli, no church tax
FUND_EXEMPT = 0.30       # Teilfreistellung for an equity ETF (the SPY benchmark)
MIN_SESSIONS = 60        # Sharpe and t-value are shown only after this many sessions

EQUITY_COLS = ["session", "cash", "positions_value", "equity", "open_positions", "spy_close",
               "fees_paid_total", "dividends_total", "deposits_total"]
ORDER_COLS = ["session", "order_ref", "symbol", "side", "notional", "qty", "status", "filled_qty",
              "filled_avg_price", "filled_at", "fee", "note"]


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def ref(order_id):
    return hashlib.sha256(order_id.encode()).hexdigest()[:12] if order_id else ""


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- ingest

def ingest(slug, state_dir, repo):
    out = os.path.join(repo, "bots", slug)
    os.makedirs(out, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    eq = read_csv(os.path.join(state_dir, "equity.csv"))
    write_csv(os.path.join(out, "equity.csv"), EQUITY_COLS, eq)

    orders = read_csv(os.path.join(state_dir, "orders.csv"))
    for o in orders:
        o["order_ref"] = ref(o.pop("order_id", ""))
    write_csv(os.path.join(out, "orders.csv"), ORDER_COLS, orders)

    trades = read_csv(os.path.join(state_dir, "trades.csv"))
    if trades:
        write_csv(os.path.join(out, "trades.csv"), list(trades[0].keys()), trades)

    divs = read_csv(os.path.join(state_dir, "dividends.csv"))
    if divs:
        write_csv(os.path.join(out, "dividends.csv"), list(divs[0].keys()), divs)

    # A bot whose decisions are made by a language model publishes each decision with its reasoning, before the
    # orders are sent (one JSON object per line: orders, reasoning, what it looked up, what the limits changed).
    dec = os.path.join(state_dir, "decisions.jsonl")
    if os.path.exists(dec):
        with open(dec) as f, open(os.path.join(out, "decisions.jsonl"), "w") as g:
            g.write(f.read())

    # A bot that writes a report on each quarter (STATE_DIR/reports/YYYY-QN.md) publishes them as report-YYYY-QN.md.
    rep = os.path.join(state_dir, "reports")
    if os.path.isdir(rep):
        for name in sorted(os.listdir(rep)):
            if name.endswith(".md"):
                with open(os.path.join(rep, name)) as f, open(os.path.join(out, "report-" + name), "w") as g:
                    g.write(f.read())

    # The settings in force, published with every run so any change shows in the history.
    cfg = os.path.join(os.path.dirname(os.path.abspath(state_dir)), "config.json")
    if os.path.exists(cfg):
        with open(cfg) as f:
            settings = json.load(f)
        with open(os.path.join(out, "config.json"), "w") as f:
            json.dump(settings, f, indent=1, sort_keys=True)

    st = {}
    p = os.path.join(state_dir, "state.json")
    if os.path.exists(p):
        with open(p) as f:
            st = json.load(f)
    pending = [{"order_ref": ref(k), **{f: v.get(f) for f in ("session", "symbol", "side", "qty", "notional") if f in v}}
               for k, v in sorted(st.get("pending", {}).items(), key=lambda kv: (kv[1].get("symbol", ""), kv[0]))]
    positions = {s: round(float(v.get("qty", 0)), 6) for s, v in sorted(st.get("positions", {}).items())}
    book = {"published_at_utc": now, "last_session": st.get("last_session"), "started": st.get("started"),
            "cash": round(float(st.get("cash", 0)), 2) if st else None, "positions": positions,
            "orders_waiting_to_fill": pending}
    bp = os.path.join(out, "book.json")
    if os.path.exists(bp):
        with open(bp) as f:
            old = json.load(f)
        if {**old, "published_at_utc": now} == book:
            book = old          # unchanged: keep the first publication time
    with open(bp, "w") as f:
        json.dump(book, f, indent=1)

    # Fingerprint of everything just published, for an independent timestamp (OpenTimestamps).
    lines = []
    for name in sorted(os.listdir(out)):
        with open(os.path.join(out, name), "rb") as f:
            lines.append(f"{hashlib.sha256(f.read()).hexdigest()}  bots/{slug}/{name}")
    proofs = os.path.join(repo, "proofs")
    os.makedirs(proofs, exist_ok=True)
    earlier = sorted(n for n in os.listdir(proofs) if n.endswith(f"-{slug}.sha256"))
    if earlier:
        with open(os.path.join(proofs, earlier[-1])) as f:
            if f.read().splitlines()[1:] == lines:
                print(f"{slug}: nothing new since {earlier[-1]}")
                return
    proof = os.path.join(proofs, f"{now[:16].replace(':', '')}Z-{slug}.sha256")
    with open(proof, "w") as f:
        f.write(f"# published {now}\n" + "\n".join(lines) + "\n")
    print(f"{slug}: {len(eq)} equity rows, {len(orders)} orders, {len(pending)} waiting to fill -> {out}")
    print(proof)


# ---------------------------------------------------------------- build

def spy_dividends(path):
    d = {}
    for r in read_csv(path) if path else []:
        if r.get("symbol") == "SPY" and num(r.get("rate")):
            d[r["ex_date"]] = d.get(r["ex_date"], 0.0) + float(r["rate"])
    return d


def ibkr_fee(shares, value):
    """IBKR Pro Tiered for US stocks, the same rule the bots use: $0.0035/share, min $0.35, max 1% of value."""
    return min(max(0.0035 * shares, 0.35), 0.01 * value)


def stats(values):
    rets = [b / a - 1 for a, b in zip(values, values[1:]) if a]
    n = len(rets)
    out = {"sessions": n}
    if n >= 2:
        m = sum(rets) / n
        sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
        out["vol_pct"] = round(sd * math.sqrt(252) * 100, 2)
        if n >= MIN_SESSIONS and sd > 0:
            out["sharpe"] = round(m / sd * math.sqrt(252), 2)
            out["t_value"] = round(m / sd * math.sqrt(n), 2)
    peak, dd = -1e18, 0.0
    for v in values:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    out["max_drawdown_pct"] = round(dd * 100, 2)
    return out


def build(repo, div_path):
    with open(os.path.join(repo, "bots.json")) as f:
        bots = json.load(f)
    spy_div = spy_dividends(div_path)
    result = {"built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "tax_rate": TAX, "fund_exemption": FUND_EXEMPT, "min_sessions": MIN_SESSIONS,
              "spy_dividends_included": bool(spy_div), "bots": []}
    for b in bots:
        d = os.path.join(repo, "bots", b["slug"])
        eq = [r for r in read_csv(os.path.join(d, "equity.csv")) if num(r.get("equity")) is not None]
        orders = read_csv(os.path.join(d, "orders.csv"))
        trades = read_csv(os.path.join(d, "trades.csv"))
        book = {}
        if os.path.exists(os.path.join(d, "book.json")):
            with open(os.path.join(d, "book.json")) as f:
                book = json.load(f)
        settings_file = f"bots/{b['slug']}/config.json" if os.path.exists(os.path.join(d, "config.json")) else None
        reports = sorted(n for n in os.listdir(d) if n.startswith("report-") and n.endswith(".md")) if os.path.isdir(d) else []
        entry = {**b, "settings_file": settings_file, "reports": [f"bots/{b['slug']}/{n}" for n in reports], "orders": len(orders), "closed_trades": len(trades), "book": book, "series": []}
        if eq:
            cap = float(b["capital"])
            # SPY with the same money: the start capital bought at the first session's close, each monthly deposit
            # (deposits_total rising) bought at the close of the session it arrived, dividends reinvested, IBKR fees.
            # Returns and risk use a time-weighted index, so deposits never count as gain.
            p0 = num(eq[0]["spy_close"])
            sh = (cap - ibkr_fee(cap / p0, cap)) / p0 if p0 else None
            series, bot_idx, spy_idx = [], [1.0], [1.0]
            prev, prev_dep, prev_bot, prev_spy = eq[0]["session"], num(eq[0].get("deposits_total")) or 0.0, None, None
            for r in eq:
                s, p = r["session"], num(r["spy_close"])
                dep = num(r.get("deposits_total")) or 0.0
                flow = dep - prev_dep if dep > prev_dep else 0.0
                if sh is not None and p:
                    for ex, rate in spy_div.items():
                        if prev < ex <= s:
                            sh += sh * rate / p
                    if flow:
                        sh += (flow - ibkr_fee(flow / p, flow)) / p
                spy_val = sh * p if (sh is not None and p) else None
                bot_val = float(r["equity"])
                if prev_bot:
                    bot_idx.append(bot_idx[-1] * (bot_val - flow) / prev_bot)
                    if spy_val and prev_spy:
                        spy_idx.append(spy_idx[-1] * (spy_val - flow) / prev_spy)
                series.append({"d": s, "bot": bot_val, "spy": round(spy_val, 2) if spy_val else None, "paid_in": round(cap + dep, 2)})
                prev, prev_dep, prev_bot, prev_spy = s, dep, bot_val, spy_val
            last = series[-1]
            bot_v, spy_v, paid = last["bot"], last["spy"], last["paid_in"]
            bot_after = bot_v - TAX * max(0.0, bot_v - paid)
            spy_after = spy_v - TAX * (1 - FUND_EXEMPT) * max(0.0, spy_v - paid) if spy_v else None
            entry.update({
                "series": series, "start": series[0]["d"], "last": last["d"],
                "fees_paid": num(eq[-1].get("fees_paid_total")) or 0.0,
                "paid_in": paid, "deposits": round(paid - cap, 2),
                "bot_value": round(bot_v, 2), "spy_value": spy_v,
                "bot_return_pct": round((bot_idx[-1] - 1) * 100, 2),
                "spy_return_pct": round((spy_idx[-1] - 1) * 100, 2) if spy_v else None,
                "bot_after_tax": round(bot_after, 2), "spy_after_tax": round(spy_after, 2) if spy_after else None,
                "bot_stats": stats(bot_idx),
                "spy_stats": stats(spy_idx),
            })
        result["bots"].append(entry)
    os.makedirs(os.path.join(repo, "docs"), exist_ok=True)
    with open(os.path.join(repo, "docs", "data.json"), "w") as f:
        json.dump(result, f, indent=1)
    for e in result["bots"]:
        print(f"{e['name']}: {e.get('bot_return_pct', 'no data')}% vs SPY {e.get('spy_return_pct', '-')}%"
              f" over {e.get('bot_stats', {}).get('sessions', 0)} sessions")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ingest")
    a.add_argument("slug")
    a.add_argument("state_dir")
    a.add_argument("--repo", default=os.path.dirname(os.path.abspath(__file__)))
    b = sub.add_parser("build")
    b.add_argument("--repo", default=os.path.dirname(os.path.abspath(__file__)))
    b.add_argument("--dividends", default="")
    args = ap.parse_args()
    if args.cmd == "ingest":
        if not os.path.isdir(args.state_dir):
            sys.exit(f"{args.state_dir} does not exist")
        ingest(args.slug, args.state_dir, args.repo)
    else:
        build(args.repo, args.dividends)


if __name__ == "__main__":
    main()
