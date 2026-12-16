# STARSTACK-ADDED: Settings page (FORK_CHANGES.md #25)
# Pages with ‹ › arrows (no scrolling, D-064): Advanced mode + tools + printer settings
# Advanced tools live here so Controls never scrolls (D-029). Stock KlipperScreen panels are reused.
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from ks_includes import ss_probe_check
from ks_includes import starstack as ss
from ks_includes.screen_panel import ScreenPanel

# Default speed preset, kept by Klipper (save_variables `default_speed`) and restored after every
# print by klipper-ui's macros (D-104).
SPEEDS = [
    ("silent", "Silent 50%"),
    ("normal", "Normal 100%"),
    ("fast", "Fast 125%"),
    ("draft", "Draft 150%"),
]
# Installed nozzle (save_variables `nozzle_size`): PRINT_START refuses files sliced for another size
# (klipper-ui D-106).
NOZZLES = [0.25, 0.4, 0.5, 0.6, 0.8]
# Bed mesh grid (save_variables `mesh_points`, default 3), read by BED_MESH_CALIBRATE.
MESH_POINTS = [3, 4, 5]


class Panel(ScreenPanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title)
        self.default_speed = None  # read from Klipper on activate
        self.nozzle = None
        self.mesh_points = 3
        self.in_sub = False  # a sub-page is open: come back to the same Settings page
        page = ss.page_box(spacing=6)
        page.pack_start(ss.label(_("Settings"), "ss-page-title"), False, False, 0)
        self.pager = ss.Pager()
        page.pack_start(self.pager.box, True, True, 0)
        self.content.add(page)
        self.content.show_all()
        self.build()

    def row(self, name, note="", cb=None, sensitive=True):
        b = Gtk.Button(can_focus=False, hexpand=True)
        box = Gtk.Box(spacing=8)
        box.pack_start(ss.label(name, "ss-row-title"), True, True, 0)
        box.pack_end(ss.label(note, "ss-muted", xalign=1.0), False, False, 0)
        b.add(box)
        b.get_style_context().add_class("ss-btn")
        b.get_style_context().add_class("ss-row")
        b.set_sensitive(sensitive)
        if cb:
            b.connect("clicked", lambda w: cb())
        return b

    def open(self, panel, title, **kw):
        self.in_sub = True
        self._screen.show_panel(panel, title, **kw)

    def build(self, reset=False):
        rows = []
        adv = ss.advanced()
        printing = ss.is_printing(self._printer)

        sw = Gtk.Button(can_focus=False, hexpand=True)
        box = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        txt.add(ss.label(_("Advanced mode"), "ss-row-title"))
        txt.add(
            ss.label(
                _("Extrude, console, bed mesh, tools"),
                "ss-btn-sub",
                ellipsize=True,
            )
        )
        box.pack_start(txt, True, True, 0)
        # Switch pill: fixed size, text centered in it
        track = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
        track.set_size_request(56, 28)
        track.get_style_context().add_class("ss-switch-on" if adv else "ss-switch-off")
        state = ss.label(_("ON") if adv else _("OFF"), "ss-switch-text", xalign=0.5)
        state.set_halign(Gtk.Align.CENTER)
        state.set_valign(Gtk.Align.CENTER)
        track.set_center_widget(state)
        box.pack_end(track, False, False, 0)
        sw.add(box)
        sw.get_style_context().add_class("ss-btn")
        sw.get_style_context().add_class("ss-row")
        sw.get_style_context().add_class("ss-row-tall")
        sw.connect("clicked", self.toggle_advanced)
        rows.append((sw, "tall"))

        if adv:
            rows.append((ss.label(_("ADVANCED"), "ss-section ss-text-warning"), "section"))
            for name, note, cb in [
                (
                    _("Extrude / retract"),
                    _("blocked when cold"),
                    lambda: self.open("ss_extrude", _("Extrude")),
                ),
                (_("Console"), _("type G-code"), lambda: self.open("ss_console", _("Console"))),
                (_("Move axes"), _("fine steps"), lambda: self.open("ss_move", _("Move"))),
                (_("Fans"), "", lambda: self.open("ss_fans", _("Fans"))),
                (_("Bed mesh"), "", lambda: self.open("ss_bed_mesh", _("Bed mesh"))),
                # Z homing check from rising heights (klipper-ui D-141, B-24)
                (_("Probe check"), _("3 min"), lambda: ss_probe_check.ask(self._screen)),
                (_("Input shaper"), "", lambda: self.open("ss_shaper", _("Input shaper"))),
                (_("Restart firmware"), "", self.ask_restart),
            ]:
                rows.append((self.row(name, note, cb), "row"))

        rows.append((ss.label(_("PRINTER"), "ss-section"), "section"))
        lock = " · " + _("locked while printing") if printing else ""
        hidden = ss.get_setting("hidden_warnings", [])
        for name, note, cb, ok in [
            (_("Default speed"), self.speed_label(), self.pick_speed, True),
            (_("Installed nozzle"), f"{self.nozzle or 0.4} mm", self.pick_nozzle, True),
            (
                _("Bed mesh points"),
                f"{self.mesh_points}x{self.mesh_points}",
                self.pick_mesh_points,
                True,
            ),
            *(
                [(_("Hidden warnings"), str(len(hidden)), self.show_warnings, True)]
                if hidden
                else []
            ),
            (_("Wi-Fi"), "", lambda: self.open("ss_network", _("Wi-Fi")), True),
            (
                _("Screen & language"),
                _("sleep, 24 h, language"),
                lambda: self.open("ss_screen", _("Screen")),
                True,
            ),
            # always here (user, 2026-10-08): one-tap updates for everyone; Advanced adds the
            # per-app list on the Updates page
            (_("Updates"), "", lambda: self.open("ss_updates", _("Updates")), True),
            (
                _("Setup and tour") + lock,
                _("time, Wi-Fi, self-check"),
                lambda: self._screen.show_panel("ss_setup", _("Setup"), remove_all=True),
                not printing,
            ),
            (_("About this printer"), "", lambda: self.open("ss_about", _("About")), True),
            (
                _("Shut down / reboot") + lock,
                "",
                lambda: self.open("ss_power", _("Shut down")),
                not printing,
            ),
        ]:
            rows.append((self.row(name, note, cb, ok), "row"))
        self.pager.set_rows(rows, reset=reset)

    def toggle_advanced(self, *args):
        if ss.advanced():
            ss.set_setting("advanced", False)
            self.build()
            return

        def on():
            ss.set_setting("advanced", True)
            self.build()

        ss.confirm(
            self._screen,
            _("Turn on Advanced mode?"),
            _("Advanced settings can ruin prints or damage the printer if set wrong.")
            + "\n"
            + _("Proceed at your own risk."),
            _("I understand, turn on"),
            on,
            kind="warning",
        )

    def ask_restart(self):
        ss.confirm(
            self._screen,
            _("Restart firmware?"),
            _("Klipper restarts and the printer is ready again in about 10 seconds."),
            _("Restart"),
            self._screen._ws.api.restart_firmware,
        )

    def speed_label(self):
        return dict(SPEEDS).get(self.default_speed or "normal", "")

    def pick_speed(self):
        self.in_sub = True

        def picked(mode):
            self.default_speed = mode
            ss.gcode(self._screen, f"SET_DEFAULT_SPEED MODE={mode}")
            self.build()

        ss.choose(
            self._screen,
            _("Default speed"),
            [(m, _(label)) for m, label in SPEEDS],
            self.default_speed or "normal",
            picked,
        )

    def show_warnings(self):
        """Warnings hidden with "Don't show again" on Home (klipper-ui D-114)."""

        def on():
            ss.set_setting("hidden_warnings", [])
            self.in_sub = False
            self.build()

        ss.confirm(
            self._screen,
            _("Show warnings again?"),
            _('Warnings you hid with "Don\'t show again", like an uneven bed, will show again.'),
            _("Show them"),
            on,
        )

    def pick_nozzle(self):
        self.in_sub = True

        def picked(size):
            self.nozzle = size
            ss.gcode(self._screen, f"SET_NOZZLE SIZE={size}")
            self.build()

        ss.choose(
            self._screen,
            _("Installed nozzle"),
            [(n, f"{n} mm") for n in NOZZLES],
            self.nozzle or 0.4,
            picked,
        )

    def pick_mesh_points(self):
        self.in_sub = True

        def picked(n):
            self.mesh_points = n
            ss.gcode(self._screen, f"SET_MESH_POINTS N={n}")
            self.build()

        ss.choose(
            self._screen,
            _("Bed mesh points"),
            [(n, f"{n}x{n}") for n in MESH_POINTS],
            self.mesh_points,
            picked,
        )

    def _got_speed(self, status):
        variables = status.get("save_variables", {}).get("variables", {})
        var = variables.get("default_speed")
        self.default_speed = str(var).lower() if var else "normal"
        self.nozzle = variables.get("nozzle_size") or 0.4
        self.mesh_points = variables.get("mesh_points") or 3
        self.build()

    def activate(self):
        # from the rail: first page; back from a sub-page: the page it was opened from
        self.build(reset=not self.in_sub)
        self.in_sub = False
        ss.query_objects(self._screen, {"save_variables": None}, self._got_speed)
