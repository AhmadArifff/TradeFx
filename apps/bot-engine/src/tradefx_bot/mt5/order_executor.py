"""Production MT5 order execution & batch close with magic_number isolation and PARTIAL_FAILED."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from tradefx_bot.mt5.connector import MT5Connector, resolve_filling_mode
from tradefx_bot.mt5.retcodes import RetcodeCategory, classify_retcode


@dataclass(frozen=True)
class OrderExecutionResult:
    ok: bool
    retcode: int
    category: RetcodeCategory
    message: str
    position_id: int | None = None
    deal_ticket: int | None = None
    filled_volume: float = 0.0
    price: float = 0.0


@dataclass
class BatchCloseResult:
    status: str  # EXECUTED | PARTIAL_FAILED | FAILED
    closed_positions: list[dict[str, Any]] = field(default_factory=list)
    failed_positions: list[dict[str, Any]] = field(default_factory=list)


class MT5OrderExecutor:
    """Executes market entries & safe closes with dynamic filling_mode and 3x transient retry."""

    def __init__(self, connector: MT5Connector, magic_number: int) -> None:
        self.connector = connector
        self.magic_number = magic_number

    def open_market_order(
        self,
        *,
        broker_symbol: str,
        side: str,
        volume: float,
        stop_loss: float,
        take_profit: float,
        deviation_points: int = 100,
        comment: str = "TradeFX",
        max_retries: int = 2,
    ) -> OrderExecutionResult:
        mt5 = self.connector._get_mt5()
        info = mt5.symbol_info(broker_symbol)
        if info is None:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, f"Symbol {broker_symbol} unavailable"
            )

        filling_mode = resolve_filling_mode(int(info.filling_mode))
        order_type = mt5.ORDER_TYPE_BUY if side.upper() == "BUY" else mt5.ORDER_TYPE_SELL

        for attempt in range(max_retries + 1):
            tick = mt5.symbol_info_tick(broker_symbol)
            if tick is None:
                return OrderExecutionResult(
                    False, -1, RetcodeCategory.FATAL_REJECT, f"No tick for {broker_symbol}"
                )
            price = float(tick.ask) if side.upper() == "BUY" else float(tick.bid)
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": broker_symbol,
                "volume": float(volume),
                "type": order_type,
                "price": price,
                "sl": float(stop_loss),
                "tp": float(take_profit),
                "deviation": int(deviation_points),
                "magic": int(self.magic_number),
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_mode,
            }

            check = mt5.order_check(request)
            if check is not None and int(check.retcode) not in (0, 10009):
                rc = classify_retcode(int(check.retcode))
                return OrderExecutionResult(
                    False,
                    rc.code,
                    rc.category,
                    f"order_check rejected: {rc.name} ({getattr(check, 'comment', '')})",
                )

            res = mt5.order_send(request)
            if res is None:
                return OrderExecutionResult(
                    False, -1, RetcodeCategory.FATAL_REJECT, f"order_send returned None: {mt5.last_error()}"
                )
            rc = classify_retcode(int(res.retcode))
            if rc.category in (RetcodeCategory.SUCCESS, RetcodeCategory.PARTIAL_SUCCESS):
                return OrderExecutionResult(
                    ok=True,
                    retcode=rc.code,
                    category=rc.category,
                    message=rc.name,
                    position_id=int(getattr(res, "order", 0)) or None,
                    deal_ticket=int(getattr(res, "deal", 0)) or None,
                    filled_volume=float(getattr(res, "volume", volume)),
                    price=float(getattr(res, "price", price)),
                )
            if rc.should_retry and attempt < max_retries:
                time.sleep(0.5)
                continue
            return OrderExecutionResult(
                False, rc.code, rc.category, f"{rc.name}: {getattr(res, 'comment', '')}"
            )

        return OrderExecutionResult(False, -1, RetcodeCategory.FATAL_REJECT, "Exhausted retries")

    def close_position(
        self,
        position: Any,
        *,
        deviation_points: int = 300,
        comment: str = "TradeFX_CLOSE",
        max_retries: int = 3,
    ) -> OrderExecutionResult:
        mt5 = self.connector._get_mt5()
        broker_symbol = str(position.symbol)
        info = mt5.symbol_info(broker_symbol)
        if info is None:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, f"Symbol {broker_symbol} unavailable"
            )
        filling_mode = resolve_filling_mode(int(info.filling_mode))
        is_buy_pos = int(position.type) == mt5.POSITION_TYPE_BUY
        close_type = mt5.ORDER_TYPE_SELL if is_buy_pos else mt5.ORDER_TYPE_BUY

        for attempt in range(max_retries + 1):
            tick = mt5.symbol_info_tick(broker_symbol)
            if tick is None:
                return OrderExecutionResult(
                    False, -1, RetcodeCategory.FATAL_REJECT, f"No tick for {broker_symbol}"
                )
            price = float(tick.bid) if is_buy_pos else float(tick.ask)
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": broker_symbol,
                "position": int(position.ticket),
                "volume": float(position.volume),
                "type": close_type,
                "price": price,
                "deviation": int(deviation_points),
                "magic": int(self.magic_number),
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_mode,
            }
            res = mt5.order_send(request)
            if res is None:
                return OrderExecutionResult(
                    False, -1, RetcodeCategory.FATAL_REJECT, f"close order_send None: {mt5.last_error()}"
                )
            rc = classify_retcode(int(res.retcode))
            if rc.category in (RetcodeCategory.SUCCESS, RetcodeCategory.PARTIAL_SUCCESS):
                return OrderExecutionResult(
                    ok=True,
                    retcode=rc.code,
                    category=rc.category,
                    message=rc.name,
                    position_id=int(position.ticket),
                    deal_ticket=int(getattr(res, "deal", 0)) or None,
                    filled_volume=float(getattr(res, "volume", position.volume)),
                    price=float(getattr(res, "price", price)),
                )
            if rc.should_retry and attempt < max_retries:
                time.sleep(0.5)
                continue
            return OrderExecutionResult(
                False, rc.code, rc.category, f"{rc.name}: {getattr(res, 'comment', '')}"
            )
        return OrderExecutionResult(False, -1, RetcodeCategory.FATAL_REJECT, "Exhausted close retries")

    def close_positions_batch(self, *, only_bot_magic: bool = True) -> BatchCloseResult:
        """Closes bot-only (or all) open positions and accurately reports PARTIAL_FAILED."""
        mt5 = self.connector._get_mt5()
        positions = mt5.positions_get() or []
        targets = [
            p for p in positions if (not only_bot_magic) or int(p.magic) == self.magic_number
        ]
        if not targets:
            return BatchCloseResult(status="EXECUTED")

        closed: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        for pos in targets:
            res = self.close_position(pos)
            if res.ok:
                closed.append(
                    {
                        "position_id": int(pos.ticket),
                        "symbol": str(pos.symbol),
                        "volume": res.filled_volume,
                        "close_price": res.price,
                        "deal_ticket": res.deal_ticket,
                    }
                )
            else:
                failed.append(
                    {
                        "position_id": int(pos.ticket),
                        "symbol": str(pos.symbol),
                        "retcode": res.retcode,
                        "reason": res.message,
                    }
                )

        if not failed:
            status = "EXECUTED"
        elif closed:
            status = "PARTIAL_FAILED"
        else:
            status = "FAILED"
        return BatchCloseResult(status=status, closed_positions=closed, failed_positions=failed)

    def modify_position_sltp(
        self,
        position: Any,
        *,
        new_sl: float,
        new_tp: float | None = None,
    ) -> OrderExecutionResult:
        """Modifies SL/TP of an open MT5 position (e.g. Auto-Breakeven) respecting stops/freeze levels."""
        mt5 = self.connector._get_mt5()
        broker_symbol = str(position.symbol)
        info = mt5.symbol_info(broker_symbol)
        tick = mt5.symbol_info_tick(broker_symbol)
        if info is None or tick is None:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, f"Symbol/tick {broker_symbol} unavailable"
            )

        digits = int(getattr(info, "digits", 2))
        point = float(getattr(info, "point", 0.01))
        min_dist = max(
            int(getattr(info, "trade_stops_level", 0)),
            int(getattr(info, "trade_freeze_level", 0)),
        ) * point
        is_buy = int(position.type) == mt5.POSITION_TYPE_BUY
        cur_price = float(tick.bid) if is_buy else float(tick.ask)
        rounded_sl = round(float(new_sl), digits)
        target_tp = round(float(new_tp if new_tp is not None else position.tp), digits)

        if is_buy and (cur_price - rounded_sl) < min_dist:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, "SL too close to bid (stops/freeze level)"
            )
        if not is_buy and (rounded_sl - cur_price) < min_dist:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, "SL too close to ask (stops/freeze level)"
            )

        request = {
            "action": getattr(mt5, "TRADE_ACTION_SLTP", 6),
            "symbol": broker_symbol,
            "position": int(position.ticket),
            "sl": rounded_sl,
            "tp": target_tp,
            "magic": int(self.magic_number),
        }
        res = mt5.order_send(request)
        if res is None:
            return OrderExecutionResult(
                False, -1, RetcodeCategory.FATAL_REJECT, f"modify order_send None: {mt5.last_error()}"
            )
        rc = classify_retcode(int(res.retcode))
        return OrderExecutionResult(
            ok=rc.category in (RetcodeCategory.SUCCESS, RetcodeCategory.PARTIAL_SUCCESS),
            retcode=rc.code,
            category=rc.category,
            message=rc.name,
            position_id=int(position.ticket),
            price=rounded_sl,
        )
