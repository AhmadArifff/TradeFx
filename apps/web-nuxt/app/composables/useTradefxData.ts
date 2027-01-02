import type { RealtimeChannel } from '@supabase/supabase-js'
import type {
  BacktestRun,
  BotCommand,
  BotConfig,
  CharityBucket,
  CharityDisbursement,
  EquityPoint,
  HeartbeatStatus,
  MarketAnalysisSnapshot,
  ProfitSharingConfig,
  ProfitSharingLedger,
  SymbolSessionRule,
  TradeRecord,
  TradingAccount,
} from '~/types/database'

export const DEFAULT_FIVE_BUCKETS = [
  {
    code: 'PARENTS_KIN',
    name: 'Orang Tua & Kerabat Dekat',
    allocation_pct: 25,
    priority_order: 1,
    dalil_reference: 'QS. Al-Baqarah: 215; HR. Bukhari 1427 & 1461',
    description: 'Prioritas utama: dukungan orang tua serta kerabat dekat yang membutuhkan (2 pahala: sedekah + silaturahim).',
  },
  {
    code: 'POOR_WIDOWS',
    name: 'Fakir, Miskin & Janda Dhuafa',
    allocation_pct: 30,
    priority_order: 2,
    dalil_reference: 'QS. Al-Baqarah: 215; QS. At-Taubah: 60; HR. Bukhari 5353',
    description: 'Pangan harian, sembako, dan bantuan kebutuhan dasar bagi fakir miskin serta janda kurang mampu.',
  },
  {
    code: 'ORPHANS_EDU',
    name: 'Anak Yatim & Pendidikan / Ilmu',
    allocation_pct: 25,
    priority_order: 3,
    dalil_reference: 'QS. Al-Baqarah: 215; HR. Bukhari 5304; HR. Muslim 1631',
    description: 'Santunan anak yatim serta beasiswa/biaya belajar santri atau pelajar yang membutuhkan.',
  },
  {
    code: 'JARIYAH_WAQF',
    name: 'Sedekah Jariyah & Wakaf Produktif',
    allocation_pct: 15,
    priority_order: 4,
    dalil_reference: 'HR. Muslim 1631',
    description: 'Amal mengalir terus: masjid, sumur air bersih, mushaf, atau sarana fasilitas umum umat.',
  },
  {
    code: 'EMERGENCY_TRAVELER',
    name: 'Darurat & Ibnu Sabil',
    allocation_pct: 5,
    priority_order: 5,
    dalil_reference: 'QS. Al-Baqarah: 215',
    description: 'Musafir kehabisan bekal serta bantuan darurat musibah atau kesehatan mendadak di sekitar.',
  },
]

export function useTradefxData() {
  const { client, user } = useSupabase()

  const accounts = useState<TradingAccount[]>('tfx_accounts', () => [])
  const selectedAccountId = useState<string | null>('tfx_selected_account', () => null)
  const heartbeat = useState<HeartbeatStatus | null>('tfx_heartbeat', () => null)
  const botConfig = useState<BotConfig | null>('tfx_bot_config', () => null)
  const symbolRules = useState<SymbolSessionRule[]>('tfx_symbol_rules', () => [])
  const trades = useState<TradeRecord[]>('tfx_trades', () => [])
  const commands = useState<BotCommand[]>('tfx_commands', () => [])
  const equityCurve = useState<EquityPoint[]>('tfx_equity_curve', () => [])
  const backtests = useState<BacktestRun[]>('tfx_backtests', () => [])
  const marketSnapshots = useState<MarketAnalysisSnapshot[]>('tfx_market_snapshots', () => [])

  const profitConfig = useState<ProfitSharingConfig | null>('tfx_profit_config', () => null)
  const charityBuckets = useState<CharityBucket[]>('tfx_charity_buckets', () => [])
  const profitLedgers = useState<ProfitSharingLedger[]>('tfx_profit_ledgers', () => [])
  const disbursements = useState<CharityDisbursement[]>('tfx_disbursements', () => [])

  const displayTimezone = useState<string>('tfx_display_tz', () => 'Asia/Jakarta')
  const loading = useState<boolean>('tfx_loading', () => false)
  const toastMessage = useState<{ type: 'ok' | 'err'; text: string } | null>('tfx_toast', () => null)

  let activeChannel: RealtimeChannel | null = null

  const activeAccount = computed(
    () => accounts.value.find((a) => a.id === selectedAccountId.value) || null,
  )

  function showToast(type: 'ok' | 'err', text: string) {
    toastMessage.value = { type, text }
    setTimeout(() => {
      if (toastMessage.value?.text === text) toastMessage.value = null
    }, 4500)
  }

  async function loadAccounts() {
    if (!user.value) return
    const { data, error } = await client
      .from('trading_accounts')
      .select('*')
      .order('created_at', { ascending: true })
    if (error) {
      showToast('err', `Gagal memuat akun: ${error.message}`)
      return
    }
    accounts.value = (data || []) as TradingAccount[]
    if (!selectedAccountId.value && accounts.value.length > 0) {
      selectedAccountId.value = accounts.value[0].id
    }

    const pref = await client
      .from('user_preferences')
      .select('active_theme, display_timezone')
      .eq('user_id', user.value.id)
      .maybeSingle()
    if (pref.data?.display_timezone) {
      displayTimezone.value = pref.data.display_timezone
    }
  }

  async function loadAccountDashboard(range: '7D' | '30D' | 'ALL' = '7D') {
    const accId = selectedAccountId.value
    if (!accId || !user.value) return
    loading.value = true
    try {
      const [
        hbRes,
        cfgRes,
        rulesRes,
        tradesRes,
        cmdRes,
        eqRes,
        btRes,
        psCfgRes,
        bucketsRes,
        ledgersRes,
        disbRes,
        snapRes,
      ] = await Promise.all([
        client.from('v_bot_heartbeat_status').select('*').eq('account_id', accId).maybeSingle(),
        client.from('bot_configs').select('*').eq('account_id', accId).maybeSingle(),
        client.from('symbol_session_rules').select('*').eq('account_id', accId).order('canonical_symbol'),
        client.from('trades').select('*').eq('account_id', accId).order('opened_at', { ascending: false }).limit(200),
        client.from('bot_commands').select('*').eq('account_id', accId).order('created_at', { ascending: false }).limit(15),
        client.rpc('get_equity_curve', { p_account_id: accId, p_range: range }),
        client.from('backtest_runs').select('*').order('created_at', { ascending: false }).limit(30),
        client.from('profit_sharing_configs').select('*').eq('account_id', accId).maybeSingle(),
        client.from('charity_buckets').select('*').order('priority_order'),
        client.from('profit_sharing_ledgers').select('*').eq('account_id', accId).order('period_end', { ascending: false }),
        client.from('charity_disbursements').select('*').eq('account_id', accId).order('disbursed_at', { ascending: false }),
        client.from('market_analysis_snapshots').select('*').eq('account_id', accId).order('canonical_symbol'),
      ])

      heartbeat.value = (hbRes.data as HeartbeatStatus) || null
      botConfig.value = (cfgRes.data as BotConfig) || null
      symbolRules.value = (rulesRes.data as SymbolSessionRule[]) || []
      trades.value = (tradesRes.data as TradeRecord[]) || []
      commands.value = (cmdRes.data as BotCommand[]) || []
      equityCurve.value = (eqRes.data as EquityPoint[]) || []
      backtests.value = (btRes.data as BacktestRun[]) || []
      profitConfig.value = (psCfgRes.data as ProfitSharingConfig) || null
      charityBuckets.value = (bucketsRes.data as CharityBucket[]) || []
      profitLedgers.value = (ledgersRes.data as ProfitSharingLedger[]) || []
      disbursements.value = (disbRes.data as CharityDisbursement[]) || []
      marketSnapshots.value = (snapRes.data as MarketAnalysisSnapshot[]) || []
    } catch (err) {
      console.error('[TradeFX loadAccountDashboard]', err)
      showToast('err', 'Gagal sinkronisasi data dari Supabase.')
    } finally {
      loading.value = false
    }
  }

  async function loadEquityCurve(range: '7D' | '30D' | 'ALL') {
    const accId = selectedAccountId.value
    if (!accId) return
    const { data } = await client.rpc('get_equity_curve', { p_account_id: accId, p_range: range })
    equityCurve.value = (data as EquityPoint[]) || []
  }

  function subscribeFilteredRealtime() {
    unsubscribeRealtime()
    const accId = selectedAccountId.value
    if (!accId || !import.meta.client || document.visibilityState === 'hidden') return

    activeChannel = client
      .channel(`tfx-acc-${accId}`)
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'bot_heartbeats', filter: `account_id=eq.${accId}` },
        () => {
          loadAccountDashboard()
        },
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'bot_commands', filter: `account_id=eq.${accId}` },
        () => {
          loadAccountDashboard()
        },
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'trades', filter: `account_id=eq.${accId}` },
        () => {
          loadAccountDashboard()
        },
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'market_analysis_snapshots', filter: `account_id=eq.${accId}` },
        () => {
          loadAccountDashboard()
        },
      )
      .subscribe()
  }

  function unsubscribeRealtime() {
    if (activeChannel) {
      client.removeChannel(activeChannel)
      activeChannel = null
    }
  }

  async function sendCommand(
    commandType: BotCommand['command_type'],
    payload: Record<string, unknown> = {},
    ttlSeconds = 60,
  ) {
    const accId = selectedAccountId.value
    if (!accId || !user.value) return false
    const expiresAt = new Date(Date.now() + ttlSeconds * 1000).toISOString()
    const { error } = await client.from('bot_commands').insert({
      account_id: accId,
      owner_id: user.value.id,
      idempotency_key: crypto.randomUUID(),
      command_type: commandType,
      payload,
      status: 'PENDING',
      expires_at: expiresAt,
    })
    if (error) {
      showToast('err', `Perintah ${commandType} ditolak: ${error.message}`)
      return false
    }
    showToast('ok', `Perintah ${commandType} dikirim ke Command Bus (TTL ${ttlSeconds}s).`)
    await loadAccountDashboard()
    return true
  }

  /**
   * 1-Click Onboarding: seeds Exness Demo #416738842 + 8-Gate Config + XAU/BTC Rules + 5 Barakah Buckets
   */
  async function quickSetupExnessDemo() {
    if (!user.value) return false
    loading.value = true
    try {
      const ownerId = user.value.id
      const { data: acc, error: accErr } = await client
        .from('trading_accounts')
        .insert({
          owner_id: ownerId,
          label: 'Exness Demo #416738842',
          broker_name: 'Exness',
          mt5_login: 416738842,
          mt5_server: 'Exness-MT5Trial14',
          account_type: 'DEMO',
          margin_mode: 'HEDGING',
          account_currency: 'IDR',
          magic_number: 8801,
          initial_balance: 4000000,
          daily_reset_tz: 'UTC',
          broker_server_tz: 'UTC',
          daily_dd_basis: 'MAX_BALANCE_EQUITY',
          dd_mode: 'STATIC',
          safe_boot_paused: true,
        })
        .select()
        .single()
      if (accErr || !acc) throw new Error(accErr?.message || 'Gagal membuat akun')

      await client.from('bot_configs').insert({
        account_id: acc.id,
        owner_id: ownerId,
        strategy_code: 'SNR_MULTI_TF_V1',
        is_running: false,
        sizing_mode: 'RISK_PERCENT',
        risk_per_trade_pct: 0.5,
        daily_dd_soft_pause_pct: 2.2,
        daily_dd_hard_close_pct: 2.7,
        max_daily_loss_pct: 3.0,
        max_overall_dd_pct: 8.0,
        max_open_positions: 2,
        max_positions_per_symbol: 1,
        min_rr_ratio: 2.0,
        est_commission_per_lot: 0,
      })

      const { error: ruleErr } = await client.from('symbol_session_rules').insert([
        {
          account_id: acc.id,
          owner_id: ownerId,
          canonical_symbol: 'XAUUSD',
          broker_symbol: 'XAUUSDm',
          max_spread_points: 350,
          max_deviation_points: 300,
          trade_24_7: false,
          allow_weekend: false,
          session_asia: false,
          session_london: true,
          session_new_york: true,
          blackout_windows: [{ tz: 'UTC', start: '21:00', end: '22:15', reason: 'Gold Rollover' }],
          auto_close_before_swap: false,
          swap_close_utc_hhmm: '23:45',
        },
        {
          account_id: acc.id,
          owner_id: ownerId,
          canonical_symbol: 'BTCUSD',
          broker_symbol: 'BTCUSDm',
          max_spread_points: 1500,
          max_deviation_points: 500,
          trade_24_7: true,
          allow_weekend: true,
          session_asia: true,
          session_london: true,
          session_new_york: true,
          blackout_windows: [],
          auto_close_before_swap: true,
          swap_close_utc_hhmm: '23:45',
        },
      ])
      if (ruleErr) throw new Error(ruleErr.message)

      await client.from('profit_sharing_configs').insert({
        account_id: acc.id,
        owner_id: ownerId,
        is_enabled: true,
        owner_share_pct: 50,
        charity_share_pct: 50,
        settlement_cadence: 'WEEKLY',
        profit_sharing_hwm: 0,
        swap_free_warning_enabled: true,
      })

      await client.from('charity_buckets').upsert(
        DEFAULT_FIVE_BUCKETS.map((b) => ({ ...b, owner_id: ownerId })),
        { onConflict: 'owner_id,code' },
      )

      selectedAccountId.value = acc.id
      await loadAccounts()
      await loadAccountDashboard()
      showToast('ok', 'Akun Exness Demo & 5 Pos Barakah 50/50 berhasil disiapkan!')
      return true
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Gagal setup awal'
      showToast('err', msg)
      return false
    } finally {
      loading.value = false
    }
  }

  function exportCsv(filename: string, rows: Record<string, unknown>[]) {
    if (!import.meta.client || rows.length === 0) {
      showToast('err', 'Tidak ada data untuk diekspor.')
      return
    }
    const headers = Object.keys(rows[0])
    const escapeCell = (val: unknown) => {
      const str = val === null || val === undefined ? '' : String(val)
      return `"${str.replaceAll('"', '""')}"`
    }
    const csv = [
      headers.join(','),
      ...rows.map((r) => headers.map((h) => escapeCell(r[h])).join(',')),
    ].join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
    showToast('ok', `Export ${filename} berhasil diunduh.`)
  }

  return {
    accounts,
    selectedAccountId,
    activeAccount,
    heartbeat,
    botConfig,
    symbolRules,
    trades,
    commands,
    equityCurve,
    backtests,
    marketSnapshots,
    profitConfig,
    charityBuckets,
    profitLedgers,
    disbursements,
    displayTimezone,
    loading,
    toastMessage,
    showToast,
    loadAccounts,
    loadAccountDashboard,
    loadEquityCurve,
    subscribeFilteredRealtime,
    unsubscribeRealtime,
    sendCommand,
    quickSetupExnessDemo,
    exportCsv,
  }
}
