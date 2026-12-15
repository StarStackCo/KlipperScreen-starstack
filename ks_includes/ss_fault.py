# STARSTACK-ADDED: likely cause of a heater shutdown, for the stopped screen's Details
# (FORK_CHANGES.md #62)
# Klipper only says what it saw ("ADC out of range"). A sensor reading that jumps 10 °C or more in
# one second, over and over, is a loose thermistor wire or connector: no heater can change
# temperature that fast. Moonraker keeps a 1 s temperature history that survives the shutdown, so
# look in it. klippy.log's Stats lines are also 1 s apart, so reading the log would add no
# resolution (checked on the S1, 2026-11-16).
# Pure functions: no GTK, no network. `_` is KlipperScreen's gettext builtin.

# °C between two 1 s samples that the heater itself cannot do. Estimates (a 40 W nozzle heats
# roughly 3 °C/s, the bed roughly 0.5 °C/s), not measured: tune from real shutdowns.
JUMP_C = {"extruder": 10.0, "heater_bed": 5.0}
WINDOW_S = 60  # only swings in the last minute before the stop count


def find_swings(temps, jump, window=WINDOW_S):
    """Sudden changes between two 1 s samples in the last `window` s: (count, from, to of the
    largest, seconds before the stop of the latest), or None. temps is the history, oldest first.
    A missing sample (None) breaks the pair, so two readings further apart than 1 s never count."""
    t = list((temps or [])[-window:])
    swings = [
        (abs(t[i] - t[i - 1]), i)
        for i in range(1, len(t))
        if t[i] is not None and t[i - 1] is not None and abs(t[i] - t[i - 1]) >= jump
    ]
    if not swings:
        return None
    _size, big = max(swings)
    return len(swings), t[big - 1], t[big], len(t) - swings[-1][1]


def likely_cause(msg, store):
    """Plain-language likely cause for Details, or "" when there is nothing useful to add.
    msg: Klipper's shutdown message. store: Moonraker's server.temperature_store result."""
    low = (msg or "").lower()
    best = None  # the heater sensor with the most swings
    for dev, jump in JUMP_C.items():
        ev = find_swings(((store or {}).get(dev) or {}).get("temperatures"), jump)
        if ev and (best is None or ev[0] > best[1][0]):
            best = (dev, jump, ev)
    if best:
        dev, jump, (count, a, b, ago) = best
        name = _("nozzle") if dev == "extruder" else _("bed")
        text = _("Likely cause: a loose or broken sensor wire.") + " "
        text += _(
            "In the last minute the {name} temperature jumped {n} times by {j}°C or more in "
            "1 second, the biggest from {a}°C to {b}°C, the last {ago} s before the stop."
        ).format(name=name, n=count, j=round(jump), a=round(a), b=round(b), ago=ago)
        text += " " + _(
            "A heater cannot change that fast, so the readings were wrong, not the heater."
        )
        if "adc out of range" in low:
            text += " " + _("Klipper stopped because a wrong reading went out of range.")
        elif "not heating at expected rate" in low:
            text += " " + _(
                "A false low reading can keep the heater at full power until Klipper stops it."
            )
        text += "\n" + _(
            "Check the {name} thermistor plug at both ends and look for a cracked or pinched wire. "
            "Wiggle it while watching the temperature in Mainsail: a jump shows the bad spot."
        ).format(name=name)
        return text
    if "adc out of range" in low:
        return _(
            "Likely cause: a heater temperature reading went below its minimum or above its "
            "maximum. Usually a thermistor wire that came loose or broke, or a plug that is not "
            "seated."
        )
    if "not heating at expected rate" in low:
        return _(
            "Likely cause: the heater did not warm up as fast as expected. Check the heater "
            "cartridge wires and plug, and that the thermistor is seated in its block."
        )
    return ""
