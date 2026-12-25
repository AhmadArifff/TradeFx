<script setup lang="ts">
import { FlaskConical } from 'lucide-vue-next'

const { backtests } = useTradefxData()
</script>

<template>
  <div class="space-y-5">
    <div>
      <h1 class="tfx-heading text-base font-bold">Backtest Lab</h1>
      <p class="text-xs text-muted">
        Perbandingan hasil simulasi lokal (True UTC + Bid/Ask spread + komisi + slippage) dari Python Event Backtester.
      </p>
    </div>

    <div v-if="backtests.length === 0" class="tfx-card p-6 sm:p-8 text-center space-y-3">
      <div class="mx-auto w-12 h-12 rounded-btn bg-elevated border border-subtle flex items-center justify-center text-accent">
        <FlaskConical class="w-6 h-6" />
      </div>
      <h2 class="tfx-heading text-sm font-bold">Belum Ada Ringkasan Backtest di Cloud</h2>
      <p class="text-xs sm:text-sm text-secondary max-w-md mx-auto">
        Jalankan backtest lokal pada data <code>.parquet</code> MT5 dengan perintah CLI:
      </p>
      <pre class="bg-canvas border border-subtle rounded-btn p-3 text-xs tfx-num text-left max-w-md mx-auto overflow-x-auto">tradefx fetch-data --bars 5000
tradefx backtest --symbol XAUUSD --balance 10000</pre>
    </div>

    <div v-else class="space-y-2.5">
      <div
        v-for="bt in backtests"
        :key="bt.id"
        class="tfx-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs tfx-num"
      >
        <div class="space-y-1">
          <div class="font-bold text-sm">
            {{ bt.canonical_symbol }} &middot; {{ bt.strategy_code }}
          </div>
          <div class="text-secondary">
            HTF {{ bt.htf_timeframe }} / LTF {{ bt.ltf_timeframe }} &middot; {{ bt.start_date }} s/d {{ bt.end_date }}
          </div>
        </div>
        <div class="grid grid-cols-4 gap-3 text-right">
          <div>
            <div class="text-muted text-[10px]">Trades</div>
            <div class="font-bold">{{ bt.total_trades }}</div>
          </div>
          <div>
            <div class="text-muted text-[10px]">WinRate</div>
            <div class="font-bold">{{ bt.win_rate_pct }}%</div>
          </div>
          <div>
            <div class="text-muted text-[10px]">PF</div>
            <div class="font-bold">{{ bt.profit_factor }}</div>
          </div>
          <div>
            <div class="text-muted text-[10px]">Return</div>
            <div class="font-bold" :class="Number(bt.net_return_pct) >= 0 ? 'text-profit' : 'text-loss'">
              {{ Number(bt.net_return_pct) >= 0 ? '+' : '' }}{{ bt.net_return_pct }}%
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
