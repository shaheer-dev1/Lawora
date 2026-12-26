import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/schedule_models.dart';
import 'providers/schedule_provider.dart';
import 'widgets/schedule_dialogs.dart';

/// List of upcoming, past, and all court hearings.
class HearingsScreen extends ConsumerStatefulWidget {
  const HearingsScreen({super.key});

  @override
  ConsumerState<HearingsScreen> createState() => _HearingsScreenState();
}

class _HearingsScreenState extends ConsumerState<HearingsScreen> {
  String _scope = 'upcoming';

  @override
  Widget build(BuildContext context) {
    final hearingsAsync = ref.watch(hearingsProvider(_scope));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Hearings'),
        actions: [
          IconButton(
            tooltip: 'Calendar View',
            onPressed: () => context.push(AppRoutes.calendar),
            icon: const Icon(Icons.calendar_month_outlined),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          final ok = await showCreateOrEditHearingDialog(context);
          if (ok) {
            ref.invalidate(hearingsProvider);
            ref.invalidate(calendarMonthAgendaProvider);
          }
        },
        icon: const Icon(Icons.add),
        label: const Text('Schedule Hearing'),
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 800),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
                  child: Wrap(
                    spacing: 8,
                    children: [
                      for (final opt in const [
                        ('upcoming', 'Upcoming'),
                        ('past', 'Past'),
                        ('all', 'All'),
                      ])
                        ChoiceChip(
                          label: Text(opt.$2),
                          selected: _scope == opt.$1,
                          onSelected: (_) => setState(() => _scope = opt.$1),
                        ),
                    ],
                  ),
                ),
                Expanded(
                  child: hearingsAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (error, _) => Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Text(
                          error is ApiException
                              ? error.message
                              : error.toString(),
                          textAlign: TextAlign.center,
                        ),
                      ),
                    ),
                    data: (hearings) {
                      if (hearings.isEmpty) {
                        return Center(
                          child: Padding(
                            padding: const EdgeInsets.all(24),
                            child: Text(
                              'No $_scope hearings found.',
                              style: theme.textTheme.bodyLarge?.copyWith(
                                color: scheme.onSurfaceVariant,
                              ),
                            ),
                          ),
                        );
                      }
                      return RefreshIndicator(
                        onRefresh: () async {
                          ref.invalidate(hearingsProvider(_scope));
                          await ref.read(hearingsProvider(_scope).future);
                        },
                        child: ListView.builder(
                          padding: const EdgeInsets.fromLTRB(16, 8, 16, 88),
                          itemCount: hearings.length,
                          itemBuilder: (context, idx) {
                            final h = hearings[idx];
                            return Card(
                              margin: const EdgeInsets.only(bottom: 10),
                              child: ListTile(
                                leading: CircleAvatar(
                                  child: Icon(
                                    Icons.gavel_outlined,
                                    color: scheme.primary,
                                  ),
                                ),
                                title: Text(
                                  h.title,
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                subtitle: Padding(
                                  padding: const EdgeInsets.only(top: 4),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      if (h.caseTitle != null)
                                        Text(h.caseTitle!),
                                      Text(
                                        [
                                          ScheduleConstants.formatLocalDateTime(
                                            h.scheduledAt,
                                          ),
                                          if (h.courtName != null) h.courtName!,
                                        ].join(' • '),
                                      ),
                                    ],
                                  ),
                                ),
                                trailing: StatusBadge(
                                  label: ScheduleConstants.formatLabel(
                                    h.status,
                                  ),
                                  tone: switch (h.status) {
                                    'completed' => StatusTone.success,
                                    'adjourned' => StatusTone.warning,
                                    'cancelled' => StatusTone.error,
                                    _ => StatusTone.info,
                                  },
                                ),
                                onTap: () => context.push(
                                  AppRoutes.hearingDetailPath(h.id),
                                ),
                              ),
                            );
                          },
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
