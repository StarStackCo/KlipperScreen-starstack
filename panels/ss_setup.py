# STARSTACK-ADDED: first power-up setup (FORK_CHANGES.md #60, klipper-ui D-114, D-137)
# Welcome, time zone, Wi-Fi, printer name (optional, #61), self-check, tour, filament, first
# print; every step can be skipped. Opens by itself once on a new printer
# (starstack.offer_setup) and from Settings.
# Design: claude.ai canvas "First power-up and factory reset". The rail shows STOP only until the
# tour, then its icons too (not tappable, highlighted by the tour); the step number shows above
# each page instead of the canvas's step rail.
import logging
import os
import subprocess
import time
from datetime import datetime

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from ks_includes import ss_hostname, ss_probe_check
from ks_includes import starstack as ss
from ks_includes.screen_panel import ScreenPanel

ZONES = [
    ("America/New_York", "Eastern"),
    ("America/Chicago", "Central"),
    ("America/Denver", "Mountain"),
    ("America/Los_Angeles", "Pacific"),
    ("America/Anchorage", "Alaska"),
    ("Pacific/Honolulu", "Hawaii"),
]
STEP_NO = {"time": 1, "wifi": 2, "name": 2, "check": 3, "tour": 4, "filament": 4, "print": 4}
STEP_NAME = {
    "time": "Time",
    "wifi": "Wi-Fi",
    "name": "Printer name",
    "check": "Self-check",
    "filament": "Filament",
    "print": "First print",
}

# Self-check (klipper-ui D-114): automatic plus questions, about 5 minutes
CHECKS = [
    ("sensors", "Temperature sensors"),
    ("tap", "Nozzle tap (probe)"),
    ("nozzle", "Nozzle heater"),
    ("bed", "Bed heater"),
    ("fans", "Part fan"),
    ("home", "Homing and probing the bed"),
]
PROBE_TEMP = 150  # NOZZLE_CLEAN clean_temp: G28 probes Z at this temperature anyway (B-19)
NOZZLE_TIMEOUT = 180  # s to reach PROBE_TEMP - 3
BED_STEP = 15  # °C above where the bed starts: a bed still warm from a print still has to heat
BED_RISE = 5  # passes once the bed is this much warmer than at the start
BED_TIMEOUT = 120
# after the self-check, Z first: the nozzle is still on the bed
PARK = "G90\nG1 Z90 F600\nG1 X90 Y90 F6000"
TAP_SAFE = 45  # °C: above this the page says wait instead of asking for a tap
# what failed, and what to check (translated when shown)
FAILS = {
    "sensors": (
        "A temperature sensor reads wrong",
        "Turn the printer off, then check that the sensor cables at the nozzle and the bed are "
        "plugged in all the way.",
    ),
    "tap": (
        "The printer did not detect a tap",
        "Click Try again and tap the nozzle tip again a bit firmer with the tip of the pliers.",
    ),
    "nozzle": (
        "Nozzle heater didn't warm up",
        "Turn the printer off, then check the heater cable at the toolhead is plugged in all "
        "the way.",
    ),
    "bed": (
        "Bed heater didn't warm up",
        "Turn the printer off, then check that the bed's heater cable is plugged in all the "
        "way and hasn't been pinched.",
    ),
    "fans": (
        "The part fan isn't spinning",
        "Turn the printer off, then check nothing is stuck in the fan and its cable is plugged in.",
    ),
    # homing runs klipper-ui's probe check (D-141); its fix steps are the user's
    "home": (ss_probe_check.FAIL_TITLE, ss_probe_check.FIX),
}
# 6 tour pages, in rail order: title, the rail button it highlights, (heading, text) cards
# (translated when shown). The rail shows its icons but ignores taps until setup ends (user).
TOUR = [
    (
        "Navigation Buttons",
        None,
        [
            (
                "Home, Print, Controls and Settings",
                "On the left are the buttons for Home, Print, Controls and Settings, and STOP at "
                "the bottom. This tour shows what each one is for.",
            ),
        ],
    ),
    (
        "Home",
        "ss_home",
        [
            (
                "Print your newest file",
                "Home shows it with a big Print button. Your last prints are under Print again.",
            ),
            ("While it prints", "Time left, finish time, speed, Pause and Cancel are on Home."),
        ],
    ),
    (
        "Print",
        "ss_print",
        [
            ("See your files", "Print lists the files on the printer. Tap one to print it."),
            (
                "Add files",
                "From OrcaSlicer: slice with the StarStack S1 profile, then click Upload and "
                "print. From a USB stick: plug it in and the new files are copied over.",
            ),
        ],
    ),
    (
        "Controls",
        "ss_controls",
        [
            ("Heat, fan and move", "Heat the nozzle and bed, run the fan and move the axes."),
            (
                "Filament",
                "Load, unload or change filament. The printer heats the nozzle and tells you "
                "what to do. It remembers what's loaded.",
            ),
        ],
    ),
    (
        "Settings",
        "ss_settings",
        [
            (
                "Wi-Fi, updates and screen",
                "Wi-Fi, printer firmware updates, screen sleep and the clock.",
            ),
            ("Run setup again", "Open Settings, then Setup and tour, to run this setup again."),
        ],
    ),
    (
        "STOP",
        None,
        [
            (
                "The STOP button at the bottom",
                "Stops the heaters, motors and print at once. The print can't be resumed, so "
                "use it only if something is wrong.",
            ),
        ],
    ),
]
# first print: a starter Benchy sliced with these, read from the file's settings block (user)
FIRST_PRINT = ('filament_settings_id = "Hatchbox PLA"', "print_settings_id = 0.20mm Balanced")


def pick_first(paths, gcodes_dir):
    """The first file whose slicer settings (near the end) match FIRST_PRINT, else the first one
    that starts with PRINT_START, else None. A file without PRINT_START heats with a blocking
    M190, so Cancel waits behind it and the cancel backstop e-stops (user, first S1 try)."""
    usable = []
    for path in paths:
        try:
            with open(os.path.join(gcodes_dir, path), "rb") as f:
                head = f.read(262144).decode("utf-8", "ignore")  # start G-code, after thumbnails
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 65536))
                tail = f.read().decode("utf-8", "ignore")
        except OSError:
            continue
        if "\nPRINT_START" not in head:
            continue
        if all(key in tail for key in FIRST_PRINT):
            return path
        usable.append(path)
    return usable[0] if usable else None


def current_zone():
    # /etc/localtime, not /etc/timezone: timedatectl only updates the link, and on the S1
    # /etc/timezone still said Europe/London from the image (user: chosen zone never showed)
    path = os.path.realpath("/etc/localtime")
    return path.split("zoneinfo/", 1)[1] if "zoneinfo/" in path else ""


def zone_now(zone, h24):
    try:
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo(zone))
    except Exception:
        return ""
    return now.strftime("%H:%M") if h24 else now.strftime("%I:%M %p").lstrip("0")


class Panel(ScreenPanel):
    def __init__(self, screen, title, ss_step="welcome", ss_first=False, **kwargs):
        super().__init__(screen, title)
        # first power-up (offered by Home): every self-check must pass, nothing can be skipped.
        # Opened from Settings: the old Skip buttons stay (user, 2026-12-15)
        self.fresh = ss_first
        self.skipped = []  # step names the user skipped, listed on the last page
        self.results = {}  # self-check: name -> (state, note); state ok | fail | skip
        if getattr(self, "timer", None):  # re-init (Settings > Setup and tour): old timer off
            GLib.source_remove(self.timer)
        self.timer = None
        self.run = getattr(self, "run", 0) + 1  # self-check run number: stale G28 replies ignored
        self.away = None  # "filament" / "wifi": a page opened from here, act on return
        self.tour_page = 0
        self.rail_show, self.rail_mark = False, None
        self.checking = False  # a self-check run is going (Start check until done/stop/fail)
        self.live = {}  # self-check: name -> live note (temperature while heating)
        self.new_name = ""  # printer name step: the part after starstack-s1-, cleaned
        self.other = None  # another printer answers as starstack-s1.local: None until checked
        self.renaming = False
        self.page = ss.page_box(spacing=6)
        self.content.add(self.page)
        self.show(ss_step)

    # ------------------------------------------------------------ page plumbing
    def clear(self):
        self.stop_timer()
        for child in self.page.get_children():
            self.page.remove(child)

    def show(self, step):
        self.step = step
        self.clear()
        # rail: STOP only until the tour; from the tour on the icons show (not tappable), and each
        # tour page highlights its button (user)
        self.rail_show = step in ("tour", "filament", "print", "finished")
        self.rail_mark = TOUR[self.tour_page][1] if step == "tour" else None
        rail = getattr(self._screen.base_panel, "ss_rail", None)
        if rail:
            rail.on_panel("ss_setup")
        getattr(self, "page_" + step)()
        self.page.show_all()

    def head(self, title, step=None):
        if step in STEP_NO:
            self.page.add(
                ss.label(
                    _("Setup") + f" · {STEP_NO[step]} / 4 · " + _(STEP_NAME.get(step, "Tour")),
                    "ss-muted",
                )
            )
        self.page.add(ss.label(title, "ss-page-title", wrap=True))

    def text(self, body, css="ss-dialog-body"):
        lbl = ss.label(body, css, wrap=True)
        self.page.add(lbl)
        return lbl

    def actions(self, buttons):
        """buttons: [(text, callback, kind)] with kind outline | primary. Pinned to the bottom."""
        self.page.pack_start(Gtk.Box(vexpand=True), True, True, 0)
        row = Gtk.Box(spacing=8, homogeneous=True)
        made = []
        for text, cb, kind in buttons:
            b = ss.button(text, css=f"ss-btn ss-btn-{kind} ss-btn-action")
            b.connect("clicked", lambda w, c=cb: c())
            row.add(b)
            made.append(b)
        self.page.add(row)
        return made

    def skip(self, step, nxt):
        if step not in self.skipped:
            self.skipped.append(step)
        self.show(nxt)

    def go(self, step, nxt):
        if step in self.skipped:
            self.skipped.remove(step)
        self.show(nxt)

    def stop_timer(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None

    def every(self, ms, fn):
        self.stop_timer()

        def run():
            if fn() is False:
                self.timer = None
                return False
            return True

        self.timer = GLib.timeout_add(ms, run)

    # ------------------------------------------------------------ 1 welcome
    def page_welcome(self):
        self.page.add(ss.label("STARSTACK S1", "ss-section ss-text-sky"))
        self.page.add(
            ss.label(_("Welcome. Let's get your printer ready."), "ss-done-title", wrap=True)
        )
        self.text(
            _(
                "The self checks take about 5 minutes. Then you'll load filament and start "
                "your first print."
            )
        )
        self.actions(
            [
                (_("Start"), lambda: self.show("time"), "primary"),
            ]
        )

    # ------------------------------------------------------------ 2 time zone and clock
    def page_time(self):
        self.head(_("What time zone is this printer in?"), "time")
        h24 = self._config.get_main_config().getboolean("24htime", True)
        zone = current_zone()
        grid = ss.grid(2, spacing=6)
        btns = []
        for tz, name in ZONES:
            on = tz == zone
            css = "ss-btn ss-btn-primary" if on else "ss-btn ss-btn-card"
            b = ss.button(("✓ " if on else "") + _(name), zone_now(tz, h24), css=css)
            b.set_size_request(-1, 50)  # 44 px read too short to tap (user)
            b.connect("clicked", lambda w, z=tz: self.set_zone(z))
            btns.append(b)
        ss.grid_add(grid, btns)
        self.page.add(grid)
        skip = [] if self.fresh else [(_("Skip"), lambda: self.skip("time", "wifi"), "outline")]
        self.actions(
            [
                (_("Back"), lambda: self.show("welcome"), "outline"),
                *skip,
                (_("Next"), lambda: self.go("time", "wifi"), "primary"),
            ]
        )

    def set_zone(self, zone):
        # needs install.sh's polkit rule (klipper-ui D-137); without it timedatectl
        # asks for a password, which a touchscreen can't give
        try:
            r = subprocess.run(
                ["timedatectl", "--no-ask-password", "set-timezone", zone],
                capture_output=True,
                text=True,
                timeout=3,  # runs on the screen's thread
            )
            ok = r.returncode == 0
            if not ok:
                logging.error(f"StarStack setup: set-timezone {zone}: {r.stderr.strip()}")
        except (OSError, subprocess.SubprocessError) as e:
            logging.error(f"StarStack setup: set-timezone {zone}: {e}")
            ok = False
        if ok:
            time.tzset()  # this app's clock follows at once
            bar = self._screen.base_panel  # it redraws only on a new minute: force it (user)
            bar.time_min = -1
            bar.update_time()
        else:
            self._screen.show_popup_message(_("Couldn't change the time zone"), 2)
        if self.step == "time":
            self.show("time")

    # ------------------------------------------------------------ 3 Wi-Fi
    def page_wifi(self):
        self.head(_("Connect to Wi-Fi"), "wifi")
        self.text(
            _(
                "Wi-Fi lets you send prints from your computer and get printer firmware updates. "
                "For Ethernet, just plug in a cable. With no network, you can still print from a "
                "USB stick."
            )
        )
        self.net_lbl = self.text("", "ss-row-title ss-text-sky")
        self.poll_net()
        self.every(
            2000, self.poll_net
        )  # a cable plugged in or pulled shows up (Moonraker refreshes about 1/s)
        b = ss.button(_("Choose a Wi-Fi network"), css="ss-btn ss-btn-card ss-btn-action")
        b.connect("clicked", self.open_wifi)
        self.page.add(b)
        self.actions(
            [
                (_("Back"), lambda: self.show("time"), "outline"),
                (_("Skip, no Wi-Fi"), lambda: self.skip("wifi", "name"), "outline"),
                (_("Next"), lambda: self.go("wifi", "name"), "primary"),
            ]
        )

    def poll_net(self):
        ss.request(self._screen, "machine.system_info", {}, self._got_net)
        return self.step == "wifi"

    def _got_net(self, result):
        if self.step != "wifi":
            return
        nets = ((result or {}).get("system_info") or {}).get("network") or {}
        ips = [
            (_("Wi-Fi") if iface.startswith("wl") else _("Ethernet")) + " · " + a.get("address")
            for iface, info in nets.items()
            if iface != "lo"
            for a in info.get("ip_addresses", [])
            if a.get("family") == "ipv4" and not a.get("is_link_local")
        ]
        self.net_lbl.set_text("\n".join(ips) if ips else _("Not connected yet"))

    def open_wifi(self, *args):
        self.away = "wifi"
        ss._push(self._screen, "ss_network", title=_("Wi-Fi"), ss_done=True)

    # ------------------------------------------------------------ 3b printer name (optional)
    def page_name(self):
        # optional: Skip isn't listed on the last page (user: only needed with 2+ printers)
        self.head(_("Name this printer"), "name")
        self.text(
            _(
                "Optional. Recommended if you have more than one StarStack printer on your "
                "network. Renaming changes the address you use to reach the printer."
            )
        )
        self.other_lbl = self.text("", "ss-row-title ss-text-warning")
        self.other_lbl.set_no_show_all(True)
        current = os.uname().nodename
        if current == ss_hostname.DEFAULT and self.other is None:
            ss.request(self._screen, "machine.system_info", {}, self._got_own_ips)
        self._show_other()
        if self.new_name:
            text, sub = self.new_name, ss_hostname.full(self.new_name) + ".local"
        else:
            text, sub = _("Type a name"), _("Address now:") + f" {current}.local"
        b = ss.button(text, sub, css="ss-btn ss-btn-card ss-btn-action")
        b.connect("clicked", lambda w: self.show("name_edit"))
        self.page.add(b)
        self.actions(
            [
                (_("Back"), lambda: self.show("wifi"), "outline"),
                (_("Skip"), lambda: self.show("check"), "outline"),
                (_("Renaming…") if self.renaming else _("Rename"), self.ask_rename, "primary"),
            ]
        )[-1].set_sensitive(bool(self.new_name) and not self.renaming)

    def _got_own_ips(self, result):
        nets = ((result or {}).get("system_info") or {}).get("network") or {}
        own = [a.get("address") for info in nets.values() for a in info.get("ip_addresses", [])]
        if own:  # without them this printer's own answer would look like another printer
            ss_hostname.check_other(own, self._got_other)

    def _got_other(self, other):
        self.other = other
        if self.step == "name":
            self._show_other()

    def _show_other(self):
        if self.other and os.uname().nodename == ss_hostname.DEFAULT:
            self.other_lbl.set_text(
                _(
                    "Another printer on your network already uses the name {}. Give this one "
                    "its own name."
                ).format(ss_hostname.DEFAULT)
            )
            self.other_lbl.show()

    def page_name_edit(self):
        # fits above the on-screen keyboard like the Wi-Fi password: one line, then one row
        self.name_lbl = ss.label("", "ss-row-title", ellipsize=True)
        self.page.add(self.name_lbl)
        row = Gtk.Box(spacing=6)
        row.pack_start(ss.label(ss_hostname.DEFAULT + "-", "ss-row-title"), False, False, 0)
        self.name_entry = Gtk.Entry(hexpand=True)
        self.name_entry.set_width_chars(6)
        self.name_entry.set_max_length(ss_hostname.MAX_LEN)
        self.name_entry.get_style_context().add_class("ss-console-entry")
        self.name_entry.set_text(self.new_name)
        self.name_entry.connect("changed", self._name_changed)
        self.name_entry.connect("activate", self.name_done)
        row.pack_start(ss.keyboard_entry(self._screen, self.name_entry), True, True, 0)
        for text, css, cb in (
            (_("Cancel"), "outline", self.name_cancel),
            (_("Done"), "primary", self.name_done),
        ):
            b = ss.button(text, css=f"ss-btn ss-btn-{css} ss-btn-mid")
            b.set_hexpand(False)
            b.set_size_request(80, 44)
            b.connect("clicked", cb)
            row.pack_start(b, False, False, 0)
        self.page.add(row)
        self._name_changed()
        GLib.idle_add(self._name_keyboard)

    def _name_keyboard(self):
        if self.step == "name_edit":
            self._screen.show_keyboard(entry=self.name_entry)
            self.name_entry.grab_focus()
        return False

    def _name_changed(self, *args):
        name = ss_hostname.clean(self.name_entry.get_text())
        self.name_lbl.set_text(
            _("Address:") + f" {ss_hostname.full(name)}.local"
            if name
            else _("Letters, numbers and hyphens")
        )

    def name_cancel(self, *args):
        self._screen.remove_keyboard()
        self.show("name")

    def name_done(self, *args):
        self.new_name = ss_hostname.clean(self.name_entry.get_text())
        self.name_cancel()

    def ask_rename(self):
        if self.renaming or not self.new_name:
            return
        host = ss_hostname.full(self.new_name)
        ss.confirm(
            self._screen,
            _("Rename this printer?"),
            _(
                "You'll reach it at {}. If you already added it in OrcaSlicer or saved its "
                "address, change it there too."
            ).format(host + ".local"),
            _("Rename"),
            lambda: self.rename(host),
        )

    def rename(self, host):
        self.renaming = True
        if self.step == "name":
            self.show("name")  # Rename turns into a grayed "Renaming…"
        ss_hostname.apply(host, lambda result: self._renamed(host, result))

    def _renamed(self, host, result):
        self.renaming = False
        if result != "fail":
            self.new_name = ""  # Back shows the new address, with Rename grayed out
        if result == "ok":
            self._screen.show_popup_message(
                _("Renamed. Now reached at {}").format(host + ".local"), 1
            )
        elif result == "restart":
            msg = _("Renamed. Restart the printer to reach it at {}").format(host + ".local")
            self._screen.show_popup_message(msg, 2)
        else:  # no polkit rule (older klipper-ui) or hostnamed failed: setup goes on
            msg = _(
                "Couldn't rename the printer. Update its software, then try again in "
                "Settings › Setup and tour."
            )
            self._screen.show_popup_message(msg, 2)
        if self.step == "name":
            self.show("check")

    # ------------------------------------------------------------ 4 self-check
    def page_check(self):
        self.head(_("Self-check"), "check")
        self.text(
            _(
                "The printer will now perform its self checks. In a moment you will tap the "
                "nozzle and confirm the fans are spinning. It takes about 5 minutes."
            )
        )
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("ss-card")
        card.add(ss.section(_("Before you start")))
        for item in (
            _("Remove all packing material and tape"),
            _("Ensure the bed is clear"),
            _("Keep your hands away once the self checks start"),
        ):
            card.add(ss.label("✓  " + item, "ss-row-title", wrap=True))
        self.page.add(card)
        skip = [] if self.fresh else [(_("Skip"), lambda: self.skip("check", "tour"), "outline")]
        self.actions(
            [(_("Back"), lambda: self.show("name"), "outline")]
            + skip
            + [(_("Start check"), self.start_check, "primary")]
        )

    def temp(self, heater):
        return self._printer.get_stat(heater, "temperature") or 0

    def busy(self):
        """A print (printing or paused, incl. PRINT_START heating) or any G-code still running."""
        p = self._printer
        return ss.is_printing(p) or p.get_stat("idle_timeout", "state") == "Printing"

    def start_check(self):
        if self.busy():
            self._screen.show_popup_message(_("The printer is busy. Try again when it's idle."), 2)
            return
        self.run += 1
        self.results = {}
        self.told = set()  # notice pages already OK'd this run ("heat", "home")
        t = [round(self.temp("extruder")), round(self.temp("heater_bed"))]
        ok = all(5 <= x <= 300 for x in t)  # unplugged reads far below room temperature
        self.results["sensors"] = (
            "ok" if ok else "fail",
            _("Nozzle and bed sensors working")
            if ok
            else _("Nozzle") + f" {t[0]}°C, " + _("Bed") + f" {t[1]}°C",
        )
        self.next_check()

    def next_check(self):
        """Run the first check without a result, or show a failure, or the results page."""
        failed = [n for n, _l in CHECKS if self.results.get(n, ("",))[0] == "fail"]
        if failed:
            self.show_fail(failed[0])
            return
        todo = next((n for n, _l in CHECKS if n not in self.results), None)
        self.checking = todo is not None  # also after Skip / Try again on a failure page
        if todo is None:
            self.end_check()
            self.park()
            self.show("check_done")
        elif todo == "tap":
            self.show("check_tap")
        elif todo in ("nozzle", "bed") and "heat" not in self.told:
            self.show("check_heat_ok")
        elif todo in ("nozzle", "bed"):
            self.start_heat()
        elif todo == "fans":
            ss.gcode(self._screen, "M106 S255")
            self.show("check_fan")
        elif todo == "home" and "home" not in self.told:
            self.show("check_home_ok")
        elif todo == "home":
            self.start_home()

    def park(self):
        """Self-check over: X90 Y90 Z90, clear of the bed, before the tour (user). Only if homed."""
        if self._printer.get_stat("toolhead", "homed_axes") == "xyz" and not ss.is_printing(
            self._printer
        ):
            ss.gcode(self._screen, PARK)

    def end_check(self):
        ss_probe_check.stop()  # stopped, failed or left: the homing script sends nothing more
        self.checking = False
        self.run += 1
        self.stop_timer()
        if ss.is_printing(self._printer):  # a print started meanwhile: its heaters, not ours
            return
        ss.gcode(self._screen, "TURN_OFF_HEATERS\nM107")

    # ---- tap the nozzle (the probe) before anything moves or heats (user, D-114)
    def page_check_tap(self):
        self.page.add(ss.label(_("Self-check · Bed probe"), "ss-muted"))
        self.tap_title = ss.label("", "ss-done-title", wrap=True)
        self.page.add(self.tap_title)
        self.tap_body = self.text("")
        self.tap_temp = self.text("", "ss-row-title ss-text-sky")
        self.tap_state = self.text("", "ss-row-title ss-text-warning")
        # short labels: three buttons share about 400 px ("Nothing happened" pushed the page wide)
        skip = (
            []
            if self.fresh
            else [(_("Skip"), lambda: self.check_result("tap", "skip", ""), "outline")]
        )
        *_rest, self.tap_none = self.actions(
            [
                (_("Stop"), self.stop_check, "outline"),
                *skip,
                (
                    _("No reaction"),
                    lambda: self.check_result("tap", "fail", ""),
                    "outline",
                ),
            ]
        )
        self.tap_busy = False
        self.tap_hot = None  # shown state: True = waiting to cool, False = asking for the tap
        self.poll_tap()
        self.every(50, self.poll_tap)

    def poll_tap(self):
        t = round(self.temp("extruder"))
        # 2°C of hysteresis: a reading at 45 to 46°C must not flip between wait and tap
        hot = t > (TAP_SAFE + 2 if self.tap_hot is False else TAP_SAFE)
        if hot != self.tap_hot:  # a still-hot nozzle (e.g. a check run again) waits first (user)
            self.tap_hot = hot
            self.tap_title.set_text(
                _("Wait for the nozzle to cool") if hot else _("Tap the nozzle")
            )
            self.tap_body.set_text(
                _(
                    "It's still hot. Don't touch it yet: this page asks for the tap by itself "
                    "once it's below {}°C."
                ).format(TAP_SAFE)
                if hot
                else _(
                    "The nozzle also works as the bed probe. Tap the nozzle tip with your finger "
                    "to confirm it works. Nothing moves until you do."
                )
            )
            self.tap_state.set_text("" if hot else _("Waiting for your tap…"))
            self.tap_none.set_sensitive(not hot)
        if hot:
            self.tap_temp.set_text(_("Nozzle: {}°C").format(t))
            return True
        self.tap_temp.set_text(_("It's not hot: {}°C, safe to touch.").format(t))
        if not self.tap_busy:
            # Z homes on the probe (probe:z_virtual_endstop), so stepper_z's state is the probe's.
            # Moonraker's endstop query prints nothing to the console, unlike QUERY_PROBE. One query
            # takes about 300 ms on the S1, so the next starts as soon as one answers: a tap
            # shorter than that can still be missed.
            self.tap_busy = True
            ss.request(self._screen, "printer.query_endstops.status", {}, self._got_endstops)
        return True

    def _got_endstops(self, result):
        self.tap_busy = False
        if self.step == "check_tap" and (result or {}).get("stepper_z") == "TRIGGERED":
            self.check_result("tap", "ok", _("You tapped it"))

    def notice(self, title, body, key):
        """A short page before the printer heats or moves: OK goes on (user)."""
        self.page.add(ss.label(_("Self-check"), "ss-muted"))
        self.page.add(ss.label(title, "ss-done-title", wrap=True))
        self.text(body)
        self.actions(
            [
                (_("Stop the check"), self.stop_check, "outline"),
                (_("OK"), lambda: self.told_ok(key), "primary"),
            ]
        )

    def told_ok(self, key):
        self.told.add(key)
        self.next_check()

    def page_check_heat_ok(self):
        tapped = self.results.get("tap", ("",))[0] == "ok"
        self.notice(
            ("✓ " + _("The probe works")) if tapped else _("Next: Heating"),
            (_("It felt your tap.") + " " if tapped else "")
            + (_("Never touch the nozzle: it gets very hot.") + " " if tapped else "")
            + _("Now the printer heats the nozzle to {}°C and warms the bed.").format(PROBE_TEMP),
            "heat",
        )

    def page_check_home_ok(self):
        self.notice(
            _("Next: Homing"),
            _(
                "The printer now moves the toolhead to its side limit, then lowers the nozzle "
                "until it finds the bed. It then repeats this process from higher up. This takes "
                "about 3 minutes.\nWatch the first time the nozzle comes down: you'll be asked if "
                "it touched the bed. The nozzle is hot, so keep your hands clear."
            ),
            "home",
        )

    def check_result(self, name, state, note):
        self.results[name] = (state, note)
        self.next_check()

    # ---- heaters, part fan, homing: the running list
    def page_check_run(self):
        head = Gtk.Box(spacing=8)
        head.pack_start(ss.label(_("Self-check"), "ss-page-title"), True, True, 0)
        done = sum(1 for n, _l in CHECKS if n in self.results)
        head.pack_end(ss.label(f"{done} / {len(CHECKS)}", "ss-muted", xalign=1.0), False, False, 0)
        self.page.add(head)
        bar = Gtk.ProgressBar()
        bar.get_style_context().add_class("ss-progress")
        bar.set_fraction(done / len(CHECKS))
        self.page.add(bar)
        self.run_rows = {}
        for name, title in CHECKS:
            row = Gtk.Box(spacing=8)
            row.pack_start(ss.label(title, "ss-row-title", ellipsize=True), True, True, 0)
            note = ss.label("", "ss-muted", xalign=1.0)
            row.pack_end(note, False, False, 0)
            self.page.add(row)
            self.run_rows[name] = note
        self.refresh_rows()
        if "home" in self.live and "home" not in self.results:
            # G28 is one blocking command: a button here couldn't stop it, only STOP can
            self.page.pack_start(Gtk.Box(vexpand=True), True, True, 0)
            self.page.add(
                ss.label(_("To stop homing, use STOP on the left."), "ss-row-title ss-text-warning")
            )
        else:
            self.actions([(_("Stop the check"), self.stop_check, "outline")])

    def refresh_rows(self):
        marks = {"ok": "✓ ", "skip": _("skipped") + " ", "fail": "✗ "}
        for name, note in self.run_rows.items():
            state, text = self.results.get(name, ("", ""))
            if state:
                note.set_text(marks[state] + text)
                ss.set_class(note, "ss-text-sky", state == "ok")
            elif name in self.live:
                note.set_text(self.live[name])
                ss.set_class(note, "ss-text-warning", True)

    def start_heat(self):
        self.checking = True
        self.live = {}
        self.heat_from = time.monotonic()
        self.bed_start = self.temp("heater_bed")
        self.bed_target = min(round(self.bed_start) + BED_STEP, 100)
        cmds = []
        if "nozzle" not in self.results:
            cmds.append(f"M104 S{PROBE_TEMP}")
        if "bed" not in self.results:
            cmds.append(f"M140 S{self.bed_target}")
        ss.gcode(self._screen, "\n".join(cmds))
        self.show("check_run")
        self.every(1000, self.tick_heat)

    def tick_heat(self):
        took = time.monotonic() - self.heat_from
        if "nozzle" not in self.results:
            t = self.temp("extruder")
            self.live["nozzle"] = f"{t:.0f}°C " + _("of") + f" {PROBE_TEMP}°C"
            if t >= PROBE_TEMP - 3:
                self.results["nozzle"] = ("ok", _("Reached {}°C").format(PROBE_TEMP))
            elif took > NOZZLE_TIMEOUT:
                ss.gcode(self._screen, "M104 S0")
                self.results["nozzle"] = (
                    "fail",
                    _("{:.0f}°C after {} minutes").format(t, NOZZLE_TIMEOUT // 60),
                )
        if "bed" not in self.results:
            t = self.temp("heater_bed")
            self.live["bed"] = f"{t:.0f}°C " + _("of") + f" {self.bed_target}°C"
            if t >= self.bed_start + BED_RISE:
                ss.gcode(self._screen, "M140 S0")  # it heats: no need to reach the target
                self.results["bed"] = ("ok", _("Warmed to {:.0f}°C").format(t))
            elif took > BED_TIMEOUT:
                ss.gcode(self._screen, "M140 S0")
                self.results["bed"] = (
                    "fail",
                    _("Stayed at {:.0f}°C for {} seconds").format(t, BED_TIMEOUT),
                )
        self.refresh_rows()
        if "nozzle" in self.results and "bed" in self.results:
            self.timer = None
            self.next_check()
            return False
        return True

    def page_check_fan(self):
        self.page.add(ss.label(_("Self-check · Fans"), "ss-muted"))
        self.page.add(ss.label(_("Is the part fan spinning?"), "ss-done-title", wrap=True))
        self.text(
            _(
                "Look at the fan beside the nozzle. It should be running now and blowing air at "
                "the nozzle tip."
            )
        )
        self.actions(
            [
                (_("No"), lambda: self.fan_answer(False), "outline"),
                (_("Yes, it's spinning"), lambda: self.fan_answer(True), "primary"),
            ]
        )

    def fan_answer(self, yes):
        ss.gcode(self._screen, "M107")
        self.check_result(
            "fans", "ok" if yes else "fail", _("You confirmed") if yes else _("You said no")
        )

    def start_home(self, part=1):
        self.checking = True
        self.live = {"home": _("running")}
        self.show("check_run")

        run = self.run

        def done(result):
            if not self.checking or run != self.run:  # stopped, left or a new run meanwhile
                return
            if not result["ok"]:
                self.check_result("home", "fail", result["reason"])
            elif part == 1:
                self.show("check_home_ask")
            else:
                self.check_result("home", "ok", "")

        # The probe check in two parts (klipper-ui D-141, B-24). Part 1: G28 (heats the nozzle to
        # clean_temp first, _PROBE_HOT, B-19; already there from the heater check), then homes
        # from Z 10 and 40, each checked against the motor steps and a probe. Part 2, only after
        # the user saw the first touch reach the bed: the home from near the top, since a false
        # first zero would put the head that much higher.
        ss_probe_check.run(done, part)

    def page_check_home_ask(self):
        # the script can't see whether the first home reached the bed: only the user can
        self.page.add(ss.label(_("Self-check · Homing"), "ss-muted"))
        self.page.add(
            ss.label(_("Did the nozzle touch the bed the first time?"), "ss-done-title", wrap=True)
        )
        self.actions(
            [
                (
                    _("No"),
                    lambda: self.check_result(
                        "home", "fail", _("The first touch didn't reach the bed.")
                    ),
                    "outline",
                ),
                (_("Rerun test"), lambda: self.start_home(1), "outline"),
                (_("Yes"), lambda: self.start_home(2), "primary"),
            ]
        )

    def stop_check(self):
        self.end_check()
        self.show("check")

    def show_fail(self, name):
        self.end_check()
        if "z" in (self._printer.get_stat("toolhead", "homed_axes") or "") and not ss.is_printing(
            self._printer
        ):  # a failed probe leaves the nozzle at the bed: lift 10 mm before any retry heats it
            # one absolute move (no G91 to be left on if Klipper rejects it), kept below the top
            z = (self._printer.get_stat("toolhead", "position") or [0, 0, 0])[2]
            ss.gcode(self._screen, f"G90\nG1 Z{min(z + 10, 150):.1f} F300")
        self.failed = name
        self.show("check_fail")

    def page_check_fail(self):
        title, what = (_(x) for x in FAILS[self.failed])
        self.page.add(ss.label("⚠  " + title, "ss-dialog-title ss-text-error", wrap=True))
        if self.results[self.failed][1]:  # the measured detail, if any (the tap has none)
            self.text(self.results[self.failed][1])
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("ss-card")
        card.add(ss.section(_("What to check")))
        card.add(ss.label(what, "ss-row-title", wrap=True))
        if self.fresh:  # a new printer must pass every check (user): no skip, say who can help
            card.add(
                ss.label(
                    _(
                        "Still failing after you tried again? "
                        "Contact StarStack support at sam@starstack.com."
                    ),
                    "ss-dialog-body",
                    wrap=True,
                )
            )
        self.page.add(card)
        skip = [] if self.fresh else [(_("Skip this check"), self.skip_failed, "outline")]
        stop = [(_("Stop setup"), self.stop_setup, "outline")] if self.fresh else []
        self.actions(stop + skip + [(_("Try again"), self.retry_failed, "primary")])

    def stop_setup(self):
        """Leave without finishing: setup_done stays unset, so it opens again at the next start."""
        self.end_check()
        self._screen.show_panel("ss_home", remove_all=True)

    def skip_failed(self):
        self.results[self.failed] = ("skip", "")
        self.next_check()

    def retry_failed(self):
        if self.failed == "sensors":
            self.start_check()
            return
        del self.results[self.failed]
        self.next_check()

    def page_check_done(self):
        bad = [n for n, _l in CHECKS if self.results.get(n, ("",))[0] != "ok"]
        self.page.add(
            ss.label(
                ("✓  " + _("Self-check complete"))
                if not bad
                else _("Self-check complete, {} skipped").format(len(bad)),
                "ss-page-title",
            )
        )
        for name, title in CHECKS:
            state, note = self.results.get(name, ("skip", ""))
            row = Gtk.Box(spacing=8)
            row.pack_start(ss.label(title, "ss-row-title", ellipsize=True), True, True, 0)
            text = {"ok": note or _("OK"), "skip": _("skipped")}.get(state, note)
            row.pack_end(ss.label(text, "ss-muted", xalign=1.0), False, False, 0)
            self.page.add(row)
        self.actions([(_("Next"), lambda: self.go("check", "tour"), "primary")])
        if bad and "check" not in self.skipped:
            self.skipped.append("check")
        elif not bad and "check" in self.skipped:
            self.skipped.remove("check")

    # ------------------------------------------------------------ 5 tour
    def page_tour(self):
        title, _mark, tips = TOUR[self.tour_page]
        title = _(title)
        head = Gtk.Box(spacing=8)
        head.pack_start(
            ss.label(_("Quick tour") + f" · {self.tour_page + 1} / {len(TOUR)}", "ss-muted"),
            True,
            True,
            0,
        )
        dots = Gtk.Box(spacing=5, valign=Gtk.Align.CENTER)
        for i in range(len(TOUR)):
            d = Gtk.Box()
            d.set_size_request(8, 8)
            d.get_style_context().add_class("ss-dot-on" if i == self.tour_page else "ss-dot")
            dots.add(d)
        head.pack_end(dots, False, False, 0)
        self.page.add(head)
        self.page.add(ss.label(title, "ss-page-title"))
        for tip, body in tips:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("ss-card")
            card.add(ss.label(_(tip), "ss-row-title", wrap=True))
            card.add(ss.label(_(body), "ss-dialog-body", wrap=True))
            self.page.add(card)
        last = self.tour_page == len(TOUR) - 1
        self.actions(
            [
                (_("Back"), lambda: self.tour_turn(-1), "outline"),
                (_("End tour"), lambda: self.tour_end(), "outline"),
                (_("Next"), lambda: self.tour_turn(1), "primary"),
            ]
            if not last
            else [
                (_("Back"), lambda: self.tour_turn(-1), "outline"),
                (_("Next"), lambda: self.tour_end(), "primary"),
            ]
        )

    def tour_turn(self, d):
        if self.tour_page + d < 0:
            self.show("check")
            return
        self.tour_page += d
        self.show("tour")

    def tour_end(self):
        self.tour_page = 0
        self.show("filament")

    # ------------------------------------------------------------ 6 filament
    def page_filament(self):
        self.head(_("Load filament"), "filament")
        self.text(
            _(
                "1. Put the spool of PLA on the arm of the printer.\n"
                "2. Feed the end in from the right side, into the white PTFE tube, all the way "
                "to the extruder.\n"
                "3. Tap Load filament. The printer will load PLA.\n"
                "4. When the printer offers Grab or Load, tap it and keep pushing the filament "
                "in until you feel it start to be pulled in."
            )
        )
        self.fil_lbl = self.text("", "ss-row-title ss-text-sky")
        skip = (
            [] if self.fresh else [(_("Skip"), lambda: self.skip("filament", "print"), "outline")]
        )
        ss.query_loaded_material(self._screen, self._got_loaded)
        load = ss.button(_("Load filament"), css="ss-btn ss-btn-primary ss-btn-action")
        load.connect("clicked", self.open_filament)
        self.page.add(load)
        self.actions(
            [
                (_("Back"), lambda: self.show("tour"), "outline"),
                *skip,
                (_("Already loaded"), lambda: self.go("filament", "print"), "outline"),
            ]
        )

    def _got_loaded(self, material):
        if self.step == "filament":
            self.fil_lbl.set_text(_("Loaded now: {}").format(material) if material else "")

    def open_filament(self, *args):
        self.away = "filament"
        ss._push(self._screen, "ss_filament", ss_mode="load", ss_auto="PLA")

    # ------------------------------------------------------------ 7 first print
    def page_print(self):
        self.head(_("Your first print"), "print")
        starters = ss.starter_files(self._files)
        self.first = pick_first(starters, self._files.gcodes_path or "")
        if self.first:
            meta = self._files.get_file_info(self.first) or {}
            mat = (meta.get("filament_type", "") or "").split(";")[0]
            sub = " · ".join(x for x in (mat, ss.fmt_duration(meta.get("estimated_time"))) if x)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("ss-card")
            card.get_style_context().add_class("ss-card-hl")
            card.add(ss.label(ss.pretty_name(self.first), "ss-card-title", ellipsize=True))
            card.add(ss.label(sub, "ss-muted"))
            self.page.add(card)
            for item in (
                _("Make sure the bed is clear"),
                _("Use the smooth side of the build plate"),
                _("Put a thin layer of glue on the smooth plate so the PLA sticks well"),
            ):
                self.page.add(ss.label("✓  " + item, "ss-row-title", wrap=True))
            self.page.add(
                ss.label(
                    _(
                        "PLA sticks best with glue as a buffer layer. Put on fresh glue every "
                        "2 to 3 prints."
                    ),
                    "ss-muted",
                    wrap=True,
                )
            )
            self.actions(
                [
                    (_("Skip for now"), lambda: self.skip("print", "finished"), "outline"),
                    (_("Ready, print it"), self.print_first, "primary"),
                ]
            )
        else:
            self.text(
                _(
                    "There's no test print on this printer yet. Send one from OrcaSlicer or "
                    "plug in a USB stick."
                )
            )
            self.actions([(_("Next"), lambda: self.skip("print", "finished"), "primary")])

    def print_first(self):
        fn = self.first
        self.finish()
        ss.bed_clear_then_print(self._screen, fn)  # filament check and "Print <name>?" (D-126)

    # ------------------------------------------------------------ 8 finished
    def page_finished(self):
        self.page.add(ss.label(_("You're all set"), "ss-done-title"))
        names = [_(STEP_NAME.get(s, "First print")) for s in self.skipped if s != "print"]
        self.text(
            _("Your printer is ready.")
            + (" " + _("You skipped: {}.").format(", ".join(names)) if names else "")
        )
        if "print" in self.skipped:
            self.text(_("Your first print is waiting on Home."))
        self.text(_("Open Settings, then Setup and tour, to run any of these again."))
        buttons = [(_("Go to Home"), self.finish, "primary")]
        if "wifi" in self.skipped:
            buttons.insert(0, (_("Set up Wi-Fi"), lambda: self.show("wifi"), "outline"))
        self.actions(buttons)

    def finish(self):
        if self.checking:
            self.end_check()
        ss.set_setting("setup_done", True)
        self._screen.show_panel("ss_home", remove_all=True)

    # ------------------------------------------------------------ KlipperScreen hooks
    def activate(self):
        away, self.away = self.away, None
        if away == "wifi" and self.step == "wifi":
            self.show("wifi")  # show the new connection
        elif away == "filament" and self.step == "filament":
            # loaded: on to the first print; canceled: stay here
            ss.query_loaded_material(
                self._screen, lambda m: self.go("filament", "print") if m else self.show("filament")
            )

    def deactivate(self):
        # left by STOP's dialog, a print starting, Klipper stopping or the rail: no timer keeps
        # running, and a self-check turns its heaters and fan off (never a print's, see end_check)
        self.stop_timer()
        if self.step == "name_edit":  # the keyboard sits in the shared content box
            self.name_cancel()
        if self.checking and not self.away:
            self.end_check()
            self.show("check")
