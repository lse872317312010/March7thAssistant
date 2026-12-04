# Android desktop feature parity (fork)

Baseline: upstream main `fda4be3dafb7a07b5643e89bb1db490bdde8870b`, following v2026.12.2.
Goal: continuously integrate desktop features into Android; use existing Chaquopy, virtual display, OCR, and Python policies. Do not fork the policy algorithms.

## Current scope and evidence

| Priority | Feature | Current state | Release gate |
| --- | --- | --- | --- |
| P0 | Currency Wars S2 policy and equipment | Shared APK packaging + packaged import tests | APK build and Android import pass |
| P0 | Activity journal discovery | Read-only touch OCR probe + unit tests | Real 1280x720 journal frames confirm markers and titles |
| P1 | Currency Wars S2 automation | PC-only guard retained | Touch entry/back/interact, mobile UI evidence, full observed match and weekly reward confirmation |
| P1 | Event sign-in / bonus drops | Not exposed to users | Verify selected event and reward receipt; cap retries; bonus drops reuse touch power runner |
| P1 | Kitchen special event | Not ported | Mobile UI and interaction adapter, complete story and one business round |
| P2 | Memory of Chaos / Pure Fiction / Apocalyptic Shadow | Not ported | Shared challenge policy, touch navigation and battle settlement |

## Currency Wars port strategy

- Keep currency_wars_strategy.py and currency_wars_equipment.py single-source.
- The current UI Frame normalizes image and OCR positions to 1920x1080; that is not proof the mobile layouts match.
- Retain the PC-only start guard until mobile screen templates, return/interact semantics and no-hover behavior are validated.
- Reuse the upstream test_currency_wars_s2.py tests; add mobile frame fixtures for home, modes, rank, shop, board, combat, result, weekly rewards and interruption.
- Verify a full match and reward receipt without PC before exposing the task in TaskId/TASK_TARGETS; config and progress keys must match across Kotlin/Python.

## Activities port strategy

- First obtain journal screenshots on a real mobile session. The new probe requires both journal markers and exact known titles; it sends no input.
- Implement verified screen graph navigation, event selection and receipt confirmation before enabling sign-in.
- Reuse existing tasks/touch/power.py rather than the desktop Power runner for bonus-drop events.
- Kitchen requires separate touch movement and cooking controls; no assumption that PC keyboard shortcuts work.

## Acceptance and verification

Run `uv run pytest tests/test_tasks/test_touch_activity.py tests/test_tasks/test_android_package.py`; run the existing currency S2 suite for regressions.
Build the existing Android Gradle pipeline, then test on Android with Shizuku and native Star Rail. Do not mark a feature supported based only on imports, synthetic frames or a successful build.

Current PR intentionally does not expose unfinished tasks in the Android UI or change the desktop feature set. Actual gameplay requires mobile observations, screenshots, and device tests.

## Increment 2: observed actions and sign-in

- Package the full S2 engine and weekly reward module for isolated imports. This does not package or validate the PC-only template set for mobile.
- Introduce task-level semantic back/interact/experience actions. PC behavior remains unchanged; touch uses a unique observed label, rejects unsafe page contexts, never parks a pointer and purchases experience one operation per receipt. World interaction and unknown recovery still fail closed. The public PC-only start guard remains.
- Add an experimental sign-in flow for an already-open journal: stable selection, stable claim target, one dispatch, receipt confirmation. The side/detail split and receipt markers are provisional and require device screenshots. Do not register this flow as a production task until verified.
- Add focused unit tests, shared-controller regression cases and isolated APK imports. CI and real-device execution remain separate release gates.
