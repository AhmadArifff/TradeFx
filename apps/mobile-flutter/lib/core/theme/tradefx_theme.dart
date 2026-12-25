import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

enum TradeFxThemeId { pixel, dark, fintech }

/// ThemeExtension synced 100% with packages/design-tokens/themes.json
@immutable
class TradeFxThemeTokens extends ThemeExtension<TradeFxThemeTokens> {
  final TradeFxThemeId id;
  final Color bgCanvas;
  final Color bgSurface;
  final Color bgElevated;
  final Color borderSubtle;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color profit;
  final Color loss;
  final Color warning;
  final Color accent;
  final Color accentFg;
  final Color info;
  final Color barakah;
  final double cardRadius;
  final double buttonRadius;
  final double borderWidth;
  final bool hardPixelShadow;

  const TradeFxThemeTokens({
    required this.id,
    required this.bgCanvas,
    required this.bgSurface,
    required this.bgElevated,
    required this.borderSubtle,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.profit,
    required this.loss,
    required this.warning,
    required this.accent,
    required this.accentFg,
    required this.info,
    required this.barakah,
    required this.cardRadius,
    required this.buttonRadius,
    required this.borderWidth,
    required this.hardPixelShadow,
  });

  String statusCopy(String rawState) {
    const map = {
      TradeFxThemeId.pixel: {
        'RUNNING': 'HUNTING',
        'PAUSED': 'RESTING',
        'CIRCUIT_BREAKER_TRIPPED': 'SHIELDED',
        'OFFLINE': 'KO',
        'DEGRADED': 'LAG',
        'NEVER_CONNECTED': 'IDLE',
        'ONLINE': 'ONLINE',
      },
      TradeFxThemeId.dark: {
        'RUNNING': 'ACTIVE',
        'PAUSED': 'PAUSED',
        'CIRCUIT_BREAKER_TRIPPED': 'CB_TRIP',
        'OFFLINE': 'OFFLINE',
        'DEGRADED': 'DEGRADED',
        'NEVER_CONNECTED': 'STANDBY',
        'ONLINE': 'ONLINE',
      },
      TradeFxThemeId.fintech: {
        'RUNNING': 'Running',
        'PAUSED': 'Paused',
        'CIRCUIT_BREAKER_TRIPPED': 'Protected',
        'OFFLINE': 'Offline',
        'DEGRADED': 'Slow',
        'NEVER_CONNECTED': 'Not Linked',
        'ONLINE': 'Connected',
      },
    };
    return map[id]?[rawState] ?? rawState;
  }

  @override
  TradeFxThemeTokens copyWith({TradeFxThemeId? id}) => this;

  @override
  TradeFxThemeTokens lerp(ThemeExtension<TradeFxThemeTokens>? other, double t) {
    if (other is! TradeFxThemeTokens) return this;
    return t < 0.5 ? this : other;
  }
}

const pixelTokens = TradeFxThemeTokens(
  id: TradeFxThemeId.pixel,
  bgCanvas: Color(0xFF1A1C2C),
  bgSurface: Color(0xFF262B44),
  bgElevated: Color(0xFF333C57),
  borderSubtle: Color(0xFF566C86),
  textPrimary: Color(0xFFF4F4F4),
  textSecondary: Color(0xFFB8C7D9),
  textMuted: Color(0xFF8B9BB4),
  profit: Color(0xFF38B764),
  loss: Color(0xFFE43B44),
  warning: Color(0xFFFEAE34),
  accent: Color(0xFFFEAE34),
  accentFg: Color(0xFF1A1C2C),
  info: Color(0xFF41A6F6),
  barakah: Color(0xFF73EFF7),
  cardRadius: 0,
  buttonRadius: 0,
  borderWidth: 2,
  hardPixelShadow: true,
);

const darkTerminalTokens = TradeFxThemeTokens(
  id: TradeFxThemeId.dark,
  bgCanvas: Color(0xFF0B0E11),
  bgSurface: Color(0xFF131722),
  bgElevated: Color(0xFF1E222D),
  borderSubtle: Color(0xFF2A2E39),
  textPrimary: Color(0xFFEAECEF),
  textSecondary: Color(0xFFB7BDC6),
  textMuted: Color(0xFF848E9C),
  profit: Color(0xFF00C087),
  loss: Color(0xFFF6465D),
  warning: Color(0xFFF0B90B),
  accent: Color(0xFFF0B90B),
  accentFg: Color(0xFF0B0E11),
  info: Color(0xFF3B82F6),
  barakah: Color(0xFF10B981),
  cardRadius: 6,
  buttonRadius: 4,
  borderWidth: 1,
  hardPixelShadow: false,
);

const cleanFintechTokens = TradeFxThemeTokens(
  id: TradeFxThemeId.fintech,
  bgCanvas: Color(0xFFF8FAFC),
  bgSurface: Color(0xFFFFFFFF),
  bgElevated: Color(0xFFF1F5F9),
  borderSubtle: Color(0xFFE2E8F0),
  textPrimary: Color(0xFF0F172A),
  textSecondary: Color(0xFF334155),
  textMuted: Color(0xFF64748B),
  profit: Color(0xFF15803D),
  loss: Color(0xFFDC2626),
  warning: Color(0xFFD97706),
  accent: Color(0xFF2563EB),
  accentFg: Color(0xFFFFFFFF),
  info: Color(0xFF0284C7),
  barakah: Color(0xFF059669),
  cardRadius: 14,
  buttonRadius: 10,
  borderWidth: 1,
  hardPixelShadow: false,
);

ThemeData buildTradeFxTheme(TradeFxThemeId id) {
  final tokens = switch (id) {
    TradeFxThemeId.pixel => pixelTokens,
    TradeFxThemeId.dark => darkTerminalTokens,
    TradeFxThemeId.fintech => cleanFintechTokens,
  };
  final brightness = id == TradeFxThemeId.fintech ? Brightness.light : Brightness.dark;
  final baseText = switch (id) {
    TradeFxThemeId.pixel => GoogleFonts.jetBrainsMonoTextTheme(),
    TradeFxThemeId.dark => GoogleFonts.interTextTheme(),
    TradeFxThemeId.fintech => GoogleFonts.plusJakartaSansTextTheme(),
  };

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    scaffoldBackgroundColor: tokens.bgCanvas,
    colorScheme: ColorScheme.fromSeed(
      seedColor: tokens.accent,
      brightness: brightness,
      surface: tokens.bgSurface,
    ),
    textTheme: baseText.apply(
      bodyColor: tokens.textPrimary,
      displayColor: tokens.textPrimary,
    ),
    extensions: [tokens],
  );
}

extension ThemeTokensX on BuildContext {
  TradeFxThemeTokens get tfx => Theme.of(this).extension<TradeFxThemeTokens>() ?? pixelTokens;
}

BoxDecoration tfxCardDecoration(TradeFxThemeTokens t) {
  return BoxDecoration(
    color: t.bgSurface,
    borderRadius: BorderRadius.circular(t.cardRadius),
    border: Border.all(color: t.borderSubtle, width: t.borderWidth),
    boxShadow: t.hardPixelShadow
        ? const [BoxShadow(color: Color(0xFF0D0E15), offset: Offset(4, 4), blurRadius: 0)]
        : null,
  );
}

TextStyle tfxHeadingStyle(TradeFxThemeTokens t, {double size = 14}) {
  if (t.id == TradeFxThemeId.pixel) {
    return GoogleFonts.pressStart2p(
      fontSize: size * 0.72,
      color: t.textPrimary,
      fontWeight: FontWeight.w600,
    );
  }
  return TextStyle(
    fontSize: size,
    color: t.textPrimary,
    fontWeight: FontWeight.w700,
  );
}

TextStyle tfxMonoStyle(TradeFxThemeTokens t, {double size = 13, Color? color, FontWeight weight = FontWeight.w600}) {
  return GoogleFonts.jetBrainsMono(
    fontSize: size,
    color: color ?? t.textPrimary,
    fontWeight: weight,
    fontFeatures: const [FontFeature.tabularFigures()],
  );
}
