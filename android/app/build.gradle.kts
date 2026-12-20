plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.mumu.video"
    // libVLC 3.7.x 的 AAR 元数据要求 compileSdk 36;targetSdk 仍留 34,
    // 免得在安卓 9~13 那批掌机上被新运行时行为(前台服务/精确闹钟)绊住。
    compileSdk = 36

    defaultConfig {
        applicationId = "com.mumu.video"
        minSdk = 24
        targetSdk = 34
        versionCode = 32
        // 与 core/Cfg.kt 的 VERSION 同源;三端统一,不带后缀
        versionName = "0.3.2"
        // 掌机基本都是 arm64。libVLC 每个 ABI 约 45MB,默认只带 arm64;
        // 真要覆盖 32 位老机器(或拿模拟器验 UI)再把对应项加进来。
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
            // 调试包多带一个 x86_64,方便在模拟器上验 UI
            ndk {
                abiFilters.clear()
                abiFilters += listOf("arm64-v8a", "x86_64")
            }
        }
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"),
                          "proguard-rules.pro")
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }

    buildFeatures {
        compose = true
    }

    lint {
        // 不在 assemble 里跑 lintVital:Windows 下它的缓存 jar 会被上一个守护
        // 进程占住,报 FileSystemException 把整个出包带挂,性价比太低。
        // 要查问题单独跑 :app:lintDebug。
        checkReleaseBuilds = false
        abortOnError = false
    }

    packaging {
        resources.excludes += setOf("META-INF/*.version", "META-INF/*.kotlin_module")
        jniLibs.useLegacyPackaging = false
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)

    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.runtime:runtime")
    implementation("androidx.compose.material:material-icons-core")

    // 播放内核:libmpv 在安卓上要么自编译要么用第三方 AAR,这里走官方维护的 libVLC
    implementation("org.videolan.android:libvlc-all:3.7.8")
}
