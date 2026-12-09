"""Write the tempo map (and time signature) as a Standard MIDI File."""

from __future__ import annotations

import struct

from .projectdata import PPQ, Project

SMPTE_RATE_BITS = {24: 0, 25: 1, 30: 3}


def _varlen(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def write_tempo_midi(path: str, project: Project) -> None:
    events = []  # (tick, order, bytes)

    name = b"Tempo map"
    events.append((0, 0, b"\xff\x03" + _varlen(len(name)) + name))

    # SMPTE offset of bar 1 (informational; Pro Tools places the map at the session start)
    f = project.start_frames
    fps = project.fps
    whole = int(f)
    sub = int(round((f - whole) * 100)) % 100
    hh, rem = divmod(whole, fps * 3600)
    mm, rem = divmod(rem, fps * 60)
    ss, fr = divmod(rem, fps)
    rate = 2 if project.drop_frame and fps == 30 else SMPTE_RATE_BITS.get(fps)
    if rate is not None and hh < 24:
        events.append((0, 1, b"\xff\x54\x05" + bytes([(rate << 5) | hh, mm, ss, fr, sub])))

    num, den = project.signature
    den_pow = max(0, den.bit_length() - 1)
    events.append((0, 2, b"\xff\x58\x04" + bytes([num, den_pow, 24, 8])))

    for ev in project.tempo:
        tick = max(0, int(round(ev.tick)))
        usec = int(round(60_000_000 / ev.bpm))
        events.append((tick, 3, b"\xff\x51\x03" + usec.to_bytes(3, "big")))

    events.sort(key=lambda e: (e[0], e[1]))
    body = bytearray()
    last = 0
    for tick, _, data in events:
        body += _varlen(tick - last) + data
        last = tick
    body += b"\x00\xff\x2f\x00"

    with open(path, "wb") as fh:
        fh.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ))
        fh.write(b"MTrk" + struct.pack(">I", len(body)) + bytes(body))
