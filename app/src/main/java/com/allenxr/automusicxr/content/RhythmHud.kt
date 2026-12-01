package com.allenxr.automusicxr.content

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pico.spatial.ui.design.Button
import com.pico.spatial.ui.design.Text
import kotlin.math.abs
import kotlin.math.exp

/**
 * Unified 3-Zone Bottom XR Console Panel (strictly narrower than the Portal window):
 *  - Left Zone   : Song title, artist, live gradient progress bar & elapsed/total timestamp
 *  - Center Zone : 3-Lane Rhythm Chart HUD (Drum / Lyric Char / Calibrated User Mark) + Karaoke line
 *  - Right Zone  : Clean Pause/Resume & Exit spatial controls
 */
@Composable
internal fun BottomRaceConsole(
    excerpt: Excerpt,
    frameProvider: () -> Int,
    paused: Boolean,
    onTogglePause: () -> Unit,
    onExit: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Box(
        modifier = modifier.clip(RoundedCornerShape(28.dp)),
    ) {
        // Unified beat-reactive dark-azure glass backdrop + luminous outer border across all 3 zones
        Canvas(modifier = Modifier.fillMaxSize()) {
            val frame = frameProvider()
            val sr = excerpt.sampleRate.toFloat()
            val w = size.width
            val h = size.height
            if (w <= 1f || h <= 1f) return@Canvas
            val u = (h / 248f).coerceAtLeast(0.90f)

            val lastMark = excerpt.latestMark(frame)
            val sinceMark = if (lastMark != null) ((frame - lastMark.sample).coerceAtLeast(0)) / sr else 5f
            val markTier = lastMark?.tier ?: 1
            val tierBoost = when (markTier) {
                3 -> 1.45f
                2 -> 1.18f
                else -> 0.90f
            }
            val markAlpha = (if (sinceMark < 0.36f) exp(-sinceMark * 11.5f) * tierBoost else 0f).coerceIn(0f, 1f)
            val fxColor = when (markTier) {
                3 -> Color(0xFFFFB800)
                2 -> Color(0xFFF43F97)
                else -> Color(0xFF22EEFF)
            }

            drawRoundRect(
                color = Color(0xE80A1C35),
                topLeft = Offset.Zero,
                size = Size(w, h),
                cornerRadius = CornerRadius(28f * u, 28f * u),
            )
            if (markAlpha > 0.08f) {
                drawRoundRect(
                    color = fxColor.copy(alpha = 0.18f * markAlpha * markAlpha),
                    topLeft = Offset.Zero,
                    size = Size(w, h),
                    cornerRadius = CornerRadius(28f * u, 28f * u),
                )
            }
            drawRoundRect(
                color = if (markAlpha > 0.12f) fxColor.copy(alpha = 0.45f + 0.55f * markAlpha) else Color(0x7838BDF8),
                topLeft = Offset(3f * u, 3f * u),
                size = Size(w - 6f * u, h - 6f * u),
                cornerRadius = CornerRadius(25f * u, 25f * u),
                style = Stroke(width = (2.6f + 5.2f * markAlpha) * u),
            )
        }

        Row(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            // --- LEFT ZONE: Song Info & Live Progress Bar ---
            SongProgressZone(
                excerpt = excerpt,
                frameProvider = frameProvider,
                modifier = Modifier
                    .width(268.dp)
                    .fillMaxHeight()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
            )

            // Subtle frosted hairline divider
            Box(
                modifier = Modifier
                    .width(1.5.dp)
                    .fillMaxHeight(0.76f)
                    .background(Color(0x4538BDF8)),
            )

            // --- CENTER ZONE: 3-Lane Rhythm Chart HUD (unchanged core layout) ---
            RhythmHudCard(
                excerpt = excerpt,
                frameProvider = frameProvider,
                drawBackdrop = false,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxHeight()
                    .padding(horizontal = 8.dp),
            )

            // Subtle frosted hairline divider
            Box(
                modifier = Modifier
                    .width(1.5.dp)
                    .fillMaxHeight(0.76f)
                    .background(Color(0x4538BDF8)),
            )

            // --- RIGHT ZONE: Playback Controls (Pause/Resume & Exit) ---
            Column(
                modifier = Modifier
                    .width(236.dp)
                    .fillMaxHeight()
                    .padding(horizontal = 16.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(18.dp, Alignment.CenterVertically),
            ) {
                Button(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(74.dp)
                        .testTag("pause-race"),
                    onClick = onTogglePause,
                ) {
                    Text(
                        text = if (paused) "继续播放" else "暂停",
                        fontSize = 24.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                Button(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(74.dp)
                        .testTag("exit-race"),
                    onClick = onExit,
                ) {
                    Text(
                        text = "退出",
                        fontSize = 24.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
        }
    }
}

@Composable
private fun SongProgressZone(
    excerpt: Excerpt,
    frameProvider: () -> Int,
    modifier: Modifier = Modifier,
) {
    val totalSec = (excerpt.frameCount.toFloat() / excerpt.sampleRate).coerceAtLeast(1f)
    val totalStr = remember(totalSec) { formatMmSs(totalSec) }
    val curFrame = frameProvider()
    val curSec = (curFrame.toFloat() / excerpt.sampleRate).coerceIn(0f, totalSec)
    val progress = (curSec / totalSec).coerceIn(0f, 1f)

    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .background(Color(0x3322D3EE))
                    .padding(horizontal = 10.dp, vertical = 3.dp),
            ) {
                Text(
                    text = "NOW PLAYING",
                    color = Color(0xFF67E8F9),
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            Text(
                text = "与天齐",
                color = Color(0xFFF8FAFC),
                fontSize = 32.sp,
                fontWeight = FontWeight.Bold,
            )
            Text(
                text = "池澜 · DJ冷冰冰",
                color = Color(0xFF94A3B8),
                fontSize = 16.sp,
                fontWeight = FontWeight.Medium,
            )
        }

        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Canvas(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(14.dp),
            ) {
                val barH = 7.dp.toPx()
                val cy = size.height * 0.5f
                val r = barH * 0.5f
                drawRoundRect(
                    color = Color(0x36FFFFFF),
                    topLeft = Offset(0f, cy - r),
                    size = Size(size.width, barH),
                    cornerRadius = CornerRadius(r, r),
                )
                val fillW = (size.width * progress).coerceAtLeast(barH)
                drawRoundRect(
                    brush = Brush.horizontalGradient(
                        listOf(Color(0xFF22D3EE), Color(0xFFF43F97), Color(0xFFFBBF24)),
                    ),
                    topLeft = Offset(0f, cy - r),
                    size = Size(fillW, barH),
                    cornerRadius = CornerRadius(r, r),
                )
                drawCircle(
                    color = Color.White,
                    radius = 6.dp.toPx(),
                    center = Offset((size.width * progress).coerceIn(6.dp.toPx(), size.width - 6.dp.toPx()), cy),
                )
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = formatMmSs(curSec),
                    color = Color(0xFFE2E8F0),
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    text = totalStr,
                    color = Color(0xFF94A3B8),
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
}

private fun formatMmSs(sec: Float): String {
    val s = sec.toInt().coerceAtLeast(0)
    return "%02d:%02d".format(s / 60, s % 60)
}

/**
 * Compact, high-visibility 3-Lane Rhythm Chart HUD (Drum / Lyric Char / Calibrated User Mark).
 */
@Composable
internal fun RhythmHudCard(
    excerpt: Excerpt,
    frameProvider: () -> Int,
    drawBackdrop: Boolean = true,
    modifier: Modifier = Modifier,
) {
    val labelPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textAlign = Paint.Align.LEFT
            typeface = Typeface.DEFAULT_BOLD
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
    val dashedEffect = remember { PathEffect.dashPathEffect(floatArrayOf(9f, 6f), 0f) }
    val diamondPath = remember { Path() }

    Box(
        modifier = modifier
            .clip(RoundedCornerShape(26.dp))
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val frame = frameProvider()
            val sr = excerpt.sampleRate.toFloat()
            val tSec = frame / sr
            val w = size.width
            val h = size.height
            if (w <= 1f || h <= 1f) return@Canvas
            val u = (h / 248f).coerceAtLeast(0.90f)

            val lastMark = excerpt.latestMark(frame)
            val sinceMark = if (lastMark != null) ((frame - lastMark.sample).coerceAtLeast(0)) / sr else 5f
            val markTier = lastMark?.tier ?: 1
            val tierBoost = when (markTier) {
                3 -> 1.45f
                2 -> 1.18f
                else -> 0.90f
            }
            val markPulse = if (sinceMark < 0.36f) exp(-sinceMark * 11.5f) * tierBoost else 0f
            val markAlpha = markPulse.coerceIn(0f, 1f)

            val fxColor = when (markTier) {
                3 -> Color(0xFFFFB800)
                2 -> Color(0xFFF43F97)
                else -> Color(0xFF22EEFF)
            }
            val fxSecondary = when (markTier) {
                3 -> Color(0xFFFF2E88)
                2 -> Color(0xFFFBBF24)
                else -> Color(0xFFE879F9)
            }

            if (drawBackdrop) {
                // Sunlit deep-azure translucent glass toolbar backdrop + crisp Mark pulse border
                drawRoundRect(
                    color = Color(0xE60B1E38),
                    topLeft = Offset.Zero,
                    size = Size(w, h),
                    cornerRadius = CornerRadius(26f * u, 26f * u),
                )
                if (markAlpha > 0.08f) {
                    drawRoundRect(
                        color = fxColor.copy(alpha = 0.22f * markAlpha * markAlpha),
                        topLeft = Offset.Zero,
                        size = Size(w, h),
                        cornerRadius = CornerRadius(26f * u, 26f * u),
                    )
                }
                drawRoundRect(
                    color = if (markAlpha > 0.12f) fxColor.copy(alpha = 0.40f + 0.60f * markAlpha) else Color(0x7038BDF8),
                    topLeft = Offset(3f * u, 3f * u),
                    size = Size(w - 6f * u, h - 6f * u),
                    cornerRadius = CornerRadius(23f * u, 23f * u),
                    style = Stroke(width = (2.4f + 5.5f * markAlpha) * u),
                )
            }

            // Layout inside 50%-width x 340dp card (fully proportional to actual high-DPI canvas px):
            // Top 25%: Huge bold Karaoke Lyric line
            // Bottom 75%: 3 tall, bold horizontal lanes (鼓点 / 歌词 / Mark)
            val lyricH = h * 0.25f
            val lanesTop = lyricH + 6f * u
            val lanesH = h - lanesTop - 12f * u
            val laneH = lanesH / 3f

            val lane1Y = lanesTop + laneH * 0.5f
            val lane2Y = lanesTop + laneH * 1.5f
            val lane3Y = lanesTop + laneH * 2.5f

            val padX = 14f * u
            drawRoundRect(Color(0x18FFFFFF), Offset(padX, lanesTop), Size(w - padX * 2f, laneH - 6f * u), CornerRadius(12f * u, 12f * u))
            drawRoundRect(Color(0x1634D399), Offset(padX, lanesTop + laneH), Size(w - padX * 2f, laneH - 6f * u), CornerRadius(12f * u, 12f * u))
            drawRoundRect(Color(0x20F43F97), Offset(padX, lanesTop + laneH * 2f), Size(w - padX * 2f, laneH - 6f * u), CornerRadius(12f * u, 12f * u))

            // Compact 2.6-second visible window -> BIG, spacious, unmistakably readable beat spacing!
            val trackLeft = w * 0.145f
            val trackRight = w - 18f * u
            val trackW = (trackRight - trackLeft).coerceAtLeast(100f)
            val hitX = trackLeft + trackW * 0.23f
            val windowSec = 2.6f
            val pxPerSec = trackW / windowSec
            val tMin = tSec - (hitX - trackLeft) / pxPerSec
            val tMax = tSec + (trackRight - hitX) / pxPerSec
            val sMin = (tMin * sr).toInt()
            val sMax = (tMax * sr).toInt()

            // Large bold lane labels
            drawIntoCanvas { canvas ->
                val nc = canvas.nativeCanvas
                labelPaint.textSize = laneH * 0.40f
                labelPaint.color = 0xFFFCA5A5.toInt()
                nc.drawText("鼓点", 20f * u, lane1Y + labelPaint.textSize * 0.36f, labelPaint)
                labelPaint.color = 0xFF6EE7B7.toInt()
                nc.drawText("歌词", 20f * u, lane2Y + labelPaint.textSize * 0.36f, labelPaint)
                labelPaint.color = 0xFFF9A8D4.toInt()
                nc.drawText("Mark", 16f * u, lane3Y + labelPaint.textSize * 0.36f, labelPaint)
            }

            // Vertical Mark alignment dashed beams spanning all 3 lanes
            val mStart = lowerBoundMarks(excerpt.userMarks, sMin)
            for (i in mStart until excerpt.userMarks.size) {
                val m = excerpt.userMarks[i]
                if (m.sample > sMax) break
                val x = hitX + ((m.sample - frame) / sr) * pxPerSec
                if (x < trackLeft || x > trackRight) continue
                val beamColor = when (m.tier) {
                    3 -> Color(0xD8FFB800)
                    2 -> Color(0xBAF43F97)
                    else -> Color(0x88F472B6)
                }
                drawLine(
                    color = beamColor,
                    start = Offset(x, lanesTop + 4f * u),
                    end = Offset(x, lane3Y),
                    strokeWidth = (if (m.tier >= 2) 3.2f else 2.2f) * u,
                    pathEffect = dashedEffect,
                )
            }

            // --- LANE 1: DRUMS (爆 / 重 / 咚 / 哒) ---
            val dStart = lowerBoundDrums(excerpt.rhythmDrums, sMin)
            val baseDrumR = laneH * 0.35f
            for (i in dStart until excerpt.rhythmDrums.size) {
                val d = excerpt.rhythmDrums[i]
                if (d.sample > sMax) break
                val x = hitX + ((d.sample - frame) / sr) * pxPerSec
                if (x < trackLeft - baseDrumR || x > trackRight + baseDrumR) continue
                val near = abs(d.sample - frame) < (0.075f * sr)
                val color: Color
                val r: Float
                val lbl: String
                when (d.kind) {
                    2 -> { color = Color(0xFFFFB800); r = baseDrumR * 1.18f; lbl = "爆" }
                    1 -> { color = Color(0xFFFF4D4F); r = baseDrumR * 1.05f; lbl = "重" }
                    0 -> { color = Color(0xFFFB7185); r = baseDrumR * 0.88f; lbl = "咚" }
                    3 -> { color = Color(0xFF22D3EE); r = baseDrumR * 0.96f; lbl = "哒" }
                    else -> { color = Color(0xFF67E8F9); r = baseDrumR * 0.56f; lbl = "" }
                }
                val cy = if (d.kind >= 3) lane1Y - laneH * 0.08f else lane1Y + laneH * 0.06f
                if (near) drawCircle(color.copy(alpha = 0.45f), radius = r + 12f * u, center = Offset(x, cy))
                drawCircle(color, radius = if (near) r * 1.12f else r, center = Offset(x, cy))
                if (lbl.isNotEmpty()) {
                    drawIntoCanvas { canvas ->
                        nodeTextPaint.textSize = r * 1.18f
                        nodeTextPaint.color = if (d.kind == 2 || d.kind == 3) 0xFF070B18.toInt() else 0xFFFFFFFF.toInt()
                        canvas.nativeCanvas.drawText(lbl, x, cy + nodeTextPaint.textSize * 0.36f, nodeTextPaint)
                    }
                }
            }

            // --- LANE 2: LYRIC CHARACTERS (黄底重字 / 绿底常规字) ---
            val cStart = lowerBoundChars(excerpt.rhythmChars, sMin)
            val baseCharR = laneH * 0.36f
            for (i in cStart until excerpt.rhythmChars.size) {
                val c = excerpt.rhythmChars[i]
                if (c.sample > sMax) break
                val x = hitX + ((c.sample - frame) / sr) * pxPerSec
                if (x < trackLeft - baseCharR || x > trackRight + baseCharR) continue
                val near = abs(c.sample - frame) < (0.075f * sr)
                val color = if (c.accent) Color(0xFFFBBF24) else Color(0xFF34D399)
                val r = if (c.accent) baseCharR * 1.10f else baseCharR * 0.90f
                val cy = if (c.accent) lane2Y - laneH * 0.05f else lane2Y + laneH * 0.06f
                if (near) drawCircle(color.copy(alpha = 0.48f), radius = r + 12f * u, center = Offset(x, cy))
                drawCircle(color, radius = if (near) r * 1.12f else r, center = Offset(x, cy))
                drawIntoCanvas { canvas ->
                    nodeTextPaint.textSize = r * 1.20f
                    nodeTextPaint.color = 0xFF070B18.toInt()
                    canvas.nativeCanvas.drawText(c.ch, x, cy + nodeTextPaint.textSize * 0.36f, nodeTextPaint)
                }
            }

            // --- LANE 3: CALIBRATED USER MARKS (★ 粉金菱形 + 判定线爆闪波纹) ---
            val baseMarkR = laneH * 0.39f
            for (i in mStart until excerpt.userMarks.size) {
                val m = excerpt.userMarks[i]
                if (m.sample > sMax) break
                val x = hitX + ((m.sample - frame) / sr) * pxPerSec
                if (x < trackLeft - baseMarkR || x > trackRight + baseMarkR) continue
                val near = abs(m.sample - frame) < (0.085f * sr)
                val r = (if (m.tier == 3) baseMarkR * 1.16f else if (m.tier == 2) baseMarkR * 1.05f else baseMarkR * 0.92f) *
                    if (near) 1.14f else 1.0f
                val fillCol = when (m.tier) {
                    3 -> Color(0xFFFFB800)
                    2 -> Color(0xFFF43F97)
                    else -> Color(0xFFEC4899)
                }
                if (near) drawCircle(fillCol.copy(alpha = 0.50f), radius = r + 14f * u, center = Offset(x, lane3Y))
                diamondPath.reset()
                diamondPath.moveTo(x, lane3Y - r)
                diamondPath.lineTo(x + r, lane3Y)
                diamondPath.lineTo(x, lane3Y + r)
                diamondPath.lineTo(x - r, lane3Y)
                diamondPath.close()
                drawPath(diamondPath, color = fillCol)
                drawPath(diamondPath, color = Color.White, style = Stroke(width = 2.6f * u))
                drawIntoCanvas { canvas ->
                    nodeTextPaint.textSize = r * 0.95f
                    nodeTextPaint.color = if (m.tier == 3) 0xFF070B18.toInt() else 0xFFFFFFFF.toInt()
                    canvas.nativeCanvas.drawText("★", x, lane3Y + nodeTextPaint.textSize * 0.36f, nodeTextPaint)
                }
            }

            // Crisp expanding Beat Saber hit-ring at the judgement line when Mark fires
            if (sinceMark < 0.34f) {
                val prog = sinceMark / 0.34f
                val ringR = (20f * u) + prog * (laneH * 1.85f) * tierBoost
                val ringA = (1f - prog) * 0.92f
                drawCircle(
                    color = fxColor.copy(alpha = ringA),
                    radius = ringR,
                    center = Offset(hitX, lane3Y),
                    style = Stroke(width = ((6.0f - prog * 4.2f).coerceAtLeast(1.5f)) * u),
                )
                if (markTier >= 2) {
                    drawCircle(
                        color = fxSecondary.copy(alpha = ringA * 0.80f),
                        radius = ringR * 0.68f,
                        center = Offset(hitX, lane1Y),
                        style = Stroke(width = (3.8f * (1f - prog) + 1.0f) * u),
                    )
                }
            }

            // Glowing vertical Judgement Line
            drawLine(
                color = if (markAlpha > 0.25f) fxColor else Color.White,
                start = Offset(hitX, lanesTop - 3f * u),
                end = Offset(hitX, h - 10f * u),
                strokeWidth = (4.0f + 3.0f * markAlpha) * u,
            )

            // --- TOP KARAOKE LYRIC STRIP ---
            val curLine = findActiveLine(excerpt.rhythmLines, frame, sr)
            drawIntoCanvas { canvas ->
                val nc = canvas.nativeCanvas
                val textY = lyricH * 0.74f
                val baseFont = lyricH * 0.58f
                if (curLine == null) {
                    lyricActivePaint.textSize = baseFont * 0.82f
                    lyricActivePaint.color = 0xFF94A3B8.toInt()
                    nc.drawText("♪ 节奏律动 · 鼓点卡点段 ♪", w * 0.5f, textY, lyricActivePaint)
                } else {
                    val count = curLine.charCount.coerceAtLeast(1)
                    val step = (baseFont * 1.18f).coerceAtMost((w - 56f * u) / count)
                    val startX = w * 0.5f - (count - 1) * step * 0.5f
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
