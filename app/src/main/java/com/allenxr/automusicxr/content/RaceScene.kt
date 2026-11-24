package com.allenxr.automusicxr.content

import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.ModelComponent
import com.pico.spatial.core.ecs.ModelEntity
import com.pico.spatial.core.ecs.PortalComponent
import com.pico.spatial.core.ecs.PortalWorldComponent
import com.pico.spatial.core.ecs.TransformComponent
import com.pico.spatial.core.ecs.resource.MeshResource
import com.pico.spatial.core.ecs.resource.PortalMaterial
import com.pico.spatial.core.ecs.resource.UnlitMaterial
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Vector3
import kotlin.math.exp

private const val SCALE = 0.19f
private const val CAR_Z = -1.24f
private const val GROUND_Y = -0.48f
private const val RAD_TO_DEG = 57.29578f
private const val APERTURE_Z = -0.04f

internal class RaceScene {
    private val blue = paint(0.07f, 0.83f, 0.99f)
    private val violet = paint(0.50f, 0.32f, 0.98f)
    private val ink = paint(0.035f, 0.047f, 0.09f)
    private val cockpit = paint(0.10f, 0.20f, 0.36f)
    private val silver = paint(0.86f, 0.94f, 0.99f)
    private val red = paint(1f, 0.18f, 0.31f)
    private val landingGlow = paint(0.05f, 0.15f, 0.22f)
    private val raceWorld = group("RaceWorld").apply { components.set(PortalWorldComponent()) }
    private val course = group("Course").apply {
        transform.setScaleVector(Vector3(SCALE))
    }
    private val car = group("Race car")
    private val chassis = group("Chassis")
    private val lights = group("Roadside lights").apply {
        transform.setScaleVector(Vector3(SCALE))
    }

    val roots: List<Entity>

    init {
        val aperture = group("Portal").apply {
            transform.setPosition(Vector3(0f, 0f, APERTURE_Z))
            components.set(ModelComponent(MeshResource.createPlane(1.94f, 1.44f, 0.018f), PortalMaterial()))
            components.set(PortalComponent(raceWorld, true, false, true, false))
        }
        val frame = group("Portal frame").apply {
            addChild(box(Vector3(1.99f, 0.025f, 0.02f), blue, Vector3(0f, 0.733f, APERTURE_Z)))
            addChild(box(Vector3(1.99f, 0.025f, 0.02f), violet, Vector3(0f, -0.733f, APERTURE_Z)))
            for (x in listOf(-0.985f, 0.985f)) {
                addChild(box(Vector3(0.024f, 1.45f, 0.02f), cockpit, Vector3(x, 0f, APERTURE_Z)))
            }
        }

        val asphalt = paint(0.23f, 0.28f, 0.40f)
        course.addChild(ModelEntity(MeshResource.load("preview/road.obj"), asphalt))
        course.addChild(ModelEntity(MeshResource.load("preview/road-left.obj"), blue))
        course.addChild(ModelEntity(MeshResource.load("preview/road-right.obj"), violet))
        raceWorld.addChild(course)
        raceWorld.addChild(lights)
        raceWorld.addChild(car)
        val horizon = paint(0.035f, 0.065f, 0.15f)
        raceWorld.addChild(box(Vector3(82f, 51f, 0.10f), horizon, Vector3(0f, 0f, -23f)))
        addRoadsideLights()
        addCar()
        roots = listOf(raceWorld, aperture, frame)
    }

    private fun addCar() {
        car.transform.setScaleVector(Vector3(SCALE))
        car.addChild(chassis)
        chassis.addChild(box(Vector3(1.16f, 0.28f, 2.15f), silver, Vector3(0f, 0.37f, 0f)))
        chassis.addChild(box(Vector3(0.72f, 0.22f, 1.02f), cockpit, Vector3(0f, 0.60f, -0.12f)))
        chassis.addChild(box(Vector3(1.33f, 0.075f, 0.32f), silver, Vector3(0f, 0.66f, 0.78f)))
        val tire = MeshResource.createCylinder(0.23f, 0.19f)
        for (x in listOf(-0.67f, 0.67f)) {
            for (z in listOf(-0.72f, 0.72f)) {
                car.addChild(ModelEntity(tire, ink).apply {
                    transform.setPosition(Vector3(x, 0.23f, z))
                    transform.setEulerAngles(EulerAngles(0f, 0f, 90f))
                })
            }
            chassis.addChild(box(Vector3(0.27f, 0.085f, 0.07f), red,
                Vector3(x * 0.69f, 0.39f, 1.08f)))
        }
    }

    private fun addRoadsideLights() {
        val mast = MeshResource.createBox(Vector3(0.12f, 2.6f, 0.12f))
        val sideBar = MeshResource.createBox(Vector3(0.90f, 0.08f, 0.12f))
        for (i in 0..49) {
            val z = -9f * i
            for ((index, x) in listOf(-3.6f, 3.6f).withIndex()) {
                lights.addChild(ModelEntity(mast, if ((i + index) % 3 == 0) violet else blue).apply {
                    transform.setPosition(Vector3(x, -0.5f, z))
                    transform.setEulerAngles(EulerAngles(0f, 0f, if (x < 0) -16f else 16f))
                })
                if (i % 3 == 1) {
                    lights.addChild(ModelEntity(sideBar, landingGlow).apply {
                        transform.setPosition(Vector3(x * 0.89f, 1.18f, z))
                        transform.setEulerAngles(EulerAngles(0f, 0f, if (x < 0) 26f else -26f))
                    })
                }
            }
        }
    }

    fun draw(pose: Pose, frame: Int, excerpt: Excerpt) {
        val lift = pose.height * SCALE
        val baseline = GROUND_Y - lift * 0.23f
        course.transform.setPosition(Vector3(0f, baseline, CAR_Z + pose.distance * SCALE))
        lights.transform.setPosition(Vector3(0f, baseline, CAR_Z + pose.distance * SCALE))
        val landing = excerpt.landings.lastOrNull { it <= frame }
        val elapsed = landing?.let { (frame - it).toFloat() / excerpt.sampleRate } ?: 5f
        val impulse = elapsed * 34f
        val compression = 0.075f * impulse * exp(1f - impulse)
        val glow = exp(-elapsed * 9f)
        landingGlow.setBaseColor(Color4(0.05f + 0.17f * glow, 0.15f + 0.76f * glow,
            0.22f + 0.74f * glow, 1f))
        chassis.transform.setPosition(Vector3(0f, -compression, 0f))
        car.transform.setPosition(Vector3(0f, baseline + lift, CAR_Z))
        car.transform.setEulerAngles(EulerAngles(pose.pitch * RAD_TO_DEG, 0f, pose.bank * RAD_TO_DEG))
    }
}

private val Entity.transform: TransformComponent
    get() = checkNotNull(components[TransformComponent::class.java])

private fun group(name: String): Entity = Entity().apply {
    setName(name)
    components.set(TransformComponent())
}

private fun paint(r: Float, g: Float, b: Float): UnlitMaterial =
    UnlitMaterial.create().apply { setBaseColor(Color4(r, g, b, 1f)) }

private fun box(size: Vector3, color: UnlitMaterial, position: Vector3): ModelEntity =
    ModelEntity(MeshResource.createBox(size), color).apply { transform.setPosition(position) }
