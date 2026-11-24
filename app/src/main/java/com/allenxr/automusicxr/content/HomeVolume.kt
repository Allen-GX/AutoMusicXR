package com.allenxr.automusicxr.content

import android.util.Log
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import com.pico.spatial.ui.design.Button
import com.pico.spatial.ui.design.Text
import com.pico.spatial.ui.foundation.content.SpatialView
import com.pico.spatial.ui.foundation.layout.zOffset
import com.pico.spatial.ui.foundation.material.backgroundMaterial
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal const val LOG_TAG = "AutoMusicXR"
private const val SONG_TITLE = "《与天齐》DJ版"

@Composable
fun HomeVolume() {
    val context = LocalContext.current
    var requested by remember { mutableStateOf(false) }
    var excerpt by remember { mutableStateOf<Excerpt?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(requested) {
        if (!requested) return@LaunchedEffect
        try {
            excerpt = withContext(Dispatchers.IO) { Excerpt.load(context.assets) }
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
    var expanded by rememberSaveable { mutableStateOf(false) }
    Column(
        modifier = Modifier.width(490.dp)
            .clip(RoundedCornerShape(32.dp))
            .backgroundMaterial()
            .padding(36.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp)
    ) {
        Text("AutoMusicXR")
        Button(
            modifier = Modifier.fillMaxWidth().testTag("song-picker").semantics {
                stateDescription = if (expanded) "已展开" else "已收起"
            },
            enabled = !loading,
            onClick = { expanded = !expanded }
        ) { Text("选歌  ▾") }
        if (expanded) Button(modifier = Modifier.fillMaxWidth(), onClick = { expanded = false }) {
            Text(SONG_TITLE)
        } else {
            Text(SONG_TITLE)
        }
        if (error != null) Text(error)
        if (loading) {
            Text("正在准备赛车和音乐")
            Button(onClick = onCancel) { Text("取消") }
        } else {
            Button(modifier = Modifier.fillMaxWidth().testTag("start-race"), onClick = onStart) {
                Text("开始")
            }
        }
    }
}

@Composable
private fun RacePlayback(excerpt: Excerpt, onStop: (String?) -> Unit) {
    val context = LocalContext.current
    var scene by remember(excerpt) { mutableStateOf<RaceScene?>(null) }
    var sceneError by remember(excerpt) { mutableStateOf<Exception?>(null) }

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
            ready.draw(excerpt.poseAt(0), 0, excerpt)
            val active = ExcerptClock.start(context, excerpt) { onStop(null) }
            clock = active
            Log.i(LOG_TAG, "Playback started, frames=" + excerpt.frameCount)
            var jumpIndex = 0
            while (true) {
                val frame = withFrameNanos { active.playedFrames() }
                ready.draw(excerpt.poseAt(frame), frame, excerpt)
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
            clock?.close()
        }
    }

    Box(Modifier.fillMaxSize()) {
        SpatialView(modifier = Modifier.fillMaxSize(), initial = { content, _ ->
            try {
                scene = RaceScene().also { race ->
                    race.roots.forEach { content.addEntity(it) }
                }
            } catch (e: Exception) {
                sceneError = e
            }
        })
        Button(
            modifier = Modifier.align(Alignment.TopStart).padding(52.dp)
                .zOffset { 380.dp.toPx() }.width(130.dp).testTag("exit-race"),
            onClick = {
                Log.i(LOG_TAG, "Playback exited")
                onStop(null)
            }
        ) { Text("退出") }
    }
}
