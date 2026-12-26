import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/document_repository.dart';
import '../../data/models/document_models.dart';

final documentRepositoryProvider = Provider<DocumentRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return DocumentRepository(apiClient: apiClient);
});

final caseDocumentsProvider = FutureProvider.autoDispose
    .family<List<DocumentSummary>, String>((ref, caseId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <DocumentSummary>[];
      return ref.watch(documentRepositoryProvider).listCaseDocuments(caseId);
    });

final documentDetailProvider = FutureProvider.autoDispose
    .family<DocumentDetail, String>((ref, documentId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) {
        throw StateError('Authentication required.');
      }
      return ref.watch(documentRepositoryProvider).getDocumentDetail(documentId);
    });
