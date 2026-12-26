import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/errors/api_exception.dart';
import '../../../core/utils/date_time_utils.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/document_models.dart';
import 'providers/documents_provider.dart';
import 'widgets/document_intelligence_panel.dart';

/// Displays document metadata, secure download, and Gemini analysis results
/// with extracted facts clearly separated from AI-generated interpretations.
class DocumentDetailScreen extends ConsumerStatefulWidget {
  const DocumentDetailScreen({required this.documentId, super.key});

  final String documentId;

  @override
  ConsumerState<DocumentDetailScreen> createState() =>
      _DocumentDetailScreenState();
}

class _DocumentDetailScreenState extends ConsumerState<DocumentDetailScreen> {
  bool _downloading = false;
  bool _analyzing = false;
  String? _actionError;

  Future<void> _downloadDocument() async {
    setState(() {
      _downloading = true;
      _actionError = null;
    });
    try {
      final info = await ref
          .read(documentRepositoryProvider)
          .getDownloadUrl(widget.documentId);
      final uri = Uri.parse(info.signedUrl);
      final launched = await launchUrl(
        uri,
        mode: LaunchMode.externalApplication,
      );
      if (!launched && mounted) {
        setState(() {
          _actionError = 'Could not open the secure download link on this device.';
        });
      }
    } on ApiException catch (error) {
      if (mounted) setState(() => _actionError = error.message);
    } finally {
      if (mounted) setState(() => _downloading = false);
    }
  }

  Future<void> _runAnalysis({required bool force}) async {
    setState(() {
      _analyzing = true;
      _actionError = null;
    });
    try {
      final result = await ref
          .read(documentRepositoryProvider)
          .analyzeDocument(widget.documentId, force: force);
      ref.invalidate(documentDetailProvider(widget.documentId));
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              result.cached
                  ? 'Showing cached analysis (no new AI call).'
                  : 'Document analysis completed.',
            ),
          ),
        );
      }
    } on ApiException catch (error) {
      if (mounted) setState(() => _actionError = error.message);
    } finally {
      if (mounted) setState(() => _analyzing = false);
    }
  }

  Future<void> _confirmDelete(DocumentSummary doc) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Document?'),
        content: Text(
          'Permanently delete "${doc.originalFilename}" and its secure file?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
              foregroundColor: Theme.of(ctx).colorScheme.onError,
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    try {
      await ref.read(documentRepositoryProvider).deleteDocument(doc.id);
      ref.invalidate(caseDocumentsProvider(doc.caseId));
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Document deleted.')));
        context.pop();
      }
    } on ApiException catch (error) {
      if (mounted) setState(() => _actionError = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final detailAsync = ref.watch(documentDetailProvider(widget.documentId));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Document Details'),
        actions: [
          detailAsync.maybeWhen(
            data: (detail) => IconButton(
              tooltip: 'Delete document',
              onPressed: () => _confirmDelete(detail.summary),
              icon: const Icon(Icons.delete_outline),
            ),
            orElse: () => const SizedBox.shrink(),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: detailAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const StatusBadge(
                            label: 'Unable to load document',
                            tone: StatusTone.error,
                            icon: Icons.error_outline,
                          ),
                          const SizedBox(height: 12),
                          Text(
                            error is ApiException
                                ? error.message
                                : error.toString(),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: 16),
                          FilledButton.icon(
                            onPressed: () => ref.invalidate(
                              documentDetailProvider(widget.documentId),
                            ),
                            icon: const Icon(Icons.refresh),
                            label: const Text('Retry'),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
              data: (detail) {
                final doc = detail.summary;
                final analysis = detail.latestAnalysis;
                final hasCompleted = analysis?.status == 'completed';

                return RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(documentDetailProvider(widget.documentId));
                    await ref.read(
                      documentDetailProvider(widget.documentId).future,
                    );
                  },
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      // Metadata Card
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 6,
                                children: [
                                  StatusBadge(
                                    label: DocumentConstants.formatLabel(
                                      doc.processingStatus,
                                    ),
                                    tone: doc.processingStatus == 'ready'
                                        ? StatusTone.success
                                        : doc.processingStatus == 'failed'
                                        ? StatusTone.error
                                        : StatusTone.warning,
                                  ),
                                  StatusBadge(
                                    label: DocumentConstants.formatLabel(
                                      doc.documentCategory,
                                    ),
                                    tone: StatusTone.info,
                                  ),
                                  if (doc.ocrUsed)
                                    const StatusBadge(
                                      label: 'OCR Used',
                                      tone: StatusTone.warning,
                                    ),
                                ],
                              ),
                              const SizedBox(height: 12),
                              Text(
                                doc.originalFilename,
                                style: theme.textTheme.headlineSmall?.copyWith(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              const Divider(height: 24),
                              _MetaRow(
                                label: 'File Size',
                                value: DocumentConstants.formatFileSize(
                                  doc.fileSizeBytes,
                                ),
                              ),
                              if (doc.pageCount != null)
                                _MetaRow(
                                  label: 'Pages',
                                  value: '${doc.pageCount}',
                                ),
                              _MetaRow(
                                label: 'Text Chunks',
                                value: '${detail.chunkCount}',
                              ),
                              _MetaRow(
                                label: 'Uploaded',
                                value: DateTimeUtils.formatShortTimestamp(
                                  doc.createdAt,
                                ),
                              ),
                              _MetaRow(
                                label: 'Visibility',
                                value: DocumentConstants.formatLabel(
                                  doc.visibility,
                                ),
                              ),
                              if (doc.processingError != null &&
                                  doc.processingError!.isNotEmpty) ...[
                                const SizedBox(height: 10),
                                Container(
                                  width: double.infinity,
                                  padding: const EdgeInsets.all(12),
                                  decoration: BoxDecoration(
                                    color: scheme.errorContainer,
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    doc.processingError!,
                                    style: TextStyle(
                                      color: scheme.onErrorContainer,
                                    ),
                                  ),
                                ),
                              ],
                              if (_actionError != null) ...[
                                const SizedBox(height: 10),
                                Container(
                                  width: double.infinity,
                                  padding: const EdgeInsets.all(12),
                                  decoration: BoxDecoration(
                                    color: scheme.errorContainer,
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    _actionError!,
                                    style: TextStyle(
                                      color: scheme.onErrorContainer,
                                    ),
                                  ),
                                ),
                              ],
                              const SizedBox(height: 16),
                              Wrap(
                                spacing: 10,
                                runSpacing: 10,
                                children: [
                                  OutlinedButton.icon(
                                    onPressed: _downloading
                                        ? null
                                        : _downloadDocument,
                                    icon: _downloading
                                        ? const SizedBox(
                                            width: 16,
                                            height: 16,
                                            child: CircularProgressIndicator(
                                              strokeWidth: 2,
                                            ),
                                          )
                                        : const Icon(
                                            Icons.download_outlined,
                                            size: 18,
                                          ),
                                    label: Text(
                                      _downloading
                                          ? 'Preparing...'
                                          : 'View / Download PDF',
                                    ),
                                  ),
                                  FilledButton.icon(
                                    onPressed: _analyzing || detail.chunkCount == 0
                                        ? null
                                        : () => _runAnalysis(force: false),
                                    icon: _analyzing
                                        ? const SizedBox(
                                            width: 16,
                                            height: 16,
                                            child: CircularProgressIndicator(
                                              strokeWidth: 2,
                                            ),
                                          )
                                        : const Icon(
                                            Icons.auto_awesome_outlined,
                                            size: 18,
                                          ),
                                    label: Text(
                                      _analyzing
                                          ? 'Analyzing...'
                                          : hasCompleted
                                          ? 'Load Saved Analysis'
                                          : 'Analyze with Gemini',
                                    ),
                                  ),
                                  if (hasCompleted)
                                    TextButton.icon(
                                      onPressed: _analyzing
                                          ? null
                                          : () => _runAnalysis(force: true),
                                      icon: const Icon(Icons.refresh, size: 18),
                                      label: const Text('Re-analyze'),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                      if (doc.extractedTextPreview != null &&
                          doc.extractedTextPreview!.isNotEmpty) ...[
                        const SizedBox(height: 16),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Extracted Text Preview',
                                  style: theme.textTheme.titleMedium?.copyWith(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                const Divider(height: 18),
                                SelectableText(
                                  doc.extractedTextPreview!,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ],
                      const SizedBox(height: 16),
                      DocumentIntelligencePanel(
                        documentId: widget.documentId,
                        caseId: doc.caseId,
                        hasExtractedText: detail.chunkCount > 0,
                        hasSavedAnalysis: hasCompleted,
                      ),
                      const SizedBox(height: 16),
                      if (analysis == null)
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Text(
                              'No AI analysis saved for this document yet. Tap "Analyze with Gemini" to generate a structured summary separating extracted facts from AI interpretation.',
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: scheme.onSurfaceVariant,
                              ),
                            ),
                          ),
                        )
                      else if (analysis.status == 'failed')
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(18),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const StatusBadge(
                                  label: 'Last Analysis Failed',
                                  tone: StatusTone.error,
                                  icon: Icons.error_outline,
                                ),
                                const SizedBox(height: 8),
                                Text(
                                  analysis.errorMessage ??
                                      'Unknown analysis error.',
                                ),
                              ],
                            ),
                          ),
                        )
                      else
                        _AnalysisResultsSection(
                          analysis: analysis,
                          entities: detail.entities,
                        ),
                    ],
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

class _AnalysisResultsSection extends StatelessWidget {
  const _AnalysisResultsSection({
    required this.analysis,
    required this.entities,
  });

  final DocumentAnalysisRecord analysis;
  final List<ExtractedEntityRecord> entities;

  static Map<String, List<ExtractedEntityRecord>> _groupEntities(
    List<ExtractedEntityRecord> items,
  ) {
    final grouped = <String, List<ExtractedEntityRecord>>{};
    for (final e in items) {
      final bucket = switch (e.entityType) {
        'court' || 'judge' => 'Courts & Judges',
        'person' || 'organization' => 'People & Parties',
        'case_number' || 'case_citation' => 'Case Numbers & Citations',
        'statute' || 'section' => 'Statutes & Legal Provisions',
        'date' || 'deadline' => 'Dates & Deadlines',
        'monetary_amount' => 'Monetary Amounts',
        _ => 'Other Entities',
      };
      grouped.putIfAbsent(bucket, () => []).add(e);
    }
    return grouped;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final interp = analysis.interpretation;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Summary Card
        Card(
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
                    Text(
                      'Document Summary',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    StatusBadge(
                      label: analysis.cached ? 'Cached' : 'Fresh AI Run',
                      tone: analysis.cached
                          ? StatusTone.info
                          : StatusTone.success,
                    ),
                    if (analysis.modelName.isNotEmpty)
                      StatusBadge(
                        label: analysis.modelName,
                        tone: StatusTone.info,
                      ),
                  ],
                ),
                const Divider(height: 20),
                if (analysis.summary != null)
                  SelectableText(
                    analysis.summary!,
                    style: theme.textTheme.bodyMedium,
                  ),
                if (analysis.textTruncated &&
                    analysis.truncatedNote != null) ...[
                  const SizedBox(height: 10),
                  Text(
                    analysis.truncatedNote!,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        // Extracted Facts Card (explicitly separated from AI interpretation)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Icon(Icons.fact_check_outlined, color: scheme.primary),
                    Text(
                      'Extracted Facts (From Document Text)',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ),
                const Divider(height: 20),
                if (analysis.extractedFacts.isEmpty)
                  const Text('No explicit facts extracted.')
                else
                  ...analysis.extractedFacts.map(
                    (fact) => Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('•  '),
                          Expanded(child: SelectableText(fact)),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        // Obligations Card
        Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Icon(Icons.assignment_outlined, color: scheme.primary),
                    Text(
                      'Obligations & Deadlines (${analysis.obligations.length})',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ),
                const Divider(height: 20),
                if (analysis.obligations.isEmpty)
                  const Text('No explicit obligations identified.')
                else
                  ...analysis.obligations.map(
                    (ob) => Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          SelectableText(
                            ob.obligation,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          if (ob.party != null || ob.dueOrDate != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 2),
                              child: Text(
                                [
                                  if (ob.party != null && ob.party!.isNotEmpty)
                                    'Party: ${ob.party}',
                                  if (ob.dueOrDate != null &&
                                      ob.dueOrDate!.isNotEmpty)
                                    'Date/Due: ${ob.dueOrDate}',
                                ].join(' • '),
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: scheme.onSurfaceVariant,
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        if (entities.isNotEmpty) ...[
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Extracted Legal Entities (${entities.length})',
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const Divider(height: 20),
                  ..._groupEntities(entities).entries.map(
                    (entry) => Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            entry.key,
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: scheme.onSurfaceVariant,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: entry.value
                                .map(
                                  (ent) => Chip(
                                    label: Text(
                                      '${DocumentConstants.formatLabel(ent.entityType)}: ${ent.entityValue}',
                                    ),
                                  ),
                                )
                                .toList(growable: false),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
        if (interp != null) ...[
          const SizedBox(height: 16),
          Card(
            color: scheme.surfaceContainerHighest,
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Icon(Icons.psychology_outlined, color: scheme.secondary),
                      Text(
                        'AI-Generated Interpretation',
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                  const Divider(height: 20),
                  if (interp.overview.isNotEmpty)
                    SelectableText(interp.overview),
                  if (interp.keyIssues.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    Text(
                      'Key Issues',
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 4),
                    ...interp.keyIssues.map((item) => Text('•  $item')),
                  ],
                  if (interp.risksOrGaps.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    Text(
                      'Risks or Gaps Noted',
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 4),
                    ...interp.risksOrGaps.map((item) => Text('•  $item')),
                  ],
                  const SizedBox(height: 12),
                  Text(
                    interp.disclaimer,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _MetaRow extends StatelessWidget {
  const _MetaRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          SizedBox(
            width: 112,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
          Expanded(child: SelectableText(value)),
        ],
      ),
    );
  }
}
