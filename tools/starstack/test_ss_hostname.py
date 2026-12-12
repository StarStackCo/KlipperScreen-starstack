#!/usr/bin/env python3
# STARSTACK-ADDED: checks ks_includes/ss_hostname.py without a printer (FORK_CHANGES.md #61).
# Usage: python tools/starstack/test_ss_hostname.py   (no GTK needed: GLib is stubbed)
import os
import socket
import struct
import subprocess
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
glib = types.SimpleNamespace(idle_add=lambda fn, *a: fn(*a))
sys.modules["gi"] = types.ModuleType("gi")
sys.modules["gi.repository"] = types.SimpleNamespace(GLib=glib)

from ks_includes import ss_hostname as h  # noqa: E402

# typed name -> hostname label
assert h.clean("Workshop 2") == "workshop-2"
assert h.clean("  --Ünit__B!! ") == "nit-b"
assert h.clean("starstack-s1-lab") == "lab"
assert h.clean("---") == ""
assert h.clean("StarStack S1") == "" and h.clean("starstack-s1") == ""
long = h.full(h.clean("a" * 40 + "-" + "b" * 40))
assert len(long) <= 63 and not long.endswith("-"), long
assert h.full("") == "starstack-s1" and h.full("lab") == "starstack-s1-lab"

# a reply with the question repeated and one compressed A record, then a TXT record
q = h.query_packet("starstack-s1.local", 7)
reply = bytearray(q)
reply[2:8] = struct.pack("!HHH", 0x8400, 1, 2)
reply += b"\xc0\x0c" + struct.pack("!HHIH", 1, 0x8001, 120, 4) + socket.inet_aton("192.168.0.243")
reply += b"\xc0\x0c" + struct.pack("!HHIH", 16, 1, 120, 2) + b"\x01x"
assert h.answers(bytes(reply)) == ["192.168.0.243"], h.answers(bytes(reply))
assert h.answers(bytes(reply[:-9])) == ["192.168.0.243"]  # cut short: what parsed
assert h.answers(b"\x00\x07") == []
assert h.answers(bytes(reply[: len(q) + 13])) == []  # A record with 1 of its 4 address bytes

# check_other leaves this printer's own address out
h.who_answers = lambda host, timeout=1.5: ["192.168.0.243", "192.168.0.50"]
got = []
h.check_other(["192.168.0.243"], got.append)
h.check_other(["192.168.0.243", "192.168.0.50"], got.append)
for _ in range(50):
    if len(got) == 2:
        break
    __import__("time").sleep(0.05)
assert sorted(got) == [False, True], got

# apply: hostname fails -> fail; avahi fails -> restart; both ok -> ok
runs = []


def fake_run(results):
    def run(cmd, **kw):
        runs.append(cmd[0])
        return types.SimpleNamespace(returncode=results.pop(0), stderr="Access denied")

    return run


for codes, want in (([1], "fail"), ([0, 1], "restart"), ([0, 0], "ok")):
    subprocess.run = fake_run(list(codes))
    out = []
    h.threading.Thread = lambda target, daemon: types.SimpleNamespace(start=target)
    h.apply("starstack-s1-lab", out.append)
    assert out == [want], (codes, out)
assert runs == ["hostnamectl", "hostnamectl", "systemctl", "hostnamectl", "systemctl"], runs
print("ss_hostname: all checks passed")
