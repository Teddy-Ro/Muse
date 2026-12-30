import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:just_audio/just_audio.dart';
import 'package:material_ui/material_ui.dart';
import 'package:muse_mobile/api.dart';
import 'package:muse_mobile/catalog.dart';
import 'package:muse_mobile/main.dart';
import 'package:muse_mobile/session.dart';
import 'package:muse_mobile/visuals.dart';

class MockV2Server extends MuseApi {
  MockV2Server() : super('https://muse.example');

  final calls = <({String path, Json? body})>[];
  Completer<Json>? prepareCompleter;
  bool failNextPrepare = false;
  bool failState = false;

  final tracks = <int, Json>{
    1: {
      'id': 1,
      'title': 'Midnight City',
      'artist': 'M83',
      'storage': 'file',
      'playable': true,
      'liked': 0,
      'disliked': 0,
      'cover': '/api/cover/1',
      'meta': {
        'duration': 243,
        'album': 'Hurry Up',
        'genre': 'Synthpop',
        'year': 2011,
        'energy': 0.82,
        'valence': 0.65,
      },
      'why': {
        'features': {'tag': 0.7},
      },
    },
    2: {
      'id': 2,
      'title': 'Nightcall',
      'artist': 'Kavinsky',
      'storage': 'cache',
      'playable': true,
      'liked': 1,
      'disliked': 0,
      'meta': {'duration': 258, 'album': 'OutRun', 'genre': 'Synthwave'},
    },
    3: {
      'id': 3,
      'title': 'Resonance',
      'artist': 'Home',
      'storage': 'gdrive',
      'playable': true,
      'liked': 0,
      'disliked': 0,
      'meta': {'duration': 212, 'genre': 'Chillwave'},
    },
    4: {
      'id': 4,
      'title': 'On Demand Track',
      'artist': 'Cloud Artist',
      'storage': 'none',
      'playable': false,
      'liked': 0,
      'disliked': 0,
      'meta': {'duration': 195},
    },
    5: {
      'id': 5,
      'title': 'Fresh Rebalance One',
      'artist': 'Boards of Canada',
      'storage': 'file',
      'playable': true,
      'liked': 0,
      'disliked': 0,
      'meta': {'duration': 220},
    },
    6: {
      'id': 6,
      'title': 'Fresh Rebalance Two',
      'artist': 'Tycho',
      'storage': 'streaming',
      'playable': true,
      'liked': 0,
      'disliked': 0,
      'meta': {'duration': 205},
    },
  };

  List<Json> vibeRows = [
    {'id': 10, 'name': 'Night Synth', 'count': 42, 'user_named': false},
    {'id': 11, 'name': 'Heavy Rock', 'count': 31, 'user_named': true},
  ];

  Json savedPresets = {
    'Late Night': {'mode': 'mix', 'novelty': 0.3, 'energy': 0.2},
  };

  @override
  Future<Json> request(String path, [Json? body]) async {
    calls.add((path: path, body: body));
    final clean = path.split('?').first;
    if (clean == 'state' && failState) {
      throw const MuseError('Server unreachable');
    }
    if (clean.startsWith('prepare/')) {
      if (prepareCompleter != null) {
        final c = prepareCompleter!;
        prepareCompleter = null;
        return c.future;
      }
      final id = int.parse(clean.split('/').last);
      if (failNextPrepare) {
        failNextPrepare = false;
        return {'ready': false, 'streaming': false, 'track': tracks[id]};
      }
      final updated = {...tracks[id]!, 'storage': 'cache', 'playable': true};
      tracks[id] = updated;
      return {'ready': true, 'streaming': false, 'track': updated};
    }
    if (clean.startsWith('vibes/') && clean != 'vibes/rebuild') {
      final id = int.parse(clean.split('/').last);
      final name = body!['name'] as String;
      vibeRows = [
        for (final v in vibeRows)
          v['id'] == id ? {...v, 'name': name, 'user_named': true} : v,
      ];
      return {
        'vibe': vibeRows.firstWhere((v) => v['id'] == id),
        'vibes': vibeRows,
      };
    }
    return switch (clean) {
      'state' => {
        'stats': {'total': 320, 'playable': 290, 'likes': 88, 'plays': 1420},
        'pending': 4,
        'cache': 4096,
        'prefetch': 6,
        'maxPrefetch': 30,
        'sources': ['soundcloud', 'ytmusic', 'ytsearch'],
        'defaults': {'mode': 'mix', 'novelty': 0.45, 'rebalanceOffset': 0},
        'presets': savedPresets,
        'learned': {'sound': 0.25, 'taste': 0.35},
        'cfg': {
          'mode': 'mix',
          'source': 'all',
          'seed': '',
          'rebalanceOffset': 1,
        },
        'modes': {
          'mix': {'novelty': 0.5},
          'new': {'novelty': 0.9},
        },
        'lists': [
          {'id': 1, 'name': 'Roadtrip', 'n': 10},
        ],
        'vibes': vibeRows,
        'clapPresets': [
          {
            'id': 'aggressive_metal',
            'name': 'Aggressive Metal',
            'has_vector': true,
          },
          {'id': 'chill_night', 'name': 'Night Chill', 'has_vector': true},
        ],
        'localVibeUrl': true,
        'canDownload': true,
        'permissions': {'enrichment': true, 'prefetch_pool': false},
        'enrich': {'total': 100, 'with_tags': 64, 'candidates': 25},
        'gdrive': {
          'configured': true,
          'archived_tracks': 12,
          'local_cache_tracks': 40,
        },
        'resume': null,
      },
      'tracks' => {
        'rows': [tracks[1]!, tracks[2]!, tracks[3]!],
      },
      'prefetch' => {'cached': true},
      'wave' => {
        'rows': [tracks[1]!, tracks[2]!, tracks[3]!, tracks[4]!],
        'vibe': {'active': false, 'label': ''},
      },
      'wave/rebalance' => {
        'rows': [tracks[2]!, tracks[5]!, tracks[6]!],
        'vibe': {'active': true, 'label': 'Вайб: Спокойнее ↑ · Грустное ↓'},
      },
      'map/wave' => {
        'nodes': [
          {
            'id': 1,
            'x': 400,
            'y': 300,
            'pinned': true,
            'cluster_id': 10,
            'region': 'Synth',
            'track': tracks[1]!,
          },
          {
            'id': 5,
            'x': 560,
            'y': 260,
            'pinned': false,
            'cluster_id': 10,
            'region': 'Synth',
            'track': tracks[5]!,
          },
        ],
        'regions': [
          {'name': 'Synth', 'x': 480, 'y': 240, 'cluster_id': 10},
        ],
        'mode': body?['cfg']?['mode'] ?? 'mix',
        'vibe': {'active': true, 'label': 'Map mood'},
      },
      'vibes' => {'vibes': vibeRows},
      'vibes/rebuild' => {
        'vibes': [
          ...vibeRows,
          {'id': 12, 'name': 'New Vibe', 'count': 15, 'user_named': false},
        ],
      },
      'presets/clap' => {
        'presets': [
          {'id': 'aggressive_metal', 'name': 'Aggressive Metal'},
        ],
        'localVibeUrl': true,
      },
      'presets/encode' => {
        'vector': [0.25, 0.5, 0.75],
        'model': 'clap',
      },
      'enrich/status' => {'total': 100, 'with_tags': 70, 'candidates': 30},
      'enrich/run' => {
        'result': {'processed': 5},
        'status': {'total': 100, 'with_tags': 75, 'candidates': 33},
      },
      'gdrive/status' => {'configured': true, 'archived_tracks': 15},
      'gdrive/sync' => {
        'status': {'configured': true, 'archived_tracks': 18},
      },
      'gdrive/prefetch' => {
        'status': {'configured': true, 'archived_tracks': 22},
      },
      'settings' => () {
        if (body?['preset'] != null) {
          final name = body!['preset'] as String;
          if (body['remove'] == true) {
            savedPresets = Map<String, dynamic>.from(savedPresets)
              ..remove(name);
          } else {
            savedPresets = {
              ...savedPresets,
              name: Map<String, dynamic>.from(body['cfg'] as Map),
            };
          }
        }
        return <String, dynamic>{
          if (body?['cfg'] != null) 'cfg': body!['cfg'],
          if (body?['permissions'] != null) 'permissions': body!['permissions'],
          if (body?['prefetch'] != null) 'prefetch': body!['prefetch'],
          'presets': savedPresets,
        };
      }(),
      'artist' => {
        'rules': {body!['artist'].toString().toLowerCase(): body['rule']},
      },
      'discover' => {'count': 7},
      'sources/search' => {
        'rows': [
          {
            'artist': 'M83',
            'title': 'Midnight City (Live)',
            'album': 'Live',
            'source': 'soundcloud',
            'token': 'tok-live-1',
            'duration': 260,
            'cover_url': 'https://example.com/live.jpg',
            'inLibrary': null,
            'liked': false,
          },
        ],
      },
      'sources/play' => {'id': 5, 'ready': true, 'track': tracks[5]!},
      'sources/like' => {
        'id': 5,
        'track': {...tracks[5]!, 'liked': body?['unlike'] == true ? 0 : 1},
      },
      'sources/add' => {'id': 5, 'queued': 1},
      'sources/replace' => {
        'id': body!['id'],
        'queued': 1,
        'track': {...tracks[body['id']]!, 'storage': 'cache', 'playable': true},
      },
      'event' => {
        'track': {
          ...tracks[body!['id']]!,
          if (body['action'] == 'like') 'liked': 1,
          if (body['action'] == 'unlike') 'liked': 0,
          if (body['action'] == 'dislike') ...{'disliked': 1, 'liked': 0},
          if (body['action'] == 'restore') 'disliked': 0,
        },
      },
      _ => throw StateError('Unhandled path: $path'),
    };
  }
}

class MockAudioPlayer extends Fake implements AudioPlayer {
  @override
  bool playing = false;
  @override
  Duration position = Duration.zero;
  @override
  Duration duration = const Duration(seconds: 240);

  final _stateController = StreamController<ProcessingState>.broadcast();
  final setUrlCalls = <String>[];
  int playCalls = 0;
  int pauseCalls = 0;
  int stopCalls = 0;
  final seekCalls = <Duration>[];

  @override
  Stream<ProcessingState> get processingStateStream => _stateController.stream;
  @override
  Stream<Duration> get positionStream => const Stream.empty();
  @override
  Stream<bool> get playingStream => const Stream.empty();

  @override
  Future<Duration?> setUrl(
    String url, {
    Map<String, String>? headers,
    Duration? initialPosition,
    bool preload = true,
    dynamic tag,
  }) async {
    setUrlCalls.add(url);
    position = initialPosition ?? Duration.zero;
    return duration;
  }

  @override
  Future<void> seek(Duration? position, {int? index}) async {
    if (position != null) {
      this.position = position;
      seekCalls.add(position);
    }
  }

  @override
  Future<void> play() async {
    playCalls++;
    playing = true;
  }

  @override
  Future<void> pause() async {
    pauseCalls++;
    playing = false;
  }

  @override
  Future<void> stop() async {
    stopCalls++;
    playing = false;
  }

  @override
  Future<void> dispose() async {
    await _stateController.close();
  }
}

void main() {
  group('API models and parsing', () {
    test('Track v2 fields, available storage set, and fromAllRows', () {
      final t = Track({
        'id': 42,
        'title': 'Solar',
        'artist': 'Artist',
        'liked': 1,
        'disliked': 0,
        'storage': 'gdrive',
        'playable': true,
        'cover': '/api/cover/42',
        'meta': {
          'duration': 185.6,
          'album': 'Orbit',
          'genre': 'Electronic',
          'year': 2024,
          'energy': 0.75,
          'valence': 0.4,
        },
        'why': {
          'score': 0.91,
          'features': {'tag': 0.8},
        },
      });
      expect(t.id, 42);
      expect(t.liked, true);
      expect(t.disliked, false);
      expect(t.storage, 'gdrive');
      expect(t.playable, true);
      expect(t.genre, 'Electronic');
      expect(t.year, 2024);
      expect(t.energy, 0.75);
      expect(t.valence, 0.4);
      expect(t.why?['score'], 0.91);
      expect(t.features?['tag'], 0.8);

      final result = {
        'rows': [
          for (final s in [
            'file',
            'cloud',
            'cache',
            'gdrive',
            'streaming',
            'stream',
            'none',
          ])
            {'id': 1, 'title': s, 'artist': 'A', 'storage': s},
        ],
      };
      expect(Track.fromRows(result).map((e) => e.title), [
        'file',
        'cloud',
        'cache',
        'gdrive',
        'streaming',
      ]);
      expect(Track.fromAllRows(result).length, 7);
    });

    test('MapNode, MapRegion, WaveMapResult, SearchHit parsing', () {
      final map = WaveMapResult.fromJson({
        'nodes': [
          {
            'id': 7,
            'x': 250.5,
            'y': 410.0,
            'pinned': true,
            'cluster_id': 3,
            'region': 'Ambient',
            'track': {
              'id': 7,
              'title': 'Drift',
              'artist': 'Eno',
              'storage': 'none',
            },
          },
        ],
        'regions': [
          {'name': 'Ambient', 'x': 240, 'y': 380, 'cluster_id': 3},
        ],
        'mode': 'venture',
        'vibe': {'active': true, 'label': 'Calm'},
      });
      expect(map.mode, 'venture');
      expect(map.nodes.single.pinned, true);
      expect(map.nodes.single.clusterId, 3);
      expect(map.nodes.single.region, 'Ambient');
      expect(map.nodes.single.toPinnedJson(), {
        'id': 7,
        'x': 250.5,
        'y': 410.0,
      });
      expect(map.regions.single.name, 'Ambient');
      expect(map.vibe?['label'], 'Calm');

      final hit = SearchHit.fromJson({
        'artist': 'M83',
        'title': 'Midnight City',
        'album': 'Hurry Up',
        'source': 'ytmusic',
        'token': 'abc',
        'duration': 243,
        'cover_url': 'https://img.example/1.jpg',
        'inLibrary': 1,
        'liked': true,
      });
      expect(hit.coverUrl, 'https://img.example/1.jpg');
      expect(hit.inLibrary, 1);
      expect(hit.liked, true);
    });
  });

  group('Session v2 & Wave 4 state transitions', () {
    test(
      'initialize populates v2, settings, server status, and vibe/preset names',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);

        await session.initialize();
        expect(session.vibes.length, 2);
        expect(session.clapPresets.length, 2);
        expect(session.localVibeUrl, true);
        expect(session.canDownload, true);
        expect(session.rebalanceOffset, 1);
        expect(session.enrichStatus?['with_tags'], 64);
        expect(session.gdriveStatus?['archived_tracks'], 12);
        expect(session.permissions['enrichment'], true);

        // Wave 4 settings & server status fields
        expect(session.defaults['novelty'], 0.45);
        expect(session.savedPresets.containsKey('Late Night'), true);
        expect(session.learnedWeights['taste'], 0.35);
        expect(session.availableSources, ['soundcloud', 'ytmusic', 'ytsearch']);
        expect(session.prefetchCount, 6);
        expect(session.maxPrefetch, 30);
        expect(session.serverStats['total'], 320);
        expect(session.pendingJobs, 4);
        expect(session.cacheLimitMb, 4096);
        expect(session.serverOnline, true);
        expect(session.serverLatencyMs, isNotNull);
        expect(session.lastServerCheck, isNotNull);

        session.setSource('vibe', '10');
        expect(session.sourceName, 'Night Synth');
        session.setSource('preset', 'aggressive_metal');
        expect(session.sourceName, 'Aggressive Metal');
      },
    );

    test('checkServerStatus updates online/offline state and latency', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();

      server.failState = true;
      await session.checkServerStatus();
      expect(session.serverOnline, false);
      expect(session.serverLatencyMs, isNull);

      server.failState = false;
      await session.checkServerStatus();
      expect(session.serverOnline, true);
      expect(session.serverLatencyMs, isNotNull);
    });

    test(
      'availabilityOf covers device, server, missing, loading, failed',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(server, audio, (_) {});
        addTearDown(session.dispose);
        await session.initialize();

        final tDevice = Track(server.tracks[1]!);
        final tServer = Track(server.tracks[3]!);
        final tMissing = Track(server.tracks[4]!);

        expect(session.availabilityOf(tDevice), 'device');
        expect(session.availabilityOf(tServer), 'server');
        expect(session.availabilityOf(tMissing), 'missing');

        final pending = Completer<Json>();
        server.prepareCompleter = pending;
        final dlFuture = session.downloadTrack(tMissing);
        expect(session.availabilityOf(tMissing), 'loading');
        pending.complete({
          'ready': true,
          'streaming': false,
          'track': {...server.tracks[4]!, 'storage': 'cache', 'playable': true},
        });
        await dlFuture;
        expect(session.downloadingIds.contains(tMissing.id), false);

        server.failNextPrepare = true;
        await session.downloadTrack(tMissing);
        expect(session.availabilityOf(tMissing), 'failed');
      },
    );

    test(
      'cancelLoad / toggle during preparing aborts on-demand playback',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);
        await session.initialize();

        final pendingPrepare = Completer<Json>();
        server.prepareCompleter = pendingPrepare;
        final onDemandTrack = Track(server.tracks[4]!);
        final playFuture = session.play([
          (track: onDemandTrack, from: 'Map'),
        ], 0);

        await Future<void>.delayed(Duration.zero);
        expect(session.preparing, true);
        expect(session.availabilityOf(onDemandTrack), 'loading');

        await session.toggle();
        expect(session.preparing, false);
        expect(audio.pauseCalls, greaterThanOrEqualTo(1));

        pendingPrepare.complete({
          'ready': true,
          'streaming': false,
          'track': {...server.tracks[4]!, 'storage': 'cache', 'playable': true},
        });
        final started = await playFuture;
        expect(started, false);
        expect(audio.setUrlCalls, isEmpty);
        expect(audio.playCalls, 0);
      },
    );

    test('on-demand track prepares before setUrl and prefetches non-local upcoming', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();

      // Playing track 1 with upcoming [track 2 (cache), track 3 (gdrive), track 4 (none)]
      // should trigger prefetch for track 3 and track 4, skipping track 2 (cache).
      expect(await session.startFlow(), true);
      await Future<void>.delayed(Duration.zero);
      final prefetchCalls = server.calls
          .where((c) => c.path == 'prefetch')
          .toList();
      expect(prefetchCalls.length, 2);
      expect(prefetchCalls[0].body, {'current': 1, 'queue': [2, 3]});
      expect(prefetchCalls[1].body, {'current': 1, 'queue': [2, 3, 4]});

      final t4 = Track(server.tracks[4]!);
      expect(await session.play([(track: t4, from: 'Wave')], 0), true);
      expect(server.calls.any((c) => c.path == 'prepare/4'), true);
      expect(audio.setUrlCalls.last, endsWith('/api/play/4'));
      expect(session.current?.storage, 'cache');
      expect(session.availabilityOf(session.current!), 'server');
    });

    test(
      'heardIds excluded in wave, departure fractions reported, skipNext/skipPrevious work',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);
        await session.initialize();

        await session.startFlow();
        expect(session.heardIds, contains(1));

        // Listen 50% (120/240s) and skipNext -> reports 'leave'
        audio.position = const Duration(seconds: 120);
        await session.skipNext();
        expect(session.current?.id, 2);
        expect(session.heardIds, containsAll([1, 2]));
        expect(
          server.calls.any(
            (c) =>
                c.path == 'event' &&
                c.body?['id'] == 1 &&
                c.body?['action'] == 'leave',
          ),
          true,
        );

        // Listen 90% (216/240s) and skipPrevious -> reports 'finish' and returns to index 0
        audio.position = const Duration(seconds: 216);
        await session.skipPrevious();
        expect(session.current?.id, 1);
        expect(
          server.calls.any(
            (c) =>
                c.path == 'event' &&
                c.body?['id'] == 2 &&
                c.body?['action'] == 'finish',
          ),
          true,
        );

        // Starting Discover wave passes heardIds in exclude
        session.setMode('new');
        await session.startFlow();
        final waveCall = server.calls.lastWhere((c) => c.path == 'wave');
        expect(waveCall.body?['exclude'], containsAll([1, 2]));
      },
    );

    test(
      'toggleDislike skips, rebalances with English vibe label, and resetVibe clears',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);
        await session.initialize();

        expect(await session.startFlow(), true);
        expect(session.waveMode, true);
        expect(session.queue.map((e) => e.track.id), [1, 2, 3, 4]);
        expect(session.rebalanceOffset, 1);

        await session.toggleDislike(session.current!);
        expect(session.disliked(Track(server.tracks[1]!)), true);
        expect(session.current?.id, 2);
        expect(session.queue.map((e) => e.track.id), [1, 2, 3, 5, 6]);
        expect(session.liveVibe?['active'], true);
        expect(session.liveVibe?['label'], 'Vibe: Calmer ↑ · Sad ↓');
        expect(
          session.sessionContext.any((c) => c[0] == 1 && c[1] == -1.0),
          true,
        );

        await session.setRebalanceOffset(3);
        expect(session.rebalanceOffset, 3);
        expect(
          server.calls.any(
            (c) =>
                c.path == 'settings' && c.body?['cfg']?['rebalanceOffset'] == 3,
          ),
          true,
        );

        await session.resetVibe();
        expect(session.sessionContext, isEmpty);
        final lastReb = server.calls.lastWhere(
          (c) => c.path == 'wave/rebalance',
        );
        expect(lastReb.body?['offset'], 0);
      },
    );

    test('settings helpers: saveConfig, setPrefetchCount, setPermission, presets', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();

      await session.saveConfig({...session.config, 'novelty': 0.8});
      expect(session.config['novelty'], 0.8);

      await session.setPrefetchCount(12);
      expect(session.prefetchCount, 12);

      await session.setPermission('soundcloud', true);
      expect(session.permissions['soundcloud'], true);

      await session.saveFlowPreset('Gym');
      expect(session.savedPresets.containsKey('Gym'), true);

      session.applyFlowPreset('Late Night');
      expect(session.config['energy'], 0.2);

      await session.deleteFlowPreset('Gym');
      expect(session.savedPresets.containsKey('Gym'), false);
    });

    test('track action helpers: startFrom*, markKnown, reportAi, blockArtist, discoverSimilar', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();

      final t1 = Track(server.tracks[1]!);
      await session.startFromTrack(t1);
      expect(session.config['source'], 'track');
      expect(session.config['seed'], '1');

      await session.startFromArtist('M83');
      expect(session.config['source'], 'artist');
      expect(session.config['seed'], 'M83');

      await session.startFromAlbum('M83', 'Hurry Up');
      expect(session.config['source'], 'album');
      expect(session.config['seed'], 'M83\nHurry Up');

      await session.markKnown(t1);
      expect(
        server.calls.any(
          (c) => c.path == 'event' && c.body?['action'] == 'known',
        ),
        true,
      );

      final found = await session.discoverSimilar(t1);
      expect(found, 7);

      await session.reportAi(Track(server.tracks[1]!));
      expect(
        server.calls.any(
          (c) => c.path == 'event' && c.body?['action'] == 'report',
        ),
        true,
      );

      await session.blockArtist('Kavinsky');
      expect(
        server.calls.any(
          (c) =>
              c.path == 'artist' &&
              c.body?['artist'] == 'Kavinsky' &&
              c.body?['rule'] == 'block',
        ),
        true,
      );
    });

    test('startVibe, rebuildVibes, renameVibe, startPreset, startPrompt', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();

      await session.startVibe(10);
      expect(session.config['source'], 'vibe');
      expect(session.config['seed'], '10');
      expect(session.sourceName, 'Night Synth');

      await session.renameVibe(10, 'Cosmic Synth');
      expect(session.sourceName, 'Cosmic Synth');

      await session.rebuildVibes();
      expect(session.vibes.length, 3);

      await session.startPreset('chill_night');
      expect(session.config['source'], 'preset');
      expect(session.config['seed'], 'chill_night');
      expect(session.sourceName, 'Night Chill');

      await session.startPrompt('dark synthwave rain');
      expect(session.config['source'], 'preset');
      expect(session.config['seed'], 'custom');
      expect(session.activePromptLabel, 'dark synthwave rain');
      expect(session.activePresetVector, [0.25, 0.5, 0.75]);
      final waveCall = server.calls.lastWhere((c) => c.path == 'wave');
      expect(waveCall.body?['presetVector'], [0.25, 0.5, 0.75]);
    });

    test(
      'enrich, gdrive, permissions, and replaceTrackVersion reload current',
      () async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);
        await session.initialize();

        await session.refreshEnrichAndGdrive();
        expect(session.enrichStatus?['with_tags'], 70);
        expect(session.gdriveStatus?['archived_tracks'], 15);

        await session.runEnrichNow();
        expect(session.enrichStatus?['with_tags'], 75);

        await session.syncGdriveNow();
        expect(session.gdriveStatus?['archived_tracks'], 18);

        await session.prefetchGdriveNow();
        expect(session.gdriveStatus?['archived_tracks'], 22);

        await session.setEnrichmentPermission(false);
        expect(session.permissions['enrichment'], false);
        await session.setPrefetchPoolPermission(true);
        expect(session.permissions['prefetch_pool'], true);

        await session.play([(track: Track(server.tracks[1]!), from: 'Lib')], 0);
        final beforeUrls = audio.setUrlCalls.length;
        await session.replaceTrackVersion(1, 'tok-live-1');
        expect(server.calls.any((c) => c.path == 'sources/replace'), true);
        expect(audio.setUrlCalls.length, beforeUrls + 1);
        expect(session.current?.storage, 'cache');
      },
    );

    test('fetchWaveMap, applyMapRoute, and playFromMap', () async {
      final server = MockV2Server();
      final audio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      await session.initialize();
      await session.play([(track: Track(server.tracks[1]!), from: 'Lib')], 0);

      final pinned = [
        MapNode(track: Track(server.tracks[1]!), x: 400, y: 300, pinned: true),
      ];
      final map = await session.fetchWaveMap(
        mode: 'new',
        pinned: pinned,
        artistLimit: 3,
      );
      expect(map.mode, 'new');
      expect(map.nodes.length, 2);
      expect(session.liveVibe?['label'], 'Map mood');

      final mapCall = server.calls.lastWhere((c) => c.path == 'map/wave');
      expect(mapCall.body?['artistLimit'], 3);
      expect(mapCall.body?['pinned'], [
        {'id': 1, 'x': 400.0, 'y': 300.0},
      ]);

      final beforePlayCalls = audio.playCalls;
      session.applyMapRoute([
        Track(server.tracks[5]!),
        Track(server.tracks[6]!),
      ]);
      expect(session.current?.id, 1);
      expect(session.queue.map((e) => e.track.id), [1, 5, 6]);
      expect(audio.playCalls, beforePlayCalls);

      await session.playFromMap(Track(server.tracks[5]!), [
        Track(server.tracks[6]!),
        Track(server.tracks[2]!),
      ]);
      expect(session.index, 0);
      expect(session.current?.id, 5);
      expect(session.queue.map((e) => e.track.id), [5, 6, 2]);
      expect(audio.setUrlCalls.last, endsWith('/api/play/5'));
    });
  });

  group('Catalog Online Search & Replace Version Sheet widgets', () {
    testWidgets(
      'Online search switch queries sources and supports Add/Like/Play',
      (tester) async {
        final server = MockV2Server();
        final audio = MockAudioPlayer();
        final session = Session(
          server,
          audio,
          (e) => fail('Unexpected error: $e'),
        );
        addTearDown(session.dispose);
        await session.initialize();

        var listened = false;
        await tester.pumpWidget(
          MaterialApp(
            theme: museTheme(),
            home: Scaffold(
              body: Catalog(
                session,
                'Search',
                listen: () => listened = true,
                newList: () {},
                more: (_) {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.text('Online'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'M83');
        await tester.testTextInput.receiveAction(TextInputAction.search);
        await tester.pumpAndSettle();

        expect(find.text('Midnight City (Live)'), findsOneWidget);
        expect(server.calls.any((c) => c.path == 'sources/search'), true);

        await tester.tap(find.byTooltip('Add to library'));
        await tester.pumpAndSettle();
        expect(server.calls.any((c) => c.path == 'sources/add'), true);
        expect(find.byTooltip('In library'), findsOneWidget);

        await tester.tap(find.byTooltip('Add to Favorites'));
        await tester.pumpAndSettle();
        expect(server.calls.any((c) => c.path == 'sources/like'), true);
        expect(find.byTooltip('Remove from Favorites'), findsOneWidget);

        await tester.tap(find.text('Midnight City (Live)'));
        await tester.pumpAndSettle();
        expect(server.calls.any((c) => c.path == 'sources/play'), true);
        expect(listened, true);
      },
    );

    testWidgets('showReplaceVersionSheet previews and replaces track version', (
      tester,
    ) async {
      final server = MockV2Server();
      final audio = MockAudioPlayer()..playing = true;
      final previewAudio = MockAudioPlayer();
      final session = Session(server, audio, (e) => fail('Unexpected error: $e'));
      addTearDown(session.dispose);
      addTearDown(previewAudio.dispose);
      await session.initialize();
      final t1 = Track(server.tracks[1]!);

      expect(
        server.previewUrl('tok-live-1').toString(),
        'https://muse.example/api/sources/preview?token=tok-live-1',
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: museTheme(),
          home: Builder(
            builder: (context) => Scaffold(
              body: Column(
                children: [
                  vibeChip({'active': true, 'label': 'Test vibe'}, onReset: () {}),
                  FilledButton(
                    onPressed: () => showReplaceVersionSheet(
                      context,
                      session,
                      t1,
                      previewPlayer: previewAudio,
                    ),
                    child: const Text('Replace'),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Test vibe'), findsOneWidget);

      await tester.tap(find.text('Replace'));
      await tester.pumpAndSettle();

      expect(find.text('Replace audio version'), findsOneWidget);
      expect(find.text('Midnight City (Live)'), findsOneWidget);

      // Tap preview button -> pauses main player and loads preview URL
      await tester.tap(find.byTooltip('Preview version'));
      await tester.pumpAndSettle();
      expect(audio.pauseCalls, greaterThanOrEqualTo(1));
      expect(
        previewAudio.setUrlCalls.last,
        'https://muse.example/api/sources/preview?token=tok-live-1',
      );
      expect(previewAudio.playCalls, 1);
      expect(find.byTooltip('Stop preview'), findsOneWidget);

      // Tap Use -> stops preview and replaces version
      await tester.tap(find.text('Use'));
      await tester.pumpAndSettle();

      expect(previewAudio.stopCalls, greaterThanOrEqualTo(2));
      expect(
        server.calls.any(
          (c) =>
              c.path == 'sources/replace' &&
              c.body?['id'] == 1 &&
              c.body?['token'] == 'tok-live-1',
        ),
        true,
      );
    });
  });
}
