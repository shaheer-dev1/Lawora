import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../../app/router/app_routes.dart';
import '../../../../core/errors/api_exception.dart';
import '../../../../core/utils/date_time_utils.dart';
import '../../../../shared/widgets/status_badge.dart';
import '../../../cases/presentation/providers/cases_provider.dart';
import '../../data/models/document_models.dart';
import '../providers/documents_provider.dart';

/// Embedded Documents card shown inside [CaseDetailScreen].
class CaseDocumentsSection extends ConsumerStatefulWidget {
  const CaseDocumentsSection({
    required this.caseId,
    required this.defaultVisibility,
    super.key,
  });

  final String caseId;
  final String defaultVisibility;

  @override
  ConsumerState<CaseDocumentsSection> createState() =>
      _CaseDocumentsSectionState();
}

class _CaseDocumentsSectionState extends ConsumerState<CaseDocumentsSection> {
  bool _uploading = false;
  String? _uploadError;

  Future<void> _pickAndUpload() async {
    setState(() => _uploadError = null);

    final options = await showDialog<_UploadOptions>(
      context: context,
      builder: (_) => _UploadOptionsDialog(
        defaultVisibility: widget.defaultVisibility,
      ),
    );
    if (options == null || !mounted) return;

    final file = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const ['pdf'],
    );
    if (file == null || !mounted) return;

    final bytes = await file.readAsBytes();
    if (bytes.isEmpty) {
      setState(() {
        _uploadError = 'Could not read the selected PDF file bytes.';
      });
      return;
    }

    setState(() => _uploading = true);
    try {
      final created = await ref
          .read(documentRepositoryProvider)
          .uploadDocument(
            caseId: widget.caseId,
            bytes: bytes,
            filename: file.name,
            category: options.category,
            visibility: options.visibility,
          );
      ref.invalidate(caseDocumentsProvider(widget.caseId));
      ref.invalidate(caseDetailProvider(widget.caseId));
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Uploaded "${created.originalFilename}".')),
        );
      }
    } on ApiException catch (error) {
      if (mounted) setState(() => _uploadError = error.message);
    } catch (error) {
      if (mounted) setState(() => _uploadError = error.toString());
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _confirmDelete(DocumentSummary doc) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Document?'),
        content: Text(
          'Permanently delete "${doc.originalFilename}" from both this case and secure storage?',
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
      ref.invalidate(caseDocumentsProvider(widget.caseId));
      ref.invalidate(caseDetailProvider(widget.caseId));
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Document deleted.')));
      }
    } on ApiException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final docsAsync = ref.watch(caseDocumentsProvider(widget.caseId));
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
                  docsAsync.maybeWhen(
                    data: (items) => 'Documents (${items.length})',
                    orElse: () => 'Documents',
                  ),
                  style: theme.textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
                FilledButton.tonalIcon(
                  onPressed: _uploading ? null : _pickAndUpload,
                  icon: _uploading
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.upload_file_outlined, size: 18),
                  label: Text(_uploading ? 'Uploading...' : 'Upload PDF'),
                ),
              ],
            ),
            if (_uploadError != null) ...[
              const SizedBox(height: 10),
              Text(
                _uploadError!,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: scheme.error,
                ),
              ),
            ],
            const Divider(height: 20),
            docsAsync.when(
              loading: () => const Padding(
                padding: EdgeInsets.symmetric(vertical: 12),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (error, _) => Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    error is ApiException ? error.message : error.toString(),
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.error,
                    ),
                  ),
                  TextButton.icon(
                    onPressed: () =>
                        ref.invalidate(caseDocumentsProvider(widget.caseId)),
                    icon: const Icon(Icons.refresh, size: 18),
                    label: const Text('Retry'),
                  ),
                ],
              ),
              data: (docs) {
                if (docs.isEmpty) {
                  return Text(
                    'No documents uploaded yet. Upload a PDF to extract text and run AI analysis.',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  );
                }
                return Column(
                  children: docs
                      .map(
                        (doc) => ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: CircleAvatar(
                            child: Icon(
                              Icons.picture_as_pdf_outlined,
                              size: 18,
                              color: scheme.primary,
                            ),
                          ),
                          title: Text(
                            doc.originalFilename,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          subtitle: Padding(
                            padding: const EdgeInsets.only(top: 4),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  [
                                    DocumentConstants.formatLabel(
                                      doc.documentCategory,
                                    ),
                                    DocumentConstants.formatFileSize(
                                      doc.fileSizeBytes,
                                    ),
                                    if (doc.pageCount != null)
                                      '${doc.pageCount} pg',
                                    DateTimeUtils.formatShortTimestamp(
                                      doc.createdAt,
                                    ),
                                  ].join(' • '),
                                ),
                                const SizedBox(height: 6),
                                Wrap(
                                  spacing: 6,
                                  runSpacing: 4,
                                  children: [
                                    StatusBadge(
                                      label: DocumentConstants.formatLabel(
                                        doc.processingStatus,
                                      ),
                                      tone: _statusTone(doc.processingStatus),
                                    ),
                                    if (doc.latestAnalysisStatus == 'completed')
                                      const StatusBadge(
                                        label: 'Analyzed',
                                        tone: StatusTone.info,
                                        icon: Icons.auto_awesome_outlined,
                                      ),
                                    if (doc.visibility == 'private')
                                      const StatusBadge(
                                        label: 'Private',
                                        tone: StatusTone.warning,
                                        icon: Icons.lock_outline,
                                      ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                          trailing: IconButton(
                            tooltip: 'Delete document',
                            onPressed: () => _confirmDelete(doc),
                            icon: const Icon(Icons.delete_outline, size: 20),
                          ),
                          onTap: () => context.push(
                            AppRoutes.documentDetailPath(doc.id),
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

  static StatusTone _statusTone(String status) {
    return switch (status) {
      'ready' => StatusTone.success,
      'failed' => StatusTone.error,
      'analyzing' || 'ocr_processing' || 'extracting' => StatusTone.warning,
      _ => StatusTone.info,
    };
  }
}

class _UploadOptions {
  const _UploadOptions({required this.category, required this.visibility});

  final String category;
  final String visibility;
}

class _UploadOptionsDialog extends StatefulWidget {
  const _UploadOptionsDialog({required this.defaultVisibility});

  final String defaultVisibility;

  @override
  State<_UploadOptionsDialog> createState() => _UploadOptionsDialogState();
}

class _UploadOptionsDialogState extends State<_UploadOptionsDialog> {
  String _category = 'other';
  late String _visibility;

  @override
  void initState() {
    super.initState();
    _visibility = DocumentConstants.visibilities.contains(
          widget.defaultVisibility,
        )
        ? widget.defaultVisibility
        : 'firm';
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Upload PDF Document'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          DropdownButtonFormField<String>(
            initialValue: _category,
            decoration: const InputDecoration(
              labelText: 'Category',
              border: OutlineInputBorder(),
            ),
            items: DocumentConstants.categories
                .map(
                  (c) => DropdownMenuItem(
                    value: c,
                    child: Text(DocumentConstants.formatLabel(c)),
                  ),
                )
                .toList(growable: false),
            onChanged: (v) {
              if (v != null) setState(() => _category = v);
            },
          ),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            initialValue: _visibility,
            decoration: const InputDecoration(
              labelText: 'Visibility',
              border: OutlineInputBorder(),
            ),
            items: DocumentConstants.visibilities
                .map(
                  (v) => DropdownMenuItem(
                    value: v,
                    child: Text(DocumentConstants.formatLabel(v)),
                  ),
                )
                .toList(growable: false),
            onChanged: (v) {
              if (v != null) setState(() => _visibility = v);
            },
          ),
          const SizedBox(height: 8),
          Text(
            'Only PDF files up to 25 MB are accepted. Text is extracted securely on the backend.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
        FilledButton.icon(
          onPressed: () => Navigator.pop(
            context,
            _UploadOptions(category: _category, visibility: _visibility),
          ),
          icon: const Icon(Icons.folder_open_outlined, size: 18),
          label: const Text('Choose PDF'),
        ),
      ],
    );
  }
}
