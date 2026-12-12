# Android device testing (Phase 8). Not yet verified on a device.

Desktop measurements do not represent phone performance. This module measures what the companion education app actually does on the phone, through the app's own inference pipeline (Flutter + llamadart).

## What the platform does (read-only)

- Runs only the `adb` you configure, with fixed argument lists:
  `adb devices -l`, `adb -s <serial> shell getprop …`, `cat /proc/meminfo`, `dumpsys meminfo <package>`, `logcat -d -s NexoraBench:V`, and `exec-out cat <result.json>`.
- Never installs APKs, pushes executables or changes device settings.
- Result files are read only from app-scoped storage: `/sdcard/Android/data/<package>/files/**.json` (no `..`).

## Workflow

1. Enable *Developer options → USB debugging* on the phone, connect by USB, accept the prompt.
2. Install Android platform-tools on Windows and set the `adb.exe` path in Settings.
3. In the companion app (not part of this project), add a **benchmark mode** that loads a model, runs a fixed prompt set, logs with tag `NexoraBench` and writes:

> The `NexoraBench` logcat tag is an external contract with the currently shipped companion app. It is intentionally retained until that app is renamed and field devices are updated.

```json
{
  "model_name": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
  "runtime": "llamadart x.y.z",
  "app_version": "1.4.0",
  "load_time_ms": 5400,
  "first_token_ms": 820,
  "tokens_per_s": 7.9,
  "peak_memory_mb": 1650,
  "prompt_tokens": 210,
  "generated_tokens": 256,
  "runs": 5,
  "failures": 0
}
```

to `/sdcard/Android/data/<package>/files/bench/result.json`.

4. Device Testing → select the device → enter that path (and the package to read memory) → *Record test*.
   If the app only shows numbers on screen, type them into the manual fields instead.

Any metric not provided is stored as **unavailable**, never estimated. `app_pss_after_test_mb` is memory measured *after* the run, not a peak.

## Status

The ADB commands and parsing are unit-tested, but have not run against a real device, and the companion app benchmark mode does not exist yet. Do not treat device numbers as validated until both are confirmed.
