"""Command line: logic-to-protools "My Song.logicx" [-o OUTPUT_FOLDER]"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="logic-to-protools",
        description="Convert a Logic Pro project (.logicx) into an AAF session plus a tempo-map "
                    "MIDI file that Pro Tools can open. Logic does not need to be installed.")
    ap.add_argument("project", help="path to the .logicx project")
    ap.add_argument("-o", "--output", help="folder to create the Pro Tools files in "
                    "(default: '<project name> (Pro Tools)' in the current folder)")
    ap.add_argument("--alternative", type=int, help="project alternative number (default: the first)")
    ap.add_argument("--audio-dir", action="append", default=[],
                    help="extra folder to search for missing audio files (can repeat)")
    ap.add_argument("--fps", help="override the frame rate, e.g. 25, 29.97, 29.97df, 30")
    ap.add_argument("--embed", action="store_true",
                    help="put the audio inside the AAF instead of next to it (bigger single file)")
    ap.add_argument("--info", action="store_true", help="only print what is in the project; write nothing")
    ap.add_argument("--version", action="version", version="%(prog)s " + __version__)
    args = ap.parse_args(argv)

    from .projectdata import LogicFormatError, read_project

    src = os.path.abspath(args.project.rstrip("/"))
    if not os.path.isdir(src) or not src.endswith(".logicx"):
        ap.error("%s is not a .logicx project" % args.project)
    try:
        project = read_project(src, args.alternative, args.audio_dir, args.fps)
    except (LogicFormatError, ValueError) as e:
        print("Could not read the project: %s" % e, file=sys.stderr)
        return 2

    if args.info:
        _print_info(project)
        return 0

    try:
        import aaf2  # noqa: F401
    except ImportError:
        print("The 'pyaaf2' package is needed: python3 -m pip install pyaaf2", file=sys.stderr)
        return 2
    from .aafwriter import write_aaf
    from .midiwriter import write_tempo_midi
    from .report import build_report
    from .session import build_layout, safe_name, write_media

    out = os.path.abspath(args.output or "%s (Pro Tools)" % safe_name(project.name))
    if os.path.abspath(out).startswith(src + os.sep):
        ap.error("the output folder must not be inside the Logic project")
    media_dir = os.path.join(out, "Audio Files")
    os.makedirs(media_dir, exist_ok=True)

    print("Reading %s" % project.name)
    layout = build_layout(project, media_dir)
    print("Writing %d mono audio file(s)..." % len(layout.media))
    problems = write_media(layout)

    base = safe_name(project.name)
    aaf_name = base + ".aaf"
    midi_name = base + " tempo map.mid"
    print("Writing %s" % aaf_name)
    stats = write_aaf(os.path.join(out, aaf_name), project, layout, embed=args.embed)
    write_tempo_midi(os.path.join(out, midi_name), project)
    if args.embed:
        for m in layout.media.values():
            if m.out_path and os.path.exists(m.out_path):
                os.remove(m.out_path)
        try:
            os.rmdir(media_dir)
        except OSError:
            pass

    report = build_report(project, layout, stats, problems, aaf_name, midi_name, args.embed)
    with open(os.path.join(out, "conversion report.txt"), "w", encoding="utf-8") as fh:
        fh.write(report)
    print()
    print(report)
    print("Done: %s" % out)
    return 0


def _print_info(p) -> None:
    print("%s  |  %d Hz  |  %s fps  |  start %s  |  %d/%d" % (
        p.name, p.sample_rate, p.fps_label, p.start_timecode, *p.signature))
    print("Tempo: " + ", ".join("%.4g @ tick %d" % (t.bpm, t.tick) for t in p.tempo))
    for t in p.tracks:
        if not (t.placements or t.midi_regions):
            continue
        s = t.strip
        extra = ""
        if s:
            extra = " %s %+.1f dB pan %+d" % ("stereo" if s.stereo else "mono", s.fader_db, round(s.pan))
        print("  %2d %-30s %3d audio region(s)%s%s%s" % (
            t.row, t.name, len(t.placements), extra,
            " | auto: " + ", ".join(t.automation) if t.automation else "",
            " | %d MIDI region(s)" % t.midi_regions if t.midi_regions else ""))
    missing = sorted({p.files[pl.region.file_key].name for t in p.tracks for pl in t.placements
                      if pl.region.file_key in p.files and not p.files[pl.region.file_key].path})
    if missing:
        print("Missing audio files: " + ", ".join(missing))


if __name__ == "__main__":
    sys.exit(main())
