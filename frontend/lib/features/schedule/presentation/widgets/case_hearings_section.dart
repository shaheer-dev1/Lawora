import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router/app_routes.dart';
import '../../../../core/errors/api_exception.dart';
import '../../../../shared/widgets/status_badge.dart';
import '../../../cases/presentation/providers/cases_provider.dart';
import '../../data/models/schedule_models.dart';
import '../providers/schedule_provider.dart';
import 'schedule_dialogs.dart';

/// Embedded Hearings card shown inside [CaseDetailScreen].
class CaseHearingsSection extends ConsumerWidget {
  const CaseHearingsSection({required this.caseId, super.key});

  final String caseId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hearingsAsync = ref.watch(caseHearingsProvider(caseId));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 8,
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  hearingsAsync.maybeWhen(
                    data: (items) => 'Hearings (${items.length})',
                    orElse: () => 'Hearings',
                  ),
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                TextButton.icon(
                  onPressed: () async {
                    final added = await showCreateOrEditHearingDialog(
                      context,
                      fixedCaseId: caseId,
                    );
                    if (added) {
                      ref.invalidate(caseHearingsProvider(caseId));
                      ref.invalidate(hearingsProvider);
                      ref.invalidate(caseDetailProvider(caseId));
                    }
                  },
                  icon: const Icon(Icons.event_available_outlined, size: 18),
                  label: const Text('Add Hearing'),
                ),
              ],
            ),
            const Divider(height: 20),
            hearingsAsync.when(
              loading: () => const Padding(
                padding: EdgeInsets.symmetric(vertical: 12),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (error, _) => Text(
                error is ApiException ? error.message : error.toString(),
                style: theme.textTheme.bodySmall?.copyWith(color: scheme.error),
              ),
              data: (hearings) {
                if (hearings.isEmpty) {
                  return Text(
                    'No hearings scheduled for this case yet.',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  );
                }
                return Column(
                  children: hearings
                      .map(
                        (h) => ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: CircleAvatar(
                            child: Icon(
                              Icons.gavel_outlined,
                              size: 18,
                              color: scheme.primary,
                            ),
                          ),
                          title: Text(h.title),
                          subtitle: Text(
                            [
                              ScheduleConstants.formatLocalDateTime(
                                h.scheduledAt,
                              ),
                              if (h.courtroom != null) h.courtroom!,
                            ].join(' • '),
                          ),
                          trailing: StatusBadge(
                            label: ScheduleConstants.formatLabel(h.status),
                            tone: _hearingTone(h.status),
                          ),
                          onTap: () => context.push(
                            AppRoutes.hearingDetailPath(h.id),
                          ),
                        ),
                      )
                      .toList(growable: false),
                );
              },
            ),
          ],
        ),
      ),
    );
  }

  static StatusTone _hearingTone(String status) => switch (status) {
    'completed' => StatusTone.success,
    'adjourned' => StatusTone.warning,
    'cancelled' => StatusTone.error,
    _ => StatusTone.info,
  };
}
