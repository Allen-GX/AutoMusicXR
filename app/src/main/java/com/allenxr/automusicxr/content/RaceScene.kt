package com.allenxr.automusicxr.content

import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.resource.*
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import kotlin.math.*

private const val SCALE = 0.17f
private const val DEG = 57.29578f
private const val CHASE_CAM_Z = -1.34f
private const val CHASE_PITCH_DEG = 13.5f
private const val WHEEL_BASE_Y = 0.35f

private val WHEEL_SLOTS = arrayOf(
    floatArrayOf(-0.95f, -1.18f),
    floatArrayOf(0.95f, -1.18f),
    floatArrayOf(-0.95f, 1.20f),
    floatArrayOf(0.95f, 1.20f),
)

internal class RaceScene(excerpt: Excerpt) {
    private val world = group("sky_world").apply { components.set(PortalWorldComponent()) }
    private val chasePitch = group("chase_pitch")
    private val cameraYaw = group("chase_yaw")
    private val worldSpace = group("world_space")
    private val sky = group("sky_dome")
    private val car = group("supercar_root")
    private val contactShadow = group("contact_shadow")
    private val thrusters = mutableListOf<Entity>()
    private val wheels = mutableListOf<Entity>()
    private val wheelSpinners = mutableListOf<Entity>()
    private val tiles = mutableListOf<Entity>()
    private val landingRing = group("landing_shockwave")
    private val markRing = group("mark_shockwave")
    private val strikeBurst = group("corner_strike_burst")
    private val vizBars = mutableListOf<Entity>()

    private var tileX = Int.MIN_VALUE
    private var tileZ = Int.MIN_VALUE
    private var litLanding = -1
    private var litMark = -1
    private var litImpact = -1
    private var spinAngleDeg = 0f
    private var lastFrame = 0
    private var lastNeonPulse = -1f

    // Beat-reactive neon materials
    private val neonCyan = unlit(0x30ebff)
    private val neonGold = unlit(0xffcf40)
    private val neonCoral = unlit(0xff422e)
    private val neonMagenta = unlit(0xf43f97)

    // Supercar PBR materials (White-and-Crimson Trackmania Aero Prototype)
    private val pearlBody = pbr(0xf5f8fc, metal = 0.32f, rough = 0.18f)
    private val crimsonAero = pbr(0xf23829, metal = 0.42f, rough = 0.22f)
    private val carbon = pbr(0x1b2434, metal = 0.36f, rough = 0.38f)
    private val alloy = pbr(0xd4e2ea, metal = 0.82f, rough = 0.20f)
    private val canopyGlass = pbr(0x163850, metal = 0.65f, rough = 0.10f)
    private val tailLamp = unlit(0xff1e26)
    private val boostFlame = unlit(0x45f3ff)

    val roots: List<Entity>

    init {
        val portal = group("sky_portal").apply {
            components.set(ModelComponent(MeshResource.createPlane(1.94f, 1.44f, 0.018f), PortalMaterial()))
            components.set(PortalComponent(world, true, false, true, false))
        }

        world.addChild(chasePitch)
        chasePitch.transform.setEulerAngles(EulerAngles(CHASE_PITCH_DEG, 0f, 0f))
        chasePitch.addChild(cameraYaw)
        cameraYaw.addChild(sky)
        cameraYaw.addChild(worldSpace)
        worldSpace.transform.setScaleVector(Vector3(SCALE))

        // Closed UV sky sphere (depth-tested background, warm daylight clouds)
        val skyMat = unlit(0xffffff).apply {
            setBaseColorTexture(tex("daylight.jpg"))
            setCullingMode(MaterialCullingMode.NONE)
        }
        sky.addChild(ModelEntity(mesh("panorama"), skyMat))

        // World-locked afternoon sunlight + cool sky fill light inside cameraYaw so shadows track world azimuth!
        val sun = group("sun_key_light").apply {
            components.set(DirectionalLightComponent(Color4(1.0f, 0.94f, 0.84f, 1f), 2200f, true))
            transform.setEulerAngles(EulerAngles(-50f, -36f, 0f))
        }
        val skyFill = group("sky_fill_light").apply {
            components.set(DirectionalLightComponent(Color4(0.66f, 0.84f, 1.0f, 1f), 880f, false))
            transform.setEulerAngles(EulerAngles(-28f, 144f, 0f))
        }
        val underFill = group("cloud_bounce_light").apply {
            components.set(DirectionalLightComponent(Color4(0.85f, 0.90f, 0.98f, 1f), 420f, false))
            transform.setEulerAngles(EulerAngles(55f, 20f, 0f))
        }
        cameraYaw.addChild(sun)
        cameraYaw.addChild(skyFill)
        cameraYaw.addChild(underFill)

        // PBR Materials for Modular Trackmania Road & Cloud-Sea Skyline
        val sceneMaterials = mapOf<String, () -> Material>(
            "deck" to {
                pbr(0xffffff, metal = 0.08f, rough = 0.58f).apply {
                    setBaseColorTexture(tex("asphalt.jpg"))
                }
            },
            "boostDeck" to {
                pbr(0xffffff, metal = 0.18f, rough = 0.34f).apply {
                    setBaseColorTexture(tex("booster.jpg"))
                    setEmissiveColor(Color4(0.24f, 0.04f, 0.03f, 1f))
                }
            },
            "catchVocal" to {
                pbr(0xffffff, metal = 0.24f, rough = 0.28f).apply {
                    setBaseColorTexture(tex("catch_vocal.jpg"))
                    setEmissiveColor(Color4(0.22f, 0.16f, 0.03f, 1f))
                }
            },
            "catchBeat" to {
                pbr(0xffffff, metal = 0.24f, rough = 0.28f).apply {
                    setBaseColorTexture(tex("catch_beat.jpg"))
                    setEmissiveColor(Color4(0.03f, 0.18f, 0.24f, 1f))
                }
            },
            "deflectorFace" to {
                pbr(0xffffff, metal = 0.35f, rough = 0.26f).apply {
                    setBaseColorTexture(tex("deflector.jpg"))
                    setEmissiveColor(Color4(0.26f, 0.04f, 0.03f, 1f))
                }
            },
            "wallBlue" to {
                pbr(0x0b8cff, metal = 0.26f, rough = 0.22f).apply {
                    setEmissiveColor(Color4(0.02f, 0.10f, 0.22f, 1f))
                }
            },
            "wallPearl" to { pbr(0xf2f6fb, metal = 0.06f, rough = 0.34f) },
            "curbDark" to { pbr(0x1f2b3d, metal = 0.68f, rough = 0.34f) },
            "underHull" to { pbr(0x152232, metal = 0.72f, rough = 0.40f) },
            "neonCyan" to { neonCyan },
            "neonGold" to { neonGold },
            "neonCoral" to { neonCoral },
            "cloudLit" to {
                pbr(0xfffaf2, metal = 0.0f, rough = 0.88f).apply {
                    setEmissiveColor(Color4(0.18f, 0.17f, 0.15f, 1f))
                }
            },
            "cloudTop" to {
                pbr(0xffffff, metal = 0.0f, rough = 0.85f).apply {
                    setEmissiveColor(Color4(0.22f, 0.22f, 0.22f, 1f))
                }
            },
            "cloudShade" to {
                pbr(0xd2e2f2, metal = 0.0f, rough = 0.90f).apply {
                    setEmissiveColor(Color4(0.10f, 0.13f, 0.18f, 1f))
                }
            },
            "glass" to {
                pbr(0xd8f0ff, metal = 0.65f, rough = 0.16f).apply {
                    setBaseColorTexture(tex("azure.jpg"))
                }
            },
            "pearl" to {
                pbr(0xf5f2eb, metal = 0.08f, rough = 0.56f).apply {
                    setBaseColorTexture(tex("limestone.jpg"))
                }
            },
            "slate" to {
                pbr(0xc4dcf2, metal = 0.52f, rough = 0.22f).apply {
                    setBaseColorTexture(tex("indigo.jpg"))
                }
            },
            "shade" to {
                pbr(0x9ab4cc, metal = 0.45f, rough = 0.28f).apply {
                    setBaseColorTexture(tex("indigo.jpg"))
                }
            },
            "roof" to { pbr(0xe4e9ef, metal = 0.15f, rough = 0.60f) },
        )

        for ((name, matFactory) in sceneMaterials) {
            if (name in excerpt.meshes) {
                worldSpace.addChild(ModelEntity(mesh(name), matFactory()))
            }
        }

        // Repeating lower metropolis carpet far beneath the sky circuit
        val tileDefs = listOf(
            "cityGlass" to pbr(0xd0e8f8, metal = 0.55f, rough = 0.20f).apply { setBaseColorTexture(tex("azure.jpg")) },
            "cityPearl" to pbr(0xedeae2, metal = 0.08f, rough = 0.62f).apply { setBaseColorTexture(tex("limestone.jpg")) },
            "citySlate" to pbr(0xb8d0e8, metal = 0.45f, rough = 0.26f).apply { setBaseColorTexture(tex("indigo.jpg")) },
            "cityShade" to pbr(0x8ea8c0, metal = 0.35f, rough = 0.35f).apply { setBaseColorTexture(tex("indigo.jpg")) },
            "cityRoof" to pbr(0xdbe2ea, metal = 0.12f, rough = 0.65f),
            "cityGround" to pbr(0x5e7688, metal = 0.05f, rough = 0.85f),
        ).mapNotNull { (name, mat) ->
            if (name in excerpt.meshes) mesh(name) to mat else null
        }

        repeat(9) { idx ->
            val tile = group("city_district_$idx")
            for ((geom, mat) in tileDefs) {
                tile.addChild(ModelEntity(geom, mat))
            }
            worldSpace.addChild(tile)
            tiles.add(tile)
        }

        // Landing shockwave pulse bars + Mark surround shockwave + Aerial corner-strike burst
        val barMesh = MeshResource.createBox(Vector3(1.1f, 0.05f, 0.28f), 0.01f)
        for (side in listOf(-1f, 1f)) {
            landingRing.addChild(ModelEntity(barMesh, neonGold).apply {
                transform.setPosition(Vector3(side * 2.4f, 0.08f, 0f))
            })
        }
        landingRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(landingRing)

        // Calibrated Mark surround shockwave ring under/around car (pulses on every Mark!)
        val markBarMesh = MeshResource.createBox(Vector3(1.55f, 0.07f, 0.22f), 0.01f)
        for (a in 0 until 6) {
            val ang = a * (PI.toFloat() / 3f)
            markRing.addChild(ModelEntity(markBarMesh, neonMagenta).apply {
                transform.setPosition(Vector3(sin(ang) * 2.8f, 0.22f, cos(ang) * 2.8f))
                transform.setEulerAngles(EulerAngles(0f, ang * DEG, 0f))
            })
        }
        markRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(markRing)

        // 3D Surround Audio-Visualizer Halo Bars framing the outer 1.94 x 1.44 m Portal edge in stereo 3D!
        val vizMesh = MeshResource.createBox(Vector3(0.020f, 0.068f, 0.016f), 0.004f)
        for (i in 0 until 16) {
            val theta = (i.toFloat() / 16f) * 2f * PI.toFloat()
            val rx = 1.00f * cos(theta)
            val ry = 0.74f * sin(theta)
            val mat = if (i % 2 == 0) neonMagenta else neonCyan
            val bar = group("viz_bar_$i")
            bar.addChild(ModelEntity(vizMesh, mat))
            bar.transform.setPosition(Vector3(rx, ry, 0.025f))
            bar.transform.setEulerAngles(EulerAngles(0f, 0f, theta * DEG - 90f))
            portal.addChild(bar)
            vizBars.add(bar)
        }

        val sparkMesh = MeshResource.createSphere(0.45f)
        strikeBurst.addChild(ModelEntity(sparkMesh, neonCoral))
        strikeBurst.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(strikeBurst)

        buildCar()
        worldSpace.addChild(car)
        roots = listOf(world, portal)
    }

    private fun buildCar() {
        car.addChild(contactShadow)
        val shadowDisc = MeshResource.createCylinder(1f, 0.008f)
        contactShadow.addChild(ModelEntity(shadowDisc, unlit(0x101824)).apply {
            transform.setScaleVector(Vector3(1.06f, 1f, 1.96f))
            transform.setPosition(Vector3(0f, 0.02f, 0.04f))
        })

        // Main pearl-white aero coachwork + tinted glass canopy
        car.addChild(ModelEntity(mesh("coachwork"), pearlBody))
        car.addChild(ModelEntity(mesh("canopy"), canopyGlass))

        fun part(w: Float, h: Float, d: Float, x: Float, y: Float, z: Float, m: Material): Entity {
            val e = ModelEntity(MeshResource.createBox(Vector3(w, h, d), 0.02f), m)
            e.transform.setPosition(Vector3(x, y, z))
            car.addChild(e)
            return e
        }

        // Crimson Trackmania center racing stripe & front splitter
        part(0.36f, 0.04f, 1.55f, 0f, 0.56f, -1.05f, crimsonAero)
        part(1.82f, 0.06f, 0.34f, 0f, 0.14f, -1.90f, carbon)

        // Rear diffuser, twin exhaust thrusters, and full-width LED tail lightbar
        part(1.88f, 0.26f, 0.14f, 0f, 0.42f, 1.86f, carbon)
        part(1.56f, 0.055f, 0.08f, 0f, 0.56f, 1.93f, tailLamp)
        for (side in listOf(-1f, 1f)) {
            part(0.24f, 0.085f, 0.09f, side * 0.66f, 0.54f, 1.935f, tailLamp)
            part(0.20f, 0.10f, 0.16f, side * 0.54f, 0.30f, 1.90f, alloy)
            val flame = part(0.13f, 0.065f, 0.18f, side * 0.54f, 0.30f, 1.99f, boostFlame)
            thrusters.add(flame)
            // Crimson sidepods & aero mirrors
            part(0.14f, 0.12f, 2.38f, side * 0.98f, 0.22f, -0.02f, crimsonAero)
            part(0.18f, 0.09f, 0.24f, side * 1.02f, 0.66f, -0.52f, crimsonAero)
        }

        // Sculpted GT swan-neck rear wing
        part(2.14f, 0.065f, 0.42f, 0f, 0.96f, 1.60f, carbon)
        part(2.14f, 0.025f, 0.11f, 0f, 0.99f, 1.76f, crimsonAero)
        for (side in listOf(-1f, 1f)) {
            part(0.06f, 0.30f, 0.20f, side * 0.66f, 0.80f, 1.58f, alloy)
            part(0.05f, 0.20f, 0.48f, side * 1.07f, 0.94f, 1.60f, crimsonAero)
        }

        // 4 Independent MuJoCo-driven suspension struts + spinning wide racing slicks
        val tireMesh = MeshResource.createCylinder(0.35f, 0.28f)
        val rimMesh = MeshResource.createCylinder(0.23f, 0.29f)
        val spokeMesh = MeshResource.createBox(Vector3(0.30f, 0.045f, 0.38f), 0.008f)
        for ((wIdx, slot) in WHEEL_SLOTS.withIndex()) {
            val hub = group("wheel_hub_$wIdx")
            val spinner = group("wheel_spin_$wIdx")
            hub.transform.setPosition(Vector3(slot[0], WHEEL_BASE_Y, slot[1]))
            hub.addChild(spinner)
            spinner.addChild(ModelEntity(tireMesh, carbon).apply {
                transform.setEulerAngles(EulerAngles(0f, 0f, 90f))
            })
            spinner.addChild(ModelEntity(rimMesh, alloy).apply {
                transform.setEulerAngles(EulerAngles(0f, 0f, 90f))
            })
            spinner.addChild(ModelEntity(spokeMesh, crimsonAero))
            car.addChild(hub)
            wheels.add(hub)
            wheelSpinners.add(spinner)
        }
    }

    fun draw(pose: Pose, frame: Int, excerpt: Excerpt) {
        // Smooth chase camera tracks COM trajectory direction (decoupled from car 360 spins/rolls!)
        val lagFrames = (excerpt.sampleRate * 0.16f).toInt()
        val followYaw = excerpt.poseAt(frame - lagFrames).velHeading
        val pastHeight = excerpt.poseAt(frame - excerpt.sampleRate / 5).height
        val climbDelta = (pose.height - pastHeight).coerceIn(-2.2f, 2.2f)
        val camY = -0.58f + 0.045f * climbDelta

        cameraYaw.transform.setEulerAngles(EulerAngles(0f, followYaw * DEG, 0f))
        chasePitch.transform.setPosition(Vector3(0f, camY, CHASE_CAM_Z))
        worldSpace.transform.setPosition(Vector3(-pose.x * SCALE, -pose.height * SCALE, -pose.z * SCALE))

        // Update repeating distant below-city tiles
        val span = excerpt.cityTileSpan
        val tx = floor(pose.x / span).toInt()
        val tz = floor(pose.z / span).toInt()
        if (tx != tileX || tz != tileZ) {
            tileX = tx
            tileZ = tz
            var i = 0
            for (dz in -1..1) {
                for (dx in -1..1) {
                    tiles[i++].transform.setPosition(Vector3((tx + dx) * span, 0f, (tz + dz) * span))
                }
            }
        }

        // Exact 1-to-1 rigid-body position & quaternion inside worldSpace!
        car.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
        car.transform.setQuaternion(pose.quat)
        contactShadow.transform.setScaleVector(Vector3(if (pose.grounded) 1f else 0.0001f))

        // Exact MuJoCo 4-wheel suspension travel + high-speed wheel rotation
        val dtSec = ((frame - lastFrame).coerceIn(0, 4800)).toFloat() / excerpt.sampleRate
        lastFrame = frame
        spinAngleDeg = (spinAngleDeg - dtSec * 60f / 0.35f * DEG) % 360f

        val suspArr = floatArrayOf(pose.s0, pose.s1, pose.s2, pose.s3)
        for (i in 0..3) {
            wheels[i].transform.setPosition(
                Vector3(WHEEL_SLOTS[i][0], WHEEL_BASE_Y + suspArr[i], WHEEL_SLOTS[i][1])
            )
            wheelSpinners[i].transform.setEulerAngles(EulerAngles(spinAngleDeg, 0f, 0f))
        }

        // Beat & Calibrated-Mark reactive neon pulse across the sky circuit + 3D surround visualizer!
        val bIdx = excerpt.beats.binarySearch(frame).let { if (it >= 0) it else (-it - 2).coerceAtLeast(0) }
        val beatElapsed = if (excerpt.beats.isNotEmpty()) {
            ((frame - excerpt.beats[bIdx]).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 1f
        val beatPulse = exp(-beatElapsed * 9.5f)

        val lastMark = excerpt.latestMark(frame)
        val sinceMark = if (lastMark != null) {
            ((frame - lastMark.sample).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 5f
        val markBoost = when (lastMark?.tier ?: 1) {
            3 -> 1.55f
            2 -> 1.25f
            else -> 0.95f
        }
        val markPulse = if (sinceMark < 0.45f) (exp(-sinceMark * 8.0f) * markBoost).coerceAtMost(1.35f) else 0f
        val combinedPulse = max(beatPulse, markPulse.coerceAtMost(1f))

        if (abs(combinedPulse - lastNeonPulse) > 0.06f) {
            lastNeonPulse = combinedPulse
            neonCyan.setBaseColor(Color4(0.14f + 0.34f * combinedPulse, 0.80f + 0.20f * combinedPulse, 1.0f, 1f))
            neonGold.setBaseColor(Color4(1.0f, 0.74f + 0.26f * combinedPulse, 0.16f + 0.38f * combinedPulse, 1f))
            neonCoral.setBaseColor(Color4(1.0f, 0.22f + 0.32f * combinedPulse, 0.16f + 0.24f * combinedPulse, 1f))
            neonMagenta.setBaseColor(
                Color4(
                    0.96f,
                    (0.22f + 0.56f * markPulse.coerceAtMost(1f)).coerceAtMost(1f),
                    (0.58f + 0.34f * combinedPulse).coerceAtMost(1f),
                    1f,
                )
            )
        }

        // Drive 16 3D surround visualizer bars around the Portal perimeter
        val env = excerpt.envAt(frame)
        val tSec = frame.toFloat() / excerpt.sampleRate
        for (i in vizBars.indices) {
            val wave = 0.55f + 0.45f * sin(tSec * (7.0f + i * 0.45f) + i * 0.9f)
            val sy = (0.35f + 1.45f * env * wave + 1.85f * markPulse).coerceIn(0.25f, 3.2f)
            val sx = 1.0f + 0.55f * markPulse
            vizBars[i].transform.setScaleVector(Vector3(sx, sy, 1f))
        }

        val flameScale = if (pose.grounded) 0.85f + 0.65f * combinedPulse else 0.45f + 0.50f * markPulse
        for (t in thrusters) {
            t.transform.setScaleVector(Vector3(1f, 1f, flameScale))
        }

        // Calibrated Mark surround shockwave around car
        if (lastMark != null && sinceMark < 0.24f) {
            if (litMark != lastMark.sample) {
                markRing.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
                markRing.transform.setEulerAngles(EulerAngles(0f, -pose.velHeading * DEG, 0f))
                litMark = lastMark.sample
            }
            val expandM = (0.75f + sinceMark * 7.5f) * markBoost
            markRing.transform.setScaleVector(Vector3(expandM, 1f, expandM))
        } else if (litMark >= 0) {
            markRing.transform.setScaleVector(Vector3(0.0001f))
            litMark = -1
        }

        // Landing shockwave flash on Catch Deck
        val lastLand = excerpt.landings.lastOrNull { it <= frame }
        val sinceLand = if (lastLand == null) 5f else (frame - lastLand).toFloat() / excerpt.sampleRate
        if (lastLand != null && sinceLand < 0.18f) {
            if (litLanding != lastLand) {
                val lp = excerpt.poseAt(lastLand)
                landingRing.transform.setPosition(Vector3(lp.x, lp.height, lp.z))
                landingRing.transform.setEulerAngles(EulerAngles(0f, -lp.velHeading * DEG, 0f))
                litLanding = lastLand
            }
            val expand = 0.9f + sinceLand * 4.5f
            landingRing.transform.setScaleVector(Vector3(expand, 1f, expand))
        } else if (litLanding >= 0) {
            landingRing.transform.setScaleVector(Vector3(0.0001f))
            litLanding = -1
        }

        // Aerial corner-strike impact burst
        val lastHit = excerpt.stuntImpacts.lastOrNull { it <= frame }
        val sinceHit = if (lastHit == null) 5f else (frame - lastHit).toFloat() / excerpt.sampleRate
        if (lastHit != null && sinceHit < 0.22f) {
            if (litImpact != lastHit) {
                val hp = excerpt.poseAt(lastHit)
                strikeBurst.transform.setPosition(Vector3(hp.x, hp.height + 0.45f, hp.z))
                litImpact = lastHit
            }
            val s = (1.8f - sinceHit * 6.5f).coerceAtLeast(0.05f)
            strikeBurst.transform.setScaleVector(Vector3(s))
        } else if (litImpact >= 0) {
            strikeBurst.transform.setScaleVector(Vector3(0.0001f))
            litImpact = -1
        }
    }

    fun destroy() {
        roots.forEach { runCatching { it.destroy() } }
    }
}

private val Entity.transform: TransformComponent
    get() = checkNotNull(components[TransformComponent::class.java])

private fun group(name: String) = Entity().apply {
    setName(name)
    components.set(TransformComponent())
}

private fun mesh(name: String) = MeshResource.load("preview/$name.obj", LoadType.FROM_ASSETS)
private fun tex(file: String) = TextureResource.load("preview/$file", LoadType.FROM_ASSETS)

private fun rgbColor(rgb: Int) = Color4(
    ((rgb shr 16) and 255) / 255f,
    ((rgb shr 8) and 255) / 255f,
    (rgb and 255) / 255f,
    1f,
)

private fun unlit(rgb: Int) = UnlitMaterial.create(BlendingMode.OPAQUE).apply {
    setBaseColor(rgbColor(rgb))
}

private fun pbr(rgb: Int, metal: Float, rough: Float) =
    PhysicallyBasedMaterial.create(BlendingMode.OPAQUE).apply {
        setBaseColor(rgbColor(rgb))
        setMetallic(metal)
        setRoughness(rough)
    }
