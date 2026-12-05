import 'dart:math';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/legacy.dart' as legacy;
import 'package:shared_logic/shared_logic.dart';
import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/config/cq_development_access.dart';
import 'package:fyp/core/di/mobile_api_client.dart';
import 'package:fyp/features/assessment/presentation/cq_error_message.dart';

final cqRepositoryProvider = Provider<ApiCustomerQuestionnaireRepository>(
  (ref) => ApiCustomerQuestionnaireRepository(
    CqDevelopmentAccess.enabled
        ? MobileApiClient(
            bearer: () => CqDevelopmentAccess.bearer,
            baseUrl: CqDevelopmentAccess.apiBaseUrl,
          )
        : ServiceLocator.apiClient,
    allowIsolatedTesting: CqDevelopmentAccess.enabled,
  ),
);
final cqViewModelProvider = legacy.ChangeNotifierProvider.autoDispose
    .family<CqViewModel, String>(
      (ref, id) => CqViewModel(ref.watch(cqRepositoryProvider), id),
    );

/// Owns presentation state only. The server supplies every route and effective
/// answer; local preview drafts are never promoted to customer observations.
class CqViewModel extends ChangeNotifier {
  final ApiCustomerQuestionnaireRepository repository;
  final String sessionId;
  CqViewModel(this.repository, this.sessionId);
  CqSession? session;
  bool busy = false, withdrawn = false;
  String busyLabel = 'Working';
  String? error;
  final Set<String> selected = {};

  /// True only for a local change since the last authoritative view. Editing
  /// an already saved answer does not by itself make the draft unsaved.
  bool hasUnsavedSelection = false;
  Future<void> Function()? _retry;
  bool _disposed = false;
  bool _mustReload = false;
  static String requestId() {
    final r = Random.secure();
    final b = List<int>.generate(16, (_) => r.nextInt(256));
    b[6] = (b[6] & 15) | 64;
    b[8] = (b[8] & 63) | 128;
    final h = b.map((v) => v.toRadixString(16).padLeft(2, '0')).join();
    return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  void _set(CqSession s) {
    session = s;
    selected.clear();
    hasUnsavedSelection = false;
    final p = s.presentation;
    if (p != null) {
      final row = s.routing.firstWhere((r) => r['slot_id'] == p['slot_id']);
      final value = row['value'];
      if (value is List) selected.addAll(value.cast<String>());
      if (value is String) selected.add(value);
    }
  }

  /// Neutral wording for anything we cannot classify. Never derived from the
  /// server or the decoder.
  static const _genericError =
      'Something went wrong. Reload the saved session to continue.';

  Future<void> _run(
    Future<void> Function() operation, {
    String? answerSlotId,
    String label = 'Working',
  }) async {
    if (busy || _disposed) return;
    busy = true;
    busyLabel = label;
    error = null;
    _retry = operation;
    _notify();
    try {
      await operation();
      _retry = null;
    } on ConflictFailure catch (e) {
      logCqFailure('session operation', e);
      error = cqErrorMessage(e, fallback: _genericError);
      _mustReload = true;
      _retry = null;
    } on AppFailure catch (e) {
      // Includes ThrottledFailure; the mapper owns that wording. A refused
      // answer is the one case where the message can name the question: the
      // 422 body carries a rejection code but no slot, and the caller knows
      // which slot it submitted.
      logCqFailure('session operation', e);
      error = answerSlotId != null && cqIsAnswerRejection(e)
          ? cqAnswerRejectionMessage(answerSlotId, fallback: _genericError)
          : cqErrorMessage(e, fallback: _genericError);
    } on FormatException catch (e) {
      // Decoder text such as "Unexpected character at offset 812" is never
      // shown; it goes to the debug log only.
      logCqFailure('session response parse', e);
      error = cqParseErrorMessage(fallback: _genericError);
    } catch (e) {
      logCqFailure('session operation', e);
      error = _genericError;
    } finally {
      busy = false;
      _notify();
    }
  }

  Future<void> _presentNext() async {
    final s = session!;
    if (s.data['next_slot_id'] != null &&
        s.data['next_stimulus_kind'] == null) {
      _set(await repository.present(s));
    }
  }

  Future<void> load() => _run(() async {
    _set(await repository.read(sessionId, previous: session));
    _mustReload = false;
    await _presentNext();
  }, label: 'Loading your saved questionnaire');
  Future<void> retry() async {
    final action = _retry;
    if (_mustReload) {
      await load();
    } else if (action != null) {
      await _run(action);
    } else {
      await load();
    }
  }

  Future<void> consent() {
    final s = session!, id = requestId();
    return _run(() async {
      _set(await repository.consent(s, id));
      await _presentNext();
    });
  }

  Future<void> stimulus() {
    final s = session!;
    final acknowledgedKind = s.data['next_stimulus_kind'];
    return _run(() async {
      // Delivery has no client authority. On an uncertain response, reload
      // before retrying so a recorded delivery is not sent as a new revision.
      _set(await repository.read(s.id, previous: s));
      final current = session!;
      if (acknowledgedKind != null &&
          current.data['next_stimulus_kind'] == acknowledgedKind) {
        _set(
          await repository.deliverStimulus(
            current,
            current.data['next_stimulus_kind'] as String,
          ),
        );
      }
      await _presentNext();
    });
  }

  /// Only the separately authorized synthetic page bundles the context display.
  /// Every required version still uses the existing ordered backend delivery.
  List<String> get displayedSyntheticStimuli {
    final s = session;
    if (s == null || s.data['synthetic_execution'] != true) return const [];
    final next = s.data['next_stimulus_kind'];
    if (next == null) return const [];
    final authorized = (s.manifest['authorized_question_ids'] as List).toSet();
    final used = <String>{
      for (final q in s.manifest['questions'] as List)
        if (authorized.contains(q['id']))
          ...(q['stimulus_dependencies'] as List).cast<String>(),
    };
    final order = (s.manifest['stimulus_order'] as List)
        .cast<String>()
        .where(used.contains)
        .toList(growable: false);
    final start = order.indexOf(next as String);
    return start < 0 ? const [] : List<String>.unmodifiable(order.skip(start));
  }

  Future<void> acknowledgeDisplayedStimuli(List<String> displayed) {
    final s = session!, reviewed = List<String>.unmodifiable(displayed);
    return _run(() async {
      if (s.data['synthetic_execution'] != true ||
          reviewed.isEmpty ||
          reviewed.toSet().length != reviewed.length) {
        throw const FormatException(
          'A displayed synthetic information packet is required.',
        );
      }
      // Reconcile an uncertain response before retrying: committed deliveries
      // are retained, and each remaining version is delivered exactly in order.
      _set(await repository.read(s.id, previous: session));
      final next = session!.data['next_stimulus_kind'];
      if (next != null) {
        final start = reviewed.indexOf(next as String);
        if (start < 0) {
          throw const FormatException(
            'The required information changed. Reload the questionnaire.',
          );
        }
        for (final kind in reviewed.skip(start)) {
          if (session!.data['next_stimulus_kind'] != kind) {
            throw const FormatException(
              'The information order changed. Reload the questionnaire.',
            );
          }
          _set(await repository.deliverStimulus(session!, kind));
        }
      }
      await _presentNext();
    });
  }

  Map<String, dynamic>? get question {
    final p = session?.presentation;
    return p == null ? null : session!.question(p['slot_id'] as String);
  }

  void choose(String code) {
    if (busy || error != null) return;
    final q = question!;
    if ((q['type'] as String).startsWith('multi_select')) {
      if (selected.contains(code)) {
        selected.remove(code);
      } else {
        selected.add(code);
      }
    } else {
      selected
        ..clear()
        ..add(code);
    }
    hasUnsavedSelection = true;
    _notify();
  }

  Future<void> answer({bool skip = false}) {
    final s = session!, p = s.presentation!, q = question!, id = requestId();
    final Object? value = skip
        ? null
        : (q['type'] as String).startsWith('multi_select')
        ? selected.toList()
        : selected.firstOrNull;
    final body = {
      'request_id': id,
      'display_id': p['display_id'],
      'slot_id': p['slot_id'],
      'value': value,
    };
    return _run(() async {
      _set(
        await repository.answer(
          s,
          requestId: id,
          displayId: body['display_id'] as String,
          slotId: body['slot_id'] as String,
          value: value,
        ),
      );
      await _presentNext();
    }, answerSlotId: body['slot_id'] as String, label: 'Saving your answer');
  }

  Future<void> edit(String slot) => _run(() async {
    _set(await repository.present(session!, editSlotId: slot));
  });
  String? get previousAnsweredSlot {
    final s = session, current = session?.presentation?['slot_id'];
    if (s == null || current == null) return null;
    final delivered=s.data['answered_question_order'];
    if(delivered is List){
      return CqSession.previousDeliveredQuestion(delivered,s.routing,current as String);
    }
    final index = s.routing.indexWhere((r) => r['slot_id'] == current);
    for (var i = index - 1; i >= 0; i--) {
      final r = s.routing[i];
      if (r['verdict'] == 'SHOWN' && r['event_id'] != null) {
        return r['slot_id'] as String;
      }
    }
    return null;
  }

  Future<void> previous() async {
    final slot = previousAnsweredSlot;
    if (slot != null) await edit(slot);
  }

  /// Returns true only after the server's own view reports PAUSED. A failed
  /// pause leaves the caller on the current screen with the operation error.
  Future<bool> pause() async {
    final s = session!, id = requestId();
    var verified = false;
    await _run(() async {
      _set(await repository.pause(s, id));
      verified = session?.data['status'] == 'PAUSED';
    }, label: 'Pausing questionnaire');
    if (!verified && error == null) {
      error = 'The questionnaire could not be paused. Please try again.';
      _notify();
    }
    return verified;
  }

  /// Reuses the loaded session id and its existing resume transition. The
  /// backend view, not client intent, decides whether it is ACTIVE again.
  Future<bool> resume() async {
    final s = session!, id = requestId();
    var verified = false;
    await _run(() async {
      _set(await repository.resume(s, id));
      await _presentNext();
      verified = session?.data['status'] == 'ACTIVE';
    }, label: 'Resuming your saved questionnaire');
    if (!verified && error == null) {
      error = 'The questionnaire could not be resumed. Please try again.';
      _notify();
    }
    return verified;
  }

  Future<void> acknowledgeRendered(String displayId) {
    final s = session;
    if (s == null ||
        s.presentation?['display_id'] != displayId ||
        s.presentation?['rendered'] == true) {
      return Future.value();
    }
    return _run(() async {
      _set(await repository.rendered(s));
    });
  }

  Future<void> submit() {
    final s = session!, id = requestId();
    return _run(() async {
      _set(await repository.submit(s, id));
    }, label: 'Submitting your questionnaire');
  }

  Future<void> withdraw() {
    final s = session!, id = requestId();
    return _run(() async {
      await repository.withdraw(s, id);
      withdrawn = true;
      session = null;
      selected.clear();
    }, label: 'Recording your withdrawal');
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
