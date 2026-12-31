import 'dart:async';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'api.dart';
import 'library.dart';
import 'visuals.dart';

void main() => runApp(const MuseApp());

class MuseApp extends StatelessWidget {
  const MuseApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Muse',
    debugShowCheckedModeBanner: false,
    theme: museTheme(),
    home: const Connect(),
  );
}

class Connect extends StatefulWidget {
  const Connect({super.key});
  @override
  State<Connect> createState() => _ConnectState();
}

class _ConnectState extends State<Connect> {
  final address = TextEditingController();
  final password = TextEditingController();
  final _prefs = SharedPreferencesAsync();
  bool busy = false;
  bool restoring = true;
  String? error;
  MuseApi? api;

  @override
  void initState() {
    super.initState();
    _restoreSavedSession();
  }

  void _persistSession(String? cookie) {
    if (cookie == null || cookie.isEmpty) {
      unawaited(_prefs.remove('session'));
    } else {
      unawaited(_prefs.setString('session', cookie));
    }
  }

  Future<void> _restoreSavedSession() async {
    try {
      final results = await Future.wait([
        _prefs.getString('server'),
        _prefs.getString('session'),
      ]);
      if (!mounted) return;
      final savedServer = results[0];
      final savedSession = results[1];
      if (savedServer != null &&
          savedServer.isNotEmpty &&
          address.text.isEmpty) {
        address.text = savedServer;
      }
      if (savedServer != null &&
          savedServer.isNotEmpty &&
          savedSession != null &&
          savedSession.isNotEmpty) {
        try {
          api = MuseApi(
            savedServer,
            initialSession: savedSession,
            onSessionChanged: _persistSession,
          );
        } on MuseError {
          await _prefs.remove('session');
        }
      }
    } catch (_) {
      // Fall back cleanly to manual sign-in if preferences fail to load.
    } finally {
      if (mounted) setState(() => restoring = false);
    }
  }

  Future<void> connect() async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    MuseApi? client;
    try {
      client = MuseApi(address.text, onSessionChanged: _persistSession);
      await client.login(password.text);
      await _prefs.setString('server', client.base.toString());
      if (client.sessionCookie != null) {
        await _prefs.setString('session', client.sessionCookie!);
      }
      if (!mounted) {
        client.close();
        return;
      }
      password.clear();
      setState(() => api = client);
    } catch (e) {
      client?.close();
      if (mounted) {
        setState(
          () => error = e is MuseError
              ? e.message
              : 'Could not connect to Muse.',
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _handleLogout({bool revokeOnServer = false}) async {
    final client = api;
    setState(() => api = null);
    await _prefs.remove('session');
    if (client != null) {
      if (revokeOnServer) {
        await client.logout();
      }
      client.close();
    }
  }

  @override
  void dispose() {
    address.dispose();
    password.dispose();
    api?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (api != null) {
      return Library(
        api: api!,
        logout: () => unawaited(_handleLogout(revokeOnServer: true)),
      );
    }
    if (restoring) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(26),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Image.asset('assets/icons/brand.png', width: 62),
                      const SizedBox(width: 10),
                      const Text(
                        'Muse',
                        style: TextStyle(
                          fontSize: 46,
                          fontWeight: FontWeight.w700,
                          letterSpacing: -2,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 38),
                  const Text(
                    'Connect your music library',
                    style: TextStyle(fontSize: 21, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 20),
                  TextField(
                    controller: address,
                    enabled: !busy,
                    keyboardType: TextInputType.url,
                    autocorrect: false,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(
                      labelText: 'Server address',
                      hintText: 'https://muse.example.com',
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: password,
                    enabled: !busy,
                    obscureText: true,
                    onSubmitted: (_) => connect(),
                    decoration: const InputDecoration(
                      labelText: 'Muse password',
                    ),
                  ),
                  if (error != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 14),
                      child: Text(
                        error!,
                        style: const TextStyle(color: Colors.orangeAccent),
                      ),
                    ),
                  const SizedBox(height: 20),
                  FilledButton(
                    onPressed: busy ? null : connect,
                    style: FilledButton.styleFrom(
                      minimumSize: const Size.fromHeight(54),
                    ),
                    child: Text(busy ? 'Connecting…' : 'Sign in'),
                  ),
                  const SizedBox(height: 18),
                  const Text(
                    'Enter the address where your Muse server is reachable from this device. Your password is never stored on the device.',
                    style: TextStyle(color: Colors.white60, height: 1.45),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

ThemeData museTheme() => ThemeData(
  colorScheme: ColorScheme.fromSeed(
    seedColor: accent,
    brightness: Brightness.dark,
    primary: accent,
    surface: surface,
  ),
  fontFamily: 'Manrope',
  fontFamilyFallback: const ['ManropeCyrillic'],
  scaffoldBackgroundColor: bg,
  bottomSheetTheme: const BottomSheetThemeData(
    backgroundColor: surface,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.zero),
  ),
  iconTheme: const IconThemeData(color: ink),
  filledButtonTheme: FilledButtonThemeData(
    style: FilledButton.styleFrom(
      backgroundColor: ink,
      foregroundColor: bg,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.zero),
    ),
  ),
  outlinedButtonTheme: OutlinedButtonThemeData(
    style: OutlinedButton.styleFrom(
      foregroundColor: ink,
      side: const BorderSide(color: hairline),
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.zero),
    ),
  ),
  inputDecorationTheme: const InputDecorationTheme(
    filled: true,
    fillColor: panel,
    border: OutlineInputBorder(
      borderRadius: BorderRadius.zero,
      borderSide: BorderSide(color: hairline),
    ),
    enabledBorder: OutlineInputBorder(
      borderRadius: BorderRadius.zero,
      borderSide: BorderSide(color: hairline),
    ),
    focusedBorder: OutlineInputBorder(
      borderRadius: BorderRadius.zero,
      borderSide: BorderSide(color: accent),
    ),
  ),
);
