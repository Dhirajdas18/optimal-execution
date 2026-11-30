"""Command line: `oe report <topic>` builds a topic's charts and prints its numbers; `oe live` works
paper orders on the live stream; `oe plan` prices one daily stock order."""

import argparse
from pathlib import Path

OUT = Path("out")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oe", description="Optimal execution on Binance ticks")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rep = sub.add_parser("report", help="build a topic's charts and print its numbers")
    rep.add_argument("topic")
    lv = sub.add_parser("live", help="work paper orders on the live stream (paper only)")
    lv.add_argument("--minutes", type=float, default=30.0)
    lv.add_argument("--horizon", type=int, default=600, help="seconds per parent order")
    pl = sub.add_parser("plan", help="when to trade one daily stock order and what it should cost")
    pl.add_argument("--value", type=float, required=True, help="order value (₹)")
    pl.add_argument("--sigma", type=float, required=True, help="daily volatility, last 21 days")
    pl.add_argument("--adv", type=float, required=True, help="median daily value traded (₹), 21 d")
    pl.add_argument("--side", choices=("buy", "sell"), default="buy")
    args = parser.parse_args(argv)
    if args.cmd == "live":
        return live(args)
    if args.cmd == "plan":
        return plan(args)

    from oe import plots, reports

    if args.topic not in reports.REPORTS:
        topics = ", ".join(reports.REPORTS) or "none yet"
        parser.error(f"unknown topic {args.topic!r}; topics: {topics}")
    plots.style()
    for key, value in reports.REPORTS[args.topic](OUT).items():
        print(f"{key}: {value}")
    print(f"charts -> {OUT.resolve()}")
    return 0


def plan(args) -> int:
    from oe import nse

    if not (args.value > 0 and args.sigma > 0 and args.adv > 0):
        raise SystemExit("--value, --sigma and --adv must be positive")
    c = nse.order_cost(args.value, args.sigma, args.adv, args.side)
    print(f"{args.side} ₹{args.value:,.0f} at the next {c['timing']}, one block; "
          f"{c['pct_adv']:.2%} of ADV")
    print(f"predicted cost {1e4 * c['total']:.1f} bp = price push {1e4 * c['push']:.2f} bp "
          f"+ charges {1e4 * c['charges']:.1f} bp")
    if c["over_1pct_adv"]:
        print("over 1% of ADV: a capacity warning; splitting may pay (not tested on NSE)")
    elif c["above_floor"]:
        print("above the 5 bp floor: the order's own size sets its cost")
    return 0


def live(args) -> int:
    """Paper parent orders on Binance's public stream for --minutes, then save under data/live/.
    Nothing is sent anywhere; parameters are frozen from the fit-zone days."""
    import asyncio

    from oe import live as lv
    from oe import reports

    if not 1 <= args.minutes <= 240 or not 10 <= args.horizon <= args.minutes * 60:
        raise SystemExit("--minutes must be 1 to 240 and --horizon 10 s up to the session length")
    params = {s: reports.frozen_params(s) for s in reports.CHECK_SYMBOLS}
    s = lv.Session(params, args.minutes, args.horizon, session_no=len(reports.live_sessions()))
    print(f"paper only: {', '.join(params)}, {args.minutes:g} min, parents of {args.horizon} s; "
          "Ctrl-C stops early (what was recorded is saved)", flush=True)
    reason = "stopped by hand"
    try:
        reason = asyncio.run(lv.run(s, args.minutes))
    except KeyboardInterrupt:
        pass
    except Exception as e:  # save what was recorded whatever went wrong
        reason = f"error: {e!r}"
    if s.t0 is None:
        print(f"no data received ({reason})")
        return 1
    out = lv.save(s, reason)
    done = [p for p in s.parents if p["live"] is not None]
    print(f"{len(done)}/{len(s.parents)} parents priced, ended {reason}; saved -> {out}")
    return 0
