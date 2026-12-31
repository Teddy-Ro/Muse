import 'dart:async';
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
    final dim = size ?? (large ? 58.0 : 42.0);
    return ListenableBuilder(
      listenable: session,
      builder: (_, _) => StreamBuilder<bool>(
        stream: session.player.playingStream,
        initialData: session.player.playing,
        builder: (_, snapshot) {
          final playing = snapshot.data == true || session.player.playing;
          final busyLoading = session.isBusyLoading;
          final canPause = busyLoading || playing;
          return IconButton(
            style: IconButton.styleFrom(
              backgroundColor: large ? ink : null,
              shape: const RoundedRectangleBorder(
                borderRadius: BorderRadius.zero,
              ),
              fixedSize: Size.square(dim),
              padding: EdgeInsets.zero,
            ),
            tooltip: canPause ? 'Pause' : 'Play',
            onPressed: () {
              if (session.preparing) {
                session.cancelLoad();
              } else {
                session.toggle();
              }
            },
            icon: busyLoading
                ? Stack(
                    alignment: Alignment.center,
                    children: [
                      SizedBox.square(
                        dimension: large ? dim - 16 : 28,
                        child: CircularProgressIndicator(
                          strokeWidth: 2.0,
                          color: large ? Colors.black54 : accent,
                        ),
                      ),
                      Icon(
                        Icons.pause_rounded,
                        size: large ? 24 : 18,
                        color: large ? bg : ink,
                      ),
                    ],
                  )
                : Icon(
                    playing ? Icons.pause_rounded : Icons.play_arrow_rounded,
                    size: large ? 34 : 28,
                    color: large ? bg : ink,
                  ),
          );
        },
      ),
    );
  }
}

Widget skip(Session session, {bool previous = false, bool compact = false}) {
  final allowed = previous ? session.index > 0 : session.hasNext;
  return SizedBox(
    width: compact ? 34 : 42,
    height: compact ? 38 : 44,
    child: IconButton(
      padding: EdgeInsets.zero,
      tooltip: previous ? 'Previous' : 'Next',
      onPressed: allowed
          ? () => previous ? session.skipPrevious() : session.skipNext()
          : null,
      icon: Icon(
        previous ? Icons.skip_previous_rounded : Icons.skip_next_rounded,
        size: compact ? 24 : 30,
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
        const Icon(Icons.check_circle_outline_rounded, size: 20, color: ink),
        'On device',
        null,
      ),
      'server' => (
        const Icon(Icons.circle_outlined, size: 20, color: muted),
        'Available on server',
        () => session.downloadTrack(track),
      ),
      'loading' => (
        const SizedBox.square(
          dimension: 18,
          child: CircularProgressIndicator(strokeWidth: 2, color: ink),
        ),
        'Downloading…',
        null,
      ),
      'failed' => (
        const Icon(Icons.highlight_off_rounded, size: 20, color: accent),
        'Download failed — tap to retry',
        () => session.downloadTrack(track),
      ),
      _ => (
        const Icon(Icons.add_circle_outline_rounded, size: 20, color: ink),
        'Download track',
        () => session.downloadTrack(track),
      ),
    };

    return SizedBox(
      width: compact ? 34 : 40,
      height: 40,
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
        color: accentSoft,
        border: Border.all(color: accentLine),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.auto_awesome_rounded, size: 13, color: accent),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: type(11.5, color: ink, weight: FontWeight.w600),
            ),
          ),
          const SizedBox(width: 2),
          SizedBox(
            width: 24,
            height: 24,
            child: IconButton(
              padding: EdgeInsets.zero,
              tooltip: 'Reset live vibe',
              onPressed: session.resetVibe,
              icon: const Icon(Icons.close_rounded, size: 14, color: ink),
            ),
          ),
        ],
      ),
    );
  }
}

/// Smooth horizontal PageView synchronized with `session.queue` and `session.index`.
class _QueuePager extends StatefulWidget {
  final Session session;
  final Widget Function(BuildContext context, Track track) itemBuilder;
  const _QueuePager({required this.session, required this.itemBuilder});

  @override
  State<_QueuePager> createState() => _QueuePagerState();
}

class _QueuePagerState extends State<_QueuePager> {
  late PageController _controller;
  int _lastIndex = 0;

  @override
  void initState() {
    super.initState();
    _lastIndex = widget.session.index;
    _controller = PageController(initialPage: _lastIndex);
  }

  @override
  void didUpdateWidget(_QueuePager oldWidget) {
    super.didUpdateWidget(oldWidget);
    final target = widget.session.index;
    if (target != _lastIndex && _controller.hasClients) {
      final delta = (target - _lastIndex).abs();
      _lastIndex = target;
      if (delta == 1) {
        unawaited(
          _controller.animateToPage(
            target,
            duration: const Duration(milliseconds: 240),
            curve: Curves.easeOutCubic,
          ),
        );
      } else {
        _controller.jumpToPage(target);
      }
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final q = widget.session.queue;
    if (q.isEmpty) return const SizedBox.shrink();
    return PageView.builder(
      controller: _controller,
      itemCount: q.length,
      onPageChanged: (page) {
        if (page != widget.session.index) {
          _lastIndex = page;
          unawaited(widget.session.jump(page));
        }
      },
      itemBuilder: (ctx, i) => widget.itemBuilder(ctx, q[i].track),
    );
  }
}

/// Monolith collapsed bottom mini-player: sharp 0px strip with top red progress line,
/// smooth horizontal swipe between tracks, and ONLY Heart + Play/Pause on the right.
class MiniPlayer extends StatelessWidget {
  final Session session;
  final VoidCallback open;
  const MiniPlayer(this.session, this.open, {super.key});

  @override
  Widget build(BuildContext context) {
    final t = session.current;
    if (t == null) return const SizedBox.shrink();
    return Container(
      height: 62,
      decoration: const BoxDecoration(
        color: surface,
        border: Border(top: BorderSide(color: hairline)),
      ),
      child: Stack(
        children: [
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            child: RepaintBoundary(
              child: StreamBuilder<Duration>(
                stream: session.player.positionStream,
                builder: (_, _) => LinearProgressIndicator(
                  minHeight: 2,
                  color: accent,
                  backgroundColor: Colors.transparent,
                  value:
                      (session.position.inMilliseconds /
                              math.max(1, session.duration.inMilliseconds))
                          .clamp(0.0, 1.0),
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 2, 6, 0),
            child: Row(
              children: [
                Expanded(
                  child: _QueuePager(
                    session: session,
                    itemBuilder: (_, track) => InkWell(
                      onTap: open,
                      child: Row(
                        children: [
                          art(session, track, 44, radius: 0),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                line(
                                  track.title,
                                  type(13.5, weight: FontWeight.w700),
                                ),
                                const SizedBox(height: 1),
                                line(track.artist, type(12, color: muted)),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                heart(session, t, size: 19, width: 40),
                PlayButton(session, size: 42),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Context-aware left transport button: Boost (⚡) in Flow mode, Shuffle (🔀) in Playlist/Album.
class _ContextLeftButton extends StatelessWidget {
  final Session session;
  final Track track;
  final bool compact;
  const _ContextLeftButton({
    required this.session,
    required this.track,
    this.compact = false,
  });

  @override
  Widget build(BuildContext context) {
    final isFlow = session.waveMode;
    if (isFlow) {
      final active = session.isBoosted(track);
      return SizedBox(
        width: compact ? 34 : 42,
        height: compact ? 38 : 44,
        child: IconButton(
          padding: EdgeInsets.zero,
          tooltip: active ? 'Cancel Boost' : 'Boost similar tracks',
          onPressed: () => session.toggleBoost(track),
          icon: Icon(
            active ? Icons.bolt_rounded : Icons.bolt_outlined,
            size: compact ? 20 : 23,
            color: active ? accent : muted,
          ),
        ),
      );
    }
    final canShuffle = session.queue.length - session.index > 2;
    return SizedBox(
      width: compact ? 34 : 42,
      height: compact ? 38 : 44,
      child: IconButton(
        padding: EdgeInsets.zero,
        tooltip: 'Shuffle',
        onPressed: canShuffle ? session.shuffle : null,
        icon: glyph(
          'shuffle',
          compact ? 17 : 20,
          canShuffle ? muted : Colors.white24,
        ),
      ),
    );
  }
}

class _LoopButton extends StatelessWidget {
  final Session session;
  const _LoopButton({required this.session});

  @override
  Widget build(BuildContext context) {
    final active = session.loopTrack;
    return SizedBox(
      width: 42,
      height: 44,
      child: IconButton(
        padding: EdgeInsets.zero,
        tooltip: active ? 'Disable repeat track' : 'Repeat track',
        onPressed: session.toggleLoop,
        icon: Icon(
          active ? Icons.repeat_one_rounded : Icons.repeat_rounded,
          size: 22,
          color: active ? accent : muted,
        ),
      ),
    );
  }
}

/// Full-screen expandable Now Playing player (Monolith 0px + Signal Red).
class NowPlayingSheet extends StatelessWidget {
  final Session session;
  final VoidCallback openQueue;
  final VoidCallback more;
  final ValueChanged<String>? onArtistTap;

  const NowPlayingSheet({
    super.key,
    required this.session,
    required this.openQueue,
    required this.more,
    this.onArtistTap,
  });

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: session,
    builder: (ctx, _) {
      final t = session.current;
      if (t == null) {
        return const Scaffold(body: Center(child: Text('Nothing playing')));
      }
      final ctxLabel = session.waveMode
          ? 'FLOW · ${session.modeName.toUpperCase()}'
          : session.queue[session.index].from.toUpperCase();
      return Scaffold(
        backgroundColor: bg,
        body: SafeArea(
          child: LayoutBuilder(
            builder: (_, bounds) {
              final padX = bounds.maxWidth <= 360 ? 16.0 : 22.0;
              final coverSide = math
                  .min(bounds.maxWidth - padX * 2, bounds.maxHeight * 0.44)
                  .clamp(160.0, 360.0);
              final hasLiveVibe = session.liveVibe?['active'] == true;
              return Padding(
                padding: EdgeInsets.symmetric(horizontal: padX),
                child: Column(
                  children: [
                    // Header: Collapse | Now Playing + context | Queue
                    SizedBox(
                      height: 52,
                      child: Row(
                        children: [
                          SizedBox(
                            width: 40,
                            height: 40,
                            child: IconButton(
                              padding: EdgeInsets.zero,
                              tooltip: 'Collapse player',
                              onPressed: () => Navigator.of(ctx).pop(),
                              icon: const Icon(
                                Icons.keyboard_arrow_down_rounded,
                                size: 26,
                                color: ink,
                              ),
                            ),
                          ),
                          Expanded(
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Text(
                                  'NOW PLAYING',
                                  style: type(
                                    11,
                                    color: ink,
                                    weight: FontWeight.w800,
                                    spacing: 1.4,
                                  ),
                                ),
                                const SizedBox(height: 1),
                                line(
                                  ctxLabel,
                                  type(
                                    10.5,
                                    color: muted,
                                    weight: FontWeight.w600,
                                    spacing: 0.9,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          SizedBox(
                            width: 40,
                            height: 40,
                            child: IconButton(
                              padding: EdgeInsets.zero,
                              tooltip: 'Queue',
                              onPressed: () {
                                Navigator.of(ctx).pop();
                                openQueue();
                              },
                              icon: glyph('list-music', 20, ink),
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (hasLiveVibe) ...[
                      const SizedBox(height: 4),
                      LiveVibeChip(session),
                    ],
                    const Spacer(),
                    // Swipeable square cover art carousel
                    SizedBox(
                      width: coverSide,
                      height: coverSide,
                      child: Container(
                        decoration: BoxDecoration(
                          border: Border.all(color: hairline),
                        ),
                        child: _QueuePager(
                          session: session,
                          itemBuilder: (_, track) =>
                              art(session, track, coverSide, radius: 0),
                        ),
                      ),
                    ),
                    const Spacer(),
                    // Row: [ Bordered Like ] — Title / Artist — [ Bordered More ]
                    Row(
                      children: [
                        Container(
                          decoration: BoxDecoration(
                            border: Border.all(color: hairline),
                          ),
                          child: heart(session, t, size: 20, width: 42),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            children: [
                              Text(
                                t.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                textAlign: TextAlign.center,
                                style: type(
                                  20,
                                  weight: FontWeight.w800,
                                  spacing: -0.6,
                                ),
                              ),
                              const SizedBox(height: 3),
                              InkWell(
                                onTap: onArtistTap == null
                                    ? null
                                    : () {
                                        Navigator.of(ctx).pop();
                                        onArtistTap!(t.artist);
                                      },
                                child: Text(
                                  t.artist,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  textAlign: TextAlign.center,
                                  style: type(14.5, color: muted),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 12),
                        Container(
                          decoration: BoxDecoration(
                            border: Border.all(color: hairline),
                          ),
                          child: action(
                            'ellipsis',
                            'More',
                            more,
                            size: 20,
                            color: ink,
                            width: 42,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 22),
                    RepaintBoundary(
                      child: SeekBar(session, key: ValueKey(t.id)),
                    ),
                    const SizedBox(height: 18),
                    // 5-button transport row: [Boost / Shuffle] · Prev · Play/Pause · Next · Loop
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        _ContextLeftButton(session: session, track: t),
                        skip(session, previous: true),
                        PlayButton(session, large: true, size: 62),
                        skip(session),
                        _LoopButton(session: session),
                      ],
                    ),
                    const SizedBox(height: 24),
                  ],
                ),
              );
            },
          ),
        ),
      );
    },
  );
}

/// Main Flow Command Deck (Monolith 0px Swiss Grid):
/// - Top row: 50/50 side-by-side squares ([Cover Art] | [Mode / Seed Source])
/// - Track title & clickable artist + Like / More
/// - Compact player row ([Boost/Shuffle] · Prev · Play · Next · inline Waveform)
/// - Live scrollable Queue + History with 3-bar EqualizerBars on active track.
class FlowDeck extends StatelessWidget {
  final Session session;
  final ScrollController queueScroll;
  final VoidCallback openNowPlaying;
  final VoidCallback openSettings;
  final VoidCallback selectMode;
  final VoidCallback selectSource;
  final VoidCallback locateCurrent;
  final void Function(Track track, {int? queueIndex}) more;
  final ValueChanged<String>? onArtistTap;

  const FlowDeck(
    this.session, {
    super.key,
    required this.queueScroll,
    required this.openNowPlaying,
    required this.openSettings,
    required this.selectMode,
    required this.selectSource,
    required this.locateCurrent,
    required this.more,
    this.onArtistTap,
  });

  @override
  Widget build(BuildContext context) {
    final t = session.current;
    final hasLiveVibe = session.liveVibe?['active'] == true;
    final modeTuple = modes[session.mode] ?? modes['mix']!;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Top minimal brand bar
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 6, 8, 6),
          child: Row(
            children: [
              glyph('brand', 26),
              const SizedBox(width: 7),
              Text(
                'Muse',
                style: type(20, weight: FontWeight.w800, spacing: -1.0),
              ),
              const Spacer(),
              if (hasLiveVibe) ...[
                Flexible(child: LiveVibeChip(session)),
                const SizedBox(width: 6),
              ],
              action('settings', 'Settings', openSettings, size: 19),
            ],
          ),
        ),
        if (t == null)
          Expanded(
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    glyph('brand', 88),
                    const SizedBox(height: 16),
                    Text(
                      'Nothing playing yet',
                      style: type(21, weight: FontWeight.w700),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: session.preparing ? null : session.startFlow,
                      child: Text('Start ${session.modeName}'),
                    ),
                    const SizedBox(height: 8),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        TextButton(
                          onPressed: selectMode,
                          child: Text('Mode: ${session.modeName}'),
                        ),
                        TextButton(
                          onPressed: selectSource,
                          child: Text('Source: ${session.sourceName}'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          )
        else ...[
          // Top two side-by-side 50/50 squares (Monolith 0px Swiss grid)
          LayoutBuilder(
            builder: (_, bounds) {
              final padX = 14.0;
              final sq = ((bounds.maxWidth - padX * 2 - 1) / 2).clamp(
                120.0,
                195.0,
              );
              return Padding(
                padding: EdgeInsets.symmetric(horizontal: padX),
                child: Container(
                  height: sq,
                  decoration: BoxDecoration(
                    color: surface,
                    border: Border.all(color: hairline),
                  ),
                  child: Row(
                    children: [
                      // Left square: Swipeable cover art -> tap opens full Now Playing
                      SizedBox(
                        width: sq,
                        height: sq,
                        child: _QueuePager(
                          session: session,
                          itemBuilder: (_, track) => InkWell(
                            onTap: openNowPlaying,
                            child: art(session, track, sq, radius: 0),
                          ),
                        ),
                      ),
                      Container(width: 1, height: sq, color: hairline),
                      // Right square: split vertically 50/50 -> Mode (top) + Seed Source (bottom)
                      Expanded(
                        child: Column(
                          children: [
                            Expanded(
                              child: InkWell(
                                onTap: selectMode,
                                child: Padding(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 11,
                                    vertical: 8,
                                  ),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    mainAxisAlignment:
                                        MainAxisAlignment.spaceBetween,
                                    children: [
                                      Row(
                                        mainAxisAlignment:
                                            MainAxisAlignment.spaceBetween,
                                        children: [
                                          Flexible(
                                            child: line(
                                              'MODE',
                                              type(
                                                10,
                                                color: muted,
                                                weight: FontWeight.w700,
                                                spacing: 1.1,
                                              ),
                                            ),
                                          ),
                                          const SizedBox(width: 4),
                                          Container(
                                            width: 6,
                                            height: 6,
                                            color: accent,
                                          ),
                                        ],
                                      ),
                                      Row(
                                        children: [
                                          Expanded(
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              mainAxisSize: MainAxisSize.min,
                                              children: [
                                                line(
                                                  session.modeName,
                                                  type(
                                                    15,
                                                    weight: FontWeight.w800,
                                                  ),
                                                ),
                                                line(
                                                  modeTuple.$2,
                                                  type(10.5, color: muted),
                                                ),
                                              ],
                                            ),
                                          ),
                                          const SizedBox(width: 4),
                                          glyph(modeTuple.$3, 15, muted),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                            Container(height: 1, color: hairline),
                            Expanded(
                              child: InkWell(
                                onTap: selectSource,
                                child: Padding(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 11,
                                    vertical: 8,
                                  ),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    mainAxisAlignment:
                                        MainAxisAlignment.spaceBetween,
                                    children: [
                                      Row(
                                        mainAxisAlignment:
                                            MainAxisAlignment.spaceBetween,
                                        children: [
                                          Flexible(
                                            child: line(
                                              'SEED SOURCE',
                                              type(
                                                10,
                                                color: muted,
                                                weight: FontWeight.w700,
                                                spacing: 1.1,
                                              ),
                                            ),
                                          ),
                                          const SizedBox(width: 4),
                                          glyph('chevron-down', 13, muted),
                                        ],
                                      ),
                                      Row(
                                        children: [
                                          Expanded(
                                            child: line(
                                              session.sourceName,
                                              type(14, weight: FontWeight.w700),
                                            ),
                                          ),
                                          const SizedBox(width: 4),
                                          glyph('radio', 15, muted),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
          // Track title + artist + like + more
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 10, 6, 4),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      InkWell(
                        onTap: openNowPlaying,
                        child: line(
                          t.title,
                          type(18, weight: FontWeight.w800, spacing: -0.6),
                        ),
                      ),
                      const SizedBox(height: 2),
                      InkWell(
                        onTap: onArtistTap == null
                            ? openNowPlaying
                            : () => onArtistTap!(t.artist),
                        child: line(
                          t.album.isNotEmpty
                              ? '${t.artist} · ${t.album}'
                              : t.artist,
                          type(13, color: muted),
                        ),
                      ),
                    ],
                  ),
                ),
                heart(session, t, size: 19, width: 38),
                action(
                  'ellipsis',
                  'More',
                  () => more(t),
                  size: 19,
                  color: muted,
                  width: 38,
                ),
              ],
            ),
          ),
          // Compact player controls + inline waveform
          Container(
            margin: const EdgeInsets.fromLTRB(14, 2, 14, 6),
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 6),
            decoration: BoxDecoration(
              color: surface,
              border: Border.all(color: hairline),
            ),
            child: Row(
              children: [
                _ContextLeftButton(session: session, track: t, compact: true),
                skip(session, previous: true, compact: true),
                PlayButton(session, large: true, size: 38),
                skip(session, compact: true),
                const SizedBox(width: 6),
                Expanded(
                  child: RepaintBoundary(
                    child: SeekBar(
                      session,
                      key: ValueKey('compact-${t.id}'),
                      compact: true,
                    ),
                  ),
                ),
              ],
            ),
          ),
          // Live Queue header
          Container(
            height: 32,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            decoration: const BoxDecoration(
              border: Border(
                top: BorderSide(color: hairline),
                bottom: BorderSide(color: hairline),
              ),
            ),
            child: Row(
              children: [
                glyph('list-music', 13, muted),
                const SizedBox(width: 6),
                Text(
                  'QUEUE · ${session.queue.length}',
                  style: type(
                    11,
                    color: muted,
                    weight: FontWeight.w700,
                    spacing: 1.1,
                  ),
                ),
                const Spacer(),
                InkWell(
                  onTap: locateCurrent,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 6,
                      vertical: 4,
                    ),
                    child: Text(
                      'TO CURRENT',
                      style: type(
                        10.5,
                        color: accent,
                        weight: FontWeight.w700,
                        spacing: 0.9,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
          // Scrollable Queue + History (current track right under player)
          Expanded(
            child: ListView.builder(
              padding: EdgeInsets.zero,
              controller: queueScroll,
              itemCount: session.queue.length,
              itemBuilder: (_, i) {
                final e = session.queue[i];
                final isPast = i < session.index;
                final isCur = i == session.index;
                return Column(
                  children: [
                    if (i == 0 || e.from != session.queue[i - 1].from)
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14),
                        child: divider(e.from),
                      ),
                    Opacity(
                      opacity: isPast ? 0.56 : 1.0,
                      child: TrackRow(
                        session: session,
                        track: e.track,
                        play: () => session.jump(i),
                        more: () => more(e.track, queueIndex: i),
                        active: isCur,
                      ),
                    ),
                  ],
                );
              },
            ),
          ),
        ],
      ],
    );
  }
}

class SeekBar extends StatefulWidget {
  final Session session;
  final bool compact;
  const SeekBar(this.session, {super.key, this.compact = false});
  @override
  State<SeekBar> createState() => _SeekBarState();
}

class _SeekBarState extends State<SeekBar> {
  Duration? drag;
  @override
  Widget build(BuildContext context) {
    final s = widget.session;
    final barHeight = widget.compact ? 26.0 : 44.0;
    return RepaintBoundary(
      child: StreamBuilder<Duration>(
        stream: s.player.positionStream,
        builder: (_, _) {
          final at = drag ?? s.position;
          final end = s.duration;
          final enabled = end > Duration.zero && !s.preparing;
          return Column(
            mainAxisSize: MainAxisSize.min,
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
                        size: Size(bounds.maxWidth, barHeight),
                        painter: _Wave(
                          s.current!.id,
                          (at.inMilliseconds / math.max(1, end.inMilliseconds))
                              .clamp(0, 1),
                          compact: widget.compact,
                        ),
                      ),
                    ),
                  );
                },
              ),
              SizedBox(height: widget.compact ? 2 : 5),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    clock(at),
                    style: type(widget.compact ? 10 : 12, color: muted),
                  ),
                  Text(
                    clock(end),
                    style: type(widget.compact ? 10 : 12, color: muted),
                  ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

// Sharp rectangular Monolith waveform, with the playhead driven by just_audio.
class _Wave extends CustomPainter {
  final int id;
  final double played;
  final bool compact;
  _Wave(this.id, this.played, {this.compact = false});
  @override
  void paint(Canvas canvas, Size size) {
    final pen = Paint()
      ..strokeWidth = compact ? 1.8 : 2.1
      ..strokeCap = StrokeCap.butt;
    final mid = size.height / 2;
    final maxAmp = mid - 3;
    final cursor = size.width * played;
    final count = (size.width / (compact ? 4.2 : 3.8)).round().clamp(12, 120);
    for (int i = 0; i < count; i++) {
      final x = (i + .5) * size.width / count;
      final k = i + 5 * id;
      final normH =
          (math.sin(k * .18) * 0.58 + math.cos(k * .51) * 0.32).abs() *
          (.53 + .55 * math.pow(math.sin(k * 19), 2));
      final h = 2.0 + normH.clamp(0.0, 1.0) * maxAmp;
      pen.color = x < cursor ? ink : Colors.white24;
      canvas.drawLine(Offset(x, mid - h), Offset(x, mid + h), pen);
    }
    pen.color = accent;
    pen.strokeWidth = 2.0;
    canvas.drawLine(Offset(cursor, 2), Offset(cursor, size.height - 2), pen);
  }

  @override
  bool shouldRepaint(_Wave old) =>
      played != old.played || id != old.id || compact != old.compact;
}
