/// Live reads and writes for the five administrator operations pages
/// (Ownership reviews, Agents, Campaigns, Activity, Surveys).
///
/// Everything here goes through the same bearer-aware bridge the rest of the
/// web tree uses ([WebAuth.request] in `auth_service.dart`): the access token
/// is attached by the platform (Supabase session in the browser, the
/// `sitewise_token` cookie during SSR), every call is same-origin `/api/*` and
/// the Jaspr proxy forwards it to FastAPI, which enforces **administrator +
/// `aal2`** server-side on every staff route. This file transports and maps —
/// it never decides authorization and never fabricates a record.
///
/// Endpoints consumed (all exist in `backend/src/sitewise/api/v1/staff.py`
/// and `properties.py`):
///
/// | Method | Path                                    | Used by |
/// |--------|-----------------------------------------|---------|
/// | GET    | `/api/v1/staff/agents`                  | Agent management directory |
/// | POST   | `/api/v1/staff/agents`                  | Invite wizard (final step) |
/// | POST   | `/api/v1/staff/owners`                  | Property Owner invitation |
/// | PATCH  | `/api/v1/staff/agents/{id}/status`      | Suspend / reactivate |
/// | GET    | `/api/v1/staff/summary`                 | Backend-computed KPI values |
/// | GET    | `/api/v1/staff/companies`               | Company directory |
/// | POST   | `/api/v1/staff/companies`               | Register a company |
/// | GET    | `/api/v1/staff/invitations`             | Invitation table |
/// | POST   | `/api/v1/staff/invitations/{id}/revoke` | Close an open invitation |
/// | GET    | `/api/v1/staff/audit`                   | System activity timeline |
/// | GET    | `/api/v1/properties/`                   | Ownership review queue |
///
/// No endpoint is invented here: `Survey campaigns` and `Community surveys`
/// have **no backend surface at all**, which is why those two pages render an
/// explicit unavailable state instead of calling this repository.
library;

import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

/// One agent account row from `GET /api/v1/staff/agents`.
///
/// The backend merges the local enforcement-mirror profile (`_mirror_payload`)
/// with the Supabase `agent` profile (`agent_profile`), which is present only
/// once the profile row exists — every field is therefore read defensively.
class StaffAgent {
  final String userId;
  final String fullName;
  final String email;
  final String phone;
  final String role;
  final String status;

  /// `""` when the Supabase `agent` profile row does not exist yet.
  final String agentId;

  /// `""` when the agent has no linked `company` row.
  final String companyId;

  /// Joined server-side from `public.company`; `""` when unassigned.
  final String companyName;

  /// Local enforcement-mirror timestamp, ISO-8601 (may be `""`).
  final String createdAt;

  /// Latest `staff_invitations.invitation_status` for this address.
  /// `""` when no invitation record exists.
  final String invitationStatus;

  final String invitationId;
  final List<StaffAssignedProperty> assignedProperties;

  const StaffAgent({
    required this.userId,
    required this.fullName,
    required this.email,
    required this.phone,
    required this.role,
    required this.status,
    required this.agentId,
    required this.companyId,
    required this.companyName,
    required this.createdAt,
    required this.invitationStatus,
    required this.invitationId,
    this.assignedProperties = const [],
  });

  factory StaffAgent.fromJson(Map<String, dynamic> row) {
    final profile = row['agent_profile'];
    final company = row['company'];
    final companyId =
        row['company_id'] ??
        (profile is Map<String, dynamic> ? profile['company_id'] : null) ??
        (company is Map<String, dynamic> ? company['company_id'] : null);
    return StaffAgent(
      userId: '${row['user_id'] ?? ''}',
      fullName: '${row['full_name'] ?? ''}'.trim(),
      email: '${row['email'] ?? ''}',
      phone: '${row['phone_number'] ?? ''}',
      role: '${row['role'] ?? ''}',
      status: '${row['account_status'] ?? ''}',
      agentId: profile is Map<String, dynamic>
          ? '${profile['agent_id'] ?? ''}'
          : '',
      companyId: companyId == null ? '' : '$companyId',
      companyName: company is Map<String, dynamic>
          ? '${company['company_name'] ?? ''}'.trim()
          : '${row['company_name'] ?? ''}'.trim(),
      createdAt: '${row['created_at'] ?? ''}',
      invitationStatus: '${row['invitation_status'] ?? ''}',
      invitationId: '${row['invitation_id'] ?? ''}',
      assignedProperties: [
        for (final property
            in (row['assigned_properties'] as List? ?? const [])
                .whereType<Map<String, dynamic>>())
          StaffAssignedProperty(
            '${property['property_id']}',
            '${property['name'] ?? 'Unnamed property'}',
            '${property['inspection_status']}',
          ),
      ],
    );
  }

  /// Display name: the legal name when present, the email otherwise — the
  /// same fallback `ApiUserRepository` applies, so headers cannot disagree
  /// with the user directory for the same account.
  String get displayName => fullName.isNotEmpty ? fullName : email;
}

class StaffAssignedProperty {
  final String id;
  final String name;
  final String status;

  const StaffAssignedProperty(this.id, this.name, this.status);
}

/// One row of `GET /api/v1/staff/invitations`.
///
/// `staff_invitations` columns are read defensively (the backend returns the
/// table `select("*")` verbatim), so an added or renamed column can never
/// break the table render.
class StaffInvitation {
  final String invitationId;
  final String email;
  final String status;
  final String createdAt;
  final String sentAt;
  final String expiresAt;
  final String invitedById;
  final String invitedUserId;
  final String invitedRole;
  final String acceptedAt;

  const StaffInvitation({
    required this.invitationId,
    required this.email,
    required this.status,
    required this.createdAt,
    required this.sentAt,
    required this.expiresAt,
    required this.invitedById,
    required this.invitedUserId,
    required this.invitedRole,
    required this.acceptedAt,
  });

  factory StaffInvitation.fromJson(Map<String, dynamic> row) {
    final rawRole = '${row['invited_role'] ?? ''}'.trim().toLowerCase();
    return StaffInvitation(
      invitationId: '${row['invitation_id'] ?? ''}',
      email: '${row['invited_email'] ?? row['email'] ?? ''}',
      // The live column is `invitation_status`; `status` is kept only as a
      // defensive fallback for an older deployment shape.
      status: '${row['invitation_status'] ?? row['status'] ?? ''}',
      createdAt: '${row['created_at'] ?? ''}',
      sentAt: '${row['sent_at'] ?? ''}',
      expiresAt: '${row['expires_at'] ?? ''}',
      invitedById: '${row['invited_by_user_id'] ?? ''}',
      invitedUserId: '${row['invited_user_id'] ?? ''}',
      invitedRole: rawRole.isEmpty ? 'agent' : rawRole,
      acceptedAt: '${row['accepted_at'] ?? ''}',
    );
  }

  /// Matches the backend's `staff_invitations_one_open_per_email` index.
  bool get isOpen =>
      status.toLowerCase() == 'pending' || status.toLowerCase() == 'sent';
}

/// One row of `GET /api/v1/staff/companies` (`public.company`).
///
/// The live table exposes `company_id` and `company_name` only — no
/// `company_type` column exists, so none is invented here.
class CompanyRecord {
  final int id;
  final String name;

  const CompanyRecord({required this.id, required this.name});

  factory CompanyRecord.fromJson(Map<String, dynamic> row) => CompanyRecord(
    id: (row['company_id'] as num?)?.toInt() ?? 0,
    name: '${row['company_name'] ?? ''}'.trim(),
  );
}

/// `GET /api/v1/staff/summary` — counts computed by FastAPI from the same
/// live rows that feed the directory, company list and invitations table.
class StaffSummary {
  final int totalAgents;
  final int activeAgents;
  final int pendingAgents;
  final int suspendedAgents;
  final int openInvitations;
  final int invitations;
  final int companies;

  const StaffSummary({
    required this.totalAgents,
    required this.activeAgents,
    required this.pendingAgents,
    required this.suspendedAgents,
    required this.openInvitations,
    required this.invitations,
    required this.companies,
  });

  static const empty = StaffSummary(
    totalAgents: 0,
    activeAgents: 0,
    pendingAgents: 0,
    suspendedAgents: 0,
    openInvitations: 0,
    invitations: 0,
    companies: 0,
  );

  factory StaffSummary.fromJson(Map<String, dynamic> row) => StaffSummary(
    totalAgents: (row['total_agents'] as num?)?.toInt() ?? 0,
    activeAgents: (row['active_agents'] as num?)?.toInt() ?? 0,
    pendingAgents: (row['pending_agents'] as num?)?.toInt() ?? 0,
    suspendedAgents: (row['suspended_agents'] as num?)?.toInt() ?? 0,
    openInvitations: (row['open_invitations'] as num?)?.toInt() ?? 0,
    invitations: (row['invitations'] as num?)?.toInt() ?? 0,
    companies: (row['companies'] as num?)?.toInt() ?? 0,
  );
}

/// One row of `GET /api/v1/staff/audit` (the `role_change_audit` table).
class AuditEvent {
  final String action;
  final String affectedEmail;
  final String affectedUserId;
  final String performedByEmail;
  final String createdAt;
  final String? previousRole;
  final String? newRole;
  final String? previousStatus;
  final String? newStatus;
  final Map<String, dynamic>? details;

  const AuditEvent({
    required this.action,
    required this.affectedEmail,
    required this.affectedUserId,
    required this.performedByEmail,
    required this.createdAt,
    this.previousRole,
    this.newRole,
    this.previousStatus,
    this.newStatus,
    this.details,
  });

  factory AuditEvent.fromJson(Map<String, dynamic> row) => AuditEvent(
    action: '${row['action'] ?? ''}',
    affectedEmail: '${row['affected_email'] ?? ''}',
    affectedUserId: '${row['affected_user_id'] ?? ''}',
    performedByEmail: '${row['performed_by_email'] ?? ''}',
    createdAt: '${row['created_at'] ?? ''}',
    previousRole: row['previous_role'] as String?,
    newRole: row['new_role'] as String?,
    previousStatus: row['previous_status'] as String?,
    newStatus: row['new_status'] as String?,
    details: row['details'] is Map<String, dynamic>
        ? row['details'] as Map<String, dynamic>
        : null,
  );

  /// Grouping key for the activity filters: `staff.invited` → `staff`.
  String get group => action.contains('.') ? action.split('.').first : action;

  /// The account the event concerns, for search and the subject line.
  String get subject =>
      affectedEmail.isNotEmpty ? affectedEmail : affectedUserId;
}

/// One normalized audit row from `GET /api/v1/staff/audit/security` — the
/// administrative feed and (where the deployment can read it) Supabase
/// authentication/MFA events, in one shape. `role` is null when the identity
/// backend does not carry one for the affected account; the UI renders that
/// as unknown rather than guessing.
class SecurityAuditEvent {
  final String id;
  final String category; // admin | auth | mfa
  final String action; // raw action, e.g. `staff.suspended`, `login`
  final String title; // server-derived human label
  final String summary; // safe server-written description
  final String affectedEmail;
  final String affectedUserId;
  final String performedByEmail;
  final String performedByUserId;

  /// Human role of the affected account when known (Administrator / Agent /
  /// Entrepreneur); null when not reliably available.
  final String? role;
  final String createdAt;
  final String result; // success | failed | info
  final String source; // `SiteWise staff audit` | `Supabase Auth`

  /// Sanitized server side: already restricted to non-sensitive keys.
  final Map<String, String> details;

  const SecurityAuditEvent({
    required this.id,
    required this.category,
    required this.action,
    required this.title,
    required this.summary,
    required this.affectedEmail,
    required this.affectedUserId,
    required this.performedByEmail,
    required this.performedByUserId,
    required this.role,
    required this.createdAt,
    required this.result,
    required this.source,
    required this.details,
  });

  factory SecurityAuditEvent.fromJson(Map<String, dynamic> row) {
    final rawDetails = row['details'];
    final details = <String, String>{
      if (rawDetails is Map<String, dynamic>)
        for (final entry in rawDetails.entries)
          if (entry.value != null && '${entry.value}'.isNotEmpty)
            entry.key: '${entry.value}',
    };
    return SecurityAuditEvent(
      id: '${row['id'] ?? ''}',
      category: '${row['category'] ?? ''}',
      action: '${row['action'] ?? ''}',
      title: '${row['title'] ?? ''}',
      summary: '${row['summary'] ?? ''}',
      affectedEmail: '${row['affected_email'] ?? ''}',
      affectedUserId: '${row['affected_user_id'] ?? ''}',
      performedByEmail: '${row['performed_by_email'] ?? ''}',
      performedByUserId: '${row['performed_by_user_id'] ?? ''}',
      role: row['role'] == null ? null : '${row['role']}',
      createdAt: '${row['created_at'] ?? ''}',
      result: '${row['result'] ?? ''}',
      source: '${row['source'] ?? ''}',
      details: details,
    );
  }

  String get categoryLabel => switch (category) {
    'admin' => 'Administrative',
    'auth' => 'Authentication',
    'mfa' => 'MFA',
    _ => 'System',
  };

  String get resultLabel => switch (result) {
    'success' => 'Successful',
    'failed' => 'Failed',
    'info' => 'Info',
    _ => 'Unknown',
  };
}

/// Real availability of one audit source, straight from the backend probe —
/// the page renders exactly this, never a hardcoded "ready" chip.
class AuditSourceStatus {
  final bool available;
  final String detail;

  const AuditSourceStatus({required this.available, required this.detail});

  factory AuditSourceStatus.fromJson(dynamic row) => AuditSourceStatus(
    available: row is Map<String, dynamic> && row['available'] == true,
    detail: row is Map<String, dynamic> ? '${row['detail'] ?? ''}' : '',
  );
}

/// One server page of `GET /api/v1/staff/audit/security`.
class SecurityAuditPage {
  final AuditSourceStatus administrative;
  final AuditSourceStatus authentication;
  final AuditSourceStatus mfa;
  final List<SecurityAuditEvent> events;
  final int total;
  final int page;
  final int pageSize;
  final List<String> notes;

  const SecurityAuditPage({
    required this.administrative,
    required this.authentication,
    required this.mfa,
    required this.events,
    required this.total,
    required this.page,
    required this.pageSize,
    required this.notes,
  });

  factory SecurityAuditPage.fromJson(Map<String, dynamic> body) =>
      SecurityAuditPage(
        administrative: AuditSourceStatus.fromJson(
          (body['sources'] as Map<String, dynamic>?)?['administrative'],
        ),
        authentication: AuditSourceStatus.fromJson(
          (body['sources'] as Map<String, dynamic>?)?['authentication'],
        ),
        mfa: AuditSourceStatus.fromJson(
          (body['sources'] as Map<String, dynamic>?)?['mfa'],
        ),
        events: (body['events'] as List? ?? const [])
            .whereType<Map<String, dynamic>>()
            .map(SecurityAuditEvent.fromJson)
            .toList(growable: false),
        total: (body['total'] as num?)?.toInt() ?? 0,
        page: (body['page'] as num?)?.toInt() ?? 1,
        pageSize: (body['page_size'] as num?)?.toInt() ?? 25,
        notes: (body['notes'] as List? ?? const []).whereType<String>().toList(
          growable: false,
        ),
      );
}

/// One successful sign-in from `GET /api/v1/staff/audit/login-history`.
///
/// The backend sends only the account identity and the recorded timestamp.
/// Failed attempts, tokens, IPs and raw payloads are never present.
class LoginHistoryEvent {
  final String id;
  final String userId;
  final String name;
  final String email;
  final String? role;
  final String createdAt;
  final String status;

  const LoginHistoryEvent({
    required this.id,
    required this.userId,
    required this.name,
    required this.email,
    required this.role,
    required this.createdAt,
    required this.status,
  });

  factory LoginHistoryEvent.fromJson(Map<String, dynamic> row) =>
      LoginHistoryEvent(
        id: '${row['id'] ?? ''}',
        userId: '${row['user_id'] ?? ''}',
        name: '${row['name'] ?? ''}',
        email: '${row['email'] ?? ''}',
        role: row['role'] == null ? null : '${row['role']}',
        createdAt: '${row['created_at'] ?? ''}',
        status: '${row['status'] ?? ''}',
      );

  /// A resolved name is preferred; an unresolved account keeps its recorded
  /// email or identifier instead of being replaced with a placeholder.
  String get userLabel {
    if (name.trim().isNotEmpty) return name.trim();
    if (email.trim().isNotEmpty) return email.trim();
    if (userId.trim().isNotEmpty) return 'Account $userId';
    return 'Account not recorded';
  }
}

/// Full-source counts. Null means unavailable — the UI renders an em dash,
/// never a zero that would pretend the audit source returned no sign-ins.
class LoginHistorySummary {
  final bool available;
  final int? today;
  final int? uniqueToday;
  final int? last7Days;

  const LoginHistorySummary({
    required this.available,
    required this.today,
    required this.uniqueToday,
    required this.last7Days,
  });

  factory LoginHistorySummary.fromJson(dynamic row) {
    if (row is! Map<String, dynamic>) {
      return const LoginHistorySummary(
        available: false,
        today: null,
        uniqueToday: null,
        last7Days: null,
      );
    }
    return LoginHistorySummary(
      available: row['available'] == true,
      today: (row['today'] as num?)?.toInt(),
      uniqueToday: (row['unique_today'] as num?)?.toInt(),
      last7Days: (row['last_7_days'] as num?)?.toInt(),
    );
  }
}

/// One server page of `GET /api/v1/staff/audit/login-history`.
class LoginHistoryPage {
  final bool available;
  final String detail;
  final List<LoginHistoryEvent> events;
  final int total;
  final int page;
  final int pageSize;
  final LoginHistorySummary summary;
  final String? historyFrom;
  final List<String> notes;

  const LoginHistoryPage({
    required this.available,
    required this.detail,
    required this.events,
    required this.total,
    required this.page,
    required this.pageSize,
    required this.summary,
    required this.historyFrom,
    required this.notes,
  });

  factory LoginHistoryPage.fromJson(Map<String, dynamic> body) =>
      LoginHistoryPage(
        available: body['available'] == true,
        detail: '${body['detail'] ?? ''}',
        events: (body['events'] as List? ?? const [])
            .whereType<Map<String, dynamic>>()
            .map(LoginHistoryEvent.fromJson)
            .toList(growable: false),
        total: (body['total'] as num?)?.toInt() ?? 0,
        page: (body['page'] as num?)?.toInt() ?? 1,
        pageSize: (body['page_size'] as num?)?.toInt() ?? 25,
        summary: LoginHistorySummary.fromJson(body['summary']),
        historyFrom: body['history_from'] == null
            ? null
            : '${body['history_from']}',
        notes: (body['notes'] as List? ?? const []).whereType<String>().toList(
          growable: false,
        ),
      );
}

/// One owner-linked listing from `GET /api/v1/properties/` — the real
/// ownership-claim signal this backend keeps (`property.user_id` is stamped
/// from the verified identity and cannot be set by a client).
///
/// There is **no claim/ownership-request table** and **no decision endpoint**;
/// this row is the honest, minimal queue the existing API can produce. The
/// page says so instead of implying a workflow the backend cannot back.
class OwnershipRequest {
  final int propertyId;
  final String title;
  final String status;

  /// The claiming account, `null` when the row has no owning identity.
  final String? ownerUserId;

  /// Free-text location fields the row actually carries; `""` when unset.
  final String area;

  const OwnershipRequest({
    required this.propertyId,
    required this.title,
    required this.status,
    required this.ownerUserId,
    required this.area,
  });

  factory OwnershipRequest.fromJson(Map<String, dynamic> row) {
    final owner = row['user_id'];
    final district = '${row['district_id'] ?? ''}';
    final normalized = '${row['normalized_address'] ?? ''}';
    return OwnershipRequest(
      propertyId: (row['property_id'] as num?)?.toInt() ?? 0,
      title: '${row['title'] ?? ''}'.trim(),
      status: '${row['status'] ?? ''}'.trim(),
      ownerUserId: owner == null ? null : '$owner',
      area: normalized.isNotEmpty
          ? normalized
          : district.isNotEmpty
          ? district
          : '',
    );
  }

  /// Display title: the recorded title, falling back to the record id so a
  /// title-less row is still addressable rather than rendering as a blank
  /// card.
  String get displayName => title.isNotEmpty ? title : '#$propertyId';

  /// Untouched rows carry no status (`NULL`), which is what "awaiting a
  /// decision" means here — never an invented label.
  bool get awaitingDecision => status.isEmpty;
}

/// Single consistent snapshot for Agent Management. No duplicate reads.
class StaffOverviewSnapshot {
  final List<StaffAgent> agents;
  final List<CompanyRecord> companies;
  final List<StaffInvitation> invitations;
  final StaffSummary summary;

  const StaffOverviewSnapshot({
    required this.agents,
    required this.companies,
    required this.invitations,
    required this.summary,
  });
}

/// Reads/writes for the operations pages. Instances are cheap; `AppLocator`
/// exposes one shared instance.
class AdminApi {
  const AdminApi();

  /// Strips the VM/JS exception prefixes the bridge can add, so dialogs show
  /// the backend's own `detail` sentence ("This email already belongs to an
  /// existing Supabase account. ...") instead of `Error: ...`.
  static String message(Object error) {
    var raw = error.toString();
    raw = raw.replaceFirst(
      RegExp(r'^((Bad state|Exception|Error|StateError)(\([^)]*\))?):\s*'),
      '',
    );
    raw = raw.replaceFirst(RegExp(r'^(Exception|Error)\([^)]*\):\s*'), '');
    final trimmed = raw.trim();
    return trimmed.isEmpty ? 'The request could not be completed.' : trimmed;
  }

  /// Wraps a bare-array response the way both bridges do (`{'data': [...]}`).
  static List<Map<String, dynamic>> _rows(dynamic payload) {
    if (payload is Map<String, dynamic>) {
      final data = payload['data'];
      if (data is List) return data.cast<Map<String, dynamic>>();
      return [payload];
    }
    if (payload is List) return payload.cast<Map<String, dynamic>>();
    return const [];
  }

  /// Single-object responses (summary, newly registered company) may arrive
  /// wrapped the same way an array does, or as a bare object.
  static Map<String, dynamic> _object(dynamic payload) {
    if (payload is Map<String, dynamic>) {
      final data = payload['data'];
      if (data is Map<String, dynamic>) return data;
      return payload;
    }
    return const <String, dynamic>{};
  }

  /// Owner-only provisioning. FastAPI enforces administrator + `aal2`, assigns
  /// `owner`/`pending` itself, and returns either a newly sent invitation or a
  /// safely reconciled existing one. `email_sent` distinguishes an actual send
  /// or resend from reconciliation that deliberately sent no email.
  Future<Map<String, dynamic>> invitePropertyOwner({
    required String fullName,
    required String email,
    String? phoneNumber,
  }) async {
    final result = _object(
      await WebAuth.request(
        '/api/v1/staff/owners',
        method: 'POST',
        body: {
          'full_name': fullName,
          'email': email,
          if (phoneNumber != null && phoneNumber.isNotEmpty)
            'phone_number': phoneNumber,
        },
      ),
    );
    if (result['email_sent'] is! bool) {
      throw StateError(
        'The Owner invitation response omitted email delivery status.',
      );
    }
    return result;
  }

  // --- Agent management -----------------------------------------------------

  /// One server request, three Supabase reads for the full Agent Management page.
  /// This endpoint uses the same admin + aal2 authorization as the old routes.
  Future<Map<String, dynamic>> dashboard() async =>
      _object(await WebAuth.request('/api/v1/staff/dashboard'));

  Future<StaffOverviewSnapshot> overview() async {
    final payload = _object(await WebAuth.request('/api/v1/staff/overview'));
    return StaffOverviewSnapshot(
      agents: _rows(
        payload['agents'],
      ).map(StaffAgent.fromJson).toList(growable: false),
      companies: _rows(
        payload['companies'],
      ).map(CompanyRecord.fromJson).toList(growable: false),
      invitations: _rows(
        payload['invitations'],
      ).map(StaffInvitation.fromJson).toList(growable: false),
      summary: StaffSummary.fromJson(_object(payload['summary'])),
    );
  }

  /// `GET /api/v1/staff/agents` — accounts whose role is `agent`.
  Future<List<StaffAgent>> listAgents() async {
    final payload = await WebAuth.request('/api/v1/staff/agents');
    return _rows(payload).map(StaffAgent.fromJson).toList(growable: false);
  }

  /// `POST /api/v1/staff/agents` — provisions the identity and emails the
  /// Supabase password-setup link.
  ///
  /// Throws the backend's `detail` sentence on failure; the invite dialog
  /// renders it verbatim (notably the 409 that asks for
  /// `allowExisting: true` before an existing account may receive staff
  /// access).
  /// [companyId] is the wizard's preserved `company_id`. When it is null the
  /// legacy [companyName] path remains available for older callers; the
  /// backend verifies the id against `public.company` before provisioning.
  Future<Map<String, dynamic>> createAgent({
    required String fullName,
    required String email,
    String? phoneNumber,
    int? companyId,
    String? companyName,
    bool allowExisting = false,
  }) {
    return WebAuth.request(
      '/api/v1/staff/agents',
      method: 'POST',
      body: {
        'full_name': fullName,
        'email': email,
        if (phoneNumber != null && phoneNumber.isNotEmpty)
          'phone_number': phoneNumber,
        if (companyId != null)
          'company_id': companyId
        else if (companyName != null && companyName.isNotEmpty)
          'company_name': companyName,
        'allow_existing': allowExisting,
      },
    );
  }

  /// `PATCH /api/v1/staff/agents/{id}/status` — the backend constrains the
  /// target to `active` / `suspended` and rejects a no-op with 409, so this
  /// method never soft-fails into a silent success.
  Future<Map<String, dynamic>> setAgentStatus(String userId, String status) =>
      WebAuth.request(
        '/api/v1/staff/agents/$userId/status',
        method: 'PATCH',
        body: {'account_status': status},
      );

  /// `POST /api/v1/staff/agents/{id}/mfa-recovery` — removes the agent's
  /// verified TOTP factors so they can re-enroll on next sign-in. The server
  /// requires a reason (3–500 chars) and audits the reset; no factor secret or
  /// recovery code is ever returned.
  Future<Map<String, dynamic>> resetAgentMfa({
    required String userId,
    required String reason,
  }) => WebAuth.request(
    '/api/v1/staff/agents/${Uri.encodeComponent(userId)}/mfa-recovery',
    method: 'POST',
    body: {'reason': reason},
  );

  /// `GET /api/v1/staff/invitations` — Supabase invite tracking.
  Future<List<StaffInvitation>> listInvitations() async {
    final payload = await WebAuth.request('/api/v1/staff/invitations');
    return _rows(payload).map(StaffInvitation.fromJson).toList(growable: false);
  }

  /// `POST /api/v1/staff/invitations/{id}/revoke` — closes an open invite so
  /// its address can be used again. The server refuses closed/unknown ids.
  Future<Map<String, dynamic>> revokeInvitation(String invitationId) =>
      WebAuth.request(
        '/api/v1/staff/invitations/${Uri.encodeComponent(invitationId)}/revoke',
        method: 'POST',
      );

  // --- Agent change requests (workflow B) ----------------------------------

  /// `GET /api/v1/staff/change-requests` — the administrator queue for
  /// agent-proposed listing changes. Separate from the property-verification
  /// queue on purpose: the two workflows use different tables and must never
  /// share one status field.
  Future<List<Map<String, dynamic>>> listChangeRequests({
    String status = 'pending',
  }) async {
    final payload = await WebAuth.request(
      '/api/v1/staff/change-requests?status=${Uri.encodeQueryComponent(status)}',
    );
    final body = _object(payload);
    return _rows(body['requests']);
  }

  /// `POST /api/v1/staff/listings/{listingId}/change-requests/{id}/decision`.
  /// The backend refuses a stale approval with 409 (the listing changed after
  /// the proposal); the message is surfaced verbatim.
  Future<Map<String, dynamic>> decideChangeRequest({
    required int listingId,
    required String requestId,
    required String decision,
    String? note,
  }) {
    return WebAuth.request(
      '/api/v1/staff/listings/$listingId/change-requests/$requestId/decision',
      method: 'POST',
      body: {
        'decision': decision,
        if (note != null && note.isNotEmpty) 'note': note,
      },
    );
  }

  // --- Agent assignments ----------------------------------------------------

  /// `GET /api/v1/staff/assignments` — assignment rows joined with the real
  /// operational property (FK-enforced).
  Future<List<Map<String, dynamic>>> listAssignments({int? agentId}) async {
    final query = agentId == null ? '' : '?agent_id=$agentId';
    final payload = await WebAuth.request('/api/v1/staff/assignments$query');
    return _rows(_object(payload)['assignments']);
  }

  /// `POST /api/v1/staff/listings/{listingId}/assign` — assigns the
  /// operational property to an agent identity (by user id).
  Future<Map<String, dynamic>> assignListing({
    required int listingId,
    required String agentUserId,
  }) {
    return WebAuth.request(
      '/api/v1/staff/listings/$listingId/assign',
      method: 'POST',
      body: {'agent_user_id': agentUserId},
    );
  }

  /// `DELETE /api/v1/staff/listings/{listingId}/assign`.
  Future<Map<String, dynamic>> unassignListing(int listingId) {
    return WebAuth.request(
      '/api/v1/staff/listings/$listingId/assign',
      method: 'DELETE',
    );
  }

  /// `GET /api/v1/staff/summary` — all KPI numbers come from FastAPI.
  Future<StaffSummary> summary() async {
    final payload = await WebAuth.request('/api/v1/staff/summary');
    return StaffSummary.fromJson(_object(payload));
  }

  /// `GET /api/v1/staff/companies` — the existing `public.company` rows.
  Future<List<CompanyRecord>> listCompanies() async {
    final payload = await WebAuth.request('/api/v1/staff/companies');
    return _rows(payload).map(CompanyRecord.fromJson).toList(growable: false);
  }

  /// `POST /api/v1/staff/companies` — register a company and return its real
  /// id. Duplicate names are rejected by the server with 409.
  Future<CompanyRecord> createCompany(String name) async {
    final payload = await WebAuth.request(
      '/api/v1/staff/companies',
      method: 'POST',
      body: {'company_name': name},
    );
    return CompanyRecord.fromJson(_object(payload));
  }

  // --- System activity ------------------------------------------------------

  /// `GET /api/v1/staff/audit?affected_user_id=` — newest first, capped at
  /// 200 rows server-side. When [affectedUserId] is null the whole retained
  /// window is returned; the page states both limits out loud.
  Future<List<AuditEvent>> listAudit({String? affectedUserId}) async {
    final payload = await WebAuth.request(
      affectedUserId == null || affectedUserId.isEmpty
          ? '/api/v1/staff/audit'
          : '/api/v1/staff/audit?affected_user_id=${Uri.encodeQueryComponent(affectedUserId)}',
    );
    return _rows(payload).map(AuditEvent.fromJson).toList(growable: false);
  }

  /// `GET /api/v1/staff/audit/security` — the System activity page's read:
  /// every filter is applied server-side and pagination is server-driven, so
  /// a search never downloads the whole audit history. [pageSize] is capped
  /// by the backend (200).
  Future<SecurityAuditPage> fetchSecurityAudit({
    int page = 1,
    int pageSize = 25,
    String category = 'all',
    String search = '',
    String result = 'all',
    String role = 'all',
    String? dateFrom,
    String? dateTo,
  }) async {
    final params = <String>[
      'page=$page',
      'page_size=$pageSize',
      'category=${Uri.encodeQueryComponent(category)}',
      'result=${Uri.encodeQueryComponent(result)}',
      'role=${Uri.encodeQueryComponent(role)}',
    ];
    final term = search.trim();
    if (term.isNotEmpty) {
      params.add('search=${Uri.encodeQueryComponent(term)}');
    }
    if (dateFrom != null && dateFrom.isNotEmpty) {
      params.add('date_from=${Uri.encodeQueryComponent(dateFrom)}');
    }
    if (dateTo != null && dateTo.isNotEmpty) {
      params.add('date_to=${Uri.encodeQueryComponent(dateTo)}');
    }
    final payload = await WebAuth.request(
      '/api/v1/staff/audit/security?${params.join('&')}',
    );
    return SecurityAuditPage.fromJson(_object(payload));
  }

  /// `GET /api/v1/staff/audit/login-history` — successful sign-ins only.
  /// Search, role and date period are applied by the backend BEFORE paging.
  Future<LoginHistoryPage> fetchLoginHistory({
    int page = 1,
    int pageSize = 25,
    String search = '',
    String role = 'all',
    String period = 'all',
  }) async {
    final params = <String>[
      'page=$page',
      'page_size=$pageSize',
      'role=${Uri.encodeQueryComponent(role)}',
      'period=${Uri.encodeQueryComponent(period)}',
    ];
    final term = search.trim();
    if (term.isNotEmpty) {
      params.add('search=${Uri.encodeQueryComponent(term)}');
    }
    final payload = await WebAuth.request(
      '/api/v1/staff/audit/login-history?${params.join('&')}',
    );
    return LoginHistoryPage.fromJson(_object(payload));
  }

  /// RFC-4180 CSV of the authorized records the server returned for the
  /// current filters (the page fetches a bounded window for export — the
  /// same rows the administrator may already see). Cells that could be
  /// interpreted as formulas by spreadsheet apps are neutralized with a
  /// leading apostrophe, matching the reference behaviour.
  static String securityAuditCsv(List<SecurityAuditEvent> events) {
    String cell(Object? value) {
      var text = '${value ?? ''}';
      if (text.startsWith(RegExp(r'[=+\-@\t\r]'))) text = "'$text";
      return '"${text.replaceAll('"', '""')}"';
    }

    const headers = [
      'Event ID',
      'Category',
      'Action',
      'Activity',
      'Account',
      'Role',
      'Performed by',
      'Date & time (UTC)',
      'Result',
      'Source',
      'Summary',
    ];
    final buffer = StringBuffer('\uFEFF')..writeln(headers.map(cell).join(','));
    for (final event in events) {
      buffer.writeln(
        [
          event.id,
          event.categoryLabel,
          event.action,
          event.title,
          event.affectedEmail.isNotEmpty
              ? event.affectedEmail
              : event.affectedUserId,
          event.role ?? '',
          event.performedByEmail,
          event.createdAt,
          event.resultLabel,
          event.source,
          event.summary,
        ].map(cell).join(','),
      );
    }
    return buffer.toString();
  }

  /// RFC-4180 CSV of the filtered sign-ins displayed by Login History.
  /// Date and time are formatted in Malaysia Time by the caller; no raw
  /// payload, token or identifier is exported.
  static String loginHistoryCsv(
    List<LoginHistoryEvent> events, {
    required String Function(String iso) dateInMyt,
    required String Function(String iso) timeInMyt,
  }) {
    String cell(Object? value) {
      var text = '${value ?? ''}';
      if (text.startsWith(RegExp(r'[=+\-@\t\r]'))) text = "'$text";
      return '"${text.replaceAll('"', '""')}"';
    }

    const headers = [
      'User',
      'Email',
      'Account role',
      'Login date (MYT)',
      'Login time (MYT)',
      'Status',
    ];
    final buffer = StringBuffer('\uFEFF')..writeln(headers.map(cell).join(','));
    for (final event in events) {
      buffer.writeln(
        [
          event.name,
          event.email,
          event.role ?? 'Not recorded',
          dateInMyt(event.createdAt),
          timeInMyt(event.createdAt),
          'Successful',
        ].map(cell).join(','),
      );
    }
    return buffer.toString();
  }

  // --- Ownership reviews ----------------------------------------------------

  /// `GET /api/v1/properties/` — the local `property` catalogue (capped at
  /// 200 rows; the endpoint itself accepts `offset`).
  ///
  /// Public browse by design, but the queue is rendered inside the
  /// administrator shell, and every decision on this build stays blocked
  /// until a decision endpoint exists — see the ownership page's callout.
  Future<List<OwnershipRequest>> listOwnershipRequests() async {
    final rows = <OwnershipRequest>[];
    var offset = 0;
    const limit = 200;
    while (true) {
      final payload = await WebAuth.request(
        '/api/v1/properties/?limit=$limit&offset=$offset',
      );
      final page = _rows(payload);
      rows.addAll(page.map(OwnershipRequest.fromJson));
      if (page.length < limit) break;
      offset += page.length;
      if (offset >= 2000) break;
    }
    return List.unmodifiable(rows);
  }
}
