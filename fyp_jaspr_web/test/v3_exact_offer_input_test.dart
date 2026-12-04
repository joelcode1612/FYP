import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

/// The exact offer is the stimulus O03 (Price Acceptability) measures.
/// Changing the declared service formats must not silently destroy the other
/// terms the owner entered; only a genuinely incompatible `fulfil` may go.
void main() {
  Map<String, dynamic> completeOffer() => {
    'products': ['Bread and pastries'],
    'services': ['Delivery', 'Takeaway'],
    'features': ['Advance ordering', 'Quick collection'],
    'occasion': 'Social visit',
    'exact': 'YES',
    'product': 'Flat White',
    'portion': '12 oz',
    'price': '12.00',
    'fulfil': 'Takeaway',
    'charges': 'All charges included',
  };

  test('adding a service keeps a valid exact offer intact', () {
    final original = completeOffer();
    final next = reconcileV3OfferAfterServiceChange({
      ...original,
      'services': ['Delivery', 'Takeaway', 'Dine-in'],
    });
    expect(next['exact'], 'YES');
    expect(next['fulfil'], 'Takeaway');
    expect(next['features'], ['Advance ordering', 'Quick collection']);
    expect(next['product'], 'Flat White');
    expect(next['portion'], '12 oz');
    expect(next['price'], '12.00');
    expect(next['charges'], 'All charges included');
    // The caller's map is never mutated.
    expect(original['services'], ['Delivery', 'Takeaway']);
  });

  test('removing the declared service invalidates only fulfil and exact', () {
    final next = reconcileV3OfferAfterServiceChange({
      ...completeOffer(),
      'services': ['Dine-in'],
    });
    expect(next.containsKey('fulfil'), isFalse);
    expect(next['exact'], 'NO');
    // Independent context and the rest of the offer survive.
    expect(next['features'], ['Advance ordering', 'Quick collection']);
    expect(next['product'], 'Flat White');
    expect(next['portion'], '12 oz');
    expect(next['price'], '12.00');
    expect(next['charges'], 'All charges included');
  });

  test('an offer without fulfil is not reset by a service edit', () {
    final values = completeOffer()..remove('fulfil');
    final next = reconcileV3OfferAfterServiceChange({
      ...values,
      'services': ['Dine-in'],
    });
    expect(next['exact'], 'YES');
    expect(next['features'], values['features']);
    expect(next['product'], values['product']);
  });
}
