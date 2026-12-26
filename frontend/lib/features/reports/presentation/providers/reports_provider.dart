import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/models/report_models.dart';
import '../../data/report_repository.dart';

final reportRepositoryProvider = Provider<ReportRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return ReportRepository(apiClient: apiClient);
});

final reportsListProvider =
    FutureProvider.autoDispose<List<GeneratedReportItem>>((ref) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <GeneratedReportItem>[];
      return ref.watch(reportRepositoryProvider).listReports();
    });

final caseReportsProvider = FutureProvider.autoDispose
    .family<List<GeneratedReportItem>, String>((ref, caseId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <GeneratedReportItem>[];
      return ref.watch(reportRepositoryProvider).listReports(caseId: caseId);
    });
