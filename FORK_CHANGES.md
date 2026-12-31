# StarStack fork of KlipperScreen: change log

Public copy of [KlipperScreen/KlipperScreen](https://github.com/KlipperScreen/KlipperScreen), maintained by StarStackCo for the StarStack printer UI.
Design/plan docs live in the separate repo `StarStackCo/klipper-ui`.

## Branches and remotes
| Name | What |
|---|---|
| `upstream` remote | Official KlipperScreen (fetch only. Push is disabled) |
| `origin` remote | `StarStackCo/KlipperScreen-starstack` (public) |
| `master` | Mirror of upstream `master`. **Never commit here** |
| `dev` | **Work happens here.** Bench-tested with `klipper-ui/scripts/ks-update.sh --branch dev` |
| `bench` | Throw-away debug builds for the bench Pi (`ks-update.sh --branch bench`). No CI runs on it and it's never merged. **Debug commits go here, never on `dev`** |
| `starstack` | **Stable.** What printers install through Mainsail's update manager. Only updated by a pull request from `dev` after the bench checklist passes |

**Base:** upstream `34610cea` (v0.4.8-1, merged 2026-10-31), recorded in `tools/starstack/UPSTREAM_BASE`.

## Release flow (dev → stable)
1. Work on `dev`, push, and test on the bench Pi: `scripts/ks-update.sh --branch dev` (klipper-ui repo).
2. Run the checklist in `klipper-ui/docs/test-checklist.md` and record the run.
3. Open a pull request `dev` → `starstack`. CI must pass (style, markers, theme freshness).
4. Merge. Printers see the update in Mainsail (Machine › Update Manager › KlipperScreen).

## How to merge upstream KlipperScreen updates
**Automatic (optional):** the `starstack-upstream-sync` workflow runs monthly (1st of the month; weekly until 2026-10-31). When upstream has new commits it
pushes them to branch `upstream-sync` and **fails on purpose** with a one-click "create pull request" link in the
run summary (the StarStackCo org doesn't let workflows open PRs or issues; GitHub emails failed runs).
**Red run = updates waiting, green = nothing new.** It's a setting: repository
**Settings › Secrets and variables › Actions › Variables › `UPSTREAM_SYNC_ENABLED`** = `true` (on) or `false` (off).
It can always be run by hand from the Actions tab.

**By hand:**
```bash
git fetch upstream
git checkout master && git merge --ff-only upstream/master && git push origin master
git checkout dev && git merge master        # conflicts can only be inside STARSTACK-CHANGE blocks or files we deleted (#14, #64)
python tools/starstack/check_markers.py     # every block still balanced and listed
git push origin dev                          # then bench-test, then PR dev → starstack
```
After merging a new upstream base, update `tools/starstack/UPSTREAM_BASE` to the merged upstream commit.

## Rules for keeping merges easy
1. Prefer **new files** (new theme folder, new panels) over editing upstream files.
2. When an upstream file *must* change, keep the edit as small as possible.
3. Every change gets a row in the table below, with its number `#n`.
4. Never reformat or reorder upstream code.

## How changes are marked in the code
| Kind | Marker | Where |
|---|---|---|
| New file we added | `STARSTACK-ADDED: <what it is>` in the file's first comment | Python `#`, CSS `/* */`, SVG/Markdown `<!-- -->` |
| Edit inside an upstream file | `STARSTACK-CHANGE #n BEGIN: <why>` … `STARSTACK-CHANGE #n END` around the edited lines (`#n` = row in the table below) | Same comment style as the file |
| Find everything | `git grep -n "STARSTACK-"` | |

When merging upstream: conflicts can only happen inside `STARSTACK-CHANGE` blocks. Re-apply the block's intent on top of the new upstream code and keep the same `#n`.

## Change list
Numbers **2–19, 48–50, 56, 63, 64, 65 and 67** are edits inside upstream KlipperScreen files: the code carries
`STARSTACK-CHANGE #n BEGIN/END` markers with the same number. Numbers **20–47, 51–55, 57–62 and 66** are files we added
(each starts with a `STARSTACK-ADDED` note). `python tools/starstack/check_markers.py` verifies this.

### Edits inside upstream files (merge conflicts can only happen here)
| # | Date | File | What and why |
|---|---|---|---|
| 2 | 2026-10-04 | `README.md` (whole file) | StarStack README instead of upstream's (was a fork notice at the top until 2026-12-31). On a merge conflict, keep ours |
| 4 | 2026-10-04 | `panels/base_panel.py` (import + end of `__init__`). Hook imports use `# isort: split` so ruff leaves upstream's import order alone | Install the StarStack rail when the theme is "starstack" |
| 5 | 2026-10-04 | `panels/base_panel.py` `add_content` | Rail manages page highlight and STOP. Skip stock action-bar logic |
| 6 | 2026-10-04 | `panels/base_panel.py` `process_update` | Keep STOP color in sync with printer activity |
| 7 | 2026-10-04 | `panels/base_panel.py` `reload_icons`, `_reconfigure_main_grid` | Rail icons are built by the rail (STOP has no plain image). Around upstream's grid rebuild: unwrap the content guard first, then restore rail width + guard (added 2026-10-05 with the v0.4.7 merge) |
| 8 | 2026-10-04 | `screen.py` (import, `state_ready/printing/paused/error/shutdown`, `_ss_stopped`) | `ss_home` replaces main_menu/job_status. `ss_stopped` replaces the splash for shutdown/error |
| 9 | 2026-10-05 | `ks_includes/widgets/prompts.py` `show/end` | Macro prompts shown in-page (`ss_prompt`) so STOP is never covered |
| 10 | 2026-10-05 | `ks_includes/notification_handler.py` (import, `_gcode_response`). Was in `screen.py` before upstream v0.4.7 moved it | Routine `echo:` messages are not pop-ups (still in the console). Cold-extrude warning doesn't jump to the stock panel |
| 11 | 2026-10-05 | `screen.py` `printer_initializing`; `ks_includes/notification_handler.py` power-update guard | `ss_starting` replaces the stock splash while Klipper starts/restarts/reconnects |
| 12 | 2026-10-05 | `.gitignore` | Ignore `tools/starstack/.cache/` (downloaded theme sources) |
| 13 | 2026-10-05 | `screen.py` `show_keyboard` | Touch-sized on-screen keyboard (4 rows × 44 px keys, edge margins, `.ss-keyboard` style) next to the rail |
| 14 | 2026-10-05 | `.github/dependabot.yml` **(deleted)** | Dependabot off on the fork: it opened PRs for upstream's own dependencies. Updates arrive through the upstream sync. If a merge reports a modify/delete conflict on this file, keep it deleted |
| 15 | 2026-10-05 | `screen.py` (before `import gi`) | On X11, don't connect to the per-login session D-Bus. Upstream v0.4.7 runs as a `Gtk.Application`, which joined `/run/user/<uid>/bus` whenever someone was logged in over SSH. When that login ended, GLib stopped KlipperScreen and the touchscreen restarted (found on the bench, D-059). Wayland is unchanged (it needs the bus for idle-inhibit) |
| 16 | 2026-10-05 | `.github/workflows/linter.yml`, `codeql.yml` (push trigger) | Skip branch `bench`: throw-away debug builds for the bench Pi don't run CI or send failure emails |
| 17 | 2026-10-06 | `screen.py` `show_popup_message` | Pop-up warnings only as wide as the area right of the StarStack rail (was 90 % of the screen, covering the rail buttons) |
| 18 | 2026-10-06 | `screen.py` (before `import gi`) | `GDK_GL=disable`: GDK no longer sets up OpenGL, which loaded Mesa's software renderer (~160 MB with LLVM) at every start and cost ~8 s of SD-card reads during boot. Nothing in KlipperScreen draws with GL (klipper-ui D-076) |
| 19 | 2026-10-06 | `screen.py` `_init_printer`, `websocket_disconnected` retry checks, new `_ss_retry` | Connection retries every 1 s for the first minute (was 4 s) and up to ~6 min (was 4 tries). The touchscreen now starts before Moonraker at boot, so the first try is usually refused (klipper-ui D-077) |
| 48 | 2026-10-08 | `screen.py` `set_titlebar_items` | The nozzle/bed temperatures in the top bar show on the StarStack pages again. Upstream (since the v0.4.7 merge, D-060) only shows them on its own `main_menu` / `job_status`, so they had disappeared; the boot cover (`ss_starting`) still hides them |
| 49 | 2026-10-08 | `screen.py` `ws_subscribe` | Also subscribes to `gcode_macro PRINT_START` (`stage`, `target`, `soak`: heat soak D-096, `want`: the file's material D-106) and `gcode_macro _SS_ERROR` (`current`: error card on Home, D-105): while the start of a print heats up the file is paused in the background (klipper-ui D-089), and Home shows "Heating bed 40/60°" instead of "Paused" |
| 50 | 2026-10-08 | `screen.py` (imports, after the first `show_all`) | Starts the screen guard (row 51): ghost-touch filter and a full repaint every 5 s (klipper-ui D-094) |
| 56 | 2026-11-05 | `panels/base_panel.py` `process_update` | Title bar temperatures with their unit, 60°C (klipper-ui D-114) |
| 63 | 2026-12-15 | `ks_includes/widgets/keyboard.py` `update_entry` | Shift capitalizes one letter, then the keys go back to lower case (user, Wi-Fi password entry). Applies to every KlipperScreen keyboard, not only the StarStack theme |
| 64 | 2026-12-31 | `.github/FUNDING.yml` **(deleted)** | No Sponsor button on the fork: it pointed to upstream's Ko-fi. If a merge reports a modify/delete conflict on this file, keep it deleted |
| 65 | 2026-12-31 | `panels/base_panel.py` `show_update_dialog` | Update progress opens beside the rail (`ss_updating`, row 66) instead of in a full-screen window that covered STOP. Upstream's update handling and its 300 s lock are unchanged (klipper-ui D-214) |
| 67 | 2026-12-31 | `ks_includes/KlippyGtk.py` `remove_dialog` | Stock dialogs can be closed during an update with the StarStack theme. Upstream blocks this to keep its update window open; ours is a page (row 65), so an already open dialog would have stayed stuck over STOP |

### Files we added (never conflict)
| # | Date | Files | What |
|---|---|---|---|
| 1 | 2026-10-04 | `FORK_CHANGES.md` | This file |
| 3 | 2026-10-04 | `styles/starstack/` | Theme. **Generated** by `tools/starstack/build_theme.py`, never hand-edit |
| 20 | 2026-10-04 | `ks_includes/starstack.py` | Shared helpers, materials, Advanced-mode store, in-page dialogs, **rail + STOP**, content guard (no page can push STOP off-screen), color-change scanner; Print confirmation: **Print <file name>?** with material and time for a file picked by hand (klipper-ui D-124, D-126), **Is the bed clear?** for Print again and retry (klipper-ui D-124). Rail during the first power-up setup: STOP only until its tour, then the icons too, not tappable (klipper-ui D-137). 2026-12-15: `keyboard_entry` (entry with no cut/copy/paste bubble, #36), and `offer_setup` opens setup in new-printer mode (`ss_first`, #60). |
| 21 | 2026-10-04 | `ks_includes/starstack_devtools.py` | Bench test helper. **Off** unless `~/.starstack_dev` exists. 2026-12-15: `show <panel> first` opens a panel in new-printer mode |
| 22 | 2026-10-04 | `panels/ss_home.py` | Home: idle / printing / paused / done, time left and finish time on the job line, warnings only after the print and they can be hidden (klipper-ui D-114), color-change countdown, reheat-then-resume; job queue: Next up line in the job card while printing, Up next card when idle, print done with jobs waiting = queue + filament check (klipper-ui D-111). 2026-11-09: Change filament starts the unload at once (klipper-ui D-126). Opens the first power-up setup once on a new printer (klipper-ui D-137). |
| 23 | 2026-10-04 | `panels/ss_print.py` | File grid, sort, pager; while printing a tapped file is offered for the queue (klipper-ui D-111) |
| 24 | 2026-10-04 | `panels/ss_controls.py` | Temps, fan, filament (remembered), movement (locked while printing) |
| 25 | 2026-10-04 | `panels/ss_settings.py` | Settings + Advanced mode. Setup and tour row (klipper-ui D-137). Advanced: Probe check row (#59, klipper-ui D-141). |
| 26 | 2026-10-04 | `panels/ss_dialog.py`, `panels/ss_adjust.py` | In-page confirmations and value adjuster |
| 27 | 2026-10-04 | `panels/ss_cancel_object.py` | Bed map + part list |
| 28 | 2026-10-04 | `panels/ss_filament.py` | Guided load / unload / change filament. 2026-11-08: Prime mode, and walk-away loading (Grab while heating, loads by itself when hot, heater off) (klipper-ui D-116). 2026-11-08: heater timeout shown with Heat again, Unloaded state, change with nothing loaded goes to loading (klipper-ui D-117). 2026-11-09: `swap` mode for Home's Change filament: unloads at once, then asks for the new one (klipper-ui D-126). 2026-12-15: Grab/Load wording says to keep pushing until the extruder grabs and you feel it pull; `ss_auto` loads a given material with no picker (setup loads PLA) |
| 29 | 2026-10-05 | `panels/ss_prompt.py` | In-page macro prompts (hook #9) |
| 30 | 2026-10-05 | `panels/ss_stopped.py` | "Printer stopped / error" (hook #8). 2026-11-08: says "Print canceled" when the cancel backstop stopped it (klipper-ui D-116) |
| 31 | 2026-10-05 | `panels/ss_starting.py` | "Starting printer…" (hook #11) |
| 32 | 2026-10-05 | `tools/starstack/` | Theme source (`style.css`, `brand/`), `build_theme.py` (pinned downloads), `check_markers.py`, `UPSTREAM_BASE` |
| 33 | 2026-10-05 | `.github/workflows/starstack-ci.yml`, `starstack-upstream-sync.yml` | CI checks + optional monthly upstream merge PR. 2026-12-05: also runs `test_ss_hostname.py` (#61) |
| 34 | 2026-10-05 | `TRADEMARKS.md` | StarStack name/logo are not covered by the AGPL license |
| 35 | 2026-10-05 | `panels/ss_console.py` | Console with the command box at the top (stock one has it at the bottom edge); opened from Settings › Advanced |
| 36 | 2026-10-05 | `panels/ss_network.py` | StarStack Wi-Fi page (klipper-ui B-6): one row per network, tap to connect, password with the StarStack keyboard, Disconnect/Forget in `ss_dialog` (now with an optional third button). Upstream's `sdbus_nm` backend unchanged; enterprise Wi-Fi via the stock page. Done button when opened from the setup (klipper-ui D-137). |
| 37 | 2026-10-05 | `panels/ss_usb.py` | "USB stick: N new files copied" prompt with "Print this one now?" for the newest file (klipper-ui D-065), or "Add to queue" while printing (D-111). Opened by `StarStackRail` when klipper-ui's USB import writes `gcodes/.starstack/usb_import.json` |
| 38 | 2026-10-06 | `panels/ss_choose.py` | Generic "pick one" page (`ss.choose()`), pages with arrows |
| 39 | 2026-10-06 | `panels/ss_screen.py` | Screen & language (replaces stock settings): screen sleep, sleep while printing, 24 h clock, language, **Confirm emergency stop** (StarStack setting, default ON, used by the STOP button) |
| 40 | 2026-10-06 | `panels/ss_about.py` | About this printer (replaces stock system panel) |
| 41 | 2026-10-06 | `panels/ss_power.py` | Shut down / reboot / restart Klipper / restart touchscreen, each confirmed, locked while printing (replaces stock shutdown panel) |
| 42 | 2026-10-06 | `panels/ss_extrude.py` | Extrude / retract (replaces stock extrude panel): nozzle temp, amount + speed chips, blocked when cold |
| 43 | 2026-10-06 | `panels/ss_updates.py` | Updates (replaces stock updater): Moonraker update manager in pages, confirmed, locked while printing |
| 44 | 2026-10-06 | `panels/ss_fans.py` | Fans: settable part/generic fans, automatic fans read-only |
| 45 | 2026-10-06 | `panels/ss_move.py` | Move axes with fine steps, only homed axes move |
| 46 | 2026-10-06 | `panels/ss_bed_mesh.py` | Bed mesh: colour map, Calibrate, Profile, Clear, Save (SAVE_CONFIG) |
| 47 | 2026-10-06 | `panels/ss_shaper.py` | Input shaper: current shaper, Measure (needs accelerometer), Save |
| 51 | 2026-10-08 | `ks_includes/ss_screen_guard.py` | Ghost touches on the resistive panel (single ~24 ms readings) are dropped: each press waits up to 80 ms and a press released in under 50 ms is ignored, and every touch passed on is logged with its length and why. A held press is only passed on when no release is waiting, and unrelated events no longer pass it on (klipper-ui D-112). Full window repaint every 5 s so SPI noise bands on the display disappear (klipper-ui D-094). 2026-11-08: limit 45 ms, any touch wakes the screensaver, ignored touches log where they landed (klipper-ui D-116) |
| 52 | 2026-10-22 | `CLAUDE.md` | Instructions for Claude Code sessions: what the fork is, where the source of truth lives (klipper-ui docs), branch and marker rules, hazards (klipper-ui D-102) |
| 53 | 2026-10-22 | `.claude/skills/fork-workflow/` | Claude Code skill: how to change, check, install and ship the fork, with gotchas from the decision log; `layout-checks.md`, `upstream-merge.md` (klipper-ui D-102) |
| 54 | 2026-11-03 | `ks_includes/ss_queue.py` | Job queue list (Moonraker's queue, so Mainsail shows the same): move earlier / later / remove, next job's filament check, Not now / Print anyway / Change to X or Plate is clear, start (klipper-ui D-111). Queue helpers in `starstack.py`, styles `.ss-q*` |
| 55 | 2026-11-03 | `panels/ss_queue.py` | Queue page, opened from Home (klipper-ui D-111) |
| 57 | 2026-11-10 | `REVIEW.md` | What a reviewer looks for here: failures per area (heaters left on, moves while printing, STOP hidden, GTK thread blocked, unmarked upstream edits), paperwork, CI checks to skip; report format from klipper-ui's REVIEW.md (klipper-ui D-138) |
| 58 | 2026-11-14 | `ks_includes/starstack.py`, `panels/ss_queue.py` | `Pager`: the list sits in an overlay so it no longer stretches the area it is measured in; 4 queued jobs made the Queue page a few px too tall, so the content guard showed a scroll bar over the remove buttons (klipper-ui D-139); the Queue page drops its "Queue" title so 4 jobs fit without arrows and longer queues get 3 per page (user, mockup A) |
| 59 | 2026-11-23 | `ks_includes/ss_probe_check.py` | Runs klipper-ui's `scripts/probe_check.py --json` in a thread in two parts: a full home and homes from Z 10 and 40, then, only after the user says the first touch reached the bed, the home from near the top; each checked against the motor steps and a probe (B-24; user, review) and returns its result on the GTK thread; Advanced flow: confirm, part 1, "did the first touch reach the bed?" (Yes runs part 2), result; failure with the user's fix steps. Used by setup (#60) and Settings (#25) (klipper-ui D-141). 2026-12-15: runs at the home spot's X and Y90 (klipper-ui D-197); fix steps: clean nozzle and bed, toolhead wire secured at both ends. 2026-12-16: one home mid-bed, no parts and no higher homes; setup and Settings then ask whether the nozzle touched (klipper-ui D-200) |
| 60 | 2026-11-10 | `panels/ss_setup.py` | First power-up setup (klipper-ui D-114, D-137): welcome, time zone (12/24 h follows the existing setting), Wi-Fi, self-check (sensors, nozzle tap on the probe before anything moves, nozzle and bed heaters, part fan question, homing), 6-page tour, filament, first print; steps are skippable from Settings only (see 2026-12-15). 2026-11-23: the homing check runs klipper-ui's probe check (#59), then asks whether the first touch reached the bed; its failure page has the user's turn off, unplug, fix and rerun steps (klipper-ui D-141). `starstack.offer_setup()` opens it once when there are no own files and no print history. 2026-12-05: optional printer name step after Wi-Fi (#61, klipper-ui D-183). 2026-12-15: self-checks and the filament step can't be skipped on the first power-up (`ss_first`, set by `offer_setup`, kept as `self.fresh`; Skip stays from Settings, and Wi-Fi, name and first print keep theirs); the failure pages offer Stop setup (new printer only) and show sam@starstack.com; the tour has a first page for the navigation buttons; the filament page loads PLA with no picker; first print page: smooth side, glue every 2 to 3 prints, starter file sliced with Hatchbox PLA 0.20mm Balanced; finished page names only skipped steps; the bed check's target is 15 °C above where the bed starts and waits 120 s; after the self-check the head goes to X90 Y90 Z90; entries open the keyboard through `ss.keyboard_entry` (no cut/copy/paste bubble), also in `ss_network.py` (#36). 2026-12-16: the homing step is one home mid-bed, then "Did the nozzle touch the bed?" (klipper-ui D-200) |
| 61 | 2026-12-05 | `ks_includes/ss_hostname.py`, `tools/starstack/test_ss_hostname.py` | Printer name for setup's optional step (klipper-ui D-183): cleans the typed name into a hostname label (`starstack-s1-<name>`, at most 63 characters), asks by mDNS whether another printer already answers as `starstack-s1.local` (a one-shot Python query in a thread: the Pi has no avahi-utils and no mdns in nsswitch; fails quietly), and renames with `hostnamectl` plus an `avahi-daemon` restart in a thread (needs klipper-ui's polkit rule; without it setup shows a message and goes on). The test runs in CI without GTK |
| 62 | 2026-11-16 | `ks_includes/ss_fault.py`, `panels/ss_stopped.py`, `tools/starstack/test_ss_fault.py` (run by CI), `panels/ss_settings.py` (the "Bed mesh points" row, 3x3 / 4x4 / 5x5, calls the printer's `SET_MESH_POINTS`) | The stopped screen's Details now starts with a likely cause. Swings of 10 °C (nozzle) or 5 °C (bed) between two 1 s samples in Moonraker's temperature history of the last minute are reported as a loose or broken sensor wire: how many, the biggest, and how long before the stop. Without a jump: plain text for "ADC out of range" and "not heating at expected rate". Nothing is added for the cancel backstop or the emergency stop (klipper-ui D-195). Also here: the Settings "Bed mesh points" row (3x3, 4x4, 5x5) in `panels/ss_settings.py` (see #25), which saves the size through the printer's `SET_MESH_POINTS` (klipper-ui D-193) |
| 66 | 2026-12-31 | `panels/ss_updating.py`, `ks_includes/starstack.py` (`UpdateDialog`, `show_update_page`), `tools/starstack/test_ss_updating.py` (run by CI) | Update progress page (hook #65): log, then Update finished / Update failed and Close; Close also appears after 300 s if Moonraker never says it's complete. The page icons are off during an update, STOP works. It waits behind the STOP question and other pop-ups and comes back after a Klipper restart; any other page opened over it closes again. Prints and queued jobs can't be started during an update. USB stick prompts wait until the update is closed (skipped if the copy is over 5 min old by then; the files are still there) |
