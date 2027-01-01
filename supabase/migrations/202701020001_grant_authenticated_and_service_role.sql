-- =============================================================================
-- TradeFX Migration: Explicit Least-Privilege PostgreSQL GRANTs (Data API + RLS)
-- Fixes "permission denied for table trading_accounts" when tables are created
-- via direct PostgreSQL connection without Supabase Studio default grants.
-- Every table remains strictly protected by Row Level Security (RLS).
-- =============================================================================

GRANT USAGE ON SCHEMA public TO authenticated, service_role;

-- Bot Engine (service_role): full access to all tables and sequences
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO service_role;

-- Authenticated Owner (Web Nuxt 3 & Mobile Flutter): strictly least-privilege per RLS matrix
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.user_preferences,
  public.trading_accounts,
  public.symbol_session_rules,
  public.backtest_runs,
  public.profit_sharing_configs,
  public.charity_buckets,
  public.profit_sharing_ledgers,
  public.charity_disbursements
TO authenticated;

-- bot_configs: SELECT, INSERT, UPDATE only (trigger blocks direct CB reset)
GRANT SELECT, INSERT, UPDATE ON TABLE public.bot_configs TO authenticated;

-- bot_commands: append-only INSERT PENDING + SELECT (NO UPDATE, NO DELETE)
GRANT SELECT, INSERT ON TABLE public.bot_commands TO authenticated;

-- Strictly Read-Only tables & server-side View for frontend clients
GRANT SELECT ON TABLE
  public.strategy_catalog,
  public.account_runtime_state,
  public.bot_heartbeats,
  public.v_bot_heartbeat_status,
  public.trades,
  public.equity_snapshots,
  public.alert_logs
TO authenticated;

-- Reload PostgREST schema cache immediately
NOTIFY pgrst, 'reload schema';
