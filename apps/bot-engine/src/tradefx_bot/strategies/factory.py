"""Strategy Factory mapping strategy_catalog codes to pure BaseStrategy instances."""

from __future__ import annotations

from typing import Any

from tradefx_bot.core.config import (
    SMCStrategyParams,
    SnDStrategyParams,
    SnRStrategyParams,
)
from tradefx_bot.strategies.base import BaseStrategy
from tradefx_bot.strategies.smc_strategy import SMCStrategy
from tradefx_bot.strategies.snd_strategy import SnDStrategy
from tradefx_bot.strategies.snr_multi_tf import SnRMultiTFStrategy

SUPPORTED_STRATEGIES = ("SNR_MULTI_TF_V1", "SND_V1", "SMC_V1")


def build_strategy(strategy_code: str, raw_params: dict[str, Any] | None = None) -> BaseStrategy:
    """Instantiates and validates a modular strategy by its database catalog code."""
    code = strategy_code.upper().strip()
    params_dict = dict(raw_params or {})
    # Strip runtime-only keys (like auto_be_rr) before strict strategy Pydantic validation
    params_dict.pop("auto_be_rr", None)

    if code == "SNR_MULTI_TF_V1":
        return SnRMultiTFStrategy(SnRStrategyParams(**params_dict))
    if code == "SND_V1":
        return SnDStrategy(SnDStrategyParams(**params_dict))
    if code == "SMC_V1":
        return SMCStrategy(SMCStrategyParams(**params_dict))
    raise ValueError(f"Unsupported strategy_code '{strategy_code}'. Supported: {SUPPORTED_STRATEGIES}")
