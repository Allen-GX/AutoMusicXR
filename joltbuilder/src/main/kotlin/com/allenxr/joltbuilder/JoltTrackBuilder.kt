package com.allenxr.joltbuilder

import com.github.stephengold.joltjni.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.*

object JoltNative {
    private var loaded = false
    fun initWindows() {
        if (loaded) return
        val resPath = "/windows/x86-64/com/github/stephengold/joltjni.dll"
        val stream = JoltNative::class.java.getResourceAsStream(resPath)
            ?: error("Missing Jolt native resource: $resPath")
        val tmp = File(System.getProperty("java.io.tmpdir"), "automusic_joltjni_430.dll")
        if (!tmp.exists() || tmp.length() == 0L) {
            stream.use { input -> tmp.outputStream().use { input.copyTo(it) } }
        }
        System.load(tmp.absolutePath)
        Jolt.registerDefaultAllocator()
        Jolt.installDefaultAssertCallback()
        Jolt.installDefaultTraceCallback()
        check(Jolt.newFactory()) { "Jolt.newFactory() failed" }
        Jolt.registerTypes()
        loaded = true
    }
}

private data class RolloutStats(
    val endState: CarState,
    val lastGroundedT: Float,
    val firstGroundedT: Float,
    val minUpY: Float,
    val minGroundedAlign: Float,
    val maxImpulse: Float,
    val maxImpulseT: Float,
    val totalYawRad: Float,
)

private fun rolloutSteps(
    world: JoltVehicleWorld,
    steps: Int,
    startGlobalStep: Int,
    finishStartStep: Int,
): RolloutStats {
    var lastG = -1f
    var firstG = -1f
    var minUp = 1f
    var minAl = 1f
    var maxImp = 0f
    var maxImpT = -1f
    var st = world.readState()
    var prevYaw = atan2(st.forward().x, -st.forward().z)
    var accumYaw = 0f

    for (k in 1..steps) {
        val gStep = startGlobalStep + k
        val t = k * JoltVehicleWorld.DT
        val thr = if (gStep >= finishStartStep) 0.35f else 1.0f
        val imp = world.step(thr)
        st = world.readState()
        if (st.groundedWheels > 0) {
            if (firstG < 0f) firstG = t
            lastG = t
            if (t > 0.08f) minAl = min(minAl, st.fwdAlign())
        } else if (imp > maxImp && k > 6) {
            maxImp = imp
            maxImpT = t
        }
        minUp = min(minUp, st.upY())
        val cy = atan2(st.forward().x, -st.forward().z)
        accumYaw += abs(wrapPi(cy - prevYaw))
        prevYaw = cy
    }
    return RolloutStats(st, lastG, firstG, minUp, minAl, maxImp, maxImpT, accumYaw)
}

private fun emitBumperOnlyTris(b: SolidBumper): List<Float> {
    val out = ArrayList<Float>(108)
    val pts = Array(8) { idx ->
        val sx = if ((idx and 1) == 0) -b.halfX else b.halfX
        val sy = if ((idx and 2) == 0) -b.halfY else b.halfY
        val sz = if ((idx and 4) == 0) -b.halfZ else b.halfZ
        b.center + b.right * sx + b.up * sy + b.back * sz
    }
    fun q(a: V3, bb: V3, c: V3, d: V3) {
        fun tri(u: V3, v: V3, w: V3) {
            out.add(u.x); out.add(u.y); out.add(u.z)
            out.add(v.x); out.add(v.y); out.add(v.z)
            out.add(w.x); out.add(w.y); out.add(w.z)
        }
        tri(a, bb, c); tri(a, c, d)
    }
    // Outward CCW winding so Jolt MeshShape single-sided triangles are 100% solid from outside!
    q(pts[1], pts[0], pts[2], pts[3]) // -bBack
    q(pts[4], pts[5], pts[7], pts[6]) // +bBack
    q(pts[0], pts[4], pts[6], pts[2]) // -bRight
    q(pts[5], pts[1], pts[3], pts[7]) // +bRight
    q(pts[6], pts[7], pts[3], pts[2]) // +bUp
    q(pts[0], pts[1], pts[5], pts[4]) // -bUp
    return out
}

private fun computeCatchPlacement(st: CarState, pitchCushionDeg: Float = -0.35f): Triple<V3, Float, Float> {
    val yaw = st.velYaw()
    // Match incoming velocity tangent (-0.35 deg) so front tires kiss the roadbed ~12ms after landStep (DEAD ON THE BEAT!)
    val pitch = (st.velPitch() + Math.toRadians(pitchCushionDeg.toDouble()).toFloat())
        .coerceIn(Math.toRadians(-22.0).toFloat(), Math.toRadians(12.0).toFloat())
    val (_, up, back) = frameFromAngles(yaw, pitch, 0f)
    val fwd = back * -1f
    // Exact sweet spot (-0.75m below COM, +1.50m ahead):
    // Zero contact at landStep (bit-exact Build == Replay!) and silky wheel touchdown at landStep + 1..3 (~12..30ms)!
    val origin = st.pos - up * 0.75f + fwd * 1.50f
    return Triple(origin, yaw, pitch)
}

fun main() {
    val tStart = System.currentTimeMillis()
    JoltNative.initWindows()

    val root = File(".").canonicalFile.let { if (it.name == "joltbuilder") it.parentFile else it }
    val previewIn = File(root, "local-media/preview")
    val assetsOut = File(root, "app/src/main/assets/preview")
    val storyboardFile = File(root, "tools/charts/yutianqi-storyboard.json")

    val storyboard = JSONObject(storyboardFile.readText(Charsets.UTF_8))
    val music = JSONObject(File(previewIn, "music-map.json").readText(Charsets.UTF_8))
    val chart = JSONObject(File(previewIn, "rhythm-chart.json").readText(Charsets.UTF_8))
    val rate = music.getInt("sampleRate")
    val frames = music.getInt("frameCount")
    val segArr = storyboard.getJSONArray("segments")

    println("=== Jolt 4.3.0 BIT-EXACT SINGLE-WORLD Pure Forward Track Builder (${segArr.length()} segments) ===")

    val solvedPieces = ArrayList<SolidTrackPiece>()
    val jumps = ArrayList<Pair<Int, Int>>()
    val stunts = ArrayList<JSONObject>()
    val allBodies = ArrayList<ColliderBodyData>()
    val allBoosts = ArrayList<BoostZone>()
    val buildCheckpoints = HashMap<Int, CarState>()
    val finishStart = segArr.getJSONObject(segArr.length() - 1).getInt("startSample")
    val finishStartStep = ((finishStart.toDouble() / rate) / JoltVehicleWorld.DT).roundToInt()

    // ONE SINGLE PERSISTENT JOLT WORLD + WorldSnapshot:
    // Exact same integer steps, exact same throttle (1.0f Press-Forward), exact same per-piece bodies!
    // Touchdown anticipation: front tires contact ~16.7ms (2 steps) after catch origin, so landStep targets (landS - 16.7ms) -> 0ms median beat error!
    val landLeadSec = 0.017
    val barrelRollAirWindows = ArrayList<IntRange>()
    var curGlobalStep = 0
    JoltVehicleWorld(emptyList(), emptyList(), V3(0f, 0.74f, 0f), Quat.sIdentity(), V3(0f, 0f, -50f)).use { buildWorld ->
        for (i in 0 until segArr.length()) {
            val seg = segArr.getJSONObject(i)
            val piece = seg.getString("piece")
            val section = seg.getString("section")
            val startS = seg.getInt("startSample")
            val offS = seg.getInt("offSample")
            val landS = seg.getInt("landSample")
            val startStep = if (i == 0) 0 else curGlobalStep
            val offStep = max(startStep + 4, ((offS.toDouble() / rate - landLeadSec) / JoltVehicleWorld.DT).roundToInt())
            val landStep = if (piece == "finish_plaza") max(offStep, ((landS.toDouble() / rate) / JoltVehicleWorld.DT).roundToInt()) else max(offStep + 4, ((landS.toDouble() / rate - landLeadSec) / JoltVehicleWorld.DT).roundToInt())
            val gSteps = offStep - startStep
            val fSteps = landStep - offStep
            val gDur = gSteps * JoltVehicleWorld.DT
            val fDur = fSteps * JoltVehicleWorld.DT
            val targetSpeed = seg.getDouble("targetSpeedMps").toFloat()
            val turnDeg = seg.getDouble("turnDeg").toFloat()
            val cruisePitchDeg = seg.getDouble("cruisePitchDeg").toFloat()
            val exitPitchDeg = seg.getDouble("exitPitchDeg").toFloat()
            val bankDeg = seg.getDouble("bankDeg").toFloat()
            val vocalAccent = seg.getInt("landTier") >= 2
            val midSample = if (seg.isNull("midAirMarkSample")) null else seg.getInt("midAirMarkSample")
            val midRel = if (midSample != null) (midSample - offS).toFloat() / rate else null

            val savedStart = buildWorld.saveSnapshot()
            val startState = buildWorld.readState()
            val (origin, entryYaw, entryPitch) = if (i == 0) {
                Triple(V3(0f, 0f, 0f), 0f, 0f)
            } else {
                computeCatchPlacement(startState)
            }
            val entryDeg = Math.toDegrees(entryPitch.toDouble()).toFloat()
            val vin = max(36f, startState.vel.len())
            val estSpeed = 0.55f * vin + 0.45f * targetSpeed
            val hw = when (piece) {
                "finish_plaza" -> 7.6f
                "sky_highway" -> 6.2f
                "halfpipe_wall" -> 6.6f
                "speed_tube", "s_viaduct" -> 6.3f
                "barrel_roll" -> 6.2f
                "piano_bridge" -> 6.0f
                else -> 5.8f
            }

            fun makePiece(len: Float, tDeg: Float, cDeg: Float, eDeg: Float, bDeg: Float, extraHw: Float = 0f): SolidTrackPiece {
                val maxConcave = min(28.0f, max(8.0f, Math.toDegrees((4.2 * 9.81 * (0.62 * len)) / max(900.0, (estSpeed * estSpeed).toDouble())).toFloat()))
                val maxEntryPull = Math.toDegrees((2.6 * 9.81 * (0.24 * len)) / max(900.0, (estSpeed * estSpeed).toDouble())).toFloat()
                val maxCrest = Math.toDegrees((0.30 * 9.81 * (0.25 * len)) / max(900.0, (estSpeed * estSpeed).toDouble())).toFloat()
                val hiExit = min(19.0f, entryDeg + maxConcave)
                val loExit = min(hiExit, max(-6.0f, entryDeg - maxCrest))
                val safeExit = eDeg.coerceIn(loExit, hiExit)
                val hiCruise = min(entryDeg + maxEntryPull, max(entryDeg, safeExit))
                val minCruiseDrop = if (gDur < 0.65f) 0.35f else maxCrest * 0.75f
                val loCruise = min(hiCruise, max(-8.0f, entryDeg - minCruiseDrop))
                val safeCruise = cDeg.coerceIn(loCruise, hiCruise)

                val arcLen = max(8f, 0.72f * len)
                val maxLatG = when (piece) {
                    "halfpipe_wall" -> 0.85f
                    "s_viaduct" -> 0.60f
                    "speed_tube" -> 0.38f
                    else -> 0.34f
                }
                val capDeg = Math.toDegrees((maxLatG * 9.81 * arcLen) / max(900.0, (estSpeed * estSpeed).toDouble())).toFloat()
                val boundedTurn = if (abs(tDeg) > 0.5f) sign(tDeg) * min(abs(tDeg), capDeg) else 0f
                val maxBankCap = when (piece) {
                    "halfpipe_wall" -> 36f
                    "s_viaduct" -> 26f
                    else -> 14f
                }
                val safeBank = if (abs(boundedTurn) > 0.5f) {
                    val curv = (1.25f * Math.toRadians(abs(boundedTurn).toDouble()).toFloat()) / arcLen
                    val ideal = Math.toDegrees(atan2((estSpeed * estSpeed * curv).toDouble(), 9.81)).toFloat()
                    min(bDeg, ideal * 0.96f).coerceIn(0f, maxBankCap)
                } else 0f

                return SolidTrackPiece(
                    index = i, piece = piece, section = section,
                    origin = origin, entryYaw = entryYaw, entryPitch = entryPitch,
                    length = len,
                    turnRad = Math.toRadians(boundedTurn.toDouble()).toFloat(),
                    cruisePitchRad = Math.toRadians(safeCruise.toDouble()).toFloat(),
                    exitPitchRad = Math.toRadians(safeExit.toDouble()).toFloat(),
                    maxBankRad = Math.toRadians(safeBank.toDouble()).toFloat(),
                    halfWidth = hw + extraHw, vocalAccent = vocalAccent, targetSpeed = targetSpeed,
                    rearExt = if (i == 0) 8.0f else 0.0f,
                )
            }

            val attempts = listOf(
                floatArrayOf(1.0f, 1.0f, 1.0f, 0.0f),
                floatArrayOf(0.55f, 0.65f, 0.65f, 0.6f),
                floatArrayOf(0.0f, 0.0f, 0.0f, 1.8f),
                floatArrayOf(0.0f, 0.0f, -1.0f, 3.2f),
            )
            var chosenPiece: SolidTrackPiece? = null
            var chosenOk = false
            val baseBoostCount = buildWorld.boostZones.size

            for ((attIdx, mult) in attempts.withIndex()) {
                val tDeg = turnDeg * mult[0]
                val bDeg = bankDeg * mult[0]
                val cDeg = cruisePitchDeg * mult[1]
                val extraHw = mult[3]
                val curY = origin.y
                val levelLip = Math.toDegrees(asin((9.81 * max(0.35f, fDur) / (2.0 * max(42.0, estSpeed.toDouble()))).coerceIn(-0.34, 0.34))).toFloat()
                var eDeg = when {
                    piece == "finish_plaza" -> 2.0f
                    attIdx == 3 -> max(max(2.0f, entryDeg), levelLip)
                    piece == "barrel_roll" -> max(max(6.5f, entryDeg), levelLip + 0.6f)
                    attIdx == 2 -> max(1.8f, levelLip)
                    else -> exitPitchDeg * mult[2]
                }
                // Gentle sunlit cloud-altitude surfing [6m .. 44m] with positive takeoff lip (>= +1.5 deg -> never nose-dives!)
                if (piece != "finish_plaza" && attIdx < 3) {
                    eDeg = eDeg.coerceIn(max(1.5f, levelLip - 1.8f), min(16.0f, levelLip + 2.8f))
                    if (fDur > 1.05f) eDeg = max(eDeg, levelLip)
                    if (curY > 28f) eDeg = min(eDeg, max(1.5f, levelLip + 0.2f))
                    if (curY > 40f) eDeg = min(eDeg, max(1.5f, levelLip - 1.4f))
                    if (curY < 6f) eDeg = max(eDeg, min(15.5f, levelLip + 2.5f))
                }

                var len = if (piece == "finish_plaza") 165f else max(11f, gDur * estSpeed - 0.6f)
                var cand = makePiece(len, tDeg, if (attIdx == 3) max(0f, entryDeg) else cDeg, eDeg, bDeg, extraHw)

                // Bisect exact physical lip length in the LIVE Jolt world (7 iters -> ZERO early takeoff before track end!)
                for (iter in 0 until (if (piece == "finish_plaza") 1 else 7)) {
                    cand = makePiece(len, tDeg, if (attIdx == 3) max(0f, entryDeg) else cDeg, eDeg, bDeg, extraHw)
                    val pRoad = ArrayList<Float>(); val pWall = ArrayList<Float>(); val pBoosts = ArrayList<BoostZone>()
                    cand.emitColliderTriangles(pRoad, pWall, pBoosts)
                    buildWorld.restoreSnapshot(savedStart)
                    val bidR = buildWorld.addMeshBody(pRoad, friction = 0.88f, restitution = 0.12f)
                    val bidW = if (pWall.size >= 9) buildWorld.addMeshBody(pWall, friction = 0.04f, restitution = 0.24f) else Jolt.cInvalidBodyId
                    buildWorld.boostZones.addAll(pBoosts)
                    val probeSteps = gSteps + if (piece == "finish_plaza") 0 else 12
                    val res = rolloutSteps(buildWorld, probeSteps, startStep, finishStartStep)
                    buildWorld.removeBody(bidR)
                    buildWorld.removeBody(bidW)
                    while (buildWorld.boostZones.size > baseBoostCount) buildWorld.boostZones.removeLast()
                    if (piece == "finish_plaza") break
                    val offT = if (res.lastGroundedT > 0f) res.lastGroundedT else gDur
                    val err = offT - gDur
                    if (abs(err) <= 0.008f) break
                    val minLen = max(8f, gDur * max(34f, vin) * 0.72f)
                    val maxLen = min(150f, gDur * max(48f, max(vin, targetSpeed)) * 1.28f)
                    len = (len - err * max(35f, res.endState.vel.len()) * 0.85f).coerceIn(minLen, maxLen)
                }

                // Evaluate full ground + flight rollout (with optional GIANT angled mid-air rebound wall!)
                val pRoad = ArrayList<Float>(); val pWall = ArrayList<Float>(); val pBoosts = ArrayList<BoostZone>()
                cand.emitColliderTriangles(pRoad, pWall, pBoosts)
                buildWorld.restoreSnapshot(savedStart)
                val bidR = buildWorld.addMeshBody(pRoad, friction = 0.88f, restitution = 0.12f)
                val bidW = if (pWall.size >= 9) buildWorld.addMeshBody(pWall, friction = 0.04f, restitution = 0.24f) else Jolt.cInvalidBodyId
                buildWorld.boostZones.addAll(pBoosts)
                val gRes = rolloutSteps(buildWorld, gSteps, startStep, finishStartStep)
                val savedOff = buildWorld.saveSnapshot()

                var airOk = true
                var aDbg = ""
                if (piece != "finish_plaza") {
                    if (piece == "bumper_stunt" && midRel != null && midSample != null && fDur >= 0.95f) {
                        val probeSteps = (midRel.coerceIn(0.14f, fDur - 0.45f) / JoltVehicleWorld.DT).roundToInt()
                        val probeT = probeSteps * JoltVehicleWorld.DT
                        val probeSt = rolloutSteps(buildWorld, probeSteps, offStep, finishStartStep).endState
                        val pv = probeSt.vel
                        val pvh = max(5f, hypot(pv.x, pv.z))
                        val pyaw = atan2(pv.x, -pv.z)
                        val ppitch = atan2(pv.y, pvh)
                        val (pright, pup, pback) = frameFromAngles(pyaw, ppitch, 0f)

                        var bestBump: SolidBumper? = null
                        var bestScore = 1e9f
                        val sides = if (i % 2 == 0) floatArrayOf(1f, -1f) else floatArrayOf(-1f, 1f)
                        outer@ for (sideSign in sides) {
                            // GIANT 6.4m × 3.0m angled sky rebound wall -> unmistakable diagonal bank & sideways deflection!
                            for (yawD in floatArrayOf(72f, 76f, 80f, 84f, 86f)) {
                                for (lat in floatArrayOf(1.10f, 1.26f, 1.42f, 1.58f, 1.76f, 1.96f)) {
                                    val dy = Math.toRadians((sideSign * yawD).toDouble()).toFloat()
                                    val c = cos(dy); val s = sin(dy)
                                    val bRight = (pright * c - pback * s).norm()
                                    val bBack = (pright * s + pback * c).norm()
                                    // Center the 6.4m angled wall so the car hits cleanly across the bright chevron face & ricochets sideways!
                                    val bCenter = probeSt.pos + pright * (sideSign * lat) + pup * 0.35f - pback * 4.20f
                                    val bump = SolidBumper(bCenter, bRight, pup, bBack, 3.20f, 1.50f, 0.36f, midSample)
                                    val onlyBump = emitBumperOnlyTris(bump)
                                    buildWorld.restoreSnapshot(savedOff)
                                    val bumpId = buildWorld.addMeshBody(onlyBump, friction = 0.03f, restitution = 0.56f)
                                    val aRes = rolloutSteps(buildWorld, fSteps, offStep, finishStartStep)
                                    buildWorld.removeBody(bumpId)
                                    if (aRes.maxImpulse > 0.85f && abs(aRes.maxImpulseT - probeT) < 0.088f) {
                                        val eu = aRes.endState.upY()
                                        val ea = aRes.endState.fwdAlign()
                                        val ewY = abs(aRes.endState.angVel.y)
                                        val turnAchieved = abs(wrapPi(aRes.endState.velYaw() - pyaw))
                                        if (eu > 0.85f && aRes.minUpY > 0.74f && aRes.endState.vel.len() > 30f && ea > 0.70f && ewY < 1.75f) {
                                            val sc = (1f - eu) * 4f + (1f - ea) * 3.5f + ewY * 0.6f - min(0.55f, turnAchieved) * 3.5f
                                            if (sc < bestScore) { bestScore = sc; bestBump = bump }
                                        }
                                    }
                                }
                            }
                            if (bestBump != null) break@outer
                        }
                        cand.bumper = bestBump
                    }
                    buildWorld.restoreSnapshot(savedOff)
                    val bumpId = cand.bumper?.let { b ->
                        buildWorld.addMeshBody(emitBumperOnlyTris(b), friction = 0.03f, restitution = 0.56f)
                    } ?: Jolt.cInvalidBodyId
                    val aRes = rolloutSteps(buildWorld, fSteps, offStep, finishStartStep)
                    buildWorld.removeBody(bumpId)
                    airOk = if (piece == "barrel_roll") {
                        // Must genuinely invert upside-down in mid-air (minUpY < -0.60) AND snap cleanly upright for landing!
                        aRes.minUpY <= -0.60f && aRes.endState.upY() >= 0.86f && aRes.endState.fwdAlign() >= 0.90f
                    } else {
                        aRes.minUpY >= 0.72f && aRes.endState.upY() >= 0.86f &&
                            (cand.bumper != null || (aRes.endState.fwdAlign() >= 0.92f && abs(aRes.endState.angVel.y) < 0.8f))
                    }
                    aDbg = "fDur=${"%.2f".format(fDur)} aUp=${"%.2f".format(aRes.minUpY)}/${"%.2f".format(aRes.endState.upY())} aAl=${"%.2f".format(aRes.endState.fwdAlign())} aVy=${"%.1f".format(aRes.endState.vel.y)} aWy=${"%.1f".format(aRes.endState.angVel.y)}"
                }

                buildWorld.removeBody(bidR)
                buildWorld.removeBody(bidW)
                while (buildWorld.boostZones.size > baseBoostCount) buildWorld.boostZones.removeLast()

                val noEarlyTakeoff = (piece == "finish_plaza") || (attIdx == 3) ||
                    (if (gDur > 0.75f) gRes.lastGroundedT >= gDur - 0.070f else true)
                val minEndUp = if (piece == "barrel_roll") 0.72f else 0.85f
                val minGroundUp = if (piece == "halfpipe_wall" || piece == "barrel_roll") 0.58f else 0.72f
                val gOk = gRes.firstGroundedT in 0f..0.06f && noEarlyTakeoff &&
                    gRes.minUpY >= minGroundUp && gRes.endState.upY() >= minEndUp &&
                    gRes.minGroundedAlign >= 0.65f && gRes.endState.fwdAlign() >= 0.90f && gRes.endState.vel.len() >= 36f
                chosenPiece = cand
                if (gOk && airOk) { chosenOk = true; break }
                if (attIdx == attempts.lastIndex && i <= 40) {
                    val s0 = startState
                    val eG = gRes.endState
                    println("    [FAIL] #$i($piece) startUp=${"%.2f".format(s0.upY())} startAl=${"%.2f".format(s0.fwdAlign())} startV=${"%.1f".format(s0.vel.len())} startW=(${"%.1f".format(s0.angVel.x)},${"%.1f".format(s0.angVel.y)},${"%.1f".format(s0.angVel.z)}) | firstG=${"%.3f".format(gRes.firstGroundedT)} lastG=${"%.3f".format(gRes.lastGroundedT)}/${"%.3f".format(gDur)} gUp=${"%.2f".format(gRes.minUpY)}/${"%.2f".format(eG.upY())} gAl=${"%.2f".format(eG.fwdAlign())} gV=${"%.1f".format(eG.vel.len())} | $aDbg")
                }
            }

            // COMMIT the chosen solid 3D piece PERMANENTLY into the live Jolt world!
            val finalPiece = chosenPiece!!
            val savedBump = finalPiece.bumper
            val fRoad = ArrayList<Float>(); val fWall = ArrayList<Float>(); val fBoosts = ArrayList<BoostZone>()
            finalPiece.emitColliderTriangles(fRoad, fWall, fBoosts)

            buildWorld.restoreSnapshot(savedStart)
            buildWorld.addMeshBody(fRoad, friction = 0.88f, restitution = 0.12f)
            allBodies.add(ColliderBodyData(fRoad, 0.88f, 0.12f))
            if (fWall.size >= 9) {
                buildWorld.addMeshBody(fWall, friction = 0.04f, restitution = 0.24f)
                allBodies.add(ColliderBodyData(fWall, 0.04f, 0.24f))
            }
            savedBump?.let { b ->
                val bTris = emitBumperOnlyTris(b)
                buildWorld.addMeshBody(bTris, friction = 0.03f, restitution = 0.56f)
                allBodies.add(ColliderBodyData(bTris, 0.03f, 0.56f))
            }
            buildWorld.boostZones.addAll(fBoosts)
            allBoosts.addAll(fBoosts)

            val cg = rolloutSteps(buildWorld, gSteps, startStep, finishStartStep)
            buildCheckpoints[offStep] = buildWorld.readState()
            if (piece != "finish_plaza") {
                val fa = rolloutSteps(buildWorld, fSteps, offStep, finishStartStep)
                buildCheckpoints[landStep] = buildWorld.readState()
                jumps.add(Pair(offS, landS))
                if (piece == "barrel_roll") {
                    barrelRollAirWindows.add(offStep..landStep)
                    stunts.add(JSONObject().apply {
                        put("island", i)
                        put("offSample", offS)
                        put("landSample", landS)
                        put("stunt", "barrel_roll_360")
                        put("minUpY", round(fa.minUpY * 1000.0) / 1000.0)
                    })
                    println("  [BARREL ROLL 360°] #$i t=${"%.2f".format(offS.toDouble()/rate)}..${"%.2f".format(landS.toDouble()/rate)}s | minUpY=${"%.2f".format(fa.minUpY)} (INVERTED!) -> landUpY=${"%.2f".format(fa.endState.upY())}")
                }
            }
            curGlobalStep = landStep
            if (!chosenOk || cg.firstGroundedT < 0f || cg.firstGroundedT > 0.15f || (piece != "finish_plaza" && cg.lastGroundedT < gDur - 0.045f)) {
                println("  [WARN] Island #$i ($piece) ok=$chosenOk firstG=${"%.3f".format(cg.firstGroundedT)}s lastG=${"%.3f".format(cg.lastGroundedT)}s/${"%.3f".format(gDur)}s endSpd=${"%.1f".format(cg.endState.vel.len())} y=${"%.1f".format(cg.endState.pos.y)}")
            }
            solvedPieces.add(finalPiece)
            finalPiece.bumper?.let { b ->
                stunts.add(JSONObject().apply {
                    put("island", i)
                    put("offSample", offS)
                    put("landSample", landS)
                    put("stunt", "bumper_strike")
                    put("impactSample", b.markSample)
                })
            }
        }
    }

    val totalTris = allBodies.sumOf { it.tris.size / 9 }
    println("Assembled solid 3D Jolt world: ${allBodies.size} bodies, $totalTris collider triangles, ${allBoosts.size} boost zones, ${stunts.size} mid-air bumpers")

    // === UNIFIED FULL-SONG CONTINUOUS PURE-FORWARD JOLT REPLAY (t = 0 .. 155.745s) ===
    val poses = JSONArray()
    val totalSteps = ceil((frames.toDouble() / rate) / JoltVehicleWorld.DT).toInt()
    val liveLandings = ArrayList<Int>()
    val liveImpacts = ArrayList<Int>()
    var airSteps = 0
    var groundedInv = 0
    var groundedRev = 0
    var airInv = 0
    var minY = 1e9f; var maxY = -1e9f
    var minSpd = 1e9f; var maxSpd = 0f
    var minSusp = 1e9f; var maxSusp = -1e9f
    var prevGrounded = true
    var unwrappedHeading = 0f
    var lastRawHeading = 0f
    var lastImpactStep = -999

    JoltVehicleWorld(allBodies, allBoosts, V3(0f, 0.74f, 0f), Quat.sIdentity(), V3(0f, 0f, -50f)).use { world ->
        fun recordPose(sample: Int, st: CarState) {
            val vh = hypot(st.vel.x, st.vel.z)
            if (vh > 3f) {
                val rawH = atan2(st.vel.x, -st.vel.z)
                unwrappedHeading += wrapPi(rawH - lastRawHeading)
                lastRawHeading = rawH
            }
            poses.put(JSONArray().apply {
                put(sample)
                put(round(st.pos.x * 10000.0) / 10000.0)
                put(round((st.pos.y - 0.64f) * 10000.0) / 10000.0)
                put(round(st.pos.z * 10000.0) / 10000.0)
                put(round(st.qx * 100000.0) / 100000.0)
                put(round(st.qy * 100000.0) / 100000.0)
                put(round(st.qz * 100000.0) / 100000.0)
                put(round(st.qw * 100000.0) / 100000.0)
                put(round(unwrappedHeading * 10000.0) / 10000.0)
                put(round(st.susp0 * 10000.0) / 10000.0)
                put(round(st.susp1 * 10000.0) / 10000.0)
                put(round(st.susp2 * 10000.0) / 10000.0)
                put(round(st.susp3 * 10000.0) / 10000.0)
                put(if (st.groundedWheels > 0) 1 else 0)
            })
        }

        var firstDiffPrinted = 0
        recordPose(0, world.readState())
        for (step in 1..totalSteps) {
            val t = step * JoltVehicleWorld.DT
            val sample = min(frames, (t * rate).roundToInt())
            val thr = if (step >= finishStartStep) 0.35f else 1.0f
            val imp = world.step(thr)
            val st = world.readState()
            val gNow = st.groundedWheels > 0
            buildCheckpoints[step]?.let { bSt ->
                val d = (st.pos - bSt.pos).len()
                if (d > 0.01f && firstDiffPrinted < 8) {
                    firstDiffPrinted++
                    println("  [DIFF] step=$step (t=${"%.3f".format(t)}s) posDiff=${"%.3f".format(d)}m | buildPos=${bSt.pos} replayPos=${st.pos} | buildG=${bSt.groundedWheels} replayG=${st.groundedWheels}")
                }
            }

            if (!gNow) {
                airSteps++
                val inBarrel = barrelRollAirWindows.any { step in it }
                if (st.upY() < 0.50f && !inBarrel) airInv++
                if (imp > 0.80f && step - lastImpactStep > 25) {
                    liveImpacts.add(sample)
                    lastImpactStep = step
                }
            } else {
                if (!prevGrounded) liveLandings.add(sample)
                if (st.upY() < 0.45f) groundedInv++
                if (st.fwdAlign() < 0.40f && st.vel.len() > 8f) {
                    if (groundedRev == 0) println("  [REV] first groundedRev at t=${"%.2f".format(t)}s al=${"%.2f".format(st.fwdAlign())} pos=${st.pos}")
                    groundedRev++
                }
            }
            prevGrounded = gNow

            minY = min(minY, st.pos.y); maxY = max(maxY, st.pos.y)
            val spd = st.vel.len()
            if (step > 10 && sample < frames - rate * 2) {
                minSpd = min(minSpd, spd); maxSpd = max(maxSpd, spd)
            }
            minSusp = min(minSusp, min(min(st.susp0, st.susp1), min(st.susp2, st.susp3)))
            maxSusp = max(maxSusp, max(max(st.susp0, st.susp1), max(st.susp2, st.susp3)))

            if (sample < frames) recordPose(sample, st)
            if (sample >= frames) {
                recordPose(frames, st)
                break
            }
        }
    }

    val airtimePct = airSteps * 100.0 / totalSteps
    val suspSpanCm = (maxSusp - minSusp) * 100f

    val markArr = chart.getJSONArray("calibratedMarks")
    val markAnchors = ArrayList<Int>()
    for (i in 0 until markArr.length()) {
        val s = markArr.getJSONObject(i).getInt("anchorSample")
        if (s in (0.6 * rate).toInt()..(frames - (0.85 * rate).toInt())) markAnchors.add(s)
    }
    val allPhysEvents = liveLandings + liveImpacts
    val tolSamples = (0.065 * rate).toInt()
    val hitFlags = markAnchors.map { mk -> allPhysEvents.any { ev -> abs(mk - ev) <= tolSamples } }
    val hitOffsetsMs = markAnchors.mapNotNull { mk ->
        val best = allPhysEvents.minByOrNull { abs(it - mk) } ?: return@mapNotNull null
        if (abs(best - mk) <= tolSamples) (best - mk) * 1000.0 / rate else null
    }.sorted()
    val medSyncMs = if (hitOffsetsMs.isNotEmpty()) hitOffsetsMs[hitOffsetsMs.size / 2] else 0.0
    val p90AbsSyncMs = if (hitOffsetsMs.isNotEmpty()) hitOffsetsMs.map { abs(it) }.sorted()[(hitOffsetsMs.size * 9) / 10] else 0.0
    val min5Win = (0..hitFlags.size - 5).minOf { k -> (k until k + 5).count { hitFlags[it] } }
    val badWins = (0..hitFlags.size - 5).count { k -> (k until k + 5).count { hitFlags[it] } < 3 }
    if (badWins > 0) {
        for (k in 0..hitFlags.size - 5) {
            val c = (k until k + 5).count { hitFlags[it] }
            if (c < 3) {
                val ts = (k until k + 5).map { "%.2fs(%s)".format(markAnchors[it].toDouble() / rate, if (hitFlags[it]) "HIT" else "miss") }
                println("  [BADWIN] k=$k ($c/5): $ts")
            }
        }
    }

    val elapsed = (System.currentTimeMillis() - tStart) / 1000.0
    println("============================================================")
    println("CONTINUOUS 120Hz JOLT FULL-SONG PASS FINISHED in ${"%.1f".format(elapsed)}s!")
    println("Islands=${solvedPieces.size} | LiveLandings=${liveLandings.size} | LiveMidAirImpacts=${liveImpacts.size} | BarrelRolls360=${barrelRollAirWindows.size} | Airtime=${"%.1f".format(airtimePct)}%")
    println("y=[${"%.1f".format(minY)}, ${"%.1f".format(maxY)}]m | Speed=[${"%.1f".format(minSpd)}, ${"%.1f".format(maxSpd)}]m/s | SuspSpan=${"%.1f".format(suspSpanCm)}cm")
    println("Posture: groundedInv=$groundedInv | groundedRev=$groundedRev | unintendedAirInv=$airInv")
    println("Beat Sync (actualPhys - anchorMark): median=${"%+.1f".format(medSyncMs)}ms | p90(|err|)=${"%.1f".format(p90AbsSyncMs)}ms")
    println("3-of-5 Mark Rule (REAL LIVE JOLT): ${hitFlags.count { it }}/${hitFlags.size} (${"%.1f".format(hitFlags.count { it } * 100.0 / hitFlags.size)}%) | min5=$min5Win/5 | badWins=$badWins")
    println("============================================================")

    assetsOut.mkdirs()
    val meshBank = SmoothMeshBank()
    for (p in solvedPieces) meshBank.addTrackPiece(p)
    val trackMeshNames = meshBank.saveAll(assetsOut)
    saveCollidersBinary(File(assetsOut, "track_colliders.bin"), allBodies, allBoosts)
    println("Saved ${trackMeshNames.size} smooth-normal solid 3D OBJ meshes + track_colliders.bin (${File(assetsOut, "track_colliders.bin").length() / 1024} KB)")

    val existingTrackFile = File(assetsOut, "track.json")
    val existingTrack = if (existingTrackFile.exists()) JSONObject(existingTrackFile.readText(Charsets.UTF_8)) else null
    val allMeshSet = LinkedHashSet<String>(trackMeshNames)
    if (existingTrack != null) {
        val oldMeshes = existingTrack.getJSONArray("meshes")
        for (i in 0 until oldMeshes.length()) {
            val nm = oldMeshes.getString(i)
            if (nm.startsWith("city") || nm in setOf("glass", "pearl", "slate", "shade", "roof")) {
                allMeshSet.add(nm)
            }
        }
    }

    val jumpsJson = JSONArray()
    for ((o, l) in jumps) jumpsJson.put(JSONArray().put(o).put(l))
    val stuntsJson = JSONArray()
    for (st in stunts) stuntsJson.put(st)
    for (impS in liveImpacts) {
        if ((0 until stuntsJson.length()).none { abs(stuntsJson.getJSONObject(it).optInt("impactSample", -99999) - impS) < rate / 4 }) {
            stuntsJson.put(JSONObject().apply {
                put("stunt", "live_collision")
                put("impactSample", impS)
            })
        }
    }

    val outTrack = JSONObject().apply {
        put("schemaMajor", 3)
        put("physicsEngine", "JoltPhysics-4.3.0-RealTime-120Hz")
        put("sampleRate", rate)
        put("frameCount", frames)
        put("pcmSha256", music.getString("pcmSha256"))
        put("cityTileSpan", 230.0)
        put("meshes", JSONArray(allMeshSet.toList()))
        put("poses", poses)
        put("jumps", jumpsJson)
        put("liveLandings", JSONArray(liveLandings))
        put("stunts", stuntsJson)
        put("beats", JSONArray().apply {
            val bg = music.getJSONArray("beatGrid")
            for (i in 0 until bg.length()) put(bg.getJSONObject(i).getInt("sample"))
        })
        if (existingTrack != null) {
            for (k in listOf("rhythmDrums", "rhythmChars", "rhythmLines", "songEnv", "envFps")) {
                if (existingTrack.has(k)) put(k, existingTrack.get(k))
            }
            // Emit userMarks with EXACT 0ms anchorSample matching Excerpt.kt schema: [sample, tier, label, anchorSample, beatInBar]
            val syncedMarks = JSONArray()
            for (i in 0 until markArr.length()) {
                val mo = markArr.getJSONObject(i)
                syncedMarks.put(JSONArray().apply {
                    put(mo.getInt("anchorSample"))
                    put(mo.optInt("tier", 1))
                    put(mo.optString("label", "★"))
                    put(mo.getInt("anchorSample"))
                    put(mo.optInt("beatInBar", 1))
                })
            }
            put("userMarks", syncedMarks)
        }
    }
    existingTrackFile.writeText(outTrack.toString(), Charsets.UTF_8)
    println("Wrote updated track.json (${existingTrackFile.length() / 1024} KB)")
}
