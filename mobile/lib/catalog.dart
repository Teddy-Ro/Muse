import 'dart:async';
import 'package:just_audio/just_audio.dart';
import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';
import 'visuals.dart';

class Catalog extends StatefulWidget {
  final Session session;
  final String page;
  final VoidCallback listen, newList;
  final ValueChanged<Track> more;

  const Catalog(
    this.session,
    this.page, {
    super.key,
    required this.listen,
    required this.newList,
    required this.more,
  });
  @override
  State<Catalog> createState() => _CatalogState();
}

class _CatalogState extends State<Catalog> {
  static const tabs = ['Playlists', 'Albums', 'Artists', 'Tracks'];
  final field = TextEditingController();
  final scroll = ScrollController();
  final groups = <Json>[];
  final tracks = <Entry>[];
  final hits = <SearchHit>[];
  final _busyHitTokens = <String>{};

  Session get session => widget.session;
  bool get library => widget.page == 'Library';
  bool get history => widget.page == 'History';
  bool get isSearchPage => !library && !history;

  int tab = 0, revision = 0, offset = 0;
  String query = '';
  Json? group;
  bool liked = false, loading = false, more = false, onlineMode = false;
  String? error;
  Timer? debounce;

  bool get grid => library && group == null && tab != 3;
  bool get favorites => tab == 0 && group?['id'] == -1;
  String get title => group?['name'] ?? widget.page;

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    revision++;
    debounce?.cancel();
    field.dispose();
    scroll.dispose();
    super.dispose();
  }

  Map<String, String> get filters {
    final g = group;
    if (g == null) return {};
    return switch (tab) {
      0 => favorites ? {} : {'list': '${g['id']}'},
      1 => {'artist': g['artist'], 'album': g['name']},
      _ => {'artist': g['name']},
    };
  }

  Future<void> load({bool append = false}) async {
    debounce?.cancel();
    final token = ++revision;
    if (!append && scroll.hasClients) scroll.jumpTo(0);
    setState(() {
      if (!append) {
        query = field.text.trim();
        offset = 0;
        groups.clear();
        tracks.clear();
        hits.clear();
      }
      more = false;
      error = null;
      loading = !(isSearchPage && onlineMode && query.isEmpty);
    });
    if (isSearchPage && onlineMode) {
      if (query.isEmpty) return;
      try {
        final found = await session.api.searchSources(query);
        if (token != revision) return;
        hits.addAll(found);
      } catch (e) {
        if (token != revision) return;
        if (e is MuseError && e.status == 401) session.onError(e);
        error = e is MuseError ? e.message : 'Could not search online sources.';
      } finally {
        if (token == revision) setState(() => loading = false);
      }
      return;
    }

    try {
      if (grid && tab == 0) {
        final state = await session.api.request('state');
        if (token != revision) return;
        session.lists = (state['lists'] as List).cast<Json>();
        return;
      }
      final result = await session.api.browse(
        history
            ? 'history'
            : grid
            ? tabs[tab].toLowerCase()
            : 'tracks',
        query: group == null ? query : '',
        liked: liked || favorites,
        filters: filters,
        offset: offset,
      );
      if (token != revision) return;
      final rows = (result['rows'] as List).cast<Json>();
      offset += rows.length;
      more = result['more'] == true;
      if (grid) {
        groups.addAll(rows);
      } else if (history) {
        for (final row in rows) {
          final entry = row['track'] as Json;
          if (Track.available(entry)) {
            tracks.add((
              track: Track(entry),
              from: (row['source']?['name'] as String?) ?? 'History',
            ));
          }
        }
      } else {
        tracks.addAll(Session.entries(Track.fromRows(result), title));
      }
    } catch (e) {
      if (token != revision) return;
      if (e is MuseError && e.status == 401) session.onError(e);
      error = e is MuseError ? e.message : 'Could not load your music.';
    } finally {
      if (token == revision) setState(() => loading = false);
    }
  }

  void switchTab(int i) {
    tab = i;
    group = null;
    liked = false;
    field.clear();
    load();
  }

  void switchSearchScope(bool online) {
    if (onlineMode == online) return;
    setState(() => onlineMode = online);
    load();
  }

  Future<void> playOnlineHit(int idx) async {
    final hit = hits[idx];
    if (!_busyHitTokens.add(hit.token)) return;
    setState(() {});
    try {
      final res = await session.api.playSearchHit(hit.token);
      if (!mounted) return;
      if (res['track'] is Map) {
        final track = Track(Map<String, dynamic>.from(res['track'] as Map));
        hits[idx] = hit.copyWith(inLibrary: track.id, liked: track.liked);
        if (await session.play([(track: track, from: 'Online')], 0) &&
            mounted) {
          widget.listen();
        }
      }
    } catch (e) {
      if (mounted) session.onError(e);
    } finally {
      _busyHitTokens.remove(hit.token);
      if (mounted) setState(() {});
    }
  }

  Future<void> likeOnlineHit(int idx) async {
    final hit = hits[idx];
    if (!_busyHitTokens.add('like:${hit.token}')) return;
    setState(() {});
    try {
      final res = await session.api.likeSearchHit(
        hit.token,
        unlike: hit.liked,
      );
      if (!mounted) return;
      final trackMap = res['track'] as Map?;
      final id = (res['id'] as num?)?.toInt() ?? hit.inLibrary;
      final nowLiked = trackMap != null
          ? (trackMap['liked'] == 1 || trackMap['liked'] == true)
          : !hit.liked;
      hits[idx] = hit.copyWith(inLibrary: id, liked: nowLiked);
    } catch (e) {
      if (mounted) session.onError(e);
    } finally {
      _busyHitTokens.remove('like:${hit.token}');
      if (mounted) setState(() {});
    }
  }

  Future<void> addOnlineHit(int idx) async {
    final hit = hits[idx];
    if (!_busyHitTokens.add('add:${hit.token}')) return;
    setState(() {});
    try {
      final res = await session.api.addSearchHit(hit.token);
      if (!mounted) return;
      final id = (res['id'] as num?)?.toInt() ?? hit.inLibrary ?? -1;
      hits[idx] = hit.copyWith(inLibrary: id);
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(const SnackBar(content: Text('Added to library')));
    } catch (e) {
      if (mounted) session.onError(e);
    } finally {
      _busyHitTokens.remove('add:${hit.token}');
      if (mounted) setState(() {});
    }
  }

  Widget searchScopeToggle() => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Container(
      height: 36,
      decoration: BoxDecoration(
        color: surface,
        border: Border.all(color: hairline),
      ),
      child: Row(
        children: [
          for (final (label, online) in [('Library', false), ('Online', true)])
            Expanded(
              child: InkWell(
                onTap: () => switchSearchScope(online),
                child: Container(
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: onlineMode == online ? accent : Colors.transparent,
                  ),
                  child: Text(
                    label.toUpperCase(),
                    style: type(
                      12,
                      color: onlineMode == online ? ink : muted,
                      weight: FontWeight.w700,
                      spacing: 0.9,
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );

  Widget filtersBar() => Padding(
    padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
    child: Column(
      children: [
        if (isSearchPage) searchScopeToggle(),
        if (library)
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              for (int i = 0; i < tabs.length; i++)
                Flexible(
                  child: InkWell(
                    onTap: () => switchTab(i),
                    child: Container(
                      height: 44,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        border: Border(
                          bottom: BorderSide(
                            color: tab == i ? accent : hairline,
                            width: tab == i ? 2 : 1,
                          ),
                        ),
                      ),
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          tabs[i],
                          style: type(
                            15,
                            color: tab == i ? ink : muted,
                            weight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: field,
                autofocus: !library,
                style: type(15),
                textInputAction: TextInputAction.search,
                decoration: InputDecoration(
                  hintText: library
                      ? 'Filter library'
                      : onlineMode
                      ? 'Search online sources'
                      : 'Track or artist',
                  hintStyle: type(14, color: muted),
                  isDense: true,
                  contentPadding: const EdgeInsets.symmetric(vertical: 12),
                  prefixIcon: Padding(
                    padding: const EdgeInsets.all(13),
                    child: glyph('search', 18, muted),
                  ),
                  suffixIcon: field.text.isEmpty
                      ? null
                      : IconButton(
                          tooltip: 'Clear',
                          onPressed: () {
                            field.clear();
                            load();
                          },
                          icon: const Icon(Icons.close, size: 18),
                        ),
                ),
                onChanged: (_) {
                  revision++;
                  debounce?.cancel();
                  debounce = Timer(
                    Duration(milliseconds: onlineMode ? 450 : 320),
                    load,
                  );
                  setState(() {});
                },
                onSubmitted: (_) => load(),
              ),
            ),
            if (library && tab != 0) ...[
              const SizedBox(width: 9),
              DecoratedBox(
                decoration: BoxDecoration(
                  color: panel,
                  borderRadius: BorderRadius.circular(9),
                ),
                child: IconButton(
                  tooltip: 'Liked only',
                  onPressed: () {
                    liked = !liked;
                    load();
                  },
                  icon: liked
                      ? const Icon(Icons.favorite, color: accent, size: 20)
                      : glyph('heart', 18),
                ),
              ),
            ],
          ],
        ),
      ],
    ),
  );

  Widget onlineHitRow(int idx) {
    final hit = hits[idx];
    final playingBusy = _busyHitTokens.contains(hit.token);
    final inLib = hit.inLibrary != null;
    final dur = hit.duration > 0
        ? ' · ${clock(Duration(seconds: hit.duration))}'
        : '';
    final sub =
        '${hit.artist}${hit.source.isNotEmpty ? ' · ${hit.source}' : ''}$dur';
    return Container(
      height: session.compact ? 58 : 68,
      margin: const EdgeInsets.symmetric(horizontal: 6),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: hairline)),
      ),
      child: Row(
        children: [
          Expanded(
            child: InkWell(
              onTap: playingBusy ? null : () => playOnlineHit(idx),
              child: Row(
                children: [
                  const SizedBox(width: 14),
                  Stack(
                    alignment: Alignment.center,
                    children: [
                      remoteCover(
                        hit.coverUrl,
                        session.compact ? 36 : 42,
                        radius: 4,
                      ),
                      if (playingBusy)
                        const SizedBox.square(
                          dimension: 18,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: accent,
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(width: 10),
                  Expanded(child: meta(hit.title, sub)),
                ],
              ),
            ),
          ),
          SizedBox(
            width: 40,
            height: 44,
            child: IconButton(
              padding: EdgeInsets.zero,
              tooltip: hit.liked ? 'Remove from Favorites' : 'Add to Favorites',
              onPressed: () => likeOnlineHit(idx),
              icon: hit.liked
                  ? const Icon(Icons.favorite_rounded, color: accent, size: 20)
                  : glyph('heart', 18, muted),
            ),
          ),
          SizedBox(
            width: 40,
            height: 44,
            child: IconButton(
              padding: EdgeInsets.zero,
              tooltip: inLib ? 'In library' : 'Add to library',
              onPressed: inLib ? null : () => addOnlineHit(idx),
              icon: Icon(
                inLib ? Icons.check_rounded : Icons.add_rounded,
                size: 21,
                color: inLib ? accent : ink,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget card(Json item) {
    final subtitle = tab == 1
        ? item['artist'] as String
        : '${item['n'] ?? item['count']} tracks';
    return InkWell(
      onTap: () {
        FocusScope.of(context).unfocus();
        group = item;
        load();
      },
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: LayoutBuilder(
              builder: (_, b) {
                if (tab == 0) {
                  final rawCovers = (item['covers'] as List?) ?? const [];
                  final covers = [
                    for (final c in rawCovers) c?.toString(),
                  ];
                  return PlaylistMosaicCover(
                    api: session.api,
                    covers: covers,
                    size: b.maxWidth,
                    isFavorites: item['id'] == -1,
                  );
                }
                return Container(
                  decoration: BoxDecoration(
                    border: Border.all(color: hairline),
                  ),
                  child: cover(session.api, item['cover'], b.maxWidth, radius: 0),
                );
              },
            ),
          ),
          const SizedBox(height: 6),
          meta(item['name'], subtitle, size: 14.5),
        ],
      ),
    );
  }

  Widget _detailHeader(List<Entry> visible) {
    final g = group!;
    final isArtist = tab == 2;
    final isPlaylist = tab == 0;
    final rawCovers = (g['covers'] as List?) ?? const [];
    final plCovers = [for (final c in rawCovers) c?.toString()];
    final firstTrackCover = visible
        .where((e) => e.track.cover)
        .map((e) => '/api/cover/${e.track.id}')
        .firstOrNull;
    final coverPath = g['cover']?.toString() ?? firstTrackCover;

    Future<void> playAll({bool shuffled = false}) async {
      if (visible.isEmpty) return;
      final list = List<Entry>.of(visible);
      if (shuffled) list.shuffle();
      if (await session.play(list, 0) && mounted) {
        widget.listen();
      }
    }

    if (isArtist) {
      // Editorial Artist Header: Metadata + Bold Name left, Square Portrait right, [Play | Flow | Shuffle]
      return Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'ARTIST',
                        style: type(
                          10.5,
                          color: accent,
                          weight: FontWeight.w700,
                          spacing: 1.2,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        g['name']?.toString() ?? '',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: type(24, weight: FontWeight.w800, spacing: -0.9),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${visible.length} tracks in library',
                        style: type(12.5, color: muted),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                Container(
                  decoration: BoxDecoration(border: Border.all(color: hairline)),
                  child: cover(session.api, coverPath, 96, radius: 0),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Row(
              spacing: 8,
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: visible.isEmpty ? null : () => playAll(),
                    icon: const Icon(Icons.play_arrow_rounded, size: 19),
                    label: const Text('Play'),
                  ),
                ),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      await session.startFromArtist(g['name'].toString());
                      if (mounted && session.current != null) widget.listen();
                    },
                    icon: glyph('radio', 15, ink),
                    label: const Text('Flow'),
                  ),
                ),
                SizedBox(
                  width: 44,
                  height: 40,
                  child: OutlinedButton(
                    style: OutlinedButton.styleFrom(padding: EdgeInsets.zero),
                    onPressed: visible.isEmpty
                        ? null
                        : () => playAll(shuffled: true),
                    child: glyph('shuffle', 16, ink),
                  ),
                ),
              ],
            ),
          ],
        ),
      );
    }

    // Album / Playlist Detail Hero Header: [Square Cover | Kicker + Title + Subtitle] + [Play | Shuffle]
    final kicker = isPlaylist
        ? 'PLAYLIST · ${visible.length} TRACKS'
        : 'ALBUM · ${visible.length} SONGS${(g['year']?.toString().isNotEmpty ?? false) ? ' · ${g['year']}' : ''}';
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              isPlaylist
                  ? PlaylistMosaicCover(
                      api: session.api,
                      covers: plCovers.isNotEmpty
                          ? plCovers
                          : [
                              for (final e in visible.where((x) => x.track.cover).take(4))
                                '/api/cover/${e.track.id}',
                            ],
                      size: 108,
                      isFavorites: g['id'] == -1,
                    )
                  : Container(
                      decoration: BoxDecoration(
                        border: Border.all(color: hairline),
                      ),
                      child: cover(session.api, coverPath, 108, radius: 0),
                    ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      kicker,
                      style: type(
                        10.5,
                        color: muted,
                        weight: FontWeight.w700,
                        spacing: 1.0,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      g['name']?.toString() ?? '',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: type(21, weight: FontWeight.w800, spacing: -0.7),
                    ),
                    if (!isPlaylist && (g['artist']?.toString().isNotEmpty ?? false)) ...[
                      const SizedBox(height: 3),
                      Text(
                        g['artist'].toString(),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: type(13.5, color: muted),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            spacing: 8,
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: visible.isEmpty ? null : () => playAll(),
                  icon: const Icon(Icons.play_arrow_rounded, size: 19),
                  label: const Text('Play'),
                ),
              ),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: visible.isEmpty
                      ? null
                      : () => playAll(shuffled: true),
                  icon: glyph('shuffle', 15, ink),
                  label: const Text('Shuffle'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final cards = tab == 0
        ? <Json>[
                {'id': -1, 'name': 'Favorites', 'n': 'Liked'},
                ...session.lists,
              ]
              .where(
                (l) => l['name'].toString().toLowerCase().contains(
                  query.toLowerCase(),
                ),
              )
              .toList()
        : groups;
    final visible = liked || favorites
        ? tracks.where((e) => session.liked(e.track)).toList()
        : tracks;
    final isOnline = isSearchPage && onlineMode;
    final empty = isOnline
        ? hits.isEmpty
        : grid
        ? cards.isEmpty
        : visible.isEmpty;
    final cardCaptionExtent = MediaQuery.textScalerOf(context).scale(40) + 6;
    return PopScope(
      canPop: group == null,
      onPopInvokedWithResult: (popped, _) {
        if (!popped && group != null) {
          group = null;
          load();
        }
      },
      child: Column(
        children: [
          heading(
            title,
            group != null
                ? action('chevron-down', 'Back to Library', () {
                    group = null;
                    load();
                  })
                : library
                ? action('plus', 'New playlist', widget.newList)
                : null,
          ),
          if (group == null && !history) filtersBar(),
          Expanded(
            child: RefreshIndicator(
              onRefresh: load,
              child: CustomScrollView(
                controller: scroll,
                physics: const AlwaysScrollableScrollPhysics(),
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                slivers: [
                  if (group != null && !isOnline && !grid)
                    SliverToBoxAdapter(child: _detailHeader(visible)),
                  if (isOnline)
                    SliverList.builder(
                      itemCount: hits.length,
                      itemBuilder: (_, i) => onlineHitRow(i),
                    )
                  else if (grid)
                    SliverPadding(
                      padding: const EdgeInsets.symmetric(horizontal: 20),
                      sliver: SliverLayoutBuilder(
                        builder: (_, constraints) {
                          final width = constraints.crossAxisExtent;
                          final columns = (width / 210).ceil().clamp(2, 5);
                          return SliverGrid.builder(
                            gridDelegate:
                                SliverGridDelegateWithFixedCrossAxisCount(
                                  crossAxisCount: columns,
                                  mainAxisSpacing: 16,
                                  crossAxisSpacing: 16,
                                  mainAxisExtent:
                                      (width - 16 * (columns - 1)) / columns +
                                      cardCaptionExtent,
                                ),
                            itemCount: cards.length,
                            itemBuilder: (_, i) => card(cards[i]),
                          );
                        },
                      ),
                    )
                  else
                    SliverList.builder(
                      itemCount: visible.length,
                      itemBuilder: (_, i) {
                        final e = visible[i];
                        return Column(
                          children: [
                            if (history &&
                                (i == 0 || visible[i - 1].from != e.from))
                              Padding(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 20,
                                ),
                                child: divider(e.from),
                              ),
                            TrackRow(
                              session: session,
                              track: e.track,
                              number: group != null ? i + 1 : null,
                              active: session.current?.id == e.track.id,
                              more: () => widget.more(e.track),
                              play: () async {
                                if (await session.play(visible, i) && mounted) {
                                  widget.listen();
                                }
                              },
                            ),
                          ],
                        );
                      },
                    ),
                  SliverToBoxAdapter(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        children: [
                          if (loading)
                            const CircularProgressIndicator()
                          else ...[
                            if (error != null || empty)
                              Text(
                                error ??
                                    (isOnline
                                        ? (query.isEmpty
                                              ? 'Enter a track or artist name'
                                              : 'No results found')
                                        : grid
                                        ? 'No results'
                                        : 'No playable tracks here.'),
                                style: type(15, color: muted),
                              ),
                            if (error != null || more)
                              TextButton(
                                onPressed: () => load(append: offset > 0),
                                child: Text(
                                  error != null ? 'Retry' : 'Show more',
                                ),
                              ),
                          ],
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

Future<void> showReplaceVersionSheet(
  BuildContext context,
  Session session,
  Track track, {
  AudioPlayer? previewPlayer,
}) => showModalBottomSheet<void>(
  context: context,
  useSafeArea: true,
  showDragHandle: true,
  isScrollControlled: true,
  builder: (_) => _ReplaceVersionSheet(
    session: session,
    track: track,
    previewPlayer: previewPlayer,
  ),
);

class _ReplaceVersionSheet extends StatefulWidget {
  final Session session;
  final Track track;
  final AudioPlayer? previewPlayer;
  const _ReplaceVersionSheet({
    required this.session,
    required this.track,
    this.previewPlayer,
  });

  @override
  State<_ReplaceVersionSheet> createState() => _ReplaceVersionSheetState();
}

class _ReplaceVersionSheetState extends State<_ReplaceVersionSheet> {
  late final TextEditingController _query;
  AudioPlayer? _ownedPreview;
  StreamSubscription<ProcessingState>? _previewSub;
  List<SearchHit> _hits = [];
  bool _loading = false;
  bool _previewLoading = false;
  String? _previewToken;
  String? _replacingToken;
  String? _error;
  int _rev = 0;
  int _previewGen = 0;

  AudioPlayer _ensurePreviewPlayer() {
    final existing = widget.previewPlayer ?? _ownedPreview;
    if (existing != null) return existing;
    final created = AudioPlayer(useProxyForRequestHeaders: false);
    _ownedPreview = created;
    return created;
  }

  @override
  void initState() {
    super.initState();
    _query = TextEditingController(
      text: '${widget.track.artist} ${widget.track.title}'.trim(),
    );
    _search();
  }

  @override
  void dispose() {
    _rev++;
    _previewGen++;
    _previewSub?.cancel();
    if (widget.previewPlayer != null) {
      unawaited(widget.previewPlayer!.stop());
    }
    _ownedPreview?.dispose();
    _query.dispose();
    super.dispose();
  }

  Future<void> _stopPreview() async {
    _previewGen++;
    final p = widget.previewPlayer ?? _ownedPreview;
    if (mounted) {
      setState(() {
        _previewToken = null;
        _previewLoading = false;
      });
    }
    if (p != null) {
      try {
        await p.stop();
      } catch (_) {}
    }
  }

  Future<void> _togglePreview(SearchHit hit) async {
    if (_replacingToken != null) return;
    if (_previewToken == hit.token) {
      await _stopPreview();
      return;
    }
    final gen = ++_previewGen;
    setState(() {
      _previewToken = hit.token;
      _previewLoading = true;
      _error = null;
    });
    try {
      if (widget.session.player.playing) {
        await widget.session.player.pause();
      }
      final player = _ensurePreviewPlayer();
      _previewSub ??= player.processingStateStream.distinct().listen((state) {
        if (state == ProcessingState.completed && mounted) {
          setState(() {
            _previewToken = null;
            _previewLoading = false;
          });
        }
      });
      await player.stop();
      if (!mounted || gen != _previewGen) return;
      await player.setUrl(
        widget.session.api.previewUrl(hit.token).toString(),
        headers: widget.session.api.headers,
      );
      if (!mounted || gen != _previewGen) return;
      setState(() => _previewLoading = false);
      unawaited(player.play());
    } catch (e) {
      if (!mounted || gen != _previewGen) return;
      setState(() {
        _previewToken = null;
        _previewLoading = false;
        _error = e is MuseError ? e.message : 'Could not preview this version.';
      });
    }
  }

  Future<void> _search() async {
    final q = _query.text.trim();
    if (q.isEmpty) {
      setState(() {
        _hits = [];
        _error = null;
        _loading = false;
      });
      return;
    }
    final rev = ++_rev;
    await _stopPreview();
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final results = await widget.session.api.searchSources(q, dedup: false);
      if (!mounted || rev != _rev) return;
      setState(() => _hits = results);
    } catch (e) {
      if (!mounted || rev != _rev) return;
      setState(
        () => _error = e is MuseError ? e.message : 'Failed to search versions.',
      );
    } finally {
      if (mounted && rev == _rev) setState(() => _loading = false);
    }
  }

  Future<void> _pick(SearchHit hit) async {
    if (_replacingToken != null) return;
    await _stopPreview();
    setState(() {
      _replacingToken = hit.token;
      _error = null;
    });
    try {
      await widget.session.replaceTrackVersion(widget.track.id, hit.token);
      if (!mounted) return;
      Navigator.of(context).pop();
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          const SnackBar(content: Text('Audio version replaced')),
        );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _replacingToken = null;
        _error = e is MuseError ? e.message : 'Could not replace version.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final maxHeight = MediaQuery.sizeOf(context).height * 0.72;
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          16,
          0,
          16,
          16 + MediaQuery.viewInsetsOf(context).bottom,
        ),
        child: SizedBox(
          height: maxHeight,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(4, 0, 4, 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Replace audio version',
                      style: type(20, weight: FontWeight.w700),
                    ),
                    const SizedBox(height: 2),
                    line(
                      '${widget.track.artist} — ${widget.track.title}',
                      type(13, color: muted),
                    ),
                  ],
                ),
              ),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _query,
                      style: type(14),
                      textInputAction: TextInputAction.search,
                      onSubmitted: (_) => _search(),
                      decoration: InputDecoration(
                        hintText: 'Artist, track, or version…',
                        hintStyle: type(13, color: muted),
                        isDense: true,
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 10,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton(
                    onPressed: _loading ? null : _search,
                    child: const Text('Search'),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Expanded(
                child: _loading
                    ? const Center(child: CircularProgressIndicator())
                    : _error != null && _hits.isEmpty
                    ? Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(_error!, style: type(14, color: muted)),
                            TextButton(
                              onPressed: _search,
                              child: const Text('Retry'),
                            ),
                          ],
                        ),
                      )
                    : _hits.isEmpty
                    ? Center(
                        child: Text(
                          'No matching versions found',
                          style: type(14, color: muted),
                        ),
                      )
                    : Column(
                        children: [
                          if (_error != null)
                            Padding(
                              padding: const EdgeInsets.only(bottom: 8),
                              child: Text(
                                _error!,
                                style: type(13, color: accent),
                              ),
                            ),
                          Expanded(
                            child: ListView.separated(
                              itemCount: _hits.length,
                              separatorBuilder: (_, _) =>
                                  const Divider(height: 1, color: hairline),
                              itemBuilder: (_, i) {
                                final hit = _hits[i];
                                final busy = _replacingToken == hit.token;
                                final isPreview = _previewToken == hit.token;
                                final dur = hit.duration > 0
                                    ? ' · ${clock(Duration(seconds: hit.duration))}'
                                    : '';
                                return Container(
                                  decoration: BoxDecoration(
                                    color: isPreview
                                        ? const Color(0x22e63946)
                                        : null,
                                    borderRadius: BorderRadius.circular(8),
                                  ),
                                  padding: const EdgeInsets.symmetric(
                                    vertical: 6,
                                    horizontal: 4,
                                  ),
                                  child: Row(
                                    children: [
                                      Expanded(
                                        child: InkWell(
                                          borderRadius: BorderRadius.circular(6),
                                          onTap: _replacingToken != null
                                              ? null
                                              : () => _togglePreview(hit),
                                          child: Row(
                                            children: [
                                              Stack(
                                                alignment: Alignment.center,
                                                children: [
                                                  remoteCover(
                                                    hit.coverUrl,
                                                    44,
                                                    radius: 4,
                                                  ),
                                                  Container(
                                                    width: 44,
                                                    height: 44,
                                                    decoration: BoxDecoration(
                                                      color: isPreview
                                                          ? Colors.black54
                                                          : Colors.black26,
                                                      borderRadius:
                                                          BorderRadius.circular(
                                                            4,
                                                          ),
                                                    ),
                                                    child: Center(
                                                      child:
                                                          isPreview &&
                                                              _previewLoading
                                                          ? const SizedBox.square(
                                                              dimension: 18,
                                                              child:
                                                                  CircularProgressIndicator(
                                                                    strokeWidth:
                                                                        2,
                                                                    color:
                                                                        accent,
                                                                  ),
                                                            )
                                                          : Icon(
                                                              isPreview
                                                                  ? Icons
                                                                        .pause_rounded
                                                                  : Icons
                                                                        .play_arrow_rounded,
                                                              size: 22,
                                                              color: isPreview
                                                                  ? accent
                                                                  : ink,
                                                            ),
                                                    ),
                                                  ),
                                                ],
                                              ),
                                              const SizedBox(width: 10),
                                              Expanded(
                                                child: Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.start,
                                                  children: [
                                                    line(
                                                      hit.title,
                                                      type(
                                                        14,
                                                        color: isPreview
                                                            ? accent
                                                            : ink,
                                                        weight: FontWeight.w700,
                                                      ),
                                                    ),
                                                    const SizedBox(height: 2),
                                                    line(
                                                      '${hit.artist}${hit.source.isNotEmpty ? ' · ${hit.source}' : ''}$dur',
                                                      type(12, color: muted),
                                                    ),
                                                  ],
                                                ),
                                              ),
                                            ],
                                          ),
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      SizedBox(
                                        width: 40,
                                        height: 40,
                                        child: IconButton.filled(
                                          tooltip: 'Replace with this version',
                                          style: IconButton.styleFrom(
                                            backgroundColor: isPreview
                                                ? accent
                                                : const Color(0xff252529),
                                            foregroundColor: ink,
                                          ),
                                          onPressed: _replacingToken != null
                                              ? null
                                              : () => _pick(hit),
                                          icon: busy
                                              ? const SizedBox.square(
                                                  dimension: 16,
                                                  child:
                                                      CircularProgressIndicator(
                                                        strokeWidth: 2,
                                                        color: ink,
                                                      ),
                                                )
                                              : const Icon(
                                                  Icons.check_rounded,
                                                  size: 20,
                                                ),
                                        ),
                                      ),
                                    ],
                                  ),
                                );
                              },
                            ),
                          ),
                        ],
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
