plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "com.guppi.app"
    compileSdk {
        version = release(37)
    }
    defaultConfig {
        applicationId = "com.guppi.app"
        minSdk = 34
        targetSdk = 36
        versionCode = 1
        versionName = "0.1"
        ndk {
            // The phone plus the emulator.
            abiFilters += setOf("arm64-v8a", "x86_64")
        }
    }
}

// The backend is this repository's own code, copied in at build time: one codebase for desktop and phone.
val pythonSource = layout.buildDirectory.dir("guppi-python")
val copyGuppi by tasks.registering(Sync::class) {
    val repo = rootProject.projectDir.parentFile
    doFirst {
        check(repo.resolve("guppi/web/vue_dist/index.html").isFile) {
            "guppi/web/vue_dist is missing — build the web UI first: cd webui && npm run build"
        }
    }
    from(repo.resolve("guppi")) {
        into("guppi")
        exclude("**/__pycache__/**")
    }
    from(repo.resolve("alembic")) {
        into("alembic")
        exclude("**/__pycache__/**")
    }
    from(file("src/main/python"))
    into(pythonSource)
}
tasks.named("preBuild") { dependsOn(copyGuppi) }
// Chaquopy's merge tasks read the copy; Gradle wants that said, not inferred from the order.
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach {
    dependsOn(copyGuppi)
}

chaquopy {
    defaultConfig {
        version = "3.14"
        buildPython("/usr/bin/python3.14")
        pip {
            // Chaquopy's index has cryptography only for cp38/39 and no pydantic-core, PyPI has no Android wheels
            // for either; Flet's index has them for cp312–cp314 (user's yes, 2026-12-03, E168).
            options("--extra-index-url", "https://pypi.flet.dev")
            // pyproject.toml's runtime dependencies.
            install("SQLAlchemy>=2.0")
            install("alembic>=1.13")
            install("pydantic>=2.7")
            install("platformdirs>=4.0")
            install("cryptography>=42")
            install("fastapi>=0.115")
            install("uvicorn>=0.30")
            install("python-multipart>=0.0.9")
            install("requests>=2.31")
            install("ddgs>=9.0")
            install("holidays>=0.60")
            // Calendar subscription (services/ics_sync.py); pure Python. Missing, the phone said "No module named
            // icalendar" (#1634, 2026-12-04).
            install("icalendar>=7.0")
            install("recurring-ical-events>=3.0")
            // Files in the chat (services/documents.py): markitdown needs magika → onnxruntime, which has no Android
            // build; its converters run directly (the user, 2026-12-04).
            install("pdfminer.six")
            install("mammoth")
            install("openpyxl")
            install("python-pptx")
            install("beautifulsoup4")
            install("markdownify")
            // The vector index of the entries made since the cloud embedder began (task 1636); Flet's index has
            // the wheels for cp314.
            install("numpy")
        }
        // Served and migrated from real files: the Vue build and alembic's script folder.
        extractPackages("guppi", "alembic")
    }
    sourceSets {
        getByName("main") {
            setSrcDirs(listOf(pythonSource))
        }
    }
}
