/// The one place a stage key becomes a name a reader recognises.
///
/// The backend's stage keys are the contract (`location_evidence`,
/// `ai_explanation`, …) and must not be reworded on the wire. But the keys are
/// internal names, and two surfaces were printing them at readers: the journey
/// stepper labelled the step "Business review and research goals", while the
/// blocker sentence for the next stage said "Complete the location evidence
/// stage first" — the same step, two vocabularies, one of them meaningless.
///
/// Every reader-facing mention of a stage goes through [stageDisplayLabel] or
/// [stageHeading], so renaming a step changes the stepper, the breadcrumb, the
/// step heading and every "complete X first" sentence together.
///
/// Lives in `application/` because both presentation components and the reason
/// copy need it, and presentation may not be imported from application.
library;

/// Short names, for navigation: the journey stepper, stage-transition buttons
/// and any compact list.
///
/// Owner instruction 2026-11-30: these name what each checkpoint is about, not
/// the original wire names. Terminology only — the stage keys, the completion
/// predicates, the authorization requirements and the publication controls are
/// untouched.
const Map<String, String> stageLabels = {
  'select_property': 'Property Selection',
  'business_requirements': 'Business Description',
  'location_evidence': 'Research Objectives',
  'ai_explanation': 'Question Development',
  'assessment_report': 'Questionnaire Publication',
};

/// Long names, for page and panel headings.
///
/// Two stages read differently at heading size than in a stepper (a step button
/// cannot carry "Questionnaire Preview & Publication"), so the long form is a
/// separate map rather than a suffix. Both forms describe the same checkpoint
/// and both come from here, so a rename cannot split them.
const Map<String, String> stageHeadings = {
  'select_property': 'Property Selection',
  'business_requirements': 'Business Description',
  'location_evidence': 'Business Review & Research Objectives',
  'ai_explanation': 'Questionnaire Development',
  'assessment_report': 'Questionnaire Preview & Publication',
};

/// The short label for [key], falling back to the server's own label.
///
/// The fallback matters: a stage added on the server before this build knows
/// about it still gets a name from the payload instead of a raw key or a blank.
String stageDisplayLabel(String key, String serverLabel) =>
    stageLabels[key] ?? serverLabel;

/// The heading for [key], falling back to the short label and then the server's.
String stageHeading(String key, [String? serverLabel]) =>
    stageHeadings[key] ?? stageLabels[key] ?? serverLabel ?? key;

/// The short label for [key] alone, or null when this build has no name for it.
String? stageLabel(String? key) => key == null ? null : stageLabels[key];
