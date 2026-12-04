# =============================================================
#  Trend Breakout v1 — brique trend-following pour diversifier NFI8
#
#  Role : gagner la ou un acheteur de creux (NFI8) souffre, c'est-a-dire dans
#  les tendances longues (surtout les baisses lentes). Pas concu pour etre
#  rentable seul a tout prix : il est juge sur ce qu'il apporte au portefeuille.
#
#  Regles volontairement simples et NON optimisees (tips trend_following.md) :
#    - Entree long  : cloture > plus haut des 20 bougies 4h precedentes (Donchian)
#                     ET cloture > EMA200 4h
#                     ET BTC 1d > SMA50 1d (regime)
#                     ET perf 30j de la paire > perf 30j de BTC (force relative)
#    - Entree short : miroir exact.
#    - Sortie       : cloture a travers le canal Donchian 10 oppose (sortie sur
#                     indicateur, pas de trailing natif — biais backtest #10).
#    - Stop         : fixe a 2.5 x ATR14 du prix d'entree, calcule une fois a
#                     l'entree (custom_stoploss voit les meches, tips #23),
#                     plus un filet statique a -30 % (compte, levier inclus).
#    - Levier 2x, pas de DCA, pas de ROI : on laisse courir les gagnants.
#
#  Attendu : 30-45 % de trades gagnants, quelques gros gagnants qui paient
#  beaucoup de petites pertes. Un winrate eleve serait suspect.
# =============================================================

from __future__ import annotations

import logging
from datetime import datetime

import talib.abstract as ta
from pandas import DataFrame

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, informative, stoploss_from_absolute


logger = logging.getLogger(__name__)


class TrendBreakoutV1(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "4h"
    can_short = True

    # Pas de ROI : un trend-follower vit de ses gros gagnants.
    minimal_roi = {"0": 100.0}

    # Filet de securite statique (ratio du compte, levier inclus : -30 % a 2x = -15 % prix).
    stoploss = -0.30
    use_custom_stoploss = True
    trailing_stop = False

    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    process_only_new_candles = True
    # EMA200 4h + 30j de force relative + SMA50 1d sur BTC (~80 jours = 480 bougies 4h).
    startup_candle_count = 500

    # Parametres fixes, volontairement non exposes a l'hyperopt.
    entry_channel = 20
    exit_channel = 10
    trend_ema = 200
    atr_period = 14
    atr_stop_mult = 2.5
    regime_sma_days = 50
    rs_days = 30
    leverage_target = 2.0

    order_types = {
        "entry": "limit",
        "exit": "limit",
        "emergency_exit": "market",
        "force_entry": "limit",
        "force_exit": "limit",
        "stoploss": "market",
        "stoploss_on_exchange": False,
    }

    # ---------------------------------------------------------------- informatives
    @informative("1d", "BTC/{stake}:{stake}")
    def populate_indicators_btc_1d(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["sma_regime"] = ta.SMA(dataframe, timeperiod=self.regime_sma_days)
        dataframe["ret_rs"] = dataframe["close"].pct_change(self.rs_days)
        return dataframe

    @informative("1d")
    def populate_indicators_1d(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ret_rs"] = dataframe["close"].pct_change(self.rs_days)
        return dataframe

    # ---------------------------------------------------------------- indicators
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # shift(1) : le canal ne contient que les bougies PRECEDENTES (pas de lookahead).
        dataframe["dc_high_entry"] = dataframe["high"].rolling(self.entry_channel).max().shift(1)
        dataframe["dc_low_entry"] = dataframe["low"].rolling(self.entry_channel).min().shift(1)
        dataframe["dc_high_exit"] = dataframe["high"].rolling(self.exit_channel).max().shift(1)
        dataframe["dc_low_exit"] = dataframe["low"].rolling(self.exit_channel).min().shift(1)
        dataframe["ema_trend"] = ta.EMA(dataframe, timeperiod=self.trend_ema)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=self.atr_period)

        btc_up = dataframe["btc_usdc_close_1d"] > dataframe["btc_usdc_sma_regime_1d"]
        btc_down = dataframe["btc_usdc_close_1d"] < dataframe["btc_usdc_sma_regime_1d"]
        dataframe["regime_up"] = btc_up.astype(int)
        dataframe["regime_down"] = btc_down.astype(int)
        # BTC lui-meme a une force relative nulle : il n'est jamais trade (choix assume).
        dataframe["rs"] = dataframe["ret_rs_1d"] - dataframe["btc_usdc_ret_rs_1d"]
        return dataframe

    # ---------------------------------------------------------------- entries
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        long_cond = (
            (dataframe["close"] > dataframe["dc_high_entry"])
            & (dataframe["close"] > dataframe["ema_trend"])
            & (dataframe["regime_up"] == 1)
            & (dataframe["rs"] > 0)
            & (dataframe["volume"] > 0)
        )
        short_cond = (
            (dataframe["close"] < dataframe["dc_low_entry"])
            & (dataframe["close"] < dataframe["ema_trend"])
            & (dataframe["regime_down"] == 1)
            & (dataframe["rs"] < 0)
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[long_cond, ["enter_long", "enter_tag"]] = (1, "donchian_long")
        dataframe.loc[short_cond, ["enter_short", "enter_tag"]] = (1, "donchian_short")
        return dataframe

    # ---------------------------------------------------------------- exits
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["close"] < dataframe["dc_low_exit"], ["exit_long", "exit_tag"]] = (
            1,
            "donchian_exit",
        )
        dataframe.loc[
            dataframe["close"] > dataframe["dc_high_exit"], ["exit_short", "exit_tag"]
        ] = (1, "donchian_exit")
        return dataframe

    # ---------------------------------------------------------------- stop
    def _entry_atr(self, pair: str, trade: Trade) -> float | None:
        """ATR de la bougie de signal (derniere bougie close avant l'ouverture)."""
        dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if dataframe is None or dataframe.empty:
            return None
        # 'date' = ouverture de bougie ; la bougie de signal est close avant l'entree.
        before = dataframe.loc[dataframe["date"] <= trade.open_date_utc, "atr"].dropna()
        if before.empty:
            return None
        return float(before.iloc[-1])

    def custom_stoploss(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        after_fill: bool,
        **kwargs,
    ) -> float | None:
        stop_price = trade.get_custom_data("stop_price")
        if stop_price is None:
            atr = self._entry_atr(pair, trade)
            if atr is None or atr <= 0:
                return None  # on garde le filet statique
            distance = self.atr_stop_mult * atr
            # Le filet statique doit rester un plafond : apres une bougie de crash l'ATR
            # explose et 2.5 x ATR depasserait -30 % du compte. Au premier appel apres le
            # fill (after_fill), Freqtrade accepte un stop PLUS LARGE que l'initial, donc
            # sans ce plafond le filet disparait exactement quand il sert (10/10/2025).
            max_distance = trade.open_rate * abs(self.stoploss) / trade.leverage
            distance = min(distance, max_distance)
            stop_price = (
                trade.open_rate + distance if trade.is_short else trade.open_rate - distance
            )
            trade.set_custom_data("stop_price", stop_price)
        return stoploss_from_absolute(
            stop_price, current_rate, is_short=trade.is_short, leverage=trade.leverage
        )

    # ---------------------------------------------------------------- leverage
    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> float:
        return min(self.leverage_target, max_leverage)
