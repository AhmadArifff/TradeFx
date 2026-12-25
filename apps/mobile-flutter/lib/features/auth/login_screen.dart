import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:tradefx_mobile/core/theme/tradefx_theme.dart';

class LoginScreen extends StatefulWidget {
  final TradeFxThemeId currentTheme;
  final ValueChanged<TradeFxThemeId> onThemeChanged;
  final VoidCallback onSignedIn;

  const LoginScreen({
    super.key,
    required this.currentTheme,
    required this.onThemeChanged,
    required this.onSignedIn,
  });

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _emailCtrl.dispose();
    _passCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() {
      _error = null;
      _submitting = true;
    });
    try {
      await Supabase.instance.client.auth.signInWithPassword(
        email: _emailCtrl.text.trim(),
        password: _passCtrl.text,
      );
      if (mounted) widget.onSignedIn();
    } on AuthException catch (e) {
      setState(() => _error = e.message);
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = context.tfx;
    return Scaffold(
      backgroundColor: t.bgCanvas,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('TradeFX', style: tfxHeadingStyle(t, size: 16)),
                      SegmentedButton<TradeFxThemeId>(
                        showSelectedIcon: false,
                        segments: const [
                          ButtonSegment(value: TradeFxThemeId.pixel, label: Text('Pixel')),
                          ButtonSegment(value: TradeFxThemeId.dark, label: Text('Dark')),
                          ButtonSegment(value: TradeFxThemeId.fintech, label: Text('Light')),
                        ],
                        selected: {widget.currentTheme},
                        onSelectionChanged: (s) => widget.onThemeChanged(s.first),
                      ),
                    ],
                  ),
                  const SizedBox(height: 24),
                  Container(
                    decoration: tfxCardDecoration(t),
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text('Masuk ke Cockpit', style: tfxHeadingStyle(t, size: 15)),
                        const SizedBox(height: 6),
                        Text(
                          'Pantau robot MT5 & kelola Barakah 50/50 Journal secara aman dengan Owner RLS.',
                          style: TextStyle(fontSize: 12, color: t.textSecondary),
                        ),
                        const SizedBox(height: 18),
                        TextField(
                          controller: _emailCtrl,
                          keyboardType: TextInputType.emailAddress,
                          decoration: const InputDecoration(
                            labelText: 'Email Owner',
                            border: OutlineInputBorder(),
                          ),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: _passCtrl,
                          obscureText: true,
                          decoration: const InputDecoration(
                            labelText: 'Password',
                            border: OutlineInputBorder(),
                          ),
                        ),
                        if (_error != null) ...[
                          const SizedBox(height: 12),
                          Text(_error!, style: TextStyle(color: t.loss, fontSize: 12)),
                        ],
                        const SizedBox(height: 18),
                        SizedBox(
                          height: 48,
                          child: ElevatedButton(
                            style: ElevatedButton.styleFrom(
                              backgroundColor: t.accent,
                              foregroundColor: t.accentFg,
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(t.buttonRadius),
                              ),
                            ),
                            onPressed: _submitting ? null : _submit,
                            child: Text(_submitting ? 'Memverifikasi...' : 'Masuk Cockpit'),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
