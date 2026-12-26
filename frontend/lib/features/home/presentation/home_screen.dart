import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/theme_provider.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/providers/core_providers.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../auth/data/models/auth_models.dart';
import '../../auth/presentation/providers/auth_provider.dart';
import '../../cases/presentation/providers/cases_provider.dart';
import '../../schedule/data/models/schedule_models.dart';
import '../../schedule/presentation/providers/schedule_provider.dart';

/// Executive, de-cluttered Home Dashboard mirroring Screen 03 of UI mockups.pdf.
class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final config = ref.watch(appConfigProvider);
    final profileAsync = ref.watch(currentUserProfileProvider);
    final actionState = ref.watch(authActionProvider);
    final casesAsync = ref.watch(casesListProvider);
    final hearingsAsync = ref.watch(hearingsProvider('upcoming'));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;

    final activeCasesCount = casesAsync.maybeWhen(
      data: (list) => list.length.toString(),
      orElse: () => '—',
    );
    final upcomingHearingsCount = hearingsAsync.maybeWhen(
      data: (list) => list.length.toString(),
      orElse: () => '—',
    );

    return Scaffold(
      appBar: AppBar(
        title: LaworaAppBarTitle(title: config.appName),
        actions: [
          IconButton(
            tooltip: 'Reminders',
            onPressed: () => context.push(AppRoutes.reminders),
            icon: const Icon(Icons.notifications_none_rounded, size: 22),
          ),
          const LaworaThemeToggleButton(),
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: IconButton(
              tooltip: 'Account & Workspace',
              onPressed: () => _showAccountSheet(context, ref),
              icon: const Icon(Icons.account_circle_outlined, size: 24),
            ),
          ),
        ],
      ),
      bottomNavigationBar: const LaworaBottomNav(currentIndex: 0),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: RefreshIndicator(
              onRefresh: () async {
                ref.invalidate(currentUserProfileProvider);
                ref.invalidate(casesListProvider);
                ref.invalidate(hearingsProvider);
              },
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 20, 20, 28),
                children: [
                  if (actionState.errorMessage != null) ...[
                    Container(
                      margin: const EdgeInsets.only(bottom: 14),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: scheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(
                        actionState.errorMessage!,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: scheme.onErrorContainer,
                          fontSize: 13,
                        ),
                      ),
                    ),
                  ],

                  // 1. Calm Hero Greeting (matches Mockup 03)
                  profileAsync.when(
                    loading: () => const Padding(
                      padding: EdgeInsets.symmetric(vertical: 20),
                      child: Row(
                        children: [
                          SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          ),
                          SizedBox(width: 12),
                          Text('Loading your workspace...'),
                        ],
                      ),
                    ),
                    error: (error, _) => Card(
                      child: Padding(
                        padding: const EdgeInsets.all(18),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const StatusBadge(
                              label: 'Unable to Load Workspace',
                              tone: StatusTone.error,
                              icon: Icons.error_outline,
                            ),
                            const SizedBox(height: 10),
                            Text(
                              error is ApiException
                                  ? error.message
                                  : error.toString(),
                            ),
                            const SizedBox(height: 14),
                            Wrap(
                              spacing: 10,
                              children: [
                                FilledButton.icon(
                                  onPressed: () => ref
                                      .read(currentUserProfileProvider.notifier)
                                      .reload(),
                                  icon: const Icon(Icons.refresh, size: 18),
                                  label: const Text('Retry'),
                                ),
                                OutlinedButton(
                                  onPressed: () async {
                                    final ok = await ref
                                        .read(authActionProvider.notifier)
                                        .signOut();
                                    if (ok && context.mounted) {
                                      context.go(AppRoutes.login);
                                    }
                                  },
                                  child: const Text('Sign Out'),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                    data: (user) {
                      final workspace = user?.activeWorkspace;
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          StatusBadge(
                            label: workspace != null
                                ? '${workspace.role[0].toUpperCase()}${workspace.role.substring(1)}'
                                : 'Counsel',
                            tone: StatusTone.warning,
                          ),
                          const SizedBox(height: 10),
                          Text(
                            user?.profile?.fullName.isNotEmpty == true
                                ? 'Welcome, ${user!.profile!.fullName}'
                                : 'Welcome to ${config.appName}',
                            style: theme.textTheme.headlineMedium?.copyWith(
                              fontSize: 28,
                              fontWeight: FontWeight.w700,
                              height: 1.15,
                            ),
                          ),
                          const SizedBox(height: 4),
                          if (workspace != null)
                            Text(
                              workspace.name,
                              style: theme.textTheme.bodySmall?.copyWith(
                                fontSize: 13.5,
                              ),
                            ),
                        ],
                      );
                    },
                  ),

                  const SizedBox(height: 20),

                  // 2. Single Unified 2-Column KPI Card (matches Mockup 03)
                  Card(
                    child: IntrinsicHeight(
                      child: Row(
                        children: [
                          Expanded(
                            child: InkWell(
                              borderRadius: const BorderRadius.horizontal(
                                left: Radius.circular(14),
                              ),
                              onTap: () => context.push(AppRoutes.cases),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 18,
                                  vertical: 18,
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      activeCasesCount,
                                      style: theme.textTheme.displaySmall
                                          ?.copyWith(
                                            fontSize: 34,
                                            fontWeight: FontWeight.w700,
                                          ),
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      'Active Cases',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            fontWeight: FontWeight.w600,
                                            fontSize: 12,
                                          ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                          VerticalDivider(
                            width: 1,
                            thickness: 1,
                            indent: 14,
                            endIndent: 14,
                            color: isDark
                                ? LaworaColors.darkBorder
                                : LaworaColors.divider,
                          ),
                          Expanded(
                            child: InkWell(
                              borderRadius: const BorderRadius.horizontal(
                                right: Radius.circular(14),
                              ),
                              onTap: () => context.push(AppRoutes.hearings),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 18,
                                  vertical: 18,
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      upcomingHearingsCount,
                                      style: theme.textTheme.displaySmall
                                          ?.copyWith(
                                            fontSize: 34,
                                            fontWeight: FontWeight.w700,
                                          ),
                                    ),
                                    const SizedBox(height: 6),
                                    const StatusBadge(
                                      label: 'Upcoming Hearings',
                                      tone: StatusTone.warning,
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),

                  const SizedBox(height: 26),

                  // 3. UPCOMING HEARINGS (max 2 airy cards — matches Mockup 03)
                  LaworaSectionLabel(
                    'Upcoming Hearings',
                    trailing: TextButton(
                      style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 6),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: () => context.push(AppRoutes.hearings),
                      child: const Text('See All'),
                    ),
                  ),
                  const SizedBox(height: 10),
                  hearingsAsync.when(
                    loading: () => const Card(
                      child: Padding(
                        padding: EdgeInsets.all(18),
                        child: LinearProgressIndicator(),
                      ),
                    ),
                    error: (_, _) => Card(
                      child: ListTile(
                        title: const Text('Open Court Calendar'),
                        trailing: const Icon(Icons.chevron_right, size: 20),
                        onTap: () => context.push(AppRoutes.calendar),
                      ),
                    ),
                    data: (hearings) {
                      if (hearings.isEmpty) {
                        return Card(
                          child: ListTile(
                            leading: const Icon(
                              Icons.event_available_outlined,
                              size: 20,
                            ),
                            title: const Text('No upcoming hearings'),
                            subtitle: const Text(
                              'Tap to schedule a court date',
                            ),
                            trailing: const Icon(Icons.chevron_right, size: 20),
                            onTap: () => context.push(AppRoutes.calendar),
                          ),
                        );
                      }
                      return Column(
                        children: hearings
                            .take(2)
                            .map(
                              (h) => Padding(
                                padding: const EdgeInsets.only(bottom: 10),
                                child: Card(
                                  child: InkWell(
                                    borderRadius: BorderRadius.circular(14),
                                    onTap: () => context.push(
                                      AppRoutes.hearingDetailPath(h.id),
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Text(
                                            [
                                              if (h.caseNumber != null &&
                                                  h.caseNumber!.isNotEmpty)
                                                h.caseNumber!,
                                              if (h.courtName != null &&
                                                  h.courtName!.isNotEmpty)
                                                h.courtName!,
                                            ].join(' • ').isEmpty
                                                ? h.title
                                                : [
                                                    if (h.caseNumber != null &&
                                                        h.caseNumber!.isNotEmpty)
                                                      h.caseNumber!,
                                                    if (h.courtName != null &&
                                                        h.courtName!.isNotEmpty)
                                                      h.courtName!,
                                                  ].join(' • '),
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style: theme.textTheme.titleSmall,
                                          ),
                                          const SizedBox(height: 4),
                                          Text(
                                            '${h.title} • ${ScheduleConstants.formatLocalDateTime(h.scheduledAt)}',
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style: theme.textTheme.bodySmall,
                                          ),
                                          const SizedBox(height: 10),
                                          StatusBadge(
                                            label: _isToday(h.scheduledAt)
                                                ? 'TODAY'
                                                : 'SCHEDULED',
                                            tone: StatusTone.warning,
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            )
                            .toList(growable: false),
                      );
                    },
                  ),

                  const SizedBox(height: 22),

                  // 4. RECENT MATTERS (matches Mockup 03)
                  LaworaSectionLabel(
                    'Recent Matters',
                    trailing: TextButton(
                      style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 6),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: () => context.push(AppRoutes.cases),
                      child: const Text('My Cases'),
                    ),
                  ),
                  const SizedBox(height: 10),
                  casesAsync.when(
                    loading: () => const Card(
                      child: Padding(
                        padding: EdgeInsets.all(18),
                        child: LinearProgressIndicator(),
                      ),
                    ),
                    error: (_, _) => const SizedBox.shrink(),
                    data: (cases) {
                      if (cases.isEmpty) {
                        return Card(
                          child: ListTile(
                            leading: const Icon(Icons.add_circle_outline),
                            title: const Text('No cases in your workspace yet'),
                            subtitle: const Text(
                              'Tap here to create your first legal case',
                            ),
                            trailing: const Icon(Icons.chevron_right, size: 20),
                            onTap: () => context.push(AppRoutes.createCase),
                          ),
                        );
                      }
                      return Column(
                        children: cases
                            .take(3)
                            .map(
                              (c) => Padding(
                                padding: const EdgeInsets.only(bottom: 10),
                                child: Card(
                                  child: InkWell(
                                    borderRadius: BorderRadius.circular(14),
                                    onTap: () => context.push(
                                      AppRoutes.caseDetailPath(c.id),
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Row(
                                        children: [
                                          Expanded(
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              children: [
                                                Text(
                                                  [
                                                    if (c.caseNumber != null &&
                                                        c.caseNumber!.isNotEmpty)
                                                      c.caseNumber!,
                                                    c.caseType.toUpperCase(),
                                                  ].join(' • '),
                                                  maxLines: 1,
                                                  overflow:
                                                      TextOverflow.ellipsis,
                                                  style: theme
                                                      .textTheme
                                                      .labelSmall
                                                      ?.copyWith(
                                                        color: scheme.primary,
                                                        fontWeight:
                                                            FontWeight.w700,
                                                        letterSpacing: 0.6,
                                                      ),
                                                ),
                                                const SizedBox(height: 4),
                                                Text(
                                                  c.title,
                                                  maxLines: 1,
                                                  overflow:
                                                      TextOverflow.ellipsis,
                                                  style: theme
                                                      .textTheme
                                                      .titleMedium,
                                                ),
                                                const SizedBox(height: 2),
                                                Text(
                                                  [
                                                    if (c.courtName != null)
                                                      c.courtName!,
                                                    'Status: ${c.status[0].toUpperCase()}${c.status.substring(1)}',
                                                  ].join(' • '),
                                                  maxLines: 1,
                                                  overflow:
                                                      TextOverflow.ellipsis,
                                                  style:
                                                      theme.textTheme.bodySmall,
                                                ),
                                              ],
                                            ),
                                          ),
                                          const Icon(
                                            Icons.chevron_right,
                                            size: 20,
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            )
                            .toList(growable: false),
                      );
                    },
                  ),

                  const SizedBox(height: 18),

                  // 5. Minimal Horizontal Module Strip (replaces cluttered 8-tile grid!)
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        _MiniShortcutPill(
                          icon: Icons.add,
                          label: 'Create Case',
                          onTap: () => context.push(AppRoutes.createCase),
                        ),
                        const SizedBox(width: 8),
                        _MiniShortcutPill(
                          icon: Icons.people_outline,
                          label: 'Clients',
                          onTap: () => context.push(AppRoutes.clients),
                        ),
                        const SizedBox(width: 8),
                        _MiniShortcutPill(
                          icon: Icons.checklist_outlined,
                          label: 'Tasks',
                          onTap: () => context.push(AppRoutes.tasks),
                        ),
                        const SizedBox(width: 8),
                        _MiniShortcutPill(
                          icon: Icons.menu_book_outlined,
                          label: 'Legal Research',
                          onTap: () => context.push(AppRoutes.legalResearch),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 20),

                  // 6. Calm Workspace Plan & Account Footer Row
                  profileAsync.maybeWhen(
                    data: (user) {
                      final workspace = user?.activeWorkspace;
                      final sub = workspace?.subscription;
                      return Card(
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 12,
                          ),
                          child: Wrap(
                            alignment: WrapAlignment.spaceBetween,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            spacing: 10,
                            runSpacing: 8,
                            children: [
                              Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  if (sub != null)
                                    StatusBadge(
                                      label:
                                          '${sub.displayLabel.toUpperCase()} PLAN • ${sub.status.toUpperCase()}',
                                      tone: StatusTone.info,
                                      icon: Icons.workspace_premium_outlined,
                                    )
                                  else
                                    Text(
                                      workspace?.name ?? 'Workspace',
                                      style: theme.textTheme.labelMedium,
                                    ),
                                ],
                              ),
                              Wrap(
                                spacing: 4,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  if (sub != null)
                                    TextButton(
                                      onPressed: () =>
                                          _showPlansDialog(context, sub),
                                      child: const Text('View Plans'),
                                    ),
                                  OutlinedButton(
                                    style: OutlinedButton.styleFrom(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 14,
                                        vertical: 8,
                                      ),
                                    ),
                                    onPressed: actionState.isLoading
                                        ? null
                                        : () async {
                                            final ok = await ref
                                                .read(
                                                  authActionProvider.notifier,
                                                )
                                                .signOut();
                                            if (ok && context.mounted) {
                                              context.go(AppRoutes.login);
                                            }
                                          },
                                    child: const Text('Sign Out'),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      );
                    },
                    orElse: () => const SizedBox.shrink(),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  static bool _isToday(DateTime dt) {
    final now = DateTime.now();
    final local = dt.toLocal();
    return local.year == now.year &&
        local.month == now.month &&
        local.day == now.day;
  }

  static Future<void> _showAccountSheet(BuildContext context, WidgetRef ref) {
    final user = ref.read(currentUserProfileProvider).value;
    final workspace = user?.activeWorkspace;
    final isDark = ref.read(themeModeProvider) == ThemeMode.dark;

    return showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                user?.profile?.fullName ?? 'Counsel',
                style: Theme.of(ctx).textTheme.titleLarge,
              ),
              if (user?.email != null)
                Text(user!.email!, style: Theme.of(ctx).textTheme.bodySmall),
              if (workspace != null) ...[
                const SizedBox(height: 6),
                Text(
                  '${workspace.name} • ${workspace.role.toUpperCase()}',
                  style: Theme.of(ctx).textTheme.labelSmall,
                ),
              ],
              const Divider(height: 24),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                secondary: Icon(
                  isDark ? Icons.dark_mode_outlined : Icons.light_mode_outlined,
                ),
                title: const Text('Dark Theme'),
                subtitle: const Text('Light theme is enabled by default'),
                value: isDark,
                onChanged: (val) {
                  ref
                      .read(themeModeProvider.notifier)
                      .setMode(val ? ThemeMode.dark : ThemeMode.light);
                  Navigator.pop(ctx);
                },
              ),
              if (workspace?.subscription != null)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.workspace_premium_outlined),
                  title: Text(
                    '${workspace!.subscription!.displayLabel} Plan',
                  ),
                  trailing: const Text('View'),
                  onTap: () {
                    Navigator.pop(ctx);
                    _showPlansDialog(context, workspace.subscription!);
                  },
                ),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.people_outline),
                title: const Text('Clients Directory'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push(AppRoutes.clients);
                },
              ),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.menu_book_outlined),
                title: const Text('Legal Research Library'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push(AppRoutes.legalResearch);
                },
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () async {
                  Navigator.pop(ctx);
                  final ok = await ref
                      .read(authActionProvider.notifier)
                      .signOut();
                  if (ok && context.mounted) context.go(AppRoutes.login);
                },
                icon: const Icon(Icons.logout_outlined, size: 18),
                label: const Text('Sign Out'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  static Future<void> _showPlansDialog(
    BuildContext context,
    WorkspaceSubscription current,
  ) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final tiers = const <(String, String, String)>[
      (
        'Free',
        '1 seat • Core cases, documents, calendar, legal research & PDF export',
        'free',
      ),
      (
        'Solo / Premium',
        'Expanded AI document analysis, legal research & cloud storage quota',
        'solo',
      ),
      (
        'Law Firm',
        'Multi-lawyer collaboration, roles (admin/lawyer/paralegal/viewer) & firm reports',
        'firm',
      ),
    ];

    return showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Workspace Plans'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Current workspace: ${current.displayLabel} '
                '(${current.seatLimit} seat${current.seatLimit == 1 ? '' : 's'}, '
                '${current.storageMbLabel} storage).',
                style: theme.textTheme.bodyMedium?.copyWith(
                  fontWeight: FontWeight.w500,
                ),
              ),
              const SizedBox(height: 12),
              for (final (name, desc, code) in tiers) ...[
                Container(
                  width: double.infinity,
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: current.planCode.toLowerCase() == code
                        ? scheme.secondaryContainer
                        : scheme.surfaceContainerLow,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: scheme.outlineVariant),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        current.planCode.toLowerCase() == code
                            ? '$name (Active)'
                            : name,
                        style: theme.textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(desc, style: theme.textTheme.bodySmall),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 4),
              Text(
                'Note: Payment gateway & self-serve subscription billing are planned for a future release and are not active yet.',
                style: theme.textTheme.bodySmall?.copyWith(
                  fontStyle: FontStyle.italic,
                ),
              ),
            ],
          ),
        ),
        actions: [
          FilledButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }
}

class _MiniShortcutPill extends StatelessWidget {
  const _MiniShortcutPill({
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Material(
      color: scheme.surface,
      shape: StadiumBorder(side: BorderSide(color: scheme.outlineVariant)),
      child: InkWell(
        customBorder: const StadiumBorder(),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(icon, size: 16, color: scheme.primary),
              const SizedBox(width: 6),
              Text(
                label,
                style: theme.textTheme.labelMedium?.copyWith(
                  color: scheme.onSurface,
                  fontSize: 12.5,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
