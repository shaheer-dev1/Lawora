import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/errors/api_exception.dart';
import '../../../../shared/widgets/status_badge.dart';
import '../../../agents/data/models/agent_models.dart';
import '../../../agents/presentation/providers/agents_provider.dart';
import '../../../schedule/presentation/providers/schedule_provider.dart';
import '../providers/cases_provider.dart';

final casePlanningRunsProvider = FutureProvider.autoDispose
    .family<List<AgentRunRecord>, String>((ref, caseId) async {
      final all = await ref
          .watch(agentRepositoryProvider)
          .listRuns(caseId: caseId);
      return all
          .where((r) => r.agentName == 'case_planning_drafting')
          .toList(growable: false);
    });

/// Embedded Case Planning & Drafting Agent panel shown inside [CaseDetailScreen].
///
/// Generates next-step plans and legal drafts grounded strictly in authorized
/// case details, documents, hearings, and tasks. Any proposed task/reminder/note
/// ALWAYS requires explicit lawyer approval before execution.
class CasePlanningPanel extends ConsumerStatefulWidget {
  const CasePlanningPanel({required this.caseId, super.key});

  final String caseId;

  @override
  ConsumerState<CasePlanningPanel> createState() => _CasePlanningPanelState();
}

class _CasePlanningPanelState extends ConsumerState<CasePlanningPanel> {
  final _ctrl = TextEditingController();
  bool _running = false;
  String? _decidingApprovalId;
  String? _error;

  static const List<(String, String)> _quickPrompts = [
    (
      'Next steps & draft',
      'Mere case ke liye next steps suggest karo aur ek legal draft prepare karo.',
    ),
    (
      'Draft legal notice',
      'Is case ki available information se ek AI-draft legal notice prepare karo aur missing facts highlight karo.',
    ),
    (
      'Case summary plan',
      'Prepare a structured case summary, planning roadmap, and checklist from this case record.',
    ),
    (
      'Propose follow-up task',
      'Suggest concrete next steps and propose creating a follow-up task for my approval.',
    ),
  ];

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _ask([String? overrideText]) async {
    final text = (overrideText ?? _ctrl.text).trim();
    if (text.length < 2 || _running) return;
    setState(() {
      _running = true;
      _error = null;
    });
    try {
      await ref
          .read(agentRepositoryProvider)
          .sendMessage(message: text, caseId: widget.caseId);
      if (overrideText == null) _ctrl.clear();
      ref.invalidate(casePlanningRunsProvider(widget.caseId));
      ref.invalidate(agentRunsProvider);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } catch (err) {
      if (mounted) setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  Future<void> _decide(AgentApproval ap, String decision) async {
    setState(() {
      _decidingApprovalId = ap.id;
      _error = null;
    });
    try {
      await ref
          .read(agentRepositoryProvider)
          .decideApproval(approvalId: ap.id, decision: decision);
      ref.invalidate(casePlanningRunsProvider(widget.caseId));
      ref.invalidate(agentRunsProvider);
      ref.invalidate(caseDetailProvider(widget.caseId));
      ref.invalidate(tasksListProvider);
      ref.invalidate(remindersProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              decision == 'approved'
                  ? 'Approved action executed.'
                  : 'Proposed action rejected — no change made.',
            ),
          ),
        );
      }
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } finally {
      if (mounted) setState(() => _decidingApprovalId = null);
    }
  }

  Future<void> _copyDraft(String title, String content) async {
    await Clipboard.setData(ClipboardData(text: '$title\n\n$content'));
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('AI draft copied to clipboard.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final runsAsync = ref.watch(casePlanningRunsProvider(widget.caseId));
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
                Icon(Icons.edit_note_outlined, color: scheme.primary),
                Text(
                  'Case Planning & Drafting Agent',
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const StatusBadge(
                  label: 'Approval Required',
                  tone: StatusTone.warning,
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Uses this case’s details, saved documents, hearings, and tasks to suggest next steps and prepare reviewable legal drafts. Proposed tasks, reminders, or notes never execute until you explicitly approve.',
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
                      onPressed: _running ? null : () => _ask(p.$2),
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
                    maxLines: 3,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _ask(),
                    decoration: const InputDecoration(
                      hintText:
                          'e.g., Next steps suggest karo aur legal draft banao...',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton.icon(
                  onPressed: _running ? null : () => _ask(),
                  icon: _running
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.auto_awesome, size: 16),
                  label: Text(_running ? 'Drafting...' : 'Draft'),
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
                    padding: const EdgeInsets.all(14),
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
                        if (out.keyPoints.isNotEmpty) ...[
                          const SizedBox(height: 10),
                          Text(
                            'Suggested Next Steps',
                            style: theme.textTheme.labelMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          ...out.keyPoints.map((pt) => Text('•  $pt')),
                        ],
                        if (out.draftContent != null &&
                            out.draftContent!.isNotEmpty) ...[
                          const SizedBox(height: 12),
                          Container(
                            width: double.infinity,
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: scheme.surfaceContainerHighest,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 4,
                                  alignment: WrapAlignment.spaceBetween,
                                  crossAxisAlignment: WrapCrossAlignment.center,
                                  children: [
                                    const StatusBadge(
                                      label: 'AI-Generated Draft • Review Required',
                                      tone: StatusTone.warning,
                                    ),
                                    TextButton.icon(
                                      onPressed: () => _copyDraft(
                                        out.draftTitle ?? 'AI Legal Draft',
                                        out.draftContent!,
                                      ),
                                      icon: const Icon(Icons.copy, size: 16),
                                      label: const Text('Copy Draft'),
                                    ),
                                  ],
                                ),
                                if (out.draftTitle != null) ...[
                                  const SizedBox(height: 6),
                                  Text(
                                    out.draftTitle!,
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ],
                                const SizedBox(height: 6),
                                SelectableText(out.draftContent!),
                              ],
                            ),
                          ),
                        ],
                        if (out.missingInfoOrWarnings.isNotEmpty) ...[
                          const SizedBox(height: 10),
                          ...out.missingInfoOrWarnings.map(
                            (w) => Text(
                              '⚠  $w',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: scheme.onSurfaceVariant,
                              ),
                            ),
                          ),
                        ],
                        for (final ap in latest.approvals) ...[
                          const SizedBox(height: 12),
                          Container(
                            width: double.infinity,
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: scheme.secondaryContainer,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Proposed Action: ${ap.actionSummary}',
                                  style: TextStyle(
                                    fontWeight: FontWeight.w600,
                                    color: scheme.onSecondaryContainer,
                                  ),
                                ),
                                Text(
                                  '${ap.actionType} • Status: ${ap.status}',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: scheme.onSecondaryContainer,
                                  ),
                                ),
                                if (ap.status == 'pending') ...[
                                  const SizedBox(height: 8),
                                  Wrap(
                                    spacing: 8,
                                    children: [
                                      FilledButton.icon(
                                        onPressed: _decidingApprovalId == ap.id
                                            ? null
                                            : () => _decide(ap, 'approved'),
                                        icon: const Icon(Icons.check, size: 16),
                                        label: const Text('Approve & Execute'),
                                      ),
                                      OutlinedButton.icon(
                                        onPressed: _decidingApprovalId == ap.id
                                            ? null
                                            : () => _decide(ap, 'rejected'),
                                        icon: const Icon(Icons.close, size: 16),
                                        label: const Text('Reject'),
                                      ),
                                    ],
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ],
                        const SizedBox(height: 8),
                        Text(
                          out.disclaimer,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: scheme.onSurfaceVariant,
                            fontStyle: FontStyle.italic,
                          ),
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
    );
  }
}
