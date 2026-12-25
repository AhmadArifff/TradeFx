import 'package:flutter/material.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/data/tradefx_repository.dart';

class BarakahTab extends StatelessWidget {
  final Map<String, dynamic> account;
  final TradeFxDashboardSnapshot snapshot;
  final TradeFxRepository repo;
  final Future<void> Function() onRefresh;

  const BarakahTab({
    super.key,
    required this.account,
    required this.snapshot,
    required this.repo,
    required this.onRefresh,
  });

  Future<void> _openDisburseDialog(BuildContext context, Map<String, dynamic> bucket, String currency) async {
    final t = context.tfx;
    final amtCtrl = TextEditingController();
    final recCtrl = TextEditingController();
    final notesCtrl = TextEditingController();
    String channel = 'CASH';

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setLocal) => AlertDialog(
          backgroundColor: t.bgSurface,
          title: Text('Catat Salur: ${bucket['name']}', style: tfxHeadingStyle(t, size: 12)),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: amtCtrl,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: 'Nominal ($currency)', border: const OutlineInputBorder()),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: recCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Penerima / Lembaga (boleh anonim)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: channel,
                  decoration: const InputDecoration(labelText: 'Kanal', border: OutlineInputBorder()),
                  items: const [
                    DropdownMenuItem(value: 'CASH', child: Text('Tunai (Cash)')),
                    DropdownMenuItem(value: 'BANK_TRANSFER', child: Text('Transfer / QRIS')),
                    DropdownMenuItem(value: 'LAZ_RESMI', child: Text('LAZ Resmi')),
                  ],
                  onChanged: (v) => setLocal(() => channel = v ?? 'CASH'),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: notesCtrl,
                  decoration: const InputDecoration(labelText: 'Catatan (opsional)', border: OutlineInputBorder()),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Batal')),
            ElevatedButton(
              style: ElevatedButton.styleFrom(backgroundColor: t.profit, foregroundColor: Colors.white),
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Simpan'),
            ),
          ],
        ),
      ),
    );

    if (ok == true) {
      final parsed = double.tryParse(amtCtrl.text.trim()) ?? 0;
      if (parsed > 0) {
        await repo.recordDisbursement(
          accountId: account['id'].toString(),
          bucketId: bucket['id'].toString(),
          amount: parsed,
          currency: currency,
          recipientName: recCtrl.text.trim(),
          channel: channel,
          notes: notesCtrl.text.trim().isEmpty ? null : notesCtrl.text.trim(),
        );
        await onRefresh();
      }
    }
    amtCtrl.dispose();
    recCtrl.dispose();
    notesCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    final currency = (account['account_currency'] ?? 'USD').toString();
    final isDemo = account['account_type'] == 'DEMO';
    final closed = snapshot.trades.where((tr) => tr['status'] == 'CLOSED').toList();
    final cumPnl = closed.fold<double>(0, (sum, tr) => sum + ((tr['net_profit'] ?? 0) as num).toDouble());
    final hwm = ((snapshot.profitConfig?['profit_sharing_hwm'] ?? 0) as num).toDouble();
    final allocatable = (cumPnl - hwm) > 0 ? (cumPnl - hwm) : 0.0;
    final halfShare = allocatable * 0.5;

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        padding: const EdgeInsets.all(14),
        children: [
          Row(
            children: [
              Expanded(child: Text('Barakah 50/50 Journal', style: tfxHeadingStyle(t, size: 14))),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  border: Border.all(color: isDemo ? t.info : t.barakah),
                  borderRadius: BorderRadius.circular(t.buttonRadius),
                ),
                child: Text(
                  isDemo ? 'DEMO SIM' : 'LIVE LEDGER',
                  style: tfxMonoStyle(t, size: 10, color: isDemo ? t.info : t.barakah),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            "Komitmen 'Azam Sedekah 50/50 (Bukan Nazar) di atas High-Water Mark.",
            style: TextStyle(fontSize: 12, color: t.textMuted),
          ),
          const SizedBox(height: 12),
          Container(
            decoration: tfxCardDecoration(t),
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Net Profit Kumulatif: ${cumPnl.toStringAsFixed(2)} $currency', style: tfxMonoStyle(t, size: 13)),
                Text('HWM: ${hwm.toStringAsFixed(2)} · Allocatable: ${allocatable.toStringAsFixed(2)}', style: tfxMonoStyle(t, size: 11, color: t.textMuted)),
                const SizedBox(height: 6),
                Text(
                  'Owner 50%: ${halfShare.toStringAsFixed(2)} | Infaq 50%: ${halfShare.toStringAsFixed(2)} $currency',
                  style: tfxMonoStyle(t, size: 13, color: t.barakah, weight: FontWeight.w700),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          Text('5 Pos Penyaluran (QS. Al-Baqarah: 215)', style: tfxHeadingStyle(t, size: 13)),
          const SizedBox(height: 8),
          ...snapshot.charityBuckets.map((b) {
            final pct = ((b['allocation_pct'] ?? 0) as num).toDouble();
            final est = halfShare * (pct / 100.0);
            return Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: tfxCardDecoration(t),
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Expanded(
                        child: Text(
                          '${b['priority_order']}. ${b['name']}',
                          style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                        ),
                      ),
                      Text('${pct.toStringAsFixed(0)}%', style: tfxMonoStyle(t, size: 12, color: t.barakah)),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text('Dalil: ${b['dalil_reference']}', style: TextStyle(fontSize: 11, color: t.textMuted)),
                  const SizedBox(height: 8),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Est. ${est.toStringAsFixed(2)} $currency', style: tfxMonoStyle(t, size: 12)),
                      OutlinedButton(
                        onPressed: () => _openDisburseDialog(context, b, currency),
                        child: const Text('Catat Salur'),
                      ),
                    ],
                  ),
                ],
              ),
            );
          }),
          const SizedBox(height: 8),
          ExpansionTile(
            title: Text('Panduan Dalil Shahih & 3 Rambu Fikih', style: tfxHeadingStyle(t, size: 12)),
            childrenPadding: const EdgeInsets.all(12),
            children: [
              Text(
                "1. Jadikan 'Azam (tekad sedekah sukarela), bukan Nazar mengikat (QS. Fathir: 29).\n"
                "2. HR. Muslim 1015 & Fatwa DSN-MUI 28/2002: Pastikan akun bebas swap (Swap-Free) & konsultasikan mekanisme margin/leverage ke ahli fikih sebelum dana riil.\n"
                "3. Prioritas penyaluran: Orang tua & kerabat (QS. Al-Baqarah: 215, HR. Bukhari 1427 & 1461), Fakir/Miskin/Janda (HR. Bukhari 5353), Yatim (HR. Bukhari 5304), Sedekah Jariyah (HR. Muslim 1631), & Ibnu Sabil.",
                style: TextStyle(fontSize: 12, color: t.textSecondary, height: 1.5),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
