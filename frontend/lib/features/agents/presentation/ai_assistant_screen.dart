import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../app/theme/app_theme.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../cases/presentation/providers/cases_provider.dart';
import '../../schedule/presentation/providers/schedule_provider.dart';
import '../data/models/agent_models.dart';
import 'providers/agents_provider.dart';

/// Chat-style AI Assistant interface backed by the Central Orchestrator and 4 specialized agents.
class AiAssistantScreen extends ConsumerStatefulWidget {
  const AiAssistantScreen({super.key});

  @override
  ConsumerState<AiAssistantScreen> createState() => _AiAssistantScreenState();
}

class _AiAssistantScreenState extends ConsumerState<AiAssistantScreen> {
  final _inputController = TextEditingController();
  String? _selectedCaseId;
  bool _sending = false;
  String? _errorMessage;
  String? _decidingApprovalId;

  @override
  void dispose() {
    _inputController.dispose();
    super.dispose();
  }

  Future<void> _send([String? overrideText]) async {
    final text = (overrideText ?? _inputController.text).trim();
    if (text.length < 2 || _sending) return;

    setState(() {
      _sending = true;
      _errorMessage = null;
    });
    try {
      await ref
          .read(agentRepositoryProvider)
          .sendMessage(message: text, caseId: _selectedCaseId);
      if (overrideText == null) _inputController.clear();
      ref.invalidate(agentRunsProvider);
    } on ApiException catch (err) {
      if (mounted) setState(() => _errorMessage = err.message);
    } catch (err) {
      if (mounted) setState(() => _errorMessage = err.toString());
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _decide(AgentApproval approval, String decision) async {
    setState(() {
      _decidingApprovalId = approval.id;
      _errorMessage = null;
    });
    try {
      await ref
          .read(agentRepositoryProvider)
          .decideApproval(approvalId: approval.id, decision: decision);
      ref.invalidate(agentRunsProvider);
      ref.invalidate(tasksListProvider);
      ref.invalidate(remindersProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              decision == 'approved'
                  ? 'Action approved and executed.'
                  : 'Action rejected.',
            ),
          ),
        );
      }
    } on ApiException catch (err) {
      if (mounted) setState(() => _errorMessage = err.message);
    } finally {
      if (mounted) setState(() => _decidingApprovalId = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final runsAsync = ref.watch(agentRunsProvider);
    final casesAsync = ref.watch(casesListProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const LaworaAppBarTitle(title: 'AI Legal Assistant'),
        actions: [
          IconButton(
            tooltip: 'Refresh history',
            onPressed: () => ref.invalidate(agentRunsProvider),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      bottomNavigationBar: const LaworaBottomNav(currentIndex: 3),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 840),
            child: Column(
              children: [
                // Optional case context selector
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 10, 16, 6),
                  child: casesAsync.maybeWhen(
                    data: (cases) => DropdownButtonFormField<String?>(
                      initialValue: cases.any((c) => c.id == _selectedCaseId)
                          ? _selectedCaseId
                          : null,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        labelText: 'Case Context (Optional)',
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                      items: [
                        const DropdownMenuItem<String?>(
                          value: null,
                          child: Text('General workspace context'),
                        ),
                        ...cases.map(
                          (c) => DropdownMenuItem<String?>(
                            value: c.id,
                            child: Text(
                              c.title,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                      onChanged: (v) => setState(() => _selectedCaseId = v),
                    ),
                    orElse: () => const SizedBox.shrink(),
                  ),
                ),
                if (_errorMessage != null)
                  Container(
                    width: double.infinity,
                    margin: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 4,
                    ),
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.errorContainer,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      _errorMessage!,
                      style: TextStyle(color: scheme.onErrorContainer),
                    ),
                  ),
                Expanded(
                  child: runsAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (err, _) => Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Text(
                          err is ApiException ? err.message : err.toString(),
                          textAlign: TextAlign.center,
                        ),
                      ),
                    ),
                    data: (runs) {
                      if (runs.isEmpty) {
                        return Center(
                          child: Padding(
                            padding: const EdgeInsets.all(24),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  'Ask single-agent or multi-agent questions. The Central Orchestrator delegates to the right agents and combines their results.',
                                  textAlign: TextAlign.center,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                                const SizedBox(height: 14),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 8,
                                  alignment: WrapAlignment.center,
                                  children: [
                                    ActionChip(
                                      label: const Text(
                                        'Case + Docs + Hearing Prep (Multi-Agent)',
                                      ),
                                      onPressed: _sending
                                          ? null
                                          : () => _send(
                                              'Mere case ki details check karo, uploaded documents analyze karo aur next hearing se pehle mujhe kya prepare karna chahiye batao.',
                                            ),
                                    ),
                                    ActionChip(
                                      label: const Text('Next week hearings'),
                                      onPressed: _sending
                                          ? null
                                          : () => _send(
                                              'Meri next week ki upcoming hearings konsi hain?',
                                            ),
                                    ),
                                    ActionChip(
                                      label: const Text('Contract breach laws'),
                                      onPressed: _sending
                                          ? null
                                          : () => _send(
                                              'Pakistan mein contract breach ke related relevant legal provisions kya hain?',
                                            ),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        );
                      }
                      return ListView.builder(
                        padding: const EdgeInsets.all(16),
                        itemCount: runs.length,
                        itemBuilder: (context, idx) => _AgentRunCard(
                          run: runs[idx],
                          decidingApprovalId: _decidingApprovalId,
                          onDecide: _decide,
                        ),
                      );
                    },
                  ),
                ),
                if (_sending) const LinearProgressIndicator(),
                // Input bar
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _inputController,
                          minLines: 1,
                          maxLines: 3,
                          textInputAction: TextInputAction.send,
                          onSubmitted: (_) => _send(),
                          decoration: const InputDecoration(
                            hintText:
                                'Ask about deadlines, documents, legal refs, or draft a plan...',
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      FilledButton.icon(
                        onPressed: _sending ? null : _send,
                        icon: const Icon(Icons.send, size: 18),
                        label: const Text('Send'),
                      ),
                    ],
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

class _AgentRunCard extends StatelessWidget {
  const _AgentRunCard({
    required this.run,
    required this.decidingApprovalId,
    required this.onDecide,
  });

  final AgentRunRecord run;
  final String? decidingApprovalId;
  final Future<void> Function(AgentApproval approval, String decision) onDecide;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final out = run.structuredOutput;

    return Card(
      margin: const EdgeInsets.only(bottom: 14),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // User prompt bubble
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: scheme.primaryContainer,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                run.userMessage,
                style: TextStyle(
                  color: scheme.onPrimaryContainer,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
            const SizedBox(height: 12),
            // Agent identification & status
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                StatusBadge(
                  label: AgentLabels.displayName(run.agentName),
                  tone: StatusTone.info,
                  icon: run.agentName == 'orchestrator'
                      ? Icons.hub_outlined
                      : Icons.smart_toy_outlined,
                ),
                StatusBadge(
                  label: run.status.replaceAll('_', ' ').toUpperCase(),
                  tone: switch (run.status) {
                    'completed' => StatusTone.success,
                    'awaiting_approval' => StatusTone.warning,
                    'failed' => StatusTone.error,
                    _ => StatusTone.info,
                  },
                ),
              ],
            ),
            if (out.delegatedAgents.length > 1) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 4,
                children: out.delegatedAgents
                    .map(
                      (ag) => Chip(
                        visualDensity: VisualDensity.compact,
                        avatar: const Icon(Icons.smart_toy_outlined, size: 14),
                        label: Text(
                          AgentLabels.displayName(ag),
                          style: theme.textTheme.labelSmall,
                        ),
                      ),
                    )
                    .toList(growable: false),
              ),
            ],
            const SizedBox(height: 10),
            SelectableText(out.answer, style: theme.textTheme.bodyMedium),
            if (out.agentContributions.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(
                'Agent Breakdown',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              ...out.agentContributions.map(
                (c) => Container(
                  width: double.infinity,
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: scheme.surfaceContainerLow,
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: scheme.outlineVariant),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        c.displayName,
                        style: theme.textTheme.labelMedium?.copyWith(
                          fontWeight: FontWeight.w600,
                          color: scheme.primary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(c.summary, style: theme.textTheme.bodySmall),
                      ...c.findings.map(
                        (f) => Text(
                          '•  $f',
                          style: theme.textTheme.bodySmall,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            if (out.keyPoints.isNotEmpty) ...[
              const SizedBox(height: 10),
              ...out.keyPoints.map(
                (pt) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text('•  $pt'),
                ),
              ),
            ],
            if (out.importantDates.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text(
                'Important Dates & Deadlines:',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              ...out.importantDates.map((d) => Text('•  $d')),
            ],
            if (out.obligations.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text(
                'Obligations / Directions:',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              ...out.obligations.map((o) => Text('•  $o')),
            ],
            if (out.extractedEntities.isNotEmpty) ...[
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: out.extractedEntities
                    .map(
                      (e) => Chip(
                        visualDensity: VisualDensity.compact,
                        label: Text(
                          '${e.entityType.replaceAll('_', ' ')}: ${e.entityValue}',
                          style: theme.textTheme.labelSmall,
                        ),
                      ),
                    )
                    .toList(growable: false),
              ),
            ],
            if (out.draftContent != null && out.draftContent!.isNotEmpty) ...[
              const SizedBox(height: 12),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(10),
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
                          onPressed: () async {
                            await Clipboard.setData(
                              ClipboardData(
                                text:
                                    '${out.draftTitle ?? 'AI Legal Draft'}\n\n${out.draftContent!}',
                              ),
                            );
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                const SnackBar(
                                  content: Text('AI draft copied to clipboard.'),
                                ),
                              );
                            }
                          },
                          icon: const Icon(Icons.copy, size: 16),
                          label: const Text('Copy Draft'),
                        ),
                      ],
                    ),
                    if (out.draftTitle != null) ...[
                      const SizedBox(height: 8),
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
              Text(
                'Missing Info / Warnings:',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              ...out.missingInfoOrWarnings.map(
                (w) => Text(
                  '⚠  $w',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                  ),
                ),
              ),
            ],
            if (out.references.isNotEmpty) ...[
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: out.references
                    .map(
                      (r) => ActionChip(
                        label: Text(
                          '${r.kind.toUpperCase()}: ${r.title}',
                          overflow: TextOverflow.ellipsis,
                        ),
                        onPressed: switch (r.kind) {
                          'case' => () => context.push(
                            AppRoutes.caseDetailPath(r.id),
                          ),
                          'document' => () => context.push(
                            AppRoutes.documentDetailPath(r.id),
                          ),
                          'hearing' => () => context.push(
                            AppRoutes.hearingDetailPath(r.id),
                          ),
                          'task' => () => context.push(AppRoutes.tasks),
                          _ => null,
                        },
                      ),
                    )
                    .toList(growable: false),
              ),
            ],
            // Human-in-the-loop approval controls
            for (final ap in run.approvals) ...[
              const SizedBox(height: 12),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.secondaryContainer,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Proposed Action: ${ap.actionSummary}',
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w600,
                        color: scheme.onSecondaryContainer,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Type: ${ap.actionType} • Status: ${ap.status}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSecondaryContainer,
                      ),
                    ),
                    if (ap.status == 'pending') ...[
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: decidingApprovalId == ap.id
                                  ? null
                                  : () => onDecide(ap, 'rejected'),
                              icon: const Icon(Icons.close, size: 16),
                              label: const Text('Reject'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: FilledButton.icon(
                              style: FilledButton.styleFrom(
                                backgroundColor: LaworaColors.gold,
                                foregroundColor: LaworaColors.navyDark,
                              ),
                              onPressed: decidingApprovalId == ap.id
                                  ? null
                                  : () => onDecide(ap, 'approved'),
                              icon: const Icon(Icons.check, size: 16),
                              label: const Text('Approve & Execute'),
                            ),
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
  }
}
