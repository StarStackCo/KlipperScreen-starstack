# STARSTACK-ADDED: checks for ks_includes/ss_fault.py (FORK_CHANGES.md #62)
# Run: python tools/starstack/test_ss_fault.py
import builtins
import os
import sys

builtins._ = lambda s: s  # KlipperScreen installs gettext's _ at start-up
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from ks_includes import ss_fault as f  # noqa: E402

CALM = [210.0 + (i % 2) * 0.4 for i in range(40)]

# Real nozzle readings (S1 klippy.log Stats lines, 1 s apart, target 245) before two shutdowns,
# 2026-11-16
ADC_RUN = [
    242.5,
    242.7,
    243.2,
    242.4,
    243.4,
    243.2,
    243.1,
    218.9,
    284.1,
    283.3,
    249.7,
    243.0,
    273.6,
    261.5,
    272.6,
    265.5,
    310.8,
]  # then "MCU shutdown: ADC out of range"
HEATING_RUN = [
    245.3,
    245.5,
    245.3,
    245.2,
    245.3,
    244.9,
    245.4,
    243.5,
    225.6,
    222.0,
    240.5,
    240.4,
    238.5,
    237.6,
    227.4,
    227.0,
    230.2,
    234.9,
    234.3,
    234.7,
    218.5,
    235.8,
    238.7,
    239.0,
    233.3,
    234.6,
    234.2,
]  # then "Heater extruder not heating at expected rate"


def store(temps, dev="extruder"):
    return {dev: {"temperatures": temps}}


def test_real_adc_shutdown():
    assert f.find_swings(ADC_RUN, 10) == (7, 218.9, 284.1, 1), f.find_swings(ADC_RUN, 10)
    text = f.likely_cause("MCU 'mcu' shutdown: ADC out of range", store(ADC_RUN))
    assert "loose or broken sensor wire" in text and "jumped 7 times" in text
    assert "wrong reading went out of range" in text


def test_real_verify_heater_shutdown():
    text = f.likely_cause("Heater extruder not heating at expected rate", store(HEATING_RUN))
    assert "jumped 5 times" in text and "full power" in text


def test_single_spike_and_back():
    t = CALM + [233.0, 210.2] + CALM[:3]
    assert f.find_swings(t, 10)[0] == 2
    assert "jumped 2 times" in f.likely_cause("", store(t))


def test_normal_heating_is_not_a_swing():
    t = [20 + 3 * i for i in range(60)]  # 3 °C/s warm-up
    assert f.find_swings(t, 10) is None
    text = f.likely_cause("Heater extruder not heating at expected rate", store(t))
    assert text.startswith("Likely cause: the heater did not warm")


def test_old_swing_ignored_and_bed_threshold():
    assert f.find_swings([233.0, 210.0] + CALM * 3, 10) is None  # more than a minute ago
    assert f.find_swings([60.0] * 30 + [67.0, 60.0], 5)  # 7 °C is impossible for the bed
    assert f.likely_cause("", {}) == "" and f.likely_cause(None, None) == ""


def test_missing_sample_breaks_the_pair():
    assert f.find_swings([200.0, None, 250.0], 10) is None  # 2 s apart, not a 1 s jump
    assert f.find_swings([200.0, 250.0, None], 10) == (
        1,
        200.0,
        250.0,
        2,
    )  # a trailing gap counts as time


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ss_fault ok")
