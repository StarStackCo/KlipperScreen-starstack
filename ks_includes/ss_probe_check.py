# STARSTACK-ADDED: probe check runner (FORK_CHANGES.md #59, klipper-ui D-141)
# Runs klipper-ui's scripts/probe_check.py on the Pi: one Z home with the nozzle mid-bed, then the
# screen asks whether it touched (klipper-ui D-NEW single-home). The script talks to Moonraker
# itself; this starts it, waits off the GTK thread and hands its JSON result back. One run at a
# time; the setup self-check stops it when the check is stopped or left. Used by setup and by
# Settings > Advanced > Probe check.
import json
import logging
import os
import subprocess
import threading

from gi.repository import GLib

from ks_includes import starstack as ss

SCRIPT = os.path.expanduser("~/klipper-ui/scripts/probe_check.py")
# What to fix after a failed check (user, klipper-ui D-141); translated when shown
FAIL_TITLE = "Homing check failed"
FIX = (
    "1. Ensure the nozzle and bed are clean.\n"
    "2. Ensure the toolhead wire is tightly secured at both ends."
)
_proc = None  # the running script, so a second run is refused and Stop can end it


def parse(stdout, stderr=""):
    """The script's last JSON line → {"ok", "reason"}; anything else is a failure."""
    for line in reversed(stdout.splitlines()):
        if line.startswith("{"):
            try:
                r = json.loads(line)
                return {"ok": bool(r.get("ok")), "reason": str(r.get("reason", ""))}
            except ValueError:
                break
    last = (stderr.strip().splitlines() or ["no result from probe_check.py"])[-1]
    return {"ok": False, "reason": last}


def running():
    return _proc is not None and _proc.poll() is None


def stop():
    """End the script: it sends no more G-code (a move already sent still finishes)."""
    if running():
        _proc.terminate()


def run(on_done):
    """One Z home mid-bed. on_done({"ok", "reason"}) on the GTK thread when it has run; the caller
    then asks the user whether the nozzle touched the bed."""
    global _proc
    if running():
        GLib.idle_add(on_done, {"ok": False, "reason": _("A probe check is already running.")})
        return
    if not os.path.exists(SCRIPT):
        GLib.idle_add(on_done, {"ok": False, "reason": "probe_check.py missing: update klipper-ui"})
        return
    proc = _proc = subprocess.Popen(
        ["python3", SCRIPT, "--json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    def work():
        try:
            out, err = proc.communicate(timeout=900)
        except Exception as e:  # timeout: end it, never hang the page
            proc.kill()
            out, err = "", str(e)
        logging.info("probe check output:\n%s%s", out[-3000:], err[-1000:])
        GLib.idle_add(on_done, parse(out, err))

    threading.Thread(target=work, daemon=True).start()


def ask(screen):
    """Settings > Advanced > Probe check: confirm, the home, the did-it-touch question."""
    if ss.is_printing(screen.printer):
        screen.show_popup_message(_("Not while printing."), 2)
        return
    if running():
        screen.show_popup_message(_("A probe check is already running."), 2)
        return

    def go():
        # a short message, not a dialog: the result later must not close whatever is open then
        screen.show_popup_message(_("Probe check running. Watch the nozzle come down."), 3)
        run(lambda r: after(screen, r))

    ss.confirm(
        screen,
        _("Run the probe check?"),
        _(
            "The nozzle heats to 150°C, the printer homes and the nozzle comes down in the "
            "middle of the bed. Keep your hands clear. To stop it, use STOP on the left."
        ),
        _("Run"),
        go,
    )


def after(screen, r):
    if not r["ok"]:
        fail(screen, r["reason"])
        return
    ss.confirm(
        screen,
        _("Did the nozzle touch the bed?"),
        "",
        _("Yes, it touched"),
        lambda: ss.info(screen, "✓ " + _("Probe check passed"), ""),
        no_label=_("Stop"),
        alt_label=_("No"),
        on_alt=lambda: fail(screen, _("The nozzle didn't reach the bed.")),
    )


def fail(screen, reason):
    ss.info(screen, "⚠ " + _(FAIL_TITLE), reason + "\n\n" + _(FIX))
