# STARSTACK-ADDED: shared code for the StarStack touchscreen UI (FORK_CHANGES.md #20)
#
# The StarStack UI is active only when the theme is "starstack", so choosing any
# other theme in KlipperScreen's settings gives back the stock UI.
#
# Contents:
#   enabled()            is the StarStack UI active?
#   MATERIALS            nozzle/bed temps (must match macros/starstack_macros.cfg in klipper-ui)
#   Advanced mode store  small JSON file next to the printer config
#   UI helpers           label(), button(), section(), dialogs (in-content, never cover the rail)
#   StarStackRail        the left rail: Home / Print / Controls / Settings + STOP
import json
import logging
import os
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

THEME = "starstack"
MATERIALS = {"PLA": (210, 60), "PETG": (240, 80), "TPU": (225, 50)}
SPEEDS = [
    ("Silent", 50, "SPEED_SILENT"),
    ("Normal", 100, "SPEED_NORMAL"),
    ("Fast", 125, "SPEED_FAST"),
    ("Draft", 150, "SPEED_DRAFT"),
]
STATE_FILE = os.path.expanduser("~/printer_data/config/.starstack_ui.json")
PAGES = ("ss_home", "ss_print", "ss_controls", "ss_settings")
KEYBOARD_HEIGHT = (
    4 * (44 + 1) + 2 + 16
)  # 4 rows of 44 px keys, 1 px row gap, 16 px bottom margin (hook #13)


def enabled(screen):
    try:
        return screen._config.get_main_config().get("theme") == THEME
    except Exception:
        return False


# ---------------------------------------------------------------- settings store
def _load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def get_setting(key, default=None):
    return _load_state().get(key, default)


def set_setting(key, value):
    data = _load_state()
    data[key] = value
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(data, f)
    except OSError as e:
        logging.error(f"StarStack: cannot save {key}: {e}")


def keyboard_entry(screen, entry):
    """Wrap an entry so a tap opens the keyboard but never reaches the entry itself: GTK's touch
    cut/copy/paste bubble (and the cursor handle) can't pop up over the keys (user, 2026-12-15)."""
    box = Gtk.EventBox(hexpand=True)
    box.set_above_child(True)
    box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.TOUCH_MASK)
    box.add(entry)

    def tap(*_args):
        screen.show_keyboard(entry=entry)
        return True  # handled here: the entry gets no tap

    box.connect("button-press-event", tap)
    box.connect("touch-event", tap)
    return box


# ---------------------------------------------------------------- boot progress (klipper-ui D-070)
# klipper-ui's boot splash draws a progress bar under the logo until this app shows its first
# screen (it stops when BOOT_UI_UP exists), then ss_starting carries on with the same estimate.
# BOOT_SECONDS holds how long the last boot took to reach Home, so the bar matches this printer.
BOOT_RUN = "/run/starstack"
BOOT_UI_UP = BOOT_RUN + "/ui-up"
BOOT_SECONDS = "/var/lib/starstack/boot_seconds"
BOOT_WINDOW = 150  # uptime below this = still booting


def uptime():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def boot_expected():
    try:
        with open(BOOT_SECONDS) as f:
            return min(180.0, max(15.0, float(f.read())))
    except (OSError, ValueError):
        return 35.0


def progress(elapsed, expected):
    """Linear to 90 % at the expected time, then creeps toward 99 % so it never looks stuck."""
    if elapsed <= expected:
        return 0.9 * elapsed / expected
    return 0.9 + 0.09 * (1 - 2.718 ** (-(elapsed - expected) / 20))


def boot_ui_up():
    """Tell the boot splash to stop drawing (it would paint over the UI)."""
    try:
        open(BOOT_UI_UP, "a").close()
    except OSError:
        pass  # no splash installed (no /run/starstack): nothing to stop


def boot_done():
    """First time Home shows after power-up: remember how long the boot took."""
    up = uptime()
    if up > BOOT_WINDOW or os.path.exists(BOOT_RUN + "/boot-recorded"):
        return
    try:
        with open(BOOT_SECONDS, "w") as f:
            f.write(f"{up:.0f}\n")
        open(BOOT_RUN + "/boot-recorded", "a").close()
    except OSError:
        pass


def advanced(screen=None):
    return bool(get_setting("advanced", False))


# ---------------------------------------------------------------- printer helpers
def is_printing(printer):
    return printer is not None and printer.state in ("printing", "paused")


def gcode(screen, script, widget=None):
    """Send G-code without graying out the button: if Klipper is busy (e.g. waiting for a heater)
    the command queues, and a grayed button would look stuck until it runs (user report)."""
    screen._send_action(None, "printer.gcode.script", {"script": script})


def request(screen, method, params, on_result):
    """Async Moonraker request over KlipperScreen's websocket.
    on_result(result_dict_or_None) runs on the
    GTK main thread. (Upstream removed the blocking REST client in #1757.)"""

    def done(response, *args):
        on_result(response.get("result") if isinstance(response, dict) else None)
        return False

    if not screen._ws or not screen._ws.send_method(method, params, done):
        on_result(None)


def query_objects(screen, objects, on_status):
    """printer.objects.query → on_status(status_dict, or {} on failure)."""
    request(
        screen,
        "printer.objects.query",
        {"objects": objects},
        lambda r: on_status((r or {}).get("status", {})),
    )


def query_loaded_material(screen, on_material):
    """Remembered filament from Klipper save_variables → on_material("PLA"/"PETG"/"TPU" or None)."""

    def got(status):
        var = status.get("save_variables", {}).get("variables", {}).get("loaded_material", "NONE")
        on_material(None if str(var).upper() == "NONE" else str(var).upper())

    query_objects(screen, {"save_variables": None}, got)


def history(screen, limit, on_jobs):
    """server.history.list (newest first) → on_jobs(list of jobs)."""
    request(
        screen,
        "server.history.list",
        {"limit": limit, "order": "desc"},
        lambda r: on_jobs((r or {}).get("jobs", [])),
    )


# ---------------------------------------------------------------- first power-up (klipper-ui D-114)
_setup_offered = False


def offer_setup(screen, own_files):
    """Home calls this: a new printer (setup never finished or skipped, no own files, empty print
    history) opens the first power-up setup, once per start. A failed history request opens
    nothing, so a printer in use never gets it by mistake."""
    global _setup_offered
    if _setup_offered or own_files or get_setting("setup_done"):
        return
    if screen.state.updating:  # Home asks again when the update is closed
        return
    _setup_offered = True

    def got(r):
        busy = screen.printer.get_stat("idle_timeout", "state") == "Printing"  # e.g. a macro
        idle = screen._cur_panels == ["ss_home"] and not is_printing(screen.printer) and not busy
        if r is not None and not r.get("jobs") and idle:
            screen.show_panel("ss_setup", remove_all=True, ss_first=True)

    request(screen, "server.history.list", {"limit": 1}, got)


# ---------------------------------------------------------------- job queue (klipper-ui D-111)
# Moonraker's own job queue, so Mainsail's Queue panel shows the same list. It never starts the
# next job by itself (automatic_transition off): the screen starts it when the plate is clear.
_queue = {"jobs": [], "state": ""}


def queue_jobs():
    """Cached queue, next job first: [{"job_id", "filename", ...}]."""
    return _queue["jobs"]


def _queue_got(r, done):
    if r is not None:
        _queue["jobs"] = r.get("queued_jobs", []) or []
        _queue["state"] = r.get("queue_state", "")
    if done:
        done()


def queue_refresh(screen, done=None):
    request(screen, "server.job_queue.status", {}, lambda r: _queue_got(r, done))


def queue_add(screen, filename, done=None):
    request(
        screen,
        "server.job_queue.post_job",
        {"filenames": [filename]},
        lambda r: _queue_got(r, done),
    )


def queue_remove(screen, job_id, done=None):
    request(
        screen, "server.job_queue.delete_job", {"job_ids": [job_id]}, lambda r: _queue_got(r, done)
    )


def queue_move(screen, index, step, done=None):
    """Move job `index` one place earlier (step -1) or later (+1): the queue is posted again in
    the new order (Moonraker only has "jump to the front")."""
    names = [j.get("filename") for j in _queue["jobs"]]
    to = index + step
    if not 0 <= index < len(names) or not 0 <= to < len(names):
        return
    names[index], names[to] = names[to], names[index]
    request(
        screen,
        "server.job_queue.post_job",
        {"filenames": names, "reset": True},
        lambda r: _queue_got(r, done),
    )


def queue_start(screen):
    """Start the next job (the user confirmed the plate is clear)."""
    if wait_for_update(screen):
        return
    request(screen, "server.job_queue.start", {}, lambda r: _queue_got(r, None))


def thumbnail(panel, filename, size, image):
    """Fill a Gtk.Image with the file's thumbnail asynchronously (placeholder until loaded)."""

    def done(pixbuf):
        if pixbuf is not None and image.get_parent() is not None:
            image.set_from_pixbuf(pixbuf)
        return False

    files = panel._files
    if not files.has_thumbnail(filename):
        if files.file_metadata_exists(filename):
            return  # metadata loaded, the file just has no thumbnail: keep the placeholder
        # Upstream fetches file metadata (thumbnail paths) asynchronously: wait for it to arrive
        _thumb_waiting.setdefault(filename, []).append((panel, size, image))
        if _thumb_metadata_arrived not in files.callbacks:  # callbacks are cleared on reconnect
            files.add_callback(_thumb_metadata_arrived)
        if filename not in files.files:
            files.request_metadata(filename)
        return
    try:
        panel.load_image_async(filename, size, size, callback=done)
    except Exception as e:
        logging.debug(f"StarStack: thumbnail failed for {filename}: {e}")


_thumb_waiting = {}  # filename -> [(panel, size, Gtk.Image)] waiting for metadata


def _thumb_metadata_arrived(action, data):
    if action != "modify_file":
        return
    filename = (data.get("item") or {}).get("path")
    waiting = _thumb_waiting.pop(filename, None)
    if not waiting or not waiting[0][0]._files.has_thumbnail(filename):
        return  # no thumbnail in this file: keep the placeholder icon
    for panel, size, image in waiting:
        if image.get_parent() is not None:  # page still showing this tile
            thumbnail(panel, filename, size, image)


# ---------------------------------------------------------------- starter prints + USB import
# Preloaded test prints live in this folder of the print jobs folder (D-066). Home shows them as
# "Get started" until the printer has a print history or files of its own.
STARTER_DIR = "Starter prints"


def is_starter(path):
    return path.split("/", 1)[0] == STARTER_DIR


def starter_files(files):
    """Starter prints (folder above), else any Benchy on the printer (bench/older installs)."""
    paths = [p for p in files.files if is_starter(p)]
    if not paths:
        paths = [
            p
            for p in files.files
            if "benchy" in p.lower() and not os.path.basename(p).startswith("ss_bench")
        ]
    return sorted(paths, key=lambda p: ("benchy" not in p.lower(), p.lower()))


_usb_cache = {"mtime": None, "data": {}}


def usb_import_path(files):
    return os.path.join(files.gcodes_path or "", ".starstack", "usb_import.json")


def usb_import(files):
    """Last USB stick import written by klipper-ui tools/usb_import.py ({} if none)."""
    path = usb_import_path(files)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if mtime != _usb_cache["mtime"]:
        try:
            with open(path, encoding="utf-8") as f:
                _usb_cache["data"] = json.load(f)
        except (OSError, ValueError) as e:
            logging.warning(f"StarStack: can't read {path}: {e}")
            _usb_cache["data"] = {}
        _usb_cache["mtime"] = mtime
    return _usb_cache["data"]


def pretty_name(filename):
    base = os.path.splitext(os.path.basename(filename or ""))[0]
    for sep in ("_PLA", "_PETG", "_TPU", "_ABS", "_ASA"):
        if sep in base:
            base = base.split(sep)[0]
    base = base.replace("(1)", "").replace("_", " ").replace("-", " ").strip()
    return base[:1].upper() + base[1:] if base else filename


def pretty_object(name, index=None):
    """Klipper upper-cases object names (Orca: PART.STL_ID_0_COPY_1) → 'Part (2)'."""
    base = (name or "").split(".STL")[0].split(".3MF")[0].split(".OBJ")[0]
    base = base.replace("_", " ").replace("-", " ").strip().lower()
    base = base[:1].upper() + base[1:]
    return f"{base} ({index + 1})" if index is not None else base


def scan_color_changes(path, start=None, end=None):
    """Find color changes (M600/M601/PAUSE lines) in a G-code file. Runs in a worker thread.
    Returns {"changes": [byte offsets], "m73": [(offset, remaining_min)]}."""
    changes, m73 = [], []
    try:
        with open(path, "rb") as f:
            if start:
                f.seek(start)
            off = f.tell()
            for line in f:
                s = line.lstrip()
                if s[:1] in (b"M", b"P"):
                    if s.startswith((b"M600", b"M601", b"PAUSE")):
                        changes.append(off)
                    elif s.startswith(b"M73 ") and b" R" in s:
                        try:
                            m73.append((off, int(s.split(b" R")[1].split()[0])))
                        except (ValueError, IndexError):
                            pass
                off += len(line)
                if end and off > end:
                    break
    except OSError as e:
        logging.debug(f"StarStack: color scan failed: {e}")
    return {"changes": changes, "m73": m73}


def fmt_duration(seconds):
    if not seconds:
        return "–"
    seconds = int(seconds)
    h, m = seconds // 3600, (seconds % 3600) // 60
    return f"{h} h {m} min" if h else f"{max(m, 1)} min"


# ---------------------------------------------------------------- widget helpers
def label(text, css=None, xalign=0.0, wrap=False, ellipsize=False, lines=0):
    lbl = Gtk.Label(label=text, xalign=xalign)
    if lines:
        lbl.set_lines(lines)
        wrap = ellipsize = True
    if wrap:
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if ellipsize:
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
    for c in (css or "").split():
        lbl.get_style_context().add_class(c)
    return lbl


def button(text=None, sub=None, css="ss-btn", image=None, gtk=None, img_size=28, vertical=True):
    """Flat StarStack button: optional icon, main text and a small sub line."""
    b = Gtk.Button(can_focus=False, hexpand=True)
    box = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
        spacing=2 if vertical else 8,
        halign=Gtk.Align.CENTER,
        valign=Gtk.Align.CENTER,
    )
    if image and gtk:
        box.add(gtk.Image(image, img_size, img_size))
    if text is not None:
        box.add(label(text, "ss-btn-text", xalign=0.5))
    if sub is not None:
        box.add(label(sub, "ss-btn-sub", xalign=0.5))
    b.add(box)
    for c in css.split():
        b.get_style_context().add_class(c)
    return b


def set_button_text(b, text=None, sub=None):
    labels = [w for w in b.get_child().get_children() if isinstance(w, Gtk.Label)]
    if text is not None and labels:
        labels[0].set_text(text)
    if sub is not None and len(labels) > 1:
        labels[1].set_text(sub)


def set_class(widget, css, on):
    ctx = widget.get_style_context()
    if on and not ctx.has_class(css):
        ctx.add_class(css)
    elif not on and ctx.has_class(css):
        ctx.remove_class(css)


def debounce(owner, attr, ms, fn):
    """Run fn once, ms after the last call (used to redraw when file metadata trickles in)."""
    from gi.repository import GLib

    if getattr(owner, attr, None):
        GLib.source_remove(getattr(owner, attr))

    def run():
        setattr(owner, attr, None)
        fn()
        return False

    setattr(owner, attr, GLib.timeout_add(ms, run))


def section(text):
    return label(text.upper(), "ss-section")


# Row heights from style.css (button.ss-row 44 px, ss-row-tall 54 px, .ss-section label), used by
# Pager to decide what fits on a page before the rows are on screen.
ROW_HEIGHTS = {"row": 44, "tall": 54, "obj": 36, "section": 14, "text": 18}


class Pager:
    """A list shown one page at a time with ‹ Page x / y › arrows, like the Print page.
    Used instead of scrolling: drag-scrolling is unreliable on the resistive TFT (D-064).
    rows: list of (widget, kind) with kind in ROW_HEIGHTS. The page size follows the space
    the list actually gets on screen, so nothing is cut off."""

    def __init__(self, spacing=6, compact=False):
        self.spacing = spacing
        self.compact = compact  # narrow column: small arrows and "1 / 2" instead of "Page 1 / 2"
        self.rows = []
        self.page = 0
        self.height = 0
        self.want_row = None  # show_row() before the first measurement: applied on render
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        # The list is an overlay so it adds nothing to the area's minimum height: otherwise a list
        # taller than the free space stretches the area, the area then measures as that tall, and
        # the page overflows into a scroll bar (4 queued jobs). Now the area is the free space only.
        self.area = Gtk.Overlay(vexpand=True)
        self.area.add(Gtk.Box())
        self.area.connect("size-allocate", self._allocated)
        self.list = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=spacing, valign=Gtk.Align.START
        )
        self.area.add_overlay(self.list)
        self.box.pack_start(self.area, True, True, 0)
        self.foot = Gtk.Box(spacing=8)
        css = "ss-btn ss-btn-outline ss-btn-pager" + (" ss-btn-pager-sm" if compact else "")
        self.prev = button("‹", css=css)
        self.prev.set_hexpand(False)
        self.prev.connect("clicked", self.turn, -1)
        self.next = button("›", css=css)
        self.next.set_hexpand(False)
        self.next.connect("clicked", self.turn, 1)
        self.note = label("", "ss-muted", xalign=0.5)
        self.foot.pack_start(self.prev, False, False, 0)
        self.foot.pack_start(self.note, True, True, 0)
        self.foot.pack_end(self.next, False, False, 0)
        self.box.pack_end(self.foot, False, False, 0)
        self.foot.set_no_show_all(True)  # only shown when there is more than one page

    def set_rows(self, rows, reset=False):
        self.rows = rows
        if reset:
            self.page = 0
        self.render()

    FOOT = 48  # arrow bar (40 px buttons) + the 8 px gap above it

    def pages(self):
        """Split rows into pages that fit the measured height. Nothing until measured: showing the
        whole list first would make the content guard measure the full list, not the screen.
        More than one page: the arrow bar takes FOOT px, so split again with less room."""
        if self.height <= 0:
            return [[]]
        pages = self._split(self.height)
        if len(pages) > 1:
            pages = self._split(self.height - self.FOOT)
        return pages

    def _split(self, budget):
        pages, cur, used = [], [], 0
        for widget, kind in self.rows:
            h = ROW_HEIGHTS.get(kind, 44) + (self.spacing if cur else 0)
            if cur and used + h > budget:
                if cur[-1][1] == "section":  # don't leave a heading alone at the bottom
                    pages.append(cur[:-1])
                    cur, used = [cur[-1]], ROW_HEIGHTS["section"]
                    h = ROW_HEIGHTS.get(kind, 44) + self.spacing
                else:
                    pages.append(cur)
                    cur, used = [], 0
                    h = ROW_HEIGHTS.get(kind, 44)
            cur.append((widget, kind))
            used += h
        pages.append(cur)
        return pages

    def render(self):
        pages = self.pages()
        if self.want_row is not None and self.height > 0:
            seen = 0
            for n, pg in enumerate(pages):
                seen += len(pg)
                if self.want_row < seen:
                    self.page = n
                    break
            self.want_row = None
        self.page = max(0, min(self.page, len(pages) - 1))
        for c in self.list.get_children():
            self.list.remove(c)
        for widget, _kind in pages[self.page]:
            self.list.add(widget)
        many = len(pages) > 1
        if many:
            for c in self.foot.get_children():  # show_all() skips no_show_all widgets
                c.show_all()
        self.foot.set_visible(many)
        count = f"{self.page + 1} / {len(pages)}"
        self.note.set_text(count if self.compact else _("Page") + f" {count}")
        self.prev.set_sensitive(self.page > 0)
        self.next.set_sensitive(self.page < len(pages) - 1)
        self.list.show_all()

    def turn(self, widget, d):
        self.page += d
        self.render()

    def show_row(self, index):
        """Go to the page that holds rows[index] (e.g. a part tapped on the bed map)."""
        if self.height <= 0:
            self.want_row = index
            return
        seen = 0
        for n, page in enumerate(self.pages()):
            seen += len(page)
            if index < seen:
                if n != self.page:
                    self.page = n
                    self.render()
                return

    def _allocated(self, widget, alloc):
        # Measure only while the arrow bar is hidden: that is the full space, and pages() takes the
        # bar's FOOT off itself when it needs one.
        if self.foot.get_visible():
            return
        if alloc.height != self.height:
            self.height = alloc.height
            GLib.idle_add(self._rerender)

    def _rerender(self):
        self.render()
        return False


def row(name, note="", cb=None, sensitive=True, css_note="ss-muted"):
    """Full-width settings row: name left, small note right (ss-row, 44 px)."""
    b = Gtk.Button(can_focus=False, hexpand=True)
    box = Gtk.Box(spacing=8)
    box.pack_start(label(name, "ss-row-title", ellipsize=True), True, True, 0)
    box.pack_end(label(note, css_note, xalign=1.0), False, False, 0)
    b.add(box)
    b.get_style_context().add_class("ss-btn")
    b.get_style_context().add_class("ss-row")
    b.set_sensitive(sensitive)
    if cb:
        b.connect("clicked", lambda w: cb())
    return b


def row2(name, sub, cb=None, sensitive=True):
    """Two-line row (ss-row-tall, 54 px): name, and a smaller line under it. kind "tall"."""
    b = Gtk.Button(can_focus=False, hexpand=True)
    txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
    txt.add(label(name, "ss-row-title", ellipsize=True))
    if sub:
        txt.add(label(sub, "ss-btn-sub", ellipsize=True))
    b.add(txt)
    for c in ("ss-btn", "ss-row", "ss-row-tall"):
        b.get_style_context().add_class(c)
    b.set_sensitive(sensitive)
    if cb:
        b.connect("clicked", lambda w: cb())
    return b


def switch_row(name, sub, on, cb):
    """Row with the ON/OFF pill (same look as Settings › Advanced mode). cb() on tap."""
    b = Gtk.Button(can_focus=False, hexpand=True)
    box = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
    txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
    txt.add(label(name, "ss-row-title"))
    if sub:
        txt.add(label(sub, "ss-btn-sub", ellipsize=True))
    box.pack_start(txt, True, True, 0)
    track = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
    track.set_size_request(56, 28)
    track.get_style_context().add_class("ss-switch-on" if on else "ss-switch-off")
    state = label(_("ON") if on else _("OFF"), "ss-switch-text", xalign=0.5)
    state.set_halign(Gtk.Align.CENTER)
    state.set_valign(Gtk.Align.CENTER)
    track.set_center_widget(state)
    box.pack_end(track, False, False, 0)
    b.add(box)
    for c in ("ss-btn", "ss-row", "ss-row-tall" if sub else "ss-row"):
        b.get_style_context().add_class(c)
    b.connect("clicked", lambda w: cb())
    return b


def choose(screen, title, options, current, on_pick):
    """Pick one of [(value, label)] on its own page (pages with arrows). on_pick(value)."""
    _push(
        screen,
        "ss_choose",
        ss_title=title,
        ss_options=options,
        ss_current=current,
        ss_on_pick=on_pick,
    )


def list_page(title):
    """Page with a title and a Pager under it: returns (page, pager)."""
    page = page_box(spacing=6)
    page.pack_start(label(title, "ss-page-title"), False, False, 0)
    pager = Pager()
    page.pack_start(pager.box, True, True, 0)
    return page, pager


def page_box(spacing=8):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, hexpand=True, vexpand=True)
    box.get_style_context().add_class("ss-page")
    return box


def grid(columns, spacing=6):
    g = Gtk.Grid(column_homogeneous=True, column_spacing=spacing, row_spacing=spacing, hexpand=True)
    g.ss_columns = columns
    return g


def grid_add(g, widgets):
    for i, w in enumerate(widgets):
        g.attach(w, i % g.ss_columns, i // g.ss_columns, 1, 1)


# ---------------------------------------------------------------- in-content dialogs
def _push(screen, panel, **kwargs):
    """Show one of our pop-up panels inside the content area (the rail stays visible)."""
    if screen._cur_panels and screen._cur_panels[-1] == panel:
        screen._menu_go_back()
    if panel in screen.panels:
        screen.panels_reinit = list(set(getattr(screen, "panels_reinit", []) + [panel]))
    screen.show_panel(panel, **kwargs)


def confirm(
    screen,
    title,
    body,
    yes_label,
    on_yes,
    kind="primary",
    no_label=None,
    alt_label=None,
    on_alt=None,
):
    """kind: primary | danger | warning. alt_label/on_alt: optional third (outline) button."""
    _push(
        screen,
        "ss_dialog",
        ss_title=title,
        ss_body=body,
        ss_yes=yes_label,
        ss_no=no_label or _("Go back"),
        ss_on_yes=on_yes,
        ss_kind=kind,
        ss_alt=alt_label,
        ss_on_alt=on_alt,
    )


def info(screen, title, body):
    _push(
        screen,
        "ss_dialog",
        ss_title=title,
        ss_body=body,
        ss_yes=None,
        ss_no=_("Close"),
        ss_on_yes=None,
        ss_kind="primary",
    )


POPUPS = (
    "ss_dialog",
    "ss_adjust",
    "ss_cancel_object",
    "ss_filament",
    "ss_prompt",
    "ss_usb",
    "ss_choose",
)


def close_dialog(screen):
    if screen._cur_panels and screen._cur_panels[-1] in POPUPS:
        screen._menu_go_back()


class UpdateDialog:
    """Replaces upstream's full-screen update dialog (hook #65). base_panel.py drives it through the
    same few Gtk.Dialog calls; panels/ss_updating.py shows its widgets beside the rail."""

    def __init__(self, base):
        self.scroll = base.labels["update_scroll"]
        self.log = base.labels["update_progress"]
        self.log.set_ellipsize(Pango.EllipsizeMode.NONE)
        self.log.set_line_wrap(True)
        self.log.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.log.set_xalign(0)
        self.log.get_style_context().add_class("ss-dialog-body")
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.title = label(_("Updating…"), "ss-dialog-title")
        self.note = label(
            _("Don't switch the printer off until it's finished."), "ss-dialog-body", wrap=True
        )
        self.close = button(_("Close"), css="ss-btn ss-btn-primary ss-btn-lg")
        self.close.connect("clicked", lambda w: base.close_update_dialog(force=True))
        self.close.show_all()
        self.close.hide()
        self.close.set_no_show_all(True)  # shown when done, or by close_blocked after 300 s
        self._close_blocked = True

    @property
    def close_blocked(self):
        return self._close_blocked

    @close_blocked.setter
    def close_blocked(self, blocked):
        self._close_blocked = blocked
        self.close.set_visible(not blocked)

    def set_response_sensitive(self, response, done):
        """Upstream enables its Finish button when Moonraker says the update is complete."""
        failed = "Error" in self.log.get_text()
        self.title.set_text(_("Update failed") if failed else _("Update finished"))
        self.note.hide()
        self.note.set_no_show_all(True)

    def get_widget_for_response(self, response):
        return self.close

    def destroy(self):
        pass  # the widgets go with the page


def show_update_page(screen):
    """Open the update progress, unless something that must stay on top is open: the STOP question,
    another pop-up, a stopped or starting printer, the first setup. The rail calls this again on
    every page change, so it opens (or comes back after a Klipper restart) once that closes. Any
    other page opened over it (title bar temperatures, a macro) closes again: with the rail icons
    off there would be no way back to its Close button."""
    pages = screen._cur_panels
    if (
        screen.state.updating
        and screen.base_panel.update_dialog is not None
        and pages
        and pages[-1] not in (*POPUPS, "ss_stopped", "ss_starting")
        and "ss_setup" not in pages
        and pages[-1] != "ss_updating"
    ):
        if "ss_updating" in pages:
            screen._menu_go_back()  # one page; the rail calls this again if there are more
        else:
            screen.remove_keyboard()
            _push(screen, "ss_updating")
    return False  # also used as a GLib idle callback


def adjust(screen, **kwargs):
    _push(screen, "ss_adjust", **kwargs)


def file_material(screen, filename):
    """PLA / PETG / TPU from the file's slicer metadata (e.g. "PETG;PETG" → "PETG"), else None."""
    meta = screen.files.get_file_info(filename) or {}
    kind = (meta.get("filament_type") or "").split(";")[0].strip().upper()
    if kind == "PET":  # Orca's generic PETG preset says "PET" (klipper-ui D-113)
        kind = "PETG"
    return next((m for m in MATERIALS if kind.startswith(m)), None)


def bed_clear_then_print(screen, filename, after_print=False):
    """Every Print button: filament check (klipper-ui D-090), then "Print <name>?" (D-126).
    after_print: Print again / retry after an error, where the last part is still on the bed:
    ask "Is the bed clear?" instead (user, D-124)."""
    query_loaded_material(
        screen, lambda loaded: _check_filament(screen, filename, loaded, after_print)
    )


def _set_loaded(screen, material):
    gcode(screen, f"SAVE_VARIABLE VARIABLE=loaded_material VALUE='\"{material}\"'")


def _check_filament(screen, filename, loaded, after_print=False):
    want = file_material(screen, filename)
    again = lambda: bed_clear_then_print(screen, filename, after_print)  # noqa: E731  re-check
    if not loaded:

        def picked(material):
            _set_loaded(screen, material)
            _check_filament(screen, filename, material, after_print)

        confirm(
            screen,
            _("No filament loaded"),
            _("Load filament before printing, or tell the printer which one is already in.")
            + (f"\n{pretty_name(filename)}: {want}" if want else ""),
            _("Load filament"),
            lambda: _push(screen, "ss_filament", ss_mode="load", ss_then=again),
            no_label=_("Go back"),
            alt_label=_("It's loaded"),
            on_alt=lambda: choose(
                screen,
                _("Which filament is loaded?"),
                [(m, m) for m in MATERIALS],
                want,
                picked,
            ),
        )
    elif want and want != loaded:
        confirm(
            screen,
            _("Different filament loaded"),
            _("This file is for") + f" {want}, " + _("but") + f" {loaded} " + _("is loaded."),
            _("Print anyway"),
            # tell PRINT_START too, so it doesn't ask again (klipper-ui D-106)
            lambda: (
                gcode(screen, f"ACCEPT_MATERIAL MATERIAL={want}"),
                _bed_clear(screen, filename, after_print),
            ),
            kind="warning",
            no_label=_("Go back"),
            alt_label=_("Change filament"),
            on_alt=lambda: _push(
                screen,
                "ss_filament",
                ss_mode="unload",
                ss_material=loaded,
                ss_then=lambda: _push(screen, "ss_filament", ss_mode="load", ss_then=again),
            ),
        )
    else:
        _bed_clear(screen, filename, after_print)


def wait_for_update(screen):
    """True (and says so) during an update: it restarts Klipper, which would end a new print."""
    if screen.state.updating:
        screen.show_popup_message(_("Wait until the update is finished"), 1)
    return screen.state.updating


def start_print(screen, filename):
    if not wait_for_update(screen):
        screen._ws.api.print_start(filename)


def _bed_clear(screen, filename, after_print=False):
    # a file picked by hand: just "Print". The plate-clear question is only for queued jobs and
    # for Print again / retry, where the last part is still on the bed (user, D-124)
    if after_print:
        confirm(
            screen,
            _("Is the bed clear?"),
            _("Remove the last print from the bed before starting")
            + f"\n{pretty_name(filename)}.\n"
            + _("Printing on top of a part can damage the nozzle."),
            _("Bed is clear, print"),
            lambda: start_print(screen, filename),
            no_label=_("Not yet"),
        )
        return
    secs = (screen.files.get_file_info(filename) or {}).get("estimated_time")
    confirm(
        screen,
        _("Print") + f" {pretty_name(filename)}?",  # the file's name, not "this file" (user, D-126)
        " · ".join(x for x in (file_material(screen, filename), fmt_duration(secs)) if x),
        _("Print"),
        lambda: start_print(screen, filename),
        no_label=_("Go back"),
    )


def ask_estop(screen):
    if not get_setting("confirm_estop", True):  # Screen & language › Confirm emergency stop
        screen._ws.api.emergency_stop()
        return
    confirm(
        screen,
        _("Emergency stop?"),
        _("Stops everything immediately: heaters, motors and any print.")
        + "\n"
        + _("The print can't be resumed. Use this only if something is wrong."),
        _("STOP NOW"),
        screen._ws.api.emergency_stop,
        kind="danger",
    )


# ---------------------------------------------------------------- start of print / cancel (D-089)
# PRINT_START (klipper-ui macros) heats with the file paused, so cancel works at once. Files sliced
# with the old start G-code still wait in M190/M109, and Klipper runs nothing else (not even the
# cancel) until the heater is at temperature. Backstop: if a cancel hasn't started 3 s after the tap
# and a heater is still on and away from its target (= a heat wait), emergency stop, then restart.
# A normal cancel turns the heaters off as its first step, so this never fires once it is running.
# 8 s, below target by more than 5°C and still warming since the tap (D-117): a normal mid-print
# cancel parks first and can be a few degrees off after a layer temperature change; that is not a
# heat wait and must not be e-stopped.
CANCEL_BACKSTOP_S = 8
HEAT_WAIT_MARGIN = 5
_cancel = {"since": None, "estop_at": None, "temps": {}}


def cancel_estop_recent(seconds=30):
    """The last shutdown was this backstop, not the STOP button: the stopped screen says
    "Print canceled" instead of looking like an error (klipper-ui D-116)."""
    at = _cancel["estop_at"]
    return at is not None and time.monotonic() - at < seconds


def start_stage(printer):
    """PRINT_START's current step ('' when not starting): bed, nozzle, prep, cool, mesh, final."""
    if printer is None:
        return ""
    return printer.get_stat("gcode_macro PRINT_START", "stage") or ""


def canceling():
    return _cancel["since"] is not None


def heater_temps(printer):
    return {
        dev: printer.get_stat(dev, "temperature") or 0
        for dev in ["heater_bed"] + list(printer.get_tools())
    }


def heat_wait_blocking(printer, temps_at_tap=None):
    """True if Klipper is most likely stuck in an M190/M109 wait of an old-style file: a heater
    well below its target and still warming up since the cancel was tapped."""
    if printer.state != "printing" or start_stage(printer):
        return False
    for dev in ["heater_bed"] + list(printer.get_tools()):
        target = printer.get_stat(dev, "target") or 0
        temp = printer.get_stat(dev, "temperature") or 0
        warming = temps_at_tap is None or temp > temps_at_tap.get(dev, temp)
        if target > 0 and target - temp > HEAT_WAIT_MARGIN and warming:
            return True
    return False


def cancel_print(screen):
    started = time.monotonic()
    _cancel["since"] = started
    _cancel["temps"] = heater_temps(screen.printer) if screen.printer else {}
    screen._ws.api.print_cancel()

    def restart():
        screen._ws.api.restart_firmware()
        return False

    def check():
        if _cancel["since"] != started:
            return False
        p = screen.printer
        waited = time.monotonic() - started
        if p is None or p.state not in ("printing", "paused") or waited > 120:
            _cancel["since"] = None
            return False
        if waited >= CANCEL_BACKSTOP_S and heat_wait_blocking(p, _cancel["temps"]):
            logging.warning("StarStack: cancel stuck behind a heater wait: e-stop + restart")
            _cancel["since"] = None
            _cancel["estop_at"] = time.monotonic()
            screen._ws.api.emergency_stop()
            GLib.timeout_add_seconds(2, restart)
            return False
        return True

    GLib.timeout_add(500, check)


# ---------------------------------------------------------------- the rail
class StarStackRail:
    """Replaces the stock action bar: 4 page buttons + STOP (always present, D-036)."""

    NAV = (
        ("ss_home", "main", "Home"),
        ("ss_print", "files", "Print"),
        ("ss_controls", "fine-tune", "Controls"),
        ("ss_settings", "settings", "Settings"),
    )

    def __init__(self, base):
        self.base = base
        self.screen = base._screen
        gtk = base._gtk
        bar = base.action_bar
        for child in bar.get_children():
            bar.remove(child)
        bar.set_size_request(64, -1)
        bar.set_spacing(0)
        bar.set_homogeneous(True)  # 5 equal slots down the rail: icons evenly spaced
        bar.get_style_context().add_class("ss-rail")
        size = 24
        self.nav = {}

        def slot(button, w, h):
            button.set_size_request(w, h)
            button.set_halign(Gtk.Align.CENTER)
            button.set_valign(Gtk.Align.CENTER)
            box = Gtk.Box(vexpand=True)
            box.set_center_widget(button)
            bar.pack_start(box, True, True, 0)

        for page, icon, name in self.NAV:
            b = Gtk.Button(can_focus=False)
            b.set_name(icon)
            img = gtk.Image(icon, size, size)
            img.set_halign(Gtk.Align.CENTER)
            img.set_valign(Gtk.Align.CENTER)
            b.add(img)
            b.set_tooltip_text(name)
            b.get_style_context().add_class("ss-rail-btn")
            b.connect("clicked", self.go, page)
            b.connect("clicked", self.screen.remove_keyboard)
            slot(b, 48, 44)
            # hidden during the first power-up setup (on_panel). no_show_all also keeps show_all()
            # away from the icon inside, so show it here
            img.show()
            b.set_no_show_all(True)
            self.nav[page] = b
        self.stop = Gtk.Button(can_focus=False)
        stop_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=1,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER,
        )
        stop_img = gtk.Image("emergency", 20, 20)
        stop_img.set_halign(Gtk.Align.CENTER)
        stop_box.pack_start(stop_img, False, False, 0)
        stop_box.pack_start(label(_("STOP"), "ss-stop-text", xalign=0.5), False, False, 0)
        self.stop.add(stop_box)
        self.stop.get_style_context().add_class("ss-stop")
        self.stop.connect("clicked", lambda *a: ask_estop(self.screen))
        slot(self.stop, 52, 52)
        self.update_stop()
        self._contain_content(base)
        self.usb_seen = None  # mtime of the last USB import we already announced
        GLib.timeout_add_seconds(2, self._usb_check)
        from ks_includes import starstack_devtools  # bench-only, inactive without ~/.starstack_dev

        starstack_devtools.start(self.screen)

    def _usb_check(self):
        """A USB stick import finished (klipper-ui usb/): show what was copied (D-065)."""
        files = self.screen.files
        if files is None or not files.gcodes_path or self.screen.state.updating:
            return True
        try:
            mtime = os.path.getmtime(usb_import_path(files))
        except OSError:
            mtime = 0
        if self.usb_seen is None:  # first look after start: don't announce an old import
            self.usb_seen = mtime
            return True
        if mtime != self.usb_seen:
            self.usb_seen = mtime
            report = usb_import(files)
            if report and time.time() - report.get("time", 0) < 300:
                _push(self.screen, "ss_usb", ss_report=report)
        return True

    @staticmethod
    def _contain_content(base):
        """SAFETY: wrap the page area in a scroller so no page can make the window taller than
        the screen (which would push STOP off the bottom). A too-tall page scrolls instead."""
        grid = base.main_grid
        if base.content.get_parent() is not grid:
            return
        left = grid.child_get_property(base.content, "left-attach")
        top = grid.child_get_property(base.content, "top-attach")
        grid.remove(base.content)
        scroller = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_propagate_natural_height(False)
        scroller.get_style_context().add_class("ss-content-guard")
        scroller.add(base.content)
        grid.attach(scroller, left, top, 1, 1)
        scroller.show_all()

    @staticmethod
    def uncontain_content(base):
        """Undo _contain_content so upstream's _reconfigure_main_grid can remove/re-attach
        base.content directly (hook #7). The scroller wraps content in an automatic Viewport."""
        viewport = base.content.get_parent()
        if viewport is None or viewport is base.main_grid:
            return
        scroller = viewport.get_parent() if isinstance(viewport, Gtk.Viewport) else viewport
        viewport.remove(base.content)
        if scroller.get_parent() is base.main_grid:
            base.main_grid.remove(scroller)
        # upstream removes content from main_grid next; give it something to remove
        base.main_grid.attach(base.content, 1, 1, 1, 1)

    def after_grid_rebuild(self, base):
        """Hook #7: upstream rebuilt the grid with its own action-bar size; restore the rail
        width and the STOP-safety content guard."""
        base.action_bar.set_size_request(64, -1)
        self._contain_content(base)

    def setup_panel(self, panel_name=None):
        """The first power-up setup panel while it (or a page it opened) shows, else None."""
        if "ss_setup" in self.screen._cur_panels or panel_name == "ss_setup":
            return self.screen.panels.get("ss_setup")
        return None

    def go(self, widget, page):
        if self.setup_panel():  # setup: the icons are only shown, not tappable (user)
            return
        if (
            self.screen._cur_panels
            and self.screen._cur_panels[0] == page
            and len(self.screen._cur_panels) == 1
        ):
            return
        self.screen.show_panel(page, remove_all=True)

    def on_panel(self, panel_name):
        root = self.screen._cur_panels[0] if self.screen._cur_panels else panel_name
        ready = self.screen.printer is not None and self.screen.printer.state not in (
            "disconnected",
            "startup",
            "shutdown",
            "error",
            None,
        )
        if self.screen.state.updating:  # no way to start a print in the middle of an update
            ready = False
            GLib.idle_add(show_update_page, self.screen)
        # the setup (and the pages it opens) shows STOP only: no way out of a running self-check
        # with no way back in (user, klipper-ui D-137)
        # From its tour on, the icons show again (not tappable, see go()) and the tour highlights
        # the one it explains.
        setup = self.setup_panel(panel_name)
        for page, b in self.nav.items():
            on = setup.rail_mark == page if setup else page == root
            set_class(b, "ss-rail-active", on)
            b.set_sensitive(ready)
            b.set_visible(not setup or setup.rail_show)
        self.update_stop()

    def update_stop(self):
        p = self.screen.printer
        active = False
        if p is not None and p.state not in ("disconnected", "startup", "shutdown", "error", None):
            heaters = [h for h in p.get_temp_devices() if p.device_has_target(h)]
            hot = any((p.get_stat(h, "target") or 0) > 0 for h in heaters)
            busy = p.get_stat("idle_timeout", "state") == "Printing"
            active = is_printing(p) or hot or busy
        set_class(self.stop, "ss-stop-active", active)
        set_class(self.stop, "ss-stop-idle", not active)

    def process_update(self, action, data):
        if action == "notify_status_update":
            self.update_stop()
