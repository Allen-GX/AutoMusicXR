package com.allenxr.automusicxr.content

import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.resource.*
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Vector3
import kotlin.math.*

private const val SCALE = .17f
private const val DEG = 57.29578f
private const val CAR_Z = -1.36f

internal class RaceScene {
    private val world=group("Skyline").apply { components.set(PortalWorldComponent()) }
    private val chasePitch=group("Elevated chase view")
    private val camera=group("Chase heading")
    private val scenery=group("Road and buildings")
    private val sky=group("Daylight")
    private val bodyYaw=group("Body heading")
    private val bodyPitch=group("Body pitch")
    private val car=group("Coupe")
    private val landingLights = group("Catcher edge lights")
    private var litLanding = -1
    private val contactShadow = group("Contact shadow")
    private val chassis=group("Suspended body")
    private val wheels=mutableListOf<Entity>()
    private val tiles=mutableListOf<Entity>()
    private var tileX=Int.MIN_VALUE
    private var tileZ=Int.MIN_VALUE
    private val carbon=pbr(0x263145,.28f,.42f)
    private val alloy=pbr(0xc7d7dd,.68f,.26f)
    private val vermilion=pbr(0xff4829,.38f,.24f)
    private val glass=pbr(0x22526c,.48f,.13f)
    private val lamp=flat(0xff2026)
    val roots: List<Entity>

    init {
        val portal=group("Sky circuit").apply {
            components.set(ModelComponent(MeshResource.createPlane(1.94f,1.44f,.018f),PortalMaterial()))
            components.set(PortalComponent(world,true,false,true,false))
        }
        world.addChild(chasePitch)
        chasePitch.addChild(camera)
        chasePitch.transform.setEulerAngles(EulerAngles(18f,0f,0f))
        camera.addChild(scenery)
        camera.addChild(sky)
        chasePitch.addChild(bodyYaw)
        bodyYaw.addChild(bodyPitch)
        bodyPitch.addChild(car)
        val skyPaint=flat(0xffffff).apply {
            setBaseColorTexture(TextureResource.load("preview/daylight.jpg",LoadType.FROM_ASSETS))
        }
        sky.addChild(model("panorama",skyPaint))
        scenery.transform.setScaleVector(Vector3(SCALE))
        val pavement=flat(0xffffff).apply {
            setBaseColorTexture(TextureResource.load("preview/asphalt.jpg",LoadType.FROM_ASSETS))
        }
        scenery.addChild(model("deck",pavement))
        val roadColors=mapOf("catchDeck" to 0x548095,"boostDeck" to 0x188c86,"towerGlass" to 0x77acbf,"towerDark" to 0x427389,
            "towerCap" to 0xe9e2cf,"copper" to 0xea8959,"mullion" to 0xb2cad2,"under" to 0x193448,"cream" to 0xffebaa,
            "coral" to 0xf05832,"mark" to 0xfff7df)
        val facades=mapOf("glass" to "azure","pearl" to "limestone","slate" to "indigo",
            "shade" to "indigo","towerGlass" to "azure","towerDark" to "indigo")
        fun surface(part:String,tint:Int):Material {
            val facade=facades[part] ?: return flat(tint)
            return flat(if(part=="shade" || part=="towerDark") 0xabc1ce else 0xffffff).apply {
                setBaseColorTexture(TextureResource.load("preview/$facade.jpg",LoadType.FROM_ASSETS))
            }
        }
        for ((part,color) in roadColors) scenery.addChild(model(part,surface(part,color)))
        val lightStrip = MeshResource.createBox(Vector3(.64f,.035f,.18f),.01f)
        val lightPaint = flat(0xffdb77)
        for (side in listOf(-1f,1f)) {
            landingLights.addChild(ModelEntity(lightStrip,lightPaint).apply {
                transform.setPosition(Vector3(side*1.96f,.065f,-1.6f))
            })
        }
        landingLights.transform.setScaleVector(Vector3(.0001f))
        scenery.addChild(landingLights)
        val cityColors=mapOf("glass" to 0x8dbac9,"pearl" to 0xe8d8bf,"slate" to 0x7195af,
            "shade" to 0x617d91,"band" to 0xabc5ce,"roof" to 0xe3d8c1,
            "ground" to 0x87a999,"street" to 0x737e81)
        val buildings=cityColors.map { (name,color) -> mesh(name) to surface(name,color) }
        repeat(9) {
            val tile=group("City district")
            for ((geometry,material) in buildings) tile.addChild(ModelEntity(geometry,material))
            scenery.addChild(tile)
            tiles.add(tile)
        }
        val sun=group("Afternoon sun")
        sun.components.set(DirectionalLightComponent(Color4(1f,.92f,.78f,1f),1550f,true))
        sun.transform.setEulerAngles(EulerAngles(-52f,-38f,0f))
        world.addChild(sun)
        val rim=group("Sky fill")
        rim.components.set(DirectionalLightComponent(Color4(.68f,.85f,1f,1f),530f,false))
        rim.transform.setEulerAngles(EulerAngles(-24f,146f,0f))
        world.addChild(rim)
        buildCar()
        roots=listOf(world,portal)
    }

    private fun buildCar() {
        car.transform.setScaleVector(Vector3(SCALE))
        car.addChild(contactShadow)
        val footprint = MeshResource.createCylinder(1f,.006f)
        fun shadowLayer(width:Float,length:Float,offset:Float,tint:Int) {
            contactShadow.addChild(ModelEntity(footprint,flat(tint)).apply {
                transform.setScaleVector(Vector3(width,1f,length))
                transform.setPosition(Vector3(offset,.014f + (1.08f-width)*.02f,.08f))
            })
        }
        shadowLayer(1.08f,2.03f,.12f,0x37424f)
        shadowLayer(.85f,1.74f,0f,0x232e38)
        car.addChild(chassis)
        chassis.addChild(model("coachwork",vermilion))
        chassis.addChild(model("canopy",glass))
        fun detail(w:Float,h:Float,d:Float,x:Float,y:Float,z:Float,m:Material) {
            chassis.addChild(ModelEntity(MeshResource.createBox(Vector3(w,h,d),.025f),m).apply {
                transform.setPosition(Vector3(x,y,z))
            })
        }
        detail(1.85f,.29f,.13f,0f,.45f,1.84f,carbon)
        detail(.4f,.11f,.04f,0f,.44f,1.92f,alloy)
        for (side in listOf(-1f,1f)) {
            for (i in 0..2) {
                detail(.12f,.065f,.09f,side*(.48f+.15f*i),.54f+.019f*i,1.927f,lamp)
            }
            detail(.18f,.085f,.14f,side*.61f,.29f,1.88f,alloy)
            detail(.125f,.052f,.025f,side*.61f,.29f,1.96f,carbon)
            detail(.18f,.10f,.24f,side*1.04f,.69f,-.53f,vermilion)
        }
        detail(2.08f,.08f,.39f,0f,.97f,1.57f,carbon)
        for (x in listOf(-.69f,.69f)) {
            detail(.08f,.29f,.17f,x,.81f,1.55f,alloy)
            detail(.08f,.13f,.45f,x*1.46f,.97f,1.57f,vermilion)
            detail(.12f,.10f,2.44f,x*1.36f,.21f,-.05f,carbon)
        }
        for (i in -3..3) detail(.043f,.16f,.38f,i*.21f,.25f,1.78f,carbon)
        for (i in 0..4) detail(.95f,.045f,.064f,0f,.76f,1.0f+i*.10f,carbon)
        val tire=MeshResource.createCylinder(.36f,.27f)
        val rim=MeshResource.createCylinder(.245f,.28f)
        for (z in listOf(-1.14f,1.19f)) for (x in listOf(-.94f,.94f)) {
            val wheel=group("Wheel")
            car.addChild(wheel)
            wheels.add(wheel)
            wheel.transform.setPosition(Vector3(x,.36f,z))
            wheel.addChild(ModelEntity(tire,carbon).apply { transform.setEulerAngles(EulerAngles(0f,0f,90f)) })
            wheel.addChild(ModelEntity(rim,alloy).apply { transform.setEulerAngles(EulerAngles(0f,0f,90f)) })
        }
    }

    fun draw(pose:Pose, frame:Int, excerpt:Excerpt) {
        val follow=excerpt.poseAt(frame-(excerpt.sampleRate*.36f).toInt()).heading
        val pastHeight=excerpt.poseAt(frame-excerpt.sampleRate/4).height
        val camY=-.82f+.085f*(pose.height-pastHeight).coerceIn(-1.4f,1.4f)
        camera.transform.setEulerAngles(EulerAngles(0f,follow*DEG,0f))
        chasePitch.transform.setPosition(Vector3(0f,camY,CAR_Z))
        scenery.transform.setPosition(Vector3(-pose.x*SCALE,-pose.height*SCALE,-pose.z*SCALE))
        val tx=floor(pose.x/215f).toInt()
        val tz=floor(pose.z/215f).toInt()
        if(tx!=tileX || tz!=tileZ) {
            tileX=tx
            tileZ=tz
            var i=0
            for (dz in -1..1) for (dx in -1..1) {
                tiles[i++].transform.setPosition(Vector3((tx+dx)*215f,-85f,(tz+dz)*215f))
            }
        }
        car.transform.setPosition(Vector3(0f,0f,0f))
        bodyYaw.transform.setEulerAngles(EulerAngles(0f,(follow-pose.bodyHeading)*DEG,0f))
        bodyPitch.transform.setEulerAngles(EulerAngles(pose.pitch*DEG,0f,0f))
        car.transform.setEulerAngles(EulerAngles(0f,0f,pose.bank*DEG))
        // Roll only the sprung body outwards as the tires load into a planar bend.
        val ahead = excerpt.poseAt(frame + excerpt.sampleRate/15).heading
        val behind = excerpt.poseAt(frame - excerpt.sampleRate/15).heading
        val loadRoll = ((ahead-behind)*.95f*DEG).coerceIn(-4.2f,4.2f)
        chassis.transform.setEulerAngles(EulerAngles(0f,0f,loadRoll))
        val lastLanding=excerpt.landings.lastOrNull { it<=frame }
        val since=if(lastLanding==null) 5f else (frame-lastLanding).toFloat()/excerpt.sampleRate
        if (lastLanding != null && since < .13f) {
            if (litLanding != lastLanding) {
                val landing = excerpt.poseAt(lastLanding)
                landingLights.transform.setPosition(Vector3(landing.x,landing.height,landing.z))
                landingLights.transform.setEulerAngles(EulerAngles(landing.pitch*DEG,-landing.heading*DEG,0f))
                litLanding = lastLanding
            }
            landingLights.transform.setScaleVector(Vector3(.86f+since,1f,1f))
        } else if (litLanding >= 0) {
            landingLights.transform.setScaleVector(Vector3(.0001f))
            litLanding = -1
        }
        val pulse=since*45f
        chassis.transform.setPosition(Vector3(0f,-.025f*pulse*exp(1f-pulse),0f))
        // Correct the four tire heights for the road pitch and camber at each axle.
        val airborne=excerpt.takeoffs.count {it<=frame}>excerpt.landings.count {it<=frame}
        contactShadow.transform.setScaleVector(Vector3(if (airborne) .0001f else 1f))
        for ((index,wheel) in wheels.withIndex()) {
            val z=if(index<2) -1.14f else 1.19f
            val x=if(index%2==0) -.94f else .94f
            val axle=excerpt.poseAt(frame-(z/51f*excerpt.sampleRate).toInt())
            val residual=axle.height-pose.height+z*sin(pose.pitch)+x*(sin(axle.bank)-sin(pose.bank))
            val travel=if(airborne) 0f else (residual*cos(pose.bank)).coerceIn(-.07f,.07f)
            wheel.transform.setPosition(Vector3(x,.36f+travel,z))
        }
    }
}

private val Entity.transform:TransformComponent get()=checkNotNull(components[TransformComponent::class.java])
private fun group(name:String)=Entity().apply { setName(name); components.set(TransformComponent()) }
private fun mesh(name:String)=MeshResource.load("preview/$name.obj")
private fun model(name:String,material:Material)=ModelEntity(mesh(name),material)
private fun color(rgb:Int)=Color4(((rgb shr 16) and 255)/255f,((rgb shr 8) and 255)/255f,(rgb and 255)/255f,1f)
private fun flat(rgb:Int)=UnlitMaterial.create().apply { setBaseColor(color(rgb)) }
private fun pbr(rgb:Int,metal:Float,rough:Float)=PhysicallyBasedMaterial.create().apply {
    setBaseColor(color(rgb)); setMetallic(metal); setRoughness(rough)
}
