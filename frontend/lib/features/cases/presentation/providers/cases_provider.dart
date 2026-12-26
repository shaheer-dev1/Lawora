import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/case_repository.dart';
import '../../data/models/case_models.dart';

final caseRepositoryProvider = Provider<CaseRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return CaseRepository(apiClient: apiClient);
});

class CaseFilterNotifier extends Notifier<CaseListFilter> {
  @override
  CaseListFilter build() => const CaseListFilter();

  void setSearch(String search) {
    state = state.copyWith(search: search);
  }

  void setStatus(String? status) {
    state = status == null
        ? state.copyWith(clearStatus: true)
        : state.copyWith(status: status);
  }

  void setPriority(String? priority) {
    state = priority == null
        ? state.copyWith(clearPriority: true)
        : state.copyWith(priority: priority);
  }

  void reset() {
    state = const CaseListFilter();
  }
}

final caseFilterProvider =
    NotifierProvider<CaseFilterNotifier, CaseListFilter>(
      CaseFilterNotifier.new,
    );

class CasesListNotifier extends AsyncNotifier<List<CaseSummary>> {
  @override
  Future<List<CaseSummary>> build() async {
    final isAuthenticated = ref.watch(isAuthenticatedProvider);
    if (!isAuthenticated) return const <CaseSummary>[];
    final filter = ref.watch(caseFilterProvider);
    final repo = ref.watch(caseRepositoryProvider);
    return repo.listCases(filter: filter);
  }

  Future<void> refresh() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(() async {
      final filter = ref.read(caseFilterProvider);
      return ref.read(caseRepositoryProvider).listCases(filter: filter);
    });
  }
}

final casesListProvider =
    AsyncNotifierProvider<CasesListNotifier, List<CaseSummary>>(
      CasesListNotifier.new,
    );

class ClientSearchNotifier extends Notifier<String> {
  @override
  String build() => '';

  void setSearch(String value) => state = value;
}

final clientSearchProvider =
    NotifierProvider<ClientSearchNotifier, String>(ClientSearchNotifier.new);

class IncludeArchivedClientsNotifier extends Notifier<bool> {
  @override
  bool build() => false;

  void setValue(bool value) => state = value;
}

final includeArchivedClientsProvider =
    NotifierProvider<IncludeArchivedClientsNotifier, bool>(
      IncludeArchivedClientsNotifier.new,
    );

class ClientsListNotifier extends AsyncNotifier<List<ClientRecord>> {
  @override
  Future<List<ClientRecord>> build() async {
    final isAuthenticated = ref.watch(isAuthenticatedProvider);
    if (!isAuthenticated) return const <ClientRecord>[];
    final search = ref.watch(clientSearchProvider);
    final includeArchived = ref.watch(includeArchivedClientsProvider);
    final repo = ref.watch(caseRepositoryProvider);
    return repo.listClients(
      search: search,
      includeArchived: includeArchived,
    );
  }

  Future<void> refresh() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(() async {
      final search = ref.read(clientSearchProvider);
      final includeArchived = ref.read(includeArchivedClientsProvider);
      return ref
          .read(caseRepositoryProvider)
          .listClients(search: search, includeArchived: includeArchived);
    });
  }
}

final clientsListProvider =
    AsyncNotifierProvider<ClientsListNotifier, List<ClientRecord>>(
      ClientsListNotifier.new,
    );

final caseDetailProvider = FutureProvider.autoDispose
    .family<CaseDetail, String>((ref, caseId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) {
        throw StateError('Authentication required.');
      }
      return ref.watch(caseRepositoryProvider).getCaseDetail(caseId);
    });
