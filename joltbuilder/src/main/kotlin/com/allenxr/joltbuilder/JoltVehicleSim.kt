package com.allenxr.joltbuilder

import com.github.stephengold.joltjni.*
import com.github.stephengold.joltjni.enumerate.*
import kotlin.math.*

data class CarState(
    val pos: V3,
    val qx: Float, val qy: Float, val qz: Float, val qw: Float,
    val vel: V3,
    val angVel: V3,
    val susp0: Float, val susp1: Float, val susp2: Float, val susp3: Float,
    val groundedWheels: Int,
) {
    fun upY(): Float = 1f - 2f * (qx * qx + qz * qz)
    fun forward(): V3 {
        val fx = -2f * (qx * qz + qw * qy)
        val fy = -2f * (qy * qz - qw * qx)
        val fz = -(1f - 2f * (qx * qx + qy * qy))
        return V3(fx, fy, fz)
    }
    fun velYaw(): Float = atan2(vel.x, -vel.z)
    fun velPitch(): Float {
        val vh = max(1f, hypot(vel.x, vel.z))
        return atan2(vel.y, vh)
    }
    fun fwdAlign(): Float {
        val vh = hypot(vel.x, vel.z)
        if (vh < 2f) return 1f
        val f = forward()
        return (f.x * vel.x + f.z * vel.z) / vh
    }
}

data class WorldSnapshot(
    val bytes: ByteArray,
    val barrelRollDir: Int,
    val barrelRollAccum: Float,
    val airFrames: Int,
)

/**
 * Shared deterministic 120 Hz Jolt Physics 4.3.0 motorsport vehicle simulation.
 * Identical physics parameters run in BOTH:
 *   1. Offline Pure Forward Track Builder (:joltbuilder on Windows64)
 *   2. Real-time live PICO OS 6 runtime (:app on arm64-v8a / x86_64)
 */
class JoltVehicleWorld(
    initialBodies: List<ColliderBodyData>,
    initialBoostZones: List<BoostZone>,
    initialPos: V3,
    initialQuat: Quat,
    initialVel: V3,
    initialAngVel: V3 = V3(0f, 0f, 0f),
) : AutoCloseable {
    companion object {
        const val DT = 1f / 120f
        const val OBJ_STATIC = 0
        const val OBJ_MOVING = 1
        const val WHEEL_RADIUS = 0.36f
        const val SUSP_MIN = 0.10f
        const val SUSP_MAX = 0.44f
        const val SUSP_NOM = 0.28f
    }

    private val bpMap = BroadPhaseLayerInterfaceTable(2, 2).apply {
        mapObjectToBroadPhaseLayer(OBJ_STATIC, 0)
        mapObjectToBroadPhaseLayer(OBJ_MOVING, 1)
    }
    private val pairFilter = ObjectLayerPairFilterTable(2).apply {
        enableCollision(OBJ_STATIC, OBJ_MOVING)
        enableCollision(OBJ_MOVING, OBJ_MOVING)
    }
    private val bpFilter = ObjectVsBroadPhaseLayerFilterTable(bpMap, 2, pairFilter, 2)
    private val tempAlloc = TempAllocatorMalloc()
    private val jobSys = JobSystemThreadPool(Jolt.cMaxPhysicsJobs, Jolt.cMaxPhysicsBarriers, 1)
    val phys = PhysicsSystem()
    val carBody: Body
    val vehicle: VehicleConstraint
    private val controller: WheeledVehicleController
    val boostZones = ArrayList<BoostZone>(initialBoostZones)
    private var prevVel = initialVel
    private var barrelRollDir = 0
    private var barrelRollAccum = 0f
    private var airFrames = 0

    init {
        phys.init(4096, 0, 8192, 4096, bpMap, bpFilter, pairFilter)
        phys.setGravity(0f, -9.81f, 0f)
        val bi = phys.bodyInterface

        for (b in initialBodies) {
            if (b.tris.size >= 9) addMeshBody(b.tris, b.friction, b.restitution)
        }

        // Real low-CG 1180 kg Trackmania stunt supercar chassis with high ramp approach clearance & slick titanium skidplate!
        // Bottom sits at +0.16m in COM space (vs tires at -0.46..-0.82m) & halfZ=1.32m so the nose NEVER plows into steep concave ramps!
        val chassisShape = OffsetCenterOfMassShapeSettings(
            Vec3(0f, -0.40f, 0f),
            BoxShapeSettings(Vec3(0.88f, 0.24f, 1.32f))
        ).create().get()
        val carBcs = BodyCreationSettings(
            chassisShape,
            RVec3(initialPos.x.toDouble(), initialPos.y.toDouble(), initialPos.z.toDouble()),
            initialQuat,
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
        carBody = bi.createBody(carBcs)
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
            // 800-hp 6-speed GT supercar powertrain -> real acceleration up to 75 m/s via tires!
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

        vehicle = VehicleConstraint(carBody, vcs)
        vehicle.setVehicleCollisionTester(VehicleCollisionTesterRay(OBJ_MOVING))
        phys.addConstraint(vehicle)
        phys.addStepListener(vehicle.stepListener)
        phys.optimizeBroadPhase()

        bi.setLinearVelocity(carBody.id, Vec3(initialVel.x, initialVel.y, initialVel.z))
        bi.setAngularVelocity(carBody.id, Vec3(initialAngVel.x, initialAngVel.y, initialAngVel.z))
        controller = vehicle.controller as WheeledVehicleController
    }

    fun addMeshBody(tris: List<Float>, friction: Float = 0.88f, restitution: Float = 0.16f): Int {
        // Weld shared vertices into an indexed MeshShape + EnhancedInternalEdgeRemoval -> ZERO ghost triangle-seam hits!
        val nTris = tris.size / 9
        val ms = MeshShapeSettings()
        ms.setActiveEdgeCosThresholdAngle(cos(Math.toRadians(28.0)).toFloat())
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
        var k = 0
        for (t in 0 until nTris) {
            val i0 = getVert(tris[k], tris[k + 1], tris[k + 2])
            val i1 = getVert(tris[k + 3], tris[k + 4], tris[k + 5])
            val i2 = getVert(tris[k + 6], tris[k + 7], tris[k + 8])
            if (i0 != i1 && i1 != i2 && i2 != i0) {
                ms.addIndexedTriangle(i0, i1, i2)
            }
            k += 9
        }
        val meshShape = ms.create().get()
        val id = phys.bodyInterface.createAndAddBody(
            BodyCreationSettings(meshShape, RVec3(0.0, 0.0, 0.0), Quat.sIdentity(), EMotionType.Static, OBJ_STATIC).apply {
                setFriction(friction)
                setRestitution(restitution)
                setEnhancedInternalEdgeRemoval(true)
            },
            EActivation.DontActivate
        )
        return id
    }

    fun removeBody(bodyId: Int) {
        if (bodyId != Jolt.cInvalidBodyId) {
            phys.bodyInterface.removeBody(bodyId)
            phys.bodyInterface.destroyBody(bodyId)
        }
    }

    fun saveSnapshot(): WorldSnapshot {
        val rec = StateRecorderImpl()
        phys.saveState(rec)
        return WorldSnapshot(rec.data, barrelRollDir, barrelRollAccum, airFrames)
    }

    fun restoreSnapshot(snap: WorldSnapshot) {
        val rec = StateRecorderImpl()
        rec.writeBytes(snap.bytes)
        check(phys.restoreState(rec)) { "Jolt restoreState failed" }
        val v = carBody.linearVelocity
        prevVel = V3(v.x, v.y, v.z)
        barrelRollDir = snap.barrelRollDir
        barrelRollAccum = snap.barrelRollAccum
        airFrames = snap.airFrames
    }

    /** Step 1/120s of PURE Press-Forward Jolt physics. Returns collision impulse delta (m/s). */
    fun step(throttle: Float = 1.0f): Float {
        val bi = phys.bodyInterface
        bi.activateBody(carBody.id)
        controller.setDriverInput(throttle, 0f, 0f, 0f)

        val pBefore = carBody.position
        val vBefore = carBody.linearVelocity
        val spdNow = sqrt(vBefore.x * vBefore.x + vBefore.y * vBefore.y + vBefore.z * vBefore.z)
        // Real supercar quadratic aerodynamic drag (Cd * A * 0.5 * rho * v^2):
        if (spdNow > 32f) {
            val excess = spdNow - 32f
            val dragDecel = (0.0085f * excess * excess).coerceAtMost(24f)
            val invS = 1f / spdNow
            bi.addImpulse(
                carBody.id,
                Vec3(-vBefore.x * invS * dragDecel * DT * 1180f, -vBefore.y * invS * dragDecel * DT * 1180f, -vBefore.z * invS * dragDecel * DT * 1180f)
            )
        }
        val frontGrounded = vehicle.getWheel(0).hasContact() || vehicle.getWheel(1).hasContact()
        val rearGrounded = vehicle.getWheel(2).hasContact() || vehicle.getWheel(3).hasContact()
        val grounded = (0..3).count { vehicle.getWheel(it).hasContact() }
        if (grounded == 0) airFrames++ else airFrames = 0

        // Trigger corkscrew barrel roll when crossing a twisted barrel-roll exit lip!
        val px = pBefore.x().toFloat(); val py = pBefore.y().toFloat(); val pz = pBefore.z().toFloat()
        var activeBoost: BoostZone? = null
        if (grounded > 0) {
            for (i in boostZones.indices) {
                val bz = boostZones[i]
                if (px in bz.minX..bz.maxX && py in bz.minY..bz.maxY && pz in bz.minZ..bz.maxZ) {
                    activeBoost = bz
                    if (abs(bz.rollKick) > 0.5f && barrelRollDir == 0) {
                        // Right-hand rule: ramp rollSign > 0 tilts right UP -> negative wFwd!
                        barrelRollDir = if (bz.rollKick > 0f) -1 else 1
                        barrelRollAccum = 0f
                    }
                    break
                }
            }
        }

        if (!frontGrounded || grounded == 0) {
            // Real motorsport rear-wing aerodynamic pitch & roll stabilization (with intentional 360° corkscrew barrel-roll!).
            val spd = spdNow
            if (spd > 15f) {
                val st = readState()
                val f = st.forward()
                val q = carBody.rotation
                val rx = 1f - 2f * (q.y * q.y + q.z * q.z)
                val ry = 2f * (q.x * q.y + q.w * q.z)
                val rz = 2f * (q.x * q.z - q.w * q.y)
                val ux = 2f * (q.x * q.y - q.w * q.z)
                val uy = 1f - 2f * (q.x * q.x + q.z * q.z)
                val uz = 2f * (q.y * q.z + q.w * q.x)
                val vh = max(5f, hypot(vBefore.x, vBefore.z))
                val targetPitch = atan2(vBefore.y, vh).coerceIn(-0.42f, 0.35f)
                val curPitch = asin(f.y.coerceIn(-0.99f, 0.99f))
                val pitchErr = targetPitch - curPitch
                val w = carBody.angularVelocity
                val wRight = w.x * rx + w.y * ry + w.z * rz
                val wFwd = w.x * f.x + w.y * f.y + w.z * f.z
                val tauPitch = (pitchErr * 6400f - wRight * 2400f).coerceIn(-12000f, 12000f)

                val tauRoll = if (barrelRollDir != 0 && airFrames >= 8) {
                    barrelRollAccum += (wFwd * barrelRollDir) * DT
                    if (barrelRollAccum < 4.55f) {
                        // Crisp 360° mid-air barrel roll (~5.85 rad/s -> full upside-down -1.00, snaps dead-level 0 rad/s before touchdown!)
                        val targetRate = barrelRollDir * 5.85f
                        ((targetRate - wFwd) * 4400f).coerceIn(-16500f, 16500f)
                    } else {
                        // Final 100° of the 360° roll: strong damping catches 0° upright with near-zero residual roll rate!
                        val rollErr = atan2(ry, max(0.2f, uy))
                        (rollErr * 9400f - wFwd * 3400f).coerceIn(-16000f, 16000f)
                    }
                } else {
                    val rollErr = atan2(ry, max(0.2f, uy))
                    (rollErr * 5200f - wFwd * 1950f).coerceIn(-9500f, 9500f)
                }

                val wUp = w.x * ux + w.y * uy + w.z * uz
                val tauYawDamp = (-wUp * 1150f).coerceIn(-4500f, 4500f)
                val tx = rx * tauPitch + f.x * tauRoll + ux * tauYawDamp
                val ty = ry * tauPitch + f.y * tauRoll + uy * tauYawDamp
                val tz = rz * tauPitch + f.z * tauRoll + uz * tauYawDamp
                bi.addAngularImpulse(carBody.id, Vec3(tx * DT, ty * DT, tz * DT))
            }
        }
        if (frontGrounded && rearGrounded) {
            val spd = spdNow
            activeBoost?.let { bz ->
                if (spd < bz.targetSpeed) {
                    val dv = min(bz.accel * DT, bz.targetSpeed - spd)
                    bi.addImpulse(carBody.id, Vec3(bz.dirX * dv * 1180f, bz.dirY * dv * 1180f, bz.dirZ * dv * 1180f))
                }
            }
            val st = readState()
            if (barrelRollDir != 0 && barrelRollAccum > 3.5f && st.upY() > 0.72f) {
                barrelRollDir = 0
                barrelRollAccum = 0f
            }
            val align = st.fwdAlign()
            val w = carBody.angularVelocity
            val f = st.forward()
            var tauX = 0f; var tauY = 0f; var tauZ = 0f
            if (align < 0.995f && spd > 14f) {
                val vyaw = atan2(vBefore.x, -vBefore.z)
                val cyaw = atan2(f.x, -f.z)
                val slip = wrapPi(vyaw - cyaw)
                tauY += (-slip * 19500f - w.y * 6500f).coerceIn(-30000f, 30000f)
            }
            // Don't fight the barrel-roll lip twist if currently launching off a corkscrew ramp!
            if (barrelRollDir == 0) {
                val wFwd = w.x * f.x + w.y * f.y + w.z * f.z
                val tauRollDamp = (-wFwd * 2400f).coerceIn(-8000f, 8000f)
                tauX += f.x * tauRollDamp; tauY += f.y * tauRollDamp; tauZ += f.z * tauRollDamp
            }
            bi.addAngularImpulse(carBody.id, Vec3(tauX * DT, tauY * DT, tauZ * DT))
        }

        phys.update(DT, 1, tempAlloc, jobSys)

        val vAfter = carBody.linearVelocity
        val dvx = vAfter.x - prevVel.x
        val dvy = vAfter.y - prevVel.y
        val dvz = vAfter.z - prevVel.z
        val impulse = sqrt(dvx * dvx + dvy * dvy + dvz * dvz)
        prevVel = V3(vAfter.x, vAfter.y, vAfter.z)
        return impulse
    }

    fun readState(): CarState {
        val p = carBody.position
        val q = carBody.rotation
        val v = carBody.linearVelocity
        val w = carBody.angularVelocity
        val s0 = SUSP_NOM - vehicle.getWheel(0).suspensionLength
        val s1 = SUSP_NOM - vehicle.getWheel(1).suspensionLength
        val s2 = SUSP_NOM - vehicle.getWheel(2).suspensionLength
        val s3 = SUSP_NOM - vehicle.getWheel(3).suspensionLength
        val g = (0..3).count { vehicle.getWheel(it).hasContact() }
        return CarState(
            V3(p.x().toFloat(), p.y().toFloat(), p.z().toFloat()),
            q.x, q.y, q.z, q.w,
            V3(v.x, v.y, v.z),
            V3(w.x, w.y, w.z),
            s0, s1, s2, s3,
            g
        )
    }

    override fun close() {
        runCatching { phys.removeStepListener(vehicle.stepListener) }
        runCatching { phys.removeConstraint(vehicle) }
        runCatching { phys.destroyAllBodies() }
    }
}
