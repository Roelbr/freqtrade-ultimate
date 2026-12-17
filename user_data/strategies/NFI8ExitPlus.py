"""NFI8ExitPlus: NostalgiaForInfinityX8 with a profit lock and an ATR trailing exit.

NFI8 has no profit protection: a trade that was well in profit can fall back
to the doom stop. This subclass adds, on top of every NFI8 exit:

1. Activation: once the best closed 5m candle since the last entry is at least
   ``activation`` above the average entry (price move, unleveraged), the trade
   is "armed".
2. ATR trail: an armed trade exits when a closed 5m candle falls more than
   ``atr_mult x ATR(14, 1h)`` below that best close. The distance is clamped to
   [min_trail, max_trail] and tightened by ``tighten`` once the best close is
   ``2 x activation`` in profit.
3. Profit lock: an armed trade also exits when its profit falls back to
   ``floor``, so it never turns into a loss.

Shorts are mirrored. Only closed candles are used, so live (decision at the
candle close, order right after) and backtest (decision on the previous
candle, fill at this candle's open) see the same signal.

Parameters come from the config key ``exit_plus`` (see DEFAULTS); with
``"enabled": false`` the strategy behaves exactly like NFI8.
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

import talib.abstract as ta
from pandas import DataFrame

sys.path.append(str(Path(__file__).parent))

from freqtrade.persistence import Trade  # noqa: E402
from freqtrade.strategy import merge_informative_pair  # noqa: E402
from NostalgiaForInfinityX8 import NostalgiaForInfinityX8  # noqa: E402


log = logging.getLogger(__name__)

DEFAULTS = {
  "enabled": True,
  "activation": 0.02,  # best close vs average entry, price move
  "atr_mult": 2.0,  # trail distance in ATR(14, 1h)
  "min_trail": 0.0075,
  "max_trail": 0.03,
  "tighten": 0.6,  # multiplier on the distance once best >= 2 x activation
  "floor": 0.005,  # profit lock once armed; null disables it
}


class NFI8ExitPlus(NostalgiaForInfinityX8):
  def __init__(self, config: dict) -> None:
    super().__init__(config)
    params = dict(DEFAULTS)
    params.update(config.get("exit_plus", {}))
    self.xp = params
    self._xp_best: dict[int, tuple[int, float]] = {}
    log.info(f"NFI8ExitPlus parameters: {params}")

  def informative_pairs(self):
    pairs = super().informative_pairs()
    whitelist = self.dp.current_whitelist() if self.dp else []
    pairs += [(pair, "1h") for pair in whitelist if (pair, "1h") not in pairs]
    return pairs

  def populate_indicators(self, df: DataFrame, metadata: dict) -> DataFrame:
    df = super().populate_indicators(df, metadata)
    info = self.dp.get_pair_dataframe(pair=metadata["pair"], timeframe="1h")
    if info is None or info.empty:
      df["xp_atr_1h"] = float("nan")
      return df
    info = info[["date", "open", "high", "low", "close", "volume"]].copy()
    info["xp_atr"] = ta.ATR(info, timeperiod=14)
    merged = merge_informative_pair(df[["date"]].copy(), info[["date", "xp_atr"]], self.timeframe, "1h", ffill=True)
    df["xp_atr_1h"] = merged["xp_atr_1h"].to_numpy()
    return df

  def _xp_best_close(self, trade: Trade, df: DataFrame, last_close: float) -> float:
    """Best closed 5m candle since the last filled entry.

    A new entry (DCA/grind) moves the average entry price, so the extreme is reset:
    an old high must not count as profit against the new, lower average.
    """
    n_entries = trade.nr_of_successful_entries
    state = self._xp_best.get(trade.id)
    if state is None or state[0] != n_entries:
      # First sight (new trade, new entry or bot restart): rebuild from the closed
      # candles opened at/after the last filled entry.
      fills = trade.select_filled_orders(trade.entry_side)
      since_ts = fills[-1].order_filled_utc if fills and fills[-1].order_filled_date else trade.open_date_utc
      since = df.loc[df["date"] >= since_ts, "close"]
      best = last_close if since.empty else float(since.min() if trade.is_short else since.max())
    else:
      best = state[1]
    best = min(best, last_close) if trade.is_short else max(best, last_close)
    self._xp_best[trade.id] = (n_entries, best)
    return best

  def _xp_exit(self, pair: str, trade: Trade) -> str | None:
    xp = self.xp
    if not xp.get("enabled", True):
      return None
    df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
    if df is None or len(df) < 2:
      return None
    last = df.iloc[-1]
    close = float(last["close"])
    entry = float(trade.open_rate)
    if entry <= 0 or close <= 0:
      return None
    best = self._xp_best_close(trade, df, close)
    if trade.is_short:
      best_profit = entry / best - 1.0
      profit = entry / close - 1.0
      pullback = close / best - 1.0
    else:
      best_profit = best / entry - 1.0
      profit = close / entry - 1.0
      pullback = 1.0 - close / best
    activation = xp["activation"]
    if best_profit < activation:
      return None
    floor = xp.get("floor")
    if floor is not None and profit <= floor:
      return "exit_xp_lock"
    atr = last.get("xp_atr_1h")
    mult = xp.get("atr_mult")
    if mult is None or atr is None or not atr == atr:  # NaN check
      return None
    dist = mult * float(atr) / close
    if best_profit >= 2.0 * activation:
      dist *= xp["tighten"]
    dist = min(max(dist, xp["min_trail"]), xp["max_trail"])
    if pullback >= dist:
      return "exit_xp_trail"
    return None

  def custom_exit(
    self, pair: str, trade: Trade, current_time: datetime, current_rate: float, current_profit: float, **kwargs
  ):
    reason = self._xp_exit(pair, trade)
    if reason is not None:
      tag = (trade.enter_tag or "").strip()
      return f"{reason} ( {tag})"
    return super().custom_exit(pair, trade, current_time, current_rate, current_profit, **kwargs)

  def bot_loop_start(self, current_time: datetime, **kwargs) -> None:
    super().bot_loop_start(current_time, **kwargs)
    if len(self._xp_best) > 500:
      open_ids = {t.id for t in Trade.get_trades_proxy(is_open=True)}
      self._xp_best = {k: v for k, v in self._xp_best.items() if k in open_ids}
