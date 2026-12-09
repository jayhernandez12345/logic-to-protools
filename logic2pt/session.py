"""Turn a decoded Logic project into a Pro Tools-friendly track layout.

Every Pro Tools track here is mono (stereo Logic tracks become a "L" and a
"R" track), every clip points at a mono WAV, and level/pan are curves in
samples from the session start.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .projectdata import Project, Track

ACTUAL_RATE = {"23.976": 24000 / 1001.0, "29.97": 30000 / 1001.0, "29.97 drop": 30000 / 1001.0,
               "59.94": 60000 / 1001.0, "59.94 drop": 60000 / 1001.0}


@dataclass
class Media:
    file_key: int
    channel: int
    source_path: str
    out_name: str
    frames: int = 0
    sample_rate: int = 0
    bits: int = 0
    is_float: bool = False
    out_path: Optional[str] = None


@dataclass
class Clip:
    name: str
    start: int            # position on the timeline, samples from session start
    media: Media
    src_start: int        # first sample used inside the media file
    length: int


@dataclass
class PTTrack:
    name: str
    logic_track: Track
    clips: List[Clip] = field(default_factory=list)
    gain: List[Tuple[int, float]] = field(default_factory=list)   # (sample, linear gain)
    pan: List[Tuple[int, float]] = field(default_factory=list)    # (sample, 0=left .. 1=right)


@dataclass
class Layout:
    tracks: List[PTTrack]
    media: Dict[Tuple[int, int], Media]
    length: int                   # session length in samples
    tc_start_frames: int          # whole frames, written to the AAF timecode
    offset_samples: int           # bar 1 is this many samples after tc_start_frames
    skipped: List[str]


def safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip() or "audio"
    return name[:120]


def logic_pan_to_aaf(p: float) -> float:
    if p < 0:
        return max(0.0, 0.5 + p / 128.0)
    return min(1.0, 0.5 + p / 126.0)


def units_to_gain(units: float) -> float:
    # Logic fader: dB = 40*log10(units/90)  ->  linear gain = (units/90)^2
    return max(0.0, units / 90.0) ** 2


def interp(points: List[Tuple[int, float]], t: float) -> float:
    if not points:
        return 0.0
    if t <= points[0][0]:
        return points[0][1]
    if t >= points[-1][0]:
        return points[-1][1]
    lo, hi = 0, len(points) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if points[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    (t0, v0), (t1, v1) = points[lo], points[hi]
    if t1 == t0:
        return v1
    return v0 + (v1 - v0) * (t - t0) / float(t1 - t0)


def simplify(points: List[Tuple[int, float]], tol: float) -> List[Tuple[int, float]]:
    """Drop points that lie on the straight line between their neighbours."""
    pts = []
    for t, v in sorted(points):
        if pts and pts[-1][0] == t:
            pts[-1] = (t, v)
        else:
            pts.append((t, v))
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a = out[-1]
        c = pts[i + 1]
        t, v = pts[i]
        expect = a[1] + (c[1] - a[1]) * (t - a[0]) / float(c[0] - a[0]) if c[0] != a[0] else c[1]
        if abs(v - expect) > tol:
            out.append(pts[i])
    out.append(pts[-1])
    # second pass collapses runs of identical values
    res = [out[0]]
    for i in range(1, len(out) - 1):
        if not (abs(out[i][1] - res[-1][1]) < 1e-9 and abs(out[i + 1][1] - out[i][1]) < 1e-9):
            res.append(out[i])
    res.append(out[-1])
    return res


def build_layout(project: Project, media_dir: str) -> Layout:
    sr = project.sample_rate
    frame_rate = ACTUAL_RATE.get(project.fps_label, float(project.fps))
    tc_start = int(project.start_frames)
    offset = int(round((project.start_frames - tc_start) / frame_rate * sr))

    def to_sample(tick: float) -> int:
        return project.tick_to_sample(tick) + offset

    media: Dict[Tuple[int, int], Media] = {}
    used_names = set()
    skipped: List[str] = []
    tracks: List[PTTrack] = []

    def get_media(file_key: int, channel: int, n_channels: int) -> Optional[Media]:
        key = (file_key, channel)
        if key in media:
            return media[key]
        af = project.files.get(file_key)
        if af is None or not af.path:
            return None
        stem = safe_name(os.path.splitext(af.name)[0])
        suffix = "" if n_channels == 1 else (".L" if channel == 0 else ".R" if channel == 1 else ".%d" % (channel + 1))
        name = stem + suffix + ".wav"
        k = 2
        while name.lower() in used_names:
            name = "%s_%d%s.wav" % (stem, k, suffix)
            k += 1
        used_names.add(name.lower())
        m = Media(file_key, channel, af.path, name)
        m.out_path = os.path.join(media_dir, name)
        media[key] = m
        return m

    for t in project.tracks:
        if not t.placements:
            continue
        files = [project.files.get(pl.region.file_key) for pl in t.placements]
        missing = sorted({f.name for f in files if f is not None and not f.path})
        if missing:
            skipped.append("%s: audio file(s) not found: %s" % (t.name, ", ".join(missing)))
        file_channels = max(((f.channels or 1) for f in files if f is not None), default=1)
        stereo = t.strip.stereo if t.strip else file_channels >= 2
        sides = [(" L", 0), (" R", 1)] if stereo else [("", 0)]
        if not stereo and file_channels >= 2:
            skipped.append("%s: mono track playing a stereo file - only the left channel is used." % t.name)

        # level & pan curves in Logic units, keyed by timeline sample
        vol_lane = t.automation.get("volume")
        pan_lane = t.automation.get("pan")
        fader = t.strip.fader if t.strip else 90.0
        static_pan = t.strip.pan if t.strip else 0.0
        vol_pts = [(to_sample(tick), v) for tick, v, _ in vol_lane] if vol_lane else [(0, fader)]
        pan_pts = [(to_sample(tick), v) for tick, v, _ in pan_lane] if pan_lane else [(0, static_pan)]
        vol_pts = simplify(vol_pts, 0.15)
        pan_pts = simplify(pan_pts, 0.25)

        for side_name, ch in sides:
            pt = PTTrack(t.name + side_name, t)
            for pl in sorted(t.placements, key=lambda p: p.tick):
                af = project.files.get(pl.region.file_key)
                if af is None or not af.path:
                    continue
                n_ch = af.channels or (2 if stereo else 1)   # unknown for m4a/CAF
                src_ch = min(ch, n_ch - 1)
                m = get_media(pl.region.file_key, src_ch, n_ch)
                start = to_sample(pl.tick)
                src_start = pl.region.start
                length = pl.region.length
                if af.frames:
                    length = min(length, af.frames - src_start)
                if start < 0:          # region begins before the session start
                    src_start -= start
                    length += start
                    start = 0
                if length <= 0:
                    continue
                if pt.clips and pt.clips[-1].start + pt.clips[-1].length > start:
                    prev = pt.clips[-1]
                    prev.length = max(0, start - prev.start)
                    if prev.length == 0:
                        pt.clips.pop()
                pt.clips.append(Clip(pl.region.name, start, m, src_start, length))
            if not pt.clips:
                continue

            if stereo:
                # Logic's pan knob on a stereo track is a balance control:
                # fold it into each side's level and pan the sides hard L/R.
                times = sorted({x for x, _ in vol_pts} | {x for x, _ in pan_pts})
                gains = []
                for x in times:
                    g = units_to_gain(interp(vol_pts, x))
                    b = max(-1.0, min(1.0, interp(pan_pts, x) / 64.0))
                    if ch == 0 and b > 0:
                        g *= (1.0 - b)
                    elif ch == 1 and b < 0:
                        g *= (1.0 + b)
                    gains.append((x, g))
                pt.gain = simplify(gains, 0.002)
                pt.pan = [(0, 0.0 if ch == 0 else 1.0)]
            else:
                pt.gain = [(x, units_to_gain(v)) for x, v in vol_pts]
                pt.pan = [(x, logic_pan_to_aaf(v)) for x, v in pan_pts]
            tracks.append(pt)

    length = max((c.start + c.length for pt in tracks for c in pt.clips), default=0)
    return Layout(tracks, media, length, tc_start, offset, skipped)


def write_media(layout: Layout, log: Callable[[str], None] = print,
                progress: Optional[Callable[[int, int, str], None]] = None) -> List[str]:
    """Write the mono WAV files. Returns a list of problems."""
    from . import audio

    problems = []
    by_source: Dict[str, Dict[int, Media]] = {}
    for m in layout.media.values():
        by_source.setdefault(m.source_path, {})[m.channel] = m
    tmp_dir = None
    for i, (src, chans) in enumerate(sorted(by_source.items()), 1):
        log("  [%d/%d] %s" % (i, len(by_source), os.path.basename(src)))
        if progress:
            progress(i - 1, len(by_source), os.path.basename(src))
        read_from = src
        try:
            info = audio.probe(src)
        except (audio.AudioFormatError, OSError) as e:
            # CAF, Apple Lossless, AAC/m4a, MP3...: decode to a temporary WAV
            if tmp_dir is None:
                tmp_dir = os.path.join(os.path.dirname(next(iter(chans.values())).out_path), ".decoding")
                os.makedirs(tmp_dir, exist_ok=True)
            read_from = os.path.join(tmp_dir, "%d.wav" % i)
            err = audio.decode_to_wav(src, read_from)
            if err:
                problems.append("%s: %s (%s)" % (os.path.basename(src), e, err))
                for m in chans.values():
                    m.out_path = None
                continue
            info = audio.probe(read_from)
        targets: Dict[int, str] = {}
        copies = []
        for ch, m in sorted(chans.items()):
            c = min(ch, info.channels - 1)   # e.g. a mono file on a stereo track
            if c in targets:
                copies.append((targets[c], m.out_path))
            else:
                targets[c] = m.out_path
        audio.split_to_mono(read_from, info, targets)
        for a, b in copies:
            shutil.copyfile(a, b)
        for m in chans.values():
            m.frames, m.sample_rate, m.bits, m.is_float = info.frames, info.sample_rate, info.bits, info.is_float
        if read_from != src:
            os.remove(read_from)
    if progress:
        progress(len(by_source), len(by_source), "")
    if tmp_dir:
        try:
            os.rmdir(tmp_dir)
        except OSError:
            pass
    return problems
