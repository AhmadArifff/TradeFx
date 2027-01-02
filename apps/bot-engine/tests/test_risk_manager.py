"""Tests for 8-Gate Prop-Firm Friendly RiskManager, 2-Tier CB, and Filling Mode."""

from datetime import UTC, datetime

from tradefx_bot.core.config import DailyDDBasis, RiskConfig, SymbolSessionRule
from tradefx_bot.mt5.connector import (
    MT5_MARGIN_MODE_RETAIL_HEDGING,
    MT5_MARGIN_MODE_RETAIL_NETTING,
    MT5_ORDER_FILLING_FOK,
    MT5_ORDER_FILLING_IOC,
    MT5_ORDER_FILLING_RETURN,
    SymbolSpec,
    resolve_filling_mode,
)
from tradefx_bot.risk.risk_manager import CircuitBreakerLevel, PortfolioState, RiskManager


def _spec(spread_points: int = 18, stops_level: int = 10) -> SymbolSpec:
    return SymbolSpec(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDm",
        digits=3,
        point=0.001,
        spread_points=spread_points,
        bid=2650.00,
        ask=2650.18,
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        trade_stops_level=stops_level,
        trade_freeze_level=5,
        filling_mode=MT5_ORDER_FILLING_IOC,
        filling_mode_name="IOC",
        contract_size=100.0,
        swap_mode=0,
        swap_long=0.0,
        swap_short=0.0,
    )


def _rule() -> SymbolSessionRule:
    return SymbolSessionRule(
        canonical_symbol="XAUUSD",
        broker_symbol="XAUUSDm",
        max_spread_points=35,
        max_deviation_points=30,
        session_london=True,
        session_new_york=True,
    )


def _london_time() -> datetime:
    return datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


def test_filling_mode_bitmask_resolution() -> None:
    assert resolve_filling_mode(2) == MT5_ORDER_FILLING_IOC
    assert resolve_filling_mode(3) == MT5_ORDER_FILLING_IOC
    assert resolve_filling_mode(1) == MT5_ORDER_FILLING_FOK
    assert resolve_filling_mode(0) == MT5_ORDER_FILLING_RETURN


def test_prop_firm_max_balance_equity_two_tier_circuit_breaker() -> None:
    rm = RiskManager(
        RiskConfig(
            daily_dd_basis=DailyDDBasis.MAX_BALANCE_EQUITY,
            daily_dd_soft_pause_pct=2.2,
            daily_dd_hard_close_pct=2.7,
            max_daily_loss_pct=3.0,
            auto_close_on_daily_cb=True,
        )
    )
    # Basis = max(10000, 9800) = 10000. True equity = 9770 -> 2.3% loss -> SOFT PAUSE
    p_soft = PortfolioState(
        balance=9850,
        equity=9775,
        floating_swap=-5,
        free_margin=9000,
        margin_used=500,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=9800,
    )
    dd_soft = rm.evaluate_drawdown(p_soft)
    assert dd_soft.cb_level == CircuitBreakerLevel.DAILY_SOFT_PAUSE
    assert dd_soft.should_close_positions is False

    # True equity = 9720 -> 2.8% loss -> HARD CLOSE (protects 3.0% prop-firm limit!)
    p_hard = PortfolioState(
        balance=9850,
        equity=9720,
        free_margin=9000,
        margin_used=500,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=9800,
    )
    dd_hard = rm.evaluate_drawdown(p_hard)
    assert dd_hard.cb_level == CircuitBreakerLevel.DAILY_HARD_CLOSE
    assert dd_hard.should_close_positions is True


def test_eight_gates_approve_valid_entry_and_block_margin_and_netting() -> None:
    rm = RiskManager(RiskConfig(risk_per_trade_pct=0.5, min_rr_ratio=2.0, max_margin_usage_pct=50.0))
    portfolio = PortfolioState(
        balance=10000,
        equity=10000,
        free_margin=10000,
        margin_used=0,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=10000,
        margin_mode=MT5_MARGIN_MODE_RETAIL_HEDGING,
    )

    # 10 USD SL distance * 100 contract_size = $1000 loss per 1.0 lot -> 0.5% ($50) => 0.05 lot
    res = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        symbol_spec=_spec(),
        symbol_rule=_rule(),
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: vol * 100.0 * p / 100.0,
    )
    assert res.approved is True
    assert res.lot_size == 0.05

    # Gate 8 Margin Guard: tiny leverage causes huge margin requirement -> BLOCKED
    res_margin = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        symbol_spec=_spec(),
        symbol_rule=_rule(),
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: 6000.0,  # > 50% of 10,000 free margin
    )
    assert res_margin.approved is False
    assert res_margin.reason.startswith("INSUFFICIENT_MARGIN_GUARD")

    # Gate 1 Netting Mode blocked in MVP
    p_netting = PortfolioState(**{**portfolio.__dict__, "margin_mode": MT5_MARGIN_MODE_RETAIL_NETTING})
    res_net = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2670.0,
        symbol_spec=_spec(),
        symbol_rule=_rule(),
        portfolio=p_netting,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: 100.0,
    )
    assert res_net.approved is False
    assert res_net.reason == "NETTING_MODE_BLOCKED"


def test_risk_manager_allows_rounded_exact_two_to_one_rr() -> None:
    rm = RiskManager(RiskConfig(risk_per_trade_pct=0.5, min_rr_ratio=2.0))
    portfolio = PortfolioState(
        balance=10000,
        equity=10000,
        free_margin=10000,
        margin_used=0,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=10000,
        margin_mode=MT5_MARGIN_MODE_RETAIL_HEDGING,
    )
    # Simulated rounding leaves ratio at 1.9994 (should NOT falsely reject exact 1:2.0 setup)
    res = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=2650.000,
        stop_loss=2640.000,
        take_profit=2669.994,
        symbol_spec=_spec(),
        symbol_rule=_rule(),
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: vol * 100.0 * p / 100.0,
    )
    assert res.approved is True


def test_risk_manager_blocks_buy_sl_inside_spread_preventing_10016() -> None:
    rm = RiskManager(RiskConfig(risk_per_trade_pct=0.5, min_rr_ratio=2.0))
    wide_spec = SymbolSpec(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSDm",
        digits=2,
        point=0.01,
        spread_points=640,
        bid=49272.43,
        ask=49278.83,
        volume_min=0.01,
        volume_max=200.0,
        volume_step=0.01,
        trade_stops_level=0,
        trade_freeze_level=0,
        filling_mode=MT5_ORDER_FILLING_IOC,
        filling_mode_name="IOC",
        contract_size=1.0,
        swap_mode=0,
        swap_long=0.0,
        swap_short=0.0,
    )
    btc_rule = SymbolSessionRule(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSDm",
        max_spread_points=1500,
        max_deviation_points=500,
        trade_24_7=True,
        allow_weekend=True,
    )
    portfolio = PortfolioState(
        balance=10000,
        equity=10000,
        free_margin=10000,
        margin_used=0,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=10000,
        margin_mode=MT5_MARGIN_MODE_RETAIL_HEDGING,
    )
    # SL = 49273.83 is below ASK (49278.83) but ABOVE BID (49272.43) -> would fail MT5 10016!
    res = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=49278.83,
        stop_loss=49273.83,
        take_profit=49290.00,
        symbol_spec=wide_spec,
        symbol_rule=btc_rule,
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol,
        margin_calc=lambda s, sym, vol, p: 25.0,
    )
    assert res.approved is False
    assert res.reason == "BELOW_BROKER_STOPS_LEVEL"


def test_risk_manager_enforces_cumulative_open_risk_cap() -> None:
    rm = RiskManager(
        RiskConfig(
            risk_per_trade_pct=1.0,
            max_open_positions=10,
            max_positions_per_symbol=5,
            max_total_open_risk_pct=6.0,
            daily_dd_soft_pause_pct=5.0,
            daily_dd_hard_close_pct=6.5,
            max_daily_loss_pct=7.0,
            max_overall_dd_pct=15.0,
            min_rr_ratio=1.5,
        )
    )
    # 5.5% already at risk across open positions -> adding another 1.0% would hit 6.5% > 6.0% cap!
    portfolio = PortfolioState(
        balance=10000,
        equity=10000,
        free_margin=8000,
        margin_used=2000,
        initial_balance=10000,
        high_water_mark=10000,
        daily_start_balance=10000,
        daily_start_equity=10000,
        open_positions_total=4,
        open_positions_for_symbol=3,
        open_positions_risk_amount=550.0,
        margin_mode=MT5_MARGIN_MODE_RETAIL_HEDGING,
    )
    res = rm.evaluate_entry(
        utc_now=_london_time(),
        side="BUY",
        entry_price=2650.0,
        stop_loss=2640.0,
        take_profit=2665.0,
        symbol_spec=_spec(),
        symbol_rule=_rule(),
        portfolio=portfolio,
        profit_calc=lambda s, sym, vol, o, c: (c - o) * vol * 100.0,
        margin_calc=lambda s, sym, vol, p: 100.0,
    )
    assert res.approved is False
    assert res.reason.startswith("TOTAL_OPEN_RISK_CAP")

