import 'package:flutter/material.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/data/tradefx_repository.dart';

class CockpitTab extends StatelessWidget {
  final Map<String, dynamic> account;
  final TradeFxDashboardSnapshot snapshot;
  final Future<void> Function(String commandType, {Map<String, dynamic> payload, int ttl}) onCommand;
  final Future<void> Function() onRefresh;

  const CockpitTab({
    super.key,
    required this.account,
    required this.snapshot,
    required this.onCommand,
    required this.onRefresh,
  });

  Future<void> _confirmPanic(BuildContext context, {required bool allManual}) async {
    final t = context.tfx;
    final phraseCtrl = TextEditingController();
    final connStatus = (snapshot.heartbeat?['connection_status'] ?? 'NEVER_CONNECTED').toString();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setLocal) => AlertDialog(
          backgroundColor: t.bgSurface,
          title: Text(
            allManual ? 'DARURAT: Close All' : 'Panic Close Bot',
            style: tfxHeadingStyle(t, size: 13),
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (connStatus == 'OFFLINE' || connStatus == 'NEVER_CONNECTED')
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    'PERINGATAN: Bot sedang $connStatus. Perintah akan EXPIRED dalam 60s. Tutup langsung di MT5!',
                    style: TextStyle(color: t.loss, fontSize: 12, fontWeight: FontWeight.bold),
                  ),
                ),
              Text(
                allManual
                    ? 'Menutup seluruh posisi termasuk trade manual dan memaksa PAUSED. Ketik CLOSE ALL:'
                    : 'Menutup posisi Magic #${account['magic_number']} dan memaksa PAUSED. Posisi manual aman.',
                style: TextStyle(color: t.textSecondary, fontSize: 12),
              ),
              if (allManual) ...[
                const SizedBox(height: 10),
                TextField(
                  controller: phraseCtrl,
                  onChanged: (_) => setLocal(() {}),
                  decoration: const InputDecoration(
                    hintText: 'CLOSE ALL',
                    border: OutlineInputBorder(),
                  ),
                ),
              ],
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Batal')),
            ElevatedButton(
              style: ElevatedButton.styleFrom(backgroundColor: t.loss, foregroundColor: Colors.white),
              onPressed: (!allManual || phraseCtrl.text.trim().toUpperCase() == 'CLOSE ALL')
                  ? () => Navigator.pop(ctx, true)
                  : null,
              child: const Text('Eksekusi'),
            ),
          ],
        ),
      ),
    );
    phraseCtrl.dispose();
    if (confirmed == true) {
      await onCommand(allManual ? 'PANIC_CLOSE_ALL' : 'PANIC_CLOSE_BOT', ttl: 60);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    final hb = snapshot.heartbeat;
    final cfg = snapshot.botConfig;
    final currency = (account['account_currency'] ?? 'USD').toString();
    final connStatus = (hb?['connection_status'] ?? 'NEVER_CONNECTED').toString();
    final botState = (hb?['bot_state'] ?? connStatus).toString();
    final algoAllowed = hb == null ? true : (hb['algo_trading_allowed'] == true);
    final equity = ((hb?['equity'] ?? account['initial_balance'] ?? 0) as num).toDouble();
    final dailyPnl = ((hb?['daily_pnl'] ?? 0) as num).toDouble();
    final ddUsed = ((hb?['daily_dd_used_pct'] ?? 0) as num).toDouble();
    final ddLimit = ((cfg?['max_daily_loss_pct'] ?? 3.0) as num).toDouble();
    final softPauseLimit = ((cfg?['daily_dd_soft_pause_pct'] ?? 2.2) as num).toDouble();
    final remainingRatio = ddLimit > 0 ? ((ddLimit - ddUsed) / ddLimit).clamp(0.0, 1.0) : 0.0;
    final filledSegments = (remainingRatio * 10).round();

    final openTrades = snapshot.trades.where((tr) => tr['status'] == 'OPEN').toList();
    final radar = (hb?['last_eval_summary'] as List?)?.cast<Map<String, dynamic>>() ?? const [];

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(account['label'].toString(), style: tfxHeadingStyle(t, size: 14)),
                    Text(
                      'MT5 #${account['mt5_login']} · Magic #${account['magic_number']}',
                      style: tfxMonoStyle(t, size: 11, color: t.textMuted),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: t.bgSurface,
                  border: Border.all(
                    color: connStatus == 'ONLINE' ? t.profit : t.loss,
                    width: t.borderWidth,
                  ),
                  borderRadius: BorderRadius.circular(t.buttonRadius),
                ),
                child: Text(
                  t.statusCopy(botState),
                  style: tfxMonoStyle(
                    t,
                    size: 11,
                    color: connStatus == 'ONLINE' ? t.profit : t.loss,
                    weight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
          if (!algoAllowed) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: t.bgSurface,
                border: Border.all(color: t.loss, width: 2),
                borderRadius: BorderRadius.circular(t.cardRadius),
              ),
              child: Text(
                'ALGO TRADING DISABLED DI MT5 (retcode 10027). Aktifkan Algo Trading di terminal MT5.',
                style: TextStyle(color: t.loss, fontSize: 12, fontWeight: FontWeight.w700),
              ),
            ),
          ],
          const SizedBox(height: 14),
          // Equity & Daily PnL Grid
          Row(
            children: [
              Expanded(
                child: Container(
                  decoration: tfxCardDecoration(t),
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Equity ($currency)', style: TextStyle(fontSize: 11, color: t.textMuted)),
                      const SizedBox(height: 4),
                      Text(equity.toStringAsFixed(2), style: tfxMonoStyle(t, size: 16, weight: FontWeight.w700)),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Container(
                  decoration: tfxCardDecoration(t),
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Daily Net PnL', style: TextStyle(fontSize: 11, color: t.textMuted)),
                      const SizedBox(height: 4),
                      Text(
                        '${dailyPnl >= 0 ? '+' : ''}${dailyPnl.toStringAsFixed(2)}',
                        style: tfxMonoStyle(
                          t,
                          size: 16,
                          color: dailyPnl >= 0 ? t.profit : t.loss,
                          weight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          // Daily DD Budget (RPG Segmented HP Bar in Pixel Theme)
          Container(
            decoration: tfxCardDecoration(t),
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      t.id == TradeFxThemeId.pixel ? 'DD HP BUDGET' : 'Daily DD Budget',
                      style: TextStyle(fontSize: 12, color: t.textMuted, fontWeight: FontWeight.w600),
                    ),
                    Text(
                      '${(remainingRatio * 100).round()}% safe',
                      style: tfxMonoStyle(t, size: 12, color: t.profit),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (t.id == TradeFxThemeId.pixel)
                  Row(
                    children: List.generate(
                      10,
                      (i) => Expanded(
                        child: Container(
                          height: 14,
                          margin: const EdgeInsets.symmetric(horizontal: 1.5),
                          color: i < filledSegments ? t.profit : t.bgElevated,
                        ),
                      ),
                    ),
                  )
                else
                  ClipRRect(
                    borderRadius: BorderRadius.circular(t.id == TradeFxThemeId.fintech ? 99 : 3),
                    child: LinearProgressIndicator(
                      minHeight: 10,
                      value: remainingRatio,
                      backgroundColor: t.bgElevated,
                      color: ddUsed >= softPauseLimit ? t.warning : t.profit,
                    ),
                  ),
                const SizedBox(height: 6),
                Text(
                  'Used ${ddUsed.toStringAsFixed(2)}% / ${ddLimit.toStringAsFixed(1)}% · Reset 00:00 ${account['daily_reset_tz']}',
                  style: tfxMonoStyle(t, size: 11, color: t.textMuted),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Control Panel
          Container(
            decoration: tfxCardDecoration(t),
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('Bot Control Panel', style: tfxHeadingStyle(t, size: 13)),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(backgroundColor: t.profit, foregroundColor: Colors.white),
                      onPressed: () => onCommand('START', ttl: 120),
                      icon: const Icon(Icons.play_arrow, size: 18),
                      label: const Text('START'),
                    ),
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(backgroundColor: t.warning, foregroundColor: t.accentFg),
                      onPressed: () => onCommand('PAUSE', ttl: 120),
                      icon: const Icon(Icons.pause, size: 18),
                      label: const Text('PAUSE'),
                    ),
                    OutlinedButton.icon(
                      onPressed: () => onCommand('SYNC_NOW', ttl: 60),
                      icon: const Icon(Icons.sync, size: 18),
                      label: const Text('SYNC'),
                    ),
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(backgroundColor: t.loss, foregroundColor: Colors.white),
                      onPressed: () => _confirmPanic(context, allManual: false),
                      icon: const Icon(Icons.warning_amber, size: 18),
                      label: const Text('PANIC BOT'),
                    ),
                  ],
                ),
                Align(
                  alignment: Alignment.centerRight,
                  child: TextButton(
                    onPressed: () => _confirmPanic(context, allManual: true),
                    child: Text('Emergency Close All (2-Step)', style: TextStyle(color: t.loss, fontSize: 12)),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Decision Radar
          Container(
            decoration: tfxCardDecoration(t),
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Decision Radar', style: tfxHeadingStyle(t, size: 13)),
                const SizedBox(height: 8),
                if (radar.isEmpty)
                  Text('Menunggu evaluasi candle M15 dari bot.', style: TextStyle(fontSize: 12, color: t.textMuted))
                else
                  ...radar.take(4).map(
                        (ev) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 3),
                          child: Text(
                            '${ev['symbol']} -> ${ev['decision']}: ${ev['reason']}',
                            style: tfxMonoStyle(t, size: 11, color: t.textSecondary),
                          ),
                        ),
                      ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // Open Positions
          Container(
            decoration: tfxCardDecoration(t),
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Open Positions (${openTrades.length})', style: tfxHeadingStyle(t, size: 13)),
                const SizedBox(height: 8),
                if (openTrades.isEmpty)
                  Text('Tidak ada posisi terbuka.', style: TextStyle(fontSize: 12, color: t.textMuted))
                else
                  ...openTrades.map((pos) {
                    final pnl = ((pos['net_profit'] ?? 0) as num).toDouble();
                    return ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        '${pos['side']} ${pos['canonical_symbol']} (${pos['filled_volume']} lot)',
                        style: tfxMonoStyle(t, size: 13),
                      ),
                      subtitle: Text(
                        'Entry ${pos['open_price']} · SL ${pos['stop_loss'] ?? '-'} · TP ${pos['take_profit'] ?? '-'}',
                        style: tfxMonoStyle(t, size: 11, color: t.textMuted),
                      ),
                      trailing: Text(
                        '${pnl >= 0 ? '+' : ''}${pnl.toStringAsFixed(2)}',
                        style: tfxMonoStyle(t, size: 13, color: pnl >= 0 ? t.profit : t.loss),
                      ),
                    );
                  }),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
