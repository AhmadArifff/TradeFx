-- =============================================================================
-- TradeFX Supabase PostgreSQL Migration v1.2.1 (Production-Hardened)
-- Follows Supabase Security Checklist:
--   - Explicit TO authenticated / TO service_role (no deprecated auth.role())
--   - Wrapped (select auth.uid()) for Postgres initPlan caching
--   - Views with security_invoker = true
--   - Functions with SECURITY INVOKER + SET search_path = '' + explicit GRANT
--   - Zero hardcoded master data + Barakah 50/50 Profit-Sharing Journal
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- -----------------------------------------------------------------------------
-- 1. Helper Trigger: auto-update updated_at
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.tg_set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

-- -----------------------------------------------------------------------------
-- 2. strategy_catalog (Dynamic Master Data for Modular Strategies)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.strategy_catalog (
  code            text PRIMARY KEY,
  name            text NOT NULL,
  version         text NOT NULL,
  description     text NOT NULL,
  default_params  jsonb NOT NULL DEFAULT '{}'::jsonb,
  is_enabled      boolean NOT NULL DEFAULT true,
  created_at      timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 3. trading_accounts (1-2+ MT5 Accounts per Owner, Hedging Mode MVP)
--    NEVER stores MT5 passwords!
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.trading_accounts (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id          uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  label             text NOT NULL,
  broker_name       text NOT NULL,
  mt5_login         bigint NOT NULL,
  mt5_server        text NOT NULL,
  account_type      text NOT NULL CHECK (account_type IN ('DEMO', 'LIVE', 'PROP_FIRM')),
  margin_mode       text NOT NULL DEFAULT 'HEDGING' CHECK (margin_mode IN ('HEDGING')),
  account_currency  text NOT NULL DEFAULT 'USD',
  magic_number      integer NOT NULL DEFAULT 8801 CHECK (magic_number > 0),
  initial_balance   numeric(14,2) NOT NULL CHECK (initial_balance > 0),
  daily_reset_tz    text NOT NULL DEFAULT 'UTC',
  broker_server_tz  text NOT NULL DEFAULT 'UTC',
  daily_dd_basis    text NOT NULL DEFAULT 'MAX_BALANCE_EQUITY'
                    CHECK (daily_dd_basis IN ('EQUITY', 'BALANCE', 'MAX_BALANCE_EQUITY')),
  dd_mode           text NOT NULL DEFAULT 'STATIC'
                    CHECK (dd_mode IN ('STATIC', 'TRAILING_HWM')),
  safe_boot_paused  boolean NOT NULL DEFAULT true,
  is_active         boolean NOT NULL DEFAULT true,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_trading_accounts_login UNIQUE (owner_id, mt5_login, mt5_server)
);

-- -----------------------------------------------------------------------------
-- 4. user_preferences (Cross-Device Theme & Display Timezone)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.user_preferences (
  user_id                  uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  active_theme             text NOT NULL DEFAULT 'pixel'
                           CHECK (active_theme IN ('pixel', 'dark', 'fintech')),
  display_timezone         text NOT NULL DEFAULT 'Asia/Jakarta',
  default_account_id       uuid NULL REFERENCES public.trading_accounts(id) ON DELETE SET NULL,
  telegram_alerts_enabled  boolean NOT NULL DEFAULT false,
  updated_at               timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 5. account_runtime_state (Read-Only for Frontend; Bot-Only Write)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.account_runtime_state (
  account_id           uuid PRIMARY KEY REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id             uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  high_water_mark      numeric(14,2) NOT NULL,
  daily_start_balance  numeric(14,2) NOT NULL,
  daily_start_equity   numeric(14,2) NOT NULL,
  daily_reset_date     date NOT NULL DEFAULT CURRENT_DATE,
  last_processed_bars  jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at           timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 6. bot_configs (1-to-1 per Trading Account, Prop-Firm Friendly Defaults)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.bot_configs (
  id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id                  uuid NOT NULL UNIQUE REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id                    uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  strategy_code               text NOT NULL REFERENCES public.strategy_catalog(code),
  is_running                  boolean NOT NULL DEFAULT false,
  circuit_breaker_tripped     boolean NOT NULL DEFAULT false,
  circuit_breaker_reason      text NULL,
  sizing_mode                 text NOT NULL DEFAULT 'RISK_PERCENT'
                              CHECK (sizing_mode IN ('RISK_PERCENT', 'FIXED_LOT')),
  risk_per_trade_pct          numeric(5,2) NOT NULL DEFAULT 0.50
                              CHECK (risk_per_trade_pct > 0 AND risk_per_trade_pct <= 5.00),
  fixed_lot_size              numeric(6,2) NOT NULL DEFAULT 0.01
                              CHECK (fixed_lot_size >= 0.01 AND fixed_lot_size <= 50.00),
  daily_dd_soft_pause_pct     numeric(5,2) NOT NULL DEFAULT 2.20
                              CHECK (daily_dd_soft_pause_pct > 0),
  daily_dd_hard_close_pct     numeric(5,2) NOT NULL DEFAULT 2.70,
  max_daily_loss_pct          numeric(5,2) NOT NULL DEFAULT 3.00
                              CHECK (max_daily_loss_pct <= 20.00),
  max_overall_dd_pct          numeric(5,2) NOT NULL DEFAULT 8.00
                              CHECK (max_overall_dd_pct <= 50.00),
  auto_close_on_daily_cb      boolean NOT NULL DEFAULT true,
  auto_close_on_overall_cb    boolean NOT NULL DEFAULT true,
  max_open_positions          integer NOT NULL DEFAULT 2
                              CHECK (max_open_positions BETWEEN 1 AND 20),
  max_positions_per_symbol    integer NOT NULL DEFAULT 1
                              CHECK (max_positions_per_symbol >= 1),
  min_rr_ratio                numeric(4,2) NOT NULL DEFAULT 2.00
                              CHECK (min_rr_ratio >= 1.00 AND min_rr_ratio <= 10.00),
  max_margin_usage_pct        numeric(5,2) NOT NULL DEFAULT 50.00
                              CHECK (max_margin_usage_pct BETWEEN 5.00 AND 90.00),
  min_margin_level_pct        numeric(6,2) NOT NULL DEFAULT 300.00
                              CHECK (min_margin_level_pct >= 150.00),
  est_commission_per_lot      numeric(8,2) NOT NULL DEFAULT 0.00
                              CHECK (est_commission_per_lot >= 0),
  strategy_params             jsonb NOT NULL DEFAULT '{}'::jsonb,
  config_version              integer NOT NULL DEFAULT 1,
  updated_at                  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_bot_configs_dd_order CHECK (
    daily_dd_hard_close_pct > daily_dd_soft_pause_pct
    AND max_daily_loss_pct >= daily_dd_hard_close_pct
    AND max_overall_dd_pct >= max_daily_loss_pct
    AND max_positions_per_symbol <= max_open_positions
  )
);

-- Protect circuit_breaker_* fields from direct client manipulation (must use RESET_CB command)
CREATE OR REPLACE FUNCTION public.tg_protect_bot_config_cb()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  IF current_user = 'authenticated' THEN
    IF NEW.circuit_breaker_tripped IS DISTINCT FROM OLD.circuit_breaker_tripped
       OR NEW.circuit_breaker_reason IS DISTINCT FROM OLD.circuit_breaker_reason THEN
      RAISE EXCEPTION 'Direct modification of circuit_breaker fields is forbidden; issue RESET_CB command.';
    END IF;
    NEW.config_version := OLD.config_version + 1;
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_protect_bot_config_cb ON public.bot_configs;
CREATE TRIGGER trg_protect_bot_config_cb
BEFORE UPDATE ON public.bot_configs
FOR EACH ROW EXECUTE FUNCTION public.tg_protect_bot_config_cb();

-- -----------------------------------------------------------------------------
-- 7. symbol_session_rules (Per-Symbol Rules, DST Sessions & Swap-Free Auto-Close)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.symbol_session_rules (
  id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id               uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id                 uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  canonical_symbol         text NOT NULL,
  broker_symbol            text NOT NULL,
  is_enabled               boolean NOT NULL DEFAULT true,
  max_spread_points        integer NOT NULL CHECK (max_spread_points > 0),
  max_deviation_points     integer NOT NULL CHECK (max_deviation_points > 0),
  trade_24_7               boolean NOT NULL DEFAULT false,
  allow_weekend            boolean NOT NULL DEFAULT false,
  session_asia             boolean NOT NULL DEFAULT false,
  session_london           boolean NOT NULL DEFAULT true,
  session_new_york         boolean NOT NULL DEFAULT true,
  blackout_windows         jsonb NOT NULL DEFAULT '[]'::jsonb,
  auto_close_before_swap   boolean NOT NULL DEFAULT false,
  swap_close_utc_hhmm      text NOT NULL DEFAULT '23:45'
                           CHECK (swap_close_utc_hhmm ~ '^\d{2}:\d{2}$'),
  updated_at               timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_symbol_session_rules UNIQUE (account_id, canonical_symbol)
);

-- -----------------------------------------------------------------------------
-- 8. bot_heartbeats (1 Row per Account UPSERT, Instance Lease & Decision Radar)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.bot_heartbeats (
  account_id            uuid PRIMARY KEY REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id              uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  instance_id           uuid NOT NULL,
  lease_expires_at      timestamptz NOT NULL,
  bot_state             text NOT NULL CHECK (bot_state IN (
                          'BOOTING', 'PREFLIGHT_RECONCILE', 'RUNNING',
                          'PAUSED', 'CIRCUIT_BREAKER_TRIPPED', 'ERROR_RECONNECT'
                        )),
  mt5_connected         boolean NOT NULL DEFAULT false,
  algo_trading_allowed  boolean NOT NULL DEFAULT false,
  balance               numeric(14,2) NOT NULL DEFAULT 0,
  equity                numeric(14,2) NOT NULL DEFAULT 0,
  free_margin           numeric(14,2) NOT NULL DEFAULT 0,
  margin_level_pct      numeric(8,2) NULL,
  floating_pnl          numeric(14,2) NOT NULL DEFAULT 0,
  daily_pnl             numeric(14,2) NOT NULL DEFAULT 0,
  daily_dd_used_pct     numeric(6,2) NOT NULL DEFAULT 0,
  overall_dd_used_pct   numeric(6,2) NOT NULL DEFAULT 0,
  open_positions_count  integer NOT NULL DEFAULT 0,
  live_spreads          jsonb NOT NULL DEFAULT '{}'::jsonb,
  last_eval_summary     jsonb NOT NULL DEFAULT '[]'::jsonb,
  cpu_mem_mb            numeric(8,2) NULL,
  engine_version        text NULL,
  last_seen_at          timestamptz NOT NULL DEFAULT now()
);

-- Server-side anti-clock-skew staleness View (security_invoker = true per Supabase guide)
CREATE OR REPLACE VIEW public.v_bot_heartbeat_status
WITH (security_invoker = true) AS
SELECT
  hb.*,
  GREATEST(0, EXTRACT(EPOCH FROM (now() - hb.last_seen_at))::integer) AS staleness_seconds,
  CASE
    WHEN EXTRACT(EPOCH FROM (now() - hb.last_seen_at)) <= 35 THEN 'ONLINE'
    WHEN EXTRACT(EPOCH FROM (now() - hb.last_seen_at)) <= 75 THEN 'DEGRADED'
    ELSE 'OFFLINE'
  END AS connection_status
FROM public.bot_heartbeats hb;

-- -----------------------------------------------------------------------------
-- 9. bot_commands (Remote Command Bus: Idempotent, TTL, Atomic Claim)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.bot_commands (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id       uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id         uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  idempotency_key  uuid NOT NULL UNIQUE,
  command_type     text NOT NULL CHECK (command_type IN (
                     'START', 'PAUSE', 'PANIC_CLOSE_BOT', 'PANIC_CLOSE_ALL',
                     'CLOSE_TICKET', 'RELOAD_CONFIG', 'RESET_CB', 'SYNC_NOW'
                   )),
  payload          jsonb NOT NULL DEFAULT '{}'::jsonb,
  status           text NOT NULL DEFAULT 'PENDING' CHECK (status IN (
                     'PENDING', 'ACK', 'EXECUTED', 'PARTIAL_FAILED', 'FAILED', 'EXPIRED'
                   )),
  claimed_by       uuid NULL,
  result_message   text NULL,
  result_payload   jsonb NOT NULL DEFAULT '{}'::jsonb,
  expires_at       timestamptz NOT NULL,
  acked_at         timestamptz NULL,
  executed_at      timestamptz NULL,
  created_at       timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 10. trades (Read-Only for Frontend; Keyed by mt5_position_id)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.trades (
  id                         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id                 uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id                   uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  mt5_position_id            bigint NOT NULL,
  entry_deal_ticket          bigint NULL,
  magic_number               integer NOT NULL,
  canonical_symbol           text NOT NULL,
  broker_symbol              text NOT NULL,
  side                       text NOT NULL CHECK (side IN ('BUY', 'SELL')),
  requested_volume           numeric(8,2) NOT NULL,
  filled_volume              numeric(8,2) NOT NULL,
  open_price                 numeric(16,5) NOT NULL,
  stop_loss                  numeric(16,5) NULL,
  take_profit                numeric(16,5) NULL,
  close_price                numeric(16,5) NULL,
  commission                 numeric(12,2) NOT NULL DEFAULT 0,
  estimated_exit_commission  numeric(12,2) NOT NULL DEFAULT 0,
  swap                       numeric(12,2) NOT NULL DEFAULT 0,
  net_profit                 numeric(14,2) NOT NULL DEFAULT 0,
  risk_amount_usd            numeric(12,2) NULL,
  achieved_rr                numeric(6,2) NULL,
  status                     text NOT NULL CHECK (status IN ('OPEN', 'CLOSED', 'CANCELLED')),
  mt5_close_reason_code      smallint NULL,
  close_reason               text NULL,
  close_deals_json           jsonb NOT NULL DEFAULT '[]'::jsonb,
  strategy_code              text NOT NULL,
  session_tag                text NULL,
  signal_metadata            jsonb NOT NULL DEFAULT '{}'::jsonb,
  opened_at                  timestamptz NOT NULL,
  closed_at                  timestamptz NULL,
  CONSTRAINT uq_trades_account_position UNIQUE (account_id, mt5_position_id)
);

-- -----------------------------------------------------------------------------
-- 11. equity_snapshots, backtest_runs, alert_logs
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.equity_snapshots (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  account_id   uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id     uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  balance      numeric(14,2) NOT NULL,
  equity       numeric(14,2) NOT NULL,
  daily_pnl    numeric(14,2) NOT NULL DEFAULT 0,
  recorded_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.backtest_runs (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id          uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  strategy_code     text NOT NULL REFERENCES public.strategy_catalog(code),
  canonical_symbol  text NOT NULL,
  htf_timeframe     text NOT NULL,
  ltf_timeframe     text NOT NULL,
  start_date        date NOT NULL,
  end_date          date NOT NULL,
  total_trades      integer NOT NULL DEFAULT 0,
  win_rate_pct      numeric(6,2) NOT NULL DEFAULT 0,
  profit_factor     numeric(8,2) NOT NULL DEFAULT 0,
  max_dd_pct        numeric(6,2) NOT NULL DEFAULT 0,
  net_return_pct    numeric(8,2) NOT NULL DEFAULT 0,
  params_snapshot   jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes             text NULL,
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.alert_logs (
  id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  account_id        uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id          uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  severity          text NOT NULL CHECK (severity IN ('INFO', 'WARN', 'CRITICAL')),
  category          text NOT NULL,
  message           text NOT NULL,
  dedup_key         text NULL,
  sent_to_telegram  boolean NOT NULL DEFAULT false,
  telegram_error    text NULL,
  created_at        timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 12. Barakah 50/50 Profit-Sharing Journal Tables (v1.2.0)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.profit_sharing_configs (
  account_id                 uuid PRIMARY KEY REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id                   uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  is_enabled                 boolean NOT NULL DEFAULT true,
  owner_share_pct            numeric(5,2) NOT NULL DEFAULT 50.00
                             CHECK (owner_share_pct >= 0 AND owner_share_pct <= 100),
  charity_share_pct          numeric(5,2) NOT NULL DEFAULT 50.00
                             CHECK (charity_share_pct >= 0 AND charity_share_pct <= 100),
  settlement_cadence         text NOT NULL DEFAULT 'WEEKLY'
                             CHECK (settlement_cadence IN ('WEEKLY', 'MONTHLY', 'ON_WITHDRAWAL')),
  profit_sharing_hwm         numeric(14,2) NOT NULL DEFAULT 0,
  swap_free_warning_enabled  boolean NOT NULL DEFAULT true,
  updated_at                 timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_profit_sharing_100 CHECK (owner_share_pct + charity_share_pct = 100.00)
);

CREATE TABLE IF NOT EXISTS public.charity_buckets (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id         uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  code             text NOT NULL,
  name             text NOT NULL,
  allocation_pct   numeric(5,2) NOT NULL CHECK (allocation_pct > 0 AND allocation_pct <= 100),
  priority_order   smallint NOT NULL CHECK (priority_order >= 1),
  dalil_reference  text NOT NULL,
  description      text NOT NULL,
  is_active        boolean NOT NULL DEFAULT true,
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_charity_buckets_owner_code UNIQUE (owner_id, code)
);

CREATE TABLE IF NOT EXISTS public.profit_sharing_ledgers (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id             uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id               uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  period_start           date NOT NULL,
  period_end             date NOT NULL,
  period_net_profit      numeric(14,2) NOT NULL,
  cumulative_net_profit  numeric(14,2) NOT NULL,
  hwm_before             numeric(14,2) NOT NULL,
  hwm_after              numeric(14,2) NOT NULL,
  allocatable_profit     numeric(14,2) NOT NULL CHECK (allocatable_profit >= 0),
  owner_share_amount     numeric(14,2) NOT NULL CHECK (owner_share_amount >= 0),
  charity_share_amount   numeric(14,2) NOT NULL CHECK (charity_share_amount >= 0),
  bucket_breakdown_json  jsonb NOT NULL DEFAULT '[]'::jsonb,
  currency               text NOT NULL DEFAULT 'USD',
  status                 text NOT NULL DEFAULT 'OPEN'
                         CHECK (status IN ('OPEN', 'LOCKED', 'FULLY_DISBURSED')),
  created_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.charity_disbursements (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id        uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  account_id      uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  ledger_id       uuid NULL REFERENCES public.profit_sharing_ledgers(id) ON DELETE SET NULL,
  bucket_id       uuid NOT NULL REFERENCES public.charity_buckets(id) ON DELETE RESTRICT,
  amount          numeric(14,2) NOT NULL CHECK (amount > 0),
  currency        text NOT NULL DEFAULT 'USD',
  recipient_name  text NOT NULL,
  channel         text NULL,
  notes           text NULL,
  disbursed_at    timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 13. Updated-at Triggers
-- -----------------------------------------------------------------------------
DO $$
DECLARE
  tbl text;
BEGIN
  FOREACH tbl IN ARRAY ARRAY[
    'trading_accounts', 'user_preferences', 'account_runtime_state',
    'symbol_session_rules', 'profit_sharing_configs', 'charity_buckets'
  ]
  LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS trg_%s_updated_at ON public.%I;', tbl, tbl);
    EXECUTE format(
      'CREATE TRIGGER trg_%s_updated_at BEFORE UPDATE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.tg_set_updated_at();',
      tbl, tbl
    );
  END LOOP;
END;
$$;

-- -----------------------------------------------------------------------------
-- 14. Performance Indexes (Anti-N+1 & Partial Queue Index)
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_bot_commands_pending
  ON public.bot_commands (account_id, created_at ASC)
  WHERE status = 'PENDING';

CREATE INDEX IF NOT EXISTS idx_trades_account_status_opened
  ON public.trades (account_id, status, opened_at DESC);

CREATE INDEX IF NOT EXISTS idx_equity_snapshots_account_time
  ON public.equity_snapshots (account_id, recorded_at DESC);

CREATE INDEX IF NOT EXISTS idx_alert_logs_account_time
  ON public.alert_logs (account_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_profit_ledgers_account_period
  ON public.profit_sharing_ledgers (account_id, period_end DESC);

CREATE INDEX IF NOT EXISTS idx_charity_disbursements_owner_time
  ON public.charity_disbursements (owner_id, disbursed_at DESC);

-- -----------------------------------------------------------------------------
-- 15. Atomic RPC Functions (No SECURITY DEFINER privilege leaks)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.get_server_time()
RETURNS timestamptz
LANGUAGE sql
SECURITY INVOKER
SET search_path = ''
AS $$
  SELECT now();
$$;

CREATE OR REPLACE FUNCTION public.claim_pending_commands(
  p_account_id uuid,
  p_instance_id uuid
)
RETURNS SETOF public.bot_commands
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  -- 1. Atomically expire stale commands past TTL
  UPDATE public.bot_commands
  SET status = 'EXPIRED',
      result_message = 'TTL exceeded before bot claim'
  WHERE account_id = p_account_id
    AND status = 'PENDING'
    AND expires_at < now();

  -- 2. Atomically claim valid PENDING commands (prevents split-brain double execution)
  RETURN QUERY
  UPDATE public.bot_commands
  SET status = 'ACK',
      claimed_by = p_instance_id,
      acked_at = now()
  WHERE id IN (
    SELECT id
    FROM public.bot_commands
    WHERE account_id = p_account_id
      AND status = 'PENDING'
      AND expires_at >= now()
    ORDER BY created_at ASC
    FOR UPDATE SKIP LOCKED
  )
  RETURNING *;
END;
$$;

CREATE OR REPLACE FUNCTION public.get_equity_curve(
  p_account_id uuid,
  p_range text DEFAULT '7D'
)
RETURNS TABLE (
  bucket_time timestamptz,
  balance numeric(14,2),
  equity numeric(14,2),
  daily_pnl numeric(14,2)
)
LANGUAGE sql
SECURITY INVOKER
SET search_path = ''
AS $$
  WITH params AS (
    SELECT
      CASE upper(p_range)
        WHEN '7D'  THEN interval '7 days'
        WHEN '30D' THEN interval '30 days'
        ELSE interval '3650 days'
      END AS lookback,
      CASE upper(p_range)
        WHEN '7D'  THEN interval '15 minutes'
        WHEN '30D' THEN interval '1 hour'
        ELSE interval '1 day'
      END AS step_size
  ),
  bucketed AS (
    SELECT
      date_bin(p.step_size, s.recorded_at, timestamptz '2020-01-01 00:00:00+00') AS b_time,
      s.balance,
      s.equity,
      s.daily_pnl,
      row_number() OVER (
        PARTITION BY date_bin(p.step_size, s.recorded_at, timestamptz '2020-01-01 00:00:00+00')
        ORDER BY s.recorded_at DESC
      ) AS rn
    FROM public.equity_snapshots s
    CROSS JOIN params p
    WHERE s.account_id = p_account_id
      AND s.recorded_at >= now() - p.lookback
  )
  SELECT b_time AS bucket_time, balance, equity, daily_pnl
  FROM bucketed
  WHERE rn = 1
  ORDER BY b_time ASC;
$$;

REVOKE ALL ON FUNCTION public.claim_pending_commands(uuid, uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_pending_commands(uuid, uuid) TO service_role;

REVOKE ALL ON FUNCTION public.get_server_time() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.get_server_time() TO authenticated, service_role;

REVOKE ALL ON FUNCTION public.get_equity_curve(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.get_equity_curve(uuid, text) TO authenticated, service_role;

-- -----------------------------------------------------------------------------
-- 16. Row Level Security (RLS) Policies (Strict Owner Isolation)
-- -----------------------------------------------------------------------------
ALTER TABLE public.strategy_catalog ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trading_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.account_runtime_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bot_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.symbol_session_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bot_heartbeats ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bot_commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trades ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.equity_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.backtest_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.alert_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profit_sharing_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.charity_buckets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profit_sharing_ledgers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.charity_disbursements ENABLE ROW LEVEL SECURITY;

-- strategy_catalog: read-only for authenticated
DROP POLICY IF EXISTS strategy_catalog_select ON public.strategy_catalog;
CREATE POLICY strategy_catalog_select ON public.strategy_catalog
  FOR SELECT TO authenticated USING (true);

-- user_preferences: full CRUD for own row
DROP POLICY IF EXISTS user_preferences_all ON public.user_preferences;
CREATE POLICY user_preferences_all ON public.user_preferences
  FOR ALL TO authenticated
  USING (user_id = (select auth.uid()))
  WITH CHECK (user_id = (select auth.uid()));

-- trading_accounts: full CRUD for own accounts
DROP POLICY IF EXISTS trading_accounts_all ON public.trading_accounts;
CREATE POLICY trading_accounts_all ON public.trading_accounts
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (owner_id = (select auth.uid()));

-- bot_configs: SELECT + INSERT + UPDATE for own accounts (trigger blocks CB reset)
DROP POLICY IF EXISTS bot_configs_select ON public.bot_configs;
CREATE POLICY bot_configs_select ON public.bot_configs
  FOR SELECT TO authenticated
  USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS bot_configs_insert ON public.bot_configs;
CREATE POLICY bot_configs_insert ON public.bot_configs
  FOR INSERT TO authenticated
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

DROP POLICY IF EXISTS bot_configs_update ON public.bot_configs;
CREATE POLICY bot_configs_update ON public.bot_configs
  FOR UPDATE TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

-- symbol_session_rules: full CRUD for own accounts
DROP POLICY IF EXISTS symbol_session_rules_all ON public.symbol_session_rules;
CREATE POLICY symbol_session_rules_all ON public.symbol_session_rules
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

-- bot_commands: SELECT & append-only INSERT PENDING (NO UPDATE / NO DELETE from client!)
DROP POLICY IF EXISTS bot_commands_select ON public.bot_commands;
CREATE POLICY bot_commands_select ON public.bot_commands
  FOR SELECT TO authenticated
  USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS bot_commands_insert ON public.bot_commands;
CREATE POLICY bot_commands_insert ON public.bot_commands
  FOR INSERT TO authenticated
  WITH CHECK (
    owner_id = (select auth.uid())
    AND status = 'PENDING'
    AND expires_at <= now() + interval '5 minutes'
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

-- Read-only tables for frontend (written strictly by Bot Engine via service_role)
DROP POLICY IF EXISTS account_runtime_state_select ON public.account_runtime_state;
CREATE POLICY account_runtime_state_select ON public.account_runtime_state
  FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS bot_heartbeats_select ON public.bot_heartbeats;
CREATE POLICY bot_heartbeats_select ON public.bot_heartbeats
  FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS trades_select ON public.trades;
CREATE POLICY trades_select ON public.trades
  FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS equity_snapshots_select ON public.equity_snapshots;
CREATE POLICY equity_snapshots_select ON public.equity_snapshots
  FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS alert_logs_select ON public.alert_logs;
CREATE POLICY alert_logs_select ON public.alert_logs
  FOR SELECT TO authenticated USING (owner_id = (select auth.uid()));

-- backtest_runs & Barakah 50/50 Journal tables: full CRUD for owner
DROP POLICY IF EXISTS backtest_runs_all ON public.backtest_runs;
CREATE POLICY backtest_runs_all ON public.backtest_runs
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS profit_sharing_configs_all ON public.profit_sharing_configs;
CREATE POLICY profit_sharing_configs_all ON public.profit_sharing_configs
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

DROP POLICY IF EXISTS charity_buckets_all ON public.charity_buckets;
CREATE POLICY charity_buckets_all ON public.charity_buckets
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (owner_id = (select auth.uid()));

DROP POLICY IF EXISTS profit_sharing_ledgers_all ON public.profit_sharing_ledgers;
CREATE POLICY profit_sharing_ledgers_all ON public.profit_sharing_ledgers
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

DROP POLICY IF EXISTS charity_disbursements_all ON public.charity_disbursements;
CREATE POLICY charity_disbursements_all ON public.charity_disbursements
  FOR ALL TO authenticated
  USING (owner_id = (select auth.uid()))
  WITH CHECK (
    owner_id = (select auth.uid())
    AND EXISTS (
      SELECT 1 FROM public.trading_accounts ta
      WHERE ta.id = account_id AND ta.owner_id = (select auth.uid())
    )
  );

-- -----------------------------------------------------------------------------
-- 17. Supabase Realtime Publication (Strict 4-Table Scope to Stay Under 2M Cap)
-- -----------------------------------------------------------------------------
DO $$
DECLARE
  rt_tbl text;
BEGIN
  IF EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
    FOREACH rt_tbl IN ARRAY ARRAY['bot_heartbeats', 'bot_commands', 'trades', 'bot_configs']
    LOOP
      IF NOT EXISTS (
        SELECT 1 FROM pg_publication_tables
        WHERE pubname = 'supabase_realtime' AND schemaname = 'public' AND tablename = rt_tbl
      ) THEN
        EXECUTE format('ALTER PUBLICATION supabase_realtime ADD TABLE public.%I;', rt_tbl);
      END IF;
    END LOOP;
  END IF;
END;
$$;
