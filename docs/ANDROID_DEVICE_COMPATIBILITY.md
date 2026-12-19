# Android Device Compatibility

Date: 2026-12-13
Status: **NOT VALIDATED ON ANDROID. No Android application project or attached device exists.**

## 1. Evidence

- `adb devices` lists no attached devices.
- The repository contains no Android/Gradle project and no APK.
- Models run through a desktop llama.cpp server (`tools/llama.cpp/llama-server.exe`); there is no
  Android inference runtime integration.
- The application is a local FastAPI server plus React web UI. It is not packaged as an Android app.

Accordingly, no Android installation, performance, memory, thermal, battery or compatibility claim is
made. Any such claim would require physical-device evidence.

## 2. What the existing engine already supports

- Fully local inference through registered GGUF files; no cloud model is required.
- Offline retrieval/fallback behavior already present in the education workspace is unchanged. No
  new network dependency was introduced by this phase.
- CSV/JSON exports can be written to app-scoped storage by an external Android app.
- The device-testing API can read result JSON from
  `/sdcard/Android/data/<package>/files/**.json` through adb, rejecting path traversal, when a device
  and platform-tools are present.

## 3. Model sizing implications for Android

| Model | File size | Practical implication |
| --- | ---: | --- |
| SmolLM2 135M Q4_K_M | ~101 MB | Already installed; smallest, most plausible on low-end devices. |
| Qwen2.5 0.5B Q4_K_M | ~469 MB | Already installed; moderate memory. |
| Qwen3 0.6B Q8_0 | ~610 MB | Larger due to 8-bit quantisation; needs more RAM than a Q4 build. |
| Qwen2.5 1.5B Q4_K_M | ~1.04 GiB | Needs roughly 1.5–2 GB free RAM at runtime; high-end devices only. |
| Gemma 3 1B IT | TBD | Official repository is gated and ships no GGUF. |
| Llama 3.2 1B Instruct | TBD | Official repository is gated and ships no GGUF. |
| SmolLM2 1.7B Instruct | TBD | Official repository ships no GGUF. |

These are file sizes, not measured Android RSS. Desktop peak RSS is recorded by experiments but must
not be presented as Android memory use.

## 4. Required work before an Android claim

1. Choose/produce an Android inference runtime (for example a maintained llama.cpp Android binding)
   and package the selected GGUF models.
2. Implement model download/import with SHA-256 verification on the device.
3. Measure cold load, TTFT, tokens/s, peak RSS, thermal throttling and battery drain on named devices.
4. Run the same frozen dataset version and test split, then export and compare results.
5. Record device model, Android version, SoC, RAM and storage in the report.

## 5. Current conclusion

Android compatibility is **pending**. The datasets, protocol and exports are device-agnostic and can
be reused, but no Android deployment has occurred and none should be claimed until physical-device
evidence exists.
