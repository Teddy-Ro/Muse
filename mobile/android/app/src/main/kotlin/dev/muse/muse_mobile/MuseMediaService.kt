package dev.muse.muse_mobile

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.drawable.Icon
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class MuseMediaService : Service() {
    companion object {
        const val CHANNEL_ID = "muse_playback"
        const val NOTIFICATION_ID = 1001

        const val ACTION_UPDATE = "dev.muse.muse_mobile.ACTION_UPDATE"
        const val ACTION_STOP = "dev.muse.muse_mobile.ACTION_STOP"
        const val ACTION_PREV = "dev.muse.muse_mobile.ACTION_PREV"
        const val ACTION_TOGGLE = "dev.muse.muse_mobile.ACTION_TOGGLE"
        const val ACTION_NEXT = "dev.muse.muse_mobile.ACTION_NEXT"

        const val EXTRA_TITLE = "title"
        const val EXTRA_ARTIST = "artist"
        const val EXTRA_PLAYING = "playing"
        const val EXTRA_POSITION_MS = "positionMs"
        const val EXTRA_DURATION_MS = "durationMs"
        const val EXTRA_COVER_URL = "coverUrl"
        const val EXTRA_COOKIE = "cookie"
        const val EXTRA_HAS_NEXT = "hasNext"
        const val EXTRA_HAS_PREV = "hasPrev"

        @Volatile
        var onCommand: ((String, Long?) -> Unit)? = null
    }

    private lateinit var mediaSession: MediaSession
    private lateinit var notificationManager: NotificationManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private val artExecutor = Executors.newSingleThreadExecutor()

    private var isForeground = false
    private var currentTitle = ""
    private var currentArtist = ""
    private var currentPlaying = false
    private var currentPositionMs = 0L
    private var currentDurationMs = 0L
    private var currentHasNext = false
    private var currentHasPrev = false
    private var requestedCoverUrl: String? = null
    private var loadedCoverUrl: String? = null
    private var artBitmap: Bitmap? = null

    override fun onCreate() {
        super.onCreate()
        notificationManager = getSystemService(NotificationManager::class.java)
        createChannel()

        mediaSession = MediaSession(this, "MuseMediaSession").apply {
            setCallback(object : MediaSession.Callback() {
                override fun onPlay() = emit("play")
                override fun onPause() = emit("pause")
                override fun onSkipToNext() = emit("next")
                override fun onSkipToPrevious() = emit("previous")
                override fun onSeekTo(pos: Long) = emit("seek", pos)
                override fun onStop() = emit("pause")
            })
            isActive = true
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_PREV -> emit("previous")
            ACTION_TOGGLE -> emit("toggle")
            ACTION_NEXT -> emit("next")
            ACTION_STOP -> {
                stopPlaybackNotification()
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_UPDATE -> handleUpdate(intent)
        }
        return START_NOT_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        super.onTaskRemoved(rootIntent)
        if (!currentPlaying) {
            stopPlaybackNotification()
            stopSelf()
        }
    }

    override fun onDestroy() {
        artExecutor.shutdownNow()
        stopPlaybackNotification()
        mediaSession.isActive = false
        mediaSession.release()
        super.onDestroy()
    }

    private fun emit(command: String, arg: Long? = null) {
        mainHandler.post {
            onCommand?.invoke(command, arg)
        }
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Muse Playback",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Media playback controls"
                setShowBadge(false)
                setSound(null, null)
                lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            }
            notificationManager.createNotificationChannel(channel)
        }
    }

    private fun handleUpdate(intent: Intent) {
        currentTitle = intent.getStringExtra(EXTRA_TITLE) ?: ""
        currentArtist = intent.getStringExtra(EXTRA_ARTIST) ?: ""
        currentPlaying = intent.getBooleanExtra(EXTRA_PLAYING, false)
        currentPositionMs = intent.getLongExtra(EXTRA_POSITION_MS, 0L)
        currentDurationMs = intent.getLongExtra(EXTRA_DURATION_MS, 0L)
        currentHasNext = intent.getBooleanExtra(EXTRA_HAS_NEXT, false)
        currentHasPrev = intent.getBooleanExtra(EXTRA_HAS_PREV, false)
        val coverUrl = intent.getStringExtra(EXTRA_COVER_URL)?.takeIf { it.isNotBlank() }
        val cookie = intent.getStringExtra(EXTRA_COOKIE)

        if (coverUrl == null) {
            requestedCoverUrl = null
            loadedCoverUrl = null
            artBitmap = null
        } else if (coverUrl != loadedCoverUrl) {
            artBitmap = null
            if (coverUrl != requestedCoverUrl) {
                requestedCoverUrl = coverUrl
                fetchArtwork(coverUrl, cookie)
            }
        }

        publishStateAndNotification()
    }

    private fun fetchArtwork(url: String, cookie: String?) {
        artExecutor.execute {
            val decoded = loadScaledBitmap(url, cookie)
            mainHandler.post {
                if (requestedCoverUrl == url) {
                    loadedCoverUrl = url
                    artBitmap = decoded
                    publishStateAndNotification()
                }
            }
        }
    }

    private fun loadScaledBitmap(rawUrl: String, cookie: String?): Bitmap? {
        var conn: HttpURLConnection? = null
        return try {
            conn = (URL(rawUrl).openConnection() as HttpURLConnection).apply {
                connectTimeout = 5000
                readTimeout = 8000
                instanceFollowRedirects = false
                if (!cookie.isNullOrBlank()) {
                    setRequestProperty("Cookie", cookie)
                }
            }
            if (conn.responseCode != HttpURLConnection.HTTP_OK) return null
            val bytes = conn.inputStream.use { it.readBytes() }
            if (bytes.isEmpty()) return null

            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            var sample = 1
            val maxDim = maxOf(bounds.outWidth, bounds.outHeight)
            while (maxDim / sample > 512) {
                sample *= 2
            }
            val opts = BitmapFactory.Options().apply { inSampleSize = sample }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
        } catch (_: Exception) {
            null
        } finally {
            conn?.disconnect()
        }
    }

    private fun publishStateAndNotification() {
        var actions = PlaybackState.ACTION_PLAY_PAUSE or
            PlaybackState.ACTION_PLAY or
            PlaybackState.ACTION_PAUSE or
            PlaybackState.ACTION_SEEK_TO
        if (currentHasNext) actions = actions or PlaybackState.ACTION_SKIP_TO_NEXT
        if (currentHasPrev) actions = actions or PlaybackState.ACTION_SKIP_TO_PREVIOUS

        val state = PlaybackState.Builder()
            .setActions(actions)
            .setState(
                if (currentPlaying) PlaybackState.STATE_PLAYING else PlaybackState.STATE_PAUSED,
                currentPositionMs,
                if (currentPlaying) 1.0f else 0.0f
            )
            .build()
        mediaSession.setPlaybackState(state)

        val metadata = MediaMetadata.Builder()
            .putString(MediaMetadata.METADATA_KEY_TITLE, currentTitle)
            .putString(MediaMetadata.METADATA_KEY_ARTIST, currentArtist)
            .putLong(MediaMetadata.METADATA_KEY_DURATION, currentDurationMs)
            .apply {
                artBitmap?.let { putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART, it) }
            }
            .build()
        mediaSession.setMetadata(metadata)

        val notification = buildNotification()
        if (currentPlaying) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    startForeground(
                        NOTIFICATION_ID,
                        notification,
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
                    )
                } else {
                    startForeground(NOTIFICATION_ID, notification)
                }
                isForeground = true
            } catch (_: Exception) {
                notificationManager.notify(NOTIFICATION_ID, notification)
            }
        } else {
            if (isForeground) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                    stopForeground(STOP_FOREGROUND_DETACH)
                } else {
                    @Suppress("DEPRECATION")
                    stopForeground(false)
                }
                isForeground = false
            }
            notificationManager.notify(NOTIFICATION_ID, notification)
        }
    }

    private fun buildNotification(): Notification {
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val contentIntent = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val prevAction = makeAction(
            android.R.drawable.ic_media_previous,
            "Previous",
            ACTION_PREV,
            1
        )
        val toggleAction = makeAction(
            if (currentPlaying) android.R.drawable.ic_media_pause else android.R.drawable.ic_media_play,
            if (currentPlaying) "Pause" else "Play",
            ACTION_TOGGLE,
            2
        )
        val nextAction = makeAction(
            android.R.drawable.ic_media_next,
            "Next",
            ACTION_NEXT,
            3
        )

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }

        val mediaStyle = Notification.MediaStyle()
            .setMediaSession(mediaSession.sessionToken)
            .setShowActionsInCompactView(0, 1, 2)

        return builder
            .setContentTitle(currentTitle.ifBlank { "Muse" })
            .setContentText(currentArtist)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setLargeIcon(artBitmap)
            .setContentIntent(contentIntent)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOnlyAlertOnce(true)
            .setOngoing(currentPlaying)
            .setShowWhen(false)
            .addAction(prevAction)
            .addAction(toggleAction)
            .addAction(nextAction)
            .setStyle(mediaStyle)
            .build()
    }

    private fun makeAction(
        iconRes: Int,
        label: String,
        action: String,
        requestCode: Int
    ): Notification.Action {
        val intent = Intent(this, MuseMediaService::class.java).setAction(action)
        val pending = PendingIntent.getService(
            this,
            requestCode,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            Notification.Action.Builder(
                Icon.createWithResource(this, iconRes),
                label,
                pending
            ).build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Action.Builder(iconRes, label, pending).build()
        }
    }

    private fun stopPlaybackNotification() {
        if (isForeground) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_REMOVE)
            } else {
                @Suppress("DEPRECATION")
                stopForeground(true)
            }
            isForeground = false
        }
        notificationManager.cancel(NOTIFICATION_ID)
    }
}
