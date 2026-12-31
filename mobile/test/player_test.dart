import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:just_audio/just_audio.dart';
import 'package:muse_mobile/api.dart';
import 'package:muse_mobile/library.dart';
import 'package:muse_mobile/main.dart';
import 'package:muse_mobile/session.dart';

class Server extends MuseApi {
  Server() : super('https://muse.example');
  final requests = <String>[];
  final actions = <Json>[];
  final data = <Json>[
    for (final (index, title) in [
      'Faidherbe Square',
      'Do Your Worst',
      'Comfortably Numb',
      'Pure Morning',
      'I Need Your Love',
      'Open Eye Signal',
      'A Walk',
    ].indexed)
      {
        'id': index + 1,
        'title': title,
        'artist': [
          'ProleteR',
          'Rival Sons',
          'Pink Floyd',
          'Placebo',
          'Calvin Harris feat. Ellie Goulding',
          'Jon Hopkins',
          'Tycho',
        ][index],
        'storage': 'file',
        'meta': {
          'duration': [207, 210, 361, 238, 90, 482, 316][index],
        },
        'liked': index == 4 ? 1 : 0,
      },
  ];
  @override
  Future<Json> request(String path, [Json? body]) async {
    requests.add(path);
    if (body != null) actions.add(body);
    switch (path.split('?').first) {
      case 'state':
        return {
          'cfg': {'mode': 'venture', 'source': 'list', 'seed': '2'},
          'modes': {
            'new': {'novelty': 1},
          },
          'lists': [
            {'id': 2, 'name': 'В ноль', 'n': 4},
          ],
          'resume': {'id': 1},
        };
      case 'resume':
        return {'rows': data, 'position': 1, 'wave': true};
      case 'wave':
        return {'rows': data.reversed.toList()};
      case 'event':
        return {
          'track': {
            ...data[body!['id'] - 1],
            'liked': body['action'] == 'like' ? 1 : 0,
          },
        };
      case 'history':
        return {
          'rows': [
            {
              'track': data.first,
              'source': {'name': 'Explore'},
            },
          ],
        };
      case 'tracks':
        return {'rows': data};
      case 'albums':
        return {
          'rows': [
            for (final (i, name) in [
              'Immunity',
              'Dive',
              'Migration',
              'There Is Love in You',
            ].indexed)
              {
                'name': name,
                'artist': ['Jon Hopkins', 'Tycho', 'Bonobo', 'Four Tet'][i],
              },
          ],
        };
      case 'artists':
        return {
          'rows': [
            {'name': 'Tycho', 'count': 1},
          ],
        };
      case 'list':
        return {'pid': 2};
      default:
        throw StateError(path);
    }
  }
}

class TestAudio extends Fake implements AudioPlayer {
  @override
  bool playing = false;
  @override
  Duration position = Duration.zero;
  @override
  Duration duration = const Duration(seconds: 207);
  @override
  Stream<ProcessingState> get processingStateStream => const Stream.empty();
  @override
  Stream<Duration> get positionStream => const Stream.empty();
  @override
  Stream<bool> get playingStream => const Stream.empty();
  String? url;
  @override
  Future<Duration?> setUrl(
    String url, {
    Map<String, String>? headers,
    Duration? initialPosition,
    bool preload = true,
    dynamic tag,
  }) async {
    this.url = url;
    position = initialPosition ?? Duration.zero;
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
  test(
    'Resume is silent, upcoming shuffle preserves current, Flow sends mode and source',
    () async {
      final server = Server();
      final audio = TestAudio();
      final s = Session(server, audio, (e) => fail('$e'));
      addTearDown(s.dispose);
      await s.initialize();
      expect(audio.url, isNull);
      expect(s.position.inSeconds, 1);
      await s.toggle();
      expect(audio.url, endsWith('/api/play/1'));
      expect(audio.position.inSeconds, 1);
      await s.jump(2);
      s.shuffle();
      expect(s.queue.take(3).map((e) => e.track.id), [1, 2, 3]);
      s.playNext(s.queue.last.track);
      expect(s.queue[3].from, 'Play next');
      s.setMode('new');
      s.setSource('liked');
      expect(await s.startFlow(), true);
      expect(
        server.actions.firstWhere((e) => e.containsKey('cfg'))['cfg'],
        containsPair('novelty', 1),
      );
      expect(s.queue.first.from, 'Discover');
      expect(s.current?.id, 7);
      await s.favorite(s.current!);
      expect(s.liked(s.current!), true);
      await s.favorite(s.current!);
      expect(s.liked(s.current!), false);
    },
  );

  testWidgets('Seeking before playback, feedback and playlist actions', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final server = Server();
    final audio = TestAudio();
    await tester.pumpWidget(
      MaterialApp(
        theme: museTheme(),
        home: Library(api: server, logout: () {}, player: audio),
      ),
    );
    await tester.pumpAndSettle();
    Future<void> tap(Finder f) async {
      await tester.ensureVisible(f.first);
      await tester.pump();
      await tester.tap(f.first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 450));
    }

    await tap(find.bySemanticsLabel('Seek'));
    expect(audio.url, isNull);
    await tap(find.byTooltip('Play'));
    expect(audio.position.inSeconds, closeTo(103, 1));
    await tap(find.byTooltip('Add to Favorites'));
    expect(find.byTooltip('Remove from Favorites'), findsWidgets);
    expect(
      server.actions.any((a) => a['id'] == 1 && a['action'] == 'like'),
      true,
    );
    await tap(find.byTooltip('More'));
    await tap(find.text('Add to playlist'));
    await tap(find.text('В ноль').last);
    expect(server.actions.last, {'id': 1, 'pid': 2});
  });

  testWidgets('An empty library can still open Flow and Search', (
    tester,
  ) async {
    final server = Server()..data.clear();
    await tester.pumpWidget(
      MaterialApp(
        theme: museTheme(),
        home: Library(api: server, logout: () {}, player: TestAudio()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Nothing playing yet'), findsOneWidget);
    await tester.tap(find.text('Start Explore'));
    await tester.pumpAndSettle();
    expect(find.textContaining('No playable tracks'), findsOneWidget);
    await tester.tap(find.text('SEARCH'));
    await tester.pumpAndSettle();
    expect(find.byType(TextField), findsOneWidget);
  });

  for (final size in [
    const Size(320, 568),
    const Size(390, 844),
    const Size(430, 932),
  ]) {
    testWidgets('Mobile navigation and catalog on $size', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final server = Server();
      final audio = TestAudio();
      await tester.pumpWidget(
        MaterialApp(
          theme: museTheme(),
          home: Library(api: server, logout: () {}, player: audio),
        ),
      );
      await tester.pumpAndSettle();
      Future<void> tap(Finder f) async {
        await tester.ensureVisible(f.first);
        await tester.pump();
        await tester.tap(f.first);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 450));
      }

      expect(find.text('Faidherbe Square'), findsWidgets);
      expect(find.text('QUEUE · 7'), findsOneWidget);
      expect(find.text('FROM: EXPLORE'), findsOneWidget);
      await tap(find.text('Do Your Worst'));
      expect(audio.url, endsWith('/api/play/2'));
      await tap(find.text('LIBRARY'));
      await tap(find.text('В ноль'));
      expect(server.requests.last, contains('list=2'));
      await tap(find.byTooltip('Back to Library'));
      await tap(find.text('Albums'));
      await tap(find.text('Immunity'));
      expect(server.requests.last, contains('album=Immunity'));
      await tap(find.byTooltip('Back to Library'));
      await tap(find.text('Artists'));
      await tap(find.text('Tracks'));
      await tap(find.byTooltip('Liked only'));
      expect(server.requests.last, contains('kind=liked'));
      await tap(find.text('SEARCH'));
      await tester.enterText(find.byType(TextField), 'Tycho');
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pump(const Duration(milliseconds: 300));
      expect(server.requests.last, contains('q=Tycho'));
      await tap(find.text('FLOW'));
      await tap(find.text('MODE'));
      await tap(find.text('Discover'));
      expect(audio.url, endsWith('/api/play/7'));
      expect(tester.takeException(), isNull);
    });
  }
}
