import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/router/app_routes.dart';
import '../../app/theme/app_theme.dart';
import '../../app/theme/theme_provider.dart';

/// Refined Scales of Justice brand mark matching the executive Lawora mockup crest.
class LaworaBrandMark extends StatelessWidget {
  const LaworaBrandMark({this.size = 48, super.key});

  final double size;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return CustomPaint(
      size: Size.square(size),
      painter: _LaworaCrestPainter(
        navy: isDark ? const Color(0xFFEAE5DB) : LaworaColors.navy,
        gold: isDark ? LaworaColors.darkGoldText : LaworaColors.gold,
      ),
    );
  }
}

class _LaworaCrestPainter extends CustomPainter {
  const _LaworaCrestPainter({required this.navy, required this.gold});

  final Color navy;
  final Color gold;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;
    final s = (w * 0.048).clamp(1.4, 3.0);

    final navyStroke = Paint()
      ..color = navy
      ..style = PaintingStyle.stroke
      ..strokeWidth = s
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;

    final navyFill = Paint()..color = navy;
    final goldStroke = Paint()
      ..color = gold
      ..style = PaintingStyle.stroke
      ..strokeWidth = s * 0.92
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;
    final goldFill = Paint()..color = gold;

    // Subtle crown ring finial
    canvas.drawCircle(Offset(w * 0.5, h * 0.145), w * 0.048, navyStroke);
    canvas.drawCircle(Offset(w * 0.5, h * 0.145), w * 0.020, goldFill);

    // Tapered central pillar
    final pillar = Path()
      ..moveTo(w * 0.478, h * 0.21)
      ..lineTo(w * 0.522, h * 0.21)
      ..lineTo(w * 0.538, h * 0.74)
      ..lineTo(w * 0.462, h * 0.74)
      ..close();
    canvas.drawPath(pillar, navyFill);

    // Stepped classical base
    final baseUpper = RRect.fromRectAndRadius(
      Rect.fromCenter(
        center: Offset(w * 0.5, h * 0.775),
        width: w * 0.34,
        height: h * 0.055,
      ),
      Radius.circular(w * 0.02),
    );
    final baseLower = RRect.fromRectAndRadius(
      Rect.fromCenter(
        center: Offset(w * 0.5, h * 0.845),
        width: w * 0.48,
        height: h * 0.068,
      ),
      Radius.circular(w * 0.025),
    );
    canvas.drawRRect(baseUpper, goldFill);
    canvas.drawRRect(baseLower, navyFill);

    // Graceful curved gold yoke crossbar
    final yoke = Path()
      ..moveTo(w * 0.155, h * 0.30)
      ..quadraticBezierTo(w * 0.32, h * 0.22, w * 0.50, h * 0.26)
      ..quadraticBezierTo(w * 0.68, h * 0.22, w * 0.845, h * 0.30);
    canvas.drawPath(yoke, goldStroke);

    // Crossbar end finials & center diamond collar
    canvas.drawCircle(Offset(w * 0.155, h * 0.30), w * 0.025, goldFill);
    canvas.drawCircle(Offset(w * 0.845, h * 0.30), w * 0.025, goldFill);
    final diamond = Path()
      ..moveTo(w * 0.50, h * 0.205)
      ..lineTo(w * 0.548, h * 0.26)
      ..lineTo(w * 0.50, h * 0.315)
      ..lineTo(w * 0.452, h * 0.26)
      ..close();
    canvas.drawPath(diamond, goldFill);

    // Left scale cords & curved bowl
    canvas.drawLine(Offset(w * 0.195, h * 0.29), Offset(w * 0.095, h * 0.56), navyStroke);
    canvas.drawLine(Offset(w * 0.195, h * 0.29), Offset(w * 0.295, h * 0.56), navyStroke);
    final leftBowl = Path()
      ..moveTo(w * 0.072, h * 0.56)
      ..lineTo(w * 0.318, h * 0.56)
      ..quadraticBezierTo(w * 0.28, h * 0.68, w * 0.195, h * 0.68)
      ..quadraticBezierTo(w * 0.11, h * 0.68, w * 0.072, h * 0.56)
      ..close();
    canvas.drawPath(leftBowl, navyFill);
    canvas.drawLine(Offset(w * 0.078, h * 0.56), Offset(w * 0.312, h * 0.56), goldStroke);

    // Right scale cords & curved bowl
    canvas.drawLine(Offset(w * 0.805, h * 0.29), Offset(w * 0.705, h * 0.56), navyStroke);
    canvas.drawLine(Offset(w * 0.805, h * 0.29), Offset(w * 0.905, h * 0.56), navyStroke);
    final rightBowl = Path()
      ..moveTo(w * 0.682, h * 0.56)
      ..lineTo(w * 0.928, h * 0.56)
      ..quadraticBezierTo(w * 0.89, h * 0.68, w * 0.805, h * 0.68)
      ..quadraticBezierTo(w * 0.72, h * 0.68, w * 0.682, h * 0.56)
      ..close();
    canvas.drawPath(rightBowl, navyFill);
    canvas.drawLine(Offset(w * 0.688, h * 0.56), Offset(w * 0.922, h * 0.56), goldStroke);
  }

  @override
  bool shouldRepaint(covariant _LaworaCrestPainter oldDelegate) =>
      oldDelegate.navy != navy || oldDelegate.gold != gold;
}

/// Editorial serif app bar title (clean wordmark matching Mockups 03–04).
class LaworaAppBarTitle extends StatelessWidget {
  const LaworaAppBarTitle({this.title = 'Lawora', this.showMark = false, super.key});

  final String title;
  final bool showMark;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (showMark) ...[
          const LaworaBrandMark(size: 24),
          const SizedBox(width: 8),
        ],
        Text(
          title,
          style: Theme.of(context).textTheme.titleLarge?.copyWith(
            fontSize: 22,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.25,
          ),
        ),
      ],
    );
  }
}

/// Compact Sun/Moon toggle button switching Lawora between Light (default) and Dark Theme.
class LaworaThemeToggleButton extends ConsumerWidget {
  const LaworaThemeToggleButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final isDark = ref.watch(themeModeProvider) == ThemeMode.dark;
    return IconButton(
      tooltip: isDark ? 'Switch to Light Theme' : 'Switch to Dark Theme',
      onPressed: () => ref.read(themeModeProvider.notifier).toggle(),
      icon: Icon(
        isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
        size: 21,
      ),
    );
  }
}

/// Tracked uppercase micro-heading matching the Lawora editorial mockups.
class LaworaSectionLabel extends StatelessWidget {
  const LaworaSectionLabel(this.text, {this.trailing, super.key});

  final String text;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Row(
      children: [
        Expanded(
          child: Text(
            text.toUpperCase(),
            style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: muted,
              fontWeight: FontWeight.w700,
              fontSize: 10.5,
              letterSpacing: 1.25,
            ),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

/// Subtle monogram avatar used for clients and case parties.
class LaworaMonogramAvatar extends StatelessWidget {
  const LaworaMonogramAvatar({
    required this.name,
    this.isGold = false,
    this.radius = 20,
    super.key,
  });

  final String name;
  final bool isGold;
  final double radius;

  String get _initials {
    final parts = name
        .trim()
        .split(RegExp(r'\s+'))
        .where((p) => p.isNotEmpty)
        .toList();
    if (parts.isEmpty) return 'L';
    if (parts.length == 1) {
      return parts.first
          .substring(0, parts.first.length.clamp(1, 2))
          .toUpperCase();
    }
    return '${parts.first[0]}${parts.last[0]}'.toUpperCase();
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final bg = isGold
        ? (isDark ? LaworaColors.darkGoldSoft : LaworaColors.goldSoft)
        : (isDark ? LaworaColors.darkSurfaceSubtle : LaworaColors.surfaceSubtle);
    final fg = isGold
        ? (isDark ? LaworaColors.darkGoldText : LaworaColors.goldText)
        : (isDark ? const Color(0xFFEAE5DB) : LaworaColors.navy);

    return CircleAvatar(
      radius: radius,
      backgroundColor: bg,
      child: Text(
        _initials,
        style: TextStyle(
          color: fg,
          fontWeight: FontWeight.w700,
          fontSize: radius * 0.62,
          letterSpacing: 0.4,
        ),
      ),
    );
  }
}

/// Clean 5-item bottom navigation bar matching the Lawora mobile mockups.
class LaworaBottomNav extends StatelessWidget {
  const LaworaBottomNav({required this.currentIndex, super.key});

  final int currentIndex;

  static const _routes = <String>[
    AppRoutes.home,
    AppRoutes.cases,
    AppRoutes.calendar,
    AppRoutes.aiAssistant,
    AppRoutes.reports,
  ];

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final bg = isDark ? LaworaColors.darkSurface : LaworaColors.surface;
    final border = isDark ? LaworaColors.darkBorder : LaworaColors.divider;
    final active = isDark ? LaworaColors.darkGoldText : LaworaColors.navy;
    final inactive = isDark ? LaworaColors.darkTextMuted : LaworaColors.textMuted;

    final items = const <(IconData, IconData, String)>[
      (Icons.home_outlined, Icons.home_rounded, 'Home'),
      (Icons.work_outline_rounded, Icons.work_rounded, 'Cases'),
      (Icons.calendar_today_outlined, Icons.calendar_today_rounded, 'Calendar'),
      (Icons.auto_awesome_outlined, Icons.auto_awesome_rounded, 'AI'),
      (Icons.description_outlined, Icons.description_rounded, 'Reports'),
    ];

    return DecoratedBox(
      decoration: BoxDecoration(
        color: bg,
        border: Border(top: BorderSide(color: border, width: 1)),
      ),
      child: SafeArea(
        top: false,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 60),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(
              children: List.generate(items.length, (idx) {
                final (icon, activeIcon, label) = items[idx];
                final selected = idx == currentIndex;
                return Expanded(
                  child: InkWell(
                    onTap: () {
                      if (!selected) context.go(_routes[idx]);
                    },
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(
                          selected ? activeIcon : icon,
                          size: 20,
                          color: selected ? active : inactive,
                        ),
                        const SizedBox(height: 3),
                        Text(
                          label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 10.5,
                            fontWeight: selected
                                ? FontWeight.w700
                                : FontWeight.w500,
                            color: selected ? active : inactive,
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              }),
            ),
          ),
        ),
      ),
    );
  }
}
