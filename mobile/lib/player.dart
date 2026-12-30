import 'dart:math' as math;
import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';
import 'visuals.dart';

class PlayButton extends StatelessWidget {
  final Session session;
  final bool large;
  final double? size;
  const PlayButton(this.session, {super.key, this.large = false, this.size});

  @override
  Widget build(BuildContext context) {
    final dim = size ?? (large ? 64.0 : 44.0);
    return StreamBuilder<bool>(
      stream: session.player.playingStream,
      initialData: session.player.playing,
      builder: (_, snapshot) {
        final playing = snapshot.data == true;
        final preparing = session.preparing;
        return IconButton(
          style: IconButton.styleFrom(
            backgroundColor: large ? ink : null,
            fixedSize: Size.square(dim),
            padding: EdgeInsets.zero,
          ),
          tooltip: preparing || playing ? 'Pause' : 'Play',
          onPressed: () {
            if (session.preparing) {
              session.cancelLoad();
            } else {
              session.toggle();
            }
          },
          icon: preparing
              ? Stack(
                  alignment: Alignment.center,
                  children: [
                    SizedBox.square(
                      dimension: large ? dim - 16 : 30,
                      child: CircularProgressIndicator(
                        strokeWidth: 2.2,
                        color: large ? Colors.black54 : accent,
                      ),
                    ),
                    Icon(
                      Icons.pause_rounded,
                      size: large ? 26 : 18,
                      color: large ? Colors.black : ink,
                    ),
                  ],
                )
              : Icon(
                  playing ? Icons.pause_rounded : Icons.play_arrow_rounded,
                  size: large ? 38 : 30,
                  color: large ? Colors.black : ink,
                ),
        );
      },
    );
  }
}

Widget skip(Session session, {bool previous = false, bool compact = false}) {
  final allowed = previous ? session.index > 0 : session.hasNext;
  return SizedBox(
    width: compact ? 36 : 42,
    height: 44,
    child: IconButton(
      padding: EdgeInsets.zero,
      tooltip: previous ? 'Previous' : 'Next',
      onPressed: allowed && !session.preparing
          ? () => previous ? session.skipPrevious() : session.skipNext()
          : null,
      icon: Icon(
        previous ? Icons.skip_previous_rounded : Icons.skip_next_rounded,
        size: compact ? 28 : 32,
        color: allowed ? ink : Colors.white24,
      ),
    ),
  );
}

class AvailabilityButton extends StatelessWidget {
  final Session session;
  final Track track;
  final bool compact;
  const AvailabilityButton(
    this.session,
    this.track, {
    super.key,
    this.compact = false,
  });

  @override
  Widget build(BuildContext context) {
    final state = session.availabilityOf(track);
    final (icon, tooltip, onTap) = switch (state) {
      'device' => (
        const Icon(Icons.check_circle_outline_rounded, size: 22, color: ink),
        'On device',
        null,
      ),
      'server' => (
        const Icon(Icons.circle_outlined, size: 22, color: muted),
        'Available on server',
        () => session.downloadTrack(track),
      ),
      'loading' => (
        const SizedBox.square(
          dimension: 20,
          child: CircularProgressIndicator(strokeWidth: 2, color: ink),
        ),
        'Downloading…',
        null,
      ),
      'failed' => (
        const Icon(Icons.highlight_off_rounded, size: 22, color: accent),
        'Download failed — tap to retry',
        () => session.downloadTrack(track),
      ),
      _ => (
        const Icon(Icons.add_circle_outline_rounded, size: 22, color: ink),
        'Download track',
        () => session.downloadTrack(track),
      ),
    };

    return SizedBox(
      width: compact ? 36 : 40,
      height: 44,
      child: IconButton(
        padding: EdgeInsets.zero,
        tooltip: tooltip,
        onPressed: onTap,
        icon: icon,
      ),
    );
  }
}

class LiveVibeChip extends StatelessWidget {
  final Session session;
  const LiveVibeChip(this.session, {super.key});

  @override
  Widget build(BuildContext context) {
    final vibe = session.liveVibe;
    if (vibe == null || vibe['active'] != true) {
      return const SizedBox.shrink();
    }
    final rawLabel = vibe['label']?.toString().trim() ?? '';
    final label = rawLabel.isEmpty ? 'Live Vibe' : rawLabel;
    return Container(
      padding: const EdgeInsets.fromLTRB(10, 4, 4, 4),
      decoration: BoxDecoration(
        color: const Color(0x28e63946),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: const Color(0x66e63946)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.auto_awesome_rounded, size: 14, color: accent),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: type(12, color: ink, weight: FontWeight.w600),
            ),
          ),
          const SizedBox(width: 2),
          SizedBox(
            width: 26,
            height: 26,
            child: IconButton(
              padding: EdgeInsets.zero,
              tooltip: 'Reset live vibe',
              onPressed: session.resetVibe,
              icon: const Icon(Icons.close_rounded, size: 15, color: ink),
            ),
          ),
        ],
      ),
    );
  }
}

class MiniPlayer extends StatelessWidget {
  final Session session;
  final VoidCallback open;
  const MiniPlayer(this.session, this.open, {super.key});

  @override
  Widget build(BuildContext context) {
    final t = session.current!;
    return GestureDetector(
      behavior: HitTestBehavior.translucent,
      onHorizontalDragEnd: (details) {
        final v = details.primaryVelocity ?? 0;
        if (v < -180) {
          session.skipNext();
        } else if (v > 180) {
          session.skipPrevious();
        }
      },
      child: Container(
        height: 70,
        margin: const EdgeInsets.only(bottom: 9),
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xff1e1f23), Color(0xff131316)],
          ),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: const Color(0xff262629)),
          boxShadow: const [
            BoxShadow(
              color: Color(0x66000000),
              blurRadius: 16,
              offset: Offset(0, 6),
            ),
          ],
        ),
        child: Stack(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 0, 6, 3),
              child: Row(
                children: [
                  Expanded(
                    child: InkWell(
                      onTap: open,
                      borderRadius: BorderRadius.circular(12),
                      child: Row(
                        children: [
                          art(session, t, 48, radius: 8),
                          const SizedBox(width: 11),
                          Expanded(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                line(
                                  t.title,
                                  type(14.5, weight: FontWeight.w600),
                                ),
                                const SizedBox(height: 2),
                                line(t.artist, type(12.5, color: muted)),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  heart(session, t, size: 20, width: 40),
                  PlayButton(session, size: 42),
                  skip(session, compact: true),
                ],
              ),
            ),
            Positioned(
              bottom: 0,
              left: 0,
              right: 0,
              child: RepaintBoundary(
                child: StreamBuilder<Duration>(
                  stream: session.player.positionStream,
                  builder: (_, _) => LinearProgressIndicator(
                    minHeight: 2.5,
                    color: accent,
                    backgroundColor: const Color(0x22ffffff),
                    value:
                        (session.position.inMilliseconds /
                                math.max(1, session.duration.inMilliseconds))
                            .clamp(0.0, 1.0),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class Listen extends StatelessWidget {
  final Session session;
  final VoidCallback openQueue,
      openSettings,
      openSearch,
      openFlow,
      selectSource,
      selectMode,
      more;
  const Listen(
    this.session, {
    super.key,
    required this.openQueue,
    required this.openSettings,
    required this.openSearch,
    required this.openFlow,
    required this.selectSource,
    required this.selectMode,
    required this.more,
  });

  @override
  Widget build(BuildContext context) {
    final t = session.current;
    final inset = MediaQuery.paddingOf(context).top;
    final next = session.hasNext
        ? session.queue[session.index + 1].track
        : null;
    return LayoutBuilder(
      builder: (_, bounds) {
        final compact = bounds.maxHeight < 640;
        final tiny = bounds.maxHeight < 550;
        final width = bounds.maxWidth;
        final narrow = width <= 360;
        final coverSize = math.min(width, bounds.maxHeight * .59);
        final hasLiveVibe = session.liveVibe?['active'] == true;
        return SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: bounds.maxHeight),
            child: Stack(
              children: [
                if (t != null)
                  Positioned(
                    top: 0,
                    left: 0,
                    right: 0,
                    child: SizedBox(
                      height: coverSize,
                      child: Stack(
                        fit: StackFit.expand,
                        children: [
                          art(session, t, coverSize, radius: 0),
                          const DecoratedBox(
                            decoration: BoxDecoration(
                              gradient: LinearGradient(
                                begin: Alignment.topCenter,
                                end: Alignment.bottomCenter,
                                colors: [
                                  Color(0xdd000000),
                                  Color(0x90000000),
                                  Colors.transparent,
                                  Color(0x22000000),
                                  Colors.black,
                                ],
                                stops: [0, .23, .45, .58, 1],
                              ),
                            ),
                          ),
                          const DecoratedBox(
                            decoration: BoxDecoration(
                              gradient: LinearGradient(
                                colors: [Color(0x66000000), Colors.transparent],
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ConstrainedBox(
                  constraints: BoxConstraints(minHeight: bounds.maxHeight),
                  child: Padding(
                    padding: EdgeInsets.fromLTRB(
                      narrow ? 14 : 20,
                      inset + 6,
                      narrow ? 14 : 20,
                      9,
                    ),
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            glyph('brand', 32),
                            const SizedBox(width: 7),
                            Text(
                              'Muse',
                              style: type(
                                23,
                                weight: FontWeight.w800,
                                spacing: -1.2,
                              ),
                            ),
                            const Spacer(),
                            action('search', 'Search', openSearch),
                            action('settings', 'Settings', openSettings),
                          ],
                        ),
                        if (t == null)
                          Center(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                glyph('brand', 108),
                                const SizedBox(height: 16),
                                Text(
                                  'Nothing playing yet',
                                  style: type(23, weight: FontWeight.w700),
                                ),
                                const SizedBox(height: 20),
                                FilledButton(
                                  onPressed: session.preparing
                                      ? null
                                      : session.startFlow,
                                  child: Text('Start ${session.modeName}'),
                                ),
                                TextButton(
                                  onPressed: openFlow,
                                  child: const Text('Tune Flow'),
                                ),
                              ],
                            ),
                          )
                        else
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  InkWell(
                                    onTap: selectMode,
                                    child: SizedBox(
                                      height: 44,
                                      child: Row(
                                        children: [
                                          Text(
                                            session.modeName,
                                            style: type(
                                              14,
                                              weight: FontWeight.w700,
                                            ),
                                          ),
                                          const SizedBox(width: 7),
                                          glyph('chevron-down', 15),
                                        ],
                                      ),
                                    ),
                                  ),
                                  Container(
                                    height: 13,
                                    width: 1,
                                    color: Colors.white24,
                                    margin: const EdgeInsets.symmetric(
                                      horizontal: 13,
                                    ),
                                  ),
                                  Flexible(
                                    child: InkWell(
                                      onTap: selectSource,
                                      child: Padding(
                                        padding: const EdgeInsets.symmetric(
                                          vertical: 11,
                                        ),
                                        child: line(
                                          session.sourceName,
                                          type(14, color: muted),
                                        ),
                                      ),
                                    ),
                                  ),
                                  action(
                                    'sliders-horizontal',
                                    'Tune Flow',
                                    openFlow,
                                    size: 17,
                                    color: muted,
                                  ),
                                ],
                              ),
                              if (hasLiveVibe) ...[
                                LiveVibeChip(session),
                                const SizedBox(height: 8),
                              ],
                              Text(
                                t.title,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: type(
                                  t.title.length < 11
                                      ? 40
                                      : t.title.length < 18 && !narrow
                                      ? 33
                                      : 26,
                                  weight: FontWeight.w800,
                                  spacing: -1.4,
                                ),
                              ),
                              const SizedBox(height: 4),
                              line(t.artist, type(19, color: muted)),
                              SizedBox(height: compact ? 12 : 22),
                              RepaintBoundary(
                                child: SeekBar(session, key: ValueKey(t.id)),
                              ),
                              SizedBox(height: compact ? 10 : 16),
                              // 7-button player row:
                              // Availability, Dislike, Prev, Play/Pause, Next, Like, More
                              Row(
                                mainAxisAlignment:
                                    MainAxisAlignment.spaceBetween,
                                children: [
                                  AvailabilityButton(
                                    session,
                                    t,
                                    compact: narrow,
                                  ),
                                  SizedBox(
                                    width: narrow ? 36 : 40,
                                    height: 44,
                                    child: IconButton(
                                      padding: EdgeInsets.zero,
                                      tooltip: 'Dislike',
                                      onPressed: () => session.toggleDislike(t),
                                      icon: Icon(
                                        session.disliked(t)
                                            ? Icons.heart_broken_rounded
                                            : Icons.heart_broken_outlined,
                                        size: narrow ? 22 : 24,
                                        color: session.disliked(t)
                                            ? accent
                                            : muted,
                                      ),
                                    ),
                                  ),
                                  skip(
                                    session,
                                    previous: true,
                                    compact: narrow,
                                  ),
                                  PlayButton(
                                    session,
                                    large: true,
                                    size: narrow ? 56 : 64,
                                  ),
                                  skip(session, compact: narrow),
                                  heart(
                                    session,
                                    t,
                                    size: narrow ? 22 : 24,
                                    width: narrow ? 36 : 40,
                                  ),
                                  action(
                                    'ellipsis',
                                    'More',
                                    more,
                                    size: 20,
                                    color: muted,
                                    width: narrow ? 36 : 40,
                                  ),
                                ],
                              ),
                              SizedBox(height: compact ? 12 : 20),
                              const Divider(height: 1, color: hairline),
                              Row(
                                children: [
                                  InkWell(
                                    onTap: openQueue,
                                    child: SizedBox(
                                      height: 48,
                                      child: Row(
                                        children: [
                                          Text(
                                            'QUEUE',
                                            style: type(
                                              13,
                                              color: muted,
                                              weight: FontWeight.w700,
                                              spacing: 1.3,
                                            ),
                                          ),
                                          const SizedBox(width: 6),
                                          glyph('chevron-right', 16, muted),
                                        ],
                                      ),
                                    ),
                                  ),
                                  const Spacer(),
                                  action(
                                    'shuffle',
                                    'Shuffle',
                                    session.queue.length - session.index > 2
                                        ? session.shuffle
                                        : null,
                                    size: 18,
                                    color: muted,
                                  ),
                                ],
                              ),
                              if (next != null && !tiny)
                                InkWell(
                                  onTap: openQueue,
                                  child: SizedBox(
                                    height: 54,
                                    child: Row(
                                      children: [
                                        art(session, next, 43),
                                        const SizedBox(width: 12),
                                        Expanded(
                                          child: meta(
                                            next.title,
                                            next.artist,
                                            size: 15,
                                          ),
                                        ),
                                        if (next.duration > Duration.zero)
                                          Text(
                                            clock(next.duration),
                                            style: type(12, color: muted),
                                          ),
                                        const SizedBox(width: 14),
                                        glyph('list-music', 20, muted),
                                      ],
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        if (t == null) const SizedBox(height: 48),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class SeekBar extends StatefulWidget {
  final Session session;
  const SeekBar(this.session, {super.key});
  @override
  State<SeekBar> createState() => _SeekBarState();
}

class _SeekBarState extends State<SeekBar> {
  Duration? drag;
  @override
  Widget build(BuildContext context) {
    final s = widget.session;
    return RepaintBoundary(
      child: StreamBuilder<Duration>(
        stream: s.player.positionStream,
        builder: (_, _) {
          final at = drag ?? s.position;
          final end = s.duration;
          final enabled = end > Duration.zero && !s.preparing;
          return Column(
            children: [
              LayoutBuilder(
                builder: (_, bounds) {
                  Duration target(double x) =>
                      end * (x / bounds.maxWidth).clamp(0.0, 1.0);
                  const step = Duration(seconds: 10);
                  final forward = at + step > end ? end : at + step;
                  final back = at < step ? Duration.zero : at - step;
                  return Semantics(
                    label: 'Seek',
                    value: clock(at),
                    increasedValue: enabled ? clock(forward) : null,
                    decreasedValue: enabled ? clock(back) : null,
                    onIncrease: enabled ? () => s.seek(forward) : null,
                    onDecrease: enabled ? () => s.seek(back) : null,
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTapUp: enabled
                          ? (d) => s.seek(target(d.localPosition.dx))
                          : null,
                      onHorizontalDragUpdate: enabled
                          ? (d) =>
                                setState(() => drag = target(d.localPosition.dx))
                          : null,
                      onHorizontalDragCancel: () => setState(() => drag = null),
                      onHorizontalDragEnd: (_) {
                        if (drag != null) s.seek(drag!);
                        setState(() => drag = null);
                      },
                      child: CustomPaint(
                        size: Size(bounds.maxWidth, 48),
                        painter: _Wave(
                          s.current!.id,
                          (at.inMilliseconds / math.max(1, end.inMilliseconds))
                              .clamp(0, 1),
                        ),
                      ),
                    ),
                  );
                },
              ),
              const SizedBox(height: 5),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(clock(at), style: type(12, color: muted)),
                  Text(clock(end), style: type(12, color: muted)),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

// Decorative waveform, with the playhead driven by just_audio.
class _Wave extends CustomPainter {
  final int id;
  final double played;
  _Wave(this.id, this.played);
  @override
  void paint(Canvas canvas, Size size) {
    final pen = Paint()
      ..strokeWidth = 2.1
      ..strokeCap = StrokeCap.round;
    final cursor = size.width * played;
    final count = (size.width / 3.8).round();
    for (int i = 0; i < count; i++) {
      final x = (i + .5) * size.width / count;
      final k = i + 5 * id;
      final h =
          2 +
          (math.sin(k * .18) * 11 + math.cos(k * .51) * 6).abs() *
              (.53 + .6 * math.pow(math.sin(k * 19), 2));
      pen.color = x < cursor ? ink : Colors.white30;
      canvas.drawLine(Offset(x, 24 - h), Offset(x, 24 + h), pen);
    }
    pen.color = accent;
    canvas.drawLine(Offset(cursor, 4), Offset(cursor, 46), pen);
    canvas.drawCircle(Offset(cursor, 4), 3.6, pen);
  }

  @override
  bool shouldRepaint(_Wave old) => played != old.played || id != old.id;
}
