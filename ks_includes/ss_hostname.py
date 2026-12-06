# STARSTACK-ADDED: printer name, for the setup's optional name step (FORK_CHANGES.md #61,
# klipper-ui D-NEW hostnames).
# The default name is starstack-s1 (reached as starstack-s1.local); a second S1 on the same network
# clashes, so setup offers starstack-s1-<name>. Renaming needs install.sh's polkit rule (hostname1
# and restarting avahi-daemon, no password); without it the calls fail and setup carries on.
import logging
import random
import re
import socket
import struct
import subprocess
import threading
import time

from gi.repository import GLib

DEFAULT = "starstack-s1"
MAX_LEN = 63  # one DNS label


def clean(typed):
    """What the user typed -> the part after starstack-s1-: lowercase a-z, 0-9 and single hyphens,
    no hyphen at either end, short enough that the whole name fits in 63 characters."""
    name = re.sub(r"[^a-z0-9]+", "-", typed.strip().lower()).strip("-")
    if name.startswith(DEFAULT + "-"):  # typed the whole name
        name = name[len(DEFAULT) + 1 :]
    if name == DEFAULT:  # typed only the default name: nothing to add
        return ""
    return name[: MAX_LEN - len(DEFAULT) - 1].strip("-")


def full(name):
    return f"{DEFAULT}-{name}" if name else DEFAULT


def _skip_name(data, i):
    while True:
        n = data[i]
        if n == 0:
            return i + 1
        if n & 0xC0 == 0xC0:  # compression pointer: 2 bytes end the name
            return i + 2
        i += 1 + n


def query_packet(host, qid):
    q = b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0"
    return struct.pack("!HHHHHH", qid, 0, 1, 0, 0, 0) + q + struct.pack("!HH", 1, 1)  # A, IN


def answers(data):
    """IPv4 addresses in the A records of a DNS reply (malformed replies give what parsed)."""
    out = []
    try:
        _id, _flags, qd, an, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
        i = 12
        for _ in range(qd):
            i = _skip_name(data, i) + 4
        for _ in range(an):
            i = _skip_name(data, i)
            rtype, _cls, _ttl, rdlen = struct.unpack("!HHIH", data[i : i + 10])
            i += 10
            if rtype == 1 and rdlen == 4:
                out.append(socket.inet_ntoa(data[i : i + 4]))
            i += rdlen
    except (IndexError, struct.error, OSError):  # OSError: A record cut short
        pass
    return out


def who_answers(host, timeout=1.5):
    """Addresses answering host by mDNS (a one-shot legacy unicast query: no avahi-utils on the
    Pi, and nsswitch has no mdns). Errors give [] so the check fails quietly."""
    out = []
    qid = random.randint(1, 0xFFFF)
    deadline = time.monotonic() + timeout  # one deadline: other packets don't extend the wait
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(query_packet(host, qid), ("224.0.0.251", 5353))
            while True:
                s.settimeout(max(0.01, deadline - time.monotonic()))
                data, _addr = s.recvfrom(1500)
                if data[:2] == struct.pack("!H", qid):
                    out += answers(data)
    except OSError:  # socket.timeout ends the wait; no network gives the same empty answer
        pass
    return sorted(set(out))


def check_other(own_ips, on_done):
    """on_done(True) on the GTK thread when another printer answers as starstack-s1.local."""

    def work():
        others = [ip for ip in who_answers(DEFAULT + ".local") if ip not in own_ips]
        if others:
            logging.info(f"StarStack setup: {DEFAULT}.local also answers from {others}")
        GLib.idle_add(on_done, bool(others))

    threading.Thread(target=work, daemon=True).start()


def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        logging.error(f"StarStack setup: {' '.join(cmd)}: {e}")
        return False
    if r.returncode:
        logging.error(f"StarStack setup: {' '.join(cmd)}: {r.stderr.strip()}")
    return r.returncode == 0


def apply(hostname, on_done):
    """Set the hostname, then restart avahi so name.local follows at once. on_done(result) on the
    GTK thread: "ok", "restart" (name set, avahi didn't restart: a reboot finishes it) or "fail"."""

    def work():
        if not _run(["hostnamectl", "--no-ask-password", "set-hostname", hostname]):
            result = "fail"
        elif not _run(["systemctl", "--no-ask-password", "restart", "avahi-daemon.service"]):
            result = "restart"
        else:
            result = "ok"
        GLib.idle_add(on_done, result)

    threading.Thread(target=work, daemon=True).start()
