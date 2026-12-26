import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/agent_repository.dart';
import '../../data/models/agent_models.dart';

final agentRepositoryProvider = Provider<AgentRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return AgentRepository(apiClient: apiClient);
});

final agentRunsProvider = FutureProvider.autoDispose<List<AgentRunRecord>>((
  ref,
) async {
  final isAuthenticated = ref.watch(isAuthenticatedProvider);
  if (!isAuthenticated) return const <AgentRunRecord>[];
  return ref.watch(agentRepositoryProvider).listRuns();
});

final documentAgentRunsProvider = FutureProvider.autoDispose
    .family<List<AgentRunRecord>, String>((ref, documentId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <AgentRunRecord>[];
      return ref
          .watch(agentRepositoryProvider)
          .listRuns(documentId: documentId);
    });
