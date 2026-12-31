import 'dart:async';
import 'dart:math' as math;
import 'package:flutter/foundation.dart';
import 'package:just_audio/just_audio.dart';
import 'api.dart';
import 'media_controls.dart';

typedef Entry = ({Track track, String from});

AudioPlayer createMuseAudioPlayer() => AudioPlayer(
  useProxyForRequestHeaders: false,
  audioLoadConfiguration: const AudioLoadConfiguration(
    androidLoadControl: AndroidLoadControl(
      minBufferDuration: Duration(seconds: 25),
      maxBufferDuration: Duration(seconds: 90),
      bufferForPlaybackDuration: Duration(milliseconds: 1200),
      bufferForPlaybackAfterRebufferDuration: Duration(milliseconds: 2500),
    ),
  ),
);

const modes = {
  'mix': (
    'Flow',
    'Favorites and fresh picks tuned to your taste',
    'audio-lines',
  ),
  'new': ('Discover', 'Unfamiliar music close to your taste', 'compass'),
  'forgotten': (
    'Forgotten',
    'Older likes you haven’t heard in a while',
    'history',
  ),
  'venture': (
    'Explore',
    'Step beyond your usual artists, eras and genres',
    'orbit',
  ),
};

const _vibeTranslations = {
  'Вайб: Живая настройка': 'Vibe: Live tuning',
  'Вайб:': 'Vibe:',
  'Агрессивнее': 'More aggressive',
  'Меланхоличнее': 'More melancholic',
  'Позитивнее': 'More upbeat',
  'Спокойнее': 'Calmer',
  'Энергичнее': 'More energetic',
  'Светлее': 'Brighter',
  'Быстрее': 'Faster',
  'Агрессивное': 'Aggressive',
  'Грустное': 'Sad',
  'Весёлое': 'Upbeat',
  'Спокойное': 'Calm',
  'Тяжёлое': 'Heavy',
  'Мрачное': 'Dark',
  'Медленнее': 'Slower',
};

List<Json> _jsonList(Object? raw) => [
  for (final item in (raw as List?) ?? const [])
    if (item is Map) Map<String, dynamic>.from(item),
];

Json? _jsonMap(Object? raw) =>
    raw is Map ? Map<String, dynamic>.from(raw) : null;

class Session extends ChangeNotifier {
  final MuseApi api;
  final AudioPlayer player;
  final void Function(Object) onError;
  final MediaControls _media = MediaControls();
  final _busyLikes = <int>{};
  final _busyDislikes = <int>{};
  final _likes = <int, bool>{};
  final _dislikes = <int, bool>{};
  final Set<int> _heardIds = {};
  final Set<int> downloadingIds = {};
  final Set<int> failedDownloadIds = {};
  late final StreamSubscription<ProcessingState> _completion;
  late final StreamSubscription<bool> _playingSub;

  bool _closed = false, loading = true, preparing = false, compact = false;
  bool _loaded = false;
  bool _buffering = false;
  bool _startingPlay = false;
  int _playGen = 0;
  int _rebalanceGen = 0;
  int _seeks = 0;
  Duration _pendingPosition = Duration.zero;

  List<Entry> queue = [];
  int index = 0;
  List<Json> lists = [];
  Json config = {}, presets = {};
  Json defaults = {};
  Json savedPresets = {};
  Json learnedWeights = {};
  List<String> availableSources = [];
  int prefetchCount = 5;
  int maxPrefetch = 30;

  Json serverStats = {};
  int pendingJobs = 0;
  int cacheLimitMb = 5120;
  bool serverOnline = true;
  int? serverLatencyMs;
  DateTime? lastServerCheck;

  List<Json> vibes = [];
  List<Json> clapPresets = [];
  bool localVibeUrl = false;
  bool canDownload = false;
  bool waveMode = false;
  bool loopTrack = false;
  int? boostedTrackId;
  Json? liveVibe;
  Json? enrichStatus;
  Json? gdriveStatus;
  Json permissions = {};
  List<List<num>> sessionContext = [];
  List<double>? activePresetVector;
  String? activePromptLabel;

  Set<int> get heardIds => Set.unmodifiable(_heardIds);
  bool isBoosted(Track? t) => t != null && boostedTrackId == t.id;
  String get mode => config['mode']?.toString() ?? 'mix';
  String get modeName => (modes[mode] ?? modes['mix']!).$1;
  int get rebalanceOffset => (config['rebalanceOffset'] as num?)?.toInt() ?? 0;

  String get sourceName {
    final seed = config['seed'];
    final seedStr = seed?.toString() ?? '';
    return switch (config['source']) {
      'liked' => 'Favorites',
      'recent' => 'Recent',
      'list' =>
        lists
                .where((l) => l['id'].toString() == seedStr)
                .firstOrNull?['name']
                ?.toString() ??
            'Playlist',
      'artist' => seedStr,
      'album' => seedStr.split('\n').last,
      'track' => 'Track',
      'vibe' =>
        vibes
                .where((v) => v['id'].toString() == seedStr)
                .firstOrNull?['name']
                ?.toString() ??
            'Vibe',
      'preset' =>
        seedStr == 'custom'
            ? (activePromptLabel ?? 'Mood')
            : (clapPresets
                      .where((p) => p['id'].toString() == seedStr)
                      .firstOrNull?['name']
                      ?.toString() ??
                  clapPresets
                      .where((p) => p['id'].toString() == seedStr)
                      .firstOrNull?['label']
                      ?.toString() ??
                  activePromptLabel ??
                  'Mood'),
      _ => 'Entire library',
    };
  }

  Track? get current => queue.isEmpty ? null : queue[index].track;
  bool get hasNext => index + 1 < queue.length;
  bool get hasPrevious => index > 0;
  bool get isBusyLoading =>
      preparing ||
      _startingPlay ||
      (_loaded && _buffering && player.playing);
  Duration get position => _loaded ? player.position : _pendingPosition;
  Duration get duration =>
      (_loaded ? player.duration : null) ?? current?.duration ?? Duration.zero;
  bool liked(Track t) => _likes[t.id] ?? t.liked;
  bool disliked(Track t) => _dislikes[t.id] ?? t.disliked;

  String availabilityOf(Track t) {
    if (downloadingIds.contains(t.id)) return 'loading';
    if (failedDownloadIds.contains(t.id)) return 'failed';
    if (t.storage == 'file') return 'device';
    if (const {'cache', 'cloud', 'gdrive', 'streaming'}.contains(t.storage)) {
      return 'server';
    }
    return 'missing';
  }

  Session(this.api, this.player, this.onError) {
    _media.attach(
      onPlay: () async {
        if (current == null) return;
        if (!_loaded) {
          await toggle();
        } else if (!player.playing) {
          await _resume();
        }
      },
      onPause: () async {
        if (preparing || _startingPlay) {
          await cancelLoad();
        } else if (player.playing || _buffering) {
          await player.pause();
          _syncMediaControls(playingOverride: false);
          _changed();
        }
      },
      onToggle: toggle,
      onNext: skipNext,
      onPrevious: skipPrevious,
      onSeek: seek,
    );

    _playingSub = player.playingStream.distinct().listen((isPlaying) {
      if (!_closed) {
        if (isPlaying) _startingPlay = false;
        _syncMediaControls(playingOverride: isPlaying);
        _changed();
      }
    });

    _completion = player.processingStateStream.distinct().listen((state) {
      final nowBuffering =
          state == ProcessingState.loading ||
          state == ProcessingState.buffering;
      if (nowBuffering != _buffering) {
        _buffering = nowBuffering;
        _changed();
      }
      if (state != ProcessingState.completed ||
          !_loaded ||
          preparing ||
          current == null) {
        return;
      }
      final finished = current!;
      final seeks = _seeks;
      if (loopTrack) {
        unawaited(_event(finished, 'repeat', fraction: 1, seeks: seeks));
        unawaited(() async {
          await seek(Duration.zero);
          await _resume();
        }());
        return;
      }
      _recordContext(finished.id, 0.5);
      unawaited(_event(finished, 'finish', fraction: 1, seeks: seeks));
      if (hasNext) {
        unawaited(_advanceAfterFinish());
      } else {
        // Auto-continue into Flow when reaching the end of an album, playlist, or queue.
        unawaited(_autoContinueFlow(finished));
      }
    });
  }

  void _syncMediaControls({bool? playingOverride}) {
    if (_closed) return;
    final t = current;
    if (t == null) {
      unawaited(_media.stop());
      return;
    }
    final isPlaying = playingOverride ?? (_loaded && player.playing);
    unawaited(
      _media.update(
        title: t.title,
        artist: t.artist,
        playing: isPlaying,
        position: position,
        duration: duration,
        coverUrl: t.cover ? api.url('cover/${t.id}').toString() : null,
        cookie: api.headers['Cookie'],
        hasNext: hasNext,
        hasPrev: hasPrevious,
      ),
    );
  }

  void updateLiveVibeLabelEnglish([Json? vibe]) {
    final target = vibe != null ? Map<String, dynamic>.from(vibe) : liveVibe;
    if (target == null) {
      if (vibe != null) liveVibe = null;
      return;
    }
    final rawLabel = target['label']?.toString();
    if (rawLabel != null && rawLabel.isNotEmpty) {
      var translated = rawLabel;
      for (final entry in _vibeTranslations.entries) {
        translated = translated.replaceAll(entry.key, entry.value);
      }
      target['label'] = translated;
    }
    liveVibe = target;
  }

  Future<void> _advanceAfterFinish() async {
    await _start(
      queue,
      index + 1,
      isWave: waveMode,
      recordSkip: false,
      reportDeparture: false,
    );
    await _rebalanceIfWave();
  }

  Future<void> _autoContinueFlow(Track finished) async {
    try {
      final flowCfg = Map<String, dynamic>.from(config);
      if (!waveMode) {
        flowCfg['source'] = 'track';
        flowCfg['seed'] = finished.id.toString();
      }
      final res = await api.wave(
        flowCfg,
        audio: true,
        onDemand: canDownload,
        exclude: {..._heardIds, finished.id}.toList(),
        tail: _recentTail(),
        context: List<List<num>>.from(sessionContext),
        presetVector: activePresetVector,
      );
      if (_closed) return;
      final rows = canDownload ? Track.fromAllRows(res) : Track.fromRows(res);
      final existing = {for (final e in queue) e.track.id};
      final added = <Entry>[
        for (final t in rows)
          if (!existing.contains(t.id)) (track: t, from: 'Flow'),
      ];
      if (added.isNotEmpty) {
        waveMode = true;
        queue = [...queue, ...added];
        _changed();
        await _start(
          queue,
          index + 1,
          isWave: true,
          recordSkip: false,
          reportDeparture: false,
        );
        return;
      }
    } catch (_) {
      // Best-effort auto-continue; fall back to pause on error.
    }
    await player.pause();
    await seek(Duration.zero);
    _syncMediaControls(playingOverride: false);
    _changed();
  }

  void toggleLoop() {
    loopTrack = !loopTrack;
    try {
      unawaited(player.setLoopMode(loopTrack ? LoopMode.one : LoopMode.off));
    } catch (_) {
      // Unit test fakes may not implement setLoopMode; completion handler also loops.
    }
    _changed();
  }

  Future<void> toggleBoost(Track t) async {
    if (boostedTrackId == t.id) {
      boostedTrackId = null;
      sessionContext.removeWhere((item) => item.isNotEmpty && item.first == t.id);
      _changed();
      await _rebalanceIfWave(offsetOverride: 0);
      return;
    }
    boostedTrackId = t.id;
    _recordContext(t.id, 1.5);
    _changed();
    unawaited(_event(t, 'more'));
    if (waveMode) {
      await _rebalanceIfWave(offsetOverride: 0);
    } else {
      await startFromTrack(t);
    }
    // Best-effort background neighbour expansion when discovery is permitted
    if (permissions['listenbrainz'] == true || permissions['enrichment'] == true) {
      unawaited(discoverSimilar(t).catchError((_) => 0));
    }
  }

  void _changed() {
    if (!_closed) notifyListeners();
  }

  void _applyState(Json state) {
    final cfg = _jsonMap(state['cfg']);
    if (cfg != null) config = cfg;
    final modesMap = _jsonMap(state['modes']);
    if (modesMap != null) presets = modesMap;
    final defs = _jsonMap(state['defaults']);
    if (defs != null) defaults = defs;
    final saved = _jsonMap(state['presets']);
    if (saved != null) savedPresets = saved;
    final learned = _jsonMap(state['learned']);
    if (learned != null) learnedWeights = learned;
    if (state['sources'] is List) {
      availableSources = [
        for (final s in state['sources'] as List) s.toString(),
      ];
    }
    if (state['prefetch'] is num) {
      prefetchCount = (state['prefetch'] as num).toInt();
    }
    if (state['maxPrefetch'] is num) {
      maxPrefetch = (state['maxPrefetch'] as num).toInt();
    }
    final statsMap = _jsonMap(state['stats']);
    if (statsMap != null) serverStats = statsMap;
    if (state['pending'] is num) {
      pendingJobs = (state['pending'] as num).toInt();
    }
    if (state['cache'] is num) {
      cacheLimitMb = (state['cache'] as num).toInt();
    }
    if (state.containsKey('lists')) lists = _jsonList(state['lists']);
    if (state.containsKey('vibes')) vibes = _jsonList(state['vibes']);
    if (state.containsKey('clapPresets')) {
      clapPresets = _jsonList(state['clapPresets']);
    }
    if (state.containsKey('localVibeUrl')) {
      localVibeUrl = state['localVibeUrl'] == true;
    }
    if (state.containsKey('canDownload')) {
      canDownload = state['canDownload'] == true;
    }
    if (state.containsKey('enrich')) {
      enrichStatus = _jsonMap(state['enrich']);
    }
    if (state.containsKey('gdrive')) {
      gdriveStatus = _jsonMap(state['gdrive']);
    }
    final perms = _jsonMap(state['permissions']);
    if (perms != null) permissions = perms;
  }

  Future<void> initialize() async {
    final sw = Stopwatch()..start();
    try {
      final state = await api.request('state');
      sw.stop();
      serverOnline = true;
      serverLatencyMs = sw.elapsedMilliseconds;
      lastServerCheck = DateTime.now();
      _applyState(state);
      if (state['resume'] != null) {
        final saved = await api.request('resume');
        final tracks = Track.fromRows(saved);
        if (tracks.isNotEmpty && tracks.first.id == state['resume']['id']) {
          _pendingPosition = Duration(
            milliseconds: ((saved['position'] as num) * 1000).round(),
          );
          waveMode = saved['wave'] == true;
          queue = entries(tracks, waveMode ? modeName : 'Library');
        }
      }
      if (queue.isEmpty) {
        final available = Track.fromRows(await api.browse('tracks'));
        waveMode = false;
        queue = entries(available, 'Library');
      }
    } catch (e) {
      sw.stop();
      serverOnline = false;
      serverLatencyMs = null;
      lastServerCheck = DateTime.now();
      onError(e);
    } finally {
      loading = false;
      _changed();
    }
  }

  Future<void> checkServerStatus() async {
    final sw = Stopwatch()..start();
    try {
      final state = await api.request('state');
      sw.stop();
      serverOnline = true;
      serverLatencyMs = sw.elapsedMilliseconds;
      lastServerCheck = DateTime.now();
      _applyState(state);
    } catch (e) {
      sw.stop();
      serverOnline = false;
      serverLatencyMs = null;
      lastServerCheck = DateTime.now();
      if (e is MuseError && e.status == 401 && !_closed) {
        onError(e);
      }
    } finally {
      _changed();
    }
  }

  static List<Entry> entries(List<Track> tracks, String from) => [
    for (final track in tracks) (track: track, from: from),
  ];

  void setMode(String key) {
    config = {...config, ...?presets[key] as Json?, 'mode': key};
    _changed();
  }

  void setSource(String type, [String seed = '']) {
    if (type != 'preset') {
      activePresetVector = null;
      activePromptLabel = null;
    }
    config = {...config, 'source': type, 'seed': seed};
    _changed();
  }

  void setCompact(bool value) {
    compact = value;
    _changed();
  }

  void _recordContext(int tid, double weight) {
    sessionContext.removeWhere((item) => item.isNotEmpty && item.first == tid);
    sessionContext.add([tid, weight]);
    if (sessionContext.length > 10) {
      sessionContext = sessionContext.sublist(sessionContext.length - 10);
    }
  }

  List<int> _recentTail() {
    if (queue.isEmpty) return const [];
    final start = (index - 10).clamp(0, queue.length);
    final end = (index + 1).clamp(0, queue.length);
    return [for (int i = start; i < end; i++) queue[i].track.id];
  }

  List<int> _protectIds(List<Entry> list, int atIndex) {
    if (list.isEmpty) return const [];
    final end = (atIndex + 6).clamp(0, list.length);
    return [
      for (int i = atIndex.clamp(0, list.length); i < end; i++) list[i].track.id,
    ];
  }

  void _replaceTrackInQueue(Track updated) {
    for (int i = 0; i < queue.length; i++) {
      if (queue[i].track.id == updated.id) {
        queue[i] = (track: updated, from: queue[i].from);
      }
    }
  }

  void _prefetchUpcoming() {
    if (_closed || queue.isEmpty || prefetchCount <= 0) return;
    final cur = current;
    if (cur == null) return;
    final count = math.min(3, prefetchCount);
    final upcoming = <Track>[
      for (
        int i = index + 1;
        i < queue.length && i <= index + count;
        i++
      )
        queue[i].track,
    ];
    if (upcoming.isEmpty) return;
    unawaited(() async {
      final prefix = <int>[];
      for (final nextTrack in upcoming) {
        if (_closed) return;
        prefix.add(nextTrack.id);
        if (nextTrack.storage == 'file' || nextTrack.storage == 'cache') {
          continue;
        }
        try {
          await api.prefetch(cur.id, List<int>.from(prefix));
        } catch (_) {
          // Best-effort prefetch; never interrupt playback.
        }
      }
    }());
  }

  Future<void> saveConfig(Json nextCfg) async {
    config = Map<String, dynamic>.from(nextCfg);
    _changed();
    try {
      final res = await api.updateSettings({'cfg': config});
      _applyState(res);
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> setPrefetchCount(int count) async {
    final clamped = count.clamp(0, maxPrefetch);
    prefetchCount = clamped;
    _changed();
    try {
      final res = await api.updateSettings({'prefetch': clamped});
      _applyState(res);
      prefetchCount = clamped;
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> setPermission(String key, bool enabled) async {
    final nextPerms = {...permissions, key: enabled};
    permissions = nextPerms;
    _changed();
    try {
      final res = await api.updateSettings({'permissions': nextPerms});
      _applyState(res);
      permissions = {...permissions, key: enabled};
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> saveFlowPreset(String name) async {
    final trimmed = name.trim();
    if (trimmed.isEmpty) return;
    try {
      final res = await api.updateSettings({'preset': trimmed, 'cfg': config});
      _applyState(res);
      if (!res.containsKey('presets')) {
        savedPresets = {
          ...savedPresets,
          trimmed: Map<String, dynamic>.from(config),
        };
      }
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> deleteFlowPreset(String name) async {
    try {
      final res = await api.updateSettings({'preset': name, 'remove': true});
      _applyState(res);
      savedPresets = Map<String, dynamic>.from(savedPresets)..remove(name);
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  void applyFlowPreset(String name) {
    final raw = savedPresets[name];
    if (raw is! Map) return;
    config = {...config, ...Map<String, dynamic>.from(raw)};
    _changed();
    unawaited(() async {
      try {
        final res = await api.updateSettings({'cfg': config});
        _applyState(res);
        _changed();
      } catch (_) {}
    }());
  }

  Future<void> saveList({String? name, int? pid, Track? track}) async {
    await api.request('list', {'name': ?name, 'pid': ?pid, 'id': ?track?.id});
    lists = _jsonList((await api.request('state'))['lists']);
    _changed();
  }

  Future<void> favorite(Track t) async {
    if (!_busyLikes.add(t.id)) return;
    try {
      final wasLiked = liked(t);
      final updated = await api.event(t, wasLiked ? 'unlike' : 'like');
      _likes[t.id] = updated.liked;
      if (updated.liked) {
        _dislikes[t.id] = false;
        _recordContext(t.id, 1.0);
      }
      _replaceTrackInQueue(updated);
      _changed();
      if (updated.liked) {
        await _rebalanceIfWave();
      }
    } catch (e) {
      onError(e);
    } finally {
      _busyLikes.remove(t.id);
    }
  }

  Future<void> toggleDislike(Track t) async {
    if (!_busyDislikes.add(t.id)) return;
    try {
      final wasDisliked = disliked(t);
      final action = wasDisliked ? 'restore' : 'dislike';
      final updated = await api.event(
        t,
        action,
        source: queue.isNotEmpty ? queue[index].from : null,
      );
      _dislikes[t.id] = !wasDisliked;
      if (!wasDisliked) {
        _likes[t.id] = false;
        _recordContext(t.id, -1.0);
        for (int i = queue.length - 1; i > index; i--) {
          if (queue[i].track.id == t.id) queue.removeAt(i);
        }
      }
      _replaceTrackInQueue(updated);
      _changed();
      if (!wasDisliked) {
        if (current?.id == t.id) {
          if (hasNext) {
            await _start(
              queue,
              index + 1,
              isWave: waveMode,
              recordSkip: false,
              reportDeparture: false,
            );
          } else {
            await player.pause();
            _syncMediaControls(playingOverride: false);
          }
        }
        await _rebalanceIfWave();
      }
    } catch (e) {
      if (!_closed) onError(e);
    } finally {
      _busyDislikes.remove(t.id);
    }
  }

  Future<void> resetVibe() async {
    sessionContext.clear();
    liveVibe = null;
    _changed();
    await _rebalanceIfWave(offsetOverride: 0);
  }

  Future<void> setRebalanceOffset(int offset) async {
    final clamped = offset.clamp(0, 5);
    config = {...config, 'rebalanceOffset': clamped};
    _changed();
    try {
      final res = await api.updateSettings({'cfg': config});
      _applyState(res);
      config = {...config, 'rebalanceOffset': clamped};
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> _rebalanceIfWave({int? offsetOverride}) async {
    if (!waveMode || _closed || queue.isEmpty) return;
    final rev = ++_rebalanceGen;
    final off = (offsetOverride ?? rebalanceOffset).clamp(0, 10);
    final remainingIds = [
      for (int i = index + 1; i < queue.length; i++) queue[i].track.id,
    ];
    final excludeSet = <int>{
      ..._heardIds,
      for (int i = 0; i <= index && i < queue.length; i++) queue[i].track.id,
    };
    try {
      final res = await api.rebalance(
        config,
        queue: remainingIds,
        context: List<List<num>>.from(sessionContext),
        offset: off,
        audio: true,
        onDemand: canDownload,
        exclude: excludeSet.toList(),
        tail: _recentTail(),
        presetVector: activePresetVector,
      );
      if (_closed || rev != _rebalanceGen || !waveMode) return;
      if (res['vibe'] is Map) {
        updateLiveVibeLabelEnglish(Map<String, dynamic>.from(res['vibe'] as Map));
      }
      final rows = canDownload ? Track.fromAllRows(res) : Track.fromRows(res);
      if (rows.isNotEmpty) {
        final keepEnd = (index + 1 + off).clamp(0, queue.length);
        final locked = queue.sublist(index + 1, keepEnd);
        final lockedIds = {
          for (int i = 0; i < keepEnd && i < queue.length; i++)
            queue[i].track.id,
        };
        final from = queue[index].from;
        final fresh = <Entry>[
          for (final t in rows)
            if (!lockedIds.contains(t.id)) (track: t, from: from),
        ];
        queue = [...queue.sublist(0, index + 1), ...locked, ...fresh];
      }
      _changed();
      _syncMediaControls();
    } catch (_) {
      // Live rebalance is best-effort and must not interrupt playback.
    }
  }

  Future<void> _event(
    Track t,
    String action, {
    double? fraction,
    int? seeks,
  }) async {
    try {
      await api.event(
        t,
        action,
        source: queue.isNotEmpty ? queue[index].from : null,
        fraction: fraction,
        seeks: seeks,
      );
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  void less() {
    if (current == null || preparing) return;
    final t = current!;
    _recordContext(t.id, -0.6);
    unawaited(_event(t, 'less'));
    if (hasNext) {
      unawaited(() async {
        await _start(
          queue,
          index + 1,
          isWave: waveMode,
          recordSkip: false,
          reportDeparture: false,
        );
        await _rebalanceIfWave();
      }());
    } else {
      unawaited(_rebalanceIfWave());
    }
  }

  void playNext(Track t) {
    if (preparing || current == null || current!.id == t.id) return;
    for (int i = queue.length - 1; i > index; i--) {
      if (queue[i].track.id == t.id) queue.removeAt(i);
    }
    queue.insert(index + 1, (track: t, from: 'Play next'));
    _changed();
    _syncMediaControls();
  }

  void shuffle() {
    if (preparing || !hasNext) return;
    final rest = queue.sublist(index + 1)..shuffle();
    queue.setRange(index + 1, queue.length, rest);
    _changed();
  }

  Future<void> startFromTrack(Track t) async {
    setSource('track', t.id.toString());
    await startFlow();
  }

  Future<void> startFromArtist(String artist) async {
    setSource('artist', artist);
    await startFlow();
  }

  Future<void> startFromAlbum(String artist, String album) async {
    setSource('album', '$artist\n$album');
    await startFlow();
  }

  Future<void> markKnown(Track t) async {
    try {
      final updated = await api.event(t, 'known');
      _replaceTrackInQueue(updated);
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> reportAi(Track t) async {
    try {
      final updated = await api.event(t, 'report');
      for (int i = queue.length - 1; i > index; i--) {
        if (queue[i].track.id == t.id) queue.removeAt(i);
      }
      _replaceTrackInQueue(updated);
      _changed();
      if (current?.id == t.id) {
        if (hasNext) {
          await _start(
            queue,
            index + 1,
            isWave: waveMode,
            recordSkip: false,
            reportDeparture: false,
          );
        } else {
          await player.pause();
          _syncMediaControls(playingOverride: false);
        }
      }
      await _rebalanceIfWave();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> blockArtist(String artist) async {
    final trimmed = artist.trim();
    if (trimmed.isEmpty) return;
    try {
      final res = await api.request('artist', {
        'artist': trimmed,
        'rule': 'block',
      });
      _applyState(res);
      final target = trimmed.toLowerCase();
      for (int i = queue.length - 1; i > index; i--) {
        if (queue[i].track.artist.trim().toLowerCase() == target) {
          queue.removeAt(i);
        }
      }
      _changed();
      if (current != null && current!.artist.trim().toLowerCase() == target) {
        if (hasNext) {
          await _start(
            queue,
            index + 1,
            isWave: waveMode,
            recordSkip: false,
            reportDeparture: false,
          );
        } else {
          await player.pause();
          _syncMediaControls(playingOverride: false);
        }
      }
      await _rebalanceIfWave();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<int> discoverSimilar(Track t) async {
    final res = await api.request('discover', {
      'provider': 'listenbrainz',
      'id': t.id,
    });
    return (res['count'] as num?)?.toInt() ?? 0;
  }

  Future<void> downloadTrack(Track t) async {
    if (downloadingIds.contains(t.id)) return;
    downloadingIds.add(t.id);
    failedDownloadIds.remove(t.id);
    _changed();
    try {
      final res = await api.prepare(t.id, protect: _protectIds(queue, index));
      if (res['track'] is Map) {
        final updated = Track(Map<String, dynamic>.from(res['track'] as Map));
        _replaceTrackInQueue(updated);
      }
      if (res['ready'] == false && res['streaming'] != true) {
        failedDownloadIds.add(t.id);
      }
    } catch (e) {
      failedDownloadIds.add(t.id);
      if (!_closed) onError(e);
    } finally {
      downloadingIds.remove(t.id);
      _changed();
    }
  }

  Future<void> startVibe(int clusterId) async {
    activePresetVector = null;
    activePromptLabel = null;
    config = {...config, 'source': 'vibe', 'seed': clusterId.toString()};
    _changed();
    await startFlow();
  }

  Future<void> rebuildVibes() async {
    try {
      vibes = await api.rebuildVibes();
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> renameVibe(int clusterId, String name) async {
    final trimmed = name.trim();
    if (trimmed.isEmpty) return;
    try {
      final res = await api.renameVibe(clusterId, trimmed);
      if (res['vibes'] is List) {
        vibes = _jsonList(res['vibes']);
      } else {
        vibes = [
          for (final v in vibes)
            v['id'].toString() == clusterId.toString()
                ? {...v, 'name': trimmed, 'user_named': true}
                : v,
        ];
      }
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> startPreset(String presetId) async {
    activePresetVector = null;
    final match = clapPresets
        .where((p) => p['id'].toString() == presetId)
        .firstOrNull;
    activePromptLabel = (match?['name'] ?? match?['label'])?.toString();
    config = {...config, 'source': 'preset', 'seed': presetId};
    _changed();
    await startFlow();
  }

  Future<void> startPrompt(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty) return;
    try {
      final res = await api.encodePrompt(trimmed);
      final rawVec = res['vector'] as List?;
      if (rawVec == null || rawVec.isEmpty) {
        throw const MuseError('Encoder returned an empty vector.');
      }
      activePresetVector = rawVec.map((x) => (x as num).toDouble()).toList();
      activePromptLabel = trimmed;
      config = {...config, 'source': 'preset', 'seed': 'custom'};
      _changed();
      await startFlow();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> refreshEnrichAndGdrive() async {
    try {
      final results = await Future.wait([
        api.enrichStatus(),
        api.gdriveStatus(),
      ]);
      enrichStatus = results[0];
      gdriveStatus = results[1];
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> runEnrichNow() async {
    try {
      final res = await api.runEnrich();
      enrichStatus = _jsonMap(res['status']) ?? enrichStatus;
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> syncGdriveNow() async {
    try {
      final res = await api.syncGdrive();
      gdriveStatus = _jsonMap(res['status']) ?? gdriveStatus;
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> prefetchGdriveNow() async {
    try {
      final res = await api.prefetchGdrive();
      gdriveStatus = _jsonMap(res['status']) ?? gdriveStatus;
      _changed();
    } catch (e) {
      if (!_closed) onError(e);
    }
  }

  Future<void> setEnrichmentPermission(bool enabled) =>
      setPermission('enrichment', enabled);

  Future<void> setPrefetchPoolPermission(bool enabled) =>
      setPermission('prefetch_pool', enabled);

  Future<void> replaceTrackVersion(int tid, String token) async {
    try {
      final res = await api.replaceVersion(tid, token);
      if (res['track'] is Map) {
        final updated = Track(Map<String, dynamic>.from(res['track'] as Map));
        _replaceTrackInQueue(updated);
      }
      failedDownloadIds.remove(tid);
      _changed();
      if (current?.id == tid) {
        await cancelLoad();
        _loaded = false;
        await _start(
          queue,
          index,
          at: Duration.zero,
          isWave: waveMode,
          recordSkip: false,
          reportDeparture: false,
        );
      }
    } catch (e) {
      if (!_closed) onError(e);
      rethrow;
    }
  }

  Future<void> cancelLoad() async {
    _playGen++;
    preparing = false;
    _startingPlay = false;
    _buffering = false;
    _loaded = false;
    _changed();
    try {
      await player.pause();
    } catch (_) {}
    try {
      await player.stop();
    } catch (_) {}
    _syncMediaControls(playingOverride: false);
    _changed();
  }

  Future<bool> startFlow() => _start(null, 0, isWave: true, recordSkip: false);

  Future<bool> jump(int i) =>
      _start(queue, i, isWave: waveMode, recordSkip: i == index + 1);

  Future<bool> play(List<Entry> tracks, int i) =>
      _start(List.of(tracks), i, isWave: false, recordSkip: false);

  Future<void> skipNext() async {
    if (hasNext) {
      await jump(index + 1);
    }
  }

  Future<void> skipPrevious() async {
    if (index > 0) {
      await jump(index - 1);
    } else if (current != null) {
      await seek(Duration.zero);
    }
  }

  Future<bool> _start(
    List<Entry>? entriesToPlay,
    int i, {
    Duration at = Duration.zero,
    bool isWave = false,
    bool recordSkip = false,
    bool reportDeparture = true,
  }) async {
    if (loading || _closed) return false;
    final prevTrack = current;
    final prevLoaded = _loaded;
    final prevPos = position;
    final prevDur = duration;
    final prevSeeks = _seeks;
    var earlySkip = false;

    if (reportDeparture && prevLoaded && prevTrack != null) {
      final frac = prevDur.inMilliseconds > 0
          ? (prevPos.inMilliseconds / prevDur.inMilliseconds).clamp(0.0, 1.0)
          : 0.0;
      if (frac < 0.35) {
        if (recordSkip) {
          earlySkip = true;
          _recordContext(prevTrack.id, -0.35);
        }
        unawaited(_event(prevTrack, 'skip', fraction: frac, seeks: prevSeeks));
      } else if (frac < 0.85) {
        unawaited(_event(prevTrack, 'leave', fraction: frac, seeks: prevSeeks));
      } else {
        _recordContext(prevTrack.id, 0.5);
        unawaited(
          _event(prevTrack, 'finish', fraction: frac, seeks: prevSeeks),
        );
      }
    }

    final gen = ++_playGen;
    preparing = true;
    _startingPlay = false;
    if (entriesToPlay != null &&
        entriesToPlay.isNotEmpty &&
        i >= 0 &&
        i < entriesToPlay.length) {
      queue = entriesToPlay;
      index = i;
      _pendingPosition = at;
      _loaded = false;
    }
    _changed();
    _syncMediaControls(playingOverride: true);
    try {
      final from = modeName;
      List<Entry> next;
      if (entriesToPlay == null) {
        final res = await api.wave(
          config,
          audio: true,
          onDemand: canDownload,
          exclude: _heardIds.toList(),
          tail: _recentTail(),
          context: List<List<num>>.from(sessionContext),
          presetVector: activePresetVector,
        );
        if (_closed || gen != _playGen) return false;
        if (res['vibe'] is Map) {
          updateLiveVibeLabelEnglish(
            Map<String, dynamic>.from(res['vibe'] as Map),
          );
        }
        final waveTracks = canDownload
            ? Track.fromAllRows(res)
            : Track.fromRows(res);
        next = entries(waveTracks, from);
      } else {
        next = entriesToPlay;
      }
      if (_closed || gen != _playGen) return false;
      if (next.isEmpty) {
        throw const MuseError(
          'No playable tracks. Try another Flow mode or source.',
        );
      }
      var track = next[i].track;
      await player.stop();
      if (_closed || gen != _playGen) return false;
      _loaded = false;
      _seeks = 0;
      waveMode = isWave;
      queue = next;
      index = i;
      _pendingPosition = at;
      _changed();

      if ((!track.playable || track.storage == 'none') && canDownload) {
        downloadingIds.add(track.id);
        failedDownloadIds.remove(track.id);
        _changed();
        try {
          final res = await api.prepare(
            track.id,
            protect: _protectIds(next, i),
          );
          if (_closed || gen != _playGen) return false;
          if (res['track'] is Map) {
            track = Track(Map<String, dynamic>.from(res['track'] as Map));
            _replaceTrackInQueue(track);
          }
          if (res['ready'] == false && res['streaming'] != true) {
            failedDownloadIds.add(track.id);
            throw const MuseError('Could not prepare track for playback.');
          }
        } catch (e) {
          if (gen == _playGen) failedDownloadIds.add(track.id);
          rethrow;
        } finally {
          downloadingIds.remove(track.id);
        }
      }

      if (_closed || gen != _playGen) return false;
      await player.setUrl(
        api.playUrl(track).toString(),
        headers: api.headers,
        initialPosition: at,
      );
      if (_closed || gen != _playGen) {
        try {
          await player.stop();
        } catch (_) {}
        return false;
      }
      _loaded = true;
      _heardIds.add(track.id);
      _startingPlay = true;
      unawaited(_resume(gen));
      unawaited(_event(track, 'play'));
      _syncMediaControls(playingOverride: true);
      _prefetchUpcoming();
      if (earlySkip) {
        unawaited(_rebalanceIfWave());
      }
      return true;
    } catch (e) {
      if (!_closed && gen == _playGen) onError(e);
      return false;
    } finally {
      if (gen == _playGen) {
        preparing = false;
        _changed();
      }
    }
  }

  Future<void> _resume([int? expectedGen]) async {
    try {
      if (expectedGen != null && (_closed || expectedGen != _playGen)) {
        _startingPlay = false;
        return;
      }
      await player.play();
      if (expectedGen != null && (_closed || expectedGen != _playGen)) {
        try {
          await player.pause();
        } catch (_) {}
        return;
      }
      _startingPlay = false;
      _syncMediaControls(playingOverride: true);
      _changed();
    } catch (e) {
      _startingPlay = false;
      if (!_closed) onError(e);
    }
  }

  Future<void> toggle() async {
    if (current == null) return;
    if (preparing) {
      await cancelLoad();
      return;
    }
    if (!_loaded) {
      await _start(
        queue,
        index,
        at: _pendingPosition,
        isWave: waveMode,
        recordSkip: false,
        reportDeparture: false,
      );
    } else if (player.playing || _startingPlay) {
      _playGen++;
      _startingPlay = false;
      await player.pause();
      _syncMediaControls(playingOverride: false);
      _changed();
    } else {
      await _resume();
    }
  }

  Future<void> seek(Duration to) async {
    if (preparing) return;
    if (_loaded) {
      _seeks++;
      try {
        await player.seek(to);
        _syncMediaControls();
      } catch (e) {
        if (!_closed) onError(e);
      }
    } else {
      _pendingPosition = to;
      _changed();
    }
  }

  @override
  void dispose() {
    _closed = true;
    _playGen++;
    _rebalanceGen++;
    _completion.cancel();
    _playingSub.cancel();
    unawaited(_media.stop());
    _media.detach();
    player.dispose();
    super.dispose();
  }
}
