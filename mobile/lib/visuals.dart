import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';

const accent = Color(0xffe63946);
const accentSoft = Color(0x26e63946);
const accentLine = Color(0x85e63946);
const bg = Color(0xff000000);
const surface = Color(0xff070707);
const panel = Color(0xff111110);
const surface3 = Color(0xff1b1b19);
const ink = Color(0xfff4f3ef);
const ink2 = Color(0xffc6c4be);
const muted = Color(0xff8d8b84);
const faint = Color(0xff57554f);
const hairline = Color(0x24ffffff);
const lineStrong = Color(0x47ffffff);

TextStyle type(
  double size, {
  Color color = ink,
  FontWeight weight = FontWeight.w500,
  double? spacing,
}) => TextStyle(
  fontSize: size,
  color: color,
  fontWeight: weight,
  letterSpacing: spacing ?? -size * .023,
  height: 1.28,
);

String clock(Duration d) =>
    '${d.inMinutes}:${(d.inSeconds % 60).toString().padLeft(2, '0')}';

Widget glyph(String name, [double size = 21, Color color = ink]) => Image.asset(
  'assets/icons/$name.png',
  width: size,
  height: size,
  color: name == 'brand' ? null : color,
  excludeFromSemantics: true,
);

Widget action(
  String name,
  String label,
  VoidCallback? onTap, {
  double size = 21,
  Color color = ink,
  double width = 44,
}) => SizedBox(
  width: width,
  height: 44,
  child: IconButton(
    tooltip: label,
    padding: EdgeInsets.zero,
    onPressed: onTap,
    icon: glyph(name, size, onTap == null ? Colors.white24 : color),
  ),
);

Widget heart(Session session, Track t, {double size = 19, double width = 42}) {
  final liked = session.liked(t);
  return SizedBox(
    width: width,
    height: 44,
    child: IconButton(
      padding: EdgeInsets.zero,
      tooltip: liked ? 'Remove from Favorites' : 'Add to Favorites',
      onPressed: () => session.favorite(t),
      icon: liked
          ? Icon(Icons.favorite_rounded, color: accent, size: size + 2)
          : glyph('heart', size, muted),
    ),
  );
}

Widget availabilityIcon(String status, {double size = 21, Color? color}) =>
    switch (status) {
      'loading' => SizedBox.square(
        dimension: size - 2,
        child: CircularProgressIndicator(
          strokeWidth: 2,
          color: color ?? accent,
        ),
      ),
      'device' => Icon(
        Icons.check_circle_outline_rounded,
        size: size,
        color: color ?? ink,
      ),
      'server' => Icon(
        Icons.radio_button_unchecked_rounded,
        size: size,
        color: color ?? muted,
      ),
      'failed' => Icon(
        Icons.error_outline_rounded,
        size: size,
        color: color ?? accent,
      ),
      _ => Icon(
        Icons.add_circle_outline_rounded,
        size: size,
        color: color ?? ink,
      ),
    };

Widget availabilityButton(
  Session session,
  Track t, {
  double size = 21,
  double width = 42,
}) {
  final status = session.availabilityOf(t);
  final tooltip = switch (status) {
    'loading' => 'Downloading…',
    'device' => 'On device',
    'server' => 'Available on server',
    'failed' => 'Download failed — retry',
    _ => 'Download track',
  };
  final canTap =
      status == 'missing' ||
      status == 'failed' ||
      (status == 'server' && session.canDownload);
  return SizedBox(
    width: width,
    height: 44,
    child: IconButton(
      padding: EdgeInsets.zero,
      tooltip: tooltip,
      onPressed: canTap ? () => session.downloadTrack(t) : null,
      icon: availabilityIcon(status, size: size),
    ),
  );
}

Widget vibeChip(Json vibe, {VoidCallback? onReset}) {
  final label = vibe['label']?.toString().trim();
  final text = (label != null && label.isNotEmpty) ? label : 'Live vibe';
  return Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
    decoration: BoxDecoration(
      color: const Color(0x26e63946),
      borderRadius: BorderRadius.circular(20),
      border: Border.all(color: const Color(0x55e63946)),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.auto_awesome_rounded, size: 14, color: accent),
        const SizedBox(width: 6),
        Flexible(
          child: line(text, type(12, color: ink, weight: FontWeight.w600)),
        ),
        if (onReset != null) ...[
          const SizedBox(width: 4),
          InkWell(
            onTap: onReset,
            borderRadius: BorderRadius.circular(12),
            child: const Padding(
              padding: EdgeInsets.all(2),
              child: Icon(Icons.close_rounded, size: 15, color: muted),
            ),
          ),
        ],
      ],
    ),
  );
}

Widget cover(MuseApi api, String? path, double size, {double radius = 0}) {
  final fallback = ColoredBox(
    color: panel,
    child: Center(child: glyph('brand', size * .52)),
  );
  // Use the authenticated client only for Muse's own cover paths.
  final valid = path != null && RegExp(r'^/api/cover/[0-9]+$').hasMatch(path);
  final child = SizedBox.square(
    dimension: size,
    child: valid
        ? Image.network(
            api.base.resolve(path).toString(),
            headers: api.headers,
            fit: BoxFit.cover,
            cacheWidth: (size * 3).round().clamp(120, 1200),
            errorBuilder: (_, _, _) => fallback,
          )
        : fallback,
  );
  return radius > 0
      ? ClipRRect(borderRadius: BorderRadius.circular(radius), child: child)
      : child;
}

Widget remoteCover(String? url, double size, {double radius = 0}) {
  final fallback = ColoredBox(
    color: panel,
    child: Center(child: glyph('brand', size * .52)),
  );
  final uri = url != null ? Uri.tryParse(url) : null;
  final valid =
      uri != null &&
      (uri.scheme == 'https' || uri.scheme == 'http') &&
      uri.host.isNotEmpty;
  final child = SizedBox.square(
    dimension: size,
    child: valid
        ? Image.network(
            uri.toString(),
            fit: BoxFit.cover,
            cacheWidth: (size * 3).round().clamp(120, 1200),
            errorBuilder: (_, _, _) => fallback,
          )
        : fallback,
  );
  return radius > 0
      ? ClipRRect(borderRadius: BorderRadius.circular(radius), child: child)
      : child;
}

Widget art(Session session, Track t, double size, {double radius = 0}) => cover(
  session.api,
  t.cover ? '/api/cover/${t.id}' : null,
  size,
  radius: radius,
);

/// Sharp 3-bar Signal Red equalizer icon (animated when playing, stepped static when paused).
class EqualizerBars extends StatefulWidget {
  final bool playing;
  final double size;
  final Color color;
  const EqualizerBars({
    super.key,
    required this.playing,
    this.size = 16,
    this.color = accent,
  });

  @override
  State<EqualizerBars> createState() => _EqualizerBarsState();
}

class _EqualizerBarsState extends State<EqualizerBars>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl;

  @override
  void initState() {
    super.initState();
    _ctrl = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 900),
    );
    if (widget.playing) _ctrl.repeat();
  }

  @override
  void didUpdateWidget(EqualizerBars oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.playing && !_ctrl.isAnimating) {
      _ctrl.repeat();
    } else if (!widget.playing && _ctrl.isAnimating) {
      _ctrl.stop();
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final barW = (widget.size * 0.19).clamp(2.2, 4.0);
    final gap = (widget.size * 0.13).clamp(1.5, 3.0);
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: AnimatedBuilder(
        animation: _ctrl,
        builder: (_, _) {
          final t = _ctrl.value;
          double h(double phase, double staticFrac) {
            if (!widget.playing) return widget.size * staticFrac;
            final wave = (0.5 + 0.5 * ((t * 2 + phase) % 1.0 - 0.5).abs() * 2);
            return widget.size * (0.28 + 0.72 * (1.0 - wave).clamp(0.0, 1.0));
          }

          return Row(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Container(width: barW, height: h(0.0, 0.45), color: widget.color),
              SizedBox(width: gap),
              Container(width: barW, height: h(0.35, 0.92), color: widget.color),
              SizedBox(width: gap),
              Container(width: barW, height: h(0.68, 0.62), color: widget.color),
            ],
          );
        },
      ),
    );
  }
}

/// 2x2 Monolith collage with 1px black grid seam for playlists without custom artwork.
class PlaylistMosaicCover extends StatelessWidget {
  final MuseApi api;
  final List<String?> covers;
  final double size;
  final bool isFavorites;

  const PlaylistMosaicCover({
    super.key,
    required this.api,
    required this.covers,
    required this.size,
    this.isFavorites = false,
  });

  @override
  Widget build(BuildContext context) {
    final valid = covers.where((c) => c != null && c.isNotEmpty).take(4).toList();
    if (valid.isEmpty) {
      return Container(
        width: size,
        height: size,
        decoration: BoxDecoration(
          color: panel,
          border: Border.all(color: hairline),
        ),
        child: Center(
          child: glyph(
            isFavorites ? 'heart' : 'list-music',
            size * 0.34,
            isFavorites ? accent : muted,
          ),
        ),
      );
    }
    if (valid.length == 1) {
      return Container(
        width: size,
        height: size,
        decoration: BoxDecoration(border: Border.all(color: hairline)),
        child: cover(api, valid.first, size, radius: 0),
      );
    }
    final cell = (size - 1) / 2;
    String? pick(int idx) => valid[idx % valid.length];
    return Container(
      width: size,
      height: size,
      color: bg,
      child: Column(
        children: [
          Row(
            children: [
              cover(api, pick(0), cell, radius: 0),
              const SizedBox(width: 1),
              cover(api, pick(1), cell, radius: 0),
            ],
          ),
          const SizedBox(height: 1),
          Row(
            children: [
              cover(api, pick(2), cell, radius: 0),
              const SizedBox(width: 1),
              cover(api, pick(3), cell, radius: 0),
            ],
          ),
        ],
      ),
    );
  }
}

Widget line(String text, TextStyle style) =>
    Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: style);

Widget meta(String title, String subtitle, {double size = 14}) => Column(
  mainAxisSize: MainAxisSize.min,
  crossAxisAlignment: CrossAxisAlignment.start,
  children: [
    line(title, type(size, weight: FontWeight.w700)),
    const SizedBox(height: 3),
    line(subtitle, type(13, color: muted)),
  ],
);

Widget heading(String title, [Widget? trailing]) => Padding(
  padding: const EdgeInsets.fromLTRB(20, 9, 10, 10),
  child: Row(
    children: [
      Expanded(
        child: line(title, type(32, weight: FontWeight.w800, spacing: -1.45)),
      ),
      ?trailing,
    ],
  ),
);

Widget divider(String name) => SizedBox(
  height: 42,
  child: Row(
    spacing: 9,
    children: [
      glyph('radio', 15, accent),
      Flexible(
        child: line(
          'FROM: ${name.toUpperCase()}',
          type(11, color: muted, spacing: 1.1),
        ),
      ),
      const Expanded(child: Divider(color: hairline, height: 1)),
    ],
  ),
);

class TrackRow extends StatelessWidget {
  final Session session;
  final Track track;
  final VoidCallback play, more;
  final int? number;
  final bool active;
  const TrackRow({
    super.key,
    required this.session,
    required this.track,
    required this.play,
    required this.more,
    this.number,
    this.active = false,
  });

  @override
  Widget build(BuildContext context) {
    final small = MediaQuery.sizeOf(context).width <= 360;
    return Container(
      height: session.compact ? 54 : 64,
      decoration: BoxDecoration(
        color: active ? accentSoft : null,
        border: const Border(bottom: BorderSide(color: hairline)),
      ),
      child: Row(
        children: [
          Container(width: 2, height: double.infinity, color: active ? accent : null),
          Expanded(
            child: InkWell(
              onTap: play,
              child: Row(
                children: [
                  const SizedBox(width: 12),
                  if (number != null)
                    SizedBox(
                      width: small ? 24 : 28,
                      child: active
                          ? EqualizerBars(
                              playing: session.player.playing || session.isBusyLoading,
                              size: 15,
                            )
                          : Text(
                              number.toString().padLeft(2, '0'),
                              style: type(12, color: muted),
                            ),
                    ),
                  art(
                    session,
                    track,
                    session.compact
                        ? 34
                        : small
                        ? 38
                        : 40,
                    radius: 0,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: meta(
                      track.title,
                      track.artist,
                      size: 14,
                    ),
                  ),
                  if (active && number == null)
                    Padding(
                      padding: const EdgeInsets.only(left: 8, right: 4),
                      child: EqualizerBars(
                        playing: session.player.playing || session.isBusyLoading,
                        size: 15,
                      ),
                    )
                  else if (!small && track.duration > Duration.zero)
                    Padding(
                      padding: const EdgeInsets.only(left: 4),
                      child: Text(
                        clock(track.duration),
                        style: type(12, color: muted),
                      ),
                    ),
                ],
              ),
            ),
          ),
          heart(session, track, width: 38),
          action('ellipsis', 'More', more, width: 38, size: 19, color: muted),
        ],
      ),
    );
  }
}
