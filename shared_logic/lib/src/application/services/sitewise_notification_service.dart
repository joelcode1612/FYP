import '../../domain/entities/sitewise_notification.dart';
import '../../domain/repositories/sitewise_notification_repository.dart';

class SitewiseNotificationService {
  final SitewiseNotificationRepository repository;
  const SitewiseNotificationService(this.repository);

  Future<List<SitewiseNotification>> notifications({int limit = 50}) =>
      repository.notifications(limit: limit);
  Future<int> unreadCount() => repository.unreadCount();
  Future<int> markRead(String id) => repository.markRead(id);
  Future<int> markAllRead() => repository.markAllRead();
}
