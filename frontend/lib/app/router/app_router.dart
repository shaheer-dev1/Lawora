import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../features/agents/presentation/ai_assistant_screen.dart';
import '../../features/auth/presentation/login_screen.dart';
import '../../features/auth/presentation/providers/auth_provider.dart';
import '../../features/auth/presentation/signup_screen.dart';
import '../../features/cases/presentation/case_detail_screen.dart';
import '../../features/cases/presentation/cases_screen.dart';
import '../../features/cases/presentation/clients_screen.dart';
import '../../features/cases/presentation/create_case_screen.dart';
import '../../features/documents/presentation/document_detail_screen.dart';
import '../../features/home/presentation/home_screen.dart';
import '../../features/legal_research/presentation/legal_research_screen.dart';
import '../../features/reports/presentation/reports_screen.dart';
import '../../features/schedule/presentation/calendar_screen.dart';
import '../../features/schedule/presentation/hearing_detail_screen.dart';
import '../../features/schedule/presentation/hearings_screen.dart';
import '../../features/schedule/presentation/reminders_screen.dart';
import '../../features/schedule/presentation/tasks_screen.dart';
import 'app_routes.dart';

final appRouterProvider = Provider<GoRouter>((ref) {
  final refreshListenable = ref.watch(authRouterListenableProvider);

  return GoRouter(
    initialLocation: AppRoutes.home,
    refreshListenable: refreshListenable,
    redirect: (context, state) {
      final isAuthenticated = ref.read(isAuthenticatedProvider);
      final location = state.matchedLocation;

      final isAuthRoute =
          location == AppRoutes.login || location == AppRoutes.signup;

      if (!isAuthenticated && !isAuthRoute) {
        return AppRoutes.login;
      }
      if (isAuthenticated && isAuthRoute) {
        return AppRoutes.home;
      }
      return null;
    },
    routes: [
      GoRoute(
        path: AppRoutes.home,
        name: 'home',
        builder: (context, state) => const HomeScreen(),
      ),
      GoRoute(
        path: AppRoutes.login,
        name: 'login',
        builder: (context, state) => const LoginScreen(),
      ),
      GoRoute(
        path: AppRoutes.signup,
        name: 'signup',
        builder: (context, state) => const SignupScreen(),
      ),
      GoRoute(
        path: AppRoutes.cases,
        name: 'cases',
        builder: (context, state) => const CasesScreen(),
      ),
      GoRoute(
        path: AppRoutes.createCase,
        name: 'createCase',
        builder: (context, state) => const CreateCaseScreen(),
      ),
      GoRoute(
        path: AppRoutes.caseDetail,
        name: 'caseDetail',
        builder: (context, state) =>
            CaseDetailScreen(caseId: state.pathParameters['caseId']!),
      ),
      GoRoute(
        path: AppRoutes.clients,
        name: 'clients',
        builder: (context, state) => const ClientsScreen(),
      ),
      GoRoute(
        path: AppRoutes.documentDetail,
        name: 'documentDetail',
        builder: (context, state) => DocumentDetailScreen(
          documentId: state.pathParameters['documentId']!,
        ),
      ),
      GoRoute(
        path: AppRoutes.calendar,
        name: 'calendar',
        builder: (context, state) => const CalendarScreen(),
      ),
      GoRoute(
        path: AppRoutes.hearings,
        name: 'hearings',
        builder: (context, state) => const HearingsScreen(),
      ),
      GoRoute(
        path: AppRoutes.hearingDetail,
        name: 'hearingDetail',
        builder: (context, state) => HearingDetailScreen(
          hearingId: state.pathParameters['hearingId']!,
        ),
      ),
      GoRoute(
        path: AppRoutes.tasks,
        name: 'tasks',
        builder: (context, state) => const TasksScreen(),
      ),
      GoRoute(
        path: AppRoutes.reminders,
        name: 'reminders',
        builder: (context, state) => const RemindersScreen(),
      ),
      GoRoute(
        path: AppRoutes.aiAssistant,
        name: 'aiAssistant',
        builder: (context, state) => const AiAssistantScreen(),
      ),
      GoRoute(
        path: AppRoutes.legalResearch,
        name: 'legalResearch',
        builder: (context, state) => const LegalResearchScreen(),
      ),
      GoRoute(
        path: AppRoutes.reports,
        name: 'reports',
        builder: (context, state) => ReportsScreen(
          initialCaseId: state.uri.queryParameters['caseId'],
        ),
      ),
    ],
    errorBuilder: (context, state) => Scaffold(
      appBar: AppBar(title: const Text('Page Not Found')),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                Icons.route_outlined,
                size: 48,
                color: Theme.of(context).colorScheme.outline,
              ),
              const SizedBox(height: 12),
              Text(
                'No route configured for "${state.uri}".',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 20),
              FilledButton(
                onPressed: () => context.go(AppRoutes.home),
                child: const Text('Back to Home'),
              ),
            ],
          ),
        ),
      ),
    ),
  );
});
