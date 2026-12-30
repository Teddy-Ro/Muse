import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';

const accent = Color(0xffe63946);
const ink = Color(0xfff4f3ef);
const muted = Color(0xffa3a2a1);
const panel = Color(0xff141414);
const hairline = Color(0x20ffffff);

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

Widget cover(MuseApi api, String? path, double size, {double radius = 6}) {
  final fallback = ColoredBox(
    color: panel,
    child: Center(child: glyph('brand', size * .56)),
  );
  // Use the authenticated client only for Muse's own cover paths.
  final valid = path != null && RegExp(r'^/api/cover/[0-9]+$').hasMatch(path);
  return ClipRRect(
    borderRadius: BorderRadius.circular(radius),
    child: SizedBox.square(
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
    ),
  );
}

Widget remoteCover(String? url, double size, {double radius = 6}) {
  final fallback = ColoredBox(
    color: panel,
    child: Center(child: glyph('brand', size * .56)),
  );
  final uri = url != null ? Uri.tryParse(url) : null;
  final valid =
      uri != null &&
      (uri.scheme == 'https' || uri.scheme == 'http') &&
      uri.host.isNotEmpty;
  return ClipRRect(
    borderRadius: BorderRadius.circular(radius),
    child: SizedBox.square(
      dimension: size,
      child: valid
          ? Image.network(
              uri.toString(),
              fit: BoxFit.cover,
              cacheWidth: (size * 3).round().clamp(120, 1200),
              errorBuilder: (_, _, _) => fallback,
            )
          : fallback,
    ),
  );
}

Widget art(Session session, Track t, double size, {double radius = 6}) => cover(
  session.api,
  t.cover ? '/api/cover/${t.id}' : null,
  size,
  radius: radius,
);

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
      height: session.compact ? 56 : 68,
      margin: const EdgeInsets.symmetric(horizontal: 6),
      decoration: BoxDecoration(
        gradient: active
            ? const LinearGradient(
                colors: [Color(0x2ae63946), Colors.transparent],
              )
            : null,
        border: const Border(bottom: BorderSide(color: hairline)),
      ),
      child: Row(
        children: [
          Container(width: 2, height: 44, color: active ? accent : null),
          Expanded(
            child: InkWell(
              onTap: play,
              child: Row(
                children: [
                  const SizedBox(width: 12),
                  if (number != null)
                    SizedBox(
                      width: small ? 21 : 26,
                      child: Text(
                        number.toString().padLeft(2, '0'),
                        style: type(12, color: active ? accent : muted),
                      ),
                    ),
                  art(
                    session,
                    track,
                    session.compact
                        ? 34
                        : small
                        ? 38
                        : 42,
                    radius: 4,
                  ),
                  const SizedBox(width: 10),
                  Expanded(child: meta(track.title, track.artist)),
                  if (!small && track.duration > Duration.zero)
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
          heart(session, track, width: 40),
          action('ellipsis', 'More', more, width: 40, size: 19, color: muted),
        ],
      ),
    );
  }
}
