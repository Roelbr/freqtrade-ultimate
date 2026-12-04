# =============================================================
#  NFI8 Risk Guard — NostalgiaForInfinityX8 avec regles de risque fixes
#
#  Sous-classe : le fichier NFI8 d'origine n'est pas modifie (mises a jour
#  upstream sans conflit). Il doit se trouver dans le MEME dossier que ce
#  fichier (strategy-path).
#
#  Regles (surchargeables via "risk_rules" dans la config) :
#    risk_per_trade    0.02  perte max d'un trade, DCA/grinding compris,
#                            en fraction du capital au moment de l'entree.
#    max_total_risk    0.20  somme des budgets de risque des trades ouverts.
#    min_stop_distance 0.20  distance de stop minimale (prix, depuis le prix
#                            moyen) que l'on accepte : fixe la taille max d'une
#                            position = budget / min_stop_distance (notionnel).
#    initial_fraction  0.50  part de cette taille max utilisable a l'entree ;
#                            le reste est laisse aux rachats NFI.
#
#  Pourquoi une taille max : NFI8 (system_v4) tourne SANS stop. Un stop a 2 %
#  du capital sur une position NFI normale (~1/6 du capital x3 = ~50 % en
#  notionnel) tomberait a -4 % de prix, la ou NFI veut justement racheter :
#  cela detruirait la strategie. On garde donc un stop large (>= 20 % du prix
#  moyen) et on reduit la taille pour que ce stop coute au plus 2 %.
# =============================================================

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from NostalgiaForInfinityX8 import NostalgiaForInfinityX8

from freqtrade.persistence import Order, Trade
from freqtrade.strategy import stoploss_from_absolute


logger = logging.getLogger(__name__)

DEFAULT_RULES = {
    "risk_per_trade": 0.02,
    "max_total_risk": 0.20,
    "min_stop_distance": 0.20,
    "initial_fraction": 0.50,
    # Regle 4 (volatilite) : distance de stop = max(min_stop_distance, mult x ATR14 1d / prix).
    # ATR qui double => stop deux fois plus large => position deux fois plus petite. 0 = off.
    "vol_atr_mult": 2.5,
    # Regle 3 (drawdown portefeuille) : sous le pic de capital de plus de drawdown_brake,
    # le risque par trade est multiplie par drawdown_risk_factor. 0 = off.
    "drawdown_brake": 0.15,
    "drawdown_risk_factor": 0.5,
    # Le risque est borne par la taille, plus par le levier : le levier n'ajoute que le
    # risque de liquidation. A 3x isolated la liquidation (~-31 %) tombe AVANT le stop
    # (40 % apres l'entree initiale) et coute toute la marge, soit > 2 % du capital.
    # 0 = auto : levier le plus haut qui garde la liquidation au-dela du stop (min 1x).
    "max_leverage": 1.0,
}


class NostalgiaForInfinityX8Risk(NostalgiaForInfinityX8):
    use_custom_stoploss = True

    # ------------------------------------------------------------------ helpers
    def _rule(self, key: str) -> float:
        return float(self.config.get("risk_rules", {}).get(key, DEFAULT_RULES[key]))

    def _capital(self) -> float:
        """Capital de reference : solde total en stake (positions ouvertes comprises)."""
        if not self.wallets:
            return 0.0
        return float(self.wallets.get_total_stake_amount())

    def _risk_per_trade(self) -> float:
        rpt = self._rule("risk_per_trade")
        brake = self._rule("drawdown_brake")
        capital = self._capital()
        peak = getattr(self, "_risk_peak_capital", 0.0)
        if capital > peak:
            # Pic en memoire seulement : il repart du capital courant apres un redemarrage.
            self._risk_peak_capital = peak = capital
        if brake > 0 and peak > 0 and capital < peak * (1 - brake):
            rpt *= self._rule("drawdown_risk_factor")
        return rpt

    def _new_budget(self) -> float:
        return self._risk_per_trade() * self._capital()

    def _budget(self, trade: Trade) -> float:
        budget = trade.get_custom_data("risk_budget")
        if budget is None:
            # Trade ouvert avant l'activation des regles : budget au capital actuel.
            budget = self._new_budget()
            trade.set_custom_data("risk_budget", budget)
        return float(budget)

    def _stop_distance(self, pair: str) -> float:
        """Distance de stop (fraction du prix) utilisee pour dimensionner la position."""
        base = self._rule("min_stop_distance")
        mult = self._rule("vol_atr_mult")
        if mult <= 0 or not self.dp:
            return base
        try:
            # Dataframe analyse : tronque a la bougie courante en backtest (pas de lookahead).
            df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            cols = ["high_1d", "low_1d", "close_1d"]
            if df is None or df.empty or not all(c in df.columns for c in cols):
                return base
            daily = df[cols].dropna().drop_duplicates().tail(15)
            if len(daily) < 15:
                return base
            prev_close = daily["close_1d"].shift(1)
            tr = (
                (daily["high_1d"] - daily["low_1d"])
                .combine((daily["high_1d"] - prev_close).abs(), max)
                .combine((daily["low_1d"] - prev_close).abs(), max)
            )
            atr_pct = float(tr.iloc[1:].mean()) / float(df["close"].iloc[-1])
            return max(base, mult * atr_pct)
        except Exception as exc:  # noqa: BLE001 — jamais bloquer le bot pour un indicateur
            logger.warning(f"{pair}: risk guard, ATR unavailable ({exc}), base stop distance used")
            return base

    def _max_notional(self, budget: float, stop_distance: float) -> float:
        return budget / stop_distance

    # ------------------------------------------------------------------ rule 2 : taille
    def custom_stake_amount(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_stake: float,
        min_stake: float | None,
        max_stake: float,
        leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> float:
        stake = super().custom_stake_amount(
            pair,
            current_time,
            current_rate,
            proposed_stake,
            min_stake,
            max_stake,
            leverage,
            entry_tag,
            side,
            **kwargs,
        )
        cap = (
            self._max_notional(self._new_budget(), self._stop_distance(pair))
            * self._rule("initial_fraction")
            / leverage
        )
        stake = min(stake, cap)
        if min_stake is not None and stake < min_stake:
            logger.info(
                f"{pair}: risk guard, entry skipped (cap {cap:.2f} < min stake {min_stake:.2f})"
            )
            return 0.0
        return stake

    def adjust_trade_position(
        self, trade: Trade, current_time: datetime, current_rate: float, *args, **kwargs
    ):
        result = super().adjust_trade_position(trade, current_time, current_rate, *args, **kwargs)
        if result is None or result is False:
            return result
        amount, tag = (result[0], result[1]) if isinstance(result, tuple) else (result, None)
        if amount is None or amount <= 0:
            return result  # sorties partielles : jamais bloquees
        stop_distance = trade.get_custom_data("risk_stop_distance") or self._rule(
            "min_stop_distance"
        )
        max_notional = self._max_notional(self._budget(trade), float(stop_distance))
        room = (max_notional - trade.stake_amount * trade.leverage) / trade.leverage
        min_stake = (
            kwargs.get("min_stake")
            if "min_stake" in kwargs
            else (args[1] if len(args) > 1 else None)
        )
        if room <= 0 or (min_stake is not None and room < min_stake):
            logger.info(f"{trade.pair}: risk guard, rebuy blocked (position at size cap)")
            return None
        amount = min(amount, room)
        return (amount, tag) if tag is not None else amount

    # ------------------------------------------------------------------ rule 1 : stop
    def order_filled(
        self, pair: str, trade: Trade, order: Order, current_time: datetime, **kwargs
    ) -> None:
        super().order_filled(pair, trade, order, current_time, **kwargs)
        if trade.get_custom_data("risk_budget") is None:
            # Fige a l'entree (regle 2 : l'invalidation est decidee avant, jamais apres).
            trade.set_custom_data("risk_budget", self._new_budget())
            trade.set_custom_data("risk_stop_distance", self._stop_distance(pair))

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
        amount = trade.amount
        if not amount:
            return None
        budget = self._budget(trade)
        avg = trade.open_rate
        fees = amount * avg * ((trade.fee_open or 0.0) + (trade.fee_close or 0.0))
        # perte totale du trade (realisee + latente) plafonnee au budget
        allowed = budget + (trade.realized_profit or 0.0) - fees
        if allowed <= 0:
            stop_price = avg  # budget deja consomme : sortie au prix moyen ou immediate
        else:
            distance = allowed / amount
            stop_price = avg + distance if trade.is_short else avg - distance
        if stop_price <= 0:
            return None
        return stoploss_from_absolute(
            stop_price, current_rate, is_short=trade.is_short, leverage=trade.leverage
        )

    def confirm_trade_exit(
        self,
        pair: str,
        trade: Trade,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        exit_reason: str,
        current_time: datetime,
        **kwargs,
    ) -> bool:
        # NFI8 annule TOUT stop_loss / trailing_stop_loss (hors liquidation en backtest) :
        # sans cette derogation la regle des 2 % ne serait qu'affichee, jamais executee.
        if exit_reason in ("stop_loss", "trailing_stop_loss"):
            return True
        return super().confirm_trade_exit(
            pair,
            trade,
            order_type,
            amount,
            rate,
            time_in_force,
            exit_reason,
            current_time,
            **kwargs,
        )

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
        lev = super().leverage(
            pair,
            current_time,
            current_rate,
            proposed_leverage,
            max_leverage,
            entry_tag,
            side,
            **kwargs,
        )
        cap = self._rule("max_leverage")
        if cap <= 0:
            # Mode auto : la liquidation doit tomber au-dela du stop le plus large du trade,
            # celui de l'entree initiale (taille = initial_fraction du plafond, donc stop a
            # stop_distance / initial_fraction). Marge de 20 % pour la marge de maintenance.
            initial_stop = self._stop_distance(pair) / self._rule("initial_fraction")
            cap = max(1.0, 0.8 / initial_stop)
        return min(lev, cap, max_leverage)

    # ------------------------------------------------------------------ rule 3 : risque total
    def confirm_trade_entry(
        self,
        pair: str,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        current_time: datetime,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> bool:
        capital = self._capital()
        open_risk = sum(self._budget(t) for t in Trade.get_trades_proxy(is_open=True))
        if (
            capital > 0
            and open_risk + self._new_budget() > self._rule("max_total_risk") * capital + 1e-9
        ):
            logger.info(
                f"{pair}: risk guard, entry refused (open risk {open_risk:.2f} + new"
                f" > {100 * self._rule('max_total_risk'):.0f} % of {capital:.2f})"
            )
            return False
        return super().confirm_trade_entry(
            pair, order_type, amount, rate, time_in_force, current_time, entry_tag, side, **kwargs
        )
