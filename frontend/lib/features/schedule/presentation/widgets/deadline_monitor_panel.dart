import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router/app_routes.dart';
import '../../../../core/errors/api_exception.dart';
import '../../../../shared/widgets/status_badge.dart';
import '../../../agents/data/models/agent_models.dart';
import '../../../agents/presentation/providers/agents_provider.dart';

final deadlineAgentRunsProvider =
    FutureProvider.autoDispose<List<AgentRunRecord>>((ref) async {
      final all = await ref.watch(agentRepositoryProvider).listRuns();
      return all
          .where((r) => r.agentName == 'deadline_monitoring')
          .toList(growable: false);
    });

/// Embedded Deadline & Monitoring Agent card inside [CalendarScreen].
class DeadlineMonitorPanel extends ConsumerStatefulWidget {
  const DeadlineMonitorPanel({super.key});

  @override
  ConsumerState<DeadlineMonitorPanel> createState() =>
      _DeadlineMonitorPanelState();
}

class _DeadlineMonitorPanelState extends ConsumerState<DeadlineMonitorPanel> {
  final _ctrl = TextEditingController();
  bool _asking = false;
  String? _error;

  static const List<(String, String)> _quickPrompts = [
    (
      'Next week hearings',
      'Meri next week ki upcoming hearings konsi hain?',
    ),
    (
      'Overdue tasks',
      'Mere overdue tasks aur urgent deadlines kya hain?',
    ),
    (
      'Pending tasks',
      'Mere saare pending tasks ki list aur priorities batayein.',
    ),
    (
      'Conflict check',
      'Kya meri upcoming hearings mein koi scheduling conflict hai?',
    ),
    (
      'In-app reminders',
      'Mere pending in-app reminders dikhayein.',
    ),
  ];

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _ask([String? overrideText]) async {
    final text = (overrideText ?? _ctrl.text).trim();
    if (text.length < 2 || _asking) return;
    setState(() {
      _asking = true;
      _error = null;
    });
    try {
      await ref.read(agentRepositoryProvider).sendMessage(message: text);
      if (overrideText == null) _ctrl.clear();
      ref.invalidate(deadlineAgentRunsProvider);
      ref.invalidate(agentRunsProvider);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } catch (err) {
      if (mounted) setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _asking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final runsAsync = ref.watch(deadlineAgentRunsProvider);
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
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Icon(Icons.alarm_on_outlined, color: scheme.primary),
                Text(
                  'Ask Deadline & Monitoring Agent',
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const StatusBadge(
                  label: 'In-App Only',
                  tone: StatusTone.info,
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Checks upcoming hearings, overdue/pending tasks, conflicts, and personal in-app reminders. Push, email, WhatsApp, and background monitoring are not enabled.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: _quickPrompts
                  .map(
                    (p) => ActionChip(
                      label: Text(p.$1),
                      onPressed: _asking ? null : () => _ask(p.$2),
                    ),
                  )
                  .toList(growable: false),
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _ctrl,
                    minLines: 1,
                    maxLines: 2,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _ask(),
                    decoration: const InputDecoration(
                      hintText:
                          'e.g., Meri next week ki upcoming hearings konsi hain?',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton.icon(
                  onPressed: _asking ? null : () => _ask(),
                  icon: _asking
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.send, size: 16),
                  label: Text(_asking ? 'Checking...' : 'Check'),
                ),
              ],
            ),
            if (_error != null) ...[
              const SizedBox(height: 8),
              Text(_error!, style: TextStyle(color: scheme.error)),
            ],
            runsAsync.maybeWhen(
              data: (runs) {
                if (runs.isEmpty) return const SizedBox.shrink();
                final latest = runs.first;
                final out = latest.structuredOutput;
                return Padding(
                  padding: const EdgeInsets.only(top: 14),
                  child: Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.surfaceContainerLow,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: scheme.outlineVariant),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          latest.userMessage,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w600,
                            color: scheme.primary,
                          ),
                        ),
                        const SizedBox(height: 6),
                        SelectableText(out.answer),
                        if (out.importantDates.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          ...out.importantDates.map((d) => Text('•  $d')),
                        ],
                        if (out.references.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 6,
                            runSpacing: 6,
                            children: out.references
                                .map(
                                  (r) => ActionChip(
                                    visualDensity: VisualDensity.compact,
                                    label: Text(
                                      '${r.kind.toUpperCase()}: ${r.title}',
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                    onPressed: switch (r.kind) {
                                      'hearing' => () => context.push(
                                        AppRoutes.hearingDetailPath(r.id),
                                      ),
                                      'task' => () =>
                                          context.push(AppRoutes.tasks),
                                      'case' => () => context.push(
                                        AppRoutes.caseDetailPath(r.id),
                                      ),
                                      _ => null,
                                    },
                                  ),
                                )
                                .toList(growable: false),
                          ),
                        ],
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
    );
  }
}
