"""When and how much a daily NSE stock model should trade: the cost of filling its picks at
the open, the day's VWAP or the close, and how much capital it can run before execution costs eat
its edge. Inputs are local: the daily NSE panel (OE_LAKE_DIR, read up to LAKE_END) and the model's
walk-forward picks (OE_PICKS: config, h, k, signal_date, trade_date, symbol). Only aggregates are
published.
"""

import os
from pathlib import Path

import numpy as np
import pandas as pd

LAKE_END = "2025-11-26"
FILLS = ("open", "vwap", "close")
RF = 0.065  # Indian risk-free rate used for Sharpe, as in the reference model
# delivery charges (a discount broker's published schedule): per side, as a share of traded value
STT, STAMP_BUY, EXCHANGE, SEBI, GST, DP_PER_SELL = 0.001, 0.00015, 0.0000322, 0.000001, 0.18, 15.93
FLAT_SLIP, Y = 0.0005, 1.77  # the reference model's floor and square-root constant (mm/06)


def _dir() -> Path:
    if "OE_LAKE_DIR" not in os.environ:
        raise SystemExit("set OE_LAKE_DIR to the daily NSE data folder (panel.parquet)")
    return Path(os.environ["OE_LAKE_DIR"])


def load_panel(lake: Path | None = None) -> pd.DataFrame:
    """Daily prices with split-adjusted open, VWAP and close, plus σ_d and ADV from the prior
    21 days."""
    lake = lake or _dir()
    cols = ["date", "symbol", "open", "close", "adj_open", "adj_close", "turnover", "volume"]
    p = pd.read_parquet(lake / "panel.parquet", columns=cols)
    p = p[p["date"] <= LAKE_END].sort_values(["symbol", "date"]).reset_index(drop=True)
    return add_fields(p)


def add_fields(p: pd.DataFrame) -> pd.DataFrame:
    adj = p["adj_close"] / p["close"]
    p = p.assign(adj_vwap=np.where(p["volume"] > 0, p["turnover"] / p["volume"], np.nan) * adj)
    g = p.groupby("symbol", sort=False)
    r = np.log(p["adj_close"]) - np.log(g["adj_close"].shift())
    p["sigma_d"] = r.groupby(p["symbol"]).transform(lambda x: x.rolling(21, min_periods=21).std()
                                                    .shift())
    p["adv"] = g["turnover"].transform(lambda x: x.rolling(21, min_periods=21).median().shift())
    return p


def total_return(price: pd.Series, points: pd.Series) -> pd.Series:
    """Index value with dividends reinvested (start = 1), from the price index and NSE's dividend
    points (a running total of dividends in index points that resets about once a year). A drop to
    under a fifth of the day before is a reset; a smaller drop is a correction and is kept."""
    points = points.ffill().fillna(0.0)
    prev = points.shift()
    paid = (points - prev).where(~(points < 0.2 * prev), points).fillna(0.0)
    r = (price + paid) / price.shift()
    return r.fillna(1.0).cumprod()


def load_nifty(lake: Path, start, end) -> pd.DataFrame:
    """Nifty 50 price and dividends-included values (start = 1) between start and end."""
    files = [f for f in sorted((lake / "index").glob("*.parquet"))
             if str(pd.Timestamp(start).date()) <= f.stem <= min(str(pd.Timestamp(end).date()),
                                                                  LAKE_END)]
    d = pd.concat([pd.read_parquet(f, columns=["date", "index", "close"]) for f in files])
    w = d[d["index"].isin(["Nifty 50", "Nifty50 Dividend Points"])].pivot_table(
        index="date", columns="index", values="close").sort_index()
    w.index = pd.to_datetime(w.index)
    price = w["Nifty 50"].dropna()
    return pd.DataFrame({"price": price / price.iloc[0],
                         "total": total_return(price, w["Nifty50 Dividend Points"].reindex(
                             price.index))})


def fills(picks: pd.DataFrame) -> pd.DataFrame:
    """Every buy and sell implied by consecutive picks of each config: (config, signal_date,
    trade_date, symbol, side). Kept names are not trades in this table."""
    out = []
    for cfg, g in picks.groupby("config", sort=False):
        prev = set()
        for (sd, td), x in g.groupby(["signal_date", "trade_date"], sort=True):
            now = set(x["symbol"])
            out += [(cfg, sd, td, s, 1) for s in sorted(now - prev)]
            out += [(cfg, sd, td, s, -1) for s in sorted(prev - now)]
            prev = now
    return pd.DataFrame(out, columns=["config", "signal_date", "trade_date", "symbol", "side"])


def timing(fl: pd.DataFrame, p: pd.DataFrame) -> pd.DataFrame:
    """Cost (bp, + = worse) of each fill at the trade day's open, VWAP and close against the signal
    day's close, all split-adjusted."""
    px = p.set_index(["date", "symbol"])
    keys = list(zip(fl["signal_date"], fl["symbol"], strict=True))
    sig = px["adj_close"].reindex(keys).to_numpy()
    day = px.reindex(list(zip(fl["trade_date"], fl["symbol"], strict=True)))
    out = fl.copy()
    for f in FILLS:
        out[f] = fl["side"].to_numpy() * 1e4 * (day[f"adj_{f}"].to_numpy() / sig - 1)
    return out.dropna(subset=list(FILLS))


def charges(buy_value: float, sell_value: float, n_sells: int) -> float:
    """Delivery charges in rupees for one day's trades."""
    turnover = buy_value + sell_value
    exch, sebi = EXCHANGE * turnover, SEBI * turnover
    return (STT * turnover + STAMP_BUY * buy_value + exch + sebi + GST * (exch + sebi)
            + DP_PER_SELL * n_sells)


def push(value: float, sigma_d: float, adv: float, model: str = "max") -> float:
    """Price push per side as a share of value: 'flat' 5 bp, 'max' max(5 bp, Y·σ·√(Q/ADV)),
    'impact' the square-root estimate alone."""
    if model == "flat" or not (sigma_d > 0 and adv > 0 and value > 0):
        return FLAT_SLIP
    imp = Y * sigma_d * np.sqrt(value / adv)
    return max(FLAT_SLIP, imp) if model == "max" else imp


def order_cost(value: float, sigma_d: float, adv: float, side: str, model: str = "max") -> dict:
    """The order plan for one daily order: trade it at the next open in one block (the open was the
    cheapest time to fill, oe/07), and its predicted cost as a share of value: price push plus
    delivery charges. Flags when its own size sets the cost (push above the 5 bp floor) and when it
    is over 1% of ADV: a flag, not a measured threshold (the schedules here were tested at 1% of a
    day's value, split within the day, on crypto; nothing on NSE)."""
    if not value > 0 or side not in ("buy", "sell"):
        raise ValueError(f"order_cost needs value > 0 and side buy/sell, got {value}, {side}")
    sell = side == "sell"
    p = push(value, sigma_d, adv, model)
    ch = charges(0.0 if sell else value, value if sell else 0.0, int(sell)) / value
    known = adv > 0  # False for NaN too
    x = value / adv if known else float("nan")
    return {"timing": "open", "pct_adv": x, "push": p, "charges": ch, "total": p + ch,
            "above_floor": p > FLAT_SLIP, "over_1pct_adv": known and x > 0.01,
            "adv_unknown": not known}


def simulate(picks: pd.DataFrame, p: pd.DataFrame, fill: str, capital: float,
             model: str = "max") -> pd.Series:
    """Daily value (start = 1) of one config's equal-weight book: at each trade date every name is
    set to 1/k of the book at the chosen fill price, paying charges and price push on the value
    traded; between trade dates the book moves with split-adjusted closes."""
    close = p.pivot(index="date", columns="symbol", values="adj_close")
    fpx = p.pivot(index="date", columns="symbol", values=f"adj_{fill}")
    sig = p.pivot(index="date", columns="symbol", values="sigma_d")
    adv = p.pivot(index="date", columns="symbol", values="adv")
    targets = {td: list(g["symbol"]) for td, g in picks.groupby("trade_date")}
    dates = close.index[(close.index >= min(targets)) & (close.index <= max(close.index))]
    nav, w = 1.0, pd.Series(dtype=float)  # w: value of each holding (as a share of the start)
    # the book is worth 1 at the first signal close, before any trading cost
    out = {picks.loc[picks["trade_date"] == min(targets), "signal_date"].iloc[0]: 1.0}
    prev = None
    for d in dates:
        if prev is not None and len(w):
            # held names move from the previous close; a name with no price today is held flat
            r = (close.loc[d, w.index] / close.loc[prev, w.index]).fillna(1.0)
            if d in targets:
                r = (fpx.loc[d, w.index] / close.loc[prev, w.index]).fillna(r)
            w = w * r
        nav = w.sum() if len(w) else nav
        if d in targets:
            names = [s for s in targets[d] if np.isfinite(fpx.loc[d].get(s, np.nan))]
            new = pd.Series(nav / len(names), index=names) if names else pd.Series(dtype=float)
            trade = new.sub(w, fill_value=0.0)
            buys, sells = trade[trade > 0], -trade[trade < 0]
            # values are in units of the starting book: × capital gives rupees
            cost = charges(buys.sum() * capital, sells.sum() * capital,
                           int((trade < 0).sum())) / capital
            cost += sum(v * push(v * capital, sig.loc[d].get(s, np.nan),
                                 adv.loc[d].get(s, np.nan), model)
                        for s, v in trade.abs().items())
            if cost >= nav:  # costs exceed what is left: the account is wiped out and stops
                out.update(dict.fromkeys(dates[dates >= d], 0.0))
                break
            new = new * (1 - cost / nav)
            # after the open/VWAP/close fill, the rest of the day moves with the close
            w = new * (close.loc[d, new.index] / fpx.loc[d, new.index]).fillna(1.0)
            nav = w.sum()
        out[d] = nav
        prev = d
    return pd.Series(out)


def perf(nav: pd.Series) -> dict:
    """CAGR by calendar time, annualised volatility, Sharpe (CAGR − RF)/vol, as the reference
    model. A book that hit zero is reported as wiped out (CAGR −100%, no Sharpe)."""
    if nav.iloc[-1] <= 0:
        return {"cagr": -1.0, "vol": np.nan, "sharpe": np.nan, "wiped_out": True}
    r = nav.pct_change().dropna()
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    cagr = (nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1
    vol = float(r.std() * np.sqrt(252))
    return {"cagr": float(cagr), "vol": vol, "sharpe": float((cagr - RF) / vol) if vol else np.nan,
            "wiped_out": False}
