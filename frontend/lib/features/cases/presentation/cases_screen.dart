import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/case_models.dart';
import 'providers/cases_provider.dart';

/// My Cases screen supporting live search, status filtering, and navigation.
class CasesScreen extends ConsumerStatefulWidget {
  const CasesScreen({super.key});

  @override
  ConsumerState<CasesScreen> createState() => _CasesScreenState();
}

class _CasesScreenState extends ConsumerState<CasesScreen> {
  final _searchController = TextEditingController();
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    _searchController.text = ref.read(caseFilterProvider).search;
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _searchController.dispose();
    super.dispose();
  }

  void _onSearchChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 300), () {
      if (mounted) {
        ref.read(caseFilterProvider.notifier).setSearch(value);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final filter = ref.watch(caseFilterProvider);
    final casesAsync = ref.watch(casesListProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const LaworaAppBarTitle(title: 'My Cases'),
        actions: [
          IconButton(
            tooltip: 'Clients',
            onPressed: () => context.push(AppRoutes.clients),
            icon: const Icon(Icons.people_outline),
          ),
          const LaworaThemeToggleButton(),
          IconButton(
            tooltip: 'Refresh',
            onPressed: () => ref.read(casesListProvider.notifier).refresh(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      bottomNavigationBar: const LaworaBottomNav(currentIndex: 1),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => context.push(AppRoutes.createCase),
        icon: const Icon(Icons.add),
        label: const Text('New Case'),
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 840),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                  child: TextField(
                    controller: _searchController,
                    textInputAction: TextInputAction.search,
                    onChanged: _onSearchChanged,
                    onSubmitted: (value) {
                      _debounce?.cancel();
                      ref.read(caseFilterProvider.notifier).setSearch(value);
                    },
                    decoration: InputDecoration(
                      hintText: 'Search cases, citations, court...',
                      prefixIcon: const Icon(Icons.search, size: 20),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(999),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(999),
                        borderSide: BorderSide(color: scheme.outlineVariant),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(999),
                        borderSide: BorderSide(
                          color: scheme.primary,
                          width: 1.4,
                        ),
                      ),
                      suffixIcon: _searchController.text.isNotEmpty
                          ? IconButton(
                              tooltip: 'Clear search',
                              onPressed: () {
                                _searchController.clear();
                                _debounce?.cancel();
                                ref
                                    .read(caseFilterProvider.notifier)
                                    .setSearch('');
                                setState(() {});
                              },
                              icon: const Icon(Icons.clear),
                            )
                          : null,
                    ),
                  ),
                ),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 4,
                  ),
                  child: Row(
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: FilterChip(
                          label: const Text('All'),
                          selected: filter.status == null,
                          onSelected: (_) => ref
                              .read(caseFilterProvider.notifier)
                              .setStatus(null),
                        ),
                      ),
                      ...CaseConstants.statuses.map(
                        (status) => Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: FilterChip(
                            label: Text(CaseConstants.formatLabel(status)),
                            selected: filter.status == status,
                            onSelected: (selected) => ref
                                .read(caseFilterProvider.notifier)
                                .setStatus(selected ? status : null),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
                Expanded(
                  child: casesAsync.when(
                    loading: () => const Center(
                      child: CircularProgressIndicator(),
                    ),
                    error: (error, _) => Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Card(
                          child: Padding(
                            padding: const EdgeInsets.all(20),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                const StatusBadge(
                                  label: 'Failed to load cases',
                                  tone: StatusTone.error,
                                  icon: Icons.error_outline,
                                ),
                                const SizedBox(height: 12),
                                Text(
                                  error is ApiException
                                      ? error.message
                                      : error.toString(),
                                  textAlign: TextAlign.center,
                                ),
                                const SizedBox(height: 16),
                                FilledButton.icon(
                                  onPressed: () => ref
                                      .read(casesListProvider.notifier)
                                      .refresh(),
                                  icon: const Icon(Icons.refresh),
                                  label: const Text('Retry'),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                    data: (cases) {
                      if (cases.isEmpty) {
                        final hasFilter =
                            filter.search.trim().isNotEmpty ||
                            filter.status != null ||
                            filter.priority != null;
                        return Center(
                          child: Padding(
                            padding: const EdgeInsets.all(24),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  Icons.gavel_outlined,
                                  size: 48,
                                  color: scheme.outline,
                                ),
                                const SizedBox(height: 12),
                                Text(
                                  hasFilter
                                      ? 'No cases match your current search or filter.'
                                      : 'No cases yet.',
                                  textAlign: TextAlign.center,
                                  style: theme.textTheme.titleMedium,
                                ),
                                const SizedBox(height: 8),
                                Text(
                                  hasFilter
                                      ? 'Try clearing your filters or create a new case.'
                                      : 'Create your first legal case to start tracking parties and timeline events.',
                                  textAlign: TextAlign.center,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                                const SizedBox(height: 18),
                                Wrap(
                                  spacing: 12,
                                  runSpacing: 8,
                                  alignment: WrapAlignment.center,
                                  children: [
                                    if (hasFilter)
                                      OutlinedButton(
                                        onPressed: () {
                                          _searchController.clear();
                                          ref
                                              .read(caseFilterProvider.notifier)
                                              .reset();
                                        },
                                        child: const Text('Clear Filters'),
                                      ),
                                    FilledButton.icon(
                                      onPressed: () =>
                                          context.push(AppRoutes.createCase),
                                      icon: const Icon(Icons.add),
                                      label: const Text('Create Case'),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        );
                      }

                      return RefreshIndicator(
                        onRefresh: () =>
                            ref.read(casesListProvider.notifier).refresh(),
                        child: ListView.separated(
                          padding: const EdgeInsets.fromLTRB(16, 4, 16, 92),
                          itemCount: cases.length,
                          separatorBuilder: (_, _) => const SizedBox(height: 12),
                          itemBuilder: (context, index) =>
                              _CaseCard(record: cases[index]),
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _CaseCard extends StatelessWidget {
  const _CaseCard({required this.record});

  final CaseSummary record;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push(AppRoutes.caseDetailPath(record.id)),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      (record.caseNumber != null &&
                              record.caseNumber!.isNotEmpty)
                          ? record.caseNumber!
                          : CaseConstants.formatLabel(record.caseType)
                              .toUpperCase(),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall?.copyWith(
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.7,
                        color: scheme.primary,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  StatusBadge(
                    label: CaseConstants.formatLabel(record.status),
                    tone: _statusTone(record.status),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              Text(
                record.title,
                style: theme.textTheme.titleLarge?.copyWith(
                  fontSize: 17.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                [
                  if (record.courtName != null && record.courtName!.isNotEmpty)
                    record.courtName!,
                  CaseConstants.formatLabel(record.caseType),
                  if (record.primaryClientName != null)
                    record.primaryClientName!,
                ].join(' • '),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodySmall?.copyWith(fontSize: 12.5),
              ),
              if (record.priority == 'high' ||
                  record.priority == 'urgent' ||
                  record.visibility == 'private') ...[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    if (record.priority == 'high' ||
                        record.priority == 'urgent')
                      StatusBadge(
                        label: '${CaseConstants.formatLabel(record.priority)} Priority',
                        tone: _priorityTone(record.priority),
                      ),
                    if (record.visibility == 'private')
                      const StatusBadge(
                        label: 'Private',
                        tone: StatusTone.warning,
                        icon: Icons.lock_outline,
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  static StatusTone _statusTone(String status) {
    return switch (status) {
      'open' => StatusTone.success,
      'pending' => StatusTone.info,
      'stayed' => StatusTone.warning,
      'closed' => StatusTone.info,
      'archived' => StatusTone.warning,
      _ => StatusTone.info,
    };
  }

  static StatusTone _priorityTone(String priority) {
    return switch (priority) {
      'urgent' => StatusTone.error,
      'high' => StatusTone.warning,
      _ => StatusTone.info,
    };
  }
}
