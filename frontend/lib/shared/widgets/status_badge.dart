import 'package:flutter/material.dart';

import '../../app/theme/app_theme.dart';

enum StatusTone { success, warning, error, info }

/// Quiet-luxury rounded status pill matching the Lawora design system.
class StatusBadge extends StatelessWidget {
  const StatusBadge({
    required this.label,
    required this.tone,
    this.icon,
    super.key,
  });

  final String label;
  final StatusTone tone;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final (background, foreground) = switch (tone) {
      StatusTone.success => isDark
          ? (const Color(0xFF1A3327), const Color(0xFF8CD3A7))
          : (LaworaColors.successBg, LaworaColors.successFg),
      StatusTone.warning => isDark
          ? (LaworaColors.darkGoldSoft, LaworaColors.darkGoldText)
          : (LaworaColors.goldSoft, LaworaColors.goldText),
      StatusTone.error => isDark
          ? (const Color(0xFF4A2020), const Color(0xFFF5B5B3))
          : (LaworaColors.errorBg, LaworaColors.errorFg),
      StatusTone.info => isDark
          ? (const Color(0xFF1E324F), const Color(0xFFBBD2F2))
          : (LaworaColors.infoBg, LaworaColors.infoFg),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4.5),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 13, color: foreground),
            const SizedBox(width: 5),
          ],
          Flexible(
            child: Text(
              label,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                color: foreground,
                fontWeight: FontWeight.w600,
                fontSize: 11.5,
                letterSpacing: 0.25,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
