import 'dart:convert';

import 'package:case_diary_ai/features/cases/data/models/case_models.dart';
import 'package:case_diary_ai/features/cases/presentation/providers/cases_provider.dart';
import 'package:case_diary_ai/features/reports/data/models/report_models.dart';
import 'package:case_diary_ai/features/reports/presentation/providers/reports_provider.dart';
import 'package:case_diary_ai/features/reports/presentation/reports_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeCasesListNotifier extends CasesListNotifier {
  _FakeCasesListNotifier(this._items);
  final List<CaseSummary> _items;

  @override
  Future<List<CaseSummary>> build() async => _items;
}

void main() {
  // Valid 1x1 transparent PNG encoded as base64.
  const tinyPngBase64 =
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';

  test('ReportPreviewResult and GeneratedReportItem parse API responses', () {
    final preview = ReportPreviewResult.fromJson({
      'title': 'Complete Case Dossier — Khan v. State',
      'report_type': 'case_summary',
      'case_id': 'c-1',
      'case_title': 'Khan v. State',
      'filename': 'Complete_Case_Dossier.pdf',
      'page_count': 2,
      'file_size_bytes': 18400,
      'summary_metrics': {
        'hearings_count': 3,
        'tasks_total': 4,
        'tasks_done': 2,
        'tasks_overdue': 1,
        'documents_count': 2,
        'analyses_count': 1,
        'events_count': 5,
      },
      'sections_included': ['Case Overview & Status', 'Hearing History & Schedule'],
      'preview_pages': [
        {
          'page_number': 1,
          'width': 595,
          'height': 842,
          'image_base64': tinyPngBase64,
        },
      ],
    });

    expect(preview.pageCount, 2);
    expect(preview.metrics.hearingsCount, 3);
    expect(preview.metrics.tasksDone, 2);
    expect(preview.pages, hasLength(1));
    expect(preview.pages.first.imageBytes, equals(base64Decode(tinyPngBase64)));

    final saved = GeneratedReportItem.fromJson({
      'id': 'rep-1',
      'firm_id': 'firm-1',
      'case_id': 'c-1',
      'case_title': 'Khan v. State',
      'case_number': 'WP-2026-11',
      'generated_by': 'u-1',
      'generated_by_name': 'Adv. Bilal',
      'report_type': 'case_summary',
      'title': 'Complete Case Dossier — Khan v. State',
      'file_size_bytes': 18400,
      'visibility': 'firm',
      'created_at': '2026-12-20T15:00:00Z',
    });

    expect(saved.reportTypeLabel, 'Case Summary Dossier');
    expect(saved.caseNumber, 'WP-2026-11');
  });

  testWidgets('ReportsScreen renders case selector, generator controls, and saved reports tab', (
    tester,
  ) async {
    final sampleCase = CaseSummary.fromJson({
      'id': 'case-1',
      'firm_id': 'firm-1',
      'owner_user_id': 'user-1',
      'title': 'Khan v. State',
      'case_number': 'WP-101',
      'case_type': 'constitutional',
      'status': 'open',
      'priority': 'high',
      'visibility': 'firm',
      'created_at': '2026-12-20T10:00:00Z',
      'updated_at': '2026-12-20T10:00:00Z',
    });

    final sampleReport = GeneratedReportItem.fromJson({
      'id': 'rep-1',
      'firm_id': 'firm-1',
      'case_id': 'case-1',
      'case_title': 'Khan v. State',
      'case_number': 'WP-101',
      'generated_by': 'user-1',
      'generated_by_name': 'Adv. Tariq',
      'report_type': 'case_summary',
      'title': 'Case Summary — Khan v. State',
      'file_size_bytes': 24576,
      'visibility': 'firm',
      'created_at': '2026-12-20T15:00:00Z',
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          casesListProvider.overrideWith(
            () => _FakeCasesListNotifier([sampleCase]),
          ),
          reportsListProvider.overrideWith((ref) async => [sampleReport]),
        ],
        child: const MaterialApp(
          home: ReportsScreen(initialCaseId: 'case-1'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Reports & PDF Export'), findsOneWidget);
    expect(find.text('Configure Case Report'), findsOneWidget);
    expect(find.text('Preview PDF'), findsOneWidget);
    expect(find.text('Generate & Save PDF'), findsOneWidget);

    await tester.tap(find.text('Saved Reports'));
    await tester.pumpAndSettle();
    expect(find.text('Case Summary — Khan v. State'), findsOneWidget);
    expect(find.text('Case Summary Dossier'), findsOneWidget);
    expect(find.text('Preview'), findsOneWidget);
    expect(find.text('Download PDF'), findsOneWidget);
  });
}
