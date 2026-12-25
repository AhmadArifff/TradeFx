import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';
import 'package:tradefx_mobile/features/auth/login_screen.dart';
import 'package:tradefx_mobile/features/dashboard/home_shell.dart';

const _supabaseUrl = String.fromEnvironment(
  'SUPABASE_URL',
  defaultValue: 'https://odijybebenwjxlqmqtqy.supabase.co',
);
const _supabaseAnonKey = String.fromEnvironment(
  'SUPABASE_ANON_KEY',
  defaultValue: '',
);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Supabase.initialize(
    url: _supabaseUrl,
    anonKey: _supabaseAnonKey,
  );
  final prefs = await SharedPreferences.getInstance();
  final savedTheme = prefs.getString('tradefx_theme') ?? 'pixel';
  final initialTheme = switch (savedTheme) {
    'dark' => TradeFxThemeId.dark,
    'fintech' => TradeFxThemeId.fintech,
    _ => TradeFxThemeId.pixel,
  };
  runApp(TradeFxApp(initialTheme: initialTheme));
}

class TradeFxApp extends StatefulWidget {
  final TradeFxThemeId initialTheme;
  const TradeFxApp({super.key, required this.initialTheme});

  @override
  State<TradeFxApp> createState() => _TradeFxAppState();
}

class _TradeFxAppState extends State<TradeFxApp> {
  late TradeFxThemeId _theme;
  bool _signedIn = Supabase.instance.client.auth.currentSession != null;

  @override
  void initState() {
    super.initState();
    _theme = widget.initialTheme;
  }

  Future<void> _setTheme(TradeFxThemeId next) async {
    setState(() => _theme = next);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('tradefx_theme', next.name);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'TradeFX',
      debugShowCheckedModeBanner: false,
      theme: buildTradeFxTheme(_theme),
      home: _signedIn
          ? HomeShell(
              currentTheme: _theme,
              onThemeChanged: _setTheme,
              onSignedOut: () => setState(() => _signedIn = false),
            )
          : LoginScreen(
              currentTheme: _theme,
              onThemeChanged: _setTheme,
              onSignedIn: () => setState(() => _signedIn = true),
            ),
    );
  }
}
