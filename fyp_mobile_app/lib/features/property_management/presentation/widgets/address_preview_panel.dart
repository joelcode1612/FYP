import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:latlong2/latlong.dart';
import 'package:shared_logic/shared_logic.dart';

/// Address status and scroll-safe location preview for Add Property.
class AddressPreviewPanel extends StatelessWidget {
  const AddressPreviewPanel({
    super.key,
    required this.status,
    required this.pending,
    required this.verified,
    required this.locationAvailable,
    required this.confirmed,
    required this.retry,
    this.preview,
    this.formattedAddress,
    this.errorText,
    this.onVerify,
    this.mapHeight = 160,
  });

  final String status;
  final bool pending;
  final bool verified;
  final bool locationAvailable;
  final bool confirmed;
  final bool retry;
  final AddressPreview? preview;
  final String? formattedAddress;
  final String? errorText;
  final VoidCallback? onVerify;

  /// Compact height for the Review step's read-before-save preview.
  final double mapHeight;

  @override
  Widget build(BuildContext context) {
    final data = preview;
    final precision = locationAvailable ? data?.precision : null;
    final failed = errorText != null && !pending && !verified;
    final accent = verified
        ? SitewiseM3.green
        : failed
        ? const Color(0xFFB42318)
        : pending
        ? SitewiseM3.primary
        : SitewiseM3.muted;
    final icon = verified
        ? Icons.check_circle_outline_rounded
        : failed
        ? Icons.warning_amber_rounded
        : pending
        ? Icons.autorenew_rounded
        : Icons.place_outlined;
    final hasMap = locationAvailable && data != null && data.hasLocation;
    final coordinates = hasMap
        ? '${data.latitude!.toStringAsFixed(4)}, '
              '${data.longitude!.toStringAsFixed(4)}'
        : null;
    return Container(
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFFDCE2EC)),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 11, 12, 11),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Container(
                  width: 26,
                  height: 26,
                  decoration: BoxDecoration(
                    color: verified
                        ? SitewiseM3.greenWash
                        : failed
                        ? const Color(0xFFFFF4F3)
                        : const Color(0xFFEFF5FF),
                    shape: BoxShape.circle,
                  ),
                  child: Icon(icon, size: 15, color: accent),
                ),
                const SizedBox(width: 9),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Semantics(
                        liveRegion: true,
                        child: Text(
                          status,
                          style: TextStyle(
                            color: verified
                                ? const Color(0xFF0B5C46)
                                : SitewiseM3.ink,
                            fontSize: 12,
                            height: 1.35,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      if (errorText case final String message) ...<Widget>[
                        const SizedBox(height: 2),
                        Text(
                          message,
                          style: const TextStyle(
                            color: Color(0xFF6B7A90),
                            fontSize: 10.5,
                            height: 1.45,
                          ),
                        ),
                      ],
                      if (formattedAddress case final String address) ...<Widget>[
                        const SizedBox(height: 2),
                        Text(
                          address,
                          style: const TextStyle(
                            color: Color(0xFF6B7A90),
                            fontSize: 10.5,
                            height: 1.45,
                          ),
                        ),
                      ],
                      if (precision case final String value) ...<Widget>[
                        const SizedBox(height: 2),
                        Text(
                          'Location confidence: $value',
                          style: const TextStyle(
                            color: Color(0xFF6B7A90),
                            fontSize: 10.5,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
          if (pending)
            const LinearProgressIndicator(
              minHeight: 3,
              backgroundColor: Color(0xFFE7EAF0),
            ),
          if (hasMap)
            SizedBox(
              height: mapHeight,
              child: IgnorePointer(child: _buildMap(data, interactive: false)),
            ),
          if (hasMap || onVerify != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 8, 8),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        if (coordinates != null)
                          Text(
                            coordinates,
                            style: const TextStyle(
                              color: SitewiseM3.ink,
                              fontSize: 10.5,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        if (confirmed)
                          const Text(
                            'Location confirmed',
                            style: TextStyle(
                              color: SitewiseM3.green,
                              fontSize: 10,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        if (hasMap)
                          const Text(
                            'Map data © OpenStreetMap contributors.',
                            style: TextStyle(
                              fontSize: 9,
                              color: SitewiseM3.muted,
                            ),
                          ),
                      ],
                    ),
                  ),
                  if (hasMap)
                    IconButton(
                      tooltip: 'Open full map',
                      onPressed: () => _openFullMap(context, data),
                      visualDensity: VisualDensity.compact,
                      icon: const Icon(
                        Icons.open_in_full_rounded,
                        size: 16,
                        color: SitewiseM3.muted,
                      ),
                    ),
                  if (onVerify != null)
                    TextButton(
                      onPressed: onVerify,
                      style: TextButton.styleFrom(
                        minimumSize: const Size(0, 36),
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        foregroundColor: SitewiseM3.primary,
                      ),
                      child: Text(
                        retry ? 'Retry verification' : 'Verify again',
                        style: const TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  static const _attribution = Text(
    'Map data © OpenStreetMap contributors.',
    style: TextStyle(fontSize: 11, color: SitewiseM3.muted),
  );

  void _openFullMap(BuildContext context, AddressPreview data) {
    Navigator.of(context).push<void>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (context) => Scaffold(
          appBar: AppBar(title: const Text('Property location')),
          body: _buildMap(data, interactive: true),
          bottomNavigationBar: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [Text(data.formattedAddress!), _attribution],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildMap(AddressPreview data, {required bool interactive}) {
    final LatLng point = LatLng(data.latitude!, data.longitude!);
    // Keyed on the point so a fresh match recentres deterministically.
    return FlutterMap(
      key: ValueKey<LatLng>(point),
      options: MapOptions(
        initialCenter: point,
        initialZoom: 16,
        interactionOptions: InteractionOptions(
          flags: interactive
              ? InteractiveFlag.drag |
                    InteractiveFlag.pinchZoom |
                    InteractiveFlag.doubleTapZoom |
                    InteractiveFlag.scrollWheelZoom
              : InteractiveFlag.none,
        ),
      ),
      children: <Widget>[
        TileLayer(
          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
          userAgentPackageName: 'app.sitewise.fyp',
        ),
        MarkerLayer(
          markers: <Marker>[
            Marker(
              width: 36,
              height: 46,
              point: point,
              alignment: Alignment.topCenter,
              child: const Icon(
                Icons.location_on,
                size: 36,
                color: SitewiseM3.primary,
              ),
            ),
          ],
        ),
      ],
    );
  }
}
