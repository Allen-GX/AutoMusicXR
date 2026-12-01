package com.allenxr.automusicxr.content

import android.content.Context
import android.content.res.AssetManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTimestamp
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.util.Log
import com.pico.spatial.core.math.Quat
import org.json.JSONObject
import java.io.DataInputStream
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.roundToLong

internal data class Pose(
    val sample: Int,
    val x: Float,
    val height: Float,
    val z: Float,
    val quat: Quat,
    val velHeading: Float,
    val s0: Float,
    val s1: Float,
    val s2: Float,
    val s3: Float,
    val grounded: Boolean,
)

/** kind: 0=kick, 1=kick_heavy(重), 2=drop(爆), 3=snare(哒), 4=snare_fill */
internal data class DrumEvent(val sample: Int, val kind: Int)

internal data class LyricCharEvent(val sample: Int, val ch: String, val accent: Boolean)

internal data class LyricLineEvent(
    val startSample: Int,
    val endSample: Int,
    val text: String,
    val firstCharIdx: Int,
    val charCount: Int,
)

/** Calibrated user Mark event (jitter removed, -32 ms anticipation lead preserved). */
internal data class UserMarkEvent(
    val sample: Int,
    val tier: Int,
    val label: String,
    val anchorSample: Int,
    val beatInBar: Int,
)

internal class Excerpt private constructor(
    val physicsEngine: String,
    val sampleRate: Int,
    val frameCount: Int,
    val cityTileSpan: Float,
    val meshes: Set<String>,
    val landings: List<Int>,
    val takeoffs: List<Int>,
    val beats: List<Int>,
    val stuntImpacts: List<Int>,
    val rhythmDrums: List<DrumEvent>,
    val rhythmChars: List<LyricCharEvent>,
    val rhythmLines: List<LyricLineEvent>,
    val userMarks: List<UserMarkEvent>,
    val envFps: Int,
    val songEnv: IntArray,
    private val poses: List<Pose>,
) {
    fun poseAt(frame: Int): Pose {
        val pos = frame.coerceIn(0, frameCount)
        val idx = poses.binarySearchBy(pos) { it.sample }
        if (idx >= 0) return poses[idx]
        val insert = -idx - 1
        if (insert <= 0) return poses.first()
        if (insert >= poses.size) return poses.last()
        val a = poses[insert - 1]
        val b = poses[insert]
        val t = ((pos - a.sample).toFloat() / (b.sample - a.sample).coerceAtLeast(1)).coerceIn(0f, 1f)
        fun mix(v: Float, w: Float) = v + t * (w - v)
        val targetQ = if (Quat.dot(a.quat, b.quat) < 0f) -b.quat else b.quat
        val q = Quat.slerp(a.quat, targetQ, t).normalize()
        return Pose(
            sample = pos,
            x = mix(a.x, b.x),
            height = mix(a.height, b.height),
            z = mix(a.z, b.z),
            quat = q,
            velHeading = mix(a.velHeading, b.velHeading),
            s0 = mix(a.s0, b.s0),
            s1 = mix(a.s1, b.s1),
            s2 = mix(a.s2, b.s2),
            s3 = mix(a.s3, b.s3),
            grounded = if (t < 0.5f) a.grounded else b.grounded,
        )
    }

    fun envAt(frame: Int): Float {
        if (songEnv.isEmpty() || envFps <= 0) return 0f
        val fPos = (frame.toFloat() / sampleRate) * envFps
        val i0 = floor(fPos).toInt().coerceIn(0, songEnv.size - 1)
        val i1 = (i0 + 1).coerceAtMost(songEnv.size - 1)
        val frac = (fPos - i0).coerceIn(0f, 1f)
        return (songEnv[i0] * (1f - frac) + songEnv[i1] * frac) / 100f
    }

    /** Returns the latest UserMarkEvent whose sample <= frame, or null if before first mark. */
    fun latestMark(frame: Int): UserMarkEvent? {
        if (userMarks.isEmpty()) return null
        val idx = userMarks.binarySearchBy(frame) { it.sample }
        val pos = if (idx >= 0) idx else (-idx - 2)
        return if (pos in userMarks.indices) userMarks[pos] else null
    }

    companion object {
        fun load(assets: AssetManager): Excerpt {
            val track = JSONObject(assets.open("preview/track.json").bufferedReader().use { it.readText() })
            val frames = track.getInt("frameCount")
            val rate = track.getInt("sampleRate")
            require(track.getInt("schemaMajor") == 3 && rate == 48000 && frames > 0)

            val digest = MessageDigest.getInstance("SHA-256")
            assets.open("preview/song.wav").buffered().use { stream ->
                val input = DataInputStream(stream)
                val header = ByteArray(44)
                input.readFully(header)
                require(String(header, 36, 4, Charsets.US_ASCII) == "data")
                val buffer = ByteArray(65536)
                var count = 0L
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    digest.update(buffer, 0, n)
                    count += n
                }
                require(count == frames * 4L)
            }
            val actualSha = digest.digest().joinToString("") { "%02x".format(it) }
            require(actualSha == track.getString("pcmSha256"))

            val meshesJson = track.getJSONArray("meshes")
            val meshes = buildSet {
                for (i in 0 until meshesJson.length()) add(meshesJson.getString(i))
            }

            val rows = track.getJSONArray("poses")
            val poses = List(rows.length()) { i ->
                val row = rows.getJSONArray(i)
                fun f(j: Int) = row.getDouble(j).toFloat()
                Pose(
                    sample = row.getInt(0),
                    x = f(1),
                    height = f(2),
                    z = f(3),
                    quat = Quat(f(4), f(5), f(6), f(7)).normalize(),
                    velHeading = f(8),
                    s0 = f(9),
                    s1 = f(10),
                    s2 = f(11),
                    s3 = f(12),
                    grounded = row.getInt(13) != 0,
                )
            }
            require(
                poses.first().sample == 0 &&
                    poses.last().sample == frames &&
                    poses.zipWithNext().all { (a, b) -> a.sample < b.sample }
            )

            val jumps = track.getJSONArray("jumps")
            val landings = List(jumps.length()) { jumps.getJSONArray(it).getInt(1) }
            val takeoffs = List(jumps.length()) { jumps.getJSONArray(it).getInt(0) }

            val beatsArr = track.getJSONArray("beats")
            val beats = List(beatsArr.length()) { beatsArr.getInt(it) }

            val stuntsArr = track.optJSONArray("stunts")
            val impacts = buildList {
                if (stuntsArr != null) {
                    for (i in 0 until stuntsArr.length()) {
                        val obj = stuntsArr.getJSONObject(i)
                        if (obj.has("impactSample")) add(obj.getInt("impactSample"))
                    }
                }
            }

            val drumsArr = track.optJSONArray("rhythmDrums")
            val rhythmDrums = if (drumsArr != null) {
                List(drumsArr.length()) { i ->
                    val a = drumsArr.getJSONArray(i)
                    DrumEvent(a.getInt(0), a.getInt(1))
                }
            } else emptyList()

            val charsArr = track.optJSONArray("rhythmChars")
            val rhythmChars = if (charsArr != null) {
                List(charsArr.length()) { i ->
                    val a = charsArr.getJSONArray(i)
                    LyricCharEvent(a.getInt(0), a.getString(1), a.getInt(2) != 0)
                }
            } else emptyList()

            val linesArr = track.optJSONArray("rhythmLines")
            val rhythmLines = if (linesArr != null) {
                List(linesArr.length()) { i ->
                    val a = linesArr.getJSONArray(i)
                    LyricLineEvent(a.getInt(0), a.getInt(1), a.getString(2), a.getInt(3), a.getInt(4))
                }
            } else emptyList()

            val marksArr = track.optJSONArray("userMarks")
            val userMarks = if (marksArr != null) {
                List(marksArr.length()) { i ->
                    val a = marksArr.getJSONArray(i)
                    UserMarkEvent(
                        sample = a.getInt(0),
                        tier = a.getInt(1),
                        label = a.optString(2, "★"),
                        anchorSample = a.optInt(3, a.getInt(0)),
                        beatInBar = a.optInt(4, 1),
                    )
                }
            } else emptyList()

            val envFps = track.optInt("envFps", 25)
            val envArr = track.optJSONArray("songEnv")
            val songEnv = if (envArr != null) {
                IntArray(envArr.length()) { i -> envArr.getInt(i) }
            } else IntArray(0)

            val tileSpan = track.optDouble("cityTileSpan", 230.0).toFloat()
            val physEngine = track.optString("physicsEngine", "")
            return Excerpt(
                physEngine,
                rate,
                frames,
                tileSpan,
                meshes,
                landings,
                takeoffs,
                beats,
                impacts,
                rhythmDrums,
                rhythmChars,
                rhythmLines,
                userMarks,
                envFps,
                songEnv,
                poses,
            )
        }
    }
}

/**
 * Low-latency hardware-DAC synchronized audio clock using Android AudioTrack + AudioTimestamp.
 *
 * Unlike MediaPlayer.timestamp (which reports buffer-write time and runs 100-180ms early on
 * PICO XR audio pipelines), AudioTrack(PERFORMANCE_MODE_LOW_LATENCY) + getTimestamp() reports
 * the exact stereo frame leaving the hardware DAC speaker, matching Web Audio API precision.
 */
internal class ExcerptClock private constructor(
    private val track: AudioTrack,
    private val manager: AudioManager,
    private val focus: AudioFocusRequest,
    private val song: Excerpt,
    private val fallbackLatencyFrames: Long,
    private val stopFlag: AtomicBoolean,
    private val writerThread: Thread,
) {
    private val audioTs = AudioTimestamp()
    private val finishedFlag = AtomicBoolean(false)
    private val pausedFlag = AtomicBoolean(false)
    private var pausedFrame = 0
    private var hasDacAnchor = false
    private var anchorFrame = 0L
    private var anchorNano = 0L
    private var loggedSyncMode = false
    private var previous = 0
    private var startNano = 0L

    // Real PICO headset audio-to-visual perception + compositor pipeline offset correction:
    // Advancing visual pose & HUD by +115ms (+95ms earlier than v3.x) eliminates the ~100ms late-hit feel!
    private val displayLeadFrames = (song.sampleRate * 115L) / 1000L

    fun isPaused(): Boolean = pausedFlag.get()

    fun pause() {
        if (pausedFlag.compareAndSet(false, true)) {
            pausedFrame = previous
            hasDacAnchor = false
            runCatching { track.pause() }
            Log.i(LOG_TAG, "Playback paused at sample $pausedFrame")
        }
    }

    fun resume() {
        if (pausedFlag.compareAndSet(true, false)) {
            hasDacAnchor = false
            runCatching { track.play() }
            Log.i(LOG_TAG, "Playback resumed at sample $pausedFrame")
        }
    }

    fun playedFrames(): Int {
        if (finishedFlag.get()) return song.frameCount
        if (pausedFlag.get()) return pausedFrame
        val now = System.nanoTime()
        if (startNano == 0L) startNano = now

        val gotTs = runCatching { track.getTimestamp(audioTs) }.getOrDefault(false)
        if (gotTs && audioTs.framePosition > 0L && audioTs.nanoTime > 0L) {
            val ageNs = now - audioTs.nanoTime
            if (ageNs in -50_000_000L..2_000_000_000L) {
                val liveDac = audioTs.framePosition + ((ageNs.toDouble() * song.sampleRate) / 1_000_000_000.0).roundToLong()
                if (!hasDacAnchor) {
                    hasDacAnchor = true
                    anchorFrame = liveDac
                    anchorNano = now
                    if (!loggedSyncMode) {
                        loggedSyncMode = true
                        val head = track.playbackHeadPosition.toLong() and 0xFFFFFFFFL
                        val pipeMs = ((head - liveDac) * 1000.0 / song.sampleRate)
                        Log.i(LOG_TAG, "AudioTrack DAC timestamp locked (pipeline latency=%.1f ms, displayLead=+115ms)".format(pipeMs))
                    }
                } else {
                    val predicted = anchorFrame + (((now - anchorNano).toDouble() * song.sampleRate) / 1_000_000_000.0).roundToLong()
                    val err = liveDac - predicted
                    anchorFrame = if (abs(err) > song.sampleRate / 25) liveDac else predicted + (err / 4L)
                    anchorNano = now
                }
            }
        }

        val dacFrame: Long = if (hasDacAnchor) {
            anchorFrame + (((now - anchorNano).toDouble() * song.sampleRate) / 1_000_000_000.0).roundToLong()
        } else {
            val head = track.playbackHeadPosition.toLong() and 0xFFFFFFFFL
            if (head > 0L) {
                if (!loggedSyncMode && now - startNano > 600_000_000L) {
                    loggedSyncMode = true
                    Log.i(LOG_TAG, "AudioTrack fallback head clock (latencyComp=${fallbackLatencyFrames * 1000 / song.sampleRate} ms)")
                }
                (head - fallbackLatencyFrames).coerceAtLeast(0L)
            } else {
                0L
            }
        }

        val estimatedFrame = if (dacFrame > 0L) dacFrame + displayLeadFrames else 0L
        if (estimatedFrame >= song.frameCount.toLong()) {
            finishedFlag.set(true)
            return song.frameCount
        }
        previous = maxOf(previous, estimatedFrame.toInt().coerceIn(0, song.frameCount - 1))
        return previous
    }

    fun close() {
        stopFlag.set(true)
        runCatching { track.pause() }
        runCatching { track.flush() }
        runCatching { track.stop() }
        runCatching { writerThread.join(250L) }
        runCatching { track.release() }
        manager.abandonAudioFocusRequest(focus)
    }

    companion object {
        fun start(context: Context, excerpt: Excerpt, interrupted: () -> Unit): ExcerptClock {
            val manager = context.getSystemService(AudioManager::class.java)
            val attr = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_GAME)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                .build()
            val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attr)
                .setOnAudioFocusChangeListener({ if (it < 0) interrupted() }, Handler(Looper.getMainLooper()))
                .build()
            check(manager.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED)

            val format = AudioFormat.Builder()
                .setSampleRate(excerpt.sampleRate)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                .build()
            val minBuf = AudioTrack.getMinBufferSize(
                excerpt.sampleRate,
                AudioFormat.CHANNEL_OUT_STEREO,
                AudioFormat.ENCODING_PCM_16BIT,
            ).coerceAtLeast(4096)
            val bufferBytes = maxOf(minBuf * 2, 16384)
            val track = AudioTrack.Builder()
                .setAudioAttributes(attr)
                .setAudioFormat(format)
                .setBufferSizeInBytes(bufferBytes)
                .setTransferMode(AudioTrack.MODE_STREAM)
                .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
                .build()

            val stopFlag = AtomicBoolean(false)
            val assets = context.assets
            // Estimate fallback latency if HAL timestamp unavailable (typically ~2x output period on emulator/device)
            val outFramesProp = manager.getProperty(AudioManager.PROPERTY_OUTPUT_FRAMES_PER_BUFFER)?.toLongOrNull() ?: 256L
            val fallbackLatencyFrames = (outFramesProp * 3L).coerceIn(512L, 4800L)

            lateinit var clockRef: ExcerptClock
            val writer = Thread({
                Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
                try {
                    assets.open("preview/song.wav").buffered(65536).use { rawStream ->
                        val header = ByteArray(44)
                        var hdrRead = 0
                        while (hdrRead < 44) {
                            val r = rawStream.read(header, hdrRead, 44 - hdrRead)
                            if (r <= 0) break
                            hdrRead += r
                        }
                        val chunk = ByteArray(8192)
                        var started = false
                        var prefill = 0
                        while (!stopFlag.get()) {
                            while (clockRef.pausedFlag.get() && !stopFlag.get()) {
                                Thread.sleep(15L)
                            }
                            if (stopFlag.get()) break
                            val n = rawStream.read(chunk)
                            if (n <= 0) break
                            var off = 0
                            while (off < n && !stopFlag.get()) {
                                if (clockRef.pausedFlag.get()) {
                                    Thread.sleep(15L)
                                    continue
                                }
                                val written = track.write(chunk, off, n - off, AudioTrack.WRITE_BLOCKING)
                                if (written <= 0) break
                                off += written
                                prefill += written
                                if (!started && prefill >= minBuf && !clockRef.pausedFlag.get()) {
                                    track.play()
                                    started = true
                                }
                            }
                        }
                        if (!started && !stopFlag.get()) {
                            track.play()
                        }
                        // Wait cleanly until AudioTrack drains the final audio frames before signaling completion
                        val targetFrames = excerpt.frameCount.toLong()
                        while (!stopFlag.get()) {
                            val head = track.playbackHeadPosition.toLong() and 0xFFFFFFFFL
                            if (head >= targetFrames - 240L) {
                                clockRef.finishedFlag.set(true)
                                break
                            }
                            Thread.sleep(16L)
                        }
                    }
                } catch (e: Exception) {
                    if (!stopFlag.get()) {
                        Log.e(LOG_TAG, "AudioTrack streaming failed", e)
                        Handler(Looper.getMainLooper()).post { interrupted() }
                    }
                }
            }, "AutoMusicXR-AudioTrack").apply { isDaemon = true }

            clockRef = ExcerptClock(track, manager, focus, excerpt, fallbackLatencyFrames, stopFlag, writer)
            writer.start()
            return clockRef
        }
    }
}
