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
import org.json.JSONObject
import java.security.MessageDigest

internal data class Pose(
    val sample: Int, val distance: Float, val height: Float, val pitch: Float, val bank: Float
)

internal class Excerpt private constructor(
    val sampleRate: Int,
    val frameCount: Int,
    val pcm: ByteArray,
    val landings: List<Int>,
    private val poses: List<Pose>,
) {
    fun poseAt(frame: Int): Pose {
        val result = poses.binarySearchBy(frame) { it.sample }
        if (result >= 0) return poses[result]
        val upper = (-result - 1).coerceIn(1, poses.lastIndex)
        val a = poses[upper - 1]
        val b = poses[upper]
        val t = (frame - a.sample).toFloat() / (b.sample - a.sample)
        fun lerp(left: Float, right: Float) = left + t * (right - left)
        return Pose(frame, lerp(a.distance, b.distance), lerp(a.height, b.height),
            lerp(a.pitch, b.pitch), lerp(a.bank, b.bank))
    }

    companion object {
        fun load(assets: AssetManager): Excerpt {
            val track = JSONObject(assets.open("preview/track.json").bufferedReader().use { it.readText() })
            val rate = track.getInt("sampleRate")
            val frames = track.getInt("frameCount")
            require(track.getInt("schemaMajor") == 1 && rate == 48_000 && frames > 0)
            val wav = assets.open("preview/song.wav").use { it.readBytes() }
            // The authoring tool emits a canonical 44-byte PCM16 WAV header.
            require(wav.size == 44 + frames * 4 && String(wav, 36, 4, Charsets.US_ASCII) == "data")
            val pcm = wav.copyOfRange(44, wav.size)
            val sha = MessageDigest.getInstance("SHA-256").digest(pcm).joinToString("") { "%02x".format(it) }
            require(sha == track.getString("pcmSha256")) { "Audio and track do not match" }
            val raw = track.getJSONArray("poses")
            val poses = List(raw.length()) { i ->
                val row = raw.getJSONArray(i)
                Pose(row.getInt(0), row.getDouble(1).toFloat(), row.getDouble(2).toFloat(),
                    row.getDouble(3).toFloat(), row.getDouble(4).toFloat())
            }
            require(poses.first().sample == 0 && poses.last().sample == frames &&
                poses.zipWithNext().all { (a, b) -> a.sample < b.sample && a.distance < b.distance })
            val jumps = track.getJSONArray("jumps")
            val landings = List(jumps.length()) { jumps.getJSONArray(it).getInt(1) }
            require(landings.all { it in 1 until frames } && landings.zipWithNext().all { (a, b) -> a < b })
            return Excerpt(rate, frames, pcm, landings, poses)
        }
    }
}

internal class ExcerptClock private constructor(
    private val audio: AudioTrack,
    private val manager: AudioManager,
    private val focus: AudioFocusRequest,
    private val excerpt: Excerpt,
) {
    private val timestamp = AudioTimestamp()
    private var nextProbe = 0L
    private var anchorNanos = 0L
    private var anchorFrame = 0L
    private var previousFrame = 0

    fun playedFrames(): Int {
        val now = System.nanoTime()
        val head = audio.playbackHeadPosition.coerceIn(0, excerpt.frameCount)
        if (now >= nextProbe) {
            if (audio.getTimestamp(timestamp) && timestamp.framePosition > anchorFrame) {
                anchorFrame = timestamp.framePosition
                anchorNanos = timestamp.nanoTime
            }
            nextProbe = now + if (anchorNanos == 0L) 40_000_000L else 2_000_000_000L
        }
        val frame = if (anchorNanos == 0L || head == excerpt.frameCount) {
            head
        } else {
            val predicted = anchorFrame + (now - anchorNanos) * excerpt.sampleRate / 1_000_000_000L
            predicted.coerceIn((head - 4_800).coerceAtLeast(0).toLong(),
                (head + 960).toLong()).coerceAtMost(excerpt.frameCount.toLong()).toInt()
        }
        previousFrame = maxOf(previousFrame, frame)
        return previousFrame
    }

    fun close() {
        audio.release()
        manager.abandonAudioFocusRequest(focus)
    }

    companion object {
        fun start(context: Context, excerpt: Excerpt, interrupted: () -> Unit): ExcerptClock {
            val manager = context.getSystemService(AudioManager::class.java)
            val attributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build()
            val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attributes)
                .setOnAudioFocusChangeListener({ if (it < 0) interrupted() }, Handler(Looper.getMainLooper()))
                .build()
            check(manager.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
            var track: AudioTrack? = null
            try {
                val audio = AudioTrack.Builder().setAudioAttributes(attributes)
                    .setAudioFormat(AudioFormat.Builder().setSampleRate(excerpt.sampleRate)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
                    .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(excerpt.pcm.size)
                    .build()
                track = audio
                check(audio.write(excerpt.pcm, 0, excerpt.pcm.size) == excerpt.pcm.size)
                audio.play()
                return ExcerptClock(audio, manager, focus, excerpt)
            } catch (e: Exception) {
                track?.release()
                manager.abandonAudioFocusRequest(focus)
                throw e
            }
        }
    }
}
