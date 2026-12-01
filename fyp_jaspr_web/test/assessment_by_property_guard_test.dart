import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';

/// Regression for the assessment initialization 404.
///
/// The workspace page used to read `?id=` unconditionally, so the listing
/// (`/entrepreneur/assessments`, no `?id=`) and the standalone report route
/// (`/entrepreneur/assessment-report?assessment=…`, which deliberately passes no
/// property) both opened with an empty identifier. `byProperty('')` then
/// interpolated it straight into the path and the browser issued
/// `GET /api/v1/assessments/by-property/`, which the backend answers 404 — a
/// response the page had to render as "this assessment is missing" for a
/// property that was never named.
///
/// Two things changed. The page no longer asks for a property it does not have,
/// and this guard means no caller can ask by accident: a blank identifier is
/// refused locally, before a request is built.
void main() {
  const api = AssessmentApi();

  test('an empty property id is refused without a request', () async {
    final result = await api.byProperty('');

    expect(result.ok, isFalse);
    expect(result.value, isNull);
    expect(result.failure?.code, 'invalid_property_id');
    // No status: the request was never made, so there is no HTTP answer to
    // report. The code is this client's own discriminator.
    expect(result.failure?.status, isNull);
    expect(result.failure?.message, isNotEmpty);
  });

  test('a whitespace-only property id is refused too', () async {
    // `?id=%20` trims to nothing; it is as unusable as an absent id and must
    // not become a path segment that names no property.
    for (final blank in const [' ', '   ', '\t', '\n  ']) {
      final result = await api.byProperty(blank);
      expect(result.ok, isFalse, reason: 'id ${blank.codeUnits}');
      expect(result.failure?.code, 'invalid_property_id');
    }
  });

  test('the refusal is a value, not a thrown error', () async {
    // Callers branch on `ApiResult`, exactly as they do for a 404 from the
    // server, so the guard cannot change the shape of the contract.
    final result = await api.byProperty('');
    expect(result, isA<ApiResult<AssessmentRecord?>>());
    expect(result.failure, isA<AssessmentFailure>());
  });
}
