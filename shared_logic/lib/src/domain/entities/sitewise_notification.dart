/// One persisted notification addressed to the currently authenticated user.
class SitewiseNotification {
  final String id;
  final int? propertyId;
  final int? assignmentId;
  final String eventType;
  final String title;
  final String message;
  final String? propertyName;
  final String? rejectedComponent;
  final String actionType;
  final bool isRead;
  final DateTime createdAt;

  const SitewiseNotification({
    required this.id,
    required this.eventType,
    required this.title,
    required this.message,
    required this.actionType,
    required this.isRead,
    required this.createdAt,
    this.propertyId,
    this.assignmentId,
    this.propertyName,
    this.rejectedComponent,
  });

  factory SitewiseNotification.fromJson(Map<String, dynamic> json) =>
      SitewiseNotification(
        id: '${json['id'] ?? ''}',
        propertyId: _int(json['property_id']),
        assignmentId: _int(json['assignment_id']),
        eventType: '${json['event_type'] ?? ''}',
        title: '${json['title'] ?? 'SiteWise update'}',
        message: '${json['message'] ?? ''}',
        propertyName: json['property_name']?.toString(),
        rejectedComponent: json['rejected_component']?.toString(),
        actionType: '${json['action_type'] ?? 'view_property'}',
        isRead: json['is_read'] == true,
        createdAt: DateTime.tryParse('${json['created_at'] ?? ''}') ??
            DateTime.fromMillisecondsSinceEpoch(0),
      );

  static int? _int(dynamic value) => value is int ? value : int.tryParse('$value');
}
