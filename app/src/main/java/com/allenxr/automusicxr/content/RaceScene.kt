package com.allenxr.automusicxr.content

import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.resource.*
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import kotlin.math.*

private const val SCALE = 0.20f
private const val DEG = 57.29578f
private const val CHASE_CAM_Z = -1.18f
private const val CHASE_PITCH_DEG = 10.5f
private const val WHEEL_BASE_Y = 0.35f
private const val LASER_COUNT = 14
private const val RING_COUNT = 12
private const val STREAK_COUNT = 28
private const val SPARK_COUNT = 40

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

    // Dynamic Beat Saber / Three.js concert strobe lighting rig
    private lateinit var keyLightComp: DirectionalLightComponent
    private lateinit var leftStrobeComp: DirectionalLightComponent
    private lateinit var rightStrobeComp: DirectionalLightComponent
    private lateinit var carUnderglowComp: PointLightComponent

    // Vehicle & world pools
    private val thrusters = mutableListOf<Entity>()
    private val wheels = mutableListOf<Entity>()
    private val wheelSpinners = mutableListOf<Entity>()
    private val tiles = mutableListOf<Entity>()

    // Three.js / Beat Saber additive VFX pools
    private val laserRoots = mutableListOf<Entity>()
    private val laserAngles = FloatArray(LASER_COUNT)
    private val warpRings = mutableListOf<Entity>()
    private val warpRingBaseZ = FloatArray(RING_COUNT)
    private val speedStreaks = mutableListOf<Entity>()
    private val streakAngle = FloatArray(STREAK_COUNT)
    private val streakRadius = FloatArray(STREAK_COUNT)
    private val streakPhase = FloatArray(STREAK_COUNT)
    private val portalEdgeBars = mutableListOf<Entity>()

    // 40-spark real 3D ballistic physics explosion pool
    private val sparks = mutableListOf<Entity>()
    private val sparkVx = FloatArray(SPARK_COUNT)
    private val sparkVy = FloatArray(SPARK_COUNT)
    private val sparkVz = FloatArray(SPARK_COUNT)
    private var sparkOriginX = 0f
    private var sparkOriginY = 0f
    private var sparkOriginZ = 0f
    private var sparkTriggerFrame = -999999
    private var sparkLastEventSample = -1

    // Impact shockwave rings
    private val landingRing = group("landing_shockwave")
    private val markRing = group("mark_shockwave")
    private val strikeBurst = group("corner_strike_burst")

    private var tileX = Int.MIN_VALUE
    private var tileZ = Int.MIN_VALUE
    private var litLanding = -1
    private var litMark = -1
    private var litImpact = -1
    private var spinAngleDeg = 0f
    private var lastFrame = 0
    private var lastPoseX = 0f
    private var lastPoseY = 0f
    private var lastPoseZ = 0f
    private var smoothedSpeed = 58f
    private var lastLightPulse = -1f
    private var lastMarkSampleIdx = -1
    private var markCounter = 0

    // Spring-damped motorsport chase camera state
    private var camWorldY = 0f
    private var camInitialized = false
    private var airZoom = 0f
    private var warpTravelZ = 0f

    // Track & world emissive neon materials (dark calm -> blinding strobe!)
    private val neonCyan = unlitOpaque(0x0a3848)
    private val neonGold = unlitOpaque(0x4a3408)
    private val neonCoral = unlitOpaque(0x480a26)

    // True Three.js AdditiveBlending volumetric VFX materials (zero Z-write artifacts, HDR bloom!)
    private val laserCoreMat = unlitAdd(0x204860)
    private val laserHaloCyan = unlitAdd(0x041826)
    private val laserHaloMagenta = unlitAdd(0x200418)
    private val laserHaloGold = unlitAdd(0x221604)
    private val warpRingMat = unlitAdd(0x061628)
    private val streakMat = unlitAdd(0x0a2234)
    private val sparkMat = unlitAdd(0xffd866)
    private val shockRingMat = unlitAdd(0x22eeff)
    private val portalEdgeMat = unlitAdd(0x000000)

    // High-contrast metallic supercar PBR materials (catches dramatic strobe flashes!)
    private val pearlBody = pbr(0xf5f8ff, metal = 0.52f, rough = 0.12f)
    private val crimsonAero = pbr(0xff1e4d, metal = 0.58f, rough = 0.16f)
    private val carbon = pbr(0x0f1422, metal = 0.48f, rough = 0.26f)
    private val alloy = pbr(0xdceaff, metal = 0.92f, rough = 0.14f)
    private val canopyGlass = pbr(0x081e36, metal = 0.80f, rough = 0.06f)
    private val tailLamp = unlitOpaque(0xff1a3c)
    private val boostFlame = unlitAdd(0x28f0ff)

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

        // Deep obsidian-midnight Beat Saber concert sky dome
        val skyMat = unlitOpaque(0xffffff).apply {
            setBaseColorTexture(tex("daylight.jpg"))
            setCullingMode(MaterialCullingMode.NONE)
        }
        sky.addChild(ModelEntity(mesh("panorama"), skyMat))

        // 1. EXTREME DYNAMIC-RANGE 3D STROBE LIGHTING RIG (dark idle -> blinding Mark flash!)
        keyLightComp = DirectionalLightComponent(Color4(0.86f, 0.94f, 1.0f, 1f), 280f, true)
        val keyLight = group("strobe_key_light").apply {
            components.set(keyLightComp)
            transform.setEulerAngles(EulerAngles(-44f, -26f, 0f))
        }
        leftStrobeComp = DirectionalLightComponent(Color4(0.08f, 0.92f, 1.0f, 1f), 120f, false)
        val leftStrobe = group("strobe_left_cyan").apply {
            components.set(leftStrobeComp)
            transform.setEulerAngles(EulerAngles(-20f, -125f, 0f))
        }
        rightStrobeComp = DirectionalLightComponent(Color4(1.0f, 0.16f, 0.68f, 1f), 120f, false)
        val rightStrobe = group("strobe_right_magenta").apply {
            components.set(rightStrobeComp)
            transform.setEulerAngles(EulerAngles(-20f, 125f, 0f))
        }
        world.addChild(keyLight)
        world.addChild(leftStrobe)
        world.addChild(rightStrobe)

        // 2. 14 TWO-LAYER VOLUMETRIC ADDITIVE CONCERT LASERS (white-hot core + wide bloom shell!)
        val coreBeamMesh = MeshResource.createBox(Vector3(0.045f, 26.0f, 0.045f), 0.005f)
        val haloBeamMesh = MeshResource.createBox(Vector3(0.22f, 26.0f, 0.22f), 0.02f)
        for (i in 0 until LASER_COUNT) {
            val side = if (i % 2 == 0) -1f else 1f
            val tier = i / 2
            val beam = group("stage_laser_$i")
            val haloMat = when {
                tier == 3 || tier == 6 -> laserHaloGold
                side < 0f -> laserHaloCyan
                else -> laserHaloMagenta
            }
            beam.addChild(ModelEntity(coreBeamMesh, laserCoreMat).apply {
                transform.setPosition(Vector3(0f, 12.5f, 0f))
            })
            beam.addChild(ModelEntity(haloBeamMesh, haloMat).apply {
                transform.setPosition(Vector3(0f, 12.5f, 0f))
            })
            beam.transform.setPosition(Vector3(side * (2.6f + tier * 1.45f), -3.8f, -10.5f - tier * 3.1f))
            laserAngles[i] = side * (16f + tier * 7f)
            cameraYaw.addChild(beam)
            laserRoots.add(beam)
        }

        // 3. 12 INFINITE THREE.JS ADDITIVE WARP-TUNNEL DIAMOND RINGS (rushing past camera at 72 m/s!)
        val ringSideMesh = MeshResource.createBox(Vector3(3.4f, 0.055f, 0.055f), 0.008f)
        val ringGlowMesh = MeshResource.createBox(Vector3(3.4f, 0.16f, 0.16f), 0.015f)
        for (i in 0 until RING_COUNT) {
            val ring = group("warp_ring_$i")
            val half = 1.72f
            val bars = arrayOf(
                floatArrayOf(0f, half, 0f, 0f),
                floatArrayOf(0f, -half, 0f, 0f),
                floatArrayOf(half, 0f, 0f, 90f),
                floatArrayOf(-half, 0f, 0f, 90f),
            )
            for (b in bars) {
                ring.addChild(ModelEntity(ringSideMesh, laserCoreMat).apply {
                    transform.setPosition(Vector3(b[0], b[1], b[2]))
                    transform.setEulerAngles(EulerAngles(0f, 0f, b[3]))
                })
                ring.addChild(ModelEntity(ringGlowMesh, warpRingMat).apply {
                    transform.setPosition(Vector3(b[0], b[1], b[2]))
                    transform.setEulerAngles(EulerAngles(0f, 0f, b[3]))
                })
            }
            warpRingBaseZ[i] = -i * 2.25f
            ring.transform.setPosition(Vector3(0f, 0.35f, warpRingBaseZ[i]))
            ring.transform.setEulerAngles(EulerAngles(0f, 0f, 45f))
            cameraYaw.addChild(ring)
            warpRings.add(ring)
        }

        // 4. 28 ADDITIVE HYPERSPACE SPEEDLINE STREAKS whipping past peripheral Portal edges!
        val streakMesh = MeshResource.createBox(Vector3(0.018f, 0.018f, 1.35f), 0.004f)
        for (i in 0 until STREAK_COUNT) {
            val ang = (i.toFloat() / STREAK_COUNT) * (2f * PI.toFloat())
            val rad = 1.45f + (i % 4) * 0.48f
            streakAngle[i] = ang
            streakRadius[i] = rad
            streakPhase[i] = (i * 0.37f) % 1.0f
            val st = ModelEntity(streakMesh, streakMat)
            cameraYaw.addChild(st)
            speedStreaks.add(st)
        }

        // 5. 4 ADDITIVE PORTAL-BORDER STROBE EDGE BARS (pitch dark idle -> blinding flash on Mark!)
        val edgeH = MeshResource.createBox(Vector3(1.90f, 0.022f, 0.01f), 0.004f)
        val edgeV = MeshResource.createBox(Vector3(0.022f, 1.40f, 0.01f), 0.004f)
        val edgeSpecs = arrayOf(
            Pair(edgeH, Vector3(0f, 0.70f, -0.05f)),
            Pair(edgeH, Vector3(0f, -0.70f, -0.05f)),
            Pair(edgeV, Vector3(-0.95f, 0f, -0.05f)),
            Pair(edgeV, Vector3(0.95f, 0f, -0.05f)),
        )
        for ((m, pos) in edgeSpecs) {
            val bar = ModelEntity(m, portalEdgeMat).apply {
                transform.setPosition(pos)
            }
            world.addChild(bar)
            portalEdgeBars.add(bar)
        }

        // 6. Track & Obsidian Cyber-Metropolis PBR meshes (no low-poly cloud blobs!)
        val sceneMaterials: List<Pair<String, () -> Material>> = listOf(
            "deck" to {
                pbr(0xffffff, metal = 0.42f, rough = 0.22f).apply {
                    setBaseColorTexture(tex("asphalt.jpg"))
                    setEmissiveColor(Color4(0.02f, 0.05f, 0.10f, 1f))
                }
            },
            "boostDeck" to {
                pbr(0xffffff, metal = 0.34f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("booster.jpg"))
                    setEmissiveColor(Color4(0.32f, 0.04f, 0.06f, 1f))
                }
            },
            "catchVocal" to {
                pbr(0xffffff, metal = 0.38f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("catch_vocal.jpg"))
                    setEmissiveColor(Color4(0.26f, 0.18f, 0.03f, 1f))
                }
            },
            "catchBeat" to {
                pbr(0xffffff, metal = 0.38f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("catch_beat.jpg"))
                    setEmissiveColor(Color4(0.04f, 0.22f, 0.32f, 1f))
                }
            },
            "deflectorFace" to {
                pbr(0xffffff, metal = 0.42f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("deflector.jpg"))
                    setEmissiveColor(Color4(0.42f, 0.05f, 0.08f, 1f))
                }
            },
            "wallBlue" to {
                pbr(0x0ea5e9, metal = 0.45f, rough = 0.16f).apply {
                    setEmissiveColor(Color4(0.03f, 0.16f, 0.28f, 1f))
                }
            },
            "wallPearl" to {
                pbr(0x94a3b8, metal = 0.35f, rough = 0.24f).apply {
                    setEmissiveColor(Color4(0.04f, 0.06f, 0.12f, 1f))
                }
            },
            "curbDark" to { pbr(0x0d1220, metal = 0.78f, rough = 0.24f) },
            "underHull" to { pbr(0x080c18, metal = 0.80f, rough = 0.30f) },
            "neonCyan" to { neonCyan },
            "neonGold" to { neonGold },
            "neonCoral" to { neonCoral },
            // Sleek Tron / Pistol Whip pitch-obsidian monoliths (highly reflective to strobe flashes!)
            "glass" to {
                pbr(0xffffff, metal = 0.78f, rough = 0.16f).apply {
                    setBaseColorTexture(tex("azure.jpg"))
                    setEmissiveColor(Color4(0.01f, 0.05f, 0.08f, 1f))
                }
            },
            "pearl" to {
                pbr(0xffffff, metal = 0.72f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("limestone.jpg"))
                    setEmissiveColor(Color4(0.06f, 0.01f, 0.06f, 1f))
                }
            },
            "slate" to {
                pbr(0xffffff, metal = 0.75f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("indigo.jpg"))
                    setEmissiveColor(Color4(0.04f, 0.03f, 0.08f, 1f))
                }
            },
            "shade" to { pbr(0x080b16, metal = 0.60f, rough = 0.26f) },
            "roof" to { pbr(0x0e1324, metal = 0.45f, rough = 0.38f) },
        )

        for ((name, matFactory) in sceneMaterials) {
            if (name in excerpt.meshes) {
                worldSpace.addChild(ModelEntity(mesh(name), matFactory()))
            }
        }

        // Repeating deep dark cyber-metropolis far beneath the sky circuit
        val tileDefs = listOf(
            "cityGlass" to pbr(0xffffff, metal = 0.70f, rough = 0.20f).apply { setBaseColorTexture(tex("azure.jpg")) },
            "cityPearl" to pbr(0xffffff, metal = 0.65f, rough = 0.24f).apply { setBaseColorTexture(tex("limestone.jpg")) },
            "citySlate" to pbr(0xffffff, metal = 0.68f, rough = 0.22f).apply { setBaseColorTexture(tex("indigo.jpg")) },
            "cityShade" to pbr(0x060812, metal = 0.50f, rough = 0.35f),
            "cityRoof" to pbr(0x0b0f1e, metal = 0.35f, rough = 0.48f),
            "cityGround" to pbr(0x03050c, metal = 0.25f, rough = 0.75f),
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

        // 7. Additive Landing & Mark Diamond Shockwave Rings
        val barMesh = MeshResource.createBox(Vector3(1.8f, 0.08f, 0.26f), 0.015f)
        for (side in listOf(-1f, 1f)) {
            landingRing.addChild(ModelEntity(barMesh, shockRingMat).apply {
                transform.setPosition(Vector3(side * 1.6f, 0.14f, 0f))
                transform.setEulerAngles(EulerAngles(0f, side * 18f, 0f))
            })
        }
        landingRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(landingRing)

        val diamondBar = MeshResource.createBox(Vector3(2.4f, 0.07f, 0.18f), 0.01f)
        for (k in 0 until 4) {
            val ang = k * 90f + 45f
            val rad = ang * (PI.toFloat() / 180f)
            markRing.addChild(ModelEntity(diamondBar, shockRingMat).apply {
                transform.setPosition(Vector3(cos(rad) * 1.4f, 0.20f, sin(rad) * 1.4f))
                transform.setEulerAngles(EulerAngles(0f, -ang + 90f, 0f))
            })
        }
        markRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(markRing)

        // Blinding additive starburst on mid-air deflector collision!
        strikeBurst.addChild(ModelEntity(MeshResource.createSphere(1.35f), sparkMat))
        strikeBurst.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(strikeBurst)

        // 8. 40 REAL 3D BALLISTIC PHYSICS SPARKS (erupt on every Landing SLAM & Mid-Air Bumper BAM!)
        val sparkMesh = MeshResource.createBox(Vector3(0.11f, 0.11f, 0.55f), 0.02f)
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

        // Dynamic neon underglow & impact flash PointLight mounted directly under the supercar!
        carUnderglowComp = PointLightComponent(Color4(0.14f, 0.90f, 1.0f, 1f), 450f, 8f)
        car.addChild(group("car_underglow").apply {
            components.set(carUnderglowComp)
            transform.setPosition(Vector3(0f, -0.15f, 0.2f))
        })

        contactShadow.addChild(ModelEntity(MeshResource.createPlane(2.45f, 4.35f, 0.18f), carbon).apply {
            transform.setPosition(Vector3(0f, 0.02f, 0f))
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
            val flame = part(0.16f, 0.09f, 0.36f, side * 0.54f, 0.30f, 2.08f, boostFlame)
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

    private fun spawnSparks(px: Float, py: Float, pz: Float, frame: Int, seed: Int, intense: Boolean) {
        sparkOriginX = px
        sparkOriginY = py + 0.25f
        sparkOriginZ = pz
        sparkTriggerFrame = frame
        val speedBoost = if (intense) 1.55f else 1.0f
        for (i in 0 until SPARK_COUNT) {
            val h1 = sin((i * 12.9898f + seed * 78.233f)) * 43758.545f
            val r1 = h1 - floor(h1)
            val h2 = sin((i * 93.989f + seed * 19.19f)) * 28411.13f
            val r2 = h2 - floor(h2)
            val ang = r1 * (2f * PI.toFloat())
            val spd = (6.5f + r2 * 15.5f) * speedBoost
            sparkVx[i] = cos(ang) * spd
            sparkVy[i] = (5.0f + r2 * 12.5f) * speedBoost
            sparkVz[i] = sin(ang) * spd
        }
    }

    fun draw(pose: Pose, frame: Int, excerpt: Excerpt) {
        val dtSec = ((frame - lastFrame).coerceIn(0, 4800)).toFloat() / excerpt.sampleRate
        lastFrame = frame

        // Measure live speed for visceral FOV/zoom pullback and warp-tunnel speed!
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

        // Spring-damped vertical motorsport chase camera (huge weight & airtime feel!)
        if (!camInitialized || dtSec > 0.4f) {
            camWorldY = pose.height
            airZoom = 0f
            camInitialized = true
        } else {
            val followRate = if (pose.grounded) 9.0f else 3.4f
            val alpha = 1f - exp(-followRate * dtSec.coerceAtLeast(0.004f))
            camWorldY += (pose.height - camWorldY) * alpha
            camWorldY = camWorldY.coerceIn(pose.height - 3.6f, pose.height + 3.2f)

            val speedPull = ((smoothedSpeed - 52f) * 0.0085f).coerceIn(-0.08f, 0.22f)
            val targetZoom = (if (pose.grounded) 0f else -0.15f) - speedPull
            airZoom += (targetZoom - airZoom) * (1f - exp(-6.0f * dtSec.coerceAtLeast(0.004f)))
        }

        // Physical event timers (Landing SLAM + Mid-Air Bumper BAM + Calibrated Mark STROBE!)
        val lastLand = excerpt.landings.lastOrNull { it <= frame }
        val sinceLand = if (lastLand == null) 5f else (frame - lastLand).toFloat() / excerpt.sampleRate
        val lastHit = excerpt.stuntImpacts.lastOrNull { it <= frame }
        val sinceHit = if (lastHit == null) 5f else (frame - lastHit).toFloat() / excerpt.sampleRate

        val lastMark = excerpt.latestMark(frame)
        val sinceMark = if (lastMark != null) {
            ((frame - lastMark.sample).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 5f
        val markTier = lastMark?.tier ?: 1
        if (lastMark != null && lastMark.sample != lastMarkSampleIdx) {
            lastMarkSampleIdx = lastMark.sample
            markCounter++
        }

        // RAZOR-SHARP STROBE PULSE ENVELOPE (instant 0ms attack -> crisp fast exponential decay!)
        // Dark calm (0.0) between beats -> blinding 1.0..1.5 explosion right on every Mark!
        val tierMul = when (markTier) {
            3 -> 1.55f
            2 -> 1.20f
            else -> 0.92f
        }
        val markStrobe = if (sinceMark < 0.36f) (exp(-sinceMark * 11.5f) * tierMul) else 0f
        val impactStrobe = max(
            if (sinceLand < 0.22f) exp(-sinceLand * 14.0f) else 0f,
            if (sinceHit < 0.28f) exp(-sinceHit * 10.5f) * 1.45f else 0f,
        )
        val masterPulse = max(markStrobe, impactStrobe).coerceIn(0f, 1.55f)
        val p01 = masterPulse.coerceIn(0f, 1f)

        // Visceral camera impact kick + high-frequency micro-shake on every Landing SLAM & Bumper BAM!
        val landPunch = if (sinceLand < 0.16f) sin((sinceLand / 0.16f) * PI.toFloat()) * 0.056f else 0f
        val hitPunch = if (sinceHit < 0.20f) sin((sinceHit / 0.20f) * PI.toFloat()) * 0.085f else 0f
        val shakeAmp = (if (sinceLand < 0.13f) (1f - sinceLand / 0.13f) * 0.022f else 0f) +
            (if (sinceHit < 0.18f) (1f - sinceHit / 0.18f) * 0.042f else 0f)
        val shakeX = if (shakeAmp > 0.0005f) sin(frame * 0.19f) * shakeAmp else 0f
        val shakeY = if (shakeAmp > 0.0005f) cos(frame * 0.27f) * shakeAmp else 0f
        val markCameraKick = if (sinceMark < 0.14f) sin((sinceMark / 0.14f) * PI.toFloat()) * 0.038f * tierMul else 0f

        val lagFrames = (excerpt.sampleRate * 0.14f).toInt()
        val followYaw = excerpt.poseAt(frame - lagFrames).velHeading
        val camY = -0.44f - landPunch - hitPunch + shakeY

        cameraYaw.transform.setEulerAngles(EulerAngles(0f, followYaw * DEG, 0f))
        chasePitch.transform.setPosition(Vector3(shakeX, camY, CHASE_CAM_Z + airZoom + markCameraKick))
        worldSpace.transform.setPosition(Vector3(-pose.x * SCALE, -camWorldY * SCALE, -pose.z * SCALE))

        // Repeating distant obsidian city tiles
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

        // Exact 1-to-1 rigid-body car pose & real 4-wheel suspension travel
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

        // === TRUE CONCERT STROBE LIGHTING & ADDITIVE BLOOM PULSE (dark calm -> blinding Mark flash!) ===
        if (abs(masterPulse - lastLightPulse) > 0.025f) {
            lastLightPulse = masterPulse

            // 1. Directional & Point Strobe Lights: 280 -> 5800+ (HUGE unmistakable scene flash!)
            keyLightComp.intensity = 280f + 5200f * masterPulse
            val leftTurn = (markCounter % 2 == 0) || (markTier >= 3)
            val rightTurn = (markCounter % 2 == 1) || (markTier >= 3)
            leftStrobeComp.intensity = 110f + (if (leftTurn) 4400f else 1400f) * masterPulse
            rightStrobeComp.intensity = 110f + (if (rightTurn) 4400f else 1400f) * masterPulse
            if (markTier == 3 && markStrobe > 0.2f) {
                rightStrobeComp.color = Color4(1.0f, 0.78f, 0.12f, 1f)
            } else {
                rightStrobeComp.color = Color4(1.0f, 0.14f, 0.68f, 1f)
            }

            // Car underglow PointLight slams bright onto track on landings & impacts!
            carUnderglowComp.intensity = 420f + 4200f * max(impactStrobe, markStrobe * 0.75f)
            carUnderglowComp.attenuationRadius = 7f + 13f * max(impactStrobe, p01)

            // 2. Track & Diamond Gate Neon Emissives: deep dim between beats -> blazing white-neon on Mark!
            val p2 = p01 * p01
            neonCyan.setBaseColor(Color4(0.05f + 0.90f * p2, 0.24f + 0.76f * p01, 0.36f + 0.64f * p01, 1f))
            neonGold.setBaseColor(Color4(0.32f + 0.68f * p01, 0.22f + 0.72f * p01, 0.04f + 0.75f * p2, 1f))
            neonCoral.setBaseColor(Color4(0.30f + 0.70f * p01, 0.05f + 0.75f * p2, 0.18f + 0.72f * p01, 1f))

            // 3. Volumetric Additive Laser Core + Bloom Halos (nearly invisible dark idle -> blinding white-hot flash!)
            laserCoreMat.setBaseColor(Color4(0.08f + 0.92f * p01, 0.18f + 0.82f * p01, 0.28f + 0.72f * p01, 1f))
            laserHaloCyan.setBaseColor(Color4(0.01f + 0.45f * p2, 0.06f + 0.94f * p01, 0.10f + 0.90f * p01, 1f))
            laserHaloMagenta.setBaseColor(Color4(0.08f + 0.92f * p01, 0.01f + 0.55f * p2, 0.06f + 0.78f * p01, 1f))
            laserHaloGold.setBaseColor(Color4(0.08f + 0.92f * p01, 0.05f + 0.78f * p01, 0.01f + 0.45f * p2, 1f))

            // 4. Warp-Tunnel Rings & Hyperspace Speedlines
            if (markTier == 3) {
                warpRingMat.setBaseColor(Color4(0.04f + 0.96f * p01, 0.04f + 0.76f * p01, 0.08f + 0.42f * p2, 1f))
            } else if (markCounter % 2 == 0) {
                warpRingMat.setBaseColor(Color4(0.03f + 0.55f * p2, 0.09f + 0.88f * p01, 0.16f + 0.84f * p01, 1f))
            } else {
                warpRingMat.setBaseColor(Color4(0.08f + 0.90f * p01, 0.03f + 0.45f * p2, 0.12f + 0.76f * p01, 1f))
            }
            streakMat.setBaseColor(Color4(0.06f + 0.85f * p01, 0.14f + 0.80f * p01, 0.22f + 0.78f * p01, 1f))

            // 5. Portal-Border Strobe Flash (completely dark 0.0 between beats -> blinding flash on Mark!)
            val edgeFlash = (markStrobe * markStrobe).coerceIn(0f, 1f)
            when (markTier) {
                3 -> portalEdgeMat.setBaseColor(Color4(edgeFlash, edgeFlash * 0.78f, edgeFlash * 0.22f, 1f))
                2 -> portalEdgeMat.setBaseColor(Color4(edgeFlash, edgeFlash * 0.24f, edgeFlash * 0.68f, 1f))
                else -> portalEdgeMat.setBaseColor(Color4(edgeFlash * 0.22f, edgeFlash * 0.92f, edgeFlash, 1f))
            }
        }

        // === BEAT-SNAP CONCERT LASER CHOREOGRAPHY (4 crisp Beat Saber formations snapping on EVERY Mark!) ===
        val formation = markCounter % 4
        val snapRate = 1f - exp(-18f * dtSec.coerceAtLeast(0.004f))
        val beamWidth = 0.24f + 3.25f * masterPulse
        val beamLen = 0.72f + 0.55f * masterPulse
        for (i in 0 until LASER_COUNT) {
            val side = if (i % 2 == 0) -1f else 1f
            val tier = i / 2
            val targetAngle = when (formation) {
                0 -> side * (10f + tier * 8.5f)                          // Cathedral Fan
                1 -> -side * (24f + tier * 6.0f)                         // Giant X-Cross!
                2 -> side * (38f - tier * 5.0f)                          // Converging V-Pyramid
                else -> side * (6f + tier * 11f) + (if (tier % 2 == 0) 14f else -14f) // Concert Wings
            }
            laserAngles[i] += (targetAngle - laserAngles[i]) * snapRate
            laserRoots[i].transform.setEulerAngles(EulerAngles(14f - tier * 2.5f, 0f, laserAngles[i]))
            laserRoots[i].transform.setScaleVector(Vector3(beamWidth, beamLen, beamWidth))
        }

        // === INFINITE THREE.JS WARP-TUNNEL RINGS (rushing past camera + propagating Beat-Wave pulse!) ===
        warpTravelZ = (warpTravelZ + dtSec * (smoothedSpeed * 0.24f)) % 2.25f
        for (i in 0 until RING_COUNT) {
            val zPos = warpRingBaseZ[i] + warpTravelZ + 1.2f
            val depthNorm = ((-zPos) / 26.0f).coerceIn(0f, 1f)
            // Propagating shockwave ring pulse racing down the tunnel after every Mark!
            val waveDist = abs(sinceMark * 3.8f - depthNorm)
            val ringWave = if (sinceMark < 0.45f) exp(-waveDist * 14f) * tierMul else 0f
            val rScale = 0.92f + 0.42f * ringWave
            val spin = 45f + sin(frame * 0.000018f + i * 0.4f) * 14f
            warpRings[i].transform.setPosition(Vector3(0f, 0.35f, zPos))
            warpRings[i].transform.setEulerAngles(EulerAngles(0f, 0f, spin))
            warpRings[i].transform.setScaleVector(Vector3(rScale, rScale, 1f + 2.2f * ringWave))
        }

        // === HYPERSPACE SPEEDLINE STREAKS ===
        val streakLen = 0.65f + 2.4f * masterPulse + (if (!pose.grounded) 0.9f else 0f)
        val tSec = frame.toFloat() / excerpt.sampleRate
        for (i in 0 until STREAK_COUNT) {
            val prog = (streakPhase[i] + tSec * (1.85f + (smoothedSpeed - 50f) * 0.03f)) % 1.0f
            val sz = -22f + prog * 23.5f
            val ang = streakAngle[i]
            val rad = streakRadius[i]
            speedStreaks[i].transform.setPosition(Vector3(cos(ang) * rad, sin(ang) * rad * 0.72f + 0.2f, sz))
            speedStreaks[i].transform.setScaleVector(Vector3(1f + 1.4f * p01, 1f + 1.4f * p01, streakLen))
        }

        // Exhaust thruster plasma bloom
        val flameScale = (if (pose.grounded) 0.9f else 0.65f) + 1.45f * masterPulse
        for (t in thrusters) {
            t.transform.setScaleVector(Vector3(1f + 0.5f * p01, 1f + 0.5f * p01, flameScale))
        }

        // === TRIGGER 40-SPARK 3D BALLISTIC EXPLOSION ON EVERY LANDING SLAM OR MID-AIR BUMPER BAM ===
        val newestImpact = maxOf(lastLand ?: -1, lastHit ?: -1)
        if (newestImpact > 0 && newestImpact != sparkLastEventSample && (frame - newestImpact) < (0.08f * excerpt.sampleRate).toInt()) {
            sparkLastEventSample = newestImpact
            val isAirCollision = (lastHit != null && lastHit == newestImpact)
            spawnSparks(pose.x, pose.height, pose.z, frame, newestImpact, intense = isAirCollision)
        }
        val sparkAge = (frame - sparkTriggerFrame).toFloat() / excerpt.sampleRate
        if (sparkAge in 0f..0.52f) {
            val life = (1f - sparkAge / 0.52f).coerceIn(0f, 1f)
            val sSize = (0.35f + 1.15f * life)
            for (i in 0 until SPARK_COUNT) {
                val sx = sparkOriginX + sparkVx[i] * sparkAge
                val sy = sparkOriginY + sparkVy[i] * sparkAge - 0.5f * 18.0f * sparkAge * sparkAge
                val sz = sparkOriginZ + sparkVz[i] * sparkAge
                sparks[i].transform.setPosition(Vector3(sx, sy, sz))
                sparks[i].transform.setScaleVector(Vector3(sSize, sSize, sSize * 1.4f))
            }
        } else if (sparkTriggerFrame > -999999) {
            for (i in 0 until SPARK_COUNT) {
                sparks[i].transform.setScaleVector(Vector3(0.0001f))
            }
            sparkTriggerFrame = -999999
        }

        // Expanding Additive Beat Saber Diamond Shockwave around car on every Mark
        if (lastMark != null && sinceMark < 0.28f) {
            if (litMark != lastMark.sample) {
                markRing.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
                markRing.transform.setEulerAngles(EulerAngles(0f, -pose.velHeading * DEG, 0f))
                litMark = lastMark.sample
            }
            val expandM = (0.85f + sinceMark * 11.5f) * tierMul
            markRing.transform.setScaleVector(Vector3(expandM, 1.4f, expandM))
        } else if (litMark >= 0) {
            markRing.transform.setScaleVector(Vector3(0.0001f))
            litMark = -1
        }

        // Landing Shockwave Flash on Catch Deck
        if (lastLand != null && sinceLand < 0.22f) {
            if (litLanding != lastLand) {
                val lp = excerpt.poseAt(lastLand)
                landingRing.transform.setPosition(Vector3(lp.x, lp.height, lp.z))
                landingRing.transform.setEulerAngles(EulerAngles(0f, -lp.velHeading * DEG, 0f))
                litLanding = lastLand
            }
            val expand = 1.0f + sinceLand * 7.8f
            landingRing.transform.setScaleVector(Vector3(expand, 1.5f, expand))
        } else if (litLanding >= 0) {
            landingRing.transform.setScaleVector(Vector3(0.0001f))
            litLanding = -1
        }

        // Blinding Aerial Deflector Impact Burst
        if (lastHit != null && sinceHit < 0.26f) {
            if (litImpact != lastHit) {
                val hp = excerpt.poseAt(lastHit)
                strikeBurst.transform.setPosition(Vector3(hp.x, hp.height + 0.45f, hp.z))
                litImpact = lastHit
            }
            val s = (2.8f - sinceHit * 9.5f).coerceAtLeast(0.05f)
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

private fun unlitOpaque(rgb: Int) = UnlitMaterial.create(BlendingMode.OPAQUE).apply {
    setBaseColor(rgbColor(rgb))
    setApplyToneMapping(false)
}

/** True Three.js AdditiveBlending volumetric glow material (zero depthWrite occlusion!). */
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
