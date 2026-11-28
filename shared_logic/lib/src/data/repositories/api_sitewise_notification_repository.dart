import '../../core/network/api_client.dart';
import '../../domain/entities/sitewise_notification.dart';
import '../../domain/repositories/sitewise_notification_repository.dart';

/// Authenticated API adapter; the server always derives the recipient from
/// the bearer identity and never accepts a user id from this client.
class ApiSitewiseNotificationRepository
    implements SitewiseNotificationRepository {
  final ApiClient client;
  const ApiSitewiseNotificationRepository(this.client);

  @override
  Future<List<SitewiseNotification>> notifications({int limit = 50}) async {
    final response = await client.get('/api/v1/notifications', query: {
      'limit': '$limit',
    });
    final rows = response['notifications'];
    if (rows is! List) return const [];
    return [
      for (final row in rows)
        if (row is Map<String, dynamic>) SitewiseNotification.fromJson(row),
    ];
  }

  @override
  Future<int> unreadCount() async {
    final response = await client.get('/api/v1/notifications/unread-count');
    final value = response['unread_count'];
    return value is int ? value : int.tryParse('$value') ?? 0;
  }

  @override
  Future<int> markRead(String id) async {
    final response = await client.post('/api/v1/notifications/$id/read', const {});
    final value = response['unread_count'];
    return value is int ? value : int.tryParse('$value') ?? 0;
  }

  @override
  Future<int> markAllRead() async {
    final response = await client.post('/api/v1/notifications/read-all', const {});
    final value = response['unread_count'];
    return value is int ? value : int.tryParse('$value') ?? 0;
  }
}
