"""Read a Logic Pro project (.logicx) directly from its ProjectData file.

No Logic Pro installation is needed. The layout below was worked out by
comparing saves of the same project before and after single edits
(Logic Pro 12.4). See docs/FORMAT.md for the details and for credits to
earlier public research.
"""

from __future__ import annotations

import os
import plistlib
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

MAGIC = b"\x23\x47\xc0\xab"
FILE_HEADER = 24
RECORD_HEADER = 36

PPQ = 960                 # ticks per quarter note
REGION_ORIGIN = 34560     # tick value of bar 1 in arrange placements
TIME_ORIGIN = 38400       # tick value of bar 1 in tempo / automation events
TAIL_TYPE = 0xF1          # first byte of the 16-byte end-of-list marker

EV_AUDIO_REGION = 0x24
EV_MIDI_REGION = 0x20
EV_AUTOMATION = 0x50
EV_TEMPO = 0x60

PARAM_VOLUME = 7
PARAM_PAN = 10

STRIP_TYPES = {0x40: "audio", 0x41: "input", 0x42: "aux", 0x43: "instrument",
               0x44: "output", 0x45: "master", 0x46: "bus"}

# Logic's MetaData.plist FrameRateIndex -> (nominal fps, drop frame, label).
# 1 and 3 are confirmed; the rest follow Logic's internal order and can be
# overridden with --fps.
FRAME_RATES = {
    0: (24, False, "24"),
    1: (25, False, "25"),
    2: (30, True, "30 drop"),
    3: (30, False, "30"),
    4: (30, True, "29.97 drop"),
    5: (30, False, "29.97"),
    6: (24, False, "23.976"),
    7: (50, False, "50"),
    8: (60, True, "59.94 drop"),
    9: (60, False, "59.94"),
    10: (60, True, "60 drop"),
    11: (60, False, "60"),
}
CONFIRMED_FRAME_RATES = {1, 3}


class LogicFormatError(Exception):
    pass


# --------------------------------------------------------------------------
# data model
# --------------------------------------------------------------------------

@dataclass
class Record:
    tag: str
    cls: int
    idx: int
    ordn: int
    payload: bytes
    offset: int

    @property
    def key(self) -> int:
        return self.idx >> 16


@dataclass
class Strip:
    name: str
    kind: str
    fader: float          # Logic fader units: 90 = 0 dB, 0 = -inf
    pan: float            # -64 .. +63, 0 = centre
    stereo: bool
    mute: bool
    solo: bool

    @property
    def fader_db(self) -> float:
        return fader_to_db(self.fader)


@dataclass
class AudioFile:
    key: int
    name: str
    folder_hint: str
    frames: int
    sample_rate: int
    channels: int
    bits: int
    kind: str              # "WAVE", "AIFF", or "" if unknown
    path: Optional[str] = None


@dataclass
class Region:
    key: Tuple[int, int]
    name: str
    file_key: int
    start: int            # first sample used, inside the audio file
    length: int           # length in samples


@dataclass
class Placement:
    tick: float           # 0 = bar 1 (sub-tick precision)
    region: Region


@dataclass
class Track:
    row: int
    name: str
    env_key: int
    strip: Optional[Strip]
    placements: List[Placement] = field(default_factory=list)
    midi_regions: int = 0
    # param name -> list of (tick, value, is_user_point)
    automation: Dict[str, List[Tuple[int, float, bool]]] = field(default_factory=dict)


@dataclass
class TempoEvent:
    tick: float
    bpm: float


@dataclass
class Project:
    name: str
    bundle: str
    sample_rate: int
    fps: int
    drop_frame: bool
    fps_label: str
    fps_confirmed: bool
    start_frames: float           # SMPTE start of bar 1, in frames
    signature: Tuple[int, int]
    tempo: List[TempoEvent]
    tracks: List[Track]
    files: Dict[int, AudioFile]
    other_strips: Dict[str, int]
    other_automation: Dict[str, int]
    warnings: List[str] = field(default_factory=list)

    # ---- time helpers -------------------------------------------------
    def tick_to_seconds(self, tick: float) -> float:
        tempo = self.tempo or [TempoEvent(0, 120.0)]
        if tick <= tempo[0].tick:
            return (tick - tempo[0].tick) / PPQ * 60.0 / tempo[0].bpm
        secs = 0.0
        for i, ev in enumerate(tempo):
            nxt = tempo[i + 1].tick if i + 1 < len(tempo) else None
            if nxt is None or tick <= nxt:
                return secs + (tick - ev.tick) / PPQ * 60.0 / ev.bpm
            secs += (nxt - ev.tick) / PPQ * 60.0 / ev.bpm
        return secs

    def tick_to_sample(self, tick: float) -> int:
        return int(round(self.tick_to_seconds(tick) * self.sample_rate))

    @property
    def start_timecode(self) -> str:
        f = int(self.start_frames)
        sub = int(round((self.start_frames - f) * 80))
        fr = f % self.fps
        s = f // self.fps
        sep = ";" if self.drop_frame else ":"
        return "%02d:%02d:%02d%s%02d.%02d" % (s // 3600, s // 60 % 60, s % 60, sep, fr, sub)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def fader_to_db(units: float) -> float:
    import math
    if units <= 0:
        return float("-inf")
    return 40.0 * math.log10(units / 90.0)


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def read_records(data: bytes) -> List[Record]:
    if data[:4] != MAGIC:
        raise LogicFormatError("not a Logic ProjectData file (bad signature)")
    out = []
    off = FILE_HEADER
    n = len(data)
    while off + RECORD_HEADER <= n:
        tag = data[off:off + 4].decode("latin1")
        cls = u16(data, off + 6)
        idx = u32(data, off + 8)
        ordn = u32(data, off + 12)
        plen = u32(data, off + 0x1C)
        end = off + RECORD_HEADER + plen
        if end > n:
            raise LogicFormatError("record at 0x%x runs past end of file" % off)
        out.append(Record(tag, cls, idx, ordn, data[off + RECORD_HEADER:end], off))
        off = end
    if off != n:
        raise LogicFormatError("trailing bytes after last record")
    return out


def _is_region(p: bytes, o: int) -> bool:
    # 5 units: unit1 carries an 0x89 marker (unit4: 0x89 audio, 0x88 MIDI), unit1 ends ff ff ff 3f
    return (o + 80 <= len(p) and p[o] in (EV_AUDIO_REGION, EV_MIDI_REGION) and p[o + 1] == 0
            and p[o + 0x17] == 0x89 and p[o + 0x47] in (0x88, 0x89) and p[o + 0x1C:o + 0x20] == b"\xff\xff\xff\x3f")


def _is_tempo(p: bytes, o: int) -> bool:
    return o + 32 <= len(p) and p[o] == EV_TEMPO and p[o + 1:o + 4] == b"\0\0\0" and p[o + 0x17] == 0x88


def iter_events(payload: bytes, kind: str):
    """Walk an event list (a stream of 16-byte units) and yield the events
    of one kind. Other event kinds, which may span several units, are skipped
    unit by unit. kind: "region" (80 bytes), "tempo" (32), "automation" (16).
    """
    p = payload
    o = 0
    n = len(p)
    while o + 16 <= n:
        if p[o] == TAIL_TYPE and p[o + 4:o + 8] == b"\xff\xff\xff\x3f":
            break
        if kind == "region" and _is_region(p, o):
            yield p[o:o + 80]
            o += 80
            continue
        if kind == "tempo" and _is_tempo(p, o):
            yield p[o:o + 32]
            o += 32
            continue
        if kind == "automation" and p[o] == EV_AUTOMATION and p[o + 1] == 0:
            yield p[o:o + 16]
        o += 16


def event_tick(ev: bytes, origin: int) -> float:
    """Position: u32 @4 in ticks plus a 16-bit fraction @2."""
    return u32(ev, 4) - origin + u16(ev, 2) / 65536.0


def sequences(records: List[Record]):
    """Yield (qeSM record, [karT records], qSvE record or None)."""
    i, n = 0, len(records)
    while i < n:
        r = records[i]
        if r.tag == "qeSM":
            j = i + 1
            rows = []
            while j < n and records[j].tag == "karT":
                rows.append(records[j])
                j += 1
            ev = records[j] if j < n and records[j].tag == "qSvE" else None
            yield r, rows, ev
            i = j
        else:
            i += 1


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("utf-8", "replace")


# --------------------------------------------------------------------------
# main reader
# --------------------------------------------------------------------------

def find_project_data(bundle: str, alternative: Optional[int] = None) -> str:
    alts = os.path.join(bundle, "Alternatives")
    if not os.path.isdir(alts):
        raise LogicFormatError("%s has no Alternatives folder - is it a .logicx project?" % bundle)
    if alternative is not None:
        p = os.path.join(alts, "%03d" % alternative, "ProjectData")
    else:
        cands = sorted(d for d in os.listdir(alts) if os.path.isfile(os.path.join(alts, d, "ProjectData")))
        if not cands:
            raise LogicFormatError("no ProjectData found inside %s" % alts)
        p = os.path.join(alts, cands[0], "ProjectData")
    if not os.path.isfile(p):
        raise LogicFormatError("missing %s" % p)
    return p


def read_project(bundle: str, alternative: Optional[int] = None,
                 audio_dirs: Optional[List[str]] = None,
                 fps_override: Optional[str] = None) -> Project:
    bundle = os.path.abspath(bundle.rstrip("/"))
    pd_path = find_project_data(bundle, alternative)
    alt_dir = os.path.dirname(pd_path)
    meta = {}
    mp = os.path.join(alt_dir, "MetaData.plist")
    if os.path.isfile(mp):
        with open(mp, "rb") as fh:
            try:
                meta = plistlib.load(fh)
            except Exception:
                meta = {}
    with open(pd_path, "rb") as fh:
        data = fh.read()
    records = read_records(data)
    warnings: List[str] = []

    # ---- environment objects (channel / track objects) -----------------
    # name: length byte @0x9E, text @0xA0. Right after the name (padded to
    # an even length) a u16 holds the channel strip ordinal + 1. Projects
    # saved by Logic 12.4+ also end with the strip's 16-byte UUID.
    env = {}
    for r in records:
        p = r.payload
        if r.tag == "ivnE" and len(p) > 0xA0:
            ln = p[0x9E]
            a = 0xA0 + ln + (ln & 1)
            if a + 2 <= len(p):
                env[r.key] = (p[0xA0:0xA0 + ln].decode("utf-8", "replace"), bytes(p[-16:]), u16(p, a) - 1)

    # ---- channel strips --------------------------------------------------
    strips_by_uuid = {}
    strips_by_ordinal = {}
    other_strips: Dict[str, int] = {}
    for r in records:
        p = r.payload
        if r.tag != "OCuA" or len(p) < 0x80:
            continue
        kind = STRIP_TYPES.get(p[4], "type 0x%02x" % p[4])
        fader = u32(p, 0x74) / float(1 << 24)
        s = Strip(name=_cstr(p[0x3C:0x5C]).strip(), kind=kind, fader=fader,
                  pan=float(p[0x59]) - 64.0, stereo=p[0x56] == 1,
                  mute=bool(p[0x5A] & 1), solo=bool(p[0x58] & 1))
        strips_by_uuid[bytes(p[len(p) - 48:len(p) - 32])] = s
        strips_by_ordinal[r.ordn >> 16] = s

    # ---- audio files -----------------------------------------------------
    files: Dict[int, AudioFile] = {}
    for r in records:
        if r.tag != "lFuA" or len(r.payload) < 12:
            continue
        p = r.payload
        n = u16(p, 8)
        name = p[10:10 + 2 * n].decode("utf-16le", "replace")
        folder = _cstr(p[192:192 + 1024]) if len(p) > 192 else ""
        frames = sr = ch = bits = 0
        kind = ""
        for tag, k in ((b"EVAW", "WAVE"), (b"FFIA", "AIFF")):
            d = p.find(tag)
            if d >= 0 and d + 0x1C <= len(p):
                frames = u32(p, d + 0x0C)
                sr = u32(p, d + 0x14)
                ch, bits = struct.unpack_from("<HH", p, d + 0x18)
                kind = k
                break
        files[r.idx] = AudioFile(r.idx, name, folder, frames, sr, ch, bits, kind)

    # ---- regions ---------------------------------------------------------
    regions: Dict[Tuple[int, int], Region] = {}
    for r in records:
        p = r.payload
        if r.tag != "gRuA" or len(p) < 0x4C:
            continue
        n = u16(p, 0x4A)
        name = p[0x4C:0x4C + n].decode("utf-8", "replace")
        key = (r.idx >> 16, r.ordn >> 16)
        regions[key] = Region(key, name, r.idx, u32(p, 0x06), u32(p, 0x16))

    # ---- sequences -------------------------------------------------------
    seqs = list(sequences(records))

    # tempo
    tempo: List[TempoEvent] = []
    start_alt = None
    tempo_seqs = [s for s in seqs if s[0].cls == 3 and s[2] is not None]
    tempo_seqs.sort(key=lambda s: s[0].idx != 0)
    for ev in iter_events(tempo_seqs[0][2].payload if tempo_seqs else b"", "tempo"):
        tick = event_tick(ev, TIME_ORIGIN)
        tempo.append(TempoEvent(tick, u32(ev, 0x10) / 10000.0))
        if start_alt is None:
            start_alt = u32(ev, 0x18)
    tempo.sort(key=lambda t: t.tick)
    if not tempo:
        bpm = float(meta.get("BeatsPerMinute", 120))
        tempo = [TempoEvent(0, bpm)]
        warnings.append("No tempo events found; used %.2f BPM from MetaData.plist." % bpm)

    # frame rate and SMPTE start
    fri = meta.get("FrameRateIndex", 1)
    fps, drop, label = FRAME_RATES.get(fri, (25, False, "25"))
    confirmed = fri in CONFIRMED_FRAME_RATES
    if fps_override:
        fps, drop, label = parse_fps(fps_override)
        confirmed = True
    if start_alt is not None:
        start_frames = start_alt / 80.0
    else:
        start_frames = 3600.0 * fps
        warnings.append("SMPTE start not found; assumed 01:00:00:00.")

    # arrange sequence: the cls 0x17 sequence with the most audio placements
    best = None
    for qe, rows, ev in seqs:
        if qe.cls != 0x17 or ev is None or not rows:
            continue
        evs = list(iter_events(ev.payload, "region"))
        n_audio = sum(1 for e in evs if e[0] == EV_AUDIO_REGION and u32(e, 0x10) in env)
        n_any = sum(1 for e in evs if u32(e, 0x10) in env)
        score = (n_audio, n_any, len(rows))
        if best is None or score > best[0]:
            best = (score, qe, rows, evs)
    if best is None:
        raise LogicFormatError("could not find the arrange track list")
    _, arrange, rows, evs = best

    tracks: List[Track] = []
    for i, row in enumerate(rows):
        ek = u32(row.payload, 8) if len(row.payload) >= 12 else -1
        name, uid, ordinal = env.get(ek, ("Track %d" % (i + 1), b"", -1))
        strip = (strips_by_uuid.get(uid) if uid.count(0) < 8 else None) or strips_by_ordinal.get(ordinal)
        tracks.append(Track(i + 1, name, ek, strip))
        if strip and strip.kind not in ("audio", "output", "master", "type 0x4c") and not name.startswith(("Stereo Out", "Master")):
            other_strips[strip.kind] = other_strips.get(strip.kind, 0) + 1
    by_key: Dict[int, List[Track]] = {}
    for t in tracks:
        by_key.setdefault(t.env_key, []).append(t)

    missing_regions = 0
    for e in evs:
        ek = u32(e, 0x10)
        row = e[0x14]
        if 1 <= row <= len(tracks) and tracks[row - 1].env_key == ek:
            t = tracks[row - 1]
        elif ek in by_key:
            t = by_key[ek][0]
        else:
            continue
        if e[0] == EV_MIDI_REGION:
            t.midi_regions += 1
            continue
        rk = (u16(e, 0x2C), u16(e, 0x28))
        reg = regions.get(rk)
        if reg is None:
            missing_regions += 1
            continue
        t.placements.append(Placement(event_tick(e, REGION_ORIGIN), reg))
    if missing_regions:
        warnings.append("%d audio region placement(s) pointed to unknown regions and were skipped." % missing_regions)

    # automation
    other_auto: Dict[str, int] = {}
    for qe, rows_, ev in seqs:
        if qe.cls != 0x17 or ev is None or len(qe.payload) < 0xEE:
            continue
        events = list(iter_events(ev.payload, "automation"))
        if not events:
            continue
        owner = u32(qe.payload, 0xEA)
        targets = by_key.get(owner)
        if not targets:
            other_auto["automation on non-track objects"] = other_auto.get("automation on non-track objects", 0) + 1
            continue
        lanes: Dict[str, List[Tuple[int, float, bool]]] = {}
        for e in events:
            tick = event_tick(e, TIME_ORIGIN)
            raw = u32(e, 8) / float(1 << 24)
            pid = (e[12], e[13], e[14])
            user = not (e[15] & 0x40)
            if pid == (PARAM_VOLUME, 0, 0):
                lanes.setdefault("volume", []).append((tick, raw, user))
            elif pid == (PARAM_PAN, 0, 0):
                lanes.setdefault("pan", []).append((tick, raw - 64.0, user))
            else:
                k = "parameter %d/%d/%d" % pid
                other_auto[k] = other_auto.get(k, 0) + 1
        for t in targets:
            for k, pts in lanes.items():
                t.automation[k] = sorted(pts)

    sr = int(meta.get("SampleRate") or 0)
    if not sr:
        g = next((r for r in records if r.tag == "gnoS"), None)
        if g and len(g.payload) > 0x122:
            sr = u16(g.payload, 0x120) - 15660
    if sr not in (44100, 48000, 88200, 96000, 176400, 192000):
        warnings.append("Unusual sample rate %r; using 44100." % sr)
        sr = 44100

    sig = (int(meta.get("SongSignatureNumerator", 4)), int(meta.get("SongSignatureDenominator", 4)))

    project = Project(
        name=os.path.splitext(os.path.basename(bundle))[0], bundle=bundle,
        sample_rate=sr, fps=fps, drop_frame=drop, fps_label=label, fps_confirmed=confirmed,
        start_frames=start_frames, signature=sig, tempo=tempo, tracks=tracks,
        files=files, other_strips=other_strips, other_automation=other_auto,
        warnings=warnings)

    resolve_audio_paths(project, meta, audio_dirs or [])
    return project


def parse_fps(text: str):
    t = text.strip().lower().replace("fps", "").strip()
    table = {"23.976": (24, False, "23.976"), "24": (24, False, "24"), "25": (25, False, "25"),
             "29.97": (30, False, "29.97"), "29.97df": (30, True, "29.97 drop"),
             "29.97d": (30, True, "29.97 drop"), "30": (30, False, "30"),
             "30df": (30, True, "30 drop"), "30d": (30, True, "30 drop"),
             "50": (50, False, "50"), "59.94": (60, False, "59.94"), "60": (60, False, "60")}
    if t not in table:
        raise ValueError("unknown frame rate %r (try 24, 25, 29.97, 29.97df, 30)" % text)
    return table[t]


def resolve_audio_paths(project: Project, meta: dict, extra_dirs: List[str]) -> None:
    proj_dir = os.path.dirname(project.bundle)
    used = {pl.region.file_key for t in project.tracks for pl in t.placements}
    meta_paths = {}
    for rel in meta.get("AudioFiles", []) or []:
        full = rel if os.path.isabs(rel) else os.path.join(proj_dir, rel)
        meta_paths.setdefault(os.path.basename(rel), full)
    search_dirs = [os.path.join(proj_dir, "Audio Files"),
                   os.path.join(project.bundle, "Media", "Audio Files"),
                   os.path.join(project.bundle, "Audio Files")] + list(extra_dirs)
    walk_index = None

    for key in used:
        af = project.files.get(key)
        if af is None:
            continue
        cands = []
        if af.folder_hint:
            folder = os.path.expanduser(af.folder_hint)
            if not os.path.isabs(folder):
                cands += [os.path.join(proj_dir, folder, af.name), os.path.join(project.bundle, folder, af.name)]
            else:
                cands.append(os.path.join(folder, af.name))
        if af.name in meta_paths:
            cands.append(meta_paths[af.name])
        cands += [os.path.join(d, af.name) for d in search_dirs]
        hit = next((c for c in cands if os.path.isfile(c)), None)
        if hit is None:
            if walk_index is None:
                walk_index = {}
                for root in [proj_dir] + list(extra_dirs):
                    base_depth = root.rstrip(os.sep).count(os.sep)
                    for dp, dns, fns in os.walk(root):
                        if dp.count(os.sep) - base_depth >= 3:
                            dns[:] = []
                        dns[:] = [d for d in dns if not d.startswith(".") and d != "Undo Data.nosync"]
                        for fn in fns:
                            walk_index.setdefault(fn, os.path.join(dp, fn))
            hit = walk_index.get(af.name)
        af.path = hit
