"""Compare exit variants: per-chunk results, mark-to-market drawdown, exit mix.

Usage (inside the freqtrade image): analyze.py <results_dir> <datadir> <tag> <variants,...>
Each results/<V>_<tag>_<timerange>/ holds one backtest zip (10k start per chunk).
"""

import glob
import os
import json
import sys
import zipfile

import numpy as np
import pandas as pd


START = 10000.0


def load(dirpath):
    zp = sorted(glob.glob(f"{dirpath}/backtest-result-*.zip"))[-1]
    z = zipfile.ZipFile(zp)
    name = [n for n in z.namelist() if n.endswith(".json") and "config" not in n and "meta" not in n][0]
    data = json.loads(z.read(name))
    strat = list(data["strategy"].keys())[0]
    return data["strategy"][strat]["trades"]


def prices(pairs, datadir, grid, quote):
    out = {}
    for p in pairs:
        f = f"{datadir}/{p.replace('/', '_').replace(':', '_')}-1h-futures.feather"
        d = pd.read_feather(f)
        s = pd.Series(d["close"].values, index=(d["date"] + pd.Timedelta(hours=1)).dt.as_unit("ns"))
        s = s[~s.index.duplicated()]
        out[p] = s.reindex(grid, method="ffill")
    return pd.DataFrame(out)


def equity(trades, px, grid):
    pnl = np.zeros(len(grid))
    gi = grid.as_unit("ns").asi8
    for t in trades:
        side = -1.0 if t["is_short"] else 1.0
        o_ts = pd.Timestamp(t["open_date"]).value
        c_ts = pd.Timestamp(t["close_date"]).value
        pnl[gi >= c_ts] += t["profit_abs"]
        fills = []
        for o in t["orders"]:
            q = o.get("filled") or o.get("amount")
            if not q:
                continue
            fills.append((o["order_filled_timestamp"] * 1_000_000, float(q) if o["ft_is_entry"] else -float(q), float(o["safe_price"])))
        fills.sort()
        idx = np.where((gi >= o_ts) & (gi < c_ts))[0]
        if len(idx) == 0:
            continue
        col = px[t["pair"]].to_numpy()
        for i in idx:
            amount = cash = 0.0
            for fts, a, fpx in fills:
                if fts > gi[i]:
                    break
                amount += a
                cash += a * fpx
            if amount or cash:
                pnl[i] += side * (amount * col[i] - cash)
    return START + pnl


def main():
    res, datadir, tag, variants = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].split(",")
    rows = []
    exits = {}
    for v in variants:
        chunks = [c for c in sorted(glob.glob(f"{res}/{v}_{tag}_*")) if os.path.isdir(c)]
        tot = 0.0
        dds = []
        allt = []
        per = []
        for c in chunks:
            try:
                tr = load(c)
            except IndexError:
                continue
            tr_range = c.split("_")[-1]
            a, b = tr_range.split("-") if "-" in tr_range else (tr_range, "")
            grid = pd.date_range(pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC") if b else pd.Timestamp.now(tz="UTC"), freq="1h").as_unit("ns")
            pairs = sorted({t["pair"] for t in tr})
            eq = equity(tr, prices(pairs, datadir, grid, None), grid) if tr else np.full(len(grid), START)
            eq = pd.Series(eq, index=grid)
            dds.append((eq / eq.cummax() - 1).min())
            p = sum(t["profit_abs"] for t in tr) / START
            per.append(round(100 * p, 1))
            tot += p
            allt += tr
        if not allt:
            continue
        df = pd.DataFrame(allt)
        wins = df[df.profit_abs > 0].profit_abs.sum()
        loss = -df[df.profit_abs < 0].profit_abs.sum()
        reason = df.exit_reason.str.split(" ").str[0]
        doom = reason.str.contains("doom").sum()
        stale = reason.str.contains("stale|bad_trade|abandon").sum()
        dur = (pd.to_datetime(df.close_date) - pd.to_datetime(df.open_date)).dt.total_seconds() / 3600
        rows.append({
            "variant": v,
            "chunks_%": per,
            "sum_%": round(100 * tot, 1),
            "worst_MTM_DD_%": round(100 * min(dds), 1),
            "trades": len(df),
            "win_%": round(100 * (df.profit_abs > 0).mean(), 1),
            "PF": round(wins / loss, 2) if loss else np.inf,
            "avg_win_$": round(df[df.profit_abs > 0].profit_abs.mean(), 1),
            "avg_loss_$": round(df[df.profit_abs < 0].profit_abs.mean(), 1) if loss else 0,
            "worst_$": round(df.profit_abs.min(), 0),
            "doom": int(doom),
            "stale": int(stale),
            "xp_trail": int((reason == "exit_xp_trail").sum()),
            "xp_lock": int((reason == "exit_xp_lock").sum()),
            "med_hours": round(dur.median(), 1),
        })
        exits[v] = df.groupby(reason).profit_abs.agg(["count", "sum"]).sort_values("sum").round(0)
    out = pd.DataFrame(rows).set_index("variant")
    pd.set_option("display.width", 250)
    print(out.to_string())
    for v in ("D",) + tuple(x for x in variants if x != "D"):
        if v in exits:
            e = exits[v]
            print(f"\n{v}: biggest losing exit reasons\n", e.head(5).to_string())
            xp = e[e.index.str.startswith("exit_xp")]
            if len(xp):
                print(xp.to_string())


if __name__ == "__main__":
    main()
