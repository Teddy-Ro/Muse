import 'package:material_ui/material_ui.dart';
import 'package:just_audio/just_audio.dart';
import 'api.dart';
import 'catalog.dart';
import 'player.dart';
import 'session.dart';
import 'settings_screen.dart';
import 'visuals.dart';

enum PageTab {
  flow('Flow', 'audio-lines'),
  library('Library', 'library'),
  search('Search', 'search'),
  history('History', 'history'),
  queue('Queue', 'list-music');

  final String label, icon;
  const PageTab(this.label, this.icon);
}

const _navTabs = [
  PageTab.flow,
  PageTab.library,
  PageTab.search,
];

class Library extends StatefulWidget {
  final MuseApi api;
  final VoidCallback logout;
  final AudioPlayer? player;
  const Library({
    super.key,
    required this.api,
    required this.logout,
    this.player,
  });
  @override
  State<Library> createState() => _LibraryState();
}

class _LibraryState extends State<Library> {
  late final Session session;
  PageTab page = PageTab.flow;
  final queueScroll = ScrollController();
  bool _initialLocated = false;

  @override
  void initState() {
    super.initState();
    session = Session(
      widget.api,
      widget.player ?? createMuseAudioPlayer(),
      notify,
    );
    session.initialize().then((_) {
      if (mounted && !_initialLocated) {
        _initialLocated = true;
        WidgetsBinding.instance.addPostFrameCallback((_) => locate());
      }
    });
  }

  @override
  void dispose() {
    queueScroll.dispose();
    session.dispose();
    super.dispose();
  }

  void notify(Object e) {
    if (!mounted) return;
    if (e is MuseError && e.status == 401) {
      Navigator.of(context).popUntil((route) => route.isFirst);
      widget.logout();
    }
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            e is MuseError
                ? e.message
                : e is String
                ? e
                : 'Could not play this track. Check your connection.',
          ),
        ),
      );
  }

  void go(PageTab target) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() => page = target);
    if (target == PageTab.queue || target == PageTab.flow) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        locate();
      });
    }
  }

  void listen() => go(PageTab.flow);
  void flow() => go(PageTab.flow);
  void openNowPlaying() {
    if (session.current == null) return;
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (_) => NowPlayingSheet(
          session: session,
          openQueue: () => go(PageTab.queue),
          more: () {
            if (session.current != null) more(session.current!);
          },
          onArtistTap: (artist) {
            session.startFromArtist(artist);
            go(PageTab.flow);
          },
        ),
      ),
    );
  }

  void locate() {
    if (!queueScroll.hasClients) return;
    final s = session;
    double offset = 0;
    for (int i = 0; i < s.index; i++) {
      offset += s.compact ? 54 : 64;
      if (i == 0 || s.queue[i - 1].from != s.queue[i].from) offset += 42;
    }
    queueScroll.jumpTo(
      offset.clamp(0.0, queueScroll.position.maxScrollExtent),
    );
  }

  Future<T?> sheet<T>(String title, List<Widget> children) =>
      showModalBottomSheet<T>(
        context: context,
        useSafeArea: true,
        showDragHandle: true,
        isScrollControlled: true,
        builder: (ctx) => SafeArea(
          child: Padding(
            padding: EdgeInsets.fromLTRB(
              16,
              0,
              16,
              16 + MediaQuery.viewInsetsOf(ctx).bottom,
            ),
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(12, 0, 8, 12),
                    child: Text(
                      title,
                      style: type(21, weight: FontWeight.w700),
                    ),
                  ),
                  ...children,
                ],
              ),
            ),
          ),
        ),
      );

  Widget option(
    String icon,
    String text,
    VoidCallback onTap, {
    bool selected = false,
    String? subtitle,
  }) => ListTile(
    leading: glyph(icon),
    title: Text(text, style: type(16, weight: FontWeight.w600)),
    subtitle: subtitle == null
        ? null
        : Text(subtitle, style: type(13, color: muted)),
    trailing: selected ? glyph('check', 18, accent) : null,
    onTap: () {
      Navigator.pop(context);
      onTap();
    },
  );

  Future<void> createList([Track? track]) async {
    var text = '';
    final name = await sheet<String>('New playlist', [
      TextField(
        autofocus: true,
        maxLength: 100,
        onChanged: (value) => text = value.trim(),
        onSubmitted: (_) {
          if (text.isNotEmpty) Navigator.pop(context, text);
        },
        decoration: const InputDecoration(hintText: 'Playlist name'),
      ),
      FilledButton(
        onPressed: () {
          if (text.isNotEmpty) Navigator.pop(context, text);
        },
        child: const Text('Create playlist'),
      ),
    ]);
    if (name == null || !mounted) return;
    await saveList(name: name, track: track);
  }

  Future<void> saveList({String? name, int? pid, Track? track}) async {
    try {
      await session.saveList(name: name, pid: pid, track: track);
      notify(track == null ? 'Playlist saved' : 'Added to playlist');
    } catch (e) {
      notify(e);
    }
  }

  Future<void> renameVibeSheet(Json vibe) async {
    final id = (vibe['id'] as num?)?.toInt();
    if (id == null) return;
    var text = vibe['name']?.toString() ?? '';
    final ctrl = TextEditingController(text: text);
    final name = await sheet<String>('Rename vibe', [
      TextField(
        controller: ctrl,
        autofocus: true,
        maxLength: 80,
        onChanged: (value) => text = value.trim(),
        onSubmitted: (_) {
          if (text.isNotEmpty) Navigator.pop(context, text);
        },
        decoration: const InputDecoration(hintText: 'Vibe name'),
      ),
      FilledButton(
        onPressed: () {
          if (text.isNotEmpty) Navigator.pop(context, text);
        },
        child: const Text('Save'),
      ),
    ]);
    ctrl.dispose();
    if (name == null || !mounted) return;
    await session.renameVibe(id, name);
  }

  void add(Track t) => sheet<void>('Add to playlist', [
    option('plus', 'New playlist', () => createList(t)),
    for (final l in session.lists)
      option('list-music', l['name'], () => saveList(pid: l['id'], track: t)),
  ]);

  Future<void> _confirmBlockArtist(String artist) async {
    final confirmed = await sheet<bool>('Block artist', [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 16),
        child: Text(
          'Hide "$artist" from future recommendations and flows?',
          style: type(14, color: muted),
        ),
      ),
      Row(
        spacing: 10,
        children: [
          Expanded(
            child: OutlinedButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
          ),
          Expanded(
            child: FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: accent,
                foregroundColor: Colors.white,
              ),
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Block'),
            ),
          ),
        ],
      ),
    ]);
    if (confirmed != true || !mounted) return;
    await session.blockArtist(artist);
    notify('Blocked $artist');
  }

  void _showTrackInfoSheet(Track t) {
    final storageLabel = switch (session.availabilityOf(t)) {
      'device' => 'On device',
      'server' => 'On server (${t.storage})',
      'loading' => 'Downloading…',
      'failed' => 'Download failed',
      _ => 'Not downloaded',
    };
    final features = t.features;
    sheet<void>('Track info', [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(t.title, style: type(18, weight: FontWeight.w700)),
            const SizedBox(height: 2),
            Text(t.artist, style: type(14, color: muted)),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (t.album.isNotEmpty) _infoTag('Album', t.album),
                if (t.year != null) _infoTag('Year', '${t.year}'),
                if (t.genre.isNotEmpty) _infoTag('Genre', t.genre),
                _infoTag('Storage', storageLabel),
                if (t.energy != null)
                  _infoTag('Energy', '${(t.energy! * 100).round()}%'),
                if (t.valence != null)
                  _infoTag('Valence', '${(t.valence! * 100).round()}%'),
              ],
            ),
            if (features != null && features.isNotEmpty) ...[
              const SizedBox(height: 18),
              Text(
                'WHY RECOMMENDED',
                style: type(12, color: muted, spacing: 1.2),
              ),
              const SizedBox(height: 10),
              for (final entry in features.entries)
                if (entry.value is num) ...[
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(entry.key, style: type(13, weight: FontWeight.w600)),
                      Text(
                        '${((entry.value as num).toDouble().clamp(0.0, 1.0) * 100).round()}%',
                        style: type(12, color: muted),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: LinearProgressIndicator(
                      minHeight: 5,
                      color: accent,
                      backgroundColor: hairline,
                      value: (entry.value as num).toDouble().clamp(0.0, 1.0),
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
            ],
            const SizedBox(height: 8),
          ],
        ),
      ),
    ]);
  }

  Widget _infoTag(String label, String value) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
    decoration: BoxDecoration(
      color: const Color(0xff1c1c20),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: hairline),
    ),
    child: Text('$label: $value', style: type(12, color: ink)),
  );

  Widget _iconOption(
    IconData icon,
    String text,
    VoidCallback onTap, {
    Color? color,
    String? subtitle,
  }) => ListTile(
    leading: Icon(icon, color: color ?? ink, size: 22),
    title: Text(text, style: type(15, color: color ?? ink, weight: FontWeight.w600)),
    subtitle: subtitle == null
        ? null
        : Text(subtitle, style: type(12, color: muted)),
    onTap: () {
      Navigator.pop(context);
      onTap();
    },
  );

  void more(Track t, {int? queueIndex}) => sheet<void>(t.title, [
    if (session.current != null && t.id != session.current!.id)
      option('list-music', 'Play next', () {
        session.playNext(t);
        notify('Playing next');
      }),
    option('plus', 'Add to playlist', () => add(t)),
    option('radio', 'Start Flow from track', () async {
      await session.startFromTrack(t);
      if (mounted && session.current != null) listen();
    }),
    option('audio-lines', 'Start Flow from artist', () async {
      await session.startFromArtist(t.artist);
      if (mounted && session.current != null) listen();
    }),
    if (t.album.isNotEmpty)
      option('library', 'Start Flow from album', () async {
        await session.startFromAlbum(t.artist, t.album);
        if (mounted && session.current != null) listen();
      }),
    const Divider(color: hairline, height: 8),
    option(
      'heart',
      session.liked(t) ? 'Remove from Favorites' : 'Add to Favorites',
      () => session.favorite(t),
    ),
    _iconOption(
      session.disliked(t)
          ? Icons.restore_rounded
          : Icons.heart_broken_outlined,
      session.disliked(t) ? 'Restore track' : 'Dislike',
      () => session.toggleDislike(t),
    ),
    _iconOption(
      Icons.download_for_offline_outlined,
      session.availabilityOf(t) == 'device'
          ? 'Audio on device'
          : 'Download / Prepare audio',
      () => session.downloadTrack(t),
    ),
    _iconOption(
      Icons.swap_horiz_rounded,
      'Replace audio version',
      () => showReplaceVersionSheet(context, session, t),
    ),
    _iconOption(Icons.auto_awesome_outlined, 'Find similar tracks', () async {
      final count = await session.discoverSimilar(t);
      notify(
        count > 0
            ? 'Found $count similar tracks'
            : 'No new similar tracks found',
      );
    }),
    const Divider(color: hairline, height: 8),
    _iconOption(Icons.check_circle_outline_rounded, 'Mark as known', () async {
      await session.markKnown(t);
      notify('Marked as known');
    }),
    _iconOption(Icons.flag_outlined, 'Report AI', () async {
      await session.reportAi(t);
      notify('Reported as AI');
    }),
    _iconOption(
      Icons.block_rounded,
      'Block artist',
      () => _confirmBlockArtist(t.artist),
      color: accent,
    ),
    _iconOption(
      Icons.info_outline_rounded,
      'Track info / Why recommended',
      () => _showTrackInfoSheet(t),
    ),
    if (queueIndex != null &&
        queueIndex != session.index &&
        queueIndex < session.queue.length)
      _iconOption(
        Icons.remove_circle_outline_rounded,
        'Remove from queue',
        () {
          if (queueIndex < session.queue.length &&
              queueIndex != session.index) {
            session.queue.removeAt(queueIndex);
            if (queueIndex < session.index) session.index--;
            setState(() {});
            notify('Removed from queue');
          }
        },
        color: accent,
      ),
  ]);

  void openSettings() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) =>
            SettingsScreen(session: session, logout: widget.logout),
      ),
    );
  }

  void openMoodsAndVibesSheet() {
    final promptCtrl = TextEditingController();
    showModalBottomSheet<void>(
      context: context,
      useSafeArea: true,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (ctx) => ListenableBuilder(
        listenable: session,
        builder: (ctx, _) {
          Future<void> submitPrompt() async {
            final text = promptCtrl.text.trim();
            if (text.isEmpty) return;
            promptCtrl.clear();
            Navigator.pop(ctx);
            await session.startPrompt(text);
            if (mounted && session.current != null) listen();
          }

          return SafeArea(
            child: Padding(
              padding: EdgeInsets.fromLTRB(
                18,
                0,
                18,
                18 + MediaQuery.viewInsetsOf(ctx).bottom,
              ),
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text(
                        'Moods & Vibes',
                        style: type(21, weight: FontWeight.w700),
                      ),
                    ),
                    // My Vibes
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: line(
                            'MY VIBES',
                            type(12, color: muted, spacing: 1.3),
                          ),
                        ),
                        TextButton.icon(
                          style: TextButton.styleFrom(
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            padding: const EdgeInsets.symmetric(horizontal: 8),
                          ),
                          onPressed: () => session.rebuildVibes(),
                          icon: const Icon(
                            Icons.refresh_rounded,
                            size: 16,
                            color: muted,
                          ),
                          label: Text('Rebuild', style: type(13, color: muted)),
                        ),
                      ],
                    ),
                    if (session.vibes.isEmpty)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 16),
                        child: Text(
                          'Vibes will appear once your library is analyzed.',
                          style: type(13, color: muted),
                        ),
                      )
                    else
                      SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        padding: const EdgeInsets.only(bottom: 16),
                        child: Row(
                          spacing: 8,
                          children: [
                            for (final v in session.vibes)
                              Builder(
                                builder: (_) {
                                  final id = (v['id'] as num?)?.toInt();
                                  final name = v['name']?.toString() ?? 'Vibe';
                                  final count = (v['count'] as num?)?.toInt();
                                  final selected =
                                      session.config['source'] == 'vibe' &&
                                      session.config['seed']?.toString() ==
                                          id?.toString();
                                  return GestureDetector(
                                    onLongPress: () => renameVibeSheet(v),
                                    child: InkWell(
                                      borderRadius: BorderRadius.circular(20),
                                      onTap: id == null
                                          ? null
                                          : () async {
                                              Navigator.pop(ctx);
                                              await session.startVibe(id);
                                              if (mounted &&
                                                  session.current != null) {
                                                listen();
                                              }
                                            },
                                      child: Container(
                                        padding: const EdgeInsets.symmetric(
                                          horizontal: 14,
                                          vertical: 9,
                                        ),
                                        decoration: BoxDecoration(
                                          color: selected
                                              ? const Color(0x33e63946)
                                              : const Color(0xff1d1d21),
                                          borderRadius: BorderRadius.circular(
                                            20,
                                          ),
                                          border: Border.all(
                                            color: selected ? accent : hairline,
                                          ),
                                        ),
                                        child: Row(
                                          mainAxisSize: MainAxisSize.min,
                                          spacing: 6,
                                          children: [
                                            Text(
                                              name,
                                              style: type(
                                                13,
                                                color: ink,
                                                weight: FontWeight.w600,
                                              ),
                                            ),
                                            if (count != null && count > 0)
                                              Text(
                                                '$count',
                                                style: type(11, color: muted),
                                              ),
                                          ],
                                        ),
                                      ),
                                    ),
                                  );
                                },
                              ),
                          ],
                        ),
                      ),

                    // CLAP Mood Presets
                    if (session.clapPresets.isNotEmpty) ...[
                      Text('MOODS', style: type(12, color: muted, spacing: 1.3)),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final p in session.clapPresets)
                            Builder(
                              builder: (_) {
                                final id = p['id']?.toString() ?? '';
                                final name = p['name']?.toString() ?? id;
                                final selected =
                                    session.config['source'] == 'preset' &&
                                    session.config['seed']?.toString() == id;
                                return InkWell(
                                  borderRadius: BorderRadius.circular(20),
                                  onTap: id.isEmpty
                                      ? null
                                      : () async {
                                          Navigator.pop(ctx);
                                          await session.startPreset(id);
                                          if (mounted &&
                                              session.current != null) {
                                            listen();
                                          }
                                        },
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 13,
                                      vertical: 8,
                                    ),
                                    decoration: BoxDecoration(
                                      color: selected
                                          ? const Color(0x33e63946)
                                          : const Color(0xff1d1d21),
                                      borderRadius: BorderRadius.circular(20),
                                      border: Border.all(
                                        color: selected ? accent : hairline,
                                      ),
                                    ),
                                    child: Text(
                                      name,
                                      style: type(
                                        13,
                                        color: ink,
                                        weight: FontWeight.w600,
                                      ),
                                    ),
                                  ),
                                );
                              },
                            ),
                        ],
                      ),
                      const SizedBox(height: 16),
                    ],

                    // Custom mood prompt when LOCAL_VIBE_URL is configured
                    if (session.localVibeUrl) ...[
                      Text(
                        'CUSTOM MOOD',
                        style: type(12, color: muted, spacing: 1.3),
                      ),
                      const SizedBox(height: 8),
                      Row(
                        spacing: 8,
                        children: [
                          Expanded(
                            child: TextField(
                              controller: promptCtrl,
                              style: type(14),
                              textInputAction: TextInputAction.send,
                              onSubmitted: (_) => submitPrompt(),
                              decoration: InputDecoration(
                                hintText: 'Describe a mood…',
                                hintStyle: type(13, color: muted),
                                isDense: true,
                                contentPadding: const EdgeInsets.symmetric(
                                  horizontal: 14,
                                  vertical: 12,
                                ),
                              ),
                            ),
                          ),
                          IconButton.filled(
                            tooltip: 'Start mood',
                            style: IconButton.styleFrom(
                              backgroundColor: accent,
                              foregroundColor: Colors.white,
                            ),
                            onPressed: submitPrompt,
                            icon: const Icon(
                              Icons.auto_awesome_rounded,
                              size: 19,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                    ],
                  ],
                ),
              ),
            ),
          );
        },
      ),
    ).whenComplete(promptCtrl.dispose);
  }

  void chooseSource(String type, [String seed = '']) {
    session.setSource(type, seed);
    session.startFlow();
    if (page != PageTab.flow) flow();
  }

  void selectSource() => sheet<void>('Seed source', [
    ListTile(
      leading: const Icon(Icons.auto_awesome_rounded, color: accent),
      title: Text('Moods & Vibes', style: type(16, weight: FontWeight.w600)),
      subtitle: Text(
        'Personal vibes, mood presets & prompts',
        style: type(13, color: muted),
      ),
      trailing:
          (session.config['source'] == 'vibe' ||
              session.config['source'] == 'preset')
          ? glyph('check', 18, accent)
          : glyph('chevron-right', 16, muted),
      onTap: () {
        Navigator.pop(context);
        openMoodsAndVibesSheet();
      },
    ),
    const Divider(color: hairline, height: 8),
    for (final (id, label, icon) in [
      ('all', 'Entire library', 'library'),
      ('liked', 'Favorites', 'heart'),
      ('recent', 'Recent', 'history'),
    ])
      option(
        icon,
        label,
        () => chooseSource(id),
        selected: session.config['source'] == id,
      ),
    for (final l in session.lists)
      option(
        'list-music',
        l['name'],
        () => chooseSource('list', l['id'].toString()),
        selected:
            session.config['source'] == 'list' &&
            session.config['seed'] == l['id'].toString(),
      ),
  ]);

  void selectMode() => sheet<void>('Flow mode', [
    for (final entry in modes.entries)
      option(
        entry.value.$3,
        entry.value.$1,
        () {
          session.setMode(entry.key);
          session.startFlow();
          flow();
        },
        selected: session.mode == entry.key,
        subtitle: entry.value.$2,
      ),
  ]);

  Widget tune() {
    final hasLiveVibe = session.liveVibe?['active'] == true;
    final hasMoodSource =
        session.config['source'] == 'vibe' ||
        session.config['source'] == 'preset';
    return ListView(
      padding: EdgeInsets.zero,
      children: [
        heading('Tune Flow', action('settings', 'Settings', openSettings)),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (hasLiveVibe) ...[
                Align(
                  alignment: Alignment.centerLeft,
                  child: LiveVibeChip(session),
                ),
                const SizedBox(height: 14),
              ],
              const SizedBox(height: 6),
              Text('FLOW MODE', style: type(13, color: muted, spacing: 1.3)),
              const SizedBox(height: 12),
              for (final entry in modes.entries) ...[
                const Divider(height: 1, color: hairline),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: glyph(entry.value.$3, 23),
                  title: Text(
                    entry.value.$1,
                    style: type(16, weight: FontWeight.w700),
                  ),
                  subtitle: Text(entry.value.$2, style: type(13, color: muted)),
                  trailing: session.mode == entry.key
                      ? glyph('check', 17, accent)
                      : null,
                  onTap: () => session.setMode(entry.key),
                ),
              ],
              const SizedBox(height: 22),
              Text('SEED SOURCE', style: type(13, color: muted, spacing: 1.3)),
              const SizedBox(height: 12),
              const Divider(height: 1, color: hairline),
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: glyph('radio'),
                title: Text(
                  session.sourceName,
                  style: type(16, weight: FontWeight.w700),
                ),
                subtitle: Text(
                  'Choose a playlist or the entire library',
                  style: type(13, color: muted),
                ),
                trailing: glyph('chevron-right', 16, muted),
                onTap: selectSource,
              ),
              const SizedBox(height: 10),
              // Sleek Moods & Vibes pill button opening dedicated sheet
              InkWell(
                borderRadius: BorderRadius.circular(14),
                onTap: openMoodsAndVibesSheet,
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 12,
                  ),
                  decoration: BoxDecoration(
                    color: hasMoodSource ? const Color(0x28e63946) : panel,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: hasMoodSource ? accent : hairline,
                    ),
                  ),
                  child: Row(
                    children: [
                      const Icon(
                        Icons.auto_awesome_rounded,
                        size: 19,
                        color: accent,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Moods & Vibes',
                              style: type(15, weight: FontWeight.w700),
                            ),
                            Text(
                              'Personal vibes, mood presets & prompts',
                              style: type(12, color: muted),
                            ),
                          ],
                        ),
                      ),
                      glyph('chevron-right', 16, muted),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  minimumSize: const Size.fromHeight(46),
                ),
                icon: const Icon(Icons.play_arrow_rounded),
                label: Text('Start ${session.modeName}'),
                onPressed: session.preparing
                    ? null
                    : () async {
                        if (await session.startFlow() && mounted) listen();
                      },
              ),
              const SizedBox(height: 24),
            ],
          ),
        ),
      ],
    );
  }

  Widget queue() => Column(
    children: [
      heading('Queue', action('chevron-down', 'Back to Listen', listen)),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: SizedBox(
          width: double.infinity,
          child: Wrap(
            children: [
              TextButton.icon(
                icon: glyph('shuffle', 17, muted),
                label: Text('Shuffle', style: type(14, color: muted)),
                onPressed: session.queue.length - session.index > 2
                    ? session.shuffle
                    : null,
              ),
              TextButton.icon(
                icon: glyph('audio-lines', 17, muted),
                label: Text('To current', style: type(14, color: muted)),
                onPressed: locate,
              ),
            ],
          ),
        ),
      ),
      const Divider(indent: 20, endIndent: 20, color: hairline, height: 1),
      Expanded(
        child: ListView.builder(
          padding: EdgeInsets.zero,
          controller: queueScroll,
          itemCount: session.queue.length,
          itemBuilder: (_, i) {
            final e = session.queue[i];
            return Column(
              children: [
                if (i == 0 || e.from != session.queue[i - 1].from)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 20),
                    child: divider(e.from),
                  ),
                TrackRow(
                  session: session,
                  track: e.track,
                  play: () => session.jump(i),
                  more: () => more(e.track, queueIndex: i),
                  number: i + 1,
                  active: i == session.index,
                ),
              ],
            );
          },
        ),
      ),
    ],
  );

  Widget libraryWithHistoryBar() => Column(
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(20, 4, 14, 0),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.end,
          children: [
            InkWell(
              borderRadius: BorderRadius.circular(18),
              onTap: () => go(PageTab.history),
              child: Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 11,
                  vertical: 5,
                ),
                decoration: BoxDecoration(
                  color: panel,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: hairline),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  spacing: 6,
                  children: [
                    glyph('history', 14, muted),
                    Text(
                      'History',
                      style: type(12, color: ink, weight: FontWeight.w600),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
      Expanded(
        child: Catalog(
          session,
          PageTab.library.label,
          key: const ValueKey(PageTab.library),
          listen: listen,
          newList: createList,
          more: more,
        ),
      ),
    ],
  );

  Widget navigation() => Container(
    height: 58,
    decoration: const BoxDecoration(
      color: surface,
      border: Border(top: BorderSide(color: hairline)),
    ),
    child: Row(
      children: [
        for (final tab in _navTabs) Expanded(child: navItem(tab)),
      ],
    ),
  );

  Widget navItem(PageTab tab) {
    final selected =
        page == tab ||
        (page == PageTab.queue && tab == PageTab.flow) ||
        (page == PageTab.history && tab == PageTab.library);
    return Semantics(
      selected: selected,
      button: true,
      child: InkWell(
        onTap: () => go(tab),
        child: Container(
          decoration: BoxDecoration(
            border: Border(
              top: BorderSide(
                color: selected ? accent : Colors.transparent,
                width: 2,
              ),
            ),
          ),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            spacing: 3,
            children: [
              glyph(tab.icon, 19, selected ? accent : muted),
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  tab.label.toUpperCase(),
                  style: type(
                    10,
                    color: selected ? ink : muted,
                    weight: FontWeight.w700,
                    spacing: 0.9,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: session,
    builder: (context, _) {
      if (session.loading) {
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      }
      final body = switch (page) {
        PageTab.flow => FlowDeck(
          session,
          queueScroll: queueScroll,
          openNowPlaying: openNowPlaying,
          openSettings: openSettings,
          selectMode: selectMode,
          selectSource: selectSource,
          locateCurrent: locate,
          more: more,
          onArtistTap: (artist) {
            session.startFromArtist(artist);
          },
        ),
        PageTab.queue => queue(),
        PageTab.library => libraryWithHistoryBar(),
        _ => Catalog(
          session,
          page.label,
          key: ValueKey(page),
          listen: openNowPlaying,
          newList: createList,
          more: more,
        ),
      };
      final keyboard = MediaQuery.viewInsetsOf(context).bottom > 0;
      return PopScope(
        canPop: page != PageTab.queue && page != PageTab.history,
        onPopInvokedWithResult: (popped, _) {
          if (!popped && page == PageTab.queue) listen();
          if (!popped && page == PageTab.history) go(PageTab.library);
        },
        child: Scaffold(
          body: SafeArea(
            top: true,
            bottom: keyboard,
            child: body,
          ),
          bottomNavigationBar: keyboard
              ? null
              : SafeArea(
                  top: false,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (session.current != null && page != PageTab.flow)
                        MiniPlayer(session, openNowPlaying),
                      navigation(),
                    ],
                  ),
                ),
        ),
      );
    },
  );
}
