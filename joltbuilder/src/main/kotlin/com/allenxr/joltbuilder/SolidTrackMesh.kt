package com.allenxr.joltbuilder

import java.io.BufferedOutputStream
import java.io.DataOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.*

data class V3(val x: Float, val y: Float, val z: Float) {
    operator fun plus(o: V3) = V3(x + o.x, y + o.y, z + o.z)
    operator fun minus(o: V3) = V3(x - o.x, y - o.y, z - o.z)
    operator fun times(s: Float) = V3(x * s, y * s, z * s)
    fun dot(o: V3) = x * o.x + y * o.y + z * o.z
    fun cross(o: V3) = V3(y * o.z - z * o.y, z * o.x - x * o.z, x * o.y - y * o.x)
    fun len() = sqrt(x * x + y * y + z * z)
    fun norm(): V3 {
        val l = len()
        return if (l > 1e-6f) V3(x / l, y / l, z / l) else V3(0f, 1f, 0f)
    }
}

data class Frame3(
    val pos: V3,
    val right: V3,
    val up: V3,
    val back: V3, // -forward
    val yaw: Float,
    val pitch: Float,
    val roll: Float,
) {
    val fwd: V3 get() = V3(-back.x, -back.y, -back.z)
    fun local(rx: Float, ry: Float, rz: Float = 0f): V3 =
        pos + right * rx + up * ry + back * rz
    fun dirLocal(rx: Float, ry: Float, rz: Float = 0f): V3 =
        (right * rx + up * ry + back * rz).norm()
}

fun frameFromAngles(yaw: Float, pitch: Float, roll: Float): Triple<V3, V3, V3> {
    val cy = cos(yaw); val sy = sin(yaw)
    val cp = cos(pitch); val sp = sin(pitch)
    val cr = cos(roll); val sr = sin(roll)
    val back = V3(-cp * sy, -sp, cp * cy)
    val r0 = V3(cy, 0f, sy)
    val u0 = V3(-sp * sy, cp, sp * cy)
    val right = r0 * cr + u0 * sr
    val up = r0 * (-sr) + u0 * cr
    return Triple(right, up, back)
}

fun smoothstep(u: Float): Float {
    val t = u.coerceIn(0f, 1f)
    return t * t * (3f - 2f * t)
}

fun wrapPi(a: Float): Float {
    var x = (a + PI.toFloat()) % (2f * PI.toFloat())
    if (x < 0f) x += 2f * PI.toFloat()
    return x - PI.toFloat()
}

data class SolidBumper(
    val center: V3,
    val right: V3,
    val up: V3,
    val back: V3,
    val halfX: Float,
    val halfY: Float,
    val halfZ: Float,
    val markSample: Int,
)

data class BoostZone(
    val minX: Float, val minY: Float, val minZ: Float,
    val maxX: Float, val maxY: Float, val maxZ: Float,
    val dirX: Float, val dirY: Float, val dirZ: Float,
    val targetSpeed: Float,
    val accel: Float,
)

/**
 * Smooth-normal solid 3D modular Trackmania / GTA5 track island.
 * All 8 architectural archetypes share a C2 smooth spine and emit BOTH:
 *   1. Analytical smooth-normal PBR OBJ meshes (ZERO flat-shaded paper creases!)
 *   2. Exact solid 3D collision triangles for Jolt Physics MeshShape!
 */
class SolidTrackPiece(
    val index: Int,
    val piece: String, // sky_highway | stair_kicker | halfpipe_wall | speed_tube | s_viaduct | sky_drop | bumper_stunt | piano_bridge | finish_plaza
    val section: String,
    val origin: V3,
    val entryYaw: Float,
    val entryPitch: Float,
    val length: Float,
    val turnRad: Float,
    val cruisePitchRad: Float,
    val exitPitchRad: Float,
    val maxBankRad: Float,
    val halfWidth: Float,
    val vocalAccent: Boolean,
    val targetSpeed: Float,
    val rearExt: Float = 2.4f,
    var bumper: SolidBumper? = null,
) {
    private val spineS: FloatArray
    private val spinePos: Array<V3>
    private val spineYaw: FloatArray
    private val spinePitch: FloatArray
    private val spineRoll: FloatArray

    init {
        val ds = 0.25f
        val nBack = max(2, (rearExt / ds).roundToInt())
        val nFwd = max(8, (length / ds).roundToInt())
        val total = nBack + nFwd + 1
        spineS = FloatArray(total)
        spineYaw = FloatArray(total)
        spinePitch = FloatArray(total)
        spineRoll = FloatArray(total)
        spinePos = Array(total) { origin }

        for (i in 0 until nBack) {
            spineS[i] = -rearExt + (rearExt * i / nBack)
        }
        for (i in 0..nFwd) {
            spineS[nBack + i] = length * i / nFwd
        }
        for (i in 0 until total) {
            val (y, p, r) = profileAt(spineS[i])
            spineYaw[i] = y; spinePitch[i] = p; spineRoll[i] = r
        }
        spinePos[nBack] = origin
        for (i in nBack until total - 1) {
            val step = spineS[i + 1] - spineS[i]
            val ym = 0.5f * (spineYaw[i] + spineYaw[i + 1])
            val pm = 0.5f * (spinePitch[i] + spinePitch[i + 1])
            val tang = V3(cos(pm) * sin(ym), sin(pm), -cos(pm) * cos(ym))
            spinePos[i + 1] = spinePos[i] + tang * step
        }
        for (i in nBack downTo 1) {
            val step = spineS[i] - spineS[i - 1]
            val ym = 0.5f * (spineYaw[i] + spineYaw[i - 1])
            val pm = 0.5f * (spinePitch[i] + spinePitch[i - 1])
            val tang = V3(cos(pm) * sin(ym), sin(pm), -cos(pm) * cos(ym))
            spinePos[i - 1] = spinePos[i] - tang * step
        }
    }

    private fun profileAt(s: Float): Triple<Float, Float, Float> {
        if (s <= 0f) return Triple(entryYaw, entryPitch, 0f)
        val u = (s / max(1f, length)).coerceIn(0f, 1f)
        val pitch = when {
            piece == "finish_plaza" -> entryPitch * (1f - smoothstep((u / 0.25f).coerceIn(0f, 1f)))
            u < 0.24f -> {
                val w = smoothstep(u / 0.24f)
                entryPitch * (1f - w) + cruisePitchRad * w
            }
            u < 0.50f -> cruisePitchRad
            u < 0.84f -> {
                val w = smoothstep((u - 0.50f) / 0.34f)
                cruisePitchRad * (1f - w) + exitPitchRad * w
            }
            else -> exitPitchRad
        }

        val yaw: Float
        val roll: Float
        if (piece == "s_viaduct" && abs(turnRad) > 1e-4f) {
            if (u in 0.10f..0.78f) {
                val v = (u - 0.10f) / 0.68f
                val amp = turnRad * 0.48f
                val sv = sin(PI.toFloat() * v)
                yaw = entryYaw + amp * sv * sv
                val dy = amp * PI.toFloat() * sin(2f * PI.toFloat() * v)
                roll = -(dy / max(1e-4f, PI.toFloat() * abs(amp))).coerceIn(-1f, 1f) * abs(maxBankRad)
            } else {
                yaw = entryYaw; roll = 0f
            }
        } else if (abs(turnRad) > 1e-4f) {
            val a0 = 0.08f; val a1 = 0.78f
            val yawFrac: Float
            val bell: Float
            if (u <= a0) {
                yawFrac = 0f; bell = 0f
            } else if (u >= a1) {
                yawFrac = 1f; bell = 0f
            } else {
                val v = (u - a0) / (a1 - a0)
                if (v < 0.22f) {
                    val ke = smoothstep(v / 0.22f)
                    yawFrac = (0.5f * v * ke) / 0.78f
                    bell = ke
                } else if (v <= 0.78f) {
                    yawFrac = (0.11f + (v - 0.22f)) / 0.78f
                    bell = 1f
                } else {
                    val ke = smoothstep((1f - v) / 0.22f)
                    yawFrac = 1f - (0.5f * (1f - v) * ke) / 0.78f
                    bell = ke
                }
            }
            yaw = entryYaw + turnRad * yawFrac
            roll = -sign(turnRad) * abs(maxBankRad) * bell
        } else {
            yaw = entryYaw; roll = 0f
        }
        return Triple(yaw, pitch, roll)
    }

    fun sampleFrame(s: Float): Frame3 {
        val sc = s.coerceIn(spineS.first(), spineS.last())
        var lo = 0; var hi = spineS.size - 1
        while (lo + 1 < hi) {
            val mid = (lo + hi) ushr 1
            if (spineS[mid] <= sc) lo = mid else hi = mid
        }
        val s0 = spineS[lo]; val s1 = spineS[lo + 1]
        val t = if (s1 <= s0) 0f else (sc - s0) / (s1 - s0)
        val p = spinePos[lo] * (1f - t) + spinePos[lo + 1] * t
        val y = spineYaw[lo] + wrapPi(spineYaw[lo + 1] - spineYaw[lo]) * t
        val pi = spinePitch[lo] + (spinePitch[lo + 1] - spinePitch[lo]) * t
        val r = spineRoll[lo] + (spineRoll[lo + 1] - spineRoll[lo]) * t
        val (right, up, back) = frameFromAngles(y, pi, r)
        return Frame3(p, right, up, back, y, pi, r)
    }

    fun widthAt(s: Float): Float {
        if (piece == "finish_plaza") return halfWidth
        val catchLen = min(9.0f, length * 0.30f)
        if (s < catchLen) {
            val u = (s / max(0.5f, catchLen)).coerceIn(0f, 1f)
            return (halfWidth + 1.35f) * (1f - smoothstep(u)) + halfWidth * smoothstep(u)
        }
        return halfWidth
    }

    /** Emit solid 3D physics collision triangles: roadbed (high grip 0.88) & slick guardrails (low friction 0.04). */
    fun emitColliderTriangles(
        outRoadTris: MutableList<Float>,
        outWallTris: MutableList<Float>,
        outBoosts: MutableList<BoostZone>,
    ) {
        val sStart = -rearExt
        val sEnd = length
        val step = if (piece in setOf("halfpipe_wall", "s_viaduct", "speed_tube")) 1.15f else 1.45f
        val nSeg = max(4, ceil((sEnd - sStart) / step).toInt())
        val ds = (sEnd - sStart) / nSeg

        fun addTri(dst: MutableList<Float>, a: V3, b: V3, c: V3) {
            dst.add(a.x); dst.add(a.y); dst.add(a.z)
            dst.add(b.x); dst.add(b.y); dst.add(b.z)
            dst.add(c.x); dst.add(c.y); dst.add(c.z)
        }
        fun addQuad(dst: MutableList<Float>, a: V3, b: V3, c: V3, d: V3) {
            addTri(dst, a, b, c); addTri(dst, a, c, d)
        }

        val isHalfpipe = (piece == "halfpipe_wall")
        val isTube = (piece == "speed_tube")
        val isBobsled = (piece == "s_viaduct")

        for (k in 0 until nSeg) {
            val s0 = sStart + k * ds
            val s1 = s0 + ds
            val f0 = sampleFrame(s0)
            val f1 = sampleFrame(s1)
            val w0 = widthAt(s0)
            val w1 = widthAt(s1)

            if (isHalfpipe || isTube || isBobsled) {
                // Smooth curved bobsled / half-pipe cradle (10 segments -> real curved tire contact!)
                val nArc = 10
                val wallRise = when {
                    isHalfpipe -> 1.85f
                    isBobsled -> 1.55f
                    else -> 1.45f
                }
                fun arcPt(f: Frame3, w: Float, idx: Int): V3 {
                    val t = (idx.toFloat() / nArc) * 2f - 1f // -1..+1
                    val flatRatio = 0.58f
                    val q = t * (w + 0.75f)
                    val edgeU = ((abs(t) - flatRatio) / (1f - flatRatio)).coerceIn(0f, 1f)
                    val lift = wallRise * edgeU * edgeU
                    return f.local(q, lift)
                }
                for (j in 0 until nArc) {
                    // Inner roadbed has full tire grip; steep upper lip walls (j==0, j==nArc-1) are slick so tires never climb out!
                    val dst = if (j == 0 || j == nArc - 1) outWallTris else outRoadTris
                    addQuad(dst, arcPt(f0, w0, j), arcPt(f0, w0, j + 1), arcPt(f1, w1, j + 1), arcPt(f1, w1, j))
                }
            } else {
                // Solid road deck (0.88 grip) + slick 2.1m tall SAFER concrete barriers (0.04 friction -> slide, never climb!)
                val d0L = f0.local(-w0, 0f); val d0R = f0.local(w0, 0f)
                val d1L = f1.local(-w1, 0f); val d1R = f1.local(w1, 0f)
                addQuad(outRoadTris, d0L, d0R, d1R, d1L)

                if (s0 < length * 0.92f) {
                    val railH = 2.15f
                    // Smooth low-friction SAFER wall rising directly from road edge (no trip curb ledge!)
                    val l0t = f0.local(-w0 - 0.35f, railH); val l1t = f1.local(-w1 - 0.35f, railH)
                    addQuad(outWallTris, l0t, d0L, d1L, l1t)
                    val r0t = f0.local(w0 + 0.35f, railH); val r1t = f1.local(w1 + 0.35f, railH)
                    addQuad(outWallTris, d0R, r0t, r1t, d1R)
                }
            }
        }

        // Gentle 21-deg beveled entry nose welded into outRoadTris (0.34m back, -0.13m down -> smooth glide, ZERO early touch!)
        if (index > 0) {
            val fLead = sampleFrame(sStart)
            val wLead = widthAt(sStart)
            val lipBack = fLead.local(0f, -0.10f, 0.20f)
            val lipL = lipBack - fLead.right * wLead
            val lipR = lipBack + fLead.right * wLead
            val deckL = fLead.local(-wLead, 0f)
            val deckR = fLead.local(wLead, 0f)
            addQuad(outRoadTris, lipL, lipR, deckR, deckL)
        }

        // Register boost zone along the piece's crimson boost apron (only when tires are on the road!)
        if (piece != "finish_plaza") {
            val b0 = length * (if (piece in setOf("stair_kicker", "sky_drop", "speed_tube", "piano_bridge", "bumper_stunt")) 0.20f else 0.55f)
            val b1 = length * 0.94f
            val nBz = max(2, ((b1 - b0) / 8f).roundToInt())
            val bStep = (b1 - b0) / nBz
            for (k in 0 until nBz) {
                val fa = sampleFrame(b0 + k * bStep)
                val fb = sampleFrame(b0 + (k + 1) * bStep)
                val w = max(widthAt(b0 + k * bStep), widthAt(b0 + (k + 1) * bStep)) + 1.5f
                val pts = listOf(
                    fa.local(-w, -1.5f), fa.local(w, 3.2f), fb.local(-w, -1.5f), fb.local(w, 3.2f)
                )
                val fm = sampleFrame(b0 + (k + 0.5f) * bStep)
                val boostAccel = when (piece) {
                    "sky_drop", "speed_tube" -> 22f
                    "bumper_stunt" -> 20f
                    else -> 16f
                }
                outBoosts.add(
                    BoostZone(
                        pts.minOf { it.x }, pts.minOf { it.y }, pts.minOf { it.z },
                        pts.maxOf { it.x }, pts.maxOf { it.y }, pts.maxOf { it.z },
                        fm.fwd.x, fm.fwd.y, fm.fwd.z,
                        targetSpeed, boostAccel
                    )
                )
            }
        }
    }
}

/**
 * Smooth-Normal PBR OBJ Mesh Bank!
 * Unlike legacy flat-shaded `scenery.py` (which wrote hard knife-edge face normals per quad -> paper creases!),
 * every vertex stores an explicit smooth analytical normal `vn`, giving silky curved specular reflections!
 */
class SmoothMeshBank {
    private data class SmoothTri(
        val a: V3, val b: V3, val c: V3,
        val na: V3, val nb: V3, val nc: V3,
        val ua: Float, val va: Float,
        val ub: Float, val vb: Float,
        val uc: Float, val vc: Float,
    )
    private val buckets = LinkedHashMap<String, ArrayList<SmoothTri>>()

    private fun bucket(mat: String) = buckets.getOrPut(mat) { ArrayList() }

    fun triSmooth(
        mat: String,
        a: V3, b: V3, c: V3,
        na: V3, nb: V3, nc: V3,
        ua: Float = 0f, va: Float = 0f,
        ub: Float = 1f, vb: Float = 0f,
        uc: Float = 1f, vc: Float = 1f,
    ) {
        bucket(mat).add(SmoothTri(a, b, c, na, nb, nc, ua, va, ub, vb, uc, vc))
    }

    fun quadSmooth(
        mat: String,
        a: V3, b: V3, c: V3, d: V3,
        na: V3, nb: V3, nc: V3, nd: V3,
        u0: Float = 0f, v0: Float = 0f, u1: Float = 1f, v1: Float = 1f,
    ) {
        triSmooth(mat, a, b, c, na, nb, nc, u0, v0, u1, v0, u1, v1)
        triSmooth(mat, a, c, d, na, nc, nd, u0, v0, u1, v1, u0, v1)
    }

    fun quadFlat(
        mat: String,
        a: V3, b: V3, c: V3, d: V3,
        u0: Float = 0f, v0: Float = 0f, u1: Float = 1f, v1: Float = 1f,
    ) {
        val fn = (b - a).cross(c - a).norm()
        quadSmooth(mat, a, b, c, d, fn, fn, fn, fn, u0, v0, u1, v1)
    }

    fun orientedBox(
        center: V3, right: V3, up: V3, back: V3,
        hx: Float, hy: Float, hz: Float,
        topMat: String, sideMat: String, botMat: String,
    ) {
        fun pt(sx: Float, sy: Float, sz: Float) = center + right * (sx * hx) + up * (sy * hy) + back * (sz * hz)
        val p000 = pt(-1f, -1f, -1f); val p100 = pt(1f, -1f, -1f)
        val p010 = pt(-1f, 1f, -1f);  val p110 = pt(1f, 1f, -1f)
        val p001 = pt(-1f, -1f, 1f);  val p101 = pt(1f, -1f, 1f)
        val p011 = pt(-1f, 1f, 1f);   val p111 = pt(1f, 1f, 1f)
        quadFlat(topMat, p011, p111, p110, p010)
        quadFlat(botMat, p000, p100, p101, p001)
        quadFlat(sideMat, p001, p101, p111, p011)
        quadFlat(sideMat, p100, p000, p010, p110)
        quadFlat(sideMat, p101, p100, p110, p111)
        quadFlat(sideMat, p000, p001, p011, p010)
    }

    /** Emit thick, smooth-normal solid 3D architecture for one solved SolidTrackPiece! */
    fun addTrackPiece(p: SolidTrackPiece) {
        val sStart = -p.rearExt * 0.85f
        val sEnd = p.length
        // Fine 1.0m longitudinal stations + analytical smooth normals -> ZERO paper creases!
        val step = if (p.piece in setOf("halfpipe_wall", "s_viaduct", "speed_tube")) 0.95f else 1.15f
        val nSeg = max(5, ceil((sEnd - sStart) / step).toInt())
        val ds = (sEnd - sStart) / nSeg

        val catchLimit = min(8.0f, p.length * 0.25f)
        val boostLo = p.length * (if (p.piece in setOf("stair_kicker", "sky_drop", "speed_tube", "piano_bridge", "bumper_stunt")) 0.22f else 0.56f)
        val boostHi = p.length * 0.92f
        val hullDepth = if (p.piece in setOf("sky_highway", "finish_plaza", "s_viaduct")) 2.10f else 1.55f
        val isHalfpipe = (p.piece == "halfpipe_wall")
        val isTube = (p.piece == "speed_tube")
        val isBobsled = (p.piece == "s_viaduct")

        for (k in 0 until nSeg) {
            val s0 = sStart + k * ds
            val s1 = s0 + ds
            val sm = 0.5f * (s0 + s1)
            val f0 = p.sampleFrame(s0)
            val f1 = p.sampleFrame(s1)
            val w0 = p.widthAt(s0)
            val w1 = p.widthAt(s1)

            val deckMat = when {
                sm < catchLimit && p.index > 0 -> if (p.vocalAccent) "catchVocal" else "catchBeat"
                sm in boostLo..boostHi && p.piece != "finish_plaza" -> "boostDeck"
                else -> "deck"
            }
            val neonMat = when {
                sm < catchLimit && p.vocalAccent -> "neonGold"
                deckMat == "boostDeck" -> "neonCoral"
                else -> "neonCyan"
            }
            val v0 = ((s0 - sStart) % 8.0f) / 8.0f
            val v1 = v0 + (s1 - s0) / 8.0f

            if (isHalfpipe || isTube || isBobsled) {
                // Smooth 10-segment curved solid concrete/steel half-pipe bowl with analytical radial normals!
                val nArc = 10
                val wallRise = when {
                    isHalfpipe -> 1.85f
                    isBobsled -> 1.55f
                    else -> 1.45f
                }
                val shellThick = 0.85f
                fun arcPtAndNorm(f: Frame3, w: Float, idx: Int): Pair<V3, V3> {
                    val t = (idx.toFloat() / nArc) * 2f - 1f
                    val flatRatio = 0.58f
                    val hwExt = w + 0.75f
                    val q = t * hwExt
                    val edgeU = ((abs(t) - flatRatio) / (1f - flatRatio)).coerceIn(0f, 1f)
                    val lift = wallRise * edgeU * edgeU
                    // Derivative d(lift)/dq -> smooth analytical inward surface normal!
                    val dLiftDq = if (edgeU > 0f) sign(t) * (2f * wallRise * edgeU) / ((1f - flatRatio) * hwExt) else 0f
                    val nrm = (f.up - f.right * dLiftDq).norm()
                    return Pair(f.local(q, lift), nrm)
                }
                for (j in 0 until nArc) {
                    val (a0, na0) = arcPtAndNorm(f0, w0, j)
                    val (b0, nb0) = arcPtAndNorm(f0, w0, j + 1)
                    val (b1, nb1) = arcPtAndNorm(f1, w1, j + 1)
                    val (a1, na1) = arcPtAndNorm(f1, w1, j)
                    val mat = if (j in 2..(nArc - 3)) deckMat else (if ((k + j) % 2 == 0) "wallBlue" else "wallPearl")
                    val uA = j.toFloat() / nArc; val uB = (j + 1).toFloat() / nArc
                    quadSmooth(mat, a0, b0, b1, a1, na0, nb0, nb1, na1, uA, v0, uB, v1)
                    // Thick solid outer underside shell so the bowl looks heavy & architectural from every angle!
                    val oa0 = a0 - na0 * shellThick; val ob0 = b0 - nb0 * shellThick
                    val ob1 = b1 - nb1 * shellThick; val oa1 = a1 - na1 * shellThick
                    quadSmooth("underHull", ob0, oa0, oa1, ob1, nb0 * -1f, na0 * -1f, na1 * -1f, nb1 * -1f)
                }
                // Glowing neon rim strips along both curved top edges
                val (l0, nl0) = arcPtAndNorm(f0, w0, 0); val (l1, nl1) = arcPtAndNorm(f1, w1, 0)
                val (r0, nr0) = arcPtAndNorm(f0, w0, nArc); val (r1, nr1) = arcPtAndNorm(f1, w1, nArc)
                quadFlat(neonMat, l0, l0 + nl0 * 0.24f, l1 + nl1 * 0.24f, l1)
                quadFlat(neonMat, r0 + nr0 * 0.24f, r0, r1, r1 + nr1 * 0.24f)
            } else {
                // Smooth-normal road deck (interpolated between f0.up and f1.up -> ZERO creases!)
                quadSmooth(
                    deckMat,
                    f0.local(-w0, 0f), f0.local(w0, 0f), f1.local(w1, 0f), f1.local(-w1, 0f),
                    f0.up, f0.up, f1.up, f1.up,
                    0f, v0, 1f, v1,
                )

                // Deep 1.55m-2.10m beveled concrete-and-steel box-girder underside hull
                val bw0 = w0 * 0.68f; val bw1 = w1 * 0.68f
                quadSmooth(
                    "underHull",
                    f1.local(-bw1, -hullDepth), f1.local(bw1, -hullDepth),
                    f0.local(bw0, -hullDepth), f0.local(-bw0, -hullDepth),
                    f1.up * -1f, f1.up * -1f, f0.up * -1f, f0.up * -1f,
                )

                // Contoured solid 3D Jersey barriers + sloped racing curbs + glowing neon edge channels!
                val barrierH = if (s0 < p.length * 0.92f) 0.96f else 0.16f
                val curbMat = if (k % 2 == 0) "wallPearl" else "wallBlue"
                for (side in floatArrayOf(-1f, 1f)) {
                    val d0 = f0.local(side * w0, 0f)
                    val d1 = f1.local(side * w1, 0f)
                    val c0 = f0.local(side * (w0 + 0.18f), 0.22f)
                    val c1 = f1.local(side * (w1 + 0.18f), 0.22f)
                    val t0 = f0.local(side * (w0 + 0.22f), barrierH)
                    val t1 = f1.local(side * (w1 + 0.22f), barrierH)
                    val o0 = f0.local(side * (w0 + 0.56f), barrierH)
                    val o1 = f1.local(side * (w1 + 0.56f), barrierH)
                    val m0 = f0.local(side * (w0 + 0.62f), -0.32f)
                    val m1 = f1.local(side * (w1 + 0.62f), -0.32f)
                    val b0 = f0.local(side * bw0, -hullDepth)
                    val b1 = f1.local(side * bw1, -hullDepth)

                    if (side < 0f) {
                        quadFlat(curbMat, c0, d0, d1, c1)         // inner sloped curb
                        quadFlat("curbDark", t0, c0, c1, t1)      // inner barrier wall
                        quadFlat(neonMat, o0, t0, t1, o1)         // glowing barrier top cap!
                        quadFlat("curbDark", m0, o0, o1, m1)      // outer vertical flank
                        quadFlat("underHull", b0, m0, m1, b1)     // tapered box-girder cheek
                    } else {
                        quadFlat(curbMat, d0, c0, c1, d1)
                        quadFlat("curbDark", c0, t0, t1, c1)
                        quadFlat(neonMat, t0, o0, o1, t1)
                        quadFlat("curbDark", o0, m0, m1, o1)
                        quadFlat("underHull", m0, b0, b1, m1)
                    }
                }
            }

            // Transverse structural steel cross-ribs beneath bridge every 4 stations
            if (k % 4 == 2 && !isHalfpipe) {
                orientedBox(
                    f0.local(0f, -hullDepth * 0.55f), f0.right, f0.up, f0.back,
                    w0 + 0.45f, 0.28f, 0.36f,
                    "curbDark", "curbDark", "underHull"
                )
            }

            // 3D RIBBED NEON GLASS-AND-STEEL ARCHES OVER `speed_tube` every 4 stations!
            if (isTube && k % 4 == 1 && k > 0 && k < nSeg - 1) {
                val archR = w0 + 1.05f
                val nArch = 10
                for (a in 0 until nArch) {
                    val th0 = (a.toFloat() / nArch) * PI.toFloat()
                    val th1 = ((a + 1).toFloat() / nArch) * PI.toFloat()
                    val thM = 0.5f * (th0 + th1)
                    val pA = f0.local(cos(th0) * archR, sin(th0) * archR + 0.6f)
                    val pB = f0.local(cos(th1) * archR, sin(th1) * archR + 0.6f)
                    val segMid = (pA + pB) * 0.5f
                    val segLen = (pB - pA).len() * 0.54f
                    val radDir = (f0.right * cos(thM) + f0.up * sin(thM)).norm()
                    val tanDir = (f0.right * (-sin(thM)) + f0.up * cos(thM)).norm()
                    val ribMat = if (a % 2 == 0) "curbDark" else neonMat
                    orientedBox(segMid, tanDir, radDir, f0.back, segLen, 0.24f, 0.34f, ribMat, "curbDark", neonMat)
                }
            }

            // Overhead Steel Portal Gantry Arches on `sky_highway` & `finish_plaza`
            if ((p.piece == "sky_highway" || p.piece == "finish_plaza") && (k == 2 || k == nSeg - 3)) {
                val gH = 6.2f
                for (side in floatArrayOf(-1f, 1f)) {
                    orientedBox(
                        f0.local(side * (w0 + 0.9f), gH * 0.5f), f0.right, f0.up, f0.back,
                        0.45f, gH * 0.5f, 0.45f, "curbDark", "curbDark", "curbDark"
                    )
                }
                orientedBox(
                    f0.local(0f, gH + 0.35f), f0.right, f0.up, f0.back,
                    w0 + 1.35f, 0.42f, 0.48f, neonMat, "curbDark", neonMat
                )
            }
        }

        // Solid front & rear steel end-caps so floating bridges look 100% solid & heavy (never hollow paper!)
        for (endS in floatArrayOf(sStart, sEnd)) {
            val fe = p.sampleFrame(endS)
            val we = p.widthAt(endS)
            orientedBox(
                fe.local(0f, -hullDepth * 0.5f), fe.right, fe.up, fe.back,
                we + 0.20f, hullDepth * 0.48f, 0.25f,
                if (endS == sEnd) "neonCoral" else "neonCyan", "curbDark", "underHull"
            )
        }

        // Solid 3D Mid-Air Steel-Framed Rebound Deflector Block!
        p.bumper?.let { b ->
            orientedBox(
                b.center, b.right, b.up, b.back,
                b.halfX, b.halfY, b.halfZ,
                "neonGold", "deflectorFace", "curbDark"
            )
            // Outer metallic bumper frame beams
            orientedBox(
                b.center + b.up * (b.halfY + 0.14f), b.right, b.up, b.back,
                b.halfX + 0.16f, 0.14f, b.halfZ + 0.10f,
                "neonGold", "neonGold", "curbDark"
            )
            orientedBox(
                b.center - b.up * (b.halfY + 0.14f), b.right, b.up, b.back,
                b.halfX + 0.16f, 0.14f, b.halfZ + 0.10f,
                "curbDark", "neonGold", "neonGold"
            )
        }
    }

    fun saveAll(folder: File): List<String> {
        val written = ArrayList<String>()
        for ((mat, tris) in buckets) {
            if (tris.isEmpty()) continue
            written.add(mat)
            val sb = StringBuilder(tris.size * 180)
            sb.append("# $mat (${tris.size} smooth-normal tris)\n")
            for (t in tris) {
                sb.append("v ").append("%.3f %.3f %.3f\n".format(t.a.x, t.a.y, t.a.z))
                sb.append("v ").append("%.3f %.3f %.3f\n".format(t.b.x, t.b.y, t.b.z))
                sb.append("v ").append("%.3f %.3f %.3f\n".format(t.c.x, t.c.y, t.c.z))
            }
            for (t in tris) {
                sb.append("vt ").append("%.4f %.4f\n".format(t.ua, t.va))
                sb.append("vt ").append("%.4f %.4f\n".format(t.ub, t.vb))
                sb.append("vt ").append("%.4f %.4f\n".format(t.uc, t.vc))
            }
            for (t in tris) {
                sb.append("vn ").append("%.4f %.4f %.4f\n".format(t.na.x, t.na.y, t.na.z))
                sb.append("vn ").append("%.4f %.4f %.4f\n".format(t.nb.x, t.nb.y, t.nb.z))
                sb.append("vn ").append("%.4f %.4f %.4f\n".format(t.nc.x, t.nc.y, t.nc.z))
            }
            var idx = 1
            for (i in tris.indices) {
                sb.append("f $idx/$idx/$idx ${idx + 1}/${idx + 1}/${idx + 1} ${idx + 2}/${idx + 2}/${idx + 2}\n")
                idx += 3
            }
            File(folder, "$mat.obj").writeText(sb.toString(), Charsets.UTF_8)
        }
        return written
    }
}

data class ColliderBodyData(
    val tris: List<Float>,
    val friction: Float = 0.88f,
    val restitution: Float = 0.16f,
)

/** Write binary solid 3D physics world (per-piece bodies + boost zones) for bit-exact live Android Jolt execution! */
fun saveCollidersBinary(file: File, bodies: List<ColliderBodyData>, boosts: List<BoostZone>) {
    DataOutputStream(BufferedOutputStream(file.outputStream())).use { out ->
        out.writeInt(0x4A4F4C54) // magic "JOLT"
        out.writeInt(2)          // version 2: per-piece static MeshShape bodies (bit-exact with builder!)
        out.writeInt(bodies.size)
        for (body in bodies) {
            out.writeFloat(body.friction)
            out.writeFloat(body.restitution)
            out.writeInt(body.tris.size / 9)
            for (f in body.tris) out.writeFloat(f)
        }
        out.writeInt(boosts.size)
        for (b in boosts) {
            out.writeFloat(b.minX); out.writeFloat(b.minY); out.writeFloat(b.minZ)
            out.writeFloat(b.maxX); out.writeFloat(b.maxY); out.writeFloat(b.maxZ)
            out.writeFloat(b.dirX); out.writeFloat(b.dirY); out.writeFloat(b.dirZ)
            out.writeFloat(b.targetSpeed); out.writeFloat(b.accel)
        }
    }
}

fun toDirectFloatBuffer(list: List<Float>): FloatBuffer {
    val fb = ByteBuffer.allocateDirect(list.size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()
    for (v in list) fb.put(v)
    fb.flip()
    return fb
}
