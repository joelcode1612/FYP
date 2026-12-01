/// Presentation only. These groups do not define questions, options,
/// requiredness or a new instrument. Unknown versions retain their own editor.
class M2PresentationGroup {
  final String id;
  final String title;
  final List<String> itemKeys;

  const M2PresentationGroup(this.id, this.title, this.itemKeys);
}

List<M2PresentationGroup> m2PresentationGroups(
  String? instrumentVersion,
  Iterable<String> itemKeys,
) {
  if (instrumentVersion == 'M2V3-RESTORED-06c074e10dc6') {
    final available = itemKeys.toSet();
    const restored = [
      M2PresentationGroup('fixed', 'Business questions', [
        'F1',
        'F2',
        'F3',
        'F4',
        'F5',
      ]),
      M2PresentationGroup('adaptive', 'Adaptive follow-up', [
        'A1',
        'A2',
        'A3',
        'A5',
        'A4',
        'A6',
      ]),
      M2PresentationGroup('diagnostic', 'Strategy evidence', ['D1']),
      M2PresentationGroup('details', 'Supporting business details (optional)', ['V3_DETAILS']),
      M2PresentationGroup('setup', 'Monthly rental limit (optional)', ['V3_SETUP']),
    ];
    return [
      for (final group in restored)
        if (group.itemKeys.any(available.contains))
          M2PresentationGroup(
            group.id,
            group.title,
            group.itemKeys.where(available.contains).toList(),
          ),
    ];
  }
  if (instrumentVersion != 'M2V2-20261122-1') return const [];
  final available = itemKeys.toSet();
  const definitions = [
    M2PresentationGroup('location', 'Location', ['M2V2-01']),
    M2PresentationGroup('service', 'Service arrangements', [
      'M2V2-02',
      'M2V2-15',
    ]),
    M2PresentationGroup('products', 'Products', ['M2V2-03', 'M2V2-13']),
    M2PresentationGroup('customers', 'Intended customers', [
      'M2V2-04',
      'M2V2-05',
      'M2V2-17',
    ]),
    M2PresentationGroup('concept', 'Business concept', ['M2V2-06', 'M2V2-12']),
    M2PresentationGroup('occasion', 'Purchasing occasion', ['M2V2-07']),
    M2PresentationGroup('offer', 'Specific priced offer', ['M2V2-14']),
    M2PresentationGroup('features', 'Customer-facing features', ['M2V2-16']),
    M2PresentationGroup('development', 'Development stage', ['M2V2-19']),
    M2PresentationGroup('evidence', 'Evidence and research preparation', [
      'M2V2-08',
      'M2V2-09',
      'M2V2-10',
      'M2V2-11',
      'M2V2-18',
    ]),
  ];
  final groups = [
    for (final group in definitions)
      if (group.itemKeys.any(available.contains))
        M2PresentationGroup(
          group.id,
          group.title,
          group.itemKeys.where(available.contains).toList(),
        ),
  ];
  // Fail visibly rather than dropping a server-returned declaration if an
  // unexpected item appears in this version.
  final mapped = groups.expand((group) => group.itemKeys).toSet();
  final remaining = available.difference(mapped).toList();
  if (remaining.isNotEmpty) {
    groups.add(M2PresentationGroup('other', 'Other declarations', remaining));
  }
  return groups;
}
