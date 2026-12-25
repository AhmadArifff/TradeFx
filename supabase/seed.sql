-- =============================================================================
-- TradeFX Seed Data (Idempotent Master Catalog)
-- =============================================================================

INSERT INTO public.strategy_catalog (code, name, version, description, default_params, is_enabled)
VALUES
  (
    'SNR_MULTI_TF_V1',
    'Multi-Timeframe Support & Resistance (Anti-Repaint)',
    '1.0.0',
    'Deteksi zona SnR H1/H4 berbasis fractal terkonfirmasi + konfirmasi entry M15 closed candle, Bid/Ask aware, RR >= 1:2, cooldown post-SL.',
    '{
      "htf_timeframe": "H1",
      "ltf_timeframe": "M15",
      "fractal_period": 3,
      "min_zone_touches": 2,
      "zone_padding_atr_mult": 0.25,
      "sl_buffer_atr_mult": 0.30,
      "min_candle_atr_mult": 0.20,
      "use_htf_ema_filter": true,
      "htf_ema_period": 50,
      "max_trades_per_zone": 1,
      "cooldown_bars_after_sl": 4,
      "min_rr_ratio": 2.0
    }'::jsonb,
    true
  ),
  (
    'SND_V1',
    'Supply & Demand Zones (Post-MVP)',
    '0.1.0',
    'Strategi Supply & Demand berbasis Rally-Base-Drop / Drop-Base-Rally (dijadwalkan pasca forward test SnR stabil).',
    '{"htf_timeframe": "H1", "ltf_timeframe": "M15"}'::jsonb,
    false
  ),
  (
    'SMC_V1',
    'Smart Money Concepts (Post-MVP)',
    '0.1.0',
    'Strategi SMC mekanis: BOS, CHoCH, Fair Value Gap (FVG), dan Order Block (dijadwalkan pasca forward test SnR stabil).',
    '{"htf_timeframe": "H1", "ltf_timeframe": "M15"}'::jsonb,
    false
  )
ON CONFLICT (code) DO UPDATE SET
  name = EXCLUDED.name,
  version = EXCLUDED.version,
  description = EXCLUDED.description,
  default_params = EXCLUDED.default_params;
