import 'dart:async';
import 'package:material_ui/material_ui.dart';
import 'api.dart';
import 'session.dart';
import 'visuals.dart';

class SettingsScreen extends StatefulWidget {
  final Session session;
  final VoidCallback logout;

  const SettingsScreen({
    super.key,
    required this.session,
    required this.logout,
  });

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late Json _cfg;
  late TextEditingController _startYearCtrl;
  late TextEditingController _endYearCtrl;
  late TextEditingController _genresCtrl;
  late TextEditingController _noGenresCtrl;
  late TextEditingController _languagesCtrl;
  late TextEditingController _noLanguagesCtrl;
  late int _prefetchDraft;
  bool _saving = false;
  bool _dirtyText = false;

  Session get session => widget.session;

  @override
  void initState() {
    super.initState();
    _syncDraftFromSession();
    _prefetchDraft = session.prefetchCount;
    unawaited(session.checkServerStatus());
    unawaited(session.refreshEnrichAndGdrive());
  }

  void _syncDraftFromSession() {
    _cfg = _cloneConfig(session.config);
    _startYearCtrl = TextEditingController(
      text: (_cfg['start'] ?? 1900).toString(),
    );
    _endYearCtrl = TextEditingController(
      text: (_cfg['end'] ?? DateTime.now().year).toString(),
    );
    _genresCtrl = TextEditingController(text: _cfg['genres']?.toString() ?? '');
    _noGenresCtrl = TextEditingController(
      text: _cfg['noGenres']?.toString() ?? '',
    );
    _languagesCtrl = TextEditingController(
      text: _cfg['languages']?.toString() ?? '',
    );
    _noLanguagesCtrl = TextEditingController(
      text: _cfg['noLanguages']?.toString() ?? '',
    );
    _dirtyText = false;
  }

  void _refreshControllersFromCfg() {
    _startYearCtrl.text = (_cfg['start'] ?? 1900).toString();
    _endYearCtrl.text = (_cfg['end'] ?? DateTime.now().year).toString();
    _genresCtrl.text = _cfg['genres']?.toString() ?? '';
    _noGenresCtrl.text = _cfg['noGenres']?.toString() ?? '';
    _languagesCtrl.text = _cfg['languages']?.toString() ?? '';
    _noLanguagesCtrl.text = _cfg['noLanguages']?.toString() ?? '';
    _dirtyText = false;
  }

  @override
  void dispose() {
    _startYearCtrl.dispose();
    _endYearCtrl.dispose();
    _genresCtrl.dispose();
    _noGenresCtrl.dispose();
    _languagesCtrl.dispose();
    _noLanguagesCtrl.dispose();
    super.dispose();
  }

  Json _cloneConfig(Json raw) {
    final copy = Map<String, dynamic>.from(raw);
    final weights = raw['weights'];
    copy['weights'] = weights is Map
        ? Map<String, dynamic>.from(weights)
        : <String, dynamic>{
            'sound': 0.7,
            'taste': 0.8,
            'lists': 0.6,
            'related': 0.55,
            'session': 0.7,
            'mood': 0.55,
            'social': 0.5,
          };
    return copy;
  }

  double _numVal(String key, double fallback) =>
      (_cfg[key] as num?)?.toDouble() ?? fallback;

  int _intVal(String key, int fallback) =>
      (_cfg[key] as num?)?.round() ?? fallback;

  bool _boolVal(String key, bool fallback) =>
      _cfg[key] is bool ? _cfg[key] as bool : fallback;

  double _weightVal(String key, double fallback) {
    final w = _cfg['weights'];
    if (w is Map && w[key] is num) return (w[key] as num).toDouble();
    final learned = session.learnedWeights[key];
    if (learned is num) return learned.toDouble();
    return fallback;
  }

  void _applyTextFieldsToDraft() {
    final curYear = DateTime.now().year;
    final start = int.tryParse(_startYearCtrl.text.trim());
    final end = int.tryParse(_endYearCtrl.text.trim());
    if (start != null) _cfg['start'] = start.clamp(1900, curYear);
    if (end != null) _cfg['end'] = end.clamp(1900, curYear);
    final sVal = _intVal('start', 1900);
    final eVal = _intVal('end', curYear);
    if (sVal > eVal) _cfg['end'] = sVal;
    _cfg['genres'] = _genresCtrl.text.trim();
    _cfg['noGenres'] = _noGenresCtrl.text.trim();
    _cfg['languages'] = _languagesCtrl.text.trim();
    _cfg['noLanguages'] = _noLanguagesCtrl.text.trim();
  }

  Future<void> _persistConfig({bool showSnack = false}) async {
    _applyTextFieldsToDraft();
    setState(() {
      _saving = true;
      _dirtyText = false;
    });
    try {
      await session.saveConfig(_cloneConfig(_cfg));
      if (!mounted) return;
      setState(() {
        _cfg = _cloneConfig(session.config);
      });
      if (showSnack) {
        _toast('Settings saved');
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _resetDefaults() async {
    final base = session.defaults.isNotEmpty
        ? _cloneConfig(session.defaults)
        : <String, dynamic>{
            'mode': 'mix',
            'source': 'all',
            'seed': '',
            'novelty': 0.55,
            'similarity': 0.8,
            'explore': 0.18,
            'popularity': null,
            'energy': null,
            'valence': null,
            'start': 1900,
            'end': DateTime.now().year,
            'spacing': 6,
            'recent': 0.65,
            'vocals': '',
            'languages': '',
            'genres': '',
            'noLanguages': '',
            'noGenres': '',
            'weights': {
              'sound': 0.7,
              'taste': 0.8,
              'lists': 0.6,
              'related': 0.55,
              'session': 0.7,
              'mood': 0.55,
              'social': 0.5,
            },
            'auto': true,
            'ai': 0.75,
            'familiar': 0.5,
            'knownLists': true,
            'splitVersions': true,
            'cooldown': 3,
            'forgotten': 30,
            'dedup': true,
            'feedback': true,
            'likeBoost': 0.85,
            'skipPenalty': 0.35,
            'dislikePenalty': 0.85,
            'repeatBoost': 0.65,
            'sessionBoost': 0.9,
            'rebalanceOffset': 0,
            'strict': false,
          };
    setState(() {
      _cfg = base;
      _refreshControllersFromCfg();
    });
    await _persistConfig(showSnack: true);
  }

  Future<void> _savePresetDialog() async {
    var name = '';
    final result = await showModalBottomSheet<String>(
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
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(4, 0, 4, 12),
                child: Text(
                  'Save preset',
                  style: type(20, weight: FontWeight.w700),
                ),
              ),
              TextField(
                autofocus: true,
                maxLength: 60,
                onChanged: (v) => name = v.trim(),
                onSubmitted: (_) {
                  if (name.isNotEmpty) Navigator.pop(ctx, name);
                },
                decoration: const InputDecoration(hintText: 'Preset name'),
              ),
              const SizedBox(height: 8),
              FilledButton(
                onPressed: () {
                  if (name.isNotEmpty) Navigator.pop(ctx, name);
                },
                child: const Text('Save preset'),
              ),
            ],
          ),
        ),
      ),
    );
    if (result == null || result.isEmpty || !mounted) return;
    await _persistConfig();
    await session.saveFlowPreset(result);
    if (mounted) _toast('Preset "$result" saved');
  }

  void _toast(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg)));
  }

  Widget _sectionHeader(String title) => Padding(
    padding: const EdgeInsets.fromLTRB(16, 22, 16, 8),
    child: Text(
      title.toUpperCase(),
      style: type(12, color: accent, weight: FontWeight.w800, spacing: 1.3),
    ),
  );

  Widget _card(List<Widget> children) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 14),
    child: Material(
      color: panel,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: hairline),
      ),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      ),
    ),
  );

  Widget _sliderRow({
    required String label,
    required double value,
    required double min,
    required double max,
    int? divisions,
    required String formatted,
    required ValueChanged<double> onChanged,
    required ValueChanged<double> onChangeEnd,
  }) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Flexible(child: Text(label, style: type(14, weight: FontWeight.w600))),
          Text(formatted, style: type(13, color: muted, weight: FontWeight.w600)),
        ],
      ),
      Slider(
        value: value.clamp(min, max),
        min: min,
        max: max,
        divisions: divisions,
        activeColor: accent,
        inactiveColor: Colors.white24,
        onChanged: onChanged,
        onChangeEnd: onChangeEnd,
      ),
    ],
  );

  Widget _nullableMoodSlider({
    required String keyName,
    required String label,
  }) {
    final raw = _cfg[keyName];
    final isAuto = raw == null;
    final val = (raw as num?)?.toDouble() ?? 0.5;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(label, style: type(14, weight: FontWeight.w600)),
          subtitle: Text(
            isAuto ? 'Auto' : '${(val * 100).round()}%',
            style: type(12, color: muted),
          ),
          value: !isAuto,
          activeThumbColor: accent,
          onChanged: (custom) {
            setState(() {
              _cfg[keyName] = custom ? val : null;
            });
            unawaited(_persistConfig());
          },
        ),
        if (!isAuto)
          Slider(
            value: val.clamp(0.0, 1.0),
            min: 0,
            max: 1,
            divisions: 20,
            activeColor: accent,
            inactiveColor: Colors.white24,
            onChanged: (v) => setState(() => _cfg[keyName] = v),
            onChangeEnd: (_) => unawaited(_persistConfig()),
          ),
      ],
    );
  }

  Widget _switchRow(String title, String keyName, bool fallback, {String? subtitle}) {
    final value = _boolVal(keyName, fallback);
    return SwitchListTile(
      contentPadding: EdgeInsets.zero,
      title: Text(title, style: type(14, weight: FontWeight.w600)),
      subtitle: subtitle == null ? null : Text(subtitle, style: type(12, color: muted)),
      value: value,
      activeThumbColor: accent,
      onChanged: (next) {
        setState(() => _cfg[keyName] = next);
        unawaited(_persistConfig());
      },
    );
  }

  String _sourceLabel(String key) => switch (key) {
    'soundcloud' => 'SoundCloud',
    'ytmusic' => 'YouTube Music',
    'ytsearch' => 'YouTube Search',
    'youtube' => 'YouTube',
    'openverse' => 'Openverse',
    'jamendo' => 'Jamendo',
    'listenbrainz' => 'ListenBrainz',
    'automatic' => 'Automatic background sync',
    'enrichment' => 'Auto metadata enrichment',
    'prefetch_pool' => 'Nightly pre-fetch pool',
    _ => key,
  };

  String _formatClock(DateTime dt) =>
      '${dt.hour.toString().padLeft(2, '0')}:${dt.minute.toString().padLeft(2, '0')}:${dt.second.toString().padLeft(2, '0')}';

  Widget _statChip(String label, String value) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
    decoration: BoxDecoration(
      color: const Color(0xff1b1b1f),
      borderRadius: BorderRadius.circular(10),
      border: Border.all(color: hairline),
    ),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: type(11, color: muted)),
        Text(value, style: type(13, weight: FontWeight.w700)),
      ],
    ),
  );

  Widget _buildServerStatusCard() {
    final online = session.serverOnline;
    final latency = session.serverLatencyMs;
    final stats = session.serverStats;
    final activeSources = session.availableSources
        .where((s) => session.permissions[s] == true)
        .length;
    final cacheLabel = session.cacheLimitMb >= 1024
        ? '${(session.cacheLimitMb / 1024).toStringAsFixed(1)} GB'
        : '${session.cacheLimitMb} MB';
    final checked = session.lastServerCheck != null
        ? _formatClock(session.lastServerCheck!)
        : '—';

    return _card([
      Row(
        children: [
          Expanded(
            child: Wrap(
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 8,
              runSpacing: 4,
              children: [
                Container(
                  width: 10,
                  height: 10,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: online ? const Color(0xff38d39f) : accent,
                  ),
                ),
                Text(
                  online ? 'Online' : 'Offline',
                  style: type(15, weight: FontWeight.w700),
                ),
                if (latency != null)
                  Text('$latency ms', style: type(13, color: muted)),
              ],
            ),
          ),
          const SizedBox(width: 6),
          TextButton.icon(
            style: TextButton.styleFrom(
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
              visualDensity: VisualDensity.compact,
              padding: const EdgeInsets.symmetric(horizontal: 8),
            ),
            onPressed: () => session.checkServerStatus(),
            icon: const Icon(Icons.refresh_rounded, size: 16, color: accent),
            label: Text(
              'Check now',
              style: type(13, color: accent, weight: FontWeight.w700),
            ),
          ),
        ],
      ),
      const SizedBox(height: 4),
      Text(session.api.base.toString(), style: type(12, color: muted)),
      const SizedBox(height: 10),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          _statChip('Tracks', '${stats['total'] ?? 0}'),
          _statChip('Playable', '${stats['playable'] ?? 0}'),
          _statChip('Likes', '${stats['likes'] ?? 0}'),
          _statChip('Plays', '${stats['plays'] ?? 0}'),
          _statChip('Pending jobs', '${session.pendingJobs}'),
          _statChip('Cache limit', cacheLabel),
          _statChip('Active sources', '$activeSources'),
          _statChip('Last checked', checked),
        ],
      ),
    ]);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: session,
    builder: (context, _) {
      final enrich = session.enrichStatus;
      final gdrive = session.gdriveStatus;
      final enrichSummary = enrich == null
          ? 'Loading status…'
          : 'MBID: ${enrich['with_mbid'] ?? 0}/${enrich['library'] ?? 0} · Tags: ${enrich['with_tags'] ?? 0} · Vectors: ${enrich['with_embeddings'] ?? 0}';
      final gdriveSummary = gdrive == null
          ? 'Loading status…'
          : 'Archived: ${gdrive['archived_tracks'] ?? 0} · Cache: ${gdrive['local_cache_tracks'] ?? 0} · Today: ${gdrive['daily_prefetched'] ?? 0}/${gdrive['daily_limit'] ?? 0}';

      final permKeys = <String>[
        ...session.availableSources,
        'listenbrainz',
        'automatic',
        'enrichment',
        'prefetch_pool',
      ];
      final uniquePermKeys = <String>[];
      for (final k in permKeys) {
        if (!uniquePermKeys.contains(k)) uniquePermKeys.add(k);
      }

      final rebalanceOffset = _intVal('rebalanceOffset', session.rebalanceOffset);
      final maxPrefetch = session.maxPrefetch > 0 ? session.maxPrefetch : 30;
      final vocals = _cfg['vocals']?.toString() ?? '';

      return Scaffold(
        appBar: AppBar(
          backgroundColor: Colors.black,
          surfaceTintColor: Colors.transparent,
          title: Text('Settings', style: type(21, weight: FontWeight.w800)),
          actions: [
            if (_saving)
              const Padding(
                padding: EdgeInsets.symmetric(horizontal: 16),
                child: SizedBox.square(
                  dimension: 18,
                  child: CircularProgressIndicator(strokeWidth: 2, color: accent),
                ),
              )
            else
              TextButton(
                onPressed: () => _persistConfig(showSnack: true),
                child: Text(
                  _dirtyText ? 'Save changes' : 'Save',
                  style: type(14, color: accent, weight: FontWeight.w700),
                ),
              ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.only(bottom: 36),
          children: [
            // 0. Server Status
            _sectionHeader('Server Status'),
            _buildServerStatusCard(),

            // 1. Flow & Tuning
            _sectionHeader('Flow & Tuning'),
            _card([
              _sliderRow(
                label: 'Novelty',
                value: _numVal('novelty', 0.55),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('novelty', 0.55) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['novelty'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Similarity',
                value: _numVal('similarity', 0.8),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('similarity', 0.8) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['similarity'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Explore',
                value: _numVal('explore', 0.18),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('explore', 0.18) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['explore'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              const Divider(color: hairline, height: 18),
              Text(
                'Rebalance queue from track #',
                style: type(14, weight: FontWeight.w600),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (int i = 0; i <= 5; i++)
                    ChoiceChip(
                      label: Text('$i'),
                      selected: rebalanceOffset == i,
                      selectedColor: accent,
                      labelStyle: type(
                        13,
                        color: rebalanceOffset == i ? Colors.white : ink,
                        weight: FontWeight.w700,
                      ),
                      onSelected: (_) {
                        setState(() => _cfg['rebalanceOffset'] = i);
                        unawaited(session.setRebalanceOffset(i));
                      },
                    ),
                ],
              ),
              const Divider(color: hairline, height: 18),
              _sliderRow(
                label: 'Artist spacing',
                value: _intVal('spacing', 6).toDouble(),
                min: 0,
                max: 20,
                divisions: 20,
                formatted: '${_intVal('spacing', 6)} tracks',
                onChanged: (v) => setState(() => _cfg['spacing'] = v.round()),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Recent taste bias',
                value: _numVal('recent', 0.65),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('recent', 0.65) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['recent'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Familiarity threshold',
                value: _numVal('familiar', 0.5),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('familiar', 0.5) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['familiar'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Repeat cooldown',
                value: _intVal('cooldown', 3).toDouble(),
                min: 0,
                max: 30,
                divisions: 30,
                formatted: '${_intVal('cooldown', 3)} d',
                onChanged: (v) => setState(() => _cfg['cooldown'] = v.round()),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              _sliderRow(
                label: 'Forgotten window',
                value: _intVal('forgotten', 30).toDouble(),
                min: 7,
                max: 180,
                divisions: 34,
                formatted: '${_intVal('forgotten', 30)} d',
                onChanged: (v) => setState(() => _cfg['forgotten'] = v.round()),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              const Divider(color: hairline, height: 12),
              _switchRow('Treat playlists as known', 'knownLists', true),
              _switchRow('Split remixes & live versions', 'splitVersions', true),
              _switchRow('Deduplicate tracks', 'dedup', true),
              _switchRow('Strict filter mode', 'strict', false),
              const SizedBox(height: 6),
              OutlinedButton(
                onPressed: _resetDefaults,
                child: const Text('Reset to defaults'),
              ),
            ]),

            // 2. Mood & Filters
            _sectionHeader('Mood & Filters'),
            _card([
              _nullableMoodSlider(keyName: 'energy', label: 'Energy'),
              _nullableMoodSlider(keyName: 'valence', label: 'Valence / Positivity'),
              _nullableMoodSlider(keyName: 'popularity', label: 'Popularity'),
              const Divider(color: hairline, height: 18),
              Text('Release years', style: type(14, weight: FontWeight.w600)),
              const SizedBox(height: 8),
              Row(
                spacing: 10,
                children: [
                  Expanded(
                    child: TextField(
                      controller: _startYearCtrl,
                      keyboardType: TextInputType.number,
                      style: type(14),
                      decoration: const InputDecoration(
                        labelText: 'From year',
                        isDense: true,
                      ),
                      onChanged: (_) => setState(() => _dirtyText = true),
                      onSubmitted: (_) => _persistConfig(),
                    ),
                  ),
                  Expanded(
                    child: TextField(
                      controller: _endYearCtrl,
                      keyboardType: TextInputType.number,
                      style: type(14),
                      decoration: const InputDecoration(
                        labelText: 'To year',
                        isDense: true,
                      ),
                      onChanged: (_) => setState(() => _dirtyText = true),
                      onSubmitted: (_) => _persistConfig(),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 14),
              Text('Vocals', style: type(14, weight: FontWeight.w600)),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final (code, label) in [
                    ('', 'Any'),
                    ('male', 'Male'),
                    ('female', 'Female'),
                    ('instrumental', 'Instrumental'),
                  ])
                    ChoiceChip(
                      label: Text(label),
                      selected: vocals == code,
                      selectedColor: accent,
                      labelStyle: type(
                        13,
                        color: vocals == code ? Colors.white : ink,
                        weight: FontWeight.w600,
                      ),
                      onSelected: (_) {
                        setState(() => _cfg['vocals'] = code);
                        unawaited(_persistConfig());
                      },
                    ),
                ],
              ),
              const SizedBox(height: 14),
              TextField(
                controller: _genresCtrl,
                style: type(14),
                decoration: const InputDecoration(
                  labelText: 'Include genres',
                  hintText: 'synthwave, indie, rock',
                  isDense: true,
                ),
                onChanged: (_) => setState(() => _dirtyText = true),
                onSubmitted: (_) => _persistConfig(),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _noGenresCtrl,
                style: type(14),
                decoration: const InputDecoration(
                  labelText: 'Exclude genres',
                  hintText: 'metal, classical',
                  isDense: true,
                ),
                onChanged: (_) => setState(() => _dirtyText = true),
                onSubmitted: (_) => _persistConfig(),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _languagesCtrl,
                style: type(14),
                decoration: const InputDecoration(
                  labelText: 'Include languages',
                  hintText: 'en, ru, jp',
                  isDense: true,
                ),
                onChanged: (_) => setState(() => _dirtyText = true),
                onSubmitted: (_) => _persistConfig(),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _noLanguagesCtrl,
                style: type(14),
                decoration: const InputDecoration(
                  labelText: 'Exclude languages',
                  hintText: 'es, fr',
                  isDense: true,
                ),
                onChanged: (_) => setState(() => _dirtyText = true),
                onSubmitted: (_) => _persistConfig(),
              ),
              const SizedBox(height: 14),
              _sliderRow(
                label: 'AI filter',
                value: _numVal('ai', 0.75),
                min: 0,
                max: 1,
                divisions: 20,
                formatted: '${(_numVal('ai', 0.75) * 100).round()}%',
                onChanged: (v) => setState(() => _cfg['ai'] = v),
                onChangeEnd: (_) => unawaited(_persistConfig()),
              ),
              if (_dirtyText) ...[
                const SizedBox(height: 4),
                FilledButton(
                  onPressed: () => _persistConfig(showSnack: true),
                  child: const Text('Save changes'),
                ),
              ],
            ]),

            // 3. Weights, Feedback & Presets
            _sectionHeader('Weights, Feedback & Presets'),
            _card([
              _switchRow('Auto-learn weights', 'auto', true),
              _switchRow('Use listening feedback', 'feedback', true),
              const Divider(color: hairline, height: 18),
              Text('Signal weights', style: type(13, color: muted, weight: FontWeight.w700)),
              const SizedBox(height: 8),
              for (final (key, label, def) in [
                ('sound', 'Sound', 0.7),
                ('taste', 'Taste', 0.8),
                ('lists', 'Playlists', 0.6),
                ('related', 'Related', 0.55),
                ('session', 'Session', 0.7),
                ('mood', 'Mood', 0.55),
                ('social', 'Social', 0.5),
              ])
                _sliderRow(
                  label: label,
                  value: _weightVal(key, def),
                  min: 0,
                  max: 1,
                  divisions: 20,
                  formatted: '${(_weightVal(key, def) * 100).round()}%',
                  onChanged: (v) {
                    setState(() {
                      final w = Map<String, dynamic>.from(
                        (_cfg['weights'] as Map?) ?? const {},
                      );
                      w[key] = v;
                      _cfg['weights'] = w;
                    });
                  },
                  onChangeEnd: (_) => unawaited(_persistConfig()),
                ),
              const Divider(color: hairline, height: 18),
              Text('Reactions', style: type(13, color: muted, weight: FontWeight.w700)),
              const SizedBox(height: 8),
              for (final (key, label, def) in [
                ('likeBoost', 'Like boost', 0.85),
                ('skipPenalty', 'Skip penalty', 0.35),
                ('dislikePenalty', 'Dislike penalty', 0.85),
                ('repeatBoost', 'Repeat boost', 0.65),
                ('sessionBoost', 'Session boost', 0.9),
              ])
                _sliderRow(
                  label: label,
                  value: _numVal(key, def),
                  min: 0,
                  max: 1,
                  divisions: 20,
                  formatted: '${(_numVal(key, def) * 100).round()}%',
                  onChanged: (v) => setState(() => _cfg[key] = v),
                  onChangeEnd: (_) => unawaited(_persistConfig()),
                ),
              const Divider(color: hairline, height: 18),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text('Saved Presets', style: type(14, weight: FontWeight.w700)),
                  TextButton.icon(
                    onPressed: _savePresetDialog,
                    icon: const Icon(Icons.add_rounded, size: 17, color: accent),
                    label: Text(
                      'Save current',
                      style: type(13, color: accent, weight: FontWeight.w700),
                    ),
                  ),
                ],
              ),
              if (session.savedPresets.isEmpty)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Text(
                    'No saved presets yet.',
                    style: type(13, color: muted),
                  ),
                )
              else
                for (final name in session.savedPresets.keys)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    dense: true,
                    title: Text(name, style: type(14, weight: FontWeight.w600)),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        TextButton(
                          onPressed: () {
                            session.applyFlowPreset(name);
                            setState(() {
                              _cfg = _cloneConfig(session.config);
                              _refreshControllersFromCfg();
                            });
                            _toast('Applied preset "$name"');
                          },
                          child: const Text('Apply'),
                        ),
                        IconButton(
                          tooltip: 'Delete preset',
                          onPressed: () => session.deleteFlowPreset(name),
                          icon: const Icon(
                            Icons.delete_outline_rounded,
                            size: 18,
                            color: muted,
                          ),
                        ),
                      ],
                    ),
                  ),
            ]),

            // 4. Sources, Enrichment & Storage
            _sectionHeader('Sources, Enrichment & Storage'),
            _card([
              for (final key in uniquePermKeys)
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(_sourceLabel(key), style: type(14, weight: FontWeight.w600)),
                  value: session.permissions[key] == true,
                  activeThumbColor: accent,
                  onChanged: (v) => session.setPermission(key, v),
                ),
              const Divider(color: hairline, height: 18),
              _sliderRow(
                label: 'Server Prefetch',
                value: _prefetchDraft.clamp(0, maxPrefetch).toDouble(),
                min: 0,
                max: maxPrefetch.toDouble(),
                divisions: maxPrefetch,
                formatted: '$_prefetchDraft tracks',
                onChanged: (v) => setState(() => _prefetchDraft = v.round()),
                onChangeEnd: (v) => unawaited(session.setPrefetchCount(v.round())),
              ),
              const Divider(color: hairline, height: 18),
              Text(
                'ListenBrainz Enrichment',
                style: type(14, weight: FontWeight.w700),
              ),
              const SizedBox(height: 4),
              Text(enrichSummary, style: type(12, color: muted)),
              const SizedBox(height: 10),
              OutlinedButton(
                onPressed: () => session.runEnrichNow(),
                child: const Text('Run enrichment'),
              ),
              const Divider(color: hairline, height: 18),
              Text(
                'Google Drive & Pre-fetch',
                style: type(14, weight: FontWeight.w700),
              ),
              const SizedBox(height: 4),
              Text(gdriveSummary, style: type(12, color: muted)),
              const SizedBox(height: 10),
              Row(
                spacing: 10,
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => session.syncGdriveNow(),
                      child: const Text('Sync'),
                    ),
                  ),
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => session.prefetchGdriveNow(),
                      child: const Text('Prefetch 10'),
                    ),
                  ),
                ],
              ),
            ]),

            // 5. App & Account
            _sectionHeader('App & Account'),
            _card([
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(
                  'Compact track lists',
                  style: type(14, weight: FontWeight.w600),
                ),
                value: session.compact,
                activeThumbColor: accent,
                onChanged: session.setCompact,
              ),
              const Divider(color: hairline, height: 12),
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('Server URL', style: type(14, weight: FontWeight.w600)),
                subtitle: Text(
                  session.api.base.toString(),
                  style: type(12, color: muted),
                ),
              ),
              const SizedBox(height: 6),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  foregroundColor: accent,
                  side: const BorderSide(color: Color(0x66e63946)),
                ),
                onPressed: () {
                  Navigator.of(context).pop();
                  widget.logout();
                },
                icon: const Icon(Icons.logout_rounded, size: 18),
                label: const Text('Sign out'),
              ),
            ]),
          ],
        ),
      );
    },
  );
}
