import '../entities/sitewise_notification.dart';

abstract interface class SitewiseNotificationRepository {
  Future<List<SitewiseNotification>> notifications({int limit = 50});
  Future<int> unreadCount();
  Future<int> markRead(String id);
  Future<int> markAllRead();
}
