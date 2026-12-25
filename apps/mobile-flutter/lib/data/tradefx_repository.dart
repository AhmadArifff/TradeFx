import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

class TradeFxDashboardSnapshot {
  final List<Map<String, dynamic>> accounts;
  final Map<String, dynamic>? heartbeat;
  final Map<String, dynamic>? botConfig;
  final List<Map<String, dynamic>> symbolRules;
  final List<Map<String, dynamic>> trades;
  final List<Map<String, dynamic>> commands;
  final Map<String, dynamic>? profitConfig;
  final List<Map<String, dynamic>> charityBuckets;
  final List<Map<String, dynamic>> profitLedgers;
  final List<Map<String, dynamic>> disbursements;

  const TradeFxDashboardSnapshot({
    required this.accounts,
    required this.heartbeat,
    required this.botConfig,
    required this.symbolRules,
    required this.trades,
    required this.commands,
    required this.profitConfig,
    required this.charityBuckets,
    required this.profitLedgers,
    required this.disbursements,
  });
}

class TradeFxRepository {
  final SupabaseClient client;
  final _uuid = const Uuid();

  TradeFxRepository(this.client);

  User? get currentUser => client.auth.currentUser;

  Future<List<Map<String, dynamic>>> fetchAccounts() async {
    final rows = await client.from('trading_accounts').select().order('created_at');
    return List<Map<String, dynamic>>.from(rows);
  }

  Future<TradeFxDashboardSnapshot> fetchDashboard(String accountId) async {
    final accounts = await fetchAccounts();
    final hb = await client
        .from('v_bot_heartbeat_status')
        .select()
        .eq('account_id', accountId)
        .maybeSingle();
    final cfg = await client
        .from('bot_configs')
        .select()
        .eq('account_id', accountId)
        .maybeSingle();
    final rules = await client
        .from('symbol_session_rules')
        .select()
        .eq('account_id', accountId)
        .order('canonical_symbol');
    final trades = await client
        .from('trades')
        .select()
        .eq('account_id', accountId)
        .order('opened_at', ascending: false)
        .limit(100);
    final cmds = await client
        .from('bot_commands')
        .select()
        .eq('account_id', accountId)
        .order('created_at', ascending: false)
        .limit(10);
    final psCfg = await client
        .from('profit_sharing_configs')
        .select()
        .eq('account_id', accountId)
        .maybeSingle();
    final buckets = await client
        .from('charity_buckets')
        .select()
        .order('priority_order');
    final ledgers = await client
        .from('profit_sharing_ledgers')
        .select()
        .eq('account_id', accountId)
        .order('period_end', ascending: false);
    final disb = await client
        .from('charity_disbursements')
        .select()
        .eq('account_id', accountId)
        .order('disbursed_at', ascending: false);

    return TradeFxDashboardSnapshot(
      accounts: accounts,
      heartbeat: hb,
      botConfig: cfg,
      symbolRules: List<Map<String, dynamic>>.from(rules),
      trades: List<Map<String, dynamic>>.from(trades),
      commands: List<Map<String, dynamic>>.from(cmds),
      profitConfig: psCfg,
      charityBuckets: List<Map<String, dynamic>>.from(buckets),
      profitLedgers: List<Map<String, dynamic>>.from(ledgers),
      disbursements: List<Map<String, dynamic>>.from(disb),
    );
  }

  Future<void> sendCommand({
    required String accountId,
    required String commandType,
    Map<String, dynamic> payload = const {},
    int ttlSeconds = 60,
  }) async {
    final uid = currentUser?.id;
    if (uid == null) throw StateError('Not authenticated');
    final expiresAt = DateTime.now().toUtc().add(Duration(seconds: ttlSeconds)).toIso8601String();
    await client.from('bot_commands').insert({
      'account_id': accountId,
      'owner_id': uid,
      'idempotency_key': _uuid.v4(),
      'command_type': commandType,
      'payload': payload,
      'status': 'PENDING',
      'expires_at': expiresAt,
    });
  }

  Future<void> updateSymbolRule(String ruleId, Map<String, dynamic> patch) async {
    await client.from('symbol_session_rules').update(patch).eq('id', ruleId);
  }

  Future<void> recordDisbursement({
    required String accountId,
    required String bucketId,
    required double amount,
    required String currency,
    required String recipientName,
    required String channel,
    String? notes,
  }) async {
    final uid = currentUser?.id;
    if (uid == null) throw StateError('Not authenticated');
    await client.from('charity_disbursements').insert({
      'owner_id': uid,
      'account_id': accountId,
      'bucket_id': bucketId,
      'amount': amount,
      'currency': currency,
      'recipient_name': recipientName.isEmpty ? 'Hamba Allah (Anonim)' : recipientName,
      'channel': channel,
      'notes': notes,
    });
  }
}
