import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/errors/api_exception.dart';
import '../../../../shared/widgets/status_badge.dart';
import '../../../agents/data/models/agent_models.dart';
import '../../../agents/presentation/providers/agents_provider.dart';
import '../../data/models/document_models.dart';
import '../providers/documents_provider.dart';

/// Embedded Document Intelligence Agent Q&A card inside [DocumentDetailScreen].
///
/// Lets a lawyer ask direct English or Roman Urdu questions about the specific
/// uploaded PDF, automatically analyzing/caching Phase 4 metadata when needed.
class DocumentIntelligencePanel extends ConsumerStatefulWidget {
  const DocumentIntelligencePanel({
    required this.documentId,
    required this.caseId,
    required this.hasExtractedText,
    required this.hasSavedAnalysis,
    super.key,
  });

  final String documentId;
  final String caseId;
  final bool hasExtractedText;
  final bool hasSavedAnalysis;

  @override
  ConsumerState<DocumentIntelligencePanel> createState() =>
      _DocumentIntelligencePanelState();
}

class _DocumentIntelligencePanelState
    extends ConsumerState<DocumentIntelligencePanel> {
  final _questionCtrl = TextEditingController();
  bool _asking = false;
  String? _error;

  static const List<(String, String)> _quickPrompts = [
    (
      'Important points',
      'Is document mein kya important points hain?',
    ),
    (
      'Dates & deadlines',
      'List all important dates and deadlines mentioned in this document.',
    ),
    (
      'Parties & case numbers',
      'Identify all parties, names, courts, judges, and case numbers in this document.',
    ),
    (
      'Obligations & risks',
      'What obligations, payments, penalties, or risks are mentioned in this document?',
    ),
    (
      'Urdu summary',
      'Is document ka asaan Roman Urdu mein khulasa aur ahem points batayein.',
    ),
  ];

  @override
  void dispose() {
    _questionCtrl.dispose();
    super.dispose();
  }

  Future<void> _ask([String? overrideText]) async {
    final text = (overrideText ?? _questionCtrl.text).trim();
    if (text.length < 2 || _asking) return;

    setState(() {
      _asking = true;
      _error = null;
    });
    try {
      await ref
          .read(agentRepositoryProvider)
          .sendMessage(
            message: text,
            caseId: widget.caseId,
            documentId: widget.documentId,
          );
      if (overrideText == null) _questionCtrl.clear();
      ref.invalidate(documentAgentRunsProvider(widget.documentId));
      // Refresh document detail in case auto-analysis saved summary/entities.
      ref.invalidate(documentDetailProvider(widget.documentId));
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
    final runsAsync = ref.watch(documentAgentRunsProvider(widget.documentId));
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
                Icon(Icons.smart_toy_outlined, color: scheme.primary),
                Text(
                  'Ask Document Intelligence Agent',
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const StatusBadge(
                  label: 'English & Roman Urdu',
                  tone: StatusTone.info,
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              widget.hasSavedAnalysis
                  ? 'Uses the saved document analysis, entities, and extracted PDF text to answer your questions accurately.'
                  : widget.hasExtractedText
                  ? 'First question will analyze and save this document automatically before answering.'
                  : 'No readable text was extracted from this PDF yet.',
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: _quickPrompts
                  .map(
                    (pair) => ActionChip(
                      label: Text(pair.$1),
                      onPressed: _asking || !widget.hasExtractedText
                          ? null
                          : () => _ask(pair.$2),
                    ),
                  )
                  .toList(growable: false),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _questionCtrl,
                    minLines: 1,
                    maxLines: 3,
                    enabled: widget.hasExtractedText && !_asking,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _ask(),
                    decoration: const InputDecoration(
                      hintText:
                          'e.g., Is judgment mein kya important points hain?',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton.icon(
                  onPressed: _asking || !widget.hasExtractedText
                      ? null
                      : () => _ask(),
                  icon: _asking
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.send, size: 16),
                  label: Text(_asking ? 'Analyzing...' : 'Ask'),
                ),
              ],
            ),
            if (_error != null) ...[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: scheme.errorContainer,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  _error!,
                  style: TextStyle(color: scheme.onErrorContainer),
                ),
              ),
            ],
            const Divider(height: 24),
            runsAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (err, _) => Text(
                err is ApiException ? err.message : err.toString(),
                style: TextStyle(color: scheme.error),
              ),
              data: (runs) {
                if (runs.isEmpty) {
                  return Text(
                    'No questions asked about this document yet. Tap a quick prompt above or type your own question.',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: runs
                      .map((run) => _DocQaEntry(run: run))
                      .toList(growable: false),
                );
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _DocQaEntry extends StatelessWidget {
  const _DocQaEntry({required this.run});

  final AgentRunRecord run;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final out = run.structuredOutput;

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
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
            run.userMessage,
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.w600,
              color: scheme.primary,
            ),
          ),
          const SizedBox(height: 6),
          SelectableText(out.answer, style: theme.textTheme.bodyMedium),
          if (out.keyPoints.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              'Important Points',
              style: theme.textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 2),
            ...out.keyPoints.map((pt) => Text('•  $pt')),
          ],
          if (out.importantDates.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              'Important Dates & Deadlines',
              style: theme.textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 2),
            ...out.importantDates.map((d) => Text('•  $d')),
          ],
          if (out.obligations.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              'Obligations / Directions',
              style: theme.textTheme.labelMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 2),
            ...out.obligations.map((o) => Text('•  $o')),
          ],
          if (out.extractedEntities.isNotEmpty) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: out.extractedEntities
                  .map(
                    (e) => Chip(
                      visualDensity: VisualDensity.compact,
                      label: Text(
                        '${DocumentConstants.formatLabel(e.entityType)}: ${e.entityValue}',
                        style: theme.textTheme.labelSmall,
                      ),
                    ),
                  )
                  .toList(growable: false),
            ),
          ],
          if (out.missingInfoOrWarnings.isNotEmpty) ...[
            const SizedBox(height: 8),
            ...out.missingInfoOrWarnings.map(
              (w) => Text(
                '⚠  $w',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: scheme.onSurfaceVariant,
                ),
              ),
            ),
          ],
          const SizedBox(height: 6),
          Text(
            out.disclaimer,
            style: theme.textTheme.bodySmall?.copyWith(
              color: scheme.onSurfaceVariant,
              fontStyle: FontStyle.italic,
            ),
          ),
        ],
      ),
    );
  }
}
