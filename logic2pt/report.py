"""Plain-language summary of what was carried over and what was not."""

from __future__ import annotations

from typing import List

from .projectdata import Project
from .session import Layout


def build_report(project: Project, layout: Layout, aaf_stats: dict, media_problems: List[str],
                 aaf_name: str, midi_name: str, embed: bool) -> str:
    L = []
    w = L.append
    w("Logic -> Pro Tools conversion report")
    w("=" * 40)
    w("Project:      %s" % project.name)
    w("Sample rate:  %d Hz" % project.sample_rate)
    fr = "%s fps" % project.fps_label
    if not project.fps_confirmed:
        fr += "  (guessed from Logic's setting - check it, or pass --fps)"
    w("Frame rate:   %s" % fr)
    w("SMPTE start:  %s  (bar 1)" % project.start_timecode)
    w("Signature:    %d/%d" % project.signature)
    tempo = ", ".join("%.4g BPM @ bar %s" % (t.bpm, _bar(project, t.tick)) for t in project.tempo)
    w("Tempo:        %s" % tempo)
    w("")
    w("Files written")
    w("  %s   - the session (%s)" % (aaf_name, "audio embedded" if embed else "audio linked from the folder next to it"))
    w("  %s   - tempo map / time signature" % midi_name)
    w("  Audio Files/  - %d mono WAV file(s)" % sum(1 for m in layout.media.values() if m.out_path and m.frames))
    w("")
    w("Tracks (%d Logic tracks -> %d Pro Tools mono tracks, %d clips)" % (
        len({id(pt.logic_track) for pt in layout.tracks}), aaf_stats.get("tracks", 0), aaf_stats.get("clips", 0)))
    seen = set()
    for pt in layout.tracks:
        t = pt.logic_track
        if id(t) in seen:
            continue
        seen.add(id(t))
        s = t.strip
        bits = []
        if s:
            bits.append("stereo" if s.stereo else "mono")
            bits.append("fader %s" % ("-inf" if s.fader <= 0 else "%+.1f dB" % s.fader_db))
            bits.append("pan %+d" % round(s.pan))
            if s.mute:
                bits.append("MUTED in Logic (not muted in Pro Tools)")
            if s.solo:
                bits.append("soloed in Logic")
        for k, pts in sorted(t.automation.items()):
            user = sum(1 for p in pts if p[2])
            bits.append("%s automation (%d points)" % (k, user))
        w("  %-32s %d region(s); %s" % (t.name, len(t.placements), ", ".join(bits)))
    w("")
    w("Carried over")
    w("  - audio regions at their positions, including trimmed/split regions")
    w("  - track names and order")
    w("  - fader level and pan of each track (written as automation)")
    w("  - volume and pan automation")
    w("  - tempo and tempo changes, time signature (in the MIDI file)")
    w("  - SMPTE start time")
    w("")
    w("Not carried over (redo these in Pro Tools)")
    w("  - plug-ins, sends, buses, aux tracks, groups, VCAs, output routing")
    w("  - region fades, region gain, region mute, Flex Time/Pitch, time-stretched regions")
    w("  - MIDI and software-instrument tracks (bounce them to audio in Logic first)")
    w("  - track mute/solo, markers, colours, plug-in or send automation")
    w("  - stereo tracks arrive as two mono tracks (L hard left, R hard right);")
    w("    Logic's balance knob on stereo tracks is folded into each side's level")
    notes = []
    midi_tracks = [t.name for t in project.tracks if t.midi_regions]
    if midi_tracks:
        notes.append("MIDI regions skipped on: " + ", ".join(midi_tracks))
    empty = [t.name for t in project.tracks if not t.placements and not t.midi_regions
             and t.strip and t.strip.kind == "audio"]
    if empty:
        notes.append("Empty audio tracks skipped: " + ", ".join(empty))
    if project.other_strips:
        notes.append("Other channel strips on tracks (not converted): " +
                     ", ".join("%d %s" % (n, k) for k, n in sorted(project.other_strips.items())))
    if project.other_automation:
        lanes = sum(1 for k in project.other_automation if k.startswith("parameter"))
        if lanes:
            notes.append("%d other kind(s) of automation (mute, sends, plug-ins...) were not converted." % lanes)
    if len(project.tempo) > 1 and any(t.placements for t in project.tracks):
        notes.append("This project has tempo changes. Audio is placed by time, so it stays in sync; "
                     "import the MIDI file to get the same bars and beats grid in Pro Tools.")
    notes += layout.skipped + media_problems + project.warnings
    if aaf_stats.get("dropped_clips"):
        notes.append("%d clip(s) dropped because their audio could not be read." % aaf_stats["dropped_clips"])
    rates = {m.sample_rate for m in layout.media.values() if m.sample_rate and m.sample_rate != project.sample_rate}
    if rates:
        notes.append("Some audio files are at %s Hz while the project is %d Hz - Pro Tools will need to convert them."
                     % (", ".join(map(str, sorted(rates))), project.sample_rate))
    if notes:
        w("")
        w("Notes")
        for n in notes:
            w("  - " + n)
    return "\n".join(L) + "\n"


def _bar(project: Project, tick: float) -> str:
    """Logic-style position: "bar beat division tick" (1/16 divisions)."""
    num, den = project.signature
    beat_len = 960 * 4 // den
    bar, rem = divmod(int(round(tick)), beat_len * num)
    beat, rem = divmod(rem, beat_len)
    div, t = divmod(rem, 240)
    if beat == 0 and rem == 0:
        return str(bar + 1)
    return "%d %d %d %d" % (bar + 1, beat + 1, div + 1, t + 1)
