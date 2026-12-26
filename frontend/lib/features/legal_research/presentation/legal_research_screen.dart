import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../agents/data/models/agent_models.dart';
import '../data/models/legal_research_models.dart';
import 'providers/legal_research_provider.dart';

/// Phase 7 Legal Research workspace: Semantic + FTS Hybrid RAG with verified
/// Pakistani statutory/judicial citations, PDF importer, and browsable library.
class LegalResearchScreen extends ConsumerStatefulWidget {
  const LegalResearchScreen({super.key});

  @override
  ConsumerState<LegalResearchScreen> createState() =>
      _LegalResearchScreenState();
}

class _LegalResearchScreenState extends ConsumerState<LegalResearchScreen> {
  final _askCtrl = TextEditingController();
  bool _asking = false;
  bool _importingPdf = false;
  String? _askError;
  String? _ragSourceType;
  LegalRagResult? _latestResult;

  static const List<(String, String)> _quickQueries = [
    (
      'Contract breach',
      'Pakistan mein contract breach ke related relevant legal provisions kya hain?',
    ),
    (
      'Cheque bounce (489-F)',
      'Agar kisi ka cheque bounce ho jaye ya wapas na mile to kya qanooni karwai aur saza hai?',
    ),
    (
      'Second FIR (PLD 2018 SC 595)',
      'Can police register a second FIR for the same criminal incident?',
    ),
    (
      'Bail rules (S. 497)',
      'What are the Supreme Court principles for grant of bail in non-bailable offences?',
    ),
    (
      'Fraud decree S. 12(2)',
      'Can someone challenge a civil court judgment obtained through fraud?',
    ),
    (
      'Writ Article 199',
      'Explain High Court writ jurisdiction under Article 199 of the Constitution.',
    ),
  ];

  static const List<(String?, String)> _sourceTypeFilters = [
    (null, 'All'),
    ('statute', 'Statutes'),
    ('case_law', 'Judgments'),
    ('constitution', 'Constitution'),
    ('regulation', 'Rules & Regs'),
    ('practice_note', 'Firm Notes'),
  ];

  @override
  void dispose() {
    _askCtrl.dispose();
    super.dispose();
  }

  Future<void> _askRag([String? overrideText]) async {
    final text = (overrideText ?? _askCtrl.text).trim();
    if (text.length < 2 || _asking) return;
    setState(() {
      _asking = true;
      _askError = null;
    });
    try {
      final result = await ref
          .read(legalResearchRepositoryProvider)
          .ragQuery(query: text, sourceType: _ragSourceType);
      if (!mounted) return;
      if (overrideText == null) _askCtrl.clear();
      setState(() => _latestResult = result);
      ref.invalidate(legalRagSessionsProvider);
    } on ApiException catch (err) {
      if (mounted) setState(() => _askError = err.message);
    } catch (err) {
      if (mounted) setState(() => _askError = err.toString());
    } finally {
      if (mounted) setState(() => _asking = false);
    }
  }

  Future<void> _openDocumentDetail(String documentId) async {
    final deleted = await showDialog<bool>(
      context: context,
      builder: (_) => _LegalDocDetailDialog(documentId: documentId),
    );
    if (deleted == true) {
      ref.invalidate(legalDocumentsProvider);
    }
  }

  Future<void> _openSessionDetail(String sessionId) async {
    showDialog<void>(
      context: context,
      builder: (_) => _SessionDetailDialog(sessionId: sessionId),
    );
  }

  Future<void> _showAddReferenceDialog() async {
    final saved = await showDialog<bool>(
      context: context,
      builder: (_) => const _AddFirmReferenceDialog(),
    );
    if (saved == true) {
      ref.invalidate(legalDocumentsProvider);
    }
  }

  Future<void> _showImportPdfFlow() async {
    final meta = await showDialog<_ImportPdfMetadata>(
      context: context,
      builder: (_) => const _ImportPdfMetadataDialog(),
    );
    if (meta == null || !mounted) return;

    final file = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const ['pdf'],
    );
    if (file == null || !mounted) return;

    final bytes = await file.readAsBytes();
    if (bytes.isEmpty) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Selected PDF file is empty.')),
        );
      }
      return;
    }

    setState(() => _importingPdf = true);
    try {
      final created = await ref
          .read(legalResearchRepositoryProvider)
          .importFirmPdf(
            bytes: bytes,
            filename: file.name,
            sourceTitle: meta.sourceTitle,
            title: meta.title,
            sourceType: meta.sourceType,
            authorityLevel: meta.authorityLevel,
            citationString: meta.citationString,
            courtName: meta.courtName,
          );
      ref.invalidate(legalDocumentsProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              'Imported "${created.summary.title}" (${created.summary.chunkCount} chunks indexed).',
            ),
          ),
        );
      }
    } on ApiException catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(err.message)),
        );
      }
    } finally {
      if (mounted) setState(() => _importingPdf = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final runsAsync = ref.watch(legalResearchRunsProvider);
    final sessionsAsync = ref.watch(legalRagSessionsProvider);
    final docsAsync = ref.watch(legalDocumentsProvider);
    final selectedLibType = ref.watch(legalSourceTypeFilterProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const LaworaAppBarTitle(title: 'Legal Research'),
          bottom: const TabBar(
            tabs: [
              Tab(icon: Icon(Icons.manage_search), text: 'Research Agent'),
              Tab(icon: Icon(Icons.menu_book_outlined), text: 'Legal Library'),
            ],
          ),
        ),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 880),
              child: TabBarView(
                children: [
                  // ---------------------------------------------------------
                  // Tab 1: Semantic + Hybrid RAG Research Agent
                  // ---------------------------------------------------------
                  Column(
                    children: [
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Container(
                              padding: const EdgeInsets.all(10),
                              decoration: BoxDecoration(
                                color: scheme.surfaceContainerHighest,
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: Text(
                                'Semantic + Full-Text Hybrid RAG across Pakistani Acts, Rules, Constitution, Landmark Judgments & your Firm PDFs. Ask in English or Roman Urdu — zero fabricated citations.',
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: scheme.onSurfaceVariant,
                                ),
                              ),
                            ),
                            const SizedBox(height: 8),
                            SingleChildScrollView(
                              scrollDirection: Axis.horizontal,
                              child: Row(
                                children: _sourceTypeFilters
                                    .map(
                                      (entry) => Padding(
                                        padding: const EdgeInsets.only(right: 6),
                                        child: FilterChip(
                                          label: Text(entry.$2),
                                          selected: _ragSourceType == entry.$1,
                                          onSelected: (_) => setState(
                                            () => _ragSourceType = entry.$1,
                                          ),
                                        ),
                                      ),
                                    )
                                    .toList(growable: false),
                              ),
                            ),
                            const SizedBox(height: 6),
                            Wrap(
                              spacing: 6,
                              runSpacing: 6,
                              children: _quickQueries
                                  .map(
                                    (q) => ActionChip(
                                      label: Text(q.$1),
                                      onPressed: _asking
                                          ? null
                                          : () => _askRag(q.$2),
                                    ),
                                  )
                                  .toList(growable: false),
                            ),
                          ],
                        ),
                      ),
                      if (_askError != null)
                        Container(
                          width: double.infinity,
                          margin: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 4,
                          ),
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: scheme.errorContainer,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(
                            _askError!,
                            style: TextStyle(color: scheme.onErrorContainer),
                          ),
                        ),
                      Expanded(
                        child: ListView(
                          padding: const EdgeInsets.all(16),
                          children: [
                            if (_latestResult != null) ...[
                              _RagAnswerCard(
                                result: _latestResult!,
                                onOpenDocument: _openDocumentDetail,
                              ),
                              const SizedBox(height: 16),
                            ],
                            ...sessionsAsync.when(
                              loading: () => const [
                                Padding(
                                  padding: EdgeInsets.symmetric(vertical: 16),
                                  child: Center(
                                    child: CircularProgressIndicator(),
                                  ),
                                ),
                              ],
                              error: (_, _) => const [],
                              data: (sessions) {
                                if (sessions.isEmpty) return const [];
                                return [
                                  Text(
                                    'Recent Research Sessions',
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  const SizedBox(height: 8),
                                  ...sessions.map(
                                    (s) => Card(
                                      margin: const EdgeInsets.only(bottom: 10),
                                      child: ListTile(
                                        leading: Icon(
                                          s.citationCount > 0
                                              ? Icons.verified_outlined
                                              : Icons.help_outline,
                                          color: s.citationCount > 0
                                              ? scheme.primary
                                              : scheme.outline,
                                        ),
                                        title: Text(
                                          s.queryText,
                                          maxLines: 2,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                            fontWeight: FontWeight.w600,
                                          ),
                                        ),
                                        subtitle: Padding(
                                          padding: const EdgeInsets.only(top: 4),
                                          child: Text(
                                            s.synthesizedAnswer ?? '',
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                        ),
                                        trailing: StatusBadge(
                                          label: '${s.citationCount} citations',
                                          tone: s.citationCount > 0
                                              ? StatusTone.success
                                              : StatusTone.warning,
                                        ),
                                        onTap: () => _openSessionDetail(s.id),
                                      ),
                                    ),
                                  ),
                                  const SizedBox(height: 12),
                                ];
                              },
                            ),
                            ...runsAsync.when(
                              loading: () => const [],
                              error: (e, _) => [
                                Text(
                                  e is ApiException ? e.message : e.toString(),
                                ),
                              ],
                              data: (runs) {
                                if (runs.isEmpty && _latestResult == null) {
                                  return [
                                    Padding(
                                      padding: const EdgeInsets.all(24),
                                      child: Text(
                                        'Ask a legal question in natural English or Roman Urdu (e.g. "Can police register a second FIR for the same occurrence?" or "Agar kisi ka cheque bounce ho jaye to kya saza hai?").',
                                        textAlign: TextAlign.center,
                                        style: theme.textTheme.bodyMedium
                                            ?.copyWith(
                                              color: scheme.onSurfaceVariant,
                                            ),
                                      ),
                                    ),
                                  ];
                                }
                                if (runs.isEmpty) return const [];
                                return [
                                  Text(
                                    'Assistant Research Runs',
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  const SizedBox(height: 8),
                                  ...runs.map(
                                    (run) => _ResearchResultCard(
                                      run: run,
                                      onOpenReference: _openDocumentDetail,
                                    ),
                                  ),
                                ];
                              },
                            ),
                          ],
                        ),
                      ),
                      if (_asking) const LinearProgressIndicator(),
                      Padding(
                        padding: const EdgeInsets.all(12),
                        child: Row(
                          children: [
                            Expanded(
                              child: TextField(
                                controller: _askCtrl,
                                minLines: 1,
                                maxLines: 3,
                                textInputAction: TextInputAction.send,
                                onSubmitted: (_) => _askRag(),
                                decoration: const InputDecoration(
                                  hintText:
                                      'Ask legal question (English or Roman Urdu)...',
                                  border: OutlineInputBorder(),
                                  isDense: true,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            FilledButton.icon(
                              onPressed: _asking ? null : () => _askRag(),
                              icon: const Icon(Icons.search, size: 18),
                              label: const Text('Research'),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  // ---------------------------------------------------------
                  // Tab 2: Browse Legal Library + Import PDF / Add Firm Note
                  // ---------------------------------------------------------
                  Column(
                    children: [
                      if (_importingPdf) const LinearProgressIndicator(),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              children: [
                                Expanded(
                                  child: TextField(
                                    decoration: const InputDecoration(
                                      prefixIcon: Icon(Icons.search),
                                      hintText:
                                          'Search Acts, rules, PLD judgments...',
                                      border: OutlineInputBorder(),
                                      isDense: true,
                                    ),
                                    onChanged: (v) => ref
                                        .read(legalSearchQueryProvider.notifier)
                                        .setQuery(v),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                FilledButton.icon(
                                  onPressed: _importingPdf
                                      ? null
                                      : _showImportPdfFlow,
                                  icon: const Icon(Icons.upload_file, size: 18),
                                  label: const Text('Import PDF'),
                                ),
                                const SizedBox(width: 6),
                                FilledButton.tonalIcon(
                                  onPressed: _showAddReferenceDialog,
                                  icon: const Icon(Icons.note_add_outlined, size: 18),
                                  label: const Text('Add Note'),
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            SingleChildScrollView(
                              scrollDirection: Axis.horizontal,
                              child: Row(
                                children: _sourceTypeFilters
                                    .map(
                                      (entry) => Padding(
                                        padding: const EdgeInsets.only(right: 6),
                                        child: FilterChip(
                                          label: Text(entry.$2),
                                          selected: selectedLibType == entry.$1,
                                          onSelected: (_) => ref
                                              .read(
                                                legalSourceTypeFilterProvider
                                                    .notifier,
                                              )
                                              .setSourceType(entry.$1),
                                        ),
                                      ),
                                    )
                                    .toList(growable: false),
                              ),
                            ),
                          ],
                        ),
                      ),
                      Expanded(
                        child: docsAsync.when(
                          loading: () =>
                              const Center(child: CircularProgressIndicator()),
                          error: (e, _) => Center(
                            child: Text(
                              e is ApiException ? e.message : e.toString(),
                            ),
                          ),
                          data: (docs) {
                            if (docs.isEmpty) {
                              return Center(
                                child: Text(
                                  'No legal references match your search.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                              );
                            }
                            return ListView.builder(
                              padding: const EdgeInsets.all(16),
                              itemCount: docs.length,
                              itemBuilder: (context, idx) {
                                final d = docs[idx];
                                return Card(
                                  margin: const EdgeInsets.only(bottom: 10),
                                  child: ListTile(
                                    leading: Icon(
                                      d.hasFile
                                          ? Icons.picture_as_pdf_outlined
                                          : d.isGlobal
                                          ? Icons.account_balance_outlined
                                          : Icons.bookmark_outline,
                                      color: scheme.primary,
                                    ),
                                    title: Text(
                                      d.title,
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
                                          if (d.citationString != null)
                                            Text(d.citationString!),
                                          if (d.courtName != null)
                                            Text(
                                              d.courtName!,
                                              style: theme.textTheme.bodySmall,
                                            ),
                                          if (d.matchedSnippet != null)
                                            Padding(
                                              padding: const EdgeInsets.only(
                                                top: 4,
                                              ),
                                              child: Text(
                                                '${d.matchedSection ?? 'Match'}: ${d.matchedSnippet!}',
                                                maxLines: 2,
                                                overflow: TextOverflow.ellipsis,
                                                style: theme
                                                    .textTheme
                                                    .bodySmall
                                                    ?.copyWith(
                                                      color: scheme
                                                          .onSurfaceVariant,
                                                    ),
                                              ),
                                            ),
                                          const SizedBox(height: 6),
                                          Wrap(
                                            spacing: 6,
                                            runSpacing: 4,
                                            children: [
                                              StatusBadge(
                                                label: d.isGlobal
                                                    ? 'Global Corpus'
                                                    : 'Firm Reference',
                                                tone: d.isGlobal
                                                    ? StatusTone.info
                                                    : StatusTone.success,
                                              ),
                                              StatusBadge(
                                                label:
                                                    '${d.chunkCount} section(s)',
                                                tone: StatusTone.info,
                                              ),
                                              if (d.embeddedChunkCount > 0)
                                                const StatusBadge(
                                                  label: 'Vector Indexed',
                                                  tone: StatusTone.success,
                                                ),
                                            ],
                                          ),
                                        ],
                                      ),
                                    ),
                                    onTap: () => _openDocumentDetail(d.id),
                                  ),
                                );
                              },
                            );
                          },
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RagAnswerCard extends StatelessWidget {
  const _RagAnswerCard({
    required this.result,
    required this.onOpenDocument,
  });

  final LegalRagResult result;
  final void Function(String documentId) onOpenDocument;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      elevation: 1,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 6,
              alignment: WrapAlignment.spaceBetween,
              children: [
                StatusBadge(
                  label: result.grounded
                      ? 'Grounded Citations (${result.retrievalMode.toUpperCase()})'
                      : 'No Authentic Source Found',
                  tone: result.grounded ? StatusTone.success : StatusTone.warning,
                ),
                if (result.modelName != null)
                  Text(
                    result.modelName!,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              result.query,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w600,
                color: scheme.primary,
              ),
            ),
            const SizedBox(height: 8),
            SelectableText(result.answer),
            if (result.relevantSections.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text(
                'Relevant Sections & Citations',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: result.relevantSections
                    .map((s) => Chip(label: Text(s), visualDensity: VisualDensity.compact))
                    .toList(growable: false),
              ),
            ],
            if (result.keyPoints.isNotEmpty) ...[
              const SizedBox(height: 10),
              ...result.keyPoints.map(
                (pt) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text('•  $pt'),
                ),
              ),
            ],
            if (result.citations.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(
                'Verified Source Citations (${result.citations.length})',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              ...result.citations.map(
                (c) => Container(
                  width: double.infinity,
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: scheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: InkWell(
                    onTap: () => onOpenDocument(c.legalDocumentId),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                c.citationText,
                                style: const TextStyle(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            StatusBadge(
                              label:
                                  '${(c.relevanceScore * 100).round()}% • ${c.retrievalMethod}',
                              tone: StatusTone.info,
                            ),
                          ],
                        ),
                        if (c.sectionRef != null)
                          Text(
                            c.sectionRef!,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: scheme.primary,
                            ),
                          ),
                        if (c.quotedExcerpt.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(
                            '"${c.quotedExcerpt}"',
                            maxLines: 3,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.bodySmall,
                          ),
                        ],
                        if (c.relevanceReason != null) ...[
                          const SizedBox(height: 4),
                          Text(
                            c.relevanceReason!,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ],
            if (result.warnings.isNotEmpty) ...[
              const SizedBox(height: 6),
              ...result.warnings.map(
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
              result.disclaimer,
              style: theme.textTheme.labelSmall?.copyWith(
                fontStyle: FontStyle.italic,
                color: scheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ResearchResultCard extends StatelessWidget {
  const _ResearchResultCard({
    required this.run,
    required this.onOpenReference,
  });

  final AgentRunRecord run;
  final void Function(String legalDocId) onOpenReference;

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
            Text(
              run.userMessage,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w600,
                color: scheme.primary,
              ),
            ),
            const SizedBox(height: 8),
            SelectableText(out.answer),
            if (out.keyPoints.isNotEmpty) ...[
              const SizedBox(height: 8),
              ...out.keyPoints.map(
                (pt) => Padding(
                  padding: const EdgeInsets.only(bottom: 3),
                  child: Text('•  $pt'),
                ),
              ),
            ],
            if (out.references.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text(
                'Verified Source References',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: out.references
                    .map(
                      (r) => ActionChip(
                        avatar: const Icon(Icons.menu_book_outlined, size: 16),
                        label: Text(
                          r.subtitle != null
                              ? '${r.title} (${r.subtitle})'
                              : r.title,
                          overflow: TextOverflow.ellipsis,
                        ),
                        onPressed: r.kind == 'legal_source'
                            ? () => onOpenReference(r.id)
                            : null,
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
          ],
        ),
      ),
    );
  }
}

class _SessionDetailDialog extends ConsumerWidget {
  const _SessionDetailDialog({required this.sessionId});

  final String sessionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final future = ref
        .read(legalResearchRepositoryProvider)
        .getSessionDetail(sessionId);
    return AlertDialog(
      title: const Text('Saved Research Session'),
      content: SizedBox(
        width: 580,
        child: FutureBuilder<LegalResearchSessionDetail>(
          future: future,
          builder: (context, snap) {
            if (snap.connectionState == ConnectionState.waiting) {
              return const SizedBox(
                height: 120,
                child: Center(child: CircularProgressIndicator()),
              );
            }
            if (snap.hasError || !snap.hasData) {
              return Text('Unable to load session: ${snap.error}');
            }
            final detail = snap.data!;
            return SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    detail.summary.queryText,
                    style: Theme.of(context).textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 10),
                  if (detail.summary.synthesizedAnswer != null)
                    SelectableText(detail.summary.synthesizedAnswer!),
                  if (detail.citations.isNotEmpty) ...[
                    const Divider(height: 20),
                    Text(
                      'Persisted Citations (${detail.citations.length})',
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                    const SizedBox(height: 6),
                    ...detail.citations.map(
                      (c) => Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(
                          '• ${c.citationText}${c.sectionRef != null ? ' — ${c.sectionRef}' : ''}',
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            );
          },
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Close'),
        ),
      ],
    );
  }
}

class _LegalDocDetailDialog extends ConsumerStatefulWidget {
  const _LegalDocDetailDialog({required this.documentId});

  final String documentId;

  @override
  ConsumerState<_LegalDocDetailDialog> createState() =>
      _LegalDocDetailDialogState();
}

class _LegalDocDetailDialogState extends ConsumerState<_LegalDocDetailDialog> {
  late final Future<LegalDocumentDetail> _future;
  bool _busy = false;
  String? _err;

  @override
  void initState() {
    super.initState();
    _future = ref
        .read(legalResearchRepositoryProvider)
        .getDocumentDetail(widget.documentId);
  }

  Future<void> _downloadPdf() async {
    setState(() {
      _busy = true;
      _err = null;
    });
    try {
      final info = await ref
          .read(legalResearchRepositoryProvider)
          .getDownloadUrl(widget.documentId);
      final ok = await launchUrl(
        Uri.parse(info.signedUrl),
        mode: LaunchMode.externalApplication,
      );
      if (!ok && mounted) {
        setState(() => _err = 'Could not launch PDF link on this device.');
      }
    } on ApiException catch (err) {
      if (mounted) setState(() => _err = err.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteFirmDoc() async {
    setState(() {
      _busy = true;
      _err = null;
    });
    try {
      await ref
          .read(legalResearchRepositoryProvider)
          .deleteFirmDocument(widget.documentId);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (err) {
      if (mounted) setState(() => _err = err.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Legal Reference Details'),
      content: SizedBox(
        width: 560,
        child: FutureBuilder<LegalDocumentDetail>(
          future: _future,
          builder: (context, snap) {
            if (snap.connectionState == ConnectionState.waiting) {
              return const SizedBox(
                height: 120,
                child: Center(child: CircularProgressIndicator()),
              );
            }
            if (snap.hasError || !snap.hasData) {
              return Text('Unable to load reference: ${snap.error}');
            }
            final detail = snap.data!;
            return SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    detail.summary.title,
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  if (detail.summary.citationString != null)
                    Text(detail.summary.citationString!),
                  if (detail.summary.courtName != null)
                    Text(detail.summary.courtName!),
                  if (_err != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Text(
                        _err!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  if (detail.summary.hasFile || !detail.summary.isGlobal) ...[
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 8,
                      children: [
                        if (detail.summary.hasFile)
                          FilledButton.tonalIcon(
                            onPressed: _busy ? null : _downloadPdf,
                            icon: const Icon(Icons.download, size: 18),
                            label: const Text('View / Download PDF'),
                          ),
                        if (!detail.summary.isGlobal)
                          OutlinedButton.icon(
                            onPressed: _busy ? null : _deleteFirmDoc,
                            icon: const Icon(Icons.delete_outline, size: 18),
                            label: const Text('Delete'),
                          ),
                      ],
                    ),
                  ],
                  if (detail.summary.note != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      detail.summary.note!,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                        fontStyle: FontStyle.italic,
                      ),
                    ),
                  ],
                  const Divider(height: 20),
                  ...detail.chunks.map(
                    (c) => Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            [
                              if (c.sectionRef != null) c.sectionRef!,
                              if (c.heading != null) c.heading!,
                            ].join(' — '),
                            style: const TextStyle(fontWeight: FontWeight.w600),
                          ),
                          const SizedBox(height: 4),
                          SelectableText(c.content),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, false),
          child: const Text('Close'),
        ),
      ],
    );
  }
}

class _ImportPdfMetadata {
  const _ImportPdfMetadata({
    required this.sourceTitle,
    required this.title,
    required this.sourceType,
    required this.authorityLevel,
    this.citationString,
    this.courtName,
  });

  final String sourceTitle;
  final String title;
  final String sourceType;
  final String authorityLevel;
  final String? citationString;
  final String? courtName;
}

class _ImportPdfMetadataDialog extends StatefulWidget {
  const _ImportPdfMetadataDialog();

  @override
  State<_ImportPdfMetadataDialog> createState() =>
      _ImportPdfMetadataDialogState();
}

class _ImportPdfMetadataDialogState extends State<_ImportPdfMetadataDialog> {
  final _formKey = GlobalKey<FormState>();
  final _sourceCtrl = TextEditingController();
  final _titleCtrl = TextEditingController();
  final _citationCtrl = TextEditingController();
  final _courtCtrl = TextEditingController();
  String _sourceType = 'case_law';

  @override
  void dispose() {
    _sourceCtrl.dispose();
    _titleCtrl.dispose();
    _citationCtrl.dispose();
    _courtCtrl.dispose();
    super.dispose();
  }

  String _authorityFor(String type) => switch (type) {
    'constitution' => 'constitutional',
    'statute' || 'regulation' => 'statutory',
    'case_law' => 'appellate',
    _ => 'internal',
  };

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Import Legal PDF'),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
          child: Form(
            key: _formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  controller: _sourceCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Act / Court / Source Title *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().length < 2) ? 'Required.' : null,
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _sourceType,
                  decoration: const InputDecoration(
                    labelText: 'Category',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'case_law',
                      child: Text('Judgment / Case Law'),
                    ),
                    DropdownMenuItem(value: 'statute', child: Text('Act / Statute')),
                    DropdownMenuItem(
                      value: 'regulation',
                      child: Text('Rules / Regulation'),
                    ),
                    DropdownMenuItem(
                      value: 'practice_note',
                      child: Text('Practice Note'),
                    ),
                  ],
                  onChanged: (v) {
                    if (v != null) setState(() => _sourceType = v);
                  },
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Document Title *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().length < 2) ? 'Required.' : null,
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _citationCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Citation (e.g. PLD 2024 SC 10) (Optional)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _courtCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Court Name (Optional)',
                    border: OutlineInputBorder(),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton.icon(
          onPressed: () {
            if (!_formKey.currentState!.validate()) return;
            Navigator.pop(
              context,
              _ImportPdfMetadata(
                sourceTitle: _sourceCtrl.text.trim(),
                title: _titleCtrl.text.trim(),
                sourceType: _sourceType,
                authorityLevel: _authorityFor(_sourceType),
                citationString: _citationCtrl.text.trim().isEmpty
                    ? null
                    : _citationCtrl.text.trim(),
                courtName: _courtCtrl.text.trim().isEmpty
                    ? null
                    : _courtCtrl.text.trim(),
              ),
            );
          },
          icon: const Icon(Icons.picture_as_pdf_outlined, size: 18),
          label: const Text('Choose PDF & Upload'),
        ),
      ],
    );
  }
}

class _AddFirmReferenceDialog extends ConsumerStatefulWidget {
  const _AddFirmReferenceDialog();

  @override
  ConsumerState<_AddFirmReferenceDialog> createState() =>
      _AddFirmReferenceDialogState();
}

class _AddFirmReferenceDialogState
    extends ConsumerState<_AddFirmReferenceDialog> {
  final _formKey = GlobalKey<FormState>();
  final _sourceCtrl = TextEditingController();
  final _titleCtrl = TextEditingController();
  final _citationCtrl = TextEditingController();
  final _sectionCtrl = TextEditingController();
  final _contentCtrl = TextEditingController();
  String _sourceType = 'practice_note';
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _sourceCtrl.dispose();
    _titleCtrl.dispose();
    _citationCtrl.dispose();
    _sectionCtrl.dispose();
    _contentCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(legalResearchRepositoryProvider).addFirmReference({
        'source_title': _sourceCtrl.text.trim(),
        'source_type': _sourceType,
        'title': _titleCtrl.text.trim(),
        'citation_string': _citationCtrl.text.trim().isEmpty
            ? null
            : _citationCtrl.text.trim(),
        'section_ref': _sectionCtrl.text.trim().isEmpty
            ? null
            : _sectionCtrl.text.trim(),
        'content': _contentCtrl.text.trim(),
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Add Firm Legal Reference'),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
          child: Form(
            key: _formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Text(
                      _error!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  ),
                TextFormField(
                  controller: _sourceCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Source / Book / Act Name *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().length < 2) ? 'Required.' : null,
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: _sourceType,
                  decoration: const InputDecoration(
                    labelText: 'Type',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'practice_note',
                      child: Text('Practice Note'),
                    ),
                    DropdownMenuItem(
                      value: 'case_law',
                      child: Text('Case Law / Precedent'),
                    ),
                    DropdownMenuItem(value: 'statute', child: Text('Statute')),
                    DropdownMenuItem(
                      value: 'regulation',
                      child: Text('Regulation'),
                    ),
                  ],
                  onChanged: (v) {
                    if (v != null) setState(() => _sourceType = v);
                  },
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Document Title *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().length < 2) ? 'Required.' : null,
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _citationCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Citation (Optional)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _sectionCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Section / Article (Optional)',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: _contentCtrl,
                  maxLines: 4,
                  decoration: const InputDecoration(
                    labelText: 'Reference Text *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) => (v == null || v.trim().length < 10)
                      ? 'Enter at least 10 characters.'
                      : null,
                ),
              ],
            ),
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context, false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Saving...' : 'Save'),
        ),
      ],
    );
  }
}
