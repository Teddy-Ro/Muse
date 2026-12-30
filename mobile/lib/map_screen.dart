import 'dart:async';
import 'dart:math' as math;
import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';
import 'visuals.dart';

const _mapRed = Color(0xfff34658);
const _mapPanel = Color(0xee19191d);
const _mapCard = Color(0xff121215);
const _worldWidth = 1400.0;
const _worldHeight = 680.0;
const _worldCenter = Offset(_worldWidth / 2, _worldHeight / 2);
const _nodeDiameter = 82.0;
const _nodeRadius = _nodeDiameter / 2;

const _mapModes = [
  ('mix', 'Flow', 'audio-lines'),
  ('new', 'Discover', 'compass'),
  ('forgotten', 'Forgotten', 'history'),
  ('venture', 'Explore', 'orbit'),
];

class MapScreen extends StatefulWidget {
  final Session session;
  final VoidCallback openListen;
  final VoidCallback openQueue;
  final ValueChanged<Track> more;

  const MapScreen(
    this.session, {
    super.key,
    required this.openListen,
    required this.openQueue,
    required this.more,
  });

  @override
  State<MapScreen> createState() => _MapScreenState();
}

class _MapDrag {
  final int pointerId;
  final Offset startScreen;
  final Offset startPan;
  final Offset startWorld;
  Offset lastWorld;
  final int? startNodeId;
  final bool trace;
  bool moved = false;
  int? lastHit;

  _MapDrag({
    required this.pointerId,
    required this.startScreen,
    required this.startPan,
    required this.startWorld,
    required this.startNodeId,
    required this.trace,
  }) : lastWorld = startWorld;
}

class _MapScreenState extends State<MapScreen> {
  final _searchCtrl = TextEditingController();
  final Map<int, Offset> _pointers = {};
  List<MapNode> _nodes = const [];
  List<MapRegion> _regions = const [];
  List<int> _routeIds = [];
  String _mode = 'mix';
  int _artistLimit = 2;
  String _query = '';
  bool _searchOpen = false;
  bool _drawingMode = false;
  bool _loading = false;
  String? _error;
  bool _centeredOnce = false;
  int? _lastCurrentId;
  int _fetchGen = 0;

  // Viewport transform state
  Size _viewport = Size.zero;
  double _zoom = 1.0;
  Offset _pan = Offset.zero;

  // Gesture state
  _MapDrag? _drag;
  Offset? _tailWorld;
  double? _pinchBaseDist;
  double? _pinchBaseZoom;
  Offset? _pinchLastFocal;

  Session get session => widget.session;

  @override
  void initState() {
    super.initState();
    _mode = session.mode;
    _lastCurrentId = session.current?.id;
    session.addListener(_onSessionChanged);
    _syncRouteFromQueue();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_refreshMap(mode: _mode, centerAfter: true));
    });
  }

  @override
  void dispose() {
    session.removeListener(_onSessionChanged);
    _searchCtrl.dispose();
    super.dispose();
  }

  void _onSessionChanged() {
    final curId = session.current?.id;
    if (curId != _lastCurrentId) {
      _lastCurrentId = curId;
      if (curId != null && _routeIds.contains(curId)) {
        setState(() {
          _routeIds = _routeIds.where((id) => id != curId).toList();
        });
      } else if (mounted) {
        setState(() {});
      }
    } else if (mounted) {
      setState(() {});
    }
  }

  void _syncRouteFromQueue() {
    if (session.queue.isEmpty) return;
    final curId = session.current?.id;
    final existing = <int>[];
    for (int i = session.index + 1; i < session.queue.length; i++) {
      final entry = session.queue[i];
      if ((entry.from == 'Map' || entry.from == 'Карта') &&
          entry.track.id != curId) {
        if (!existing.contains(entry.track.id)) existing.add(entry.track.id);
      } else if (existing.isNotEmpty) {
        break;
      }
    }
    if (existing.isNotEmpty) _routeIds = existing;
  }

  double get _baseScale {
    if (_viewport == Size.zero) return 0.7;
    final sx = _viewport.width / 620.0;
    final sy = math.max(320.0, _viewport.height - 80.0) / 760.0;
    return math.min(1.0, math.max(0.52, math.min(sx, sy)));
  }

  double get _scale => _baseScale * _zoom;

  Offset _worldToScreen(Offset world) =>
      Offset(_viewport.width / 2, _viewport.height / 2) +
      _pan +
      (world - _worldCenter) * _scale;

  Offset _screenToWorld(Offset screen) =>
      _worldCenter +
      (screen - Offset(_viewport.width / 2, _viewport.height / 2) - _pan) /
          _scale;

  Map<int, MapNode> get _nodeById => {for (final n in _nodes) n.track.id: n};

  List<MapNode> _visibleNodes() {
    final curId = session.current?.id;
    final q = _query.trim().toLowerCase();
    final artistCounts = <String, int>{};
    final out = <MapNode>[];
    final pinnedIds = <int>{?curId, ..._routeIds};
    for (final n in _nodes) {
      final id = n.track.id;
      if (pinnedIds.contains(id)) {
        out.add(n);
        artistCounts[n.track.artist] = (artistCounts[n.track.artist] ?? 0) + 1;
      }
    }
    for (final n in _nodes) {
      final id = n.track.id;
      if (pinnedIds.contains(id)) continue;
      if (q.isNotEmpty) {
        final hay = '${n.track.artist} ${n.track.title}'.toLowerCase();
        if (!hay.contains(q)) continue;
      }
      final count = artistCounts[n.track.artist] ?? 0;
      if (count >= _artistLimit) continue;
      artistCounts[n.track.artist] = count + 1;
      out.add(n);
    }
    return out;
  }

  bool get _hasSearchMatch {
    final q = _query.trim().toLowerCase();
    if (q.isEmpty) return true;
    for (final n in _nodes) {
      final hay = '${n.track.artist} ${n.track.title}'.toLowerCase();
      if (hay.contains(q)) return true;
    }
    return false;
  }

  List<MapNode> _collectPinned() {
    final byId = _nodeById;
    final result = <MapNode>[];
    final seen = <int>{};
    final curId = session.current?.id;
    if (curId != null && byId.containsKey(curId) && seen.add(curId)) {
      result.add(byId[curId]!);
    }
    for (final id in _routeIds) {
      final n = byId[id];
      if (n != null && seen.add(id)) {
        result.add(n);
      }
    }
    return result;
  }

  Future<void> _refreshMap({
    String? mode,
    bool centerAfter = false,
    bool showToast = false,
  }) async {
    final gen = ++_fetchGen;
    final targetMode = mode ?? _mode;
    final pinnedBefore = _collectPinned();
    final pinnedById = {for (final n in pinnedBefore) n.track.id: n};
    setState(() {
      _mode = targetMode;
      _loading = true;
      _error = null;
    });
    try {
      final res = await session.fetchWaveMap(
        mode: targetMode,
        currentId: session.current?.id,
        pinned: pinnedBefore,
        artistLimit: _artistLimit,
      );
      if (!mounted || gen != _fetchGen) return;

      // Preserve exact coordinates of pinned (current + route) nodes.
      final merged = <MapNode>[];
      final seen = <int>{};
      for (final p in pinnedBefore) {
        if (seen.add(p.track.id)) merged.add(p);
      }
      for (final n in res.nodes) {
        if (pinnedById.containsKey(n.track.id)) continue;
        if (seen.add(n.track.id)) merged.add(n);
      }

      setState(() {
        _nodes = merged;
        _regions = res.regions;
        _loading = false;
      });

      if (centerAfter || !_centeredOnce) {
        _centeredOnce = true;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _centerOnCurrent();
        });
      }
      if (showToast && mounted) {
        _toast('Map refreshed · route preserved');
      }
    } catch (e) {
      if (!mounted || gen != _fetchGen) return;
      setState(() {
        _loading = false;
        _error = e is MuseError ? e.message : 'Could not load map.';
      });
    }
  }

  void _toast(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(content: Text(text), duration: const Duration(seconds: 2)),
      );
  }

  void _centerOnWorld(Offset world) {
    setState(() {
      _pan = (_worldCenter - world) * _scale;
    });
  }

  void _centerOnCurrent() {
    final curId = session.current?.id;
    final byId = _nodeById;
    final node = curId != null ? byId[curId] : _nodes.firstOrNull;
    if (node != null) {
      _centerOnWorld(Offset(node.x, node.y));
    } else {
      setState(() => _pan = Offset.zero);
    }
  }

  void _resetZoom() {
    setState(() {
      _zoom = 1.0;
    });
    _centerOnCurrent();
  }

  void _magnify(double factor, {Offset? focalScreen}) {
    final oldZoom = _zoom;
    final nextZoom = (_zoom * factor).clamp(0.55, 2.5);
    if ((nextZoom - oldZoom).abs() < 0.0001) return;
    final center = Offset(_viewport.width / 2, _viewport.height / 2);
    final rel = (focalScreen ?? center) - center;
    setState(() {
      _zoom = nextZoom;
      _pan = rel + (_pan - rel) * (nextZoom / oldZoom);
    });
  }

  List<Track> _routeTracks() {
    final byId = _nodeById;
    return [for (final id in _routeIds) ?byId[id]?.track];
  }

  void _syncRouteToSession() {
    session.applyMapRoute(_routeTracks(), label: 'Map');
  }

  void _undoRoute() {
    if (_routeIds.isEmpty) return;
    setState(() {
      _routeIds = List<int>.of(_routeIds)..removeLast();
    });
    _syncRouteToSession();
  }

  void _clearRoute() {
    if (_routeIds.isEmpty) return;
    setState(() {
      _routeIds = [];
    });
    _syncRouteToSession();
  }

  int? _hitTestNode(Offset worldPos, List<MapNode> visible) {
    int? bestId;
    var bestDist = _nodeRadius + 8.0;
    for (final n in visible.reversed) {
      final d = (Offset(n.x, n.y) - worldPos).distance;
      if (d <= bestDist) {
        bestDist = d;
        bestId = n.track.id;
      }
    }
    return bestId;
  }

  void _traceSegment(Offset fromWorld, Offset toWorld, List<MapNode> visible) {
    final vx = toWorld.dx - fromWorld.dx;
    final vy = toWorld.dy - fromWorld.dy;
    final len2 = vx * vx + vy * vy;
    final hits = <(double, int)>[];
    const hitRadius = _nodeRadius + 4.0;

    for (final n in visible) {
      final t = len2 > 0.0001
          ? (((n.x - fromWorld.dx) * vx + (n.y - fromWorld.dy) * vy) / len2)
                .clamp(0.0, 1.0)
          : 0.0;
      final px = fromWorld.dx + t * vx;
      final py = fromWorld.dy + t * vy;
      final dist = (Offset(n.x, n.y) - Offset(px, py)).distance;
      if (dist <= hitRadius) {
        hits.add((t, n.track.id));
      }
    }

    hits.sort((a, b) => a.$1.compareTo(b.$1));
    if (hits.isEmpty) return;

    final curId = session.current?.id;
    var changed = false;
    final nextRoute = List<int>.of(_routeIds);

    for (final (_, id) in hits) {
      final end = nextRoute.isNotEmpty ? nextRoute.last : curId;
      final previous = nextRoute.length >= 2
          ? nextRoute[nextRoute.length - 2]
          : curId;
      if (nextRoute.isNotEmpty && _drag?.lastHit == end && id == previous) {
        nextRoute.removeLast();
        changed = true;
      } else if (id != curId && !nextRoute.contains(id)) {
        nextRoute.add(id);
        changed = true;
      }
      _drag?.lastHit = id;
    }

    if (changed) {
      setState(() {
        _routeIds = nextRoute;
      });
      _syncRouteToSession();
    }
  }

  Future<void> _onNodeTap(int id) async {
    final curId = session.current?.id;
    if (_drawingMode) {
      if (id == curId) {
        _toast('Route starts from the current track');
        return;
      }
      setState(() {
        final next = List<int>.of(_routeIds);
        if (next.contains(id)) {
          next.remove(id);
        } else {
          next.add(id);
        }
        _routeIds = next;
      });
      _syncRouteToSession();
      return;
    }

    if (id == curId) {
      await session.toggle();
      return;
    }

    final node = _nodeById[id];
    if (node == null) return;
    final remainingIds = _routeIds.where((rid) => rid != id).toList();
    setState(() {
      _routeIds = remainingIds;
    });
    final byId = _nodeById;
    final routeTracks = [for (final rid in remainingIds) ?byId[rid]?.track];
    await session.playFromMap(node.track, routeTracks);
  }

  void _onPointerDown(PointerDownEvent e) {
    _pointers[e.pointer] = e.localPosition;
    if (_pointers.length >= 2) {
      _drag = null;
      _tailWorld = null;
      final pts = _pointers.values.toList();
      _pinchBaseDist = (pts[0] - pts[1]).distance;
      _pinchBaseZoom = _zoom;
      _pinchLastFocal = (pts[0] + pts[1]) / 2;
      return;
    }
    if (e.buttons != kPrimaryButton && e.kind == PointerDeviceKind.mouse) {
      return;
    }
    final visible = _visibleNodes();
    final worldPos = _screenToWorld(e.localPosition);
    final hitId = _hitTestNode(worldPos, visible);
    _drag = _MapDrag(
      pointerId: e.pointer,
      startScreen: e.localPosition,
      startPan: _pan,
      startWorld: worldPos,
      startNodeId: hitId,
      trace: _drawingMode || hitId != null,
    );
  }

  void _onPointerMove(PointerMoveEvent e) {
    _pointers[e.pointer] = e.localPosition;
    if (_pointers.length >= 2) {
      final pts = _pointers.values.toList();
      final dist = (pts[0] - pts[1]).distance;
      final focal = (pts[0] + pts[1]) / 2;
      if (_pinchBaseDist != null &&
          _pinchBaseDist! > 10 &&
          _pinchBaseZoom != null) {
        final nextZoom = (_pinchBaseZoom! * (dist / _pinchBaseDist!)).clamp(
          0.55,
          2.5,
        );
        final delta = _pinchLastFocal == null
            ? Offset.zero
            : focal - _pinchLastFocal!;
        final center = Offset(_viewport.width / 2, _viewport.height / 2);
        final rel = focal - center;
        final ratio = nextZoom / _zoom;
        setState(() {
          _zoom = nextZoom;
          _pan = rel + (_pan - rel) * ratio + delta;
        });
      }
      _pinchLastFocal = focal;
      return;
    }

    final drag = _drag;
    if (drag == null || drag.pointerId != e.pointer) return;
    final delta = e.localPosition - drag.startScreen;
    final curWorld = _screenToWorld(e.localPosition);

    if (!drag.moved) {
      if (delta.distance < 6.0) return;
      drag.moved = true;
      if (drag.trace) {
        _traceSegment(drag.startWorld, curWorld, _visibleNodes());
        setState(() => _tailWorld = curWorld);
        drag.lastWorld = curWorld;
        return;
      }
    }

    if (drag.trace) {
      _traceSegment(drag.lastWorld, curWorld, _visibleNodes());
      setState(() => _tailWorld = curWorld);
      drag.lastWorld = curWorld;
    } else {
      setState(() {
        _pan = drag.startPan + delta;
      });
    }
  }

  void _onPointerUpOrCancel(PointerEvent e, {required bool cancelled}) {
    _pointers.remove(e.pointer);
    if (_pointers.length < 2) {
      _pinchBaseDist = null;
      _pinchBaseZoom = null;
      _pinchLastFocal = null;
    }
    final drag = _drag;
    if (drag == null || drag.pointerId != e.pointer) return;
    _drag = null;

    if (!cancelled) {
      if (!drag.moved) {
        if (drag.startNodeId != null) {
          unawaited(_onNodeTap(drag.startNodeId!));
        }
      } else if (drag.trace) {
        final curWorld = _screenToWorld(e.localPosition);
        _traceSegment(drag.lastWorld, curWorld, _visibleNodes());
      }
    }
    if (_tailWorld != null) {
      setState(() => _tailWorld = null);
    }
  }

  void _onPointerSignal(PointerSignalEvent e) {
    if (e is PointerScrollEvent) {
      final factor = math.exp(-e.scrollDelta.dy * 0.0015);
      _magnify(factor, focalScreen: e.localPosition);
    }
  }

  Future<void> _openFilterSheet() async {
    await showModalBottomSheet<void>(
      context: context,
      useSafeArea: true,
      backgroundColor: const Color(0xff19191f),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 18, 20, 22),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Text('Filters', style: type(20, weight: FontWeight.w700)),
                    const Spacer(),
                    IconButton(
                      tooltip: 'Close',
                      onPressed: () => Navigator.pop(ctx),
                      icon: const Icon(Icons.close_rounded, color: ink),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text('Max tracks per artist', style: type(15)),
                    Text(
                      '$_artistLimit',
                      style: type(15, weight: FontWeight.w700),
                    ),
                  ],
                ),
                Slider(
                  value: _artistLimit.toDouble(),
                  min: 1,
                  max: 5,
                  divisions: 4,
                  activeColor: _mapRed,
                  inactiveColor: Colors.white24,
                  onChanged: (v) {
                    final next = v.round().clamp(1, 5);
                    setSheetState(() => _artistLimit = next);
                    setState(() => _artistLimit = next);
                  },
                  onChangeEnd: (_) {
                    unawaited(_refreshMap(mode: _mode));
                  },
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text('1', style: type(12, color: muted)),
                    Text('5', style: type(12, color: muted)),
                  ],
                ),
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    onPressed: () {
                      setSheetState(() => _artistLimit = 2);
                      setState(() {
                        _artistLimit = 2;
                        _query = '';
                        _searchCtrl.clear();
                      });
                      Navigator.pop(ctx);
                      unawaited(_refreshMap(mode: _mode));
                    },
                    child: Text(
                      'Reset',
                      style: type(15, weight: FontWeight.w600),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _roundMapButton({
    required Widget icon,
    required String tooltip,
    required VoidCallback? onPressed,
    bool active = false,
  }) => Material(
    color: _mapPanel,
    shape: CircleBorder(
      side: BorderSide(color: active ? _mapRed : hairline, width: 1),
    ),
    child: InkWell(
      customBorder: const CircleBorder(),
      onTap: onPressed,
      child: Tooltip(
        message: tooltip,
        child: SizedBox(width: 44, height: 44, child: Center(child: icon)),
      ),
    ),
  );

  Widget _buildModeCards() => Padding(
    padding: const EdgeInsets.fromLTRB(12, 8, 12, 6),
    child: Row(
      spacing: 8,
      children: [
        for (final (key, label, iconName) in _mapModes)
          Expanded(
            child: _ModeCard(
              label: label,
              iconName: iconName,
              selected: _mode == key,
              onTap: () {
                session.setMode(key);
                unawaited(_refreshMap(mode: key));
              },
            ),
          ),
      ],
    ),
  );

  Widget _toolIconButton({
    required String tooltip,
    required IconData icon,
    required VoidCallback? onPressed,
    double width = 32,
  }) => IconButton(
    tooltip: tooltip,
    style: IconButton.styleFrom(
      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      minimumSize: Size(width, 34),
      fixedSize: Size(width, 34),
      padding: EdgeInsets.zero,
    ),
    onPressed: onPressed,
    icon: Icon(icon, size: 18, color: onPressed == null ? Colors.white24 : ink),
  );

  Widget _buildToolsRow() {
    final narrow = MediaQuery.sizeOf(context).width < 360;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          // Left pill: Маршрут + Undo + Clear
          Flexible(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Container(
                padding: const EdgeInsets.all(3),
                decoration: BoxDecoration(
                  color: _mapPanel,
                  borderRadius: BorderRadius.circular(26),
                  border: Border.all(color: hairline),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    InkWell(
                      borderRadius: BorderRadius.circular(22),
                      onTap: () {
                        setState(() => _drawingMode = !_drawingMode);
                        if (_drawingMode) {
                          _toast(
                            'Tap or drag across tracks to build a route.',
                          );
                        }
                      },
                      child: Container(
                        height: 34,
                        padding: EdgeInsets.symmetric(
                          horizontal: narrow ? 10 : 12,
                        ),
                        decoration: BoxDecoration(
                          color: _drawingMode ? _mapRed : ink,
                          borderRadius: BorderRadius.circular(22),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          spacing: 5,
                          children: [
                            Icon(
                              Icons.route_rounded,
                              size: 16,
                              color: _drawingMode ? Colors.white : Colors.black,
                            ),
                            Text(
                              _drawingMode ? 'Done' : 'Route',
                              style: type(
                                12,
                                color: _drawingMode
                                    ? Colors.white
                                    : Colors.black,
                                weight: FontWeight.w700,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    _toolIconButton(
                      tooltip: 'Undo',
                      icon: Icons.undo_rounded,
                      onPressed: _routeIds.isEmpty ? null : _undoRoute,
                    ),
                    _toolIconButton(
                      tooltip: 'Clear',
                      icon: Icons.delete_outline_rounded,
                      onPressed: _routeIds.isEmpty ? null : _clearRoute,
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          // Right pill: - 100% + | Recenter
          Flexible(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerRight,
              child: Container(
                padding: const EdgeInsets.all(3),
                decoration: BoxDecoration(
                  color: _mapPanel,
                  borderRadius: BorderRadius.circular(26),
                  border: Border.all(color: hairline),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    _toolIconButton(
                      tooltip: 'Zoom out',
                      icon: Icons.remove_rounded,
                      onPressed: () => _magnify(1 / 1.2),
                      width: 30,
                    ),
                    if (!narrow)
                      InkWell(
                        borderRadius: BorderRadius.circular(14),
                        onTap: _resetZoom,
                        child: SizedBox(
                          width: 42,
                          height: 34,
                          child: Center(
                            child: Text(
                              '${(_zoom * 100).round()}%',
                              style: type(11, weight: FontWeight.w600),
                            ),
                          ),
                        ),
                      ),
                    _toolIconButton(
                      tooltip: 'Zoom in',
                      icon: Icons.add_rounded,
                      onPressed: () => _magnify(1.2),
                      width: 30,
                    ),
                    Container(width: 1, height: 18, color: hairline),
                    _toolIconButton(
                      tooltip: 'Recenter',
                      icon: Icons.crop_free_rounded,
                      onPressed: _centerOnCurrent,
                      width: 34,
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildNodeWidget(MapNode node, Offset screenPos, double diameter) {
    final curId = session.current?.id;
    final isCurrent = node.track.id == curId;
    final routeIndex = _routeIds.indexOf(node.track.id);
    final isQueued = routeIndex >= 0;
    final badgeNum = routeIndex + 1;
    final q = _query.trim().toLowerCase();
    final matched =
        q.isEmpty ||
        '${node.track.artist} ${node.track.title}'.toLowerCase().contains(q);
    final dimmed = q.isNotEmpty && !matched && !isCurrent && !isQueued;

    final ringPadding = (isCurrent || isQueued) ? 5.0 : 0.0;
    final outerSize = diameter + ringPadding * 2;

    return Positioned(
      left: screenPos.dx - outerSize / 2,
      top: screenPos.dy - outerSize / 2,
      child: IgnorePointer(
        child: Opacity(
          opacity: dimmed ? 0.28 : 1.0,
          child: Semantics(
            button: true,
            label: '${node.track.artist} — ${node.track.title}',
            child: SizedBox(
              key: ValueKey('map-node-${node.track.id}'),
              width: outerSize,
              height: outerSize,
              child: Stack(
                clipBehavior: Clip.none,
                alignment: Alignment.center,
                children: [
                  if (isCurrent)
                    Container(
                      width: outerSize,
                      height: outerSize,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        boxShadow: const [
                          BoxShadow(
                            color: Color(0x66ff344e),
                            blurRadius: 34,
                            spreadRadius: 2,
                          ),
                        ],
                        border: Border.all(color: _mapRed, width: 2.4),
                      ),
                    )
                  else if (isQueued)
                    Container(
                      width: outerSize,
                      height: outerSize,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        border: Border.all(color: _mapRed, width: 2.2),
                      ),
                    ),
                  Container(
                    width: diameter,
                    height: diameter,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      border: Border.all(
                        color: Colors.white.withValues(alpha: 0.22),
                        width: 1.2,
                      ),
                      boxShadow: const [
                        BoxShadow(
                          color: Color(0x77000000),
                          blurRadius: 12,
                          offset: Offset(0, 4),
                        ),
                      ],
                    ),
                    clipBehavior: Clip.antiAlias,
                    child: art(
                      session,
                      node.track,
                      diameter,
                      radius: diameter / 2,
                    ),
                  ),
                  if (isQueued)
                    Positioned(
                      right: -3,
                      top: -4,
                      child: Container(
                        width: 24,
                        height: 24,
                        decoration: BoxDecoration(
                          color: _mapRed,
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: const Color(0xff111111),
                            width: 2.2,
                          ),
                        ),
                        alignment: Alignment.center,
                        child: Text(
                          '$badgeNum',
                          style: type(
                            12,
                            color: Colors.white,
                            weight: FontWeight.w800,
                          ),
                        ),
                      ),
                    ),
                  if (isCurrent)
                    Positioned(
                      bottom: -12,
                      child: StreamBuilder<bool>(
                        stream: session.player.playingStream,
                        initialData: session.player.playing,
                        builder: (_, snap) {
                          final playing = snap.data == true;
                          return Container(
                            width: 28,
                            height: 28,
                            decoration: BoxDecoration(
                              color: _mapRed,
                              shape: BoxShape.circle,
                              border: Border.all(
                                color: const Color(0xff111111),
                                width: 2.5,
                              ),
                            ),
                            alignment: Alignment.center,
                            child: playing
                                ? const _EqualizerBars()
                                : const Icon(
                                    Icons.play_arrow_rounded,
                                    size: 16,
                                    color: Colors.white,
                                  ),
                          );
                        },
                      ),
                    ),
                  if (isCurrent)
                    Positioned(
                      top: outerSize + 14,
                      left: (outerSize - 200) / 2,
                      width: 200,
                      child: Center(
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color: const Color(0xcc09090c),
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                node.track.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                textAlign: TextAlign.center,
                                style: type(14, weight: FontWeight.w700),
                              ),
                              Text(
                                node.track.artist,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                textAlign: TextAlign.center,
                                style: type(12, color: muted),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final visible = _visibleNodes();
    final curId = session.current?.id;

    return ColoredBox(
      color: Colors.black,
      child: Column(
        children: [
          Expanded(
            child: LayoutBuilder(
              builder: (ctx, bounds) {
                _viewport = bounds.biggest;
                final scale = _scale;
                final diameter = (_nodeDiameter * scale).clamp(34.0, 128.0);
                final screenPosById = <int, Offset>{
                  for (final n in visible)
                    n.track.id: _worldToScreen(Offset(n.x, n.y)),
                };
                final routeChain = <Offset>[];
                if (curId != null && screenPosById.containsKey(curId)) {
                  routeChain.add(screenPosById[curId]!);
                }
                for (final rid in _routeIds) {
                  final pos = screenPosById[rid];
                  if (pos != null) routeChain.add(pos);
                }
                final tailScreen = _tailWorld != null
                    ? _worldToScreen(_tailWorld!)
                    : null;

                return Stack(
                  clipBehavior: Clip.hardEdge,
                  children: [
                    // Interactive map canvas
                    Positioned.fill(
                      child: Listener(
                        behavior: HitTestBehavior.opaque,
                        onPointerDown: _onPointerDown,
                        onPointerMove: _onPointerMove,
                        onPointerUp: (e) =>
                            _onPointerUpOrCancel(e, cancelled: false),
                        onPointerCancel: (e) =>
                            _onPointerUpOrCancel(e, cancelled: true),
                        onPointerSignal: _onPointerSignal,
                        child: Stack(
                          clipBehavior: Clip.none,
                          children: [
                            // Region labels + curved directional red arrows
                            Positioned.fill(
                              child: CustomPaint(
                                painter: _MapFieldPainter(
                                  regions: [
                                    for (final r in _regions)
                                      (
                                        r.name,
                                        _worldToScreen(Offset(r.x, r.y)),
                                      ),
                                  ],
                                  routePoints: routeChain,
                                  tailPoint: tailScreen,
                                ),
                              ),
                            ),
                            // Circular cover-art nodes
                            for (final n in visible)
                              if (n.track.id != curId)
                                _buildNodeWidget(
                                  n,
                                  screenPosById[n.track.id]!,
                                  diameter,
                                ),
                            // Draw current track on top
                            for (final n in visible)
                              if (n.track.id == curId)
                                _buildNodeWidget(
                                  n,
                                  screenPosById[n.track.id]!,
                                  diameter,
                                ),
                          ],
                        ),
                      ),
                    ),

                    // Loading / error / empty states
                    if (_loading && _nodes.isEmpty)
                      const Center(child: CircularProgressIndicator()),
                    if (_error != null && _nodes.isEmpty)
                      Center(
                        child: Container(
                          padding: const EdgeInsets.all(20),
                          margin: const EdgeInsets.symmetric(horizontal: 24),
                          decoration: BoxDecoration(
                            color: _mapPanel,
                            borderRadius: BorderRadius.circular(20),
                            border: Border.all(color: hairline),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                _error!,
                                textAlign: TextAlign.center,
                                style: type(14, color: muted),
                              ),
                              const SizedBox(height: 12),
                              FilledButton(
                                onPressed: () => _refreshMap(mode: _mode),
                                child: const Text('Retry'),
                              ),
                            ],
                          ),
                        ),
                      ),
                    if (!_loading &&
                        _nodes.isNotEmpty &&
                        _query.isNotEmpty &&
                        !_hasSearchMatch)
                      Center(
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 18,
                            vertical: 14,
                          ),
                          decoration: BoxDecoration(
                            color: _mapPanel,
                            borderRadius: BorderRadius.circular(20),
                            border: Border.all(color: hairline),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                'No matching tracks on map',
                                style: type(14, color: muted),
                              ),
                              const SizedBox(height: 8),
                              TextButton(
                                onPressed: () {
                                  setState(() {
                                    _query = '';
                                    _searchCtrl.clear();
                                  });
                                },
                                child: const Text('Clear search'),
                              ),
                            ],
                          ),
                        ),
                      ),

                    // Top-left search/filter toggle + inline search input
                    Positioned(
                      top: 10,
                      left: 12,
                      right: 72,
                      child: Row(
                        children: [
                          _roundMapButton(
                            tooltip: 'Search map',
                            active: _searchOpen || _query.isNotEmpty,
                            onPressed: () {
                              setState(() {
                                _searchOpen = !_searchOpen;
                                if (!_searchOpen && _query.isNotEmpty) {
                                  _query = '';
                                  _searchCtrl.clear();
                                }
                              });
                            },
                            icon: Icon(
                              _searchOpen
                                  ? Icons.close_rounded
                                  : Icons.search_rounded,
                              size: 20,
                              color: ink,
                            ),
                          ),
                          if (_searchOpen) ...[
                            const SizedBox(width: 8),
                            Expanded(
                              child: Container(
                                height: 44,
                                decoration: BoxDecoration(
                                  color: _mapPanel,
                                  borderRadius: BorderRadius.circular(22),
                                  border: Border.all(color: hairline),
                                ),
                                child: TextField(
                                  controller: _searchCtrl,
                                  autofocus: true,
                                  style: type(14),
                                  decoration: InputDecoration(
                                    hintText: 'Search map…',
                                    hintStyle: type(13, color: muted),
                                    filled: false,
                                    border: InputBorder.none,
                                    contentPadding: const EdgeInsets.symmetric(
                                      horizontal: 14,
                                      vertical: 11,
                                    ),
                                    suffixIcon: _query.isEmpty
                                        ? null
                                        : IconButton(
                                            tooltip: 'Clear search',
                                            onPressed: () {
                                              setState(() {
                                                _query = '';
                                                _searchCtrl.clear();
                                              });
                                            },
                                            icon: const Icon(
                                              Icons.close_rounded,
                                              size: 16,
                                              color: muted,
                                            ),
                                          ),
                                  ),
                                  onChanged: (v) {
                                    setState(() => _query = v);
                                  },
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),

                    // Right-edge stacked buttons: Refresh map + Filters
                    Positioned(
                      right: 12,
                      top: math.max(70, bounds.maxHeight * 0.28),
                      child: Column(
                        spacing: 10,
                        children: [
                          _roundMapButton(
                            tooltip: 'Refresh map',
                            onPressed: _loading
                                ? null
                                : () => _refreshMap(
                                    mode: _mode,
                                    showToast: true,
                                  ),
                            icon: _loading
                                ? const SizedBox.square(
                                    dimension: 18,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: ink,
                                    ),
                                  )
                                : const Icon(
                                    Icons.shuffle_rounded,
                                    size: 20,
                                    color: ink,
                                  ),
                          ),
                          _roundMapButton(
                            tooltip: 'Filters',
                            active: _artistLimit != 2,
                            onPressed: _openFilterSheet,
                            icon: const Icon(
                              Icons.tune_rounded,
                              size: 20,
                              color: ink,
                            ),
                          ),
                        ],
                      ),
                    ),

                    // Bottom tools overlay (Маршрут / Undo / Clear + zoom / recenter)
                    Positioned(
                      left: 0,
                      right: 0,
                      bottom: 0,
                      child: _buildToolsRow(),
                    ),
                  ],
                );
              },
            ),
          ),

          // Row of 4 mode cards (Flow, Discover, Forgotten, Explore)
          _buildModeCards(),
        ],
      ),
    );
  }
}

class _ModeCard extends StatelessWidget {
  final String label;
  final String iconName;
  final bool selected;
  final VoidCallback onTap;

  const _ModeCard({
    required this.label,
    required this.iconName,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: selected,
    child: InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Container(
        height: 60,
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
        decoration: BoxDecoration(
          color: selected ? const Color(0xff241013) : _mapCard,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: selected ? _mapRed : hairline,
            width: selected ? 1.3 : 1,
          ),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          spacing: 5,
          children: [
            glyph(iconName, 18, selected ? _mapRed : muted),
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                label,
                style: type(
                  12,
                  color: selected ? ink : muted,
                  weight: selected ? FontWeight.w700 : FontWeight.w600,
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class _EqualizerBars extends StatelessWidget {
  const _EqualizerBars();

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.center,
    spacing: 2.5,
    children: const [
      _EqBar(height: 8),
      _EqBar(height: 13),
      _EqBar(height: 10),
    ],
  );
}

class _EqBar extends StatelessWidget {
  final double height;
  const _EqBar({required this.height});

  @override
  Widget build(BuildContext context) => Container(
    width: 2.6,
    height: height,
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(2),
    ),
  );
}

class _MapFieldPainter extends CustomPainter {
  final List<(String, Offset)> regions;
  final List<Offset> routePoints;
  final Offset? tailPoint;

  const _MapFieldPainter({
    required this.regions,
    required this.routePoints,
    required this.tailPoint,
  });

  @override
  void paint(Canvas canvas, Size size) {
    // Subtle uppercase region labels
    for (final (name, pos) in regions) {
      if (name.trim().isEmpty) continue;
      if (pos.dx < -160 ||
          pos.dx > size.width + 160 ||
          pos.dy < -60 ||
          pos.dy > size.height + 60) {
        continue;
      }
      final tp = TextPainter(
        text: TextSpan(
          text: name.toUpperCase(),
          style: const TextStyle(
            fontSize: 11,
            letterSpacing: 1.9,
            color: Color(0x88b4b2bf),
            fontWeight: FontWeight.w700,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      tp.paint(canvas, pos - Offset(tp.width / 2, tp.height / 2));
    }

    // Curved directional red arrows along the route chain
    final linePaint = Paint()
      ..color = _mapRed
      ..strokeWidth = 2.6
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round;

    for (int i = 0; i + 1 < routePoints.length; i++) {
      final p0 = routePoints[i];
      final p1 = routePoints[i + 1];
      final ctrl = Offset(
        (p0.dx + p1.dx) / 2 + (p1.dy - p0.dy) * 0.17,
        (p0.dy + p1.dy) / 2 - (p1.dx - p0.dx) * 0.17,
      );
      final path = Path()
        ..moveTo(p0.dx, p0.dy)
        ..quadraticBezierTo(ctrl.dx, ctrl.dy, p1.dx, p1.dy);
      canvas.drawPath(path, linePaint);

      // Directional chevron at midpoint t = 0.5
      final mid = Offset(
        (p0.dx + 2 * ctrl.dx + p1.dx) / 4,
        (p0.dy + 2 * ctrl.dy + p1.dy) / 4,
      );
      final angle = math.atan2(p1.dy - p0.dy, p1.dx - p0.dx);
      canvas.save();
      canvas.translate(mid.dx, mid.dy);
      canvas.rotate(angle);
      final arrow = Path()
        ..moveTo(-5, -5.5)
        ..lineTo(3, 0)
        ..lineTo(-5, 5.5);
      canvas.drawPath(arrow, linePaint);
      canvas.restore();
    }

    // Dashed preview tail while tracing a route
    if (tailPoint != null && routePoints.isNotEmpty) {
      final from = routePoints.last;
      final to = tailPoint!;
      final delta = to - from;
      final dist = delta.distance;
      if (dist > 4) {
        final dir = delta / dist;
        const dash = 7.0;
        const gap = 6.0;
        var pos = 0.0;
        while (pos < dist) {
          final end = math.min(dist, pos + dash);
          canvas.drawLine(from + dir * pos, from + dir * end, linePaint);
          pos += dash + gap;
        }
      }
    }
  }

  @override
  bool shouldRepaint(_MapFieldPainter old) =>
      old.regions != regions ||
      old.routePoints != routePoints ||
      old.tailPoint != tailPoint;
}
