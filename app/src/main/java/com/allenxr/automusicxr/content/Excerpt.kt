package com.allenxr.automusicxr.content

import android.content.Context
import android.content.res.AssetManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import com.pico.spatial.core.math.Quat
import org.json.JSONObject
import java.io.DataInputStream
import java.security.MessageDigest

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

internal class Excerpt private constructor(
    val sampleRate: Int,
    val frameCount: Int,
    val cityTileSpan: Float,
    val meshes: Set<String>,
    val landings: List<Int>,
    val takeoffs: List<Int>,
    val beats: List<Int>,
    val stuntImpacts: List<Int>,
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

            val tileSpan = track.optDouble("cityTileSpan", 230.0).toFloat()
            return Excerpt(rate, frames, tileSpan, meshes, landings, takeoffs, beats, impacts, poses)
        }
    }
}

private const val VISUAL_LEAD_US = 12_000L

internal class ExcerptClock private constructor(
    private val player: MediaPlayer,
    private val manager: AudioManager,
    private val focus: AudioFocusRequest,
    private val song: Excerpt,
) {
    private var finished = false
    private var previous = 0

    fun playedFrames(): Int {
        if (finished) return song.frameCount
        val stamp = player.timestamp
        val rawUs = if (stamp != null && stamp.mediaClockRate > 0f) {
            stamp.anchorMediaTimeUs + ((System.nanoTime() - stamp.anchorSytemNanoTime) * stamp.mediaClockRate / 1000).toLong()
        } else {
            player.currentPosition * 1000L
        }
        val us = (rawUs + VISUAL_LEAD_US).coerceAtLeast(0L)
        previous = maxOf(previous, (us * song.sampleRate / 1_000_000L).toInt().coerceIn(0, song.frameCount - 1))
        return previous
    }

    fun close() {
        player.release()
        manager.abandonAudioFocusRequest(focus)
    }

    companion object {
        fun start(context: Context, excerpt: Excerpt, interrupted: () -> Unit): ExcerptClock {
            val manager = context.getSystemService(AudioManager::class.java)
            val attr = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                .build()
            val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attr)
                .setOnAudioFocusChangeListener({ if (it < 0) interrupted() }, Handler(Looper.getMainLooper()))
                .build()
            check(manager.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
            val player = MediaPlayer()
            try {
                player.setAudioAttributes(attr)
                context.assets.openFd("preview/song.wav").use {
                    player.setDataSource(it.fileDescriptor, it.startOffset, it.length)
                }
                player.prepare()
                val clock = ExcerptClock(player, manager, focus, excerpt)
                player.setOnCompletionListener { clock.finished = true }
                player.setOnErrorListener { _, _, _ -> interrupted(); true }
                player.start()
                return clock
            } catch (e: Exception) {
                player.release()
                manager.abandonAudioFocusRequest(focus)
                throw e
            }
        }
    }
}
