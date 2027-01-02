export type ThemeId = 'pixel' | 'dark' | 'fintech'
export type TimeframeCode = 'M1' | 'M3' | 'M5' | 'M15' | 'M30' | 'H1' | 'H4' | 'D1'
export type ConnectionStatus = 'ONLINE' | 'DEGRADED' | 'OFFLINE' | 'NEVER_CONNECTED'
export type BotState =
  | 'BOOTING'
  | 'PREFLIGHT_RECONCILE'
  | 'RUNNING'
  | 'PAUSED'
  | 'CIRCUIT_BREAKER_TRIPPED'
  | 'ERROR_RECONNECT'

export interface TradingAccount {
  id: string
  owner_id: string
  label: string
  broker_name: string
  mt5_login: number
  mt5_server: string
  account_type: 'DEMO' | 'LIVE' | 'PROP_FIRM'
  margin_mode: 'HEDGING'
  account_currency: string
  magic_number: number
  initial_balance: number
  daily_reset_tz: string
  broker_server_tz: string
  daily_dd_basis: 'EQUITY' | 'BALANCE' | 'MAX_BALANCE_EQUITY'
  dd_mode: 'STATIC' | 'TRAILING_HWM'
  safe_boot_paused: boolean
  is_active: boolean
}

export interface EvalRadarItem {
  time_utc?: string
  symbol: string
  decision: string
  reason: string
}

export interface HeartbeatStatus {
  account_id: string
  bot_state: BotState
  mt5_connected: boolean
  algo_trading_allowed: boolean
  balance: number
  equity: number
  free_margin: number
  margin_level_pct: number | null
  floating_pnl: number
  daily_pnl: number
  daily_dd_used_pct: number
  overall_dd_used_pct: number
  open_positions_count: number
  live_spreads: Record<string, number>
  last_eval_summary: EvalRadarItem[]
  cpu_mem_mb: number | null
  engine_version: string | null
  last_seen_at: string
  staleness_seconds: number
  connection_status: ConnectionStatus
}

export interface BotConfig {
  id: string
  account_id: string
  owner_id: string
  strategy_code: string
  is_running: boolean
  circuit_breaker_tripped: boolean
  circuit_breaker_reason: string | null
  sizing_mode: 'RISK_PERCENT' | 'FIXED_LOT'
  risk_per_trade_pct: number
  fixed_lot_size: number
  daily_dd_soft_pause_pct: number
  daily_dd_hard_close_pct: number
  max_daily_loss_pct: number
  max_overall_dd_pct: number
  auto_close_on_daily_cb: boolean
  auto_close_on_overall_cb: boolean
  max_open_positions: number
  max_positions_per_symbol: number
  min_rr_ratio: number
  max_margin_usage_pct: number
  min_margin_level_pct: number
  est_commission_per_lot: number
  strategy_params: Record<string, unknown>
  config_version: number
}

export interface SymbolSessionRule {
  id: string
  account_id: string
  owner_id: string
  canonical_symbol: string
  broker_symbol: string
  is_enabled: boolean
  max_spread_points: number
  max_deviation_points: number
  trade_24_7: boolean
  allow_weekend: boolean
  session_asia: boolean
  session_london: boolean
  session_new_york: boolean
  blackout_windows: Array<{ tz: string; start: string; end: string; reason: string }>
  auto_close_before_swap: boolean
  swap_close_utc_hhmm: string
}

export interface TradeRecord {
  id: string
  account_id: string
  mt5_position_id: number
  magic_number: number
  canonical_symbol: string
  broker_symbol: string
  side: 'BUY' | 'SELL'
  requested_volume: number
  filled_volume: number
  open_price: number
  stop_loss: number | null
  take_profit: number | null
  close_price: number | null
  commission: number
  swap: number
  net_profit: number
  achieved_rr: number | null
  status: 'OPEN' | 'CLOSED' | 'CANCELLED'
  close_reason: string | null
  strategy_code: string
  session_tag: string | null
  signal_metadata?: {
    risk_score?: number
    risk_grade?: 'LOW_RISK' | 'MEDIUM_RISK' | 'HIGH_RISK'
    risk_grade_label?: string
    signal_reason?: string
    rr_target?: number
  } | null
  opened_at: string
  closed_at: string | null
}

export interface BotCommand {
  id: string
  account_id: string
  command_type:
    | 'START'
    | 'PAUSE'
    | 'PANIC_CLOSE_BOT'
    | 'PANIC_CLOSE_ALL'
    | 'CLOSE_TICKET'
    | 'RELOAD_CONFIG'
    | 'RESET_CB'
    | 'SYNC_NOW'
  status: 'PENDING' | 'ACK' | 'EXECUTED' | 'PARTIAL_FAILED' | 'FAILED' | 'EXPIRED'
  result_message: string | null
  result_payload: Record<string, unknown>
  created_at: string
  executed_at: string | null
}

export interface EquityPoint {
  bucket_time: string
  balance: number
  equity: number
  daily_pnl: number
}

export interface BacktestRun {
  id: string
  strategy_code: string
  canonical_symbol: string
  htf_timeframe: string
  ltf_timeframe: string
  start_date: string
  end_date: string
  total_trades: number
  win_rate_pct: number
  profit_factor: number
  max_dd_pct: number
  net_return_pct: number
  notes: string | null
  created_at: string
}

export interface ProfitSharingConfig {
  account_id: string
  owner_id: string
  is_enabled: boolean
  owner_share_pct: number
  charity_share_pct: number
  settlement_cadence: 'WEEKLY' | 'MONTHLY' | 'ON_WITHDRAWAL'
  profit_sharing_hwm: number
  swap_free_warning_enabled: boolean
}

export interface CharityBucket {
  id: string
  owner_id: string
  code: string
  name: string
  allocation_pct: number
  priority_order: number
  dalil_reference: string
  description: string
  is_active: boolean
}

export interface ProfitSharingLedger {
  id: string
  account_id: string
  period_start: string
  period_end: string
  period_net_profit: number
  cumulative_net_profit: number
  hwm_before: number
  hwm_after: number
  allocatable_profit: number
  owner_share_amount: number
  charity_share_amount: number
  bucket_breakdown_json: Array<{ code: string; name: string; pct: number; amount: number }>
  currency: string
  status: 'OPEN' | 'LOCKED' | 'FULLY_DISBURSED'
  created_at: string
}

export interface CharityDisbursement {
  id: string
  account_id: string
  ledger_id: string | null
  bucket_id: string
  amount: number
  currency: string
  recipient_name: string
  channel: string | null
  notes: string | null
  disbursed_at: string
}

export interface ChartCandle {
  time: number
  open: number
  high: number
  low: number
  close: number
}

export interface ChartEmaPoint {
  time: number
  value: number
}

export interface ChartZone {
  id: string
  kind: 'BULL_FVG' | 'BEAR_FVG' | 'DEMAND' | 'SUPPLY' | 'SUPPORT' | 'RESISTANCE'
  polarity: 'BULL' | 'BEAR'
  label: string
  low: number
  high: number
  start_time: number
  touches: number
  used_count: number
  distance_pts: number
}

export interface EntryRiskFactor {
  code: string
  label: string
  score: number
  max_score: number
  status: 'PASS' | 'WARN' | 'FAIL'
  detail: string
}

export interface EntryPlanAnalysis {
  status: 'TRIGGERED_NOW' | 'PLANNED_PULLBACK' | 'NO_ZONE'
  side: 'BUY' | 'SELL'
  scenario_label: string
  zone_label: string
  distance_pts: number
  entry_price: number
  stop_loss: number
  take_profit: number
  rr_ratio: number
  sl_atr_mult: number
  currency: string
  est_lot: number
  est_risk_money: number | null
  est_reward_money: number | null
  risk_pct_actual: number | null
  lot_exceeds_risk_budget: boolean
  score: number
  grade: 'LOW_RISK' | 'MEDIUM_RISK' | 'HIGH_RISK'
  grade_label: string
  factors: EntryRiskFactor[]
}

export interface ForecastWaypoint {
  time: number
  value: number
  label: string
  note: string
}

export interface ForecastProjectedZone {
  low: number
  high: number
  start_time: number
  end_time: number
  polarity: 'BULL' | 'BEAR'
  label: string
}

export interface PathForecast {
  method: string
  primary_side: 'BUY' | 'SELL'
  primary_probability_pct: number
  alt_probability_pct: number
  pattern_sample_count: number
  pattern_similarity_pct: number
  pattern_bull_pct: number
  pattern_bear_pct: number
  bar_seconds: number
  primary_path: ForecastWaypoint[]
  alt_path: ForecastWaypoint[]
  projected_zone: ForecastProjectedZone
  disclaimer: string
}

export interface MarketAnalysisSummary {
  strategy_code: string
  htf_timeframe: string
  ltf_timeframe: string
  htf_bias: 'BULL' | 'BEAR' | 'NEUTRAL'
  bos_bias: 'BULL' | 'BEAR' | 'NEUTRAL'
  ema_bias: 'BULL' | 'BEAR' | 'NEUTRAL'
  ema_period: number
  current_bid: number
  current_ask: number
  current_mid: number
  spread_points: number
  max_spread_points: number
  spread_ok: boolean
  session_ok: boolean
  session_reason: string
  news_blocked: boolean
  news_reason: string
  market_closed_weekend: boolean
  signal_action: 'BUY' | 'SELL' | 'HOLD'
  signal_reason: string
  verdict_title: string
  verdict_detail: string
  nearest_bull_zone: ChartZone | null
  nearest_bear_zone: ChartZone | null
  active_zones_total: number
  displayed_zones_count: number
  entry_plan?: EntryPlanAnalysis | null
  forecast?: PathForecast | null
}

export interface MarketAnalysisSnapshot {
  id: string
  account_id: string
  owner_id: string
  canonical_symbol: string
  broker_symbol: string
  timeframe: TimeframeCode
  strategy_code: string
  price_digits: number
  point_size: number
  candles_json: ChartCandle[]
  zones_json: ChartZone[]
  ema_series_json: ChartEmaPoint[]
  analysis_summary_json: MarketAnalysisSummary
  updated_at: string
}
