import 'package:flutter/material.dart';

/// Executive color palette extracted from the Lawora UI mockup suite.
abstract final class LaworaColors {
  static const Color navy = Color(0xFF1E3A5F);
  static const Color navyDark = Color(0xFF152238);
  static const Color gold = Color(0xFFC59B27);
  static const Color goldSoft = Color(0xFFF6EDD4);
  static const Color goldText = Color(0xFF8A670E);

  static const Color ivory = Color(0xFFFAF8F4);
  static const Color surface = Color(0xFFFFFFFF);
  static const Color surfaceSubtle = Color(0xFFF3EFE7);
  static const Color border = Color(0xFFE6E0D4);
  static const Color divider = Color(0xFFECE7DC);
  static const Color textPrimary = Color(0xFF152238);
  static const Color textMuted = Color(0xFF646B76);

  static const Color successBg = Color(0xFFE5F2EA);
  static const Color successFg = Color(0xFF1F6B43);
  static const Color errorBg = Color(0xFFF9E9E8);
  static const Color errorFg = Color(0xFF9B2C2C);
  static const Color infoBg = Color(0xFFEBF0F6);
  static const Color infoFg = Color(0xFF1E3A5F);
  static const Color neutralBg = Color(0xFFEFECE5);
  static const Color neutralFg = Color(0xFF4F5663);

  // Dark palette companions
  static const Color darkCanvas = Color(0xFF101620);
  static const Color darkSurface = Color(0xFF17202E);
  static const Color darkSurfaceSubtle = Color(0xFF1F2B3D);
  static const Color darkBorder = Color(0xFF2B384C);
  static const Color darkTextMuted = Color(0xFFA0AEC0);
  static const Color darkGoldSoft = Color(0xFF332911);
  static const Color darkGoldText = Color(0xFFE3C060);
}

/// Shared serif heading family pairing clean editorial prestige with fast offline rendering.
const String laworaSerifFamily = 'Georgia';
const List<String> laworaSerifFallback = <String>[
  'Noto Serif',
  'Times New Roman',
  'serif',
];

/// Material 3 theme foundation for Lawora (Warm Ivory, Deep Legal Navy & Muted Gold).
abstract final class AppTheme {
  static TextTheme _buildTextTheme(TextTheme base, {required bool isDark}) {
    final primary = isDark ? const Color(0xFFF2EFE9) : LaworaColors.textPrimary;
    final muted = isDark ? LaworaColors.darkTextMuted : LaworaColors.textMuted;

    return base
        .copyWith(
          displaySmall: base.displaySmall?.copyWith(
            fontFamily: laworaSerifFamily,
            fontFamilyFallback: laworaSerifFallback,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.4,
            color: primary,
          ),
          headlineMedium: base.headlineMedium?.copyWith(
            fontFamily: laworaSerifFamily,
            fontFamilyFallback: laworaSerifFallback,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.3,
            color: primary,
          ),
          headlineSmall: base.headlineSmall?.copyWith(
            fontFamily: laworaSerifFamily,
            fontFamilyFallback: laworaSerifFallback,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.2,
            color: primary,
          ),
          titleLarge: base.titleLarge?.copyWith(
            fontFamily: laworaSerifFamily,
            fontFamilyFallback: laworaSerifFallback,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.1,
            color: primary,
          ),
          titleMedium: base.titleMedium?.copyWith(
            fontWeight: FontWeight.w600,
            color: primary,
          ),
          titleSmall: base.titleSmall?.copyWith(
            fontWeight: FontWeight.w600,
            color: primary,
          ),
          bodyMedium: base.bodyMedium?.copyWith(
            color: primary,
            height: 1.4,
          ),
          bodySmall: base.bodySmall?.copyWith(
            color: muted,
            height: 1.35,
          ),
          labelMedium: base.labelMedium?.copyWith(
            fontWeight: FontWeight.w600,
            letterSpacing: 0.15,
          ),
          labelSmall: base.labelSmall?.copyWith(
            color: muted,
            letterSpacing: 0.2,
          ),
        )
        .apply(bodyColor: primary, displayColor: primary);
  }

  static ThemeData light() {
    final baseScheme = ColorScheme.fromSeed(
      seedColor: LaworaColors.navy,
      brightness: Brightness.light,
    );
    final scheme = baseScheme.copyWith(
      primary: LaworaColors.navy,
      onPrimary: Colors.white,
      primaryContainer: LaworaColors.infoBg,
      onPrimaryContainer: LaworaColors.navyDark,
      secondary: LaworaColors.gold,
      onSecondary: Colors.white,
      secondaryContainer: LaworaColors.goldSoft,
      onSecondaryContainer: LaworaColors.goldText,
      surface: LaworaColors.surface,
      onSurface: LaworaColors.textPrimary,
      onSurfaceVariant: LaworaColors.textMuted,
      surfaceContainerLowest: LaworaColors.ivory,
      surfaceContainerLow: const Color(0xFFF6F3EC),
      surfaceContainer: LaworaColors.surfaceSubtle,
      surfaceContainerHighest: const Color(0xFFECE7DC),
      outline: const Color(0xFFCBC4B7),
      outlineVariant: LaworaColors.border,
      error: LaworaColors.errorFg,
      onError: Colors.white,
      errorContainer: LaworaColors.errorBg,
      onErrorContainer: LaworaColors.errorFg,
    );

    final base = ThemeData.light(useMaterial3: true);
    final textTheme = _buildTextTheme(base.textTheme, isDark: false);

    return base.copyWith(
      colorScheme: scheme,
      textTheme: textTheme,
      scaffoldBackgroundColor: LaworaColors.ivory,
      dividerTheme: const DividerThemeData(
        color: LaworaColors.divider,
        thickness: 1,
        space: 1,
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: LaworaColors.ivory,
        foregroundColor: LaworaColors.textPrimary,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0.5,
        centerTitle: false,
        titleTextStyle: textTheme.titleLarge?.copyWith(fontSize: 21),
        iconTheme: const IconThemeData(color: LaworaColors.navy, size: 22),
        shape: const Border(
          bottom: BorderSide(color: LaworaColors.divider, width: 0.75),
        ),
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        color: LaworaColors.surface,
        surfaceTintColor: Colors.transparent,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: LaworaColors.border, width: 1),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: LaworaColors.surface,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
        hintStyle: textTheme.bodyMedium?.copyWith(color: LaworaColors.textMuted),
        labelStyle: textTheme.bodySmall?.copyWith(color: LaworaColors.textMuted),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.navy, width: 1.4),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.errorFg),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: LaworaColors.navy,
          foregroundColor: Colors.white,
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
          textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(10),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: LaworaColors.navy,
          backgroundColor: LaworaColors.surface,
          side: const BorderSide(color: LaworaColors.border, width: 1.1),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(10),
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: LaworaColors.navy,
          textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(8),
          ),
        ),
      ),
      chipTheme: base.chipTheme.copyWith(
        backgroundColor: LaworaColors.surface,
        selectedColor: LaworaColors.navy,
        secondarySelectedColor: LaworaColors.navy,
        side: const BorderSide(color: LaworaColors.border),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(999)),
        labelStyle: const TextStyle(
          color: LaworaColors.textPrimary,
          fontSize: 12.5,
          fontWeight: FontWeight.w500,
        ),
        secondaryLabelStyle: const TextStyle(
          color: Colors.white,
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
        ),
        checkmarkColor: Colors.white,
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: LaworaColors.navy,
        foregroundColor: Colors.white,
        elevation: 2,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
        ),
      ),
      tabBarTheme: TabBarThemeData(
        labelColor: LaworaColors.navy,
        unselectedLabelColor: LaworaColors.textMuted,
        indicatorColor: LaworaColors.navy,
        indicatorSize: TabBarIndicatorSize.tab,
        dividerColor: LaworaColors.divider,
        labelStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
        unselectedLabelStyle: const TextStyle(
          fontWeight: FontWeight.w500,
          fontSize: 13,
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: LaworaColors.surface,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: LaworaColors.border),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: LaworaColors.navyDark,
        contentTextStyle: const TextStyle(color: Colors.white),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      ),
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {
          TargetPlatform.android: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.iOS: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.windows: FadeUpwardsPageTransitionsBuilder(),
          TargetPlatform.macOS: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.linux: FadeUpwardsPageTransitionsBuilder(),
        },
      ),
    );
  }

  static ThemeData dark() {
    final baseScheme = ColorScheme.fromSeed(
      seedColor: LaworaColors.navy,
      brightness: Brightness.dark,
    );
    final scheme = baseScheme.copyWith(
      primary: const Color(0xFF8AB4F8),
      onPrimary: LaworaColors.darkCanvas,
      primaryContainer: const Color(0xFF1E324F),
      onPrimaryContainer: const Color(0xFFE4ECF7),
      secondary: LaworaColors.darkGoldText,
      onSecondary: LaworaColors.darkCanvas,
      secondaryContainer: LaworaColors.darkGoldSoft,
      onSecondaryContainer: LaworaColors.darkGoldText,
      surface: LaworaColors.darkSurface,
      onSurface: const Color(0xFFF2EFE9),
      onSurfaceVariant: LaworaColors.darkTextMuted,
      surfaceContainerLowest: LaworaColors.darkCanvas,
      surfaceContainerLow: const Color(0xFF141C28),
      surfaceContainer: LaworaColors.darkSurfaceSubtle,
      surfaceContainerHighest: const Color(0xFF263448),
      outlineVariant: LaworaColors.darkBorder,
      error: const Color(0xFFF2A29F),
      errorContainer: const Color(0xFF4A2020),
      onErrorContainer: const Color(0xFFFADAD9),
    );

    final base = ThemeData.dark(useMaterial3: true);
    final textTheme = _buildTextTheme(base.textTheme, isDark: true);

    return base.copyWith(
      colorScheme: scheme,
      textTheme: textTheme,
      scaffoldBackgroundColor: LaworaColors.darkCanvas,
      dividerTheme: const DividerThemeData(
        color: LaworaColors.darkBorder,
        thickness: 1,
        space: 1,
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: LaworaColors.darkCanvas,
        foregroundColor: const Color(0xFFF2EFE9),
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0.5,
        centerTitle: false,
        titleTextStyle: textTheme.titleLarge?.copyWith(fontSize: 21),
        shape: const Border(
          bottom: BorderSide(color: LaworaColors.darkBorder, width: 0.75),
        ),
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        color: LaworaColors.darkSurface,
        surfaceTintColor: Colors.transparent,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: LaworaColors.darkBorder, width: 1),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: LaworaColors.darkSurface,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.darkBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: LaworaColors.darkBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(
            color: LaworaColors.darkGoldText,
            width: 1.4,
          ),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: LaworaColors.navy,
          foregroundColor: Colors.white,
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
          textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(10),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: const Color(0xFFF2EFE9),
          side: const BorderSide(color: LaworaColors.darkBorder),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(10),
          ),
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: LaworaColors.gold,
        foregroundColor: LaworaColors.darkCanvas,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
        ),
      ),
      tabBarTheme: TabBarThemeData(
        labelColor: LaworaColors.darkGoldText,
        unselectedLabelColor: LaworaColors.darkTextMuted,
        indicatorColor: LaworaColors.darkGoldText,
        dividerColor: LaworaColors.darkBorder,
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: LaworaColors.darkSurface,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: LaworaColors.darkBorder),
        ),
      ),
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {
          TargetPlatform.android: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.iOS: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.windows: FadeUpwardsPageTransitionsBuilder(),
          TargetPlatform.macOS: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.linux: FadeUpwardsPageTransitionsBuilder(),
        },
      ),
    );
  }
}
