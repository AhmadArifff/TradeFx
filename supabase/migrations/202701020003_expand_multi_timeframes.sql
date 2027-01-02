-- =============================================================================
-- TradeFX Migration: Expand market_analysis_snapshots to all 8 MT5 Timeframes
-- Supports M1, M3, M5, M15, M30, H1, H4, D1 (16 UPSERT rows across XAU + BTC).
-- =============================================================================

ALTER TABLE public.market_analysis_snapshots
  DROP CONSTRAINT IF EXISTS market_analysis_snapshots_timeframe_check;

ALTER TABLE public.market_analysis_snapshots
  ADD CONSTRAINT market_analysis_snapshots_timeframe_check
  CHECK (timeframe IN ('M1', 'M3', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'));

NOTIFY pgrst, 'reload schema';
