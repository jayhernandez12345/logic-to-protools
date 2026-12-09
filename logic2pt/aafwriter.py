"""Write a Pro Tools-compatible AAF with pyaaf2.

Layout (modelled on Logic Pro's own AAF export, which Pro Tools opens):

  MasterMob  "<file>.wav"  -> SourceMob (WAVEDescriptor + file:// locator)
  CompositionMob "<project>"
     slot per mono track:  Sequence [Filler | OperationGroup(gain) ...]
        OperationGroup MonoAudioGain  (VaryingValue "Amplitude", linear gain)
          OperationGroup MonoAudioPan (VaryingValue "Pan", 0 = L, 1 = R)
            SourceClip -> MasterMob
     timecode slot with the SMPTE start

Level and pan ride on each clip as keyframes. Pro Tools turns these into
volume / pan automation when "Import volume automation" (and pan) is on.
"""

from __future__ import annotations

import os
from fractions import Fraction
from typing import Dict, Tuple

import aaf2
from aaf2.auid import AUID

from .session import Layout, Media, interp

OP_GAIN = "9d2ea894-0968-11d3-8a38-0050040ef7d2"     # MonoAudioGain
OP_PAN = "9d2ea893-0968-11d3-8a38-0050040ef7d2"      # MonoAudioPan
PARAM_AMPLITUDE = "e4962321-2267-11d3-8a4c-0050040ef7d2"
PARAM_PAN = "e4962322-2267-11d3-8a4c-0050040ef7d2"
INTERP_LINEAR = "5b6c85a4-0ede-11d3-80a9-006008143e6f"


def _rational(x: float) -> Fraction:
    return Fraction(x).limit_denominator(1 << 20)


def _register_defs(f):
    d = f.dictionary
    defs = {}
    for auid, name in ((OP_GAIN, "Mono Audio Gain"), (OP_PAN, "Mono Audio Pan")):
        op = f.create.OperationDef(AUID(auid), name, "")
        op.media_kind = "sound"
        op["NumberInputs"].value = 1
        op["IsTimeWarp"].value = False
        op["Bypass"].value = 0
        d.register_def(op)
        defs[auid] = op
    for auid, name in ((PARAM_AMPLITUDE, "Amplitude"), (PARAM_PAN, "Pan")):
        p = f.create.ParameterDef(AUID(auid), name, "", "Rational")
        d.register_def(p)
        defs[auid] = p
    interp_def = f.create.InterpolationDef(AUID(INTERP_LINEAR), "Linear Interpolation", "")
    d.register_def(interp_def)
    defs[INTERP_LINEAR] = interp_def
    return defs


def _varying(f, defs, param_auid, points, start, length):
    """Keyframes for one clip. points: [(timeline sample, value)]."""
    vv = f.create.VaryingValue()
    vv.parameterdef = defs[param_auid]
    vv.interpolation = defs[INTERP_LINEAR]
    end = start + length
    pts = [(start, interp(points, start))]
    pts += [(t, v) for t, v in points if start < t < end]
    if length > 1:
        pts.append((end - 1, interp(points, end - 1)))
    span = float(max(length - 1, 1))
    for t, v in pts:
        cp = f.create.ControlPoint()
        cp["Time"].value = _rational((t - start) / span)
        cp["Value"].add_pid_entry()
        cp["Value"].data = cp["Value"].typedef.encode(_rational(v), defs[param_auid].typedef)
        cp["Value"].mark_modified()
        cp["EditHint"].value = "Proportional"
        vv["PointList"].append(cp)
    return vv


def _linked_master(f, m: Media):
    from .audio import wav_header

    sr = m.sample_rate
    file_mob = f.create.SourceMob()
    file_mob.name = m.out_name
    desc = f.create.WAVEDescriptor()
    desc["SampleRate"].value = sr
    desc["Length"].value = m.frames
    desc["Summary"].value = bytearray(wav_header(1, sr, m.bits, m.frames, m.is_float))
    desc["ContainerFormat"].value = f.dictionary.lookup_containerdef("AAF")
    loc = f.create.NetworkLocator()
    loc["URLString"].value = "file://" + _url_path(m.out_path)
    desc["Locator"].append(loc)
    file_mob.descriptor = desc
    slot = file_mob.create_timeline_slot(sr, slot_id=1)
    slot.segment = f.create.SourceClip(media_kind="sound", length=m.frames)
    f.content.mobs.append(file_mob)

    master = f.create.MasterMob(m.out_name)
    mslot = master.create_timeline_slot(sr, slot_id=1)
    mslot.segment = file_mob.create_source_clip(slot_id=1, length=m.frames)
    f.content.mobs.append(master)
    return master


def _url_path(path: str) -> str:
    from urllib.parse import quote
    return quote(os.path.abspath(path).replace(os.sep, "/"))


def write_aaf(path: str, project, layout: Layout, embed: bool = False) -> Dict[str, int]:
    sr = project.sample_rate
    stats = {"tracks": 0, "clips": 0, "dropped_clips": 0}
    with aaf2.open(path, "w") as f:
        defs = _register_defs(f)

        masters: Dict[Tuple[int, int], object] = {}
        for key, m in layout.media.items():
            if not m.out_path or not m.frames:
                continue
            if embed:
                master = f.create.MasterMob(m.out_name)
                f.content.mobs.append(master)
                master.import_audio_essence(m.out_path, m.sample_rate)
            else:
                master = _linked_master(f, m)
            masters[key] = master

        comp = f.create.CompositionMob(project.name)
        comp.usage = "Usage_TopLevel"
        f.content.mobs.append(comp)

        track_no = 0
        for pt in layout.tracks:
            clips = [c for c in pt.clips if (c.media.file_key, c.media.channel) in masters]
            stats["dropped_clips"] += len(pt.clips) - len(clips)
            if not clips:
                continue
            track_no += 1
            slot = comp.create_timeline_slot(sr)
            slot.name = pt.name
            slot["PhysicalTrackNumber"].value = track_no
            seq = f.create.Sequence(media_kind="sound")
            pos = 0
            for c in clips:
                if c.start > pos:
                    seq.components.append(f.create.Filler("sound", c.start - pos))
                master = masters[(c.media.file_key, c.media.channel)]
                sc = master.create_source_clip(slot_id=1, start=c.src_start, length=c.length)
                pan = f.create.OperationGroup(defs[OP_PAN], c.length, "sound")
                pan.parameters.append(_varying(f, defs, PARAM_PAN, pt.pan, c.start, c.length))
                pan.segments.append(sc)
                gain = f.create.OperationGroup(defs[OP_GAIN], c.length, "sound")
                gain.parameters.append(_varying(f, defs, PARAM_AMPLITUDE, pt.gain, c.start, c.length))
                gain.segments.append(pan)
                seq.components.append(gain)
                pos = c.start + c.length
                stats["clips"] += 1
            if layout.length > pos:
                seq.components.append(f.create.Filler("sound", layout.length - pos))
            slot.segment = seq
            stats["tracks"] += 1

        # SMPTE start of the session
        tc_rate = project.fps
        tc_len = max(1, int(layout.length * tc_rate / sr) + 1)
        tc_slot = comp.create_timeline_slot(tc_rate)
        tc_slot.name = "Timecode"
        tc_slot["PhysicalTrackNumber"].value = 1
        tc = f.create.Timecode(tc_rate, project.drop_frame, tc_len)
        tc.start = layout.tc_start_frames
        tc_slot.segment = tc
    return stats
