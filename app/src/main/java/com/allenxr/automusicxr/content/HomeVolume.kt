package com.allenxr.automusicxr.content

import android.util.Log
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pico.spatial.ui.design.Button
import com.pico.spatial.ui.design.Text
import com.pico.spatial.ui.foundation.content.SpatialView
import com.pico.spatial.ui.foundation.effect3d.rotate3D
import com.pico.spatial.ui.foundation.geometry.DpOffset3D
import com.pico.spatial.ui.foundation.geometry.NormalizedPoint3D
import com.pico.spatial.ui.foundation.geometry.RotationAxis3D
import com.pico.spatial.ui.foundation.layout.zOffset
import com.pico.spatial.ui.foundation.material.backgroundMaterial
import com.pico.spatial.ui.foundation.window.Augment
import com.pico.spatial.ui.foundation.window.AugmentContentAlignment
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

internal const val LOG_TAG = "AutoMusicXR"
private const val HOME_TITLE = "卡点音乐飞车"
private const val HOME_SUBTITLE = "该游戏无需操作，欣赏视觉与音乐的卡点即可。"

@Composable
fun HomeVolume() {
    val context = LocalContext.current
    var requested by remember { mutableStateOf(false) }
    var excerpt by remember { mutableStateOf<Excerpt?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(requested) {
        if (!requested) return@LaunchedEffect
        try {
            val loadedEx = withContext(Dispatchers.IO) {
                Excerpt.load(context.assets)
            }
            excerpt = loadedEx
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.e(LOG_TAG, "Cannot load excerpt", e)
            error = "曲包读取失败，请重新安装包含音乐的预览包。"
            requested = false
        }
    }

    val loaded = excerpt
    if (requested && loaded != null) {
        RacePlayback(loaded) { reason ->
            error = reason
            excerpt = null
            requested = false
        }
    } else {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            SongPanel(
                loading = requested,
                error = error,
                onStart = {
                    error = null
                    requested = true
                },
                onCancel = { requested = false }
            )
        }
    }
}

@Composable
private fun SongPanel(loading: Boolean, error: String?, onStart: () -> Unit, onCancel: () -> Unit) {
    Column(
        modifier = Modifier
            .zOffset { 380.dp.toPx() }
            .width(780.dp)
            .height(460.dp)
            .clip(RoundedCornerShape(44.dp))
            .backgroundMaterial()
            .padding(horizontal = 64.dp, vertical = 56.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(36.dp, Alignment.CenterVertically),
    ) {
        // design-style: user-requested large black title on SpatialUI glass panel
        Text(
            text = HOME_TITLE,
            color = Color(0xFF111111),
            fontSize = 60.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = HOME_SUBTITLE,
            color = Color(0xFF222222),
            fontSize = 24.sp,
            fontWeight = FontWeight.Medium,
        )
        if (error != null) {
            Text(text = error, color = Color(0xFF222222), fontSize = 20.sp)
        }
        if (loading) {
            Text(text = "正在准备赛车和音乐…", color = Color(0xFF222222), fontSize = 22.sp)
            Button(
                modifier = Modifier.width(220.dp).height(64.dp),
                onClick = onCancel,
            ) {
                Text(text = "取消", fontSize = 22.sp)
            }
        } else {
            Button(
                modifier = Modifier.width(280.dp).height(76.dp).testTag("start-race"),
                onClick = onStart,
            ) {
                Text(text = "开始", fontSize = 28.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Composable
private fun RacePlayback(excerpt: Excerpt, onStop: (String?) -> Unit) {
    val context = LocalContext.current
    var scene by remember(excerpt) { mutableStateOf<RaceScene?>(null) }
    var sceneError by remember(excerpt) { mutableStateOf<Exception?>(null) }
    var activeClock by remember(excerpt) { mutableStateOf<ExcerptClock?>(null) }
    var paused by remember(excerpt) { mutableStateOf(false) }
    var frameTick by remember(excerpt) { mutableIntStateOf(0) }

    DisposableEffect(scene) {
        val created = scene
        onDispose {
            created?.destroy()
        }
    }

    LaunchedEffect(sceneError) {
        sceneError?.let {
            Log.e(LOG_TAG, "Cannot construct portal", it)
            onStop("赛车场景加载失败，请重新开始。")
        }
    }
    LaunchedEffect(scene, excerpt) {
        val ready = scene ?: return@LaunchedEffect
        var clock: ExcerptClock? = null
        try {
            frameTick = 0
            ready.draw(excerpt.poseAt(0), 0, excerpt)
            // Allow native SpatialPack mesh/texture uploads to settle so frame 0 renders complete PBR geometry
            delay(500L)
            val active = ExcerptClock.start(context, excerpt) { onStop(null) }
            clock = active
            activeClock = active
            Log.i(LOG_TAG, "Playback started, frames=" + excerpt.frameCount + ", engine=" + excerpt.physicsEngine)
            var jumpIndex = 0
            // Crisp +25ms 3D car micro-anticipation on top of +115ms DAC lead so landings & arches hit dead-on!
            val carLeadSamples = (excerpt.sampleRate * 25L / 1000L).toInt()
            while (true) {
                val frame = withFrameNanos { active.playedFrames() }
                if (!active.isPaused()) {
                    val carFrame = (frame + carLeadSamples).coerceIn(0, excerpt.frameCount)
                    val pose = excerpt.poseAt(carFrame)
                    ready.draw(pose, carFrame, excerpt)
                    frameTick++
                }
                while (jumpIndex < excerpt.landings.size && frame >= excerpt.landings[jumpIndex]) {
                    Log.i(LOG_TAG, "Landing " + (jumpIndex + 1) + " at sample " + excerpt.landings[jumpIndex])
                    jumpIndex++
                }
                if (frame >= excerpt.frameCount) {
                    Log.i(LOG_TAG, "Playback ended")
                    onStop(null)
                    break
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.e(LOG_TAG, "Playback failed", e)
            onStop("播放失败，请重新开始。")
        } finally {
            activeClock = null
            clock?.close()
        }
    }

    Box(Modifier.fillMaxSize()) {
        // Pure unobstructed sky Portal (aligned to Volume Front Z plane!) — Pause/Exit moved to bottom console!
        SpatialView(modifier = Modifier.fillMaxSize(), initial = { content, _ ->
            try {
                scene = RaceScene(excerpt).also { race ->
                    race.roots.forEach { content.addEntity(it) }
                }
            } catch (e: Exception) {
                sceneError = e
            }
        })
    }

    // Unified 3-Zone Bottom XR Console: same Front Z plane as Portal, small see-through gap, gently tilted upward!
    Augment(
        anchor = NormalizedPoint3D.BottomFront,
        alignment = AugmentContentAlignment.TopCenter,
        offset = DpOffset3D(0.dp, 18.dp, 0.dp),
        enableMaterialBackground = false,
        focusable = true,
    ) {
        BottomRaceConsole(
            excerpt = excerpt,
            frameProvider = {
                @Suppress("UNUSED_EXPRESSION")
                frameTick
                activeClock?.playedFrames() ?: 0
            },
            paused = paused,
            onTogglePause = {
                val c = activeClock ?: return@BottomRaceConsole
                if (c.isPaused()) {
                    c.resume()
                    paused = false
                } else {
                    c.pause()
                    paused = true
                }
            },
            onExit = {
                Log.i(LOG_TAG, "Playback exited")
                onStop(null)
            },
            modifier = Modifier
                .width(1480.dp)
                .height(248.dp)
                .rotate3D(
                    degree = -14f,
                    axis = RotationAxis3D.X,
                    pivot = NormalizedPoint3D(0.5f, 0f, 0.5f),
                ),
        )
    }
}
