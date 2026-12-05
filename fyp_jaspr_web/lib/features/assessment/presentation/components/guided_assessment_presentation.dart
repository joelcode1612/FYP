/// Presentation-only copy for the guided Business Description questionnaire.
///
/// Nothing here defines a question, option, requiredness or routing rule. Every
/// label below is friendly display copy over the authoritative instrument stem
/// and option VALUES returned by the backend; the stored answer stays exactly
/// what the server declared. Unknown keys fall back to the server's own text.
library;

const _friendlyHeadings = <String, String>{
  'F1': "What's your business experience?",
  'F2': 'What would you like to open?',
  'F3': 'Who do you mainly want to serve?',
  'F4': 'How much would a customer spend per visit?',
  'F5': 'What have you done so far?',
  'A1': 'Is your rental budget flexible?',
  'A2': "What's holding back your business decision?",
  'A3': 'How will your business stand out?',
  'A4': 'What makes you think customers will buy here?',
  'A5': 'How will customers get to your business?',
  'A6': 'How did you decide your expected spending range?',
  'D1': 'Have customers confirmed your competitive advantage?',
  // M2V2 headings are presentation copy over the instrument's own stems. The
  // authoritative question text is still shown in the original-wording
  // disclosure and every answer value comes from the server.
  'M2V2-01': 'Which area are you considering?',
  'M2V2-02': 'How will you serve customers?',
  'M2V2-03': 'Which products will you offer?',
  'M2V2-04': 'Who are your intended customers?',
  'M2V2-05': 'Who is your main customer group?',
  'M2V2-06': 'What will your concept focus on?',
  'M2V2-07': 'When will customers visit?',
  'M2V2-08': 'What information have you used?',
  'M2V2-09': 'What would you like to investigate?',
  'M2V2-10': 'What should you investigate first?',
  'M2V2-11': 'Where are you with this research?',
  'M2V2-12': 'Confirm your concept card',
  'M2V2-13': 'List your planned products',
  'M2V2-14': 'Do you have a specific offer?',
  'M2V2-15': 'Which service formats will you offer?',
  'M2V2-16': 'Which features will you provide?',
  'M2V2-17': 'Describe your customer groups',
  'M2V2-18': 'Do you have a customer hypothesis?',
  'M2V2-19': 'What stage is your business at?',
};

const _optionHints = <String, String>{
  'F2:Café': 'Coffee, drinks and light meals.',
  'F2:Restaurant': 'Main meals and dining.',
  'F2:Fast food': 'Quick-service meals.',
  'F2:Bakery, dessert or beverage shop': 'Bread, desserts or drinks.',
  'F2:Not decided': 'Still exploring your options.',
  'F4:Not decided': "You can revisit this later.",
  'F5:None yet': "That's fine — this helps us understand your stage.",
};

const _optionIcons = <String, String>{
  'F2:Café': 'local_cafe',
  'F2:Restaurant': 'restaurant',
  'F2:Fast food': 'fastfood',
  'F2:Bakery, dessert or beverage shop': 'bakery_dining',
  'F2:Not decided': 'help_outline',
  'F1': 'work_history',
  'F2': 'storefront',
  'F3': 'groups',
  'F4': 'payments',
  'F5': 'task_alt',
  'A1': 'payments',
  'A2': 'lightbulb_outline',
  'A3': 'trending_up',
  'A4': 'insights',
  'A5': 'directions_walk',
  'A6': 'price_check',
  'D1': 'verified_user',
};

/// A key is a main question (F1–F5, A1–A6, D1), not a supplementary field.
bool guidedIsMainQuestion(String key) =>
    RegExp(r'^[FAD]\d+$').hasMatch(key) ||
    RegExp(r'^M2V2-\d+$').hasMatch(key);

String guidedHeading(String key, String authoritative) =>
    _friendlyHeadings[key] ?? authoritative;

String guidedCategory(String key) {
  if (key.startsWith('F')) return 'Business basics';
  if (key.startsWith('A')) return 'Follow-up question';
  if (key.startsWith('D')) return 'Strategy evidence';
  if (key.startsWith('M2V2-')) return 'Business details';
  return 'Supporting details';
}

/// An optional one-line explanation under the friendly heading. The
/// authoritative stem is always shown separately in the original-wording
/// disclosure, so this copy never replaces the instrument question.
String? guidedQuestionHint(String key) => switch (key) {
  'F2' => 'Choose the type of food or drink business you are planning.',
  'F3' => 'Think about who will visit most often.',
  'F4' => 'An approximate range is enough at this stage.',
  'F5' => 'Select everything you have already completed.',
  'M2V2-02' => 'Choose the way you currently plan to serve customers.',
  'M2V2-14' => 'An exact priced offer is optional; you can leave it out.',
  _ => null,
};

String guidedIcon(String key, [String? code]) {
  if (code != null && _optionIcons.containsKey('$key:$code')) {
    return _optionIcons['$key:$code']!;
  }
  return _optionIcons[key] ?? 'help_outline';
}

/// The icon for one specific choice, or null when the choice has none.
///
/// A question-level icon (`F1` → `work_history`) repeats identically beside
/// every option, so it carries no information and only adds noise to a list the
/// respondent is trying to read. Icons are therefore drawn per choice and only
/// where the mapping actually distinguishes one choice from another.
String? guidedOptionIcon(String key, String? code) {
  if (code == null) return null;
  return _optionIcons['$key:$code'];
}

/// A short neutral description where it helps; null means show none.
String? guidedOptionHint(String key, String code) =>
    _optionHints['$key:$code'];
