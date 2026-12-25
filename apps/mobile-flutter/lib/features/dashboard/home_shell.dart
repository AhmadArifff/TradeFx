import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/data/tradefx_repository.dart';
import 'package:tradefx_mobile/features/barakah/barakah_tab.dart';
import 'package:tradefx_mobile/features/config/rules_tab.dart';
import 'package:tradefx_mobile/features/dashboard/cockpit_tab.dart';
import 'package:tradefx_mobile/features/trades/trades_tab.dart';

class HomeShell extends StatefulWidget {
  final TradeFxThemeId currentTheme;
  final ValueChanged<TradeFxThemeId> onThemeChanged;
  final VoidCallback onSignedOut;

  const HomeShell({
    super.key,
    required this.currentTheme,
    required this.onThemeChanged,
    required this.onSignedOut,
  });

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> with WidgetsBindingObserver {
  late final TradeFxRepository _repo;
  int _tabIndex = 0;
  String? _selectedAccountId;
  TradeFxDashboardSnapshot? _snapshot;
  RealtimeChannel? _channel;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _repo = TradeFxRepository(Supabase.instance.client);
    _loadAll();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _unsubscribe();
    super.dispose();
  }

  /// Free-Tier Quota Guard: pause Realtime when app is backgrounded, refresh on resume
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.inactive) {
      _unsubscribe();
    } else if (state == AppLifecycleState.resumed) {
      _loadAll();
    }
  }

  void _unsubscribe() {
    if (_channel != null) {
      Supabase.instance.client.removeChannel(_channel!);
      _channel = null;
    }
  }

  void _subscribeRealtime(String accountId) {
    _unsubscribe();
    _channel = Supabase.instance.client
        .channel('tfx-mobile-$accountId')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'bot_heartbeats',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'account_id',
            value: accountId,
          ),
          callback: (_) => _loadAll(silent: true),
        )
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'bot_commands',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'account_id',
            value: accountId,
          ),
          callback: (_) => _loadAll(silent: true),
        )
        .subscribe();
  }

  Future<void> _loadAll({bool silent = false}) async {
    if (!silent && mounted) setState(() => _loading = true);
    try {
      final accounts = await _repo.fetchAccounts();
      if (accounts.isEmpty) {
        if (mounted) {
          setState(() {
            _snapshot = null;
            _loading = false;
          });
        }
        return;
      }
      _selectedAccountId ??= accounts.first['id'].toString();
      final snap = await _repo.fetchDashboard(_selectedAccountId!);
      if (mounted) {
        setState(() {
          _snapshot = snap;
          _loading = false;
        });
      }
      _subscribeRealtime(_selectedAccountId!);
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _dispatchCommand(
    String commandType, {
    Map<String, dynamic> payload = const {},
    int ttl = 60,
  }) async {
    if (_selectedAccountId == null) return;
    await _repo.sendCommand(
      accountId: _selectedAccountId!,
      commandType: commandType,
      payload: payload,
      ttlSeconds: ttl,
    );
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Perintah $commandType dikirim ke Command Bus.')),
      );
    }
    await _loadAll(silent: true);
  }

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    final activeAcc = _snapshot?.accounts.firstWhere(
      (a) => a['id'].toString() == _selectedAccountId,
      orElse: () => _snapshot!.accounts.first,
    );

    return Scaffold(
      appBar: AppBar(
        backgroundColor: t.bgSurface,
        title: Text('TradeFX', style: tfxHeadingStyle(t, size: 14)),
        actions: [
          PopupMenuButton<TradeFxThemeId>(
            icon: Icon(Icons.palette_outlined, color: t.accent),
            onSelected: widget.onThemeChanged,
            itemBuilder: (_) => const [
              PopupMenuItem(value: TradeFxThemeId.pixel, child: Text('Pixel 8-Bit')),
              PopupMenuItem(value: TradeFxThemeId.dark, child: Text('Pro Dark Terminal')),
              PopupMenuItem(value: TradeFxThemeId.fintech, child: Text('Clean Fintech')),
            ],
          ),
          IconButton(
            icon: const Icon(Icons.logout),
            onPressed: () async {
              _unsubscribe();
              await Supabase.instance.client.auth.signOut();
              widget.onSignedOut();
            },
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : (activeAcc == null || _snapshot == null)
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(
                      'Belum ada akun MT5 terdaftar. Buka Web Dashboard TradeFX dan klik "Setup Cepat Exness Demo" terlebih dahulu.',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: t.textSecondary),
                    ),
                  ),
                )
              : IndexedStack(
                  index: _tabIndex,
                  children: [
                    CockpitTab(
                      account: activeAcc,
                      snapshot: _snapshot!,
                      onCommand: _dispatchCommand,
                      onRefresh: () => _loadAll(),
                    ),
                    TradesTab(
                      account: activeAcc,
                      snapshot: _snapshot!,
                      onRefresh: () => _loadAll(),
                    ),
                    BarakahTab(
                      account: activeAcc,
                      snapshot: _snapshot!,
                      repo: _repo,
                      onRefresh: () => _loadAll(),
                    ),
                    RulesTab(
                      account: activeAcc,
                      snapshot: _snapshot!,
                      repo: _repo,
                      onCommand: _dispatchCommand,
                      onRefresh: () => _loadAll(),
                    ),
                  ],
                ),
      bottomNavigationBar: NavigationBar(
        backgroundColor: t.bgSurface,
        selectedIndex: _tabIndex,
        onDestinationSelected: (idx) => setState(() => _tabIndex = idx),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.radar), label: 'Cockpit'),
          NavigationDestination(icon: Icon(Icons.book_outlined), label: 'Trades'),
          NavigationDestination(icon: Icon(Icons.volunteer_activism_outlined), label: 'Barakah'),
          NavigationDestination(icon: Icon(Icons.tune), label: 'Rules'),
        ],
      ),
    );
  }
}
