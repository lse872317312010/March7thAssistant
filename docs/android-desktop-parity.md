# Android desktop feature parity (fork)

Baseline: upstream main `fda4be3dafb7a07b5643e89bb1db490bdde8870b`, following v2026.12.2.
Goal: continuously integrate desktop features into Android; use existing Chaquopy, virtual display, OCR, and Python policies. Do not fork the policy algorithms.

## Current scope and evidence

| Priority | Feature | Current state | Release gate |
| --- | --- | --- | --- |
| P0 | Currency Wars S2 policy and equipment | Shared APK packaging + packaged import tests | APK build and Android import pass |
| P1 | Activity journal discovery | Read-only touch OCR probe + unit tests | Real 1280x720 journal frames confirm markers and titles |
| P0 | Currency Wars S2 automation | PC-only guard retained | Touch entry/back/interact, mobile UI evidence, full observed match and weekly reward confirmation |
| P1 | Event sign-in / bonus drops | Not exposed to users | Verify selected event and reward receipt; cap retries; bonus drops reuse touch power runner |
| P2 | Kitchen special event | Not ported | Mobile UI and interaction adapter, complete story and one business round |
| Later | Memory of Chaos / Pure Fiction / Apocalyptic Shadow | Not ported | Shared challenge policy, touch navigation and battle settlement |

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

## Increment 3: mobile evidence inventory

Keep actual captures outside Git until account identifiers, chat and private data have been reviewed. Use original 1280x720 frames from the native game or M7A virtual display, never resized PC captures. Start with currency entry/home/board/shop and activity journal; record game version and capture source separately. Label screenshots manually with the following paths under a private directory:

- currency/: entry, home, modes, rank, board, shop, battle, node_result, match_result, weekly, weekly_receipt, exit_prompt (12 PNGs).
- activity/: entry, journal, sign_in, sign_in_receipt, double_drop, double_drop_departure, double_drop_receipt (7 PNGs). Capture the selected event with its quota before a run, the verified destination after exiting the journal, and the exact same event with quota after settlement. Do not initiate an instance or spend resources solely to complete the inventory.
- kitchen/: entry, intro, business, settlement (4 PNGs).

Run `uv run python -m tools.inspect_touch_parity <private-capture-directory>` to check missing frames, original dimensions, PNG decoding and duplicate RGB pixel hashes. Use `--group currency`, `--group activity`, or `--group kitchen` to review one milestone without requiring other captures. The report identifies its scope; run without `--group` to detect duplicates across milestones (23 PNGs total). Exit 0 means the selected inventory is complete and requires human review, not that it is authentic or device-verified. The tool does not send input, upload images or install templates. A human-reviewed capture plus observed action/receipt is still required before enabling any task. Synthetic tests validate only the inventory tool.

## Increment 4: guarded bonus-drop planning

- Added selected-event quota parsing and a two-observation, explicit-cap planner. Only an exact labelled quota in the selected detail panel is accepted; unreadable/split/ambiguous counters never mean zero.
- Existing touch power settlement runner is reused for golden/crimson calyx and cavern. The experimental bounded path disables supplementation and inventory salvage. Ordinary touch power behavior remains the default. Ornament payment selection is unverified and remains blocked rather than assuming the game can be forced to consume natural power instead of immersifiers.
- Configured activity enable flags and instance names are reused; build-target substitution is not yet integrated. The adapter requires an already-selected journal event and is not exposed in Android task entries. Confirmed dungeon settlements are not proof of bonus-drop receipts; separate post-run event quota verification is still required.
- Synthetic unit and runner regression tests added; real-device validation, full CI and APK build remain pending.

## Increment 5: upstream alignment

Merged upstream `fa0299614e02ba03aafd49718bb6d6130d205aab` (v2026.12.4) into the parity feature branch only. The previous upstream baseline remains the historical starting point. The 17 upstream commits include Android startup and screen recognition improvements, B-server support, preview updates and privacy-aware feedback. The only overlapping file was `Android/app/build.gradle`: retain upstream configuration and privacy utilities and append the parity-specific weekly task includes. Full build and regressions are still required. Fork main and Draft PR state are unchanged. Do not automatically submit diagnostic reports on behalf of the user.

## Increment 6: bonus-drop quota receipt

The experimental double-drop adapter now requires an explicit verified return-to-event callback before running any instance. Reuse the existing bounded natural-power runner once, reopen the exact event, and read its quota twice. Confirm progress only if event and total match, both readings agree, and quota consumption equals confirmed settlement waves. Distinguish exhausted quota, capped batch, partial progress, zero progress and uncertain receipts. A mismatched or unreadable receipt never triggers a second batch in the same invocation. The actual mobile return route is still missing; do not register the adapter or treat injected synthetic callbacks as device evidence. Twenty-two isolated quota coordinator tests exercise these cases; full integration and CI remain separate gates.

## Increment 7: candidate journal navigation

Added an isolated reopen-event adapter reusing existing touch screen graph edges from calyx/cavern/guide/main to menu. Only a unique stable OCR entry label can open the journal; event selection requires a unique stable sidebar label and two successive exact detail confirmations. Unknown screens, reward overlays, missing controls and timeouts fail closed, with no repeated dispatch. No additional screen graph entries or PC templates were introduced. The adapter is an explicit candidate callback for the quota coordinator, not a production default; verify real mobile entry and event layout before connecting it to spending operations. The synthetic navigation tests are not a substitute for device evidence.


## Increment 8: single-event controller

Added an explicit-adapter activity controller for one selected event at a time. It checks existing global and per-event enable flags before navigation, requires literal confirmed navigation, forwards an explicit cap and the same return adapter to the bounded bonus-drop flow, and preserves the independent quota result without retrying. Ornament payment and kitchen remain unsupported. Sign-in, navigation and quota parsing now share exact selected-event confirmation, including conflicting detail title rejection; invalid sign-in captures are rejected before OCR. No production task entry, automatic popup dismissal, event enumeration or live spending default was added. Device validation of adapters and the full APK/CI gates remain outstanding.


## Increment 9: kitchen cooking-action boundary

P2 begins with the upstream production scheduler, not a separate recipe solver. The new cooking action vocabulary distinguishes R enter/leave restock, 3/4/E refill vs ingredient placement, and 1 mixer hold vs collection. The production, restock, mixer and selected tutorial call sites now use the desktop semantic adapter while preserving keyboard tokens, timing and raw release on stop. The existing desktop entry guard remains. No touch coordinates, templates, Android kitchen packaging or production task registration were added.

Mobile requirements identified from the source: (1) replace world F1/W/A/D/interact with verified journal, joystick and interaction controls; (2) separate mobile recognition of cooking/restock/intro and actual visible controls; (3) reuse existing ADB single-finger touch/drag transport. The desktop mixer runs in a worker while other cooking actions can execute; a single-finger mobile backend must serialize mixer holds and taps/drags or implement separately validated multi-touch, never overlap two pointer owners. Existing PC image heuristics happen to use 1280x720 reference dimensions; equal dimensions do not verify mobile layout. Entry, regular intro key/click fallback and concurrent scheduler remain PC-only. Focused adapter tests cover all mapped production tokens, refill/production disambiguation, restock transitions, mix/collect separation and rejection of invalid phases. Full upstream kitchen regression and device validation remain outstanding.


## Increment 10: single-finger cooking dispatch

Added an isolated dispatcher using the shared CookingAction vocabulary. All workers in one exclusive kitchen session must share one dispatcher. Acquire a nonblocking pointer owner before obtaining two fresh target observations, compare scene and both normalized endpoints, and reject ambiguous/changed targets. Contention returns BUSY without observing or queuing stale commands. Bounded holds (upstream mixer maximum 7.2 s) poll cancellation at 50 ms intervals and always attempt raw release, including after uncertain down delivery or exceptions. Failed tap/drag delivery also attempts raw release. Failure to confirm release blocks new actions until explicit release recovery; recovery never replays the original gesture. SENT confirms transport only; the existing scheduler must still verify cooking/settlement receipts. The provisional normalized stability threshold is 0.015 per axis and drag duration cap is 5 s; neither is mobile-calibrated. No real touch locator, live transport binding, global pointer arbitration, mobile scheduler integration or task entry is supplied yet. Blocking transport calls can extend cancellation latency. The PC-only guard and existing desktop scheduler are unchanged. The 22 isolated pytest cases exercise ownership with real worker contention, holds, cancellation, uncertain dispatch, release failures, invalid targets and semantic actions. Full regression, APK build and device acceptance remain pending.
