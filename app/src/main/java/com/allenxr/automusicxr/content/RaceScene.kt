package com.allenxr.automusicxr.content

import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.resource.*
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Vector3
import kotlin.math.*

private const val SCALE = 0.20f
private const val DEG = 57.29578f
private const val CHASE_CAM_Z = -1.18f
private const val CHASE_PITCH_DEG = 10.5f
private const val WHEEL_BASE_Y = 0.35f
private const val STREAK_COUNT = 16
private const val SPARK_COUNT = 20

private val WHEEL_SLOTS = arrayOf(
    floatArrayOf(-0.95f, -1.18f),
    floatArrayOf(0.95f, -1.18f),
    floatArrayOf(-0.95f, 1.20f),
    floatArrayOf(0.95f, 1.20f),
)

/**
 * Sunlit Blue-Sky Trackmania Stunt Arena for PICO OS 6 (90 FPS tuned).
 *
 * - Crisp cerulean blue sky dome (`daylight.jpg`) + fluffy 3D sunlit cumulus clouds (`cloudTop/Lit/Shade`)
 *   + bright sunlit coastal skyscrapers far below the cloud deck.
 * - Clean, unobstructed rear-wheel touchdown silhouette (zero yellow glare blob, zero cluttered warp rings).
 * - Zero dynamic shadow maps & lean additive VFX budget to lock 90 FPS on real PICO hardware.
 */
internal class RaceScene(excerpt: Excerpt) {
    private val world = group("sky_world").apply { components.set(PortalWorldComponent()) }
    private val chasePitch = group("chase_pitch")
    private val cameraYaw = group("chase_yaw")
    private val worldSpace = group("world_space")
    private val sky = group("sky_dome")
    private val car = group("supercar_root")
    private val contactShadow = group("contact_shadow")

    // Bright Trackmania sunlit daylight rig (castShadow = false -> locked 90 FPS!)
    private lateinit var sunLightComp: DirectionalLightComponent
    private lateinit var skyFillComp: DirectionalLightComponent

    // Vehicle & world pools
    private val thrusters = mutableListOf<Entity>()
    private val wheels = mutableListOf<Entity>()
    private val wheelSpinners = mutableListOf<Entity>()
    private val tiles = mutableListOf<Entity>()

    // Crisp lightweight sunlit speedlines & subtle rhythmic portal edge bars
    private val speedStreaks = mutableListOf<Entity>()
    private val streakAngle = FloatArray(STREAK_COUNT)
    private val streakRadius = FloatArray(STREAK_COUNT)
    private val streakPhase = FloatArray(STREAK_COUNT)
    private val portalEdgeBars = mutableListOf<Entity>()

    // 20 crisp low-altitude rear-tire contact spark embers (never obscures wheel touchdown!)
    private val sparks = mutableListOf<Entity>()
    private val sparkVx = FloatArray(SPARK_COUNT)
    private val sparkVy = FloatArray(SPARK_COUNT)
    private val sparkVz = FloatArray(SPARK_COUNT)
    private var sparkOriginX = 0f
    private var sparkOriginY = 0f
    private var sparkOriginZ = 0f
    private var sparkTriggerFrame = -999999
    private var sparkLastEventSample = -1

    private var tileX = Int.MIN_VALUE
    private var tileZ = Int.MIN_VALUE
    private var spinAngleDeg = 0f
    private var lastFrame = 0
    private var lastPoseX = 0f
    private var lastPoseY = 0f
    private var lastPoseZ = 0f
    private var smoothedSpeed = 56f
    private var lastLightPulse = -1f

    // Spring-damped motorsport chase camera state
    private var camWorldY = 0f
    private var camInitialized = false
    private var airZoom = 0f

    // Vibrant Trackmania sunlit trim & smooth arch emissives (high-contrast jewel idle -> white-hot Mark burst!)
    private val neonCyan = unlitOpaque(0x085888)
    private val neonGold = unlitOpaque(0x9a5406)
    private val neonCoral = unlitOpaque(0x98163a)
    private val gateGlowMat = unlitAdd(0x000000).apply {
        setCullingMode(MaterialCullingMode.NONE)
    }

    // Clean airy additive VFX materials
    private val streakMat = unlitAdd(0x3a6482)
    private val sparkMat = unlitAdd(0xff9a3c)
    private val portalEdgeMat = unlitAdd(0x000000)

    // Crisp metallic supercar PBR materials (high contrast against sunlit sky & slate tarmac!)
    private val pearlBody = pbr(0xf8fbff, metal = 0.42f, rough = 0.14f)
    private val crimsonAero = pbr(0xee1d42, metal = 0.48f, rough = 0.18f)
    private val carbon = pbr(0x161d2d, metal = 0.45f, rough = 0.28f)
    private val alloy = pbr(0xe2eefc, metal = 0.88f, rough = 0.16f)
    private val canopyGlass = pbr(0x0c2440, metal = 0.78f, rough = 0.08f)
    private val tailLamp = unlitOpaque(0xff2442)
    private val boostFlame = unlitAdd(0x22c8ff)

    val roots: List<Entity>

    init {
        val portal = group("sky_portal").apply {
            // Place Portal flush with the Volume's front face (depth=0.60m -> front=+0.30m)
            // so Portal and BottomFront console sit on the exact same Z plane in 3D stereo!
            transform.setPosition(Vector3(0f, 0f, 0.285f))
            components.set(ModelComponent(MeshResource.createPlane(1.94f, 1.44f, 0.018f), PortalMaterial()))
            components.set(PortalComponent(world, true, false, true, false))
        }

        world.addChild(chasePitch)
        chasePitch.transform.setEulerAngles(EulerAngles(CHASE_PITCH_DEG, 0f, 0f))
        chasePitch.addChild(cameraYaw)
        cameraYaw.addChild(sky)
        cameraYaw.addChild(worldSpace)
        worldSpace.transform.setScaleVector(Vector3(SCALE))

        // 1. Sunlit Cerulean Blue Sky Dome with golden sun & painted sunlit clouds
        val skyMat = unlitOpaque(0xffffff).apply {
            setBaseColorTexture(tex("daylight.jpg"))
            setCullingMode(MaterialCullingMode.NONE)
        }
        sky.addChild(ModelEntity(mesh("panorama"), skyMat))

        // 2. Crisp Trackmania Sunlit Daylight Rig (castShadow = false -> huge 90fps GPU win!)
        sunLightComp = DirectionalLightComponent(Color4(1.0f, 0.97f, 0.90f, 1f), 1480f, false)
        val sunLight = group("sun_key_light").apply {
            components.set(sunLightComp)
            transform.setEulerAngles(EulerAngles(-46f, -34f, 0f))
        }
        skyFillComp = DirectionalLightComponent(Color4(0.56f, 0.82f, 1.0f, 1f), 740f, false)
        val skyFill = group("sky_azure_fill").apply {
            components.set(skyFillComp)
            transform.setEulerAngles(EulerAngles(-24f, 138f, 0f))
        }
        val warmBounce = group("horizon_bounce_light").apply {
            components.set(DirectionalLightComponent(Color4(1.0f, 0.90f, 0.76f, 1f), 280f, false))
            transform.setEulerAngles(EulerAngles(22f, 40f, 0f))
        }
        world.addChild(sunLight)
        world.addChild(skyFill)
        world.addChild(warmBounce)

        // 3. 16 Airy Sky-Wind Speedline Streaks along peripheral edges
        val streakMesh = MeshResource.createBox(Vector3(0.012f, 0.012f, 1.15f), 0.003f)
        for (i in 0 until STREAK_COUNT) {
            val ang = (i.toFloat() / STREAK_COUNT) * (2f * PI.toFloat())
            val rad = 1.65f + (i % 3) * 0.42f
            streakAngle[i] = ang
            streakRadius[i] = rad
            streakPhase[i] = (i * 0.37f) % 1.0f
            val st = ModelEntity(streakMesh, streakMat)
            cameraYaw.addChild(st)
            speedStreaks.add(st)
        }

        // 4. (Portal border bars removed so front-aligned Portal stays 100% pure edge-to-edge sky;
        //     Beat pulses radiate directly from the smooth swept 3D arches + gateGlow aura!)

        // 5. Sunlit Track, Fluffy 3D White Clouds & Coastal Sky-Metropolis PBR Meshes
        val sceneMaterials: List<Pair<String, () -> Material>> = listOf(
            "deck" to {
                pbr(0xffffff, metal = 0.22f, rough = 0.34f).apply {
                    setBaseColorTexture(tex("asphalt.jpg"))
                }
            },
            "boostDeck" to {
                pbr(0xffffff, metal = 0.24f, rough = 0.28f).apply {
                    setBaseColorTexture(tex("booster.jpg"))
                    setEmissiveColor(Color4(0.16f, 0.03f, 0.02f, 1f))
                }
            },
            "catchVocal" to {
                pbr(0xffffff, metal = 0.26f, rough = 0.26f).apply {
                    setBaseColorTexture(tex("catch_vocal.jpg"))
                    setEmissiveColor(Color4(0.14f, 0.10f, 0.01f, 1f))
                }
            },
            "catchBeat" to {
                pbr(0xffffff, metal = 0.26f, rough = 0.26f).apply {
                    setBaseColorTexture(tex("catch_beat.jpg"))
                    setEmissiveColor(Color4(0.02f, 0.12f, 0.18f, 1f))
                }
            },
            "deflectorFace" to {
                pbr(0xffffff, metal = 0.25f, rough = 0.24f).apply {
                    setBaseColorTexture(tex("deflector.jpg"))
                    setEmissiveColor(Color4(0.24f, 0.04f, 0.06f, 1f))
                }
            },
            "wallBlue" to { pbr(0x0284c7, metal = 0.30f, rough = 0.24f) },
            "wallPearl" to { pbr(0xf1f5f9, metal = 0.18f, rough = 0.30f) },
            "curbDark" to { pbr(0x283548, metal = 0.55f, rough = 0.32f) },
            "underHull" to { pbr(0x3a4a62, metal = 0.50f, rough = 0.38f) },
            "neonCyan" to { neonCyan },
            "neonGold" to { neonGold },
            "neonCoral" to { neonCoral },
            "gateGlow" to { gateGlowMat },
            // Fluffy Sunlit 3D White Cumulus Clouds (bright snow tops -> warm ivory -> soft sky-blue belly!)
            "cloudTop" to {
                pbr(0xffffff, metal = 0.0f, rough = 0.96f).apply {
                    setEmissiveColor(Color4(0.46f, 0.49f, 0.54f, 1f))
                }
            },
            "cloudLit" to {
                pbr(0xf0f6ff, metal = 0.0f, rough = 0.96f).apply {
                    setEmissiveColor(Color4(0.36f, 0.42f, 0.50f, 1f))
                }
            },
            "cloudShade" to {
                pbr(0xc2dcf4, metal = 0.0f, rough = 0.98f).apply {
                    setEmissiveColor(Color4(0.24f, 0.34f, 0.46f, 1f))
                }
            },
            // Bright Sunlit Coastal Glass & Pearl Skyscrapers far below the sky circuit
            "glass" to {
                pbr(0xffffff, metal = 0.48f, rough = 0.22f).apply {
                    setBaseColorTexture(tex("azure.jpg"))
                }
            },
            "pearl" to {
                pbr(0xffffff, metal = 0.24f, rough = 0.32f).apply {
                    setBaseColorTexture(tex("limestone.jpg"))
                }
            },
            "slate" to {
                pbr(0xffffff, metal = 0.42f, rough = 0.26f).apply {
                    setBaseColorTexture(tex("indigo.jpg"))
                }
            },
            "shade" to { pbr(0x9ab8d8, metal = 0.20f, rough = 0.48f) },
            "roof" to { pbr(0xdbeaf8, metal = 0.16f, rough = 0.50f) },
        )

        for ((name, matFactory) in sceneMaterials) {
            if (name in excerpt.meshes) {
                worldSpace.addChild(ModelEntity(mesh(name), matFactory()))
            }
        }

        // Repeating distant sunlit coastal horizon city tiles far below the clouds
        val tileDefs = listOf(
            "cityGlass" to pbr(0xffffff, metal = 0.44f, rough = 0.26f).apply { setBaseColorTexture(tex("azure.jpg")) },
            "cityPearl" to pbr(0xffffff, metal = 0.22f, rough = 0.36f).apply { setBaseColorTexture(tex("limestone.jpg")) },
            "citySlate" to pbr(0xffffff, metal = 0.38f, rough = 0.30f).apply { setBaseColorTexture(tex("indigo.jpg")) },
            "cityShade" to pbr(0x8fb0d4, metal = 0.18f, rough = 0.52f),
            "cityRoof" to pbr(0xd4e6f7, metal = 0.14f, rough = 0.56f),
            "cityGround" to pbr(0x64a8dc, metal = 0.15f, rough = 0.72f),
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

        // 6. 20 Crisp Low-Altitude Rear-Tire Contact Sparks (clean visual feedback without obscuring wheels!)
        val sparkMesh = MeshResource.createBox(Vector3(0.055f, 0.055f, 0.34f), 0.01f)
        for (i in 0 until SPARK_COUNT) {
            val sp = ModelEntity(sparkMesh, sparkMat).apply {
                transform.setScaleVector(Vector3(0.0001f))
            }
            worldSpace.addChild(sp)
            sparks.add(sp)
        }

        buildSupercar()
        worldSpace.addChild(car)

        roots = listOf(world, portal)
    }

    private fun buildSupercar() {
        car.addChild(ModelEntity(mesh("coachwork"), pearlBody))
        car.addChild(ModelEntity(mesh("canopy"), canopyGlass))

        // Crisp dark ground-contact shadow directly under chassis (makes touchdown unmistakable!)
        contactShadow.addChild(ModelEntity(MeshResource.createPlane(2.35f, 4.20f, 0.18f), carbon).apply {
            transform.setPosition(Vector3(0f, 0.025f, 0f))
            transform.setEulerAngles(EulerAngles(-90f, 0f, 0f))
        })
        car.addChild(contactShadow)

        fun part(sx: Float, sy: Float, sz: Float, x: Float, y: Float, z: Float, mat: Material) =
            ModelEntity(MeshResource.createBox(Vector3(sx, sy, sz), 0.01f), mat).apply {
                transform.setPosition(Vector3(x, y, z))
                car.addChild(this)
            }

        part(2.04f, 0.06f, 0.52f, 0f, 0.16f, -1.94f, carbon)
        part(1.78f, 0.05f, 0.36f, 0f, 0.20f, -1.90f, crimsonAero)
        part(1.88f, 0.07f, 3.30f, 0f, 0.14f, 0.02f, carbon)
        part(0.32f, 0.03f, 3.65f, 0f, 0.65f, -0.02f, crimsonAero)
        part(1.72f, 0.18f, 0.22f, 0f, 0.24f, 1.88f, carbon)

        part(1.56f, 0.065f, 0.08f, 0f, 0.56f, 1.93f, tailLamp)
        for (side in listOf(-1f, 1f)) {
            part(0.24f, 0.085f, 0.09f, side * 0.66f, 0.54f, 1.935f, tailLamp)
            part(0.20f, 0.10f, 0.16f, side * 0.54f, 0.30f, 1.90f, alloy)
            val flame = part(0.12f, 0.07f, 0.26f, side * 0.54f, 0.30f, 2.04f, boostFlame)
            thrusters.add(flame)
            part(0.14f, 0.12f, 2.38f, side * 0.98f, 0.22f, -0.02f, crimsonAero)
            part(0.18f, 0.09f, 0.24f, side * 1.02f, 0.66f, -0.52f, crimsonAero)
        }

        part(2.14f, 0.065f, 0.42f, 0f, 0.96f, 1.60f, carbon)
        part(2.14f, 0.025f, 0.11f, 0f, 0.99f, 1.76f, crimsonAero)
        for (side in listOf(-1f, 1f)) {
            part(0.06f, 0.30f, 0.20f, side * 0.66f, 0.80f, 1.58f, alloy)
            part(0.05f, 0.20f, 0.48f, side * 1.07f, 0.94f, 1.60f, crimsonAero)
        }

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

    private fun spawnSparks(px: Float, py: Float, pz: Float, heading: Float, frame: Int, seed: Int, intense: Boolean) {
        // Spawn behind the rear axle so sparks fan cleanly outward & never block the tires!
        val bx = -sin(heading)
        val bz = cos(heading)
        val rx = cos(heading)
        val rz = sin(heading)
        sparkOriginX = px + bx * 1.35f
        sparkOriginY = py + 0.14f
        sparkOriginZ = pz + bz * 1.35f
        sparkTriggerFrame = frame
        val boost = if (intense) 1.45f else 1.0f
        for (i in 0 until SPARK_COUNT) {
            val side = if (i % 2 == 0) -1f else 1f
            val h1 = sin((i * 12.9898f + seed * 78.233f)) * 43758.545f
            val r1 = h1 - floor(h1)
            val h2 = sin((i * 93.989f + seed * 19.19f)) * 28411.13f
            val r2 = h2 - floor(h2)
            val backSpd = (5.0f + r1 * 8.5f) * boost
            val latSpd = side * (3.0f + r2 * 7.5f) * boost
            sparkVx[i] = bx * backSpd + rx * latSpd
            sparkVy[i] = (2.2f + r2 * 5.2f) * boost
            sparkVz[i] = bz * backSpd + rz * latSpd
        }
    }

    fun draw(pose: Pose, frame: Int, excerpt: Excerpt) {
        val dtSec = ((frame - lastFrame).coerceIn(0, 4800)).toFloat() / excerpt.sampleRate
        lastFrame = frame

        if (dtSec > 0.002f && dtSec < 0.25f) {
            val dx = pose.x - lastPoseX
            val dy = pose.height - lastPoseY
            val dz = pose.z - lastPoseZ
            val instSpd = sqrt(dx * dx + dy * dy + dz * dz) / dtSec
            if (instSpd in 10f..120f) {
                smoothedSpeed += (instSpd - smoothedSpeed) * (1f - exp(-8f * dtSec))
            }
        }
        lastPoseX = pose.x
        lastPoseY = pose.height
        lastPoseZ = pose.z

        // Spring-damped Trackmania rollercoaster chase camera:
        // - Keeps camera cleanly centered inside the 8.4m 360° corkscrew cylinder (ZERO ceiling occlusion!)
        // - Gives generous vertical lag on 14m Mega-Drops so you VISUALLY watch the car plunge & SLAM!
        val carUpY = 1f - 2f * (pose.quat.x * pose.quat.x + pose.quat.z * pose.quat.z)
        val camTargetY = if (pose.grounded && carUpY < 0.85f) {
            pose.height - (1f - carUpY) * 2.85f
        } else {
            pose.height
        }
        if (!camInitialized || dtSec > 0.4f) {
            camWorldY = camTargetY
            airZoom = 0f
            camInitialized = true
        } else {
            val followRate = when {
                !pose.grounded -> 2.6f
                carUpY < 0.65f -> 6.5f
                else -> 8.5f
            }
            val alpha = 1f - exp(-followRate * dtSec.coerceAtLeast(0.004f))
            camWorldY += (camTargetY - camWorldY) * alpha
            camWorldY = camWorldY.coerceIn(camTargetY - 5.5f, camTargetY + 6.5f)

            val speedPull = ((smoothedSpeed - 54f) * 0.008f).coerceIn(-0.08f, 0.22f)
            val targetZoom = (if (pose.grounded) 0f else -0.18f) - speedPull
            airZoom += (targetZoom - airZoom) * (1f - exp(-5.5f * dtSec.coerceAtLeast(0.004f)))
        }

        // Physical event timers (Landing SLAM + Giant Wall Ricochet + Exact 0ms Calibrated Mark!)
        val lastLand = excerpt.landings.lastOrNull { it <= frame }
        val sinceLand = if (lastLand == null) 5f else (frame - lastLand).toFloat() / excerpt.sampleRate
        val lastHit = excerpt.stuntImpacts.lastOrNull { it <= frame }
        val sinceHit = if (lastHit == null) 5f else (frame - lastHit).toFloat() / excerpt.sampleRate

        val lastMark = excerpt.latestMark(frame)
        val sinceMark = if (lastMark != null) {
            ((frame - lastMark.sample).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 5f
        val markTier = lastMark?.tier ?: 1

        val tierMul = when (markTier) {
            3 -> 1.35f
            2 -> 1.12f
            else -> 0.88f
        }
        val markPulse = if (sinceMark < 0.30f) (exp(-sinceMark * 12.0f) * tierMul) else 0f
        val impactPulse = max(
            if (sinceLand < 0.20f) exp(-sinceLand * 14.0f) else 0f,
            if (sinceHit < 0.26f) exp(-sinceHit * 10.5f) * 1.35f else 0f,
        )
        val masterPulse = max(markPulse, impactPulse).coerceIn(0f, 1.35f)
        val p01 = masterPulse.coerceIn(0f, 1f)

        // Tactile camera impact punch + micro-shake on Landing SLAM & Giant Angled Wall Ricochet
        val landPunch = if (sinceLand < 0.15f) sin((sinceLand / 0.15f) * PI.toFloat()) * 0.050f else 0f
        val hitPunch = if (sinceHit < 0.19f) sin((sinceHit / 0.19f) * PI.toFloat()) * 0.078f else 0f
        val shakeAmp = (if (sinceLand < 0.12f) (1f - sinceLand / 0.12f) * 0.018f else 0f) +
            (if (sinceHit < 0.17f) (1f - sinceHit / 0.17f) * 0.036f else 0f)
        val shakeX = if (shakeAmp > 0.0005f) sin(frame * 0.19f) * shakeAmp else 0f
        val shakeY = if (shakeAmp > 0.0005f) cos(frame * 0.27f) * shakeAmp else 0f
        val markCameraKick = if (sinceMark < 0.13f) sin((sinceMark / 0.13f) * PI.toFloat()) * 0.030f * tierMul else 0f

        val lagFrames = (excerpt.sampleRate * 0.14f).toInt()
        val followYaw = excerpt.poseAt(frame - lagFrames).velHeading
        val camY = -0.44f - landPunch - hitPunch + shakeY

        cameraYaw.transform.setEulerAngles(EulerAngles(0f, followYaw * DEG, 0f))
        chasePitch.transform.setPosition(Vector3(shakeX, camY, CHASE_CAM_Z + airZoom + markCameraKick))
        worldSpace.transform.setPosition(Vector3(-pose.x * SCALE, -camWorldY * SCALE, -pose.z * SCALE))

        // Repeating distant sunlit coastal city tiles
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

        // Exact 1-to-1 live Jolt rigid-body pose & real 4-wheel suspension compression
        car.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
        car.transform.setQuaternion(pose.quat)
        contactShadow.transform.setScaleVector(Vector3(if (pose.grounded) 1f else 0.0001f))

        spinAngleDeg = (spinAngleDeg - dtSec * smoothedSpeed / 0.35f * DEG) % 360f
        val suspArr = floatArrayOf(pose.s0, pose.s1, pose.s2, pose.s3)
        for (i in 0..3) {
            wheels[i].transform.setPosition(
                Vector3(WHEEL_SLOTS[i][0], WHEEL_BASE_Y + suspArr[i], WHEEL_SLOTS[i][1])
            )
            wheelSpinners[i].transform.setEulerAngles(EulerAngles(spinAngleDeg, 0f, 0f))
        }

        // High-contrast Daylight Rhythmic Pulse: deep jewel idle -> blazing white-hot flash + additive arch aura on Mark!
        if (abs(masterPulse - lastLightPulse) > 0.02f) {
            lastLightPulse = masterPulse
            sunLightComp.intensity = 1440f + 720f * p01
            skyFillComp.intensity = 700f + 340f * p01

            val p2 = p01 * p01
            neonCyan.setBaseColor(Color4(0.04f + 0.88f * p2, 0.38f + 0.62f * p01, 0.62f + 0.38f * p01, 1f))
            neonGold.setBaseColor(Color4(0.62f + 0.38f * p01, 0.34f + 0.64f * p01, 0.03f + 0.78f * p2, 1f))
            neonCoral.setBaseColor(Color4(0.62f + 0.38f * p01, 0.10f + 0.68f * p2, 0.24f + 0.72f * p01, 1f))
            streakMat.setBaseColor(Color4(0.18f + 0.56f * p01, 0.32f + 0.58f * p01, 0.48f + 0.50f * p01, 1f))

            // Unmistakable additive inner-arch glow burst on every Mark beat!
            val glowBurst = (0.08f + 0.92f * (p01 * 0.75f + p2 * 0.25f)).coerceIn(0f, 1f)
            when (markTier) {
                3 -> gateGlowMat.setBaseColor(Color4(glowBurst, glowBurst * 0.82f, glowBurst * 0.28f, 1f))
                2 -> gateGlowMat.setBaseColor(Color4(glowBurst * 0.98f, glowBurst * 0.32f, glowBurst * 0.70f, 1f))
                else -> gateGlowMat.setBaseColor(Color4(glowBurst * 0.24f, glowBurst * 0.88f, glowBurst, 1f))
            }

            val edgeFlash = (markPulse * markPulse).coerceIn(0f, 0.85f)
            when (markTier) {
                3 -> portalEdgeMat.setBaseColor(Color4(edgeFlash, edgeFlash * 0.78f, edgeFlash * 0.20f, 1f))
                2 -> portalEdgeMat.setBaseColor(Color4(edgeFlash * 0.96f, edgeFlash * 0.26f, edgeFlash * 0.62f, 1f))
                else -> portalEdgeMat.setBaseColor(Color4(edgeFlash * 0.20f, edgeFlash * 0.85f, edgeFlash, 1f))
            }
        }

        // Clean airy peripheral wind streaks
        val streakLen = 0.60f + 1.45f * p01 + (if (!pose.grounded) 0.65f else 0f)
        val tSec = frame.toFloat() / excerpt.sampleRate
        for (i in 0 until STREAK_COUNT) {
            val prog = (streakPhase[i] + tSec * (1.75f + (smoothedSpeed - 50f) * 0.025f)) % 1.0f
            val sz = -20f + prog * 21.5f
            val ang = streakAngle[i]
            val rad = streakRadius[i]
            speedStreaks[i].transform.setPosition(Vector3(cos(ang) * rad, sin(ang) * rad * 0.72f + 0.25f, sz))
            speedStreaks[i].transform.setScaleVector(Vector3(1f + 0.6f * p01, 1f + 0.6f * p01, streakLen))
        }

        // Compact crisp blue-cyan exhaust flame (clean, never blocks tire view!)
        val flameScale = (if (pose.grounded) 0.85f else 0.55f) + 0.65f * p01
        for (t in thrusters) {
            t.transform.setScaleVector(Vector3(1f, 1f, flameScale))
        }

        // Crisp Rear-Tire Contact Sparks on Landing SLAM & Giant Wall Ricochet
        val newestImpact = maxOf(lastLand ?: -1, lastHit ?: -1)
        if (newestImpact > 0 && newestImpact != sparkLastEventSample && (frame - newestImpact) < (0.07f * excerpt.sampleRate).toInt()) {
            sparkLastEventSample = newestImpact
            val isAirCollision = (lastHit != null && lastHit == newestImpact)
            spawnSparks(pose.x, pose.height, pose.z, pose.velHeading, frame, newestImpact, intense = isAirCollision)
        }
        val sparkAge = (frame - sparkTriggerFrame).toFloat() / excerpt.sampleRate
        if (sparkAge in 0f..0.38f) {
            val life = (1f - sparkAge / 0.38f).coerceIn(0f, 1f)
            val sSize = 0.35f + 0.75f * life
            for (i in 0 until SPARK_COUNT) {
                val sx = sparkOriginX + sparkVx[i] * sparkAge
                val sy = sparkOriginY + sparkVy[i] * sparkAge - 0.5f * 16.0f * sparkAge * sparkAge
                val sz = sparkOriginZ + sparkVz[i] * sparkAge
                sparks[i].transform.setPosition(Vector3(sx, sy, sz))
                sparks[i].transform.setScaleVector(Vector3(sSize, sSize, sSize * 1.25f))
            }
        } else if (sparkTriggerFrame > -999999) {
            for (i in 0 until SPARK_COUNT) {
                sparks[i].transform.setScaleVector(Vector3(0.0001f))
            }
            sparkTriggerFrame = -999999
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

private fun unlitOpaque(rgb: Int) = UnlitMaterial.create(BlendingMode.OPAQUE).apply {
    setBaseColor(rgbColor(rgb))
    setApplyToneMapping(false)
}

private fun unlitAdd(rgb: Int) = UnlitMaterial.create(BlendingMode.ADD).apply {
    setBaseColor(rgbColor(rgb))
    setDepthWrite(false)
    setApplyToneMapping(false)
}

private fun pbr(rgb: Int, metal: Float, rough: Float) =
    PhysicallyBasedMaterial.create(BlendingMode.OPAQUE).apply {
        setBaseColor(rgbColor(rgb))
        setMetallic(metal)
        setRoughness(rough)
    }
