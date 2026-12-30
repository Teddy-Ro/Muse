package dev.muse.muse_mobile

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    companion object {
        private const val MEDIA_CHANNEL = "dev.muse/media"
        private const val REQ_NOTIFICATIONS = 2001
    }

    private var mediaChannel: MethodChannel? = null
    private var requestedNotifications = false

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, MEDIA_CHANNEL)
        mediaChannel = channel

        MuseMediaService.onCommand = { command, arg ->
            channel.invokeMethod(command, arg)
        }

        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "update" -> {
                    val args = call.arguments as? Map<*, *>
                    if (args == null) {
                        result.success(null)
                        return@setMethodCallHandler
                    }
                    val playing = args["playing"] as? Boolean ?: false
                    if (playing) {
                        maybeRequestNotificationPermission()
                    }
                    val intent = Intent(this, MuseMediaService::class.java).apply {
                        action = MuseMediaService.ACTION_UPDATE
                        putExtra(MuseMediaService.EXTRA_TITLE, args["title"] as? String ?: "")
                        putExtra(MuseMediaService.EXTRA_ARTIST, args["artist"] as? String ?: "")
                        putExtra(MuseMediaService.EXTRA_PLAYING, playing)
                        putExtra(
                            MuseMediaService.EXTRA_POSITION_MS,
                            (args["positionMs"] as? Number)?.toLong() ?: 0L
                        )
                        putExtra(
                            MuseMediaService.EXTRA_DURATION_MS,
                            (args["durationMs"] as? Number)?.toLong() ?: 0L
                        )
                        putExtra(MuseMediaService.EXTRA_COVER_URL, args["coverUrl"] as? String)
                        putExtra(MuseMediaService.EXTRA_COOKIE, args["cookie"] as? String)
                        putExtra(MuseMediaService.EXTRA_HAS_NEXT, args["hasNext"] as? Boolean ?: false)
                        putExtra(MuseMediaService.EXTRA_HAS_PREV, args["hasPrev"] as? Boolean ?: false)
                    }
                    try {
                        if (playing && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                            startForegroundService(intent)
                        } else {
                            startService(intent)
                        }
                    } catch (_: Exception) {
                        // Ignore background service start restrictions when app is not active.
                    }
                    result.success(null)
                }
                "stop" -> {
                    try {
                        stopService(Intent(this, MuseMediaService::class.java))
                    } catch (_: Exception) {
                    }
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun maybeRequestNotificationPermission() {
        if (requestedNotifications) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestedNotifications = true
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFICATIONS)
            }
        }
    }

    override fun onDestroy() {
        MuseMediaService.onCommand = null
        mediaChannel?.setMethodCallHandler(null)
        mediaChannel = null
        super.onDestroy()
    }
}
