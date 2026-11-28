"""Executed *inside* Blender (``blender -b file --python blender_gpu.py``).

Enables GPU rendering for Cycles (OptiX on RTX, CUDA fallback). Safe to run
on machines without a GPU: it silently keeps CPU rendering.
"""
try:
    import bpy  # type: ignore

    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            devices = [d for d in prefs.devices if d.type == backend]
            if devices:
                for d in prefs.devices:
                    d.use = d.type == backend
                for scene in bpy.data.scenes:
                    scene.cycles.device = "GPU"
                print(f"[JARVIS] Cycles GPU backend: {backend} ({len(devices)} device(s))")
                break
        except Exception as exc:  # noqa: BLE001
            print(f"[JARVIS] {backend} unavailable: {exc}")
except Exception as exc:  # noqa: BLE001
    print(f"[JARVIS] GPU setup skipped: {exc}")
