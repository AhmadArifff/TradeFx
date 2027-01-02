-- =============================================================================
-- TradeFX Migration: Market Analysis Snapshots (OHLCV + Strategy Zone Marking)
-- Stores compact UPSERT snapshots (1 row per account/symbol/timeframe, ~10 KB)
-- so Web & Mobile render exact anti-repaint zones without exposing MT5 ports.
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.market_analysis_snapshots (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id uuid NOT NULL REFERENCES public.trading_accounts(id) ON DELETE CASCADE,
  owner_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  canonical_symbol text NOT NULL,
  broker_symbol text NOT NULL,
  timeframe text NOT NULL CHECK (timeframe IN ('M15', 'M30', 'H1', 'H4')),
  strategy_code text NOT NULL,
  price_digits integer NOT NULL DEFAULT 2 CHECK (price_digits >= 0 AND price_digits <= 6),
  point_size numeric(12,6) NOT NULL DEFAULT 0.01 CHECK (point_size > 0),
  candles_json jsonb NOT NULL DEFAULT '[]'::jsonb,
  zones_json jsonb NOT NULL DEFAULT '[]'::jsonb,
  ema_series_json jsonb NOT NULL DEFAULT '[]'::jsonb,
  analysis_summary_json jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (account_id, canonical_symbol, timeframe)
);

CREATE INDEX IF NOT EXISTS idx_market_analysis_owner
  ON public.market_analysis_snapshots (owner_id);

ALTER TABLE public.market_analysis_snapshots ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS market_analysis_owner_select ON public.market_analysis_snapshots;
CREATE POLICY market_analysis_owner_select
  ON public.market_analysis_snapshots
  FOR SELECT
  TO authenticated
  USING (owner_id = (SELECT auth.uid()));

GRANT SELECT ON TABLE public.market_analysis_snapshots TO authenticated;
GRANT ALL PRIVILEGES ON TABLE public.market_analysis_snapshots TO service_role;

DO $$
BEGIN
  ALTER PUBLICATION supabase_realtime ADD TABLE public.market_analysis_snapshots;
EXCEPTION
  WHEN duplicate_object THEN NULL;
END $$;

NOTIFY pgrst, 'reload schema';
