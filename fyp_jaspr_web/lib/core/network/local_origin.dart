/// Whether a host names the local machine.
///
/// This is a plain origin predicate, not an authorization decision. It lived in
/// `dev_auth_bypass.dart` until that module was removed (CP-02, 2026-11-30),
/// because one legitimate consumer — the synthetic-preview gate — needs to know
/// whether the page is being served from a development origin. Keeping the
/// check here means that consumer no longer has to import a bypass to get it.
///
/// Nothing in this file grants a session, a role or any authority: a caller may
/// only use it to decide whether a *development-only* surface is visible, and
/// the backend still verifies every protected request independently.
library;

bool isLocalDevHost(String host) {
  final h = host.toLowerCase();
  return h == 'localhost' || h == '127.0.0.1' || h == '::1' || h == '[::1]';
}
