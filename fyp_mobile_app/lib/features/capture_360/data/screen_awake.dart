import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Dart caller for the existing Android `adaptive360/screen` platform
/// channel (see `MainActivity.kt`): the capture flow's ONLY screen-awake
/// mechanism. `setKeepScreenOn` toggles the window's `FLAG_KEEP_SCREEN_ON`,
/// which keeps the display awake while the activity is visible and has no
/// effect in the background — so acquiring once at capture start and
/// releasing at completion, cancellation, or disposal is the whole
/// lifecycle. No new package is introduced.
class ScreenAwake {
  ScreenAwake._();

  static const MethodChannel _channel = MethodChannel('adaptive360/screen');

  /// Whether this isolate currently holds the screen-awake request.
  /// Idempotent bookkeeping: repeated [keepOn] calls send nothing, and
  /// [reassert] after an app-lifecycle resume re-sends only when held.
  static bool _requested = false;

  /// Keeps the screen awake during active capture. Failures (unsupported
  /// platform, test VM, engine teardown) are logged and swallowed: a
  /// screen-timeout is an annoyance, never a capture defect.
  static Future<void> keepOn() async {
    if (_requested) return;
    try {
      await _channel.invokeMethod<void>('setKeepScreenOn', true);
      _requested = true;
    } on PlatformException catch (error) {
      debugPrint('ScreenAwake: setKeepScreenOn failed: $error');
    } on MissingPluginException {
      debugPrint('ScreenAwake: platform channel unavailable');
    }
  }

  /// Releases the screen-awake request — on completion, cancellation, or
  /// disposal of the capture flow.
  static Future<void> allowSleep() async {
    if (!_requested) return;
    _requested = false;
    try {
      await _channel.invokeMethod<void>('setKeepScreenOn', false);
    } on PlatformException catch (error) {
      debugPrint('ScreenAwake: clearKeepScreenOn failed: $error');
    } on MissingPluginException {
      debugPrint('ScreenAwake: platform channel unavailable');
    }
  }

  /// Re-asserts the flag after an app-lifecycle resume while capture is
  /// still active. The Android window flag survives a pause/resume by
  /// design; this is a defensive re-send, not a second mechanism.
  static Future<void> reassert() async {
    if (!_requested) return;
    try {
      await _channel.invokeMethod<void>('setKeepScreenOn', true);
    } on PlatformException catch (error) {
      debugPrint('ScreenAwake: reassert failed: $error');
    } on MissingPluginException {
      debugPrint('ScreenAwake: platform channel unavailable');
    }
  }
}
