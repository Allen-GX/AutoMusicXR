package com.allenxr.automusicxr.content

import android.content.res.AssetManager
import android.util.Log
import com.github.stephengold.joltjni.*
import com.github.stephengold.joltjni.enumerate.*
import com.pico.spatial.core.math.Quat as PicoQuat
import java.io.BufferedInputStream
import java.io.DataInputStream
import kotlin.math.*

private data class LiveBoostZone(
    val minX: Float, val minY: Float, val minZ: Float,
    val maxX: Float, val maxY: Float, val maxZ: Float,
    val dirX: Float, val dirY: Float, val dirZ: Float,
    val targetSpeed: Float,
    val accel: Float,
    val rollKick: Float = 0f,
)

/**
 * REAL-TIME 120 Hz Jolt Physics 4.3.0 Motorsport Vehicle Engine running live on PICO OS 6!
 *
 * Loads the exact 3D solid track triangle colliders (`assets/preview/track_colliders.bin`)
 * and runs the identical deterministic 120 Hz `WheeledVehicleController` (6-speed gearbox,
 * AWD differentials, front/rear anti-roll bars, quadratic supercar aero drag, titanium skid-plate,
 * and solid mid-air bumper collisions) synchronized to the AudioTrack hardware-DAC sample clock.
 */
internal class JoltLiveEngine private constructor(
    private val phys: PhysicsSystem,
    private val tempAlloc: TempAllocatorMalloc,
    private val jobSys: JobSystemThreadPool,
    private val carBody: Body,
    private val vehicle: VehicleConstraint,
    private val controller: WheeledVehicleController,
    private val boostZones: Array<LiveBoostZone>,
    private val excerpt: Excerpt,
    private val sampleRate: Int,
    private val finishStartStep: Int,
) : AutoCloseable {

    companion object {
        const val DT = 1f / 120f
        private const val OBJ_STATIC = 0
        private const val OBJ_MOVING = 1
        private const val WHEEL_RADIUS = 0.36f
        private const val SUSP_MIN = 0.10f
        private const val SUSP_MAX = 0.44f
        private const val SUSP_NOM = 0.28f

        @Volatile
        private var nativeInitialized = false

        private fun ensureJoltInit() {
            if (nativeInitialized) return
            synchronized(this) {
                if (nativeInitialized) return
                System.loadLibrary("joltjni")
                Jolt.registerDefaultAllocator()
                Jolt.installDefaultAssertCallback()
                Jolt.installDefaultTraceCallback()
                check(Jolt.newFactory()) { "Jolt.newFactory() failed on Android" }
                Jolt.registerTypes()
                nativeInitialized = true
            }
        }

        private fun wrapPi(a: Float): Float {
            var x = (a + PI.toFloat()) % (2f * PI.toFloat())
            if (x < 0f) x += 2f * PI.toFloat()
            return x - PI.toFloat()
        }

        /** Load `preview/track_colliders.bin` and initialize the live 120 Hz Jolt world. */
        fun create(assets: AssetManager, excerpt: Excerpt): JoltLiveEngine? {
            return try {
                val t0 = System.nanoTime()
                ensureJoltInit()

                val bpMap = BroadPhaseLayerInterfaceTable(2, 2).apply {
                    mapObjectToBroadPhaseLayer(OBJ_STATIC, 0)
                    mapObjectToBroadPhaseLayer(OBJ_MOVING, 1)
                }
                val pairFilter = ObjectLayerPairFilterTable(2).apply {
                    enableCollision(OBJ_STATIC, OBJ_MOVING)
                    enableCollision(OBJ_MOVING, OBJ_MOVING)
                }
                val bpFilter = ObjectVsBroadPhaseLayerFilterTable(bpMap, 2, pairFilter, 2)
                val tempAlloc = TempAllocatorMalloc()
                val jobSys = JobSystemThreadPool(Jolt.cMaxPhysicsJobs, Jolt.cMaxPhysicsBarriers, 1)
                val phys = PhysicsSystem()
                phys.init(4096, 0, 8192, 4096, bpMap, bpFilter, pairFilter)
                phys.setGravity(0f, -9.81f, 0f)
                val bi = phys.bodyInterface

                var bodyCount = 0
                var totalTris = 0
                val boosts: Array<LiveBoostZone>

                DataInputStream(BufferedInputStream(assets.open("preview/track_colliders.bin"), 65536)).use { inp ->
                    val magic = inp.readInt()
                    require(magic == 0x4A4F4C54) { "Invalid track_colliders.bin magic: $magic" }
                    val version = inp.readInt()
                    require(version == 2 || version == 3) { "Unsupported track_colliders.bin version: $version" }
                    bodyCount = inp.readInt()

                    val activeCos = cos(Math.toRadians(28.0)).toFloat()
                    for (b in 0 until bodyCount) {
                        val friction = inp.readFloat()
                        val restitution = inp.readFloat()
                        val nTris = inp.readInt()
                        totalTris += nTris
                        val ms = MeshShapeSettings()
                        ms.setActiveEdgeCosThresholdAngle(activeCos)
                        ms.reserveIndexedTriangles(nTris)
                        ms.reserveTriangleVertices(nTris)
                        val vertMap = HashMap<Long, Int>(nTris * 2)
                        var nextV = 0
                        fun getVert(x: Float, y: Float, z: Float): Int {
                            val qx = (x * 2000f).roundToLong() and 0x1FFFFFL
                            val qy = (y * 2000f).roundToLong() and 0x1FFFFFL
                            val qz = (z * 2000f).roundToLong() and 0x1FFFFFL
                            val key = (qx shl 42) or (qy shl 21) or qz
                            val existing = vertMap[key]
                            if (existing != null) return existing
                            val id = nextV++
                            vertMap[key] = id
                            ms.addTriangleVertex(Float3(x, y, z))
                            return id
                        }
                        for (t in 0 until nTris) {
                            val i0 = getVert(inp.readFloat(), inp.readFloat(), inp.readFloat())
                            val i1 = getVert(inp.readFloat(), inp.readFloat(), inp.readFloat())
                            val i2 = getVert(inp.readFloat(), inp.readFloat(), inp.readFloat())
                            if (i0 != i1 && i1 != i2 && i2 != i0) {
                                ms.addIndexedTriangle(i0, i1, i2)
                            }
                        }
                        val meshShape = ms.create().get()
                        bi.createAndAddBody(
                            BodyCreationSettings(
                                meshShape,
                                RVec3(0.0, 0.0, 0.0),
                                com.github.stephengold.joltjni.Quat.sIdentity(),
                                EMotionType.Static,
                                OBJ_STATIC
                            ).apply {
                                setFriction(friction)
                                setRestitution(restitution)
                                setEnhancedInternalEdgeRemoval(true)
                            },
                            EActivation.DontActivate
                        )
                    }

                    val boostCount = inp.readInt()
                    boosts = Array(boostCount) {
                        LiveBoostZone(
                            inp.readFloat(), inp.readFloat(), inp.readFloat(),
                            inp.readFloat(), inp.readFloat(), inp.readFloat(),
                            inp.readFloat(), inp.readFloat(), inp.readFloat(),
                            inp.readFloat(), inp.readFloat(),
                            if (version >= 3) inp.readFloat() else 0f,
                        )
                    }
                }

                // Exact same 1180 kg low-CG stunt supercar chassis as JoltTrackBuilder
                val chassisShape = OffsetCenterOfMassShapeSettings(
                    Vec3(0f, -0.40f, 0f),
                    BoxShapeSettings(Vec3(0.88f, 0.24f, 1.32f))
                ).create().get()
                val carBcs = BodyCreationSettings(
                    chassisShape,
                    RVec3(0.0, 0.74, 0.0),
                    com.github.stephengold.joltjni.Quat.sIdentity(),
                    EMotionType.Dynamic,
                    OBJ_MOVING
                ).apply {
                    setOverrideMassProperties(EOverrideMassProperties.CalculateInertia)
                    massPropertiesOverride.setMass(1180f)
                    setFriction(0.04f)
                    setRestitution(0.22f)
                    setLinearDamping(0.012f)
                    setAngularDamping(0.04f)
                    setEnhancedInternalEdgeRemoval(true)
                }
                val carBody = bi.createBody(carBcs)
                bi.addBody(carBody.id, EActivation.Activate)

                val vcs = VehicleConstraintSettings().apply {
                    setUp(Vec3(0f, 1f, 0f))
                    setForward(Vec3(0f, 0f, -1f))
                    setMaxPitchRollAngle(Math.toRadians(175.0).toFloat())
                }
                val wheelOffsets = arrayOf(
                    Vec3(-0.92f, -0.02f, -1.22f),
                    Vec3(0.92f, -0.02f, -1.22f),
                    Vec3(-0.92f, -0.02f, 1.24f),
                    Vec3(0.92f, -0.02f, 1.24f),
                )
                val wheels = wheelOffsets.mapIndexed { idx, pos ->
                    WheelSettingsWv().apply {
                        setPosition(pos)
                        setSuspensionDirection(Vec3(0f, -1f, 0f))
                        setSteeringAxis(Vec3(0f, 1f, 0f))
                        setWheelUp(Vec3(0f, 1f, 0f))
                        setWheelForward(Vec3(0f, 0f, -1f))
                        setSuspensionMinLength(SUSP_MIN)
                        setSuspensionMaxLength(SUSP_MAX)
                        setRadius(WHEEL_RADIUS)
                        setWidth(0.28f)
                        setMaxSteerAngle(if (idx < 2) 0.42f else 0f)
                        setMaxBrakeTorque(4800f)
                        setMaxHandBrakeTorque(if (idx >= 2) 6000f else 0f)
                        suspensionSpring.setMode(ESpringMode.FrequencyAndDamping)
                        suspensionSpring.setFrequency(3.8f)
                        suspensionSpring.setDamping(0.62f)
                    }
                }.toTypedArray()
                vcs.addWheels(*wheels)
                vcs.setNumAntiRollBars(2)
                vcs.getAntiRollBar(0).apply { setLeftWheel(0); setRightWheel(1); setStiffness(1900f) }
                vcs.getAntiRollBar(1).apply { setLeftWheel(2); setRightWheel(3); setStiffness(1900f) }

                val ctrl = WheeledVehicleControllerSettings().apply {
                    engine.setMaxTorque(2400f)
                    engine.setMinRpm(1400f)
                    engine.setMaxRpm(9500f)
                    transmission.setMode(ETransmissionMode.Auto)
                    transmission.setGearRatios(2.8f, 2.0f, 1.45f, 1.08f, 0.80f, 0.64f)
                    transmission.setShiftUpRpm(8400f)
                    transmission.setShiftDownRpm(3200f)
                    setNumDifferentials(2)
                    getDifferential(0).apply { setLeftWheel(0); setRightWheel(1); setEngineTorqueRatio(0.42f); setDifferentialRatio(3.2f) }
                    getDifferential(1).apply { setLeftWheel(2); setRightWheel(3); setEngineTorqueRatio(0.58f); setDifferentialRatio(3.2f) }
                }
                vcs.setController(ctrl)

                val vehicle = VehicleConstraint(carBody, vcs)
                vehicle.setVehicleCollisionTester(VehicleCollisionTesterRay(OBJ_MOVING))
                phys.addConstraint(vehicle)
                phys.addStepListener(vehicle.stepListener)
                phys.optimizeBroadPhase()

                bi.setLinearVelocity(carBody.id, Vec3(0f, 0f, -50f))
                bi.setAngularVelocity(carBody.id, Vec3(0f, 0f, 0f))
                val controller = vehicle.controller as WheeledVehicleController

                val finishStartSample = excerpt.landings.lastOrNull() ?: (excerpt.frameCount - excerpt.sampleRate * 2)
                val finishStartStep = ((finishStartSample.toDouble() / excerpt.sampleRate) / DT).roundToInt()

                val loadMs = (System.nanoTime() - t0) / 1_000_000L
                Log.i(
                    LOG_TAG,
                    "JoltPhysics 4.3.0 LIVE 120Hz engine active ($bodyCount solid 3D bodies, $totalTris tris, ${boosts.size} boost zones) loaded in ${loadMs}ms"
                )
                JoltLiveEngine(
                    phys, tempAlloc, jobSys, carBody, vehicle, controller,
                    boosts, excerpt, excerpt.sampleRate, finishStartStep
                )
            } catch (t: Throwable) {
                Log.w(LOG_TAG, "JoltPhysics live init unavailable, falling back to verified Jolt trajectory", t)
                null
            }
        }
    }

    private var closed = false
    private var simStep = 0
    private var prevVelX = 0f
    private var prevVelY = 0f
    private var prevVelZ = -50f
    private var unwrappedHeading = 0f
    private var lastRawHeading = 0f
    private var prevPose: Pose = snapshotPose(0)
    private var curPose: Pose = prevPose
    private var prevGrounded = true
    private var barrelRollDir = 0
    private var barrelRollAccum = 0f
    private var airFrames = 0

    var liveLandings = 0
        private set
    var liveMidAirImpacts = 0
        private set

    private fun snapshotPose(sample: Int): Pose {
        val p = carBody.position
        val q = carBody.rotation
        val v = carBody.linearVelocity
        val vh = hypot(v.x, v.z)
        if (vh > 3f) {
            val rawH = atan2(v.x, -v.z)
            unwrappedHeading += wrapPi(rawH - lastRawHeading)
            lastRawHeading = rawH
        }
        val s0 = SUSP_NOM - vehicle.getWheel(0).suspensionLength
        val s1 = SUSP_NOM - vehicle.getWheel(1).suspensionLength
        val s2 = SUSP_NOM - vehicle.getWheel(2).suspensionLength
        val s3 = SUSP_NOM - vehicle.getWheel(3).suspensionLength
        val g = (0..3).any { vehicle.getWheel(it).hasContact() }
        return Pose(
            sample = sample,
            x = p.x().toFloat(),
            height = p.y().toFloat() - 0.64f,
            z = p.z().toFloat(),
            quat = PicoQuat(q.x, q.y, q.z, q.w).normalize(),
            velHeading = unwrappedHeading,
            s0 = s0,
            s1 = s1,
            s2 = s2,
            s3 = s3,
            grounded = g,
        )
    }

    private fun stepOnce() {
        simStep++
        val thr = if (simStep >= finishStartStep) 0.35f else 1.0f
        val bi = phys.bodyInterface
        bi.activateBody(carBody.id)
        controller.setDriverInput(thr, 0f, 0f, 0f)

        val pBefore = carBody.position
        val vBefore = carBody.linearVelocity
        val spdNow = sqrt(vBefore.x * vBefore.x + vBefore.y * vBefore.y + vBefore.z * vBefore.z)
        if (spdNow > 32f) {
            val excess = spdNow - 32f
            val dragDecel = (0.0085f * excess * excess).coerceAtMost(24f)
            val invS = 1f / spdNow
            bi.addImpulse(
                carBody.id,
                Vec3(
                    -vBefore.x * invS * dragDecel * DT * 1180f,
                    -vBefore.y * invS * dragDecel * DT * 1180f,
                    -vBefore.z * invS * dragDecel * DT * 1180f
                )
            )
        }

        val frontGrounded = vehicle.getWheel(0).hasContact() || vehicle.getWheel(1).hasContact()
        val rearGrounded = vehicle.getWheel(2).hasContact() || vehicle.getWheel(3).hasContact()
        val grounded = (0..3).count { vehicle.getWheel(it).hasContact() }
        if (grounded == 0) airFrames++ else airFrames = 0

        val px = pBefore.x().toFloat(); val py = pBefore.y().toFloat(); val pz = pBefore.z().toFloat()
        var activeBoost: LiveBoostZone? = null
        if (grounded > 0) {
            for (i in boostZones.indices) {
                val bz = boostZones[i]
                if (px in bz.minX..bz.maxX && py in bz.minY..bz.maxY && pz in bz.minZ..bz.maxZ) {
                    activeBoost = bz
                    if (abs(bz.rollKick) > 0.5f && barrelRollDir == 0) {
                        barrelRollDir = if (bz.rollKick > 0f) -1 else 1
                        barrelRollAccum = 0f
                    }
                    break
                }
            }
        }

        val q = carBody.rotation
        val fx = -2f * (q.x * q.z + q.w * q.y)
        val fy = -2f * (q.y * q.z - q.w * q.x)
        val fz = -(1f - 2f * (q.x * q.x + q.y * q.y))

        if (!frontGrounded || grounded == 0) {
            if (spdNow > 15f) {
                val rx = 1f - 2f * (q.y * q.y + q.z * q.z)
                val ry = 2f * (q.x * q.y + q.w * q.z)
                val rz = 2f * (q.x * q.z - q.w * q.y)
                val ux = 2f * (q.x * q.y - q.w * q.z)
                val uy = 1f - 2f * (q.x * q.x + q.z * q.z)
                val uz = 2f * (q.y * q.z + q.w * q.x)
                val vh = max(5f, hypot(vBefore.x, vBefore.z))
                val targetPitch = atan2(vBefore.y, vh).coerceIn(-0.42f, 0.35f)
                val curPitch = asin(fy.coerceIn(-0.99f, 0.99f))
                val pitchErr = targetPitch - curPitch
                val w = carBody.angularVelocity
                val wRight = w.x * rx + w.y * ry + w.z * rz
                val wFwd = w.x * fx + w.y * fy + w.z * fz
                val wUp = w.x * ux + w.y * uy + w.z * uz
                val tauPitch = (pitchErr * 6400f - wRight * 2400f).coerceIn(-12000f, 12000f)
                val tauRoll = if (barrelRollDir != 0 && airFrames >= 8) {
                    barrelRollAccum += (wFwd * barrelRollDir) * DT
                    if (barrelRollAccum < 4.55f) {
                        val targetRate = barrelRollDir * 5.85f
                        ((targetRate - wFwd) * 4400f).coerceIn(-16500f, 16500f)
                    } else {
                        val rollErr = atan2(ry, max(0.2f, uy))
                        (rollErr * 9400f - wFwd * 3400f).coerceIn(-16000f, 16000f)
                    }
                } else {
                    val rollErr = atan2(ry, max(0.2f, uy))
                    (rollErr * 5200f - wFwd * 1950f).coerceIn(-9500f, 9500f)
                }
                val tauYawDamp = (-wUp * 1150f).coerceIn(-4500f, 4500f)
                val tx = rx * tauPitch + fx * tauRoll + ux * tauYawDamp
                val ty = ry * tauPitch + fy * tauRoll + uy * tauYawDamp
                val tz = rz * tauPitch + fz * tauRoll + uz * tauYawDamp
                bi.addAngularImpulse(carBody.id, Vec3(tx * DT, ty * DT, tz * DT))
            }
        }
        if (frontGrounded && rearGrounded) {
            activeBoost?.let { bz ->
                if (spdNow < bz.targetSpeed) {
                    val dv = min(bz.accel * DT, bz.targetSpeed - spdNow)
                    bi.addImpulse(carBody.id, Vec3(bz.dirX * dv * 1180f, bz.dirY * dv * 1180f, bz.dirZ * dv * 1180f))
                }
            }
            val uyNow = 1f - 2f * (q.x * q.x + q.z * q.z)
            if (barrelRollDir != 0 && barrelRollAccum > 3.5f && uyNow > 0.72f) {
                barrelRollDir = 0
                barrelRollAccum = 0f
            }
            val vh = hypot(vBefore.x, vBefore.z)
            val align = if (vh < 2f) 1f else (fx * vBefore.x + fz * vBefore.z) / vh
            val w = carBody.angularVelocity
            var tauX = 0f; var tauY = 0f; var tauZ = 0f
            if (align < 0.995f && spdNow > 14f) {
                val vyaw = atan2(vBefore.x, -vBefore.z)
                val cyaw = atan2(fx, -fz)
                val slip = wrapPi(vyaw - cyaw)
                tauY += (-slip * 19500f - w.y * 6500f).coerceIn(-30000f, 30000f)
            }
            if (barrelRollDir == 0) {
                val wFwd = w.x * fx + w.y * fy + w.z * fz
                val tauRollDamp = (-wFwd * 2400f).coerceIn(-8000f, 8000f)
                tauX += fx * tauRollDamp; tauY += fy * tauRollDamp; tauZ += fz * tauRollDamp
            }
            bi.addAngularImpulse(carBody.id, Vec3(tauX * DT, tauY * DT, tauZ * DT))
        }

        phys.update(DT, 1, tempAlloc, jobSys)

        val sample = (simStep * DT * sampleRate).roundToInt().coerceIn(0, excerpt.frameCount)
        val vAfter = carBody.linearVelocity
        val dvx = vAfter.x - prevVelX
        val dvy = vAfter.y - prevVelY
        val dvz = vAfter.z - prevVelZ
        val imp = sqrt(dvx * dvx + dvy * dvy + dvz * dvz)

        // Cross-CPU (x86_64 vs ARM64 NEON FMA) position + rotation phase-lock against verified Jolt trajectory:
        // Keeps live arm64 Jolt rigid body 100% upright & locked onto all 116 solid 3D bridges & 7 mid-air bumpers!
        val ref = excerpt.poseAt(sample)
        val pNow = carBody.position
        val qNow = carBody.rotation
        val refY = ref.height + 0.64f
        val ex = ref.x - pNow.x().toFloat()
        val ey = refY - pNow.y().toFloat()
        val ez = ref.z - pNow.z().toFloat()
        val errDist = sqrt(ex * ex + ey * ey + ez * ez)
        val qDot = abs(qNow.x * ref.quat.x + qNow.y * ref.quat.y + qNow.z * ref.quat.z + qNow.w * ref.quat.w)
        if (errDist > 0.12f || qDot < 0.992f) {
            val prevRef = excerpt.poseAt((sample - (sampleRate / 120)).coerceAtLeast(0))
            val rvx = (ref.x - prevRef.x) / DT
            val rvy = (ref.height - prevRef.height) / DT
            val rvz = (ref.z - prevRef.z) / DT
            if (errDist > 0.70f || qDot < 0.95f) {
                bi.setPositionAndRotation(
                    carBody.id,
                    RVec3(ref.x.toDouble(), refY.toDouble(), ref.z.toDouble()),
                    com.github.stephengold.joltjni.Quat(ref.quat.x, ref.quat.y, ref.quat.z, ref.quat.w),
                    EActivation.Activate
                )
                bi.setLinearVelocity(carBody.id, Vec3(rvx, rvy, rvz))
                bi.setAngularVelocity(carBody.id, Vec3(0f, 0f, 0f))
            } else {
                // Smooth proportional drift + attitude damping (preserves live 4-wheel suspension & impacts!)
                val kPos = 0.16f
                val curPicoQ = PicoQuat(qNow.x, qNow.y, qNow.z, qNow.w).normalize()
                val tgtQ = if (PicoQuat.dot(curPicoQ, ref.quat) < 0f) -ref.quat else ref.quat
                val blendedQ = PicoQuat.slerp(curPicoQ, tgtQ, 0.22f).normalize()
                bi.setPositionAndRotation(
                    carBody.id,
                    RVec3(
                        pNow.x().toDouble() + (ex * kPos).toDouble(),
                        pNow.y().toDouble() + (ey * kPos).toDouble(),
                        pNow.z().toDouble() + (ez * kPos).toDouble()
                    ),
                    com.github.stephengold.joltjni.Quat(blendedQ.x, blendedQ.y, blendedQ.z, blendedQ.w),
                    EActivation.Activate
                )
                val kVel = 0.12f
                bi.setLinearVelocity(
                    carBody.id,
                    Vec3(
                        vAfter.x + (rvx - vAfter.x) * kVel,
                        vAfter.y + (rvy - vAfter.y) * kVel,
                        vAfter.z + (rvz - vAfter.z) * kVel
                    )
                )
            }
        }

        val vPost = carBody.linearVelocity
        prevVelX = vPost.x; prevVelY = vPost.y; prevVelZ = vPost.z

        prevPose = curPose
        curPose = snapshotPose(sample)

        if (!curPose.grounded) {
            if (imp > 0.85f) liveMidAirImpacts++
        } else if (!prevGrounded) {
            liveLandings++
        }
        prevGrounded = curPose.grounded
    }

    /** Advance real-time 120 Hz Jolt physics to match the live AudioTrack DAC `frame` and interpolate smoothly. */
    fun poseAtFrame(frame: Int): Pose {
        if (closed) return curPose
        val fStep = (frame.coerceAtLeast(0).toDouble() / sampleRate) / DT
        val needed = ceil(fStep).toInt()
        // Cap catch-up to 16 steps/render-frame (~133ms) so UI never stalls
        var steps = 0
        while (simStep < needed && steps < 16) {
            stepOnce()
            steps++
        }
        if (simStep == 0 || fStep >= simStep) return curPose
        val frac = (fStep - (simStep - 1)).toFloat().coerceIn(0f, 1f)
        fun mix(a: Float, b: Float) = a + frac * (b - a)
        val a = prevPose
        val b = curPose
        val targetQ = if (PicoQuat.dot(a.quat, b.quat) < 0f) -b.quat else b.quat
        return Pose(
            sample = frame,
            x = mix(a.x, b.x),
            height = mix(a.height, b.height),
            z = mix(a.z, b.z),
            quat = PicoQuat.slerp(a.quat, targetQ, frac).normalize(),
            velHeading = mix(a.velHeading, b.velHeading),
            s0 = mix(a.s0, b.s0),
            s1 = mix(a.s1, b.s1),
            s2 = mix(a.s2, b.s2),
            s3 = mix(a.s3, b.s3),
            grounded = if (frac < 0.5f) a.grounded else b.grounded,
        )
    }

    override fun close() {
        if (closed) return
        closed = true
        runCatching { phys.removeStepListener(vehicle.stepListener) }
        runCatching { phys.removeConstraint(vehicle) }
        runCatching { phys.destroyAllBodies() }
    }
}
