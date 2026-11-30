plugins {
    kotlin("jvm")
    application
}

dependencies {
    implementation("com.github.stephengold:jolt-jni-Windows64:4.3.0")
    runtimeOnly("com.github.stephengold:jolt-jni-Windows64:4.3.0:ReleaseSp")
    implementation("org.json:json:20240303")
}

application {
    mainClass.set("com.allenxr.joltbuilder.JoltTrackBuilderKt")
}

kotlin {
    jvmToolchain(21)
}
