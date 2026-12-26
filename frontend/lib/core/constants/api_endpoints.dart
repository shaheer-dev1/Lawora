/// Centralized backend API endpoint path builders.
abstract final class ApiEndpoints {
  static const String root = '/';

  static String health(String v1Prefix) => '$v1Prefix/health';

  static String databaseHealth(String v1Prefix) =>
      '$v1Prefix/health/database';

  static String authMe(String v1Prefix) => '$v1Prefix/auth/me';

  static String workspacesBootstrap(String v1Prefix) =>
      '$v1Prefix/workspaces/bootstrap';

  static String clients(String v1Prefix) => '$v1Prefix/clients';

  static String clientDetail(String v1Prefix, String clientId) =>
      '$v1Prefix/clients/$clientId';

  static String cases(String v1Prefix) => '$v1Prefix/cases';

  static String caseDetail(String v1Prefix, String caseId) =>
      '$v1Prefix/cases/$caseId';

  static String caseParties(String v1Prefix, String caseId) =>
      '$v1Prefix/cases/$caseId/parties';

  static String casePartyDetail(
    String v1Prefix,
    String caseId,
    String partyId,
  ) => '$v1Prefix/cases/$caseId/parties/$partyId';

  static String caseEvents(String v1Prefix, String caseId) =>
      '$v1Prefix/cases/$caseId/events';

  static String caseDocuments(String v1Prefix, String caseId) =>
      '$v1Prefix/cases/$caseId/documents';

  static String documentDetail(String v1Prefix, String documentId) =>
      '$v1Prefix/documents/$documentId';

  static String documentDownload(String v1Prefix, String documentId) =>
      '$v1Prefix/documents/$documentId/download';

  static String documentAnalyze(String v1Prefix, String documentId) =>
      '$v1Prefix/documents/$documentId/analyze';

  static String scheduleMembers(String v1Prefix) =>
      '$v1Prefix/schedule/members';

  static String scheduleCalendar(String v1Prefix) =>
      '$v1Prefix/schedule/calendar';

  static String hearings(String v1Prefix) => '$v1Prefix/hearings';

  static String hearingDetail(String v1Prefix, String hearingId) =>
      '$v1Prefix/hearings/$hearingId';

  static String tasks(String v1Prefix) => '$v1Prefix/tasks';

  static String taskDetail(String v1Prefix, String taskId) =>
      '$v1Prefix/tasks/$taskId';

  static String reminders(String v1Prefix) => '$v1Prefix/reminders';

  static String reminderDetail(String v1Prefix, String reminderId) =>
      '$v1Prefix/reminders/$reminderId';

  static String agentChat(String v1Prefix) => '$v1Prefix/agent/chat';

  static String agentRuns(String v1Prefix) => '$v1Prefix/agent/runs';

  static String agentApprovals(String v1Prefix) => '$v1Prefix/agent/approvals';

  static String agentApprovalDecide(String v1Prefix, String approvalId) =>
      '$v1Prefix/agent/approvals/$approvalId/decide';

  static String legalSources(String v1Prefix) =>
      '$v1Prefix/legal-research/sources';

  static String legalDocuments(String v1Prefix) =>
      '$v1Prefix/legal-research/documents';

  static String legalDocumentImport(String v1Prefix) =>
      '$v1Prefix/legal-research/documents/import';

  static String legalDocumentDetail(String v1Prefix, String documentId) =>
      '$v1Prefix/legal-research/documents/$documentId';

  static String legalDocumentDownload(String v1Prefix, String documentId) =>
      '$v1Prefix/legal-research/documents/$documentId/download';

  static String legalRagQuery(String v1Prefix) =>
      '$v1Prefix/legal-research/rag/query';

  static String legalResearchSessions(String v1Prefix) =>
      '$v1Prefix/legal-research/sessions';

  static String legalResearchSessionDetail(
    String v1Prefix,
    String sessionId,
  ) => '$v1Prefix/legal-research/sessions/$sessionId';

  static String reports(String v1Prefix) => '$v1Prefix/reports';

  static String reportPreview(String v1Prefix) => '$v1Prefix/reports/preview';

  static String caseReports(String v1Prefix, String caseId) =>
      '$v1Prefix/cases/$caseId/reports';

  static String reportDetail(String v1Prefix, String reportId) =>
      '$v1Prefix/reports/$reportId';

  static String reportSavedPreview(String v1Prefix, String reportId) =>
      '$v1Prefix/reports/$reportId/preview';

  static String reportDownload(String v1Prefix, String reportId) =>
      '$v1Prefix/reports/$reportId/download';
}
