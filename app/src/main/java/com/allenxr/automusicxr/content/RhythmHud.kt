package com.allenxr.automusicxr.content

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.unit.dp
import com.pico.spatial.ui.foundation.layout.zOffset
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.sin

/**
 * In-game 3-Lane Rhythm Overlay (Drum / Lyric Char / Calibrated User Mark) +
 * Bilibili/YouTube EDM-style surround beat-reactive visual effects.
 *
 * Uses a single lightweight Canvas with pre-allocated Paint objects for silky 72 Hz rendering.
 */
@Composable
internal fun RhythmHudOverlay(
    excerpt: Excerpt,
    frameProvider: () -> Int,
    modifier: Modifier = Modifier,
) {
    val labelPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.LEFT
            typeface = Typeface.DEFAULT_BOLD
            color = android.graphics.Color.argb(215, 203, 213, 225)
        }
    }
    val nodeTextPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.CENTER
            typeface = Typeface.DEFAULT_BOLD
        }
    }
    val lyricActivePaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.CENTER
            typeface = Typeface.DEFAULT_BOLD
        }
    }
    val dashedEffect = remember { PathEffect.dashPathEffect(floatArrayOf(8f, 6f), 0f) }
    val diamondPath = remember { Path() }

    Canvas(
        modifier = modifier
            .fillMaxSize()
            .zOffset { 340.dp.toPx() }
    ) {
        val frame = frameProvider()
        val sr = excerpt.sampleRate.toFloat()
        val tSec = frame / sr
        val w = size.width
        val h = size.height
        if (w <= 1f || h <= 1f) return@Canvas

        // Compute Mark beat pulse & energy envelope (Bilibili / YouTube EDM rhythm visualizer feel!)
        val lastMark = excerpt.latestMark(frame)
        val sinceMark = if (lastMark != null) ((frame - lastMark.sample).coerceAtLeast(0)) / sr else 5f
        val markTier = lastMark?.tier ?: 1
        val tierBoost = when (markTier) {
            3 -> 1.45f  // DROP explosion
            2 -> 1.15f  // 王炸 (重 + 黄底字)
            else -> 0.85f
        }
        val markPulse = if (sinceMark < 0.55f) exp(-sinceMark * 7.2f) * tierBoost else 0f
        val markAlpha = markPulse.coerceIn(0f, 1f)
        val env = excerpt.envAt(frame)

        // Primary beat accent color by tier: Tier 3 = Gold-Flame, Tier 2 = Gold-Magenta, Tier 1 = Magenta-Cyan
        val fxColor = when (markTier) {
            3 -> Color(0xFFFFB800)
            2 -> Color(0xFFF43F97)
            else -> Color(0xFF38BDF8)
        }
        val fxSecondary = when (markTier) {
            3 -> Color(0xFFFF3D77)
            2 -> Color(0xFFFBBF24)
            else -> Color(0xFFE879F9)
        }

        // =====================================================================
        // 1. SURROUND EDGE BEAT GLOW & SIDE AUDIO SPECTRUM BARS (B站/YT 纯音乐节奏画面)
        // =====================================================================
        if (markAlpha > 0.02f) {
            val edgeThick = h * (0.065f + 0.055f * markAlpha)
            // Top edge glow
            drawRect(
                brush = Brush.verticalGradient(
                    colors = listOf(fxColor.copy(alpha = 0.42f * markAlpha), Color.Transparent),
                    startY = 0f,
                    endY = edgeThick,
                ),
                topLeft = Offset.Zero,
                size = Size(w, edgeThick),
            )
            // Left & Right side edge pulse blooms
            val sideW = w * (0.06f + 0.055f * markAlpha)
            drawRect(
                brush = Brush.horizontalGradient(
                    colors = listOf(fxSecondary.copy(alpha = 0.40f * markAlpha), Color.Transparent),
                    startX = 0f,
                    endX = sideW,
                ),
                topLeft = Offset.Zero,
                size = Size(sideW, h),
            )
            drawRect(
                brush = Brush.horizontalGradient(
                    colors = listOf(Color.Transparent, fxSecondary.copy(alpha = 0.40f * markAlpha)),
                    startX = w - sideW,
                    endX = w,
                ),
                topLeft = Offset(w - sideW, 0f),
                size = Size(sideW, h),
            )
            // Crisp neon outer border flash on Tier 2/3 hits
            if (markTier >= 2) {
                val inset = 6f
                drawRoundRect(
                    color = fxColor.copy(alpha = 0.65f * markAlpha),
                    topLeft = Offset(inset, inset),
                    size = Size(w - inset * 2f, h - inset * 2f),
                    cornerRadius = CornerRadius(24f, 24f),
                    style = Stroke(width = 3f + 4f * markAlpha),
                )
            }
        }

        // Symmetrical Left & Right Vertical Audio-Spectrum Equalizer Bars (alive with songEnv + markPulse!)
        val barCount = 16
        val eqTop = h * 0.14f
        val eqBottom = h * 0.72f
        val eqSpan = eqBottom - eqTop
        val barPitch = eqSpan / barCount
        val barH = barPitch * 0.56f
        val maxBarLen = w * 0.062f
        for (i in 0 until barCount) {
            val normPos = i.toFloat() / (barCount - 1)
            val bell = sin(normPos * PI.toFloat())
            // Deterministic lively multi-band wave driven by songEnv + Mark hit surge
            val wave = 0.52f + 0.48f * sin(tSec * (6.2f + i * 0.55f) + i * 1.15f)
            val level = (0.14f + 0.55f * env * wave + 0.62f * markAlpha * (0.5f + 0.5f * bell))
                .coerceIn(0.08f, 1.15f) * (0.45f + 0.55f * bell)
            val len = maxBarLen * level
            val y = eqTop + i * barPitch
            val barColor = if (markAlpha > 0.25f && markTier >= 2) {
                Color(
                    red = (0.98f * markAlpha + 0.22f * (1f - markAlpha)).coerceIn(0f, 1f),
                    green = (0.42f * markAlpha + 0.78f * (1f - markAlpha)).coerceIn(0f, 1f),
                    blue = (0.64f * markAlpha + 0.96f * (1f - markAlpha)).coerceIn(0f, 1f),
                    alpha = 0.52f + 0.42f * markAlpha,
                )
            } else {
                Color(0xFF38BDF8).copy(alpha = 0.34f + 0.42f * level.coerceAtMost(1f))
            }
            // Left bar
            drawRoundRect(
                color = barColor,
                topLeft = Offset(14f, y),
                size = Size(len, barH),
                cornerRadius = CornerRadius(barH * 0.5f, barH * 0.5f),
            )
            // Right mirrored bar
            drawRoundRect(
                color = barColor,
                topLeft = Offset(w - 14f - len, y),
                size = Size(len, barH),
                cornerRadius = CornerRadius(barH * 0.5f, barH * 0.5f),
            )
        }

        // =====================================================================
        // 2. BOTTOM 3-LANE SCROLLING RHYTHM TRACK HUD (鼓点 / 歌词字 / 校准 Mark)
        // =====================================================================
        val hudW = w * 0.86f
        val hudH = (h * 0.235f).coerceIn(148f, 224f)
        val hudX = (w - hudW) * 0.5f
        val hudY = h - hudH - h * 0.022f

        // Translucent dark rhythm panel backdrop
        drawRoundRect(
            color = Color(0xC2090E1B),
            topLeft = Offset(hudX, hudY),
            size = Size(hudW, hudH),
            cornerRadius = CornerRadius(18f, 18f),
        )
        drawRoundRect(
            color = if (markAlpha > 0.2f) fxColor.copy(alpha = 0.35f + 0.45f * markAlpha) else Color(0x33FFFFFF),
            topLeft = Offset(hudX, hudY),
            size = Size(hudW, hudH),
            cornerRadius = CornerRadius(18f, 18f),
            style = Stroke(width = if (markAlpha > 0.2f) 2.2f else 1.2f),
        )

        // Sub-layout inside HUD:
        // Top 22%: Live Karaoke Lyric Strip
        // Bottom 78%: 3 horizontal lanes (Drum, Lyric Chars, Calibrated Marks)
        val lyricStripH = hudH * 0.23f
        val lanesTop = hudY + lyricStripH
        val lanesH = hudH - lyricStripH - 8f
        val laneH = lanesH / 3f

        val lane1Y = lanesTop + laneH * 0.5f
        val lane2Y = lanesTop + laneH * 1.5f
        val lane3Y = lanesTop + laneH * 2.5f

        // Subtle alternating lane tints
        drawRect(Color(0x10FFFFFF), Offset(hudX + 8f, lanesTop), Size(hudW - 16f, laneH - 2f))
        drawRect(Color(0x0A34D399), Offset(hudX + 8f, lanesTop + laneH), Size(hudW - 16f, laneH - 2f))
        drawRect(Color(0x16F43F97), Offset(hudX + 8f, lanesTop + laneH * 2f), Size(hudW - 16f, laneH - 2f))

        // Timeline window: 5.2 seconds wide, judgement line at 24% from left of HUD
        val trackLeft = hudX + 66f
        val trackRight = hudX + hudW - 14f
        val trackW = (trackRight - trackLeft).coerceAtLeast(100f)
        val hitX = trackLeft + trackW * 0.22f
        val windowSec = 5.0f
        val pxPerSec = trackW / windowSec
        val tMin = tSec - (hitX - trackLeft) / pxPerSec
        val tMax = tSec + (trackRight - hitX) / pxPerSec
        val sMin = (tMin * sr).toInt()
        val sMax = (tMax * sr).toInt()

        // Lane row labels on left
        drawIntoCanvas { canvas ->
            val nc = canvas.nativeCanvas
            labelPaint.textSize = (laneH * 0.34f).coerceIn(11f, 16f)
            labelPaint.color = android.graphics.Color.argb(220, 252, 165, 165)
            nc.drawText("鼓点", hudX + 14f, lane1Y + labelPaint.textSize * 0.36f, labelPaint)
            labelPaint.color = android.graphics.Color.argb(220, 110, 231, 183)
            nc.drawText("歌词", hudX + 14f, lane2Y + labelPaint.textSize * 0.36f, labelPaint)
            labelPaint.color = android.graphics.Color.argb(240, 249, 168, 212)
            nc.drawText("Mark", hudX + 12f, lane3Y + labelPaint.textSize * 0.36f, labelPaint)
        }

        // Draw vertical Mark alignment dashed beams first (behind dots)
        val mStart = lowerBoundMarks(excerpt.userMarks, sMin)
        for (i in mStart until excerpt.userMarks.size) {
            val m = excerpt.userMarks[i]
            if (m.sample > sMax) break
            val x = hitX + ((m.sample - frame) / sr) * pxPerSec
            val beamColor = when (m.tier) {
                3 -> Color(0xB8FFB800)
                2 -> Color(0x9EF43F97)
                else -> Color(0x70F472B6)
            }
            drawLine(
                color = beamColor,
                start = Offset(x, lanesTop + 2f),
                end = Offset(x, lane3Y),
                strokeWidth = if (m.tier >= 2) 2.2f else 1.5f,
                pathEffect = dashedEffect,
            )
        }

        // --- LANE 1: DRUMS (爆 / 重 / 咚 / 哒) ---
        val dStart = lowerBoundDrums(excerpt.rhythmDrums, sMin)
        val baseDrumR = (laneH * 0.30f).coerceIn(7f, 13f)
        for (i in dStart until excerpt.rhythmDrums.size) {
            val d = excerpt.rhythmDrums[i]
            if (d.sample > sMax) break
            val x = hitX + ((d.sample - frame) / sr) * pxPerSec
            val near = abs(d.sample - frame) < (0.065f * sr)
            val color: Color
            val r: Float
            val lbl: String
            when (d.kind) {
                2 -> { color = Color(0xFFFFB800); r = baseDrumR * 1.25f; lbl = "爆" }
                1 -> { color = Color(0xFFFF4D4F); r = baseDrumR * 1.05f; lbl = "重" }
                0 -> { color = Color(0xFFFB7185); r = baseDrumR * 0.85f; lbl = "咚" }
                3 -> { color = Color(0xFF22D3EE); r = baseDrumR * 0.92f; lbl = "哒" }
                else -> { color = Color(0xFF67E8F9); r = baseDrumR * 0.62f; lbl = "" }
            }
            val cy = if (d.kind >= 3) lane1Y - laneH * 0.12f else lane1Y + laneH * 0.08f
            if (near) {
                drawCircle(color.copy(alpha = 0.36f), radius = r + 7f, center = Offset(x, cy))
            }
            drawCircle(color, radius = if (near) r + 1.8f else r, center = Offset(x, cy))
            if (lbl.isNotEmpty()) {
                drawIntoCanvas { canvas ->
                    nodeTextPaint.textSize = r * 1.18f
                    nodeTextPaint.color = if (d.kind == 2 || d.kind == 3) 0xFF090E1B.toInt() else 0xFFFFFFFF.toInt()
                    canvas.nativeCanvas.drawText(lbl, x, cy + nodeTextPaint.textSize * 0.35f, nodeTextPaint)
                }
            }
        }

        // --- LANE 2: LYRIC CHARACTERS (黄底重字 / 绿底普通字) ---
        val cStart = lowerBoundChars(excerpt.rhythmChars, sMin)
        val baseCharR = (laneH * 0.31f).coerceIn(8f, 14f)
        for (i in cStart until excerpt.rhythmChars.size) {
            val c = excerpt.rhythmChars[i]
            if (c.sample > sMax) break
            val x = hitX + ((c.sample - frame) / sr) * pxPerSec
            val near = abs(c.sample - frame) < (0.075f * sr)
            val color = if (c.accent) Color(0xFFFBBF24) else Color(0xFF34D399)
            val r = if (c.accent) baseCharR * 1.12f else baseCharR * 0.88f
            val cy = if (c.accent) lane2Y - laneH * 0.06f else lane2Y + laneH * 0.08f
            if (near) {
                drawCircle(color.copy(alpha = 0.40f), radius = r + 7f, center = Offset(x, cy))
            }
            drawCircle(color, radius = if (near) r + 2.2f else r, center = Offset(x, cy))
            drawIntoCanvas { canvas ->
                nodeTextPaint.textSize = r * 1.18f
                nodeTextPaint.color = 0xFF090E1B.toInt()
                canvas.nativeCanvas.drawText(c.ch, x, cy + nodeTextPaint.textSize * 0.36f, nodeTextPaint)
            }
        }

        // --- LANE 3: CALIBRATED USER MARKS (★ 粉金菱形 + 判定线爆闪波纹) ---
        val baseMarkR = (laneH * 0.34f).coerceIn(9f, 15f)
        for (i in mStart until excerpt.userMarks.size) {
            val m = excerpt.userMarks[i]
            if (m.sample > sMax) break
            val x = hitX + ((m.sample - frame) / sr) * pxPerSec
            val near = abs(m.sample - frame) < (0.085f * sr)
            val r = (if (m.tier == 3) baseMarkR * 1.22f else if (m.tier == 2) baseMarkR * 1.08f else baseMarkR * 0.92f) +
                if (near) 2.5f else 0f
            val fillCol = when (m.tier) {
                3 -> Color(0xFFFFB800)
                2 -> Color(0xFFF43F97)
                else -> Color(0xFFEC4899)
            }
            if (near) {
                drawCircle(fillCol.copy(alpha = 0.45f), radius = r + 9f, center = Offset(x, lane3Y))
            }
            diamondPath.reset()
            diamondPath.moveTo(x, lane3Y - r)
            diamondPath.lineTo(x + r, lane3Y)
            diamondPath.lineTo(x, lane3Y + r)
            diamondPath.lineTo(x - r, lane3Y)
            diamondPath.close()
            drawPath(diamondPath, color = fillCol)
            drawPath(diamondPath, color = Color.White, style = Stroke(width = 1.6f))
            drawIntoCanvas { canvas ->
                nodeTextPaint.textSize = r * 0.95f
                nodeTextPaint.color = if (m.tier == 3) 0xFF090E1B.toInt() else 0xFFFFFFFF.toInt()
                canvas.nativeCanvas.drawText("★", x, lane3Y + nodeTextPaint.textSize * 0.36f, nodeTextPaint)
            }
        }

        // Expanding beat shockwave rings RIGHT at the judgement line when a Mark triggers!
        if (sinceMark < 0.36f) {
            val prog = sinceMark / 0.36f
            val ringR = 14f + prog * (laneH * 2.1f) * tierBoost
            val ringA = (1f - prog) * 0.85f
            drawCircle(
                color = fxColor.copy(alpha = ringA),
                radius = ringR,
                center = Offset(hitX, lane3Y),
                style = Stroke(width = (4.5f - prog * 3.2f).coerceAtLeast(1f)),
            )
            if (markTier >= 2) {
                drawCircle(
                    color = fxSecondary.copy(alpha = ringA * 0.75f),
                    radius = ringR * 0.65f,
                    center = Offset(hitX, lane1Y),
                    style = Stroke(width = 2.6f * (1f - prog) + 0.8f),
                )
            }
        }

        // Crisp white vertical Judgement Line
        drawLine(
            color = if (markAlpha > 0.25f) fxColor else Color.White,
            start = Offset(hitX, lanesTop - 3f),
            end = Offset(hitX, hudY + hudH - 4f),
            strokeWidth = 2.6f + 1.8f * markAlpha,
        )

        // --- LIVE KARAOKE LYRIC LINE (Top strip of HUD) ---
        val curLine = findActiveLine(excerpt.rhythmLines, frame, sr)
        drawIntoCanvas { canvas ->
            val nc = canvas.nativeCanvas
            val textY = hudY + lyricStripH * 0.68f
            val baseFont = (lyricStripH * 0.56f).coerceIn(15f, 26f)
            if (curLine == null) {
                lyricActivePaint.textSize = baseFont * 0.84f
                lyricActivePaint.color = android.graphics.Color.argb(190, 148, 163, 184)
                nc.drawText("♪ 节奏律动段 · 欣赏鼓点与飞车卡点 ♪", hudX + hudW * 0.5f, textY, lyricActivePaint)
            } else {
                val count = curLine.charCount.coerceAtLeast(1)
                val step = (baseFont * 1.18f).coerceAtMost((hudW - 40f) / count)
                val startX = hudX + hudW * 0.5f - (count - 1) * step * 0.5f
                for (k in 0 until count) {
                    val idx = curLine.firstCharIdx + k
                    if (idx !in excerpt.rhythmChars.indices) continue
                    val ch = excerpt.rhythmChars[idx]
                    val nextSample = if (k + 1 < count && idx + 1 < excerpt.rhythmChars.size) {
                        excerpt.rhythmChars[idx + 1].sample
                    } else {
                        curLine.endSample
                    }
                    val isActive = frame >= ch.sample - (0.015f * sr).toInt() &&
                        frame < minOf(nextSample - (0.01f * sr).toInt(), ch.sample + (0.45f * sr).toInt())
                    val isPast = frame >= ch.sample
                    lyricActivePaint.textSize = if (isActive) baseFont * 1.24f else baseFont
                    lyricActivePaint.color = when {
                        isActive && ch.accent -> 0xFFFEF08A.toInt()
                        isActive -> 0xFF6EE7B7.toInt()
                        isPast -> 0xFFE2E8F0.toInt()
                        else -> 0xFF64748B.toInt()
                    }
                    nc.drawText(ch.ch, startX + k * step, textY, lyricActivePaint)
                }
            }
        }
    }
}

private fun lowerBoundDrums(list: List<DrumEvent>, target: Int): Int {
    var lo = 0
    var hi = list.size
    while (lo < hi) {
        val mid = (lo + hi) ushr 1
        if (list[mid].sample < target) lo = mid + 1 else hi = mid
    }
    return lo
}

private fun lowerBoundChars(list: List<LyricCharEvent>, target: Int): Int {
    var lo = 0
    var hi = list.size
    while (lo < hi) {
        val mid = (lo + hi) ushr 1
        if (list[mid].sample < target) lo = mid + 1 else hi = mid
    }
    return lo
}

private fun lowerBoundMarks(list: List<UserMarkEvent>, target: Int): Int {
    var lo = 0
    var hi = list.size
    while (lo < hi) {
        val mid = (lo + hi) ushr 1
        if (list[mid].sample < target) lo = mid + 1 else hi = mid
    }
    return lo
}

private fun findActiveLine(lines: List<LyricLineEvent>, frame: Int, sr: Float): LyricLineEvent? {
    val lead = (0.14f * sr).toInt()
    val tail = (0.30f * sr).toInt()
    for (ln in lines) {
        if (frame >= ln.startSample - lead && frame <= ln.endSample + tail) return ln
        if (ln.startSample - lead > frame) break
    }
    return null
}
