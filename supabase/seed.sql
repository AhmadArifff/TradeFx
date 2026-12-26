-- =============================================================================
-- TradeFX Seed Data (Idempotent Master Catalog - v1.3.0 Walk-Forward Verified)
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
      "zone_padding_atr_mult": 0.40,
      "sl_buffer_atr_mult": 1.00,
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
    'Supply & Demand Impulse Base (RBD/DBR Anti-Repaint)',
    '1.0.0',
    'Deteksi zona Supply/Demand H1 berbasis candle base + impulse >= 1.0-1.2x ATR + retest M15 searah EMA50, SL >= 1.2x ATR.',
    '{
      "htf_timeframe": "H1",
      "ltf_timeframe": "M15",
      "base_body_max_atr_mult": 0.70,
      "impulse_body_atr_mult": 1.00,
      "max_zone_age_htf_bars": 80,
      "sl_buffer_atr_mult": 1.20,
      "min_sl_atr_mult": 1.20,
      "min_candle_atr_mult": 0.20,
      "require_pattern": false,
      "use_htf_ema_filter": true,
      "htf_ema_period": 50,
      "max_trades_per_zone": 1,
      "cooldown_bars_after_sl": 4,
      "min_rr_ratio": 2.0
    }'::jsonb,
    true
  ),
  (
    'SMC_V1',
    'Smart Money Concepts (FVG + HTF EMA/BOS + Auto-BE)',
    '1.0.0',
    'Strategi pemenang Walk-Forward 70/30: HTF Fair Value Gap (FVG) + filter tren EMA50/BOS + pullback M15 + SL 1.2x ATR + RR 1:2.5 + opsional Auto-BE 1:1.',
    '{
      "htf_timeframe": "H1",
      "ltf_timeframe": "M15",
      "fractal_period": 3,
      "fvg_min_gap_atr_mult": 0.25,
      "max_fvg_age_htf_bars": 60,
      "require_bos": false,
      "require_sweep": false,
      "sweep_lookback_ltf": 12,
      "sl_buffer_atr_mult": 1.20,
      "min_sl_atr_mult": 1.20,
      "min_candle_atr_mult": 0.20,
      "use_htf_ema_filter": true,
      "htf_ema_period": 50,
      "max_trades_per_zone": 1,
      "cooldown_bars_after_sl": 4,
      "min_rr_ratio": 2.5,
      "auto_be_rr": 1.0
    }'::jsonb,
    true
  )
ON CONFLICT (code) DO UPDATE SET
  name = EXCLUDED.name,
  version = EXCLUDED.version,
  description = EXCLUDED.description,
  default_params = EXCLUDED.default_params,
  is_enabled = EXCLUDED.is_enabled;
