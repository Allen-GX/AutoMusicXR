package com.allenxr.automusicxr.content

import android.content.Context
import android.content.res.AssetManager
import android.media.*
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.security.MessageDigest

internal data class Pose(val sample: Int, val x: Float, val height: Float, val z: Float,
    val heading: Float, val pitch: Float, val bank: Float, val bodyHeading:Float=heading)

internal class Excerpt private constructor(val sampleRate: Int, val frameCount: Int,
    val landings: List<Int>, val takeoffs: List<Int>, private val poses: List<Pose>) {
    fun poseAt(frame: Int): Pose {
        val pos = frame.coerceIn(0, frameCount)
        val result = poses.binarySearchBy(pos) { it.sample }
        if (result >= 0) return poses[result]
        val b = poses[-result-1]
        val a = poses[-result-2]
        val t = (pos-a.sample).toFloat()/(b.sample-a.sample)
        fun mix(v: Float, w: Float) = v + t*(w-v)
        fun angle(v:Float,w:Float)=v+kotlin.math.atan2(kotlin.math.sin(w-v),kotlin.math.cos(w-v))*t
        return Pose(pos, mix(a.x,b.x), mix(a.height,b.height), mix(a.z,b.z),
            mix(a.heading,b.heading), mix(a.pitch,b.pitch), angle(a.bank,b.bank),angle(a.bodyHeading,b.bodyHeading))
    }
    companion object {
        fun load(assets: AssetManager): Excerpt {
            val track = JSONObject(assets.open("preview/track.json").bufferedReader().use { it.readText() })
            val frames = track.getInt("frameCount")
            val rate = track.getInt("sampleRate")
            require(track.getInt("schemaMajor")==2 && rate==48000 && frames>0)
            val digest = MessageDigest.getInstance("SHA-256")
            assets.open("preview/song.wav").buffered().use { stream ->
                val input = java.io.DataInputStream(stream)
                val header = ByteArray(44)
                input.readFully(header)
                require(String(header,36,4,Charsets.US_ASCII)=="data")
                val buffer=ByteArray(65536)
                var count=0L
                while (true) {
                    val n=input.read(buffer)
                    if (n<0) break
                    digest.update(buffer,0,n)
                    count+=n
                }
                require(count==frames*4L)
            }
            require(digest.digest().joinToString("") { "%02x".format(it) }==track.getString("pcmSha256"))
            val rows=track.getJSONArray("poses")
            val poses=List(rows.length()) { i ->
                val row=rows.getJSONArray(i)
                fun v(j:Int)=row.getDouble(j).toFloat()
                Pose(row.getInt(0),v(1),v(2),v(3),v(4),v(5),v(6),if(row.length()>7) v(7) else v(4))
            }
            require(poses.first().sample==0 && poses.last().sample==frames &&
                poses.zipWithNext().all { (a,b)-> a.sample<b.sample })
            val jumps=track.getJSONArray("jumps")
            return Excerpt(rate,frames,List(jumps.length()){jumps.getJSONArray(it).getInt(1)},
                List(jumps.length()){jumps.getJSONArray(it).getInt(0)},poses)
        }
    }
}

// MediaPlayer streams the uncompressed asset range; position comes from its media clock.
internal class ExcerptClock private constructor(private val player: MediaPlayer,
    private val manager: AudioManager, private val focus: AudioFocusRequest, private val song: Excerpt) {
    private var finished=false
    private var previous=0
    fun playedFrames(): Int {
        if (finished) return song.frameCount
        val stamp=player.timestamp
        val us = if(stamp!=null && stamp.mediaClockRate>0f) {
            stamp.anchorMediaTimeUs + ((System.nanoTime()-stamp.anchorSytemNanoTime)*stamp.mediaClockRate/1000).toLong()
        } else player.currentPosition*1000L
        previous=maxOf(previous,(us*song.sampleRate/1_000_000).toInt().coerceIn(0,song.frameCount-1))
        return previous
    }
    fun close() {
        player.release()
        manager.abandonAudioFocusRequest(focus)
    }
    companion object {
        fun start(context: Context, excerpt: Excerpt, interrupted: () -> Unit): ExcerptClock {
            val manager=context.getSystemService(AudioManager::class.java)
            val attr=AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build()
            val focus=AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN).setAudioAttributes(attr)
                .setOnAudioFocusChangeListener({if(it<0) interrupted()},Handler(Looper.getMainLooper())).build()
            check(manager.requestAudioFocus(focus)==AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
            val player=MediaPlayer()
            try {
                player.setAudioAttributes(attr)
                context.assets.openFd("preview/song.wav").use {
                    player.setDataSource(it.fileDescriptor,it.startOffset,it.length)
                }
                player.prepare()
                val clock=ExcerptClock(player,manager,focus,excerpt)
                player.setOnCompletionListener { clock.finished=true }
                player.setOnErrorListener { _,_,_-> interrupted(); true }
                player.start()
                return clock
            } catch (e:Exception) {
                player.release()
                manager.abandonAudioFocusRequest(focus)
                throw e
            }
        }
    }
}
