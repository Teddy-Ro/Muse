import 'dart:async';
import 'package:flutter/services.dart';

class MediaControls {
  static const _channel = MethodChannel('dev.muse/media');
  bool _attached = false;

  void attach({
    required FutureOr<void> Function() onPlay,
    required FutureOr<void> Function() onPause,
    required FutureOr<void> Function() onToggle,
    required FutureOr<void> Function() onNext,
    required FutureOr<void> Function() onPrevious,
    required FutureOr<void> Function(Duration position) onSeek,
  }) {
    _attached = true;
    _channel.setMethodCallHandler((call) async {
      switch (call.method) {
        case 'play':
          await onPlay();
        case 'pause':
          await onPause();
        case 'toggle':
          await onToggle();
        case 'next':
          await onNext();
        case 'previous':
          await onPrevious();
        case 'seek':
          final ms = (call.arguments as num?)?.toInt();
          if (ms != null) await onSeek(Duration(milliseconds: ms));
      }
    });
  }

  Future<void> update({
    required String title,
    required String artist,
    required bool playing,
    required Duration position,
    required Duration duration,
    String? coverUrl,
    String? cookie,
    bool hasNext = false,
    bool hasPrev = false,
  }) async {
    if (!_attached) return;
    try {
      await _channel.invokeMethod<void>('update', {
        'title': title,
        'artist': artist,
        'playing': playing,
        'positionMs': position.inMilliseconds,
        'durationMs': duration.inMilliseconds,
        'coverUrl': coverUrl,
        'cookie': cookie,
        'hasNext': hasNext,
        'hasPrev': hasPrev,
      });
    } on MissingPluginException {
      // Non-Android platform or unit test environment.
    } on PlatformException {
      // Ignore transient platform channel errors.
    }
  }

  Future<void> stop() async {
    try {
      await _channel.invokeMethod<void>('stop');
    } on MissingPluginException {
      // Non-Android platform or unit test environment.
    } on PlatformException {
      // Ignore transient platform channel errors.
    }
  }

  void detach() {
    _attached = false;
    _channel.setMethodCallHandler(null);
  }
}
