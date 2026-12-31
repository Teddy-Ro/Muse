import 'dart:async';
import 'dart:convert';
import 'dart:io';

typedef Json = Map<String, dynamic>;

int? _asInt(Object? value) {
  if (value == null) return null;
  if (value is num) return value.toInt();
  return int.tryParse(value.toString());
}

double? _asDouble(Object? value) {
  if (value == null) return null;
  if (value is num) return value.toDouble();
  return double.tryParse(value.toString());
}

Json? _asJson(Object? value) =>
    value is Map ? Map<String, dynamic>.from(value) : null;

class MuseError implements Exception {
  final String message;
  final int? status;
  const MuseError(this.message, [this.status]);
  @override
  String toString() => message;
}

class Track {
  final int id;
  final String title, artist;
  final bool liked, disliked, cover, playable;
  final String storage;
  final Duration duration;
  final String album, genre;
  final int? year;
  final int? version;
  final double? energy, valence;
  final Json? why;
  final Json? features;

  Track(Json row)
    : id = (row['id'] as num).toInt(),
      title = row['title']?.toString() ?? '',
      artist = row['artist']?.toString() ?? '',
      liked = row['liked'] == 1 || row['liked'] == true,
      disliked = row['disliked'] == 1 || row['disliked'] == true,
      storage = row['storage']?.toString() ?? 'none',
      playable = row['playable'] is bool
          ? row['playable'] as bool
          : available(row),
      duration = Duration(
        seconds:
            double.tryParse(
              row['meta']?['duration']?.toString() ?? '',
            )?.round() ??
            0,
      ),
      album = row['meta']?['album']?.toString() ?? '',
      genre = row['meta']?['genre']?.toString() ?? '',
      year = _asInt(row['meta']?['year']),
      version = _asInt(row['meta']?['v']),
      energy = _asDouble(row['meta']?['energy']),
      valence = _asDouble(row['meta']?['valence']),
      why = _asJson(row['why']),
      features = _asJson(row['why']?['features']),
      cover = row['cover'] != null;

  static bool available(Json row) => const {
    'file',
    'cloud',
    'cache',
    'gdrive',
    'streaming',
  }.contains(row['storage']);

  static List<Track> fromRows(Json result) =>
      ((result['rows'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .where(available)
          .map(Track.new)
          .toList();

  static List<Track> fromAllRows(Json result) =>
      ((result['rows'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .map(Track.new)
          .toList();
}

class SearchHit {
  final String artist, title, album, source, token;
  final int duration;
  final String? coverUrl;
  final int? inLibrary;
  final bool liked;

  const SearchHit({
    required this.artist,
    required this.title,
    required this.album,
    required this.source,
    required this.token,
    required this.duration,
    this.coverUrl,
    this.inLibrary,
    this.liked = false,
  });

  factory SearchHit.fromJson(Json row) {
    final rawCover = (row['cover_url'] ?? row['coverUrl'])?.toString().trim();
    return SearchHit(
      artist: row['artist']?.toString() ?? '',
      title: row['title']?.toString() ?? '',
      album: row['album']?.toString() ?? '',
      source: row['source']?.toString() ?? '',
      token: row['token']?.toString() ?? '',
      duration: _asInt(row['duration']) ?? 0,
      coverUrl: (rawCover != null && rawCover.isNotEmpty) ? rawCover : null,
      inLibrary: _asInt(row['inLibrary']),
      liked: row['liked'] == true || row['liked'] == 1,
    );
  }

  SearchHit copyWith({int? inLibrary, bool? liked}) => SearchHit(
    artist: artist,
    title: title,
    album: album,
    source: source,
    token: token,
    duration: duration,
    coverUrl: coverUrl,
    inLibrary: inLibrary ?? this.inLibrary,
    liked: liked ?? this.liked,
  );
}

class MuseApi {
  final Uri base;
  final _client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
  final void Function(String?)? onSessionChanged;
  String? _session;
  MuseApi(String address, {String? initialSession, this.onSessionChanged})
    : base = parseServer(address),
      _session =
          (initialSession != null && initialSession.trim().isNotEmpty)
          ? initialSession.trim()
          : null;

  String? get sessionCookie => _session;

  static Uri parseServer(String address) {
    final uri = Uri.tryParse(address.trim());
    if (uri == null ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty ||
        uri.hasQuery ||
        uri.hasFragment ||
        (uri.path.isNotEmpty && uri.path != '/') ||
        !(uri.scheme == 'https' ||
            (uri.scheme == 'http' &&
                const {'localhost', '127.0.0.1'}.contains(uri.host)))) {
      throw const MuseError('Enter an HTTPS server address without a path.');
    }
    return uri;
  }

  Map<String, String> get headers => {'Cookie': ?_session};

  Uri url(String path) => base.resolve('/api/$path');

  Uri playUrl(Track track) => track.version != null
      ? base.resolve('/api/play/${track.id}?v=${track.version}')
      : url('play/${track.id}');

  Uri previewUrl(String token) => base.resolve(
    '/api/sources/preview?${Uri(queryParameters: {'token': token}).query}',
  );

  Future<Json> request(String path, [Json? body]) async {
    try {
      return await _send(path, body).timeout(const Duration(seconds: 30));
    } on TimeoutException {
      throw const MuseError('The server took too long to respond. Try again.');
    } on IOException {
      throw const MuseError(
        'Check the server address, certificate, and network connection.',
      );
    } on FormatException {
      throw const MuseError('The server returned an unexpected response.');
    }
  }

  Future<Json> _send(String path, Json? body) async {
    final req = await _client.openUrl(body == null ? 'GET' : 'POST', url(path));
    req.followRedirects = false;
    headers.forEach(req.headers.set);
    if (body != null) {
      req.headers.set('X-Wave', '1');
      req.headers.contentType = ContentType.json;
      req.add(utf8.encode(jsonEncode(body)));
    }
    final res = await req.close();
    final data = await utf8.decoder.bind(res).join();
    if (res.statusCode != 200) {
      String? serverError;
      if (data.isNotEmpty) {
        try {
          final parsed = jsonDecode(data);
          if (parsed is Map && parsed['error'] is String) {
            serverError = parsed['error'] as String;
          }
        } catch (_) {}
      }
      throw MuseError(
        res.statusCode == 401
            ? (path == 'login' ? 'Incorrect password.' : 'Sign in again.')
            : serverError ?? 'Server error (${res.statusCode}).',
        res.statusCode,
      );
    }
    for (final cookie in res.cookies) {
      if (cookie.name == 'session') {
        final next = cookie.value.isEmpty ? null : 'session=${cookie.value}';
        if (next != _session) {
          _session = next;
          onSessionChanged?.call(_session);
        }
      }
    }
    return jsonDecode(data) as Json;
  }

  Future<void> login(String password) async {
    await request('login', {'password': password});
    if (_session == null) {
      throw const MuseError('Server did not return a session.');
    }
  }

  Future<void> logout() async {
    try {
      await request('logout', {});
    } catch (_) {
      // Ignore network/auth failure on sign-out.
    } finally {
      _session = null;
      onSessionChanged?.call(null);
    }
  }

  Future<List<Track>> flow(Json config) async =>
      Track.fromRows(await wave(config, onDemand: false));

  Future<Json> prepare(int id, {List<int> protect = const []}) =>
      request('prepare/$id', {'protect': protect});

  Future<Json> prefetch(int currentId, List<int> nextIds) =>
      request('prefetch', {'current': currentId, 'queue': nextIds});

  Future<Json> wave(
    Json config, {
    bool audio = true,
    bool onDemand = true,
    List<int> exclude = const [],
    List<int> tail = const [],
    List<List<num>> context = const [],
    List<double>? presetVector,
  }) => request('wave', {
    'cfg': config,
    'audio': audio,
    'onDemand': onDemand,
    if (exclude.isNotEmpty) 'exclude': exclude,
    if (tail.isNotEmpty) 'tail': tail,
    if (context.isNotEmpty) 'context': context,
    'presetVector': ?presetVector,
  });

  Future<Json> rebalance(
    Json config, {
    required List<int> queue,
    required List<List<num>> context,
    int offset = 0,
    bool audio = true,
    bool onDemand = true,
    List<int> exclude = const [],
    List<int> tail = const [],
    List<double>? presetVector,
  }) => request('wave/rebalance', {
    'cfg': config,
    'queue': queue,
    'context': context,
    'offset': offset,
    'audio': audio,
    'onDemand': onDemand,
    if (exclude.isNotEmpty) 'exclude': exclude,
    if (tail.isNotEmpty) 'tail': tail,
    'presetVector': ?presetVector,
  });

  Future<List<Json>> vibes() async =>
      (((await request('vibes'))['vibes'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();

  Future<List<Json>> rebuildVibes() async =>
      (((await request('vibes/rebuild', {}))['vibes'] as List?) ?? const [])
          .whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList();

  Future<Json> renameVibe(int id, String name) =>
      request('vibes/$id', {'name': name});

  Future<Json> clapPresets() => request('presets/clap');

  Future<Json> encodePrompt(String text) =>
      request('presets/encode', {'text': text});

  Future<Json> enrichStatus() => request('enrich/status');

  Future<Json> runEnrich({int limit = 20}) =>
      request('enrich/run', {'limit': limit});

  Future<Json> gdriveStatus() => request('gdrive/status');

  Future<Json> syncGdrive() => request('gdrive/sync', {});

  Future<Json> prefetchGdrive({int limit = 10}) =>
      request('gdrive/prefetch', {'limit': limit});

  Future<List<SearchHit>> searchSources(
    String query, {
    String source = 'all',
    bool dedup = true,
  }) async =>
      (((await request('sources/search', {
                    'query': query,
                    'source': source,
                    if (!dedup) 'dedup': false,
                  }))['rows']
                  as List?) ??
              const [])
          .whereType<Map>()
          .map((e) => SearchHit.fromJson(Map<String, dynamic>.from(e)))
          .toList();

  Future<Json> playSearchHit(String token) =>
      request('sources/play', {'token': token});

  Future<Json> likeSearchHit(String token, {bool unlike = false}) =>
      request('sources/like', {'token': token, 'unlike': unlike});

  Future<Json> addSearchHit(String token) =>
      request('sources/add', {'token': token});

  Future<Json> replaceVersion(int id, String token) =>
      request('sources/replace', {'id': id, 'token': token});

  Future<Json> updateSettings(Json payload) => request('settings', payload);

  Future<Json> browse(
    String endpoint, {
    String query = '',
    bool liked = false,
    int offset = 0,
    Map<String, String> filters = const {},
  }) {
    final params = {
      'offset': '$offset',
      if (query.isNotEmpty) 'q': query,
      if (endpoint == 'tracks')
        'kind': liked ? 'liked' : 'audio'
      else if (liked)
        'liked': '1',
      ...filters,
    };
    return request('$endpoint?${Uri(queryParameters: params).query}');
  }

  Future<Track> event(
    Track track,
    String action, {
    String? source,
    double? fraction,
    int? seeks,
  }) async => Track(
    (await request('event', {
      'id': track.id,
      'action': action,
      if (source != null) 'source': {'type': 'mobile', 'name': source},
      if (track.features != null) 'features': track.features,
      'fraction': ?fraction,
      'seeks': ?seeks,
    }))['track'],
  );

  void close() => _client.close(force: true);
}
