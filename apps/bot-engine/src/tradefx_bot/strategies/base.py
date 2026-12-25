"""Pure/stateless BaseStrategy contract shared by Live Engine and Local Backtester."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import pandas as pd


class SignalAction(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass(frozen=True)
class TradeSignal:
    action: SignalAction
    canonical_symbol: str
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    zone_id: str = ""
    reason: str = "NO_SIGNAL"
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseStrategy(ABC):
    """Strategies must be pure: no MT5 IPC, no wall-clock reads, no DB writes."""

    code: str = "BASE"

    @abstractmethod
    def evaluate(
        self,
        *,
        canonical_symbol: str,
        htf_df: pd.DataFrame,
        ltf_df: pd.DataFrame,
        current_bid: float,
        current_ask: float,
        used_zone_counts: dict[str, int] | None = None,
        bars_since_last_sl: int | None = None,
    ) -> TradeSignal:
        """Evaluates closed HTF & LTF True-UTC OHLCV dataframes and returns a TradeSignal."""
