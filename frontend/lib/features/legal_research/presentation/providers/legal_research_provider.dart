import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../agents/data/models/agent_models.dart';
import '../../../agents/presentation/providers/agents_provider.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/legal_research_repository.dart';
import '../../data/models/legal_research_models.dart';

final legalResearchRepositoryProvider = Provider<LegalResearchRepository>((
  ref,
) {
  final apiClient = ref.watch(apiClientProvider);
  return LegalResearchRepository(apiClient: apiClient);
});

class LegalSearchQueryNotifier extends Notifier<String> {
  @override
  String build() => '';

  void setQuery(String value) => state = value;
}

final legalSearchQueryProvider =
    NotifierProvider<LegalSearchQueryNotifier, String>(
      LegalSearchQueryNotifier.new,
    );

class LegalSourceTypeFilterNotifier extends Notifier<String?> {
  @override
  String? build() => null;

  void setSourceType(String? value) => state = value;
}

final legalSourceTypeFilterProvider =
    NotifierProvider<LegalSourceTypeFilterNotifier, String?>(
      LegalSourceTypeFilterNotifier.new,
    );

final legalDocumentsProvider =
    FutureProvider.autoDispose<List<LegalDocumentSummary>>((ref) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <LegalDocumentSummary>[];
      final q = ref.watch(legalSearchQueryProvider);
      final sourceType = ref.watch(legalSourceTypeFilterProvider);
      return ref
          .watch(legalResearchRepositoryProvider)
          .listDocuments(query: q, sourceType: sourceType);
    });

final legalRagSessionsProvider =
    FutureProvider.autoDispose<List<LegalResearchSessionSummary>>((ref) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <LegalResearchSessionSummary>[];
      return ref.watch(legalResearchRepositoryProvider).listSessions();
    });

final legalResearchRunsProvider =
    FutureProvider.autoDispose<List<AgentRunRecord>>((ref) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <AgentRunRecord>[];
      final all = await ref.watch(agentRepositoryProvider).listRuns();
      return all
          .where((r) => r.agentName == 'legal_research')
          .toList(growable: false);
    });
