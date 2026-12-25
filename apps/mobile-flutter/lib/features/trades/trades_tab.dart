import 'package:flutter/material.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/data/tradefx_repository.dart';

class TradesTab extends StatelessWidget {
  final Map<String, dynamic> account;
  final TradeFxDashboardSnapshot snapshot;
  final Future<void> Function() onRefresh;

  const TradesTab({
    super.key,
    required this.account,
    required this.snapshot,
    required this.onRefresh,
  });

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    final currency = (account['account_currency'] ?? 'USD').toString();

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Text('Trade Journal & Swap Audit', style: tfxHeadingStyle(t, size: 14)),
          const SizedBox(height: 12),
          if (snapshot.trades.isEmpty)
            Container(
              decoration: tfxCardDecoration(t),
              padding: const EdgeInsets.all(20),
              child: Text(
                'Belum ada transaksi tercatat dari Python Bot Engine.',
                style: TextStyle(color: t.textMuted, fontSize: 12),
              ),
            )
          else
            ...snapshot.trades.map((tr) {
              final pnl = ((tr['net_profit'] ?? 0) as num).toDouble();
              final swap = ((tr['swap'] ?? 0) as num).toDouble();
              return Container(
                margin: const EdgeInsets.only(bottom: 10),
                decoration: tfxCardDecoration(t),
                padding: const EdgeInsets.all(12),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${tr['side']} ${tr['canonical_symbol']} (${tr['filled_volume']} lot)',
                            style: tfxMonoStyle(t, size: 13),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            '${tr['status']} · ${swap == 0 ? 'Swap-Free' : 'Swap $swap'} · ${tr['close_reason'] ?? '-'}',
                            style: tfxMonoStyle(
                              t,
                              size: 11,
                              color: swap == 0 ? t.textMuted : t.warning,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Text(
                      '${pnl >= 0 ? '+' : ''}${pnl.toStringAsFixed(2)} $currency',
                      style: tfxMonoStyle(
                        t,
                        size: 13,
                        color: pnl >= 0 ? t.profit : t.loss,
                        weight: FontWeight.w700,
                      ),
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
