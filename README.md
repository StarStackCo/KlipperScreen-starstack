<!-- STARSTACK-CHANGE #2 BEGIN: StarStack README, replaces upstream's (see FORK_CHANGES.md). On a merge conflict, keep this one -->
# StarStack S1 touchscreen

The touchscreen software for the StarStack S1 3D printer. It is a fork of
[KlipperScreen](https://github.com/KlipperScreen/KlipperScreen) with its own pages and theme, built for the
S1's 480×320 screen (BTT TFT35 SPI).

![Home, Print, Controls and Settings pages on the S1](https://raw.githubusercontent.com/StarStackCo/klipper-ui/main/design/klipperscreen/s1-tour.png)

## What's different from KlipperScreen

- **Simple first.** Home, Print, Controls and Settings. The console, bed mesh and other tools stay hidden
  until you turn on Advanced mode.
- **STOP on every page.** StarStack's dialogs and macro prompts open beside it, not over it.
- **Guided filament.** Step-by-step load, unload and change, and the printer remembers which material is loaded.
- **Job queue.** Line up prints from the touchscreen. Mainsail shows the same queue.
- **First power-up setup.** Wi-Fi, a self-check, a short tour and a first print.
- **Ghost touch filter.** Drops the false touches that cable noise causes on a resistive screen.

Every change is listed in [FORK_CHANGES.md](FORK_CHANGES.md).

## Install and update

Install it with [klipper-ui](https://github.com/StarStackCo/klipper-ui#install-on-a-printer). Its installer
switches an existing KlipperScreen to this fork and adds the macros and settings these pages need. Don't
install this repo by itself: buttons that call those macros won't work.

To update, see [Update](https://github.com/StarStackCo/klipper-ui#update) in klipper-ui.

## Development

| Branch | Purpose |
|---|---|
| `dev` | Work happens here |
| `starstack` | Stable, what printers install. Updated only by a pull request from `dev` after the bench checklist |
| `master` | Mirror of upstream KlipperScreen. Never commit here |

| Where | What |
|---|---|
| `panels/ss_*.py` | StarStack pages |
| `ks_includes/starstack.py`, `ks_includes/ss_*.py` | Shared code: side rail and STOP, job queue, touch filter |
| `tools/starstack/` | Theme source, build script and checks |
| `styles/starstack/` | The built theme. Generated, so don't edit it by hand |

Read [FORK_CHANGES.md](FORK_CHANGES.md) before changing code. It covers how edits are marked, releases and
upstream merges. The `docs/` folder and `CHANGELOG.md` are upstream's and don't describe the StarStack pages.

## Credits and license

KlipperScreen was created by Jordan Ruthe and is maintained by Alfredo Monclus (alfrix), with many
[contributors](https://github.com/KlipperScreen/KlipperScreen/graphs/contributors). StarStack's fork is not
affiliated with or endorsed by them.

Licensed under the [GNU AGPL-3.0](LICENSE). The StarStack name and logos are trademarks and are not covered
by that license: see [TRADEMARKS.md](TRADEMARKS.md).
<!-- STARSTACK-CHANGE #2 END -->
