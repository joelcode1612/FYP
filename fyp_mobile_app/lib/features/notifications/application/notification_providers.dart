import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:fyp/core/di/service_locator.dart';

final unreadNotificationsProvider = FutureProvider<int>(
  (ref) => ServiceLocator.notifications.unreadCount(),
);
