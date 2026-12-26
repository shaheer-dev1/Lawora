import 'package:flutter/foundation.dart';

/// Read-only workspace subscription plan returned by `GET /api/v1/auth/me`.
@immutable
class WorkspaceSubscription {
  const WorkspaceSubscription({
    required this.planCode,
    required this.status,
    required this.seatLimit,
    required this.storageLimitBytes,
    required this.aiTokenLimitMonthly,
    this.billingEnabled = false,
  });

  factory WorkspaceSubscription.fromJson(Map<String, dynamic> json) {
    return WorkspaceSubscription(
      planCode: json['plan_code'] as String? ?? 'free',
      status: json['status'] as String? ?? 'active',
      seatLimit: (json['seat_limit'] as num?)?.toInt() ?? 1,
      storageLimitBytes: (json['storage_limit_bytes'] as num?)?.toInt() ?? 0,
      aiTokenLimitMonthly:
          (json['ai_token_limit_monthly'] as num?)?.toInt() ?? 0,
      billingEnabled: json['billing_enabled'] as bool? ?? false,
    );
  }

  final String planCode;
  final String status;
  final int seatLimit;
  final int storageLimitBytes;
  final int aiTokenLimitMonthly;
  final bool billingEnabled;

  String get displayLabel => switch (planCode.toLowerCase()) {
    'free' => 'Free',
    'solo' => 'Solo / Premium',
    'firm' => 'Law Firm',
    'enterprise' => 'Enterprise',
    _ => planCode.toUpperCase(),
  };

  String get storageMbLabel {
    final mb = storageLimitBytes / (1024 * 1024);
    if (mb >= 1024) {
      return '${(mb / 1024).toStringAsFixed(mb % 1024 == 0 ? 0 : 1)} GB';
    }
    return '${mb.toStringAsFixed(0)} MB';
  }
}

/// Workspace membership summary returned by `GET /api/v1/auth/me`.
@immutable
class WorkspaceSummary {
  const WorkspaceSummary({
    required this.id,
    required this.name,
    required this.slug,
    required this.workspaceType,
    required this.role,
    required this.status,
    required this.isDefault,
    this.subscription,
  });

  factory WorkspaceSummary.fromJson(Map<String, dynamic> json) {
    final rawSub = json['subscription'];
    return WorkspaceSummary(
      id: json['id'] as String? ?? '',
      name: json['name'] as String? ?? 'Workspace',
      slug: json['slug'] as String? ?? '',
      workspaceType: json['workspace_type'] as String? ?? 'personal',
      role: json['role'] as String? ?? 'viewer',
      status: json['status'] as String? ?? 'active',
      isDefault: json['is_default'] as bool? ?? false,
      subscription: rawSub is Map<String, dynamic>
          ? WorkspaceSubscription.fromJson(rawSub)
          : null,
    );
  }

  final String id;
  final String name;
  final String slug;
  final String workspaceType;
  final String role;
  final String status;
  final bool isDefault;
  final WorkspaceSubscription? subscription;
}

/// Authenticated user's own profile record.
@immutable
class UserProfile {
  const UserProfile({
    required this.id,
    required this.email,
    required this.fullName,
    required this.timezone,
    required this.locale,
    required this.onboardingCompleted,
    this.defaultFirmId,
  });

  factory UserProfile.fromJson(Map<String, dynamic> json) {
    return UserProfile(
      id: json['id'] as String? ?? '',
      email: json['email'] as String? ?? '',
      fullName: json['full_name'] as String? ?? '',
      timezone: json['timezone'] as String? ?? 'Asia/Karachi',
      locale: json['locale'] as String? ?? 'en',
      onboardingCompleted: json['onboarding_completed'] as bool? ?? false,
      defaultFirmId: json['default_firm_id'] as String?,
    );
  }

  final String id;
  final String email;
  final String fullName;
  final String timezone;
  final String locale;
  final bool onboardingCompleted;
  final String? defaultFirmId;
}

/// Authenticated identity and workspace response from `GET /api/v1/auth/me`.
@immutable
class AuthenticatedUser {
  const AuthenticatedUser({
    required this.userId,
    required this.emailVerified,
    required this.onboardingRequired,
    required this.workspaces,
    this.email,
    this.profile,
  });

  factory AuthenticatedUser.fromJson(Map<String, dynamic> json) {
    final rawProfile = json['profile'];
    final rawWorkspaces = json['workspaces'];
    return AuthenticatedUser(
      userId: json['user_id'] as String? ?? '',
      email: json['email'] as String?,
      emailVerified: json['email_verified'] as bool? ?? false,
      onboardingRequired: json['onboarding_required'] as bool? ?? true,
      profile: rawProfile is Map<String, dynamic>
          ? UserProfile.fromJson(rawProfile)
          : null,
      workspaces: rawWorkspaces is List<dynamic>
          ? rawWorkspaces
                .whereType<Map<String, dynamic>>()
                .map(WorkspaceSummary.fromJson)
                .toList(growable: false)
          : const <WorkspaceSummary>[],
    );
  }

  final String userId;
  final String? email;
  final bool emailVerified;
  final bool onboardingRequired;
  final UserProfile? profile;
  final List<WorkspaceSummary> workspaces;

  WorkspaceSummary? get activeWorkspace {
    for (final w in workspaces) {
      if (w.isDefault) return w;
    }
    return workspaces.isNotEmpty ? workspaces.first : null;
  }
}

/// Outcome of email/password signup handling both Supabase modes.
@immutable
class SignUpOutcome {
  const SignUpOutcome({
    required this.email,
    required this.sessionActive,
    required this.requiresEmailConfirmation,
  });

  final String email;
  final bool sessionActive;
  final bool requiresEmailConfirmation;
}

/// User-facing typed error for authentication failures.
class AuthFailure implements Exception {
  const AuthFailure({required this.message, required this.code});

  final String message;
  final String code;

  @override
  String toString() => 'AuthFailure($code): $message';
}
