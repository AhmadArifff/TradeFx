import 'package:flutter/material.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/data/tradefx_repository.dart';

class RulesTab extends StatelessWidget {
  final Map<String, dynamic> account;
  final TradeFxDashboardSnapshot snapshot;
  final TradeFxRepository repo;
  final Future<void> Function(String commandType, {Map<String, dynamic> payload, int ttl}) onCommand;
  final Future<void> Function() onRefresh;

  const RulesTab({
    super.key,
    required this.account,
    required this.snapshot,
    required this.repo,
    required this.onCommand,
    required this.onRefresh,
  });

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    final cfg = snapshot.botConfig;

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Text('8-Gate Risk & Session Guard', style: tfxHeadingStyle(t, size: 14)),
          const SizedBox(height: 12),
          if (cfg != null)
            Container(
              decoration: tfxCardDecoration(t),
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Strategy: ${cfg['strategy_code']}', style: tfxMonoStyle(t, size: 13)),
                  const SizedBox(height: 6),
                  Text(
                    'Risk ${cfg['risk_per_trade_pct']}%/trade · Min RR 1:${cfg['min_rr_ratio']} · Max Open ${cfg['max_open_positions']}',
                    style: tfxMonoStyle(t, size: 11, color: t.textSecondary),
                  ),
                  Text(
                    'Daily CB: Soft ${cfg['daily_dd_soft_pause_pct']}% / Hard ${cfg['daily_dd_hard_close_pct']}% / Limit ${cfg['max_daily_loss_pct']}%',
                    style: tfxMonoStyle(t, size: 11, color: t.textMuted),
                  ),
                ],
              ),
            ),
          const SizedBox(height: 12),
          ...snapshot.symbolRules.map((r) {
            return Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: tfxCardDecoration(t),
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${r['canonical_symbol']} (${r['broker_symbol']}) · MaxSp ${r['max_spread_points']}pt',
                    style: tfxMonoStyle(t, size: 13),
                  ),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Aktifkan Simbol', style: TextStyle(fontSize: 12)),
                    value: r['is_enabled'] == true,
                    onChanged: (val) async {
                      await repo.updateSymbolRule(r['id'].toString(), {'is_enabled': val});
                      await onCommand('RELOAD_CONFIG', ttl: 120);
                      await onRefresh();
                    },
                  ),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      'Auto-Close Before Swap (${r['swap_close_utc_hhmm']} UTC)',
                      style: const TextStyle(fontSize: 12),
                    ),
                    value: r['auto_close_before_swap'] == true,
                    onChanged: (val) async {
                      await repo.updateSymbolRule(r['id'].toString(), {'auto_close_before_swap': val});
                      await onCommand('RELOAD_CONFIG', ttl: 120);
                      await onRefresh();
                    },
                  ),
                ],
              ),
            );
          }),
        ],
      ),
    );
  }
}
