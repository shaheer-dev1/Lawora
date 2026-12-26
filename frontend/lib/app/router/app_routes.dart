/// Centralized route paths for GoRouter navigation.
abstract final class AppRoutes {
  static const String home = '/';
  static const String login = '/login';
  static const String signup = '/signup';
  static const String cases = '/cases';
  static const String createCase = '/cases/new';
  static const String caseDetail = '/cases/:caseId';
  static const String clients = '/clients';
  static const String documentDetail = '/documents/:documentId';
  static const String calendar = '/calendar';
  static const String hearings = '/hearings';
  static const String hearingDetail = '/hearings/:hearingId';
  static const String tasks = '/tasks';
  static const String reminders = '/reminders';
  static const String aiAssistant = '/ai-assistant';
  static const String legalResearch = '/legal-research';
  static const String reports = '/reports';

  static String reportsForCase(String caseId) => '/reports?caseId=$caseId';

  static String caseDetailPath(String caseId) => '/cases/$caseId';

  static String documentDetailPath(String documentId) =>
      '/documents/$documentId';

  static String hearingDetailPath(String hearingId) => '/hearings/$hearingId';
}
