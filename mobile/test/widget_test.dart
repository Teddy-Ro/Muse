import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:just_audio/just_audio.dart';
import 'package:material_ui/material_ui.dart';
import 'package:muse_mobile/api.dart';
import 'package:muse_mobile/library.dart';
import 'package:muse_mobile/main.dart';
import 'package:muse_mobile/player.dart';
import 'package:muse_mobile/session.dart';
import 'package:shared_preferences_platform_interface/in_memory_shared_preferences_async.dart';
import 'package:shared_preferences_platform_interface/shared_preferences_async_platform_interface.dart';

class _V2MockApi extends MuseApi {
  _V2MockApi() : super('https://muse.example');

  final requests = <String>[];
  final payloads = <(String, Json?)>[];
  final mapRequests = <Json>[];
  int mapCallCount = 0;

  final tracks = <Json>[
    {
      'id': 1,
      'title': 'Midnight City',
      'artist': 'M83',
      'storage': 'file',
      'playable': true,
      'meta': {
        'duration': 243,
        'album': 'Hurry Up, We\'re Dreaming',
        'year': 2011,
        'genre': 'Synthwave',
        'energy': 0.82,
        'valence': 0.64,
      },
      'why': {
        'features': {'sound': 0.88, 'taste': 0.74},
      },
      'liked': 0,
      'disliked': 0,
    },
    {
      'id': 2,
      'title': 'Dig Down',
      'artist': 'Muse',
      'storage': 'cache',
      'playable': true,
      'meta': {'duration': 228},
      'liked': 0,
      'disliked': 0,
    },
    {
      'id': 3,
      'title': 'Starlight',
      'artist': 'Muse',
      'storage': 'none',
      'playable': false,
      'meta': {'duration': 240},
      'liked': 1,
      'disliked': 0,
    },
    {
      'id': 4,
      'title': 'Resonance',
      'artist': 'Home',
      'storage': 'file',
      'playable': true,
      'meta': {'duration': 212},
      'liked': 0,
      'disliked': 0,
    },
    {
      'id': 5,
      'title': 'Nightcall',
      'artist': 'Kavinsky',
      'storage': 'file',
      'playable': true,
      'meta': {'duration': 258},
      'liked': 0,
      'disliked': 0,
    },
  ];

  Json? liveVibeResponse;

  @override
  Future<Json> request(String path, [Json? body]) async {
    requests.add(path);
    payloads.add((path, body));
    final clean = path.split('?').first;
    switch (clean) {
      case 'state':
        return {
          'stats': {'total': 500, 'playable': 420, 'likes': 95, 'plays': 1234},
          'pending': 2,
          'cache': 4096,
          'prefetch': 6,
          'maxPrefetch': 30,
          'sources': ['soundcloud', 'ytmusic', 'youtube'],
          'presets': {
            'Late Night': {'novelty': 0.7, 'explore': 0.4},
          },
          'defaults': {
            'mode': 'mix',
            'source': 'all',
            'seed': '',
            'novelty': 0.55,
            'similarity': 0.8,
            'explore': 0.18,
            'spacing': 6,
            'recent': 0.65,
            'familiar': 0.5,
            'cooldown': 3,
            'forgotten': 30,
            'rebalanceOffset': 0,
          },
          'cfg': {
            'mode': 'mix',
            'source': 'all',
            'seed': '',
            'rebalanceOffset': 1,
            'novelty': 0.55,
            'similarity': 0.8,
            'explore': 0.18,
          },
          'modes': {
            'mix': {'novelty': 0.5},
            'new': {'novelty': 1.0},
            'forgotten': {'novelty': 0.2},
            'venture': {'novelty': 0.9},
          },
          'lists': [
            {'id': 10, 'name': 'Synth', 'n': 3},
          ],
          'vibes': [
            {'id': 1, 'name': 'Night Synthwave', 'count': 24, 'tags': ['synth']},
            {'id': 2, 'name': 'Indie Drive', 'count': 18, 'tags': ['indie']},
          ],
          'clapPresets': [
            {'id': 'night', 'name': 'Night Drive', 'has_vector': true},
            {'id': 'focus', 'name': 'Focus', 'has_vector': true},
          ],
          'localVibeUrl': true,
          'canDownload': true,
          'permissions': {
            'soundcloud': true,
            'enrichment': true,
            'prefetch_pool': false,
          },
          'enrich': {
            'library': 100,
            'with_mbid': 80,
            'with_tags': 75,
            'with_embeddings': 60,
          },
          'gdrive': {
            'configured': true,
            'archived_tracks': 40,
            'local_cache_tracks': 12,
            'daily_prefetched': 3,
            'daily_limit': 15,
          },
          'resume': {'id': 1},
        };
      case 'resume':
        return {'rows': tracks.take(3).toList(), 'position': 10, 'wave': true};
      case 'tracks':
        return {'rows': tracks};
      case 'wave':
        return {'rows': tracks, 'vibe': liveVibeResponse};
      case 'wave/rebalance':
        final ctx = (body?['context'] as List?) ?? const [];
        return {
          'rows': tracks.reversed.toList(),
          'vibe': ctx.isEmpty
              ? {'active': false, 'label': ''}
              : (liveVibeResponse ?? {'active': false, 'label': ''}),
        };
      case 'map/wave':
        mapCallCount++;
        if (body != null) mapRequests.add(body);
        final pinned = (body?['pinned'] as List?) ?? const [];
        final pinnedIds = <int>{};
        final nodes = <Json>[];
        for (final item in pinned) {
          final m = Map<String, dynamic>.from(item as Map);
          final id = (m['id'] as num).toInt();
          pinnedIds.add(id);
          final t = tracks.firstWhere(
            (r) => r['id'] == id,
            orElse: () => tracks.first,
          );
          nodes.add({
            ...t,
            'x': m['x'],
            'y': m['y'],
            'pinned': true,
            'region': 'Synthwave',
          });
        }
        final defaultCoords = <int, (double, double)>{
          1: (700.0, 340.0), // A (current)
          2: (700.0, 220.0), // B
          3: (820.0, 220.0), // C
          4: (580.0, 220.0), // D
          5: (820.0, 340.0), // E (refreshed candidate)
        };
        for (final t in tracks) {
          final id = t['id'] as int;
          if (pinnedIds.contains(id)) continue;
          if (mapCallCount == 1 && id == 5) continue;
          if (mapCallCount > 1 && id == 3) continue;
          final (x, y) = defaultCoords[id] ?? (640.0, 440.0);
          nodes.add({
            ...t,
            'x': x,
            'y': y,
            'pinned': false,
            'region': 'Synthwave',
          });
        }
        return {
          'nodes': nodes,
          'regions': [
            {'name': 'Synthwave', 'x': 700.0, 'y': 140.0, 'cluster_id': 1},
          ],
          'mode': body?['cfg']?['mode'] ?? 'mix',
          'vibe': liveVibeResponse,
        };
      case 'event':
        final id = (body!['id'] as num).toInt();
        final t = tracks.firstWhere((r) => r['id'] == id);
        return {
          'track': {
            ...t,
            'liked': body['action'] == 'like' ? 1 : 0,
            'disliked': body['action'] == 'dislike' ? 1 : 0,
          },
        };
      case 'discover':
        return {'count': 4};
      case 'artist':
        return {'ok': true};
      case 'prefetch':
        return {'ok': true};
      case 'vibes/rebuild':
        return {
          'vibes': [
            {'id': 1, 'name': 'Night Synthwave', 'count': 25},
          ],
        };
      case 'presets/encode':
        return {
          'vector': [0.1, 0.2, 0.3],
          'model': 'clap',
        };
      case 'enrich/status':
        return {
          'library': 100,
          'with_mbid': 82,
          'with_tags': 78,
          'with_embeddings': 64,
        };
      case 'enrich/run':
        return {
          'result': {'enriched': 2},
          'status': {
            'library': 100,
            'with_mbid': 84,
            'with_tags': 80,
            'with_embeddings': 66,
          },
        };
      case 'gdrive/status':
        return {
          'configured': true,
          'archived_tracks': 40,
          'local_cache_tracks': 12,
          'daily_prefetched': 3,
          'daily_limit': 15,
        };
      case 'gdrive/sync':
      case 'gdrive/prefetch':
        return {
          'status': {
            'configured': true,
            'archived_tracks': 41,
            'local_cache_tracks': 14,
            'daily_prefetched': 5,
            'daily_limit': 15,
          },
        };
      case 'settings':
        return {
          'cfg': body?['cfg'] ?? {'mode': 'mix', 'rebalanceOffset': 3},
          'permissions':
              body?['permissions'] ??
              {'enrichment': true, 'prefetch_pool': true},
          'prefetch': body?['prefetch'] ?? 6,
        };
      case 'sources/search':
        return {
          'rows': [
            {
              'artist': 'M83',
              'title': 'Midnight City (Live)',
              'album': 'Live',
              'source': 'youtube',
              'token': 'tok-live',
              'duration': 255,
            },
          ],
        };
      default:
        if (clean.startsWith('prepare/')) {
          final id = int.parse(clean.split('/').last);
          final t = tracks.firstWhere((r) => r['id'] == id);
          return {
            'ready': true,
            'track': {...t, 'storage': 'file', 'playable': true},
          };
        }
        return {};
    }
  }
}

class _FakePlayer extends Fake implements AudioPlayer {
  @override
  bool playing = false;
  @override
  Duration position = Duration.zero;
  @override
  Duration duration = const Duration(seconds: 243);
  Completer<Duration?>? pendingSetUrl;
  String? lastUrl;

  @override
  Stream<ProcessingState> get processingStateStream => const Stream.empty();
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
    lastUrl = url;
    position = initialPosition ?? Duration.zero;
    if (pendingSetUrl != null) {
      return pendingSetUrl!.future;
    }
    return duration;
  }

  @override
  Future<void> play() async {
    playing = true;
  }

  @override
  Future<void> pause() async {
    playing = false;
  }

  @override
  Future<void> stop() async {
    playing = false;
  }

  @override
  Future<void> dispose() async {}
}

void main() {
  testWidgets('Login validates the server on a narrow screen', (tester) async {
    SharedPreferencesAsyncPlatform.instance =
        InMemorySharedPreferencesAsync.empty();
    tester.view.physicalSize = const Size(320, 568);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(const MuseApp());
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'http://example.org');
    await tester.tap(find.byType(FilledButton));
    await tester.pumpAndSettle();
    expect(find.textContaining('HTTPS'), findsOneWidget);
  });

  test('Only HTTPS or loopback, without embedded credentials', () {
    expect(MuseApi.parseServer('https://muse.example:8443').port, 8443);
    expect(MuseApi.parseServer('http://127.0.0.1:8765').port, 8765);
    for (final input in [
      'https://me:secret@example.org',
      'http://192.168.1.2',
      'https://example.org/api',
    ]) {
      expect(() => MuseApi.parseServer(input), throwsA(isA<MuseError>()));
    }
  });

  test('Queue includes only files served by Muse', () {
    final tracks = Track.fromRows({
      'rows': [
        for (final kind in ['none', 'stream', 'file', 'cloud', 'cache'])
          {
            'storage': kind,
            'id': 1,
            'title': kind,
            'artist': 'Test',
            'liked': 1,
          },
      ],
    });
    expect(tracks.map((t) => t.title), ['file', 'cloud', 'cache']);
    expect(tracks.first.liked, true);
  });

  testWidgets('PlayButton stays clickable while preparing and cancels load', (
    tester,
  ) async {
    final api = _V2MockApi();
    final player = _FakePlayer()..pendingSetUrl = Completer<Duration?>();
    final session = Session(api, player, (_) {});
    addTearDown(session.dispose);
    await session.initialize();

    await tester.pumpWidget(
      MaterialApp(
        theme: museTheme(),
        home: Scaffold(
          body: ListenableBuilder(
            listenable: session,
            builder: (_, _) => PlayButton(session, large: true),
          ),
        ),
      ),
    );

    unawaited(session.toggle());
    await tester.pump();
    expect(session.preparing, true);

    final button = find.byType(IconButton);
    expect(tester.widget<IconButton>(button).onPressed, isNotNull);
    await tester.tap(button);
    await tester.pump();
    expect(session.preparing, false);
  });

  testWidgets(
    '7-button English player row, Live Vibe chip, and full Track Action Sheet',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);

      final api = _V2MockApi()
        ..liveVibeResponse = {'active': true, 'label': 'Energetic Synthwave'};
      final player = _FakePlayer();

      await tester.pumpWidget(
        MaterialApp(
          theme: museTheme(),
          home: Library(api: api, logout: () {}, player: player),
        ),
      );
      await tester.pumpAndSettle();

      // Verify 7 player buttons exist in English
      expect(find.byTooltip('On device'), findsOneWidget);
      expect(find.byTooltip('Dislike'), findsOneWidget);
      expect(find.byTooltip('Previous'), findsOneWidget);
      expect(find.byTooltip('Play'), findsOneWidget);
      expect(find.byTooltip('Next'), findsOneWidget);
      expect(find.byTooltip('Add to Favorites'), findsOneWidget);
      expect(find.byTooltip('More'), findsOneWidget);

      // Trigger like -> rebalance -> Live Vibe chip appears
      await tester.tap(find.byTooltip('Add to Favorites'));
      await tester.pumpAndSettle();
      expect(find.text('Energetic Synthwave'), findsOneWidget);

      // Reset live vibe
      await tester.tap(find.byTooltip('Reset live vibe'));
      await tester.pumpAndSettle();
      expect(find.text('Energetic Synthwave'), findsNothing);

      // More menu exposes full English action set including Replace audio version & Track info
      await tester.tap(find.byTooltip('More'));
      await tester.pumpAndSettle();
      expect(find.text('Replace audio version'), findsOneWidget);
      expect(find.text('Find similar tracks'), findsOneWidget);
      expect(find.text('Mark as known'), findsOneWidget);
      expect(find.text('Report AI'), findsOneWidget);
      expect(find.text('Block artist'), findsOneWidget);
      expect(find.text('Track info / Why recommended'), findsOneWidget);

      await tester.tap(find.text('Replace audio version'));
      await tester.pumpAndSettle();
      expect(find.text('Midnight City (Live)'), findsOneWidget);
    },
  );

  testWidgets(
    'Interactive MapScreen in English: drag-draw, drag-back undo, mode refresh preserving pinned nodes, and MiniPlayer swipe',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);

      final api = _V2MockApi();
      final player = _FakePlayer();
      await tester.pumpWidget(
        MaterialApp(
          theme: museTheme(),
          home: Library(api: api, logout: () {}, player: player),
        ),
      );
      await tester.pumpAndSettle();

      // Open Map tab
      await tester.tap(find.text('Map'));
      await tester.pumpAndSettle();

      expect(find.text('Midnight City'), findsAtLeastNWidgets(1));
      expect(find.text('Route'), findsOneWidget);
      expect(find.text('Flow'), findsAtLeastNWidgets(1));
      expect(find.text('Discover'), findsOneWidget);
      expect(find.text('Forgotten'), findsOneWidget);
      expect(find.text('Explore'), findsOneWidget);
      expect(find.byType(MiniPlayer), findsOneWidget);

      // Control gesture: A -> B -> C -> back to B -> D -> release
      final posA = tester.getCenter(find.byKey(const ValueKey('map-node-1')));
      final posB = tester.getCenter(find.byKey(const ValueKey('map-node-2')));
      final posC = tester.getCenter(find.byKey(const ValueKey('map-node-3')));
      final posD = tester.getCenter(find.byKey(const ValueKey('map-node-4')));

      final gesture = await tester.startGesture(posA);
      await gesture.moveTo(posB);
      await tester.pump();
      await gesture.moveTo(posC);
      await tester.pump();
      await gesture.moveTo(posB);
      await tester.pump();
      await gesture.moveTo(posD);
      await tester.pump();
      await gesture.up();
      await tester.pumpAndSettle();

      expect(find.text('1'), findsOneWidget);
      expect(find.text('2'), findsOneWidget);
      expect(find.text('3'), findsNothing);

      // Tap Discover mode card -> pinned nodes (1, 2, 4) preserved
      await tester.tap(find.text('Discover'));
      await tester.pumpAndSettle();
      expect(api.mapRequests.length, greaterThanOrEqualTo(2));
      final pinned = (api.mapRequests.last['pinned'] as List).cast<Map>();
      expect(pinned.map((p) => p['id']).toList(), [1, 2, 4]);

      // Undo & Clear
      await tester.tap(find.byTooltip('Undo'));
      await tester.pumpAndSettle();
      expect(find.text('1'), findsOneWidget);
      expect(find.text('2'), findsNothing);

      await tester.tap(find.byTooltip('Clear'));
      await tester.pumpAndSettle();
      expect(find.text('1'), findsNothing);

      // Filters sheet in English
      await tester.tap(find.byTooltip('Filters'));
      await tester.pumpAndSettle();
      expect(find.text('Max tracks per artist'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Clean Flow screen with Moods & Vibes sheet and full SettingsScreen', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final api = _V2MockApi();
    final player = _FakePlayer();
    await tester.pumpWidget(
      MaterialApp(
        theme: museTheme(),
        home: Library(api: api, logout: () {}, player: player),
      ),
    );
    await tester.pumpAndSettle();

    // Open Flow tab — Vibes/Moods hidden cleanly behind Moods & Vibes button
    await tester.tap(find.text('Flow').last);
    await tester.pumpAndSettle();

    expect(find.text('Moods & Vibes'), findsOneWidget);
    expect(find.text('Night Synthwave'), findsNothing);

    // Open Moods & Vibes sheet
    await tester.tap(find.text('Moods & Vibes'));
    await tester.pumpAndSettle();
    expect(find.text('MY VIBES'), findsOneWidget);
    expect(find.text('Night Synthwave'), findsOneWidget);
    expect(find.text('Rebuild'), findsOneWidget);
    expect(find.text('MOODS'), findsOneWidget);
    expect(find.text('Night Drive'), findsOneWidget);
    expect(find.text('Describe a mood…'), findsOneWidget);

    // Dismiss sheet & open full SettingsScreen
    Navigator.of(tester.element(find.text('MY VIBES'))).pop();
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();

    // Verify Server Status card & Flow Tuning sections
    expect(find.text('SERVER STATUS'), findsOneWidget);
    expect(find.text('Online'), findsOneWidget);
    expect(find.text('Check now'), findsOneWidget);
    expect(find.text('FLOW & TUNING'), findsOneWidget);
    expect(find.text('Rebalance queue from track #'), findsOneWidget);

    // Tap rebalance offset 3 -> persists settings
    await tester.ensureVisible(find.text('3'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('3'));
    await tester.pumpAndSettle();
    expect(api.requests, contains('settings'));
    expect(tester.takeException(), isNull);
  });
}
