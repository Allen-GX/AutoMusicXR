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
private const val CHASE_CAM_Z = -1.36f
private const val CHASE_PITCH_DEG = 12.0f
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
    private val laserBeams = mutableListOf<Entity>()

    private var tileX = Int.MIN_VALUE
    private var tileZ = Int.MIN_VALUE
    private var litLanding = -1
    private var litMark = -1
    private var litImpact = -1
    private var spinAngleDeg = 0f
    private var lastFrame = 0
    private var lastNeonPulse = -1f

    // Spring-damped chase camera state (frees the car visually from road glue so jumps & drops feel weighty!)
    private var camWorldY = 0f
    private var camInitialized = false
    private var airZoom = 0f

    // Beat Saber / Pistol Whip reactive neon & laser materials
    private val neonCyan = unlit(0x22eeff)
    private val neonGold = unlit(0xffcf33)
    private val neonCoral = unlit(0xff2e88)
    private val neonMagenta = unlit(0xf43f97)
    private val laserCyan = unlit(0x18e8ff)
    private val laserMagenta = unlit(0xff2a9d)

    // Supercar PBR materials (Pearl-White & Crimson Cyber Aero Prototype)
    private val pearlBody = pbr(0xf5f8fc, metal = 0.42f, rough = 0.14f)
    private val crimsonAero = pbr(0xff2855, metal = 0.50f, rough = 0.18f)
    private val carbon = pbr(0x131926, metal = 0.44f, rough = 0.30f)
    private val alloy = pbr(0xd8e8f5, metal = 0.88f, rough = 0.16f)
    private val canopyGlass = pbr(0x102840, metal = 0.72f, rough = 0.08f)
    private val tailLamp = unlit(0xff1e42)
    private val boostFlame = unlit(0x38f6ff)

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

        // Beat Saber / Pistol Whip cyber-twilight closed sky dome
        val skyMat = unlit(0xffffff).apply {
            setBaseColorTexture(tex("daylight.jpg"))
            setCullingMode(MaterialCullingMode.NONE)
        }
        sky.addChild(ModelEntity(mesh("panorama"), skyMat))

        // Bold Beat Saber concert sweeping diagonal sky-lasers inside the 3D Portal horizon!
        val beamMesh = MeshResource.createBox(Vector3(0.095f, 24.0f, 0.095f), 0.012f)
        for (i in 0 until 10) {
            val side = if (i % 2 == 0) -1f else 1f
            val tier = i / 2
            val beam = group("stage_laser_$i")
            val mat = when {
                tier == 2 -> neonGold
                side < 0f -> laserCyan
                else -> laserMagenta
            }
            beam.addChild(ModelEntity(beamMesh, mat).apply {
                transform.setPosition(Vector3(0f, 11.5f, 0f))
            })
            beam.transform.setPosition(Vector3(side * (3.2f + tier * 2.1f), -3.6f, -13.0f - tier * 4.2f))
            cameraYaw.addChild(beam)
            laserBeams.add(beam)
        }

        // High-contrast cyber-twilight directional rim lighting (cool cyan key + magenta accent + clean bounce)
        val keyLight = group("cyber_key_light").apply {
            components.set(DirectionalLightComponent(Color4(0.86f, 0.94f, 1.0f, 1f), 2100f, true))
            transform.setEulerAngles(EulerAngles(-46f, -32f, 0f))
        }
        val magentaRim = group("magenta_rim_light").apply {
            components.set(DirectionalLightComponent(Color4(1.0f, 0.45f, 0.78f, 1f), 1050f, false))
            transform.setEulerAngles(EulerAngles(-24f, 140f, 0f))
        }
        val cyanBounce = group("cyan_under_light").apply {
            components.set(DirectionalLightComponent(Color4(0.35f, 0.85f, 1.0f, 1f), 560f, false))
            transform.setEulerAngles(EulerAngles(52f, 20f, 0f))
        }
        cameraYaw.addChild(keyLight)
        cameraYaw.addChild(magentaRim)
        cameraYaw.addChild(cyanBounce)

        // PBR Materials for Modular Trackmania / Beat Saber Cyber-Stage
        val sceneMaterials = mapOf<String, () -> Material>(
            "deck" to {
                pbr(0xffffff, metal = 0.22f, rough = 0.34f).apply {
                    setBaseColorTexture(tex("asphalt.jpg"))
                    setEmissiveColor(Color4(0.03f, 0.06f, 0.12f, 1f))
                }
            },
            "boostDeck" to {
                pbr(0xffffff, metal = 0.25f, rough = 0.26f).apply {
                    setBaseColorTexture(tex("booster.jpg"))
                    setEmissiveColor(Color4(0.32f, 0.05f, 0.08f, 1f))
                }
            },
            "catchVocal" to {
                pbr(0xffffff, metal = 0.28f, rough = 0.24f).apply {
                    setBaseColorTexture(tex("catch_vocal.jpg"))
                    setEmissiveColor(Color4(0.28f, 0.18f, 0.03f, 1f))
                }
            },
            "catchBeat" to {
                pbr(0xffffff, metal = 0.28f, rough = 0.24f).apply {
                    setBaseColorTexture(tex("catch_beat.jpg"))
                    setEmissiveColor(Color4(0.04f, 0.22f, 0.28f, 1f))
                }
            },
            "deflectorFace" to {
                pbr(0xffffff, metal = 0.40f, rough = 0.22f).apply {
                    setBaseColorTexture(tex("deflector.jpg"))
                    setEmissiveColor(Color4(0.34f, 0.04f, 0.06f, 1f))
                }
            },
            "wallBlue" to {
                pbr(0x0ea5e9, metal = 0.34f, rough = 0.18f).apply {
                    setEmissiveColor(Color4(0.04f, 0.18f, 0.32f, 1f))
                }
            },
            "wallPearl" to {
                pbr(0xcbd5f5, metal = 0.18f, rough = 0.28f).apply {
                    setEmissiveColor(Color4(0.06f, 0.08f, 0.14f, 1f))
                }
            },
            "curbDark" to { pbr(0x141b2d, metal = 0.72f, rough = 0.28f) },
            "underHull" to { pbr(0x0d1324, metal = 0.75f, rough = 0.35f) },
            "neonCyan" to { neonCyan },
            "neonGold" to { neonGold },
            "neonCoral" to { neonCoral },
            // Pistol Whip dark obsidian skyscrapers with emissive neon window strips
            "glass" to {
                pbr(0xffffff, metal = 0.65f, rough = 0.18f).apply {
                    setBaseColorTexture(tex("azure.jpg"))
                    setEmissiveColor(Color4(0.04f, 0.12f, 0.18f, 1f))
                }
            },
            "pearl" to {
                pbr(0xffffff, metal = 0.55f, rough = 0.22f).apply {
                    setBaseColorTexture(tex("limestone.jpg"))
                    setEmissiveColor(Color4(0.12f, 0.04f, 0.14f, 1f))
                }
            },
            "slate" to {
                pbr(0xffffff, metal = 0.60f, rough = 0.20f).apply {
                    setBaseColorTexture(tex("indigo.jpg"))
                    setEmissiveColor(Color4(0.10f, 0.08f, 0.04f, 1f))
                }
            },
            "shade" to { pbr(0x101528, metal = 0.50f, rough = 0.30f) },
            "roof" to { pbr(0x181f36, metal = 0.35f, rough = 0.45f) },
        )

        for ((name, matFactory) in sceneMaterials) {
            if (name in excerpt.meshes) {
                worldSpace.addChild(ModelEntity(mesh(name), matFactory()))
            }
        }

        // Repeating lower cyber-metropolis far beneath the sky circuit
        val tileDefs = listOf(
            "cityGlass" to pbr(0xffffff, metal = 0.55f, rough = 0.22f).apply { setBaseColorTexture(tex("azure.jpg")) },
            "cityPearl" to pbr(0xffffff, metal = 0.45f, rough = 0.28f).apply { setBaseColorTexture(tex("limestone.jpg")) },
            "citySlate" to pbr(0xffffff, metal = 0.50f, rough = 0.24f).apply { setBaseColorTexture(tex("indigo.jpg")) },
            "cityShade" to pbr(0x0c1020, metal = 0.40f, rough = 0.40f),
            "cityRoof" to pbr(0x141b30, metal = 0.25f, rough = 0.55f),
            "cityGround" to pbr(0x070a16, metal = 0.20f, rough = 0.80f),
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

        // Sleek Beat Saber Landing Impact Chevron Bars
        val barMesh = MeshResource.createBox(Vector3(1.5f, 0.05f, 0.22f), 0.01f)
        for (side in listOf(-1f, 1f)) {
            landingRing.addChild(ModelEntity(barMesh, neonGold).apply {
                transform.setPosition(Vector3(side * 2.5f, 0.08f, 0f))
            })
        }
        landingRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(landingRing)

        // Sleek Beat Saber Diamond Shockwave Ring expanding around the car on every calibrated Mark!
        val markBarMesh = MeshResource.createBox(Vector3(2.2f, 0.055f, 0.14f), 0.008f)
        for (k in 0 until 4) {
            val ang = k * (PI.toFloat() * 0.5f) + PI.toFloat() * 0.25f
            markRing.addChild(ModelEntity(markBarMesh, neonMagenta).apply {
                transform.setPosition(Vector3(sin(ang) * 2.4f, 0.35f, cos(ang) * 2.4f))
                transform.setEulerAngles(EulerAngles(0f, ang * DEG, 0f))
            })
        }
        markRing.transform.setScaleVector(Vector3(0.0001f))
        worldSpace.addChild(markRing)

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
        contactShadow.addChild(ModelEntity(shadowDisc, unlit(0x080c18)).apply {
            transform.setScaleVector(Vector3(1.06f, 1f, 1.96f))
            transform.setPosition(Vector3(0f, 0.02f, 0.04f))
        })

        car.addChild(ModelEntity(mesh("coachwork"), pearlBody))
        car.addChild(ModelEntity(mesh("canopy"), canopyGlass))

        fun part(w: Float, h: Float, d: Float, x: Float, y: Float, z: Float, m: Material): Entity {
            val e = ModelEntity(MeshResource.createBox(Vector3(w, h, d), 0.02f), m)
            e.transform.setPosition(Vector3(x, y, z))
            car.addChild(e)
            return e
        }

        part(0.36f, 0.04f, 1.55f, 0f, 0.56f, -1.05f, crimsonAero)
        part(1.82f, 0.06f, 0.34f, 0f, 0.14f, -1.90f, carbon)
        part(1.88f, 0.26f, 0.14f, 0f, 0.42f, 1.86f, carbon)
        part(1.56f, 0.055f, 0.08f, 0f, 0.56f, 1.93f, tailLamp)
        for (side in listOf(-1f, 1f)) {
            part(0.24f, 0.085f, 0.09f, side * 0.66f, 0.54f, 1.935f, tailLamp)
            part(0.20f, 0.10f, 0.16f, side * 0.54f, 0.30f, 1.90f, alloy)
            val flame = part(0.14f, 0.07f, 0.22f, side * 0.54f, 0.30f, 2.02f, boostFlame)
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

    fun draw(pose: Pose, frame: Int, excerpt: Excerpt) {
        val dtSec = ((frame - lastFrame).coerceIn(0, 4800)).toFloat() / excerpt.sampleRate
        lastFrame = frame

        // Spring-damped vertical camera tracking: car visibly LEAPS UP on takeoff and PLUNGES DOWN on landing!
        if (!camInitialized || dtSec > 0.4f) {
            camWorldY = pose.height
            airZoom = 0f
            camInitialized = true
        } else {
            // Slower vertical follow in air -> huge dramatic sense of height, hangtime & gravity!
            val followRate = if (pose.grounded) 7.5f else 3.2f
            val alpha = 1f - exp(-followRate * dtSec.coerceAtLeast(0.004f))
            camWorldY += (pose.height - camWorldY) * alpha
            camWorldY = camWorldY.coerceIn(pose.height - 3.6f, pose.height + 3.2f)

            val targetZoom = if (pose.grounded) 0f else -0.18f
            airZoom += (targetZoom - airZoom) * (1f - exp(-5.0f * dtSec.coerceAtLeast(0.004f)))
        }

        val lastLand = excerpt.landings.lastOrNull { it <= frame }
        val sinceLand = if (lastLand == null) 5f else (frame - lastLand).toFloat() / excerpt.sampleRate
        // Crisp 150ms landing weight punch on camera so every Beat-1 touchdown feels visceral!
        val landPunch = if (sinceLand < 0.18f) sin((sinceLand / 0.18f) * PI.toFloat()) * 0.048f else 0f

        val lagFrames = (excerpt.sampleRate * 0.16f).toInt()
        val followYaw = excerpt.poseAt(frame - lagFrames).velHeading
        val camY = -0.46f - landPunch

        cameraYaw.transform.setEulerAngles(EulerAngles(0f, followYaw * DEG, 0f))
        chasePitch.transform.setPosition(Vector3(0f, camY, CHASE_CAM_Z + airZoom))
        worldSpace.transform.setPosition(Vector3(-pose.x * SCALE, -camWorldY * SCALE, -pose.z * SCALE))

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

        // Exact 1-to-1 rigid-body position & quaternion inside worldSpace
        car.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
        car.transform.setQuaternion(pose.quat)
        contactShadow.transform.setScaleVector(Vector3(if (pose.grounded) 1f else 0.0001f))

        // True MuJoCo 4-wheel suspension travel (40 cm travel: visible droop in air & squash on landing!)
        spinAngleDeg = (spinAngleDeg - dtSec * 60f / 0.35f * DEG) % 360f
        val suspArr = floatArrayOf(pose.s0, pose.s1, pose.s2, pose.s3)
        for (i in 0..3) {
            wheels[i].transform.setPosition(
                Vector3(WHEEL_SLOTS[i][0], WHEEL_BASE_Y + suspArr[i], WHEEL_SLOTS[i][1])
            )
            wheelSpinners[i].transform.setEulerAngles(EulerAngles(spinAngleDeg, 0f, 0f))
        }

        // Beat Saber / Pistol Whip reactive neon & sweeping concert laser show driven by calibrated Marks!
        val bIdx = excerpt.beats.binarySearch(frame).let { if (it >= 0) it else (-it - 2).coerceAtLeast(0) }
        val beatElapsed = if (excerpt.beats.isNotEmpty()) {
            ((frame - excerpt.beats[bIdx]).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 1f
        val beatPulse = exp(-beatElapsed * 9.0f)

        val lastMark = excerpt.latestMark(frame)
        val sinceMark = if (lastMark != null) {
            ((frame - lastMark.sample).coerceAtLeast(0)).toFloat() / excerpt.sampleRate
        } else 5f
        val markBoost = when (lastMark?.tier ?: 1) {
            3 -> 1.65f
            2 -> 1.30f
            else -> 0.95f
        }
        val markPulse = if (sinceMark < 0.42f) (exp(-sinceMark * 7.5f) * markBoost).coerceAtMost(1.4f) else 0f
        val combinedPulse = max(beatPulse, markPulse.coerceAtMost(1f))

        if (abs(combinedPulse - lastNeonPulse) > 0.05f) {
            lastNeonPulse = combinedPulse
            neonCyan.setBaseColor(Color4(0.10f + 0.38f * combinedPulse, 0.78f + 0.22f * combinedPulse, 1.0f, 1f))
            neonGold.setBaseColor(Color4(1.0f, 0.72f + 0.28f * combinedPulse, 0.14f + 0.44f * combinedPulse, 1f))
            neonCoral.setBaseColor(Color4(1.0f, 0.16f + 0.42f * combinedPulse, 0.48f + 0.34f * combinedPulse, 1f))
            neonMagenta.setBaseColor(
                Color4(
                    0.98f,
                    (0.18f + 0.62f * markPulse.coerceAtMost(1f)).coerceAtMost(1f),
                    (0.58f + 0.38f * combinedPulse).coerceAtMost(1f),
                    1f,
                )
            )
            laserCyan.setBaseColor(Color4(0.12f + 0.55f * markPulse.coerceAtMost(1f), 0.84f + 0.16f * combinedPulse, 1.0f, 1f))
            laserMagenta.setBaseColor(Color4(1.0f, 0.18f + 0.55f * markPulse.coerceAtMost(1f), 0.64f + 0.30f * combinedPulse, 1f))
        }

        // Animate 6 Beat Saber sweeping sky-lasers symmetrically on every beat & Mark!
        val tSec = frame.toFloat() / excerpt.sampleRate
        for (i in laserBeams.indices) {
            val side = if (i % 2 == 0) -1f else 1f
            val tier = i / 2
            val sweep = sin(tSec * (1.25f + tier * 0.45f) + tier * 1.1f) * 20f
            val baseTilt = side * (22f + tier * 9f)
            val rollDeg = baseTilt + side * sweep
            laserBeams[i].transform.setEulerAngles(EulerAngles(14f - tier * 4f, 0f, rollDeg))
            val widthScale = 0.75f + 1.85f * markPulse
            laserBeams[i].transform.setScaleVector(Vector3(widthScale, 1.0f + 0.35f * markPulse, widthScale))
        }

        val flameScale = if (pose.grounded) 0.85f + 0.75f * combinedPulse else 0.55f + 0.65f * markPulse
        for (t in thrusters) {
            t.transform.setScaleVector(Vector3(1f, 1f, flameScale))
        }

        // Beat Saber diamond shockwave around car on every calibrated Mark!
        if (lastMark != null && sinceMark < 0.26f) {
            if (litMark != lastMark.sample) {
                markRing.transform.setPosition(Vector3(pose.x, pose.height, pose.z))
                markRing.transform.setEulerAngles(EulerAngles(0f, -pose.velHeading * DEG, 0f))
                litMark = lastMark.sample
            }
            val expandM = (0.75f + sinceMark * 8.2f) * markBoost
            markRing.transform.setScaleVector(Vector3(expandM, 1f, expandM))
        } else if (litMark >= 0) {
            markRing.transform.setScaleVector(Vector3(0.0001f))
            litMark = -1
        }

        // Landing shockwave flash on Catch Deck
        if (lastLand != null && sinceLand < 0.20f) {
            if (litLanding != lastLand) {
                val lp = excerpt.poseAt(lastLand)
                landingRing.transform.setPosition(Vector3(lp.x, lp.height, lp.z))
                landingRing.transform.setEulerAngles(EulerAngles(0f, -lp.velHeading * DEG, 0f))
                litLanding = lastLand
            }
            val expand = 0.95f + sinceLand * 5.2f
            landingRing.transform.setScaleVector(Vector3(expand, 1f, expand))
        } else if (litLanding >= 0) {
            landingRing.transform.setScaleVector(Vector3(0.0001f))
            litLanding = -1
        }

        // Aerial corner-strike impact burst
        val lastHit = excerpt.stuntImpacts.lastOrNull { it <= frame }
        val sinceHit = if (lastHit == null) 5f else (frame - lastHit).toFloat() / excerpt.sampleRate
        if (lastHit != null && sinceHit < 0.24f) {
            if (litImpact != lastHit) {
                val hp = excerpt.poseAt(lastHit)
                strikeBurst.transform.setPosition(Vector3(hp.x, hp.height + 0.45f, hp.z))
                litImpact = lastHit
            }
            val s = (2.1f - sinceHit * 7.2f).coerceAtLeast(0.05f)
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
