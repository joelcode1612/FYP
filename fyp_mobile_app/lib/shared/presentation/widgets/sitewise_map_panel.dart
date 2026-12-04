// SITEWISE_REAL_PROPERTY_MAP_V1
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart' as fm;
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:fyp/core/theme/sitewise_theme.dart';

/// Real geographic preview using the listing's recorded coordinates.
/// The public MapPin contract and optional pin callback are unchanged.
class SitewiseMapPanel extends StatelessWidget {
  final List<MapPin> pins;
  final double height;
  final ValueChanged<MapPin>? onPinTap;

  const SitewiseMapPanel({
    super.key,
    required this.pins,
    this.height = 220,
    this.onPinTap,
  });

  @override
  Widget build(BuildContext context) {
    final valid = pins.where((pin) =>
        pin.latitude.isFinite && pin.longitude.isFinite &&
        pin.latitude.abs() <= 85.05112878 && pin.longitude.abs() <= 180 &&
        !(pin.latitude == 0 && pin.longitude == 0)).toList(growable: false);
    return SizedBox(
      height: height,
      width: double.infinity,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: valid.isEmpty
            ? ColoredBox(
                color: SitewiseColors.geoWash,
                child: Center(child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text('A confirmed map location is not available.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: SitewiseColors.muted)),
                )),
              )
            : _RealPropertyMap(
                // Coordinate changes reset the initial camera; ordinary parent
                // rebuilds keep the current map state and do not reload tiles.
                key: ValueKey(valid.map((p) =>
                  '${p.id}:${p.latitude}:${p.longitude}:${p.highlighted}').join('|')),
                pins: valid,
                onPinTap: onPinTap,
              ),
      ),
    );
  }
}

class _RealPropertyMap extends StatefulWidget {
  const _RealPropertyMap({super.key, required this.pins, this.onPinTap});
  final List<MapPin> pins;
  final ValueChanged<MapPin>? onPinTap;

  @override
  State<_RealPropertyMap> createState() => _RealPropertyMapState();
}

class _RealPropertyMapState extends State<_RealPropertyMap> {
  bool _tileError = false;
  int _attempt = 0;

  LatLng _point(MapPin p) => LatLng(p.latitude, p.longitude);

  void _reportTileError(int attempt) {
    if (!mounted || attempt != _attempt || _tileError) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && attempt == _attempt && !_tileError) {
        setState(() => _tileError = true);
      }
    });
  }

  Future<void> _openAttribution() async {
    try {
      final opened = await launchUrl(Uri.parse('https://www.openstreetmap.org/copyright'),
        mode: LaunchMode.externalApplication);
      if (opened || !mounted) return;
    } catch (_) {
      if (!mounted) return;
    }
    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
      const SnackBar(content: Text('Map attribution: openstreetmap.org/copyright')),
    );
  }

  @override
  Widget build(BuildContext context) {
    final focus = widget.pins.firstWhere((p) => p.highlighted,
      orElse: () => widget.pins.first);
    final points = widget.pins.map(_point).toList(growable: false);
    final multiple = widget.pins.any((p) =>
      p.latitude != focus.latitude || p.longitude != focus.longitude);
    final attempt = _attempt;
    return Stack(
      fit: StackFit.expand,
      children: [
        fm.FlutterMap(
          key: ValueKey(attempt),
          options: fm.MapOptions(
            initialCenter: _point(focus),
            initialZoom: 16,
            initialCameraFit: multiple ? fm.CameraFit.coordinates(
              coordinates: points, padding: const EdgeInsets.all(36), maxZoom: 16,
            ) : null,
            minZoom: 3,
            maxZoom: 19,
            backgroundColor: const Color(0xFFE8EEF4),
            // Keep the surrounding details page vertically scrollable.
            // Pinch and double-tap still zoom this compact map preview.
            interactionOptions: const fm.InteractionOptions(
              flags: fm.InteractiveFlag.pinchZoom | fm.InteractiveFlag.doubleTapZoom,
            ),
          ),
          children: [
            fm.TileLayer(
              urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
              userAgentPackageName: 'com.example.fyp',
              maxNativeZoom: 19,
              panBuffer: 0,
              errorTileCallback: (tile, error, stackTrace) => _reportTileError(attempt),
            ),
            fm.MarkerLayer(markers: [
              for (final pin in widget.pins)
                fm.Marker(
                  point: _point(pin),
                  width: 48,
                  height: 48,
                  alignment: Alignment.topCenter,
                  child: Semantics(
                    label: pin.label,
                    button: widget.onPinTap != null,
                    child: Tooltip(
                      message: pin.label,
                      child: GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTap: widget.onPinTap == null ? null : () => widget.onPinTap!(pin),
                        child: Icon(Icons.location_on,
                          color: pin.highlighted ? SitewiseColors.danger : SitewiseColors.action,
                          size: pin.highlighted ? 42 : 32),
                      ),
                    ),
                  ),
                ),
            ]),
          ],
        ),
        Positioned(
          bottom: 0, right: 0,
          child: Material(
            color: Colors.white,
            borderRadius: const BorderRadius.only(topLeft: Radius.circular(8)),
            child: InkWell(
              onTap: _openAttribution,
              child: const Padding(
                padding: EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                child: Text('© OpenStreetMap contributors',
                  style: TextStyle(fontSize: 11, color: Color(0xFF334155))),
              ),
            ),
          ),
        ),
        if (_tileError)
          Positioned(
            top: 8, left: 8, right: 8,
            child: Material(
              color: Colors.white,
              borderRadius: BorderRadius.circular(10),
              child: Padding(
                padding: const EdgeInsets.only(left: 12, right: 4),
                child: Row(children: [
                  const Expanded(child: Text('Some map tiles could not load.',
                    style: TextStyle(fontSize: 13, color: Color(0xFF334155)))),
                  TextButton(onPressed: () => setState(() {
                    _tileError = false;
                    _attempt++;
                  }), child: const Text('Retry')),
                ]),
              ),
            ),
          ),
      ],
    );
  }
}

class MapPin {
  final String id;
  final String label;
  final double latitude;
  final double longitude;
  final bool highlighted;

  const MapPin({
    required this.id,
    required this.label,
    required this.latitude,
    required this.longitude,
    this.highlighted = false,
  });
}
