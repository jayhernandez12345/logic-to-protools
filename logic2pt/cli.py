"""Command line: logic-to-protools "My Song.logicx" [-o OUTPUT_FOLDER]"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--app":
        return app_main(argv[1:])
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
    from .convert import convert

    def show(stage, done, total, message):
        if stage == "audio" and message:
            print("  [%d/%d] %s" % (done + 1, total, message))
        elif stage != "audio":
            print(message)

    try:
        result = convert(src, out=args.output, parent=os.getcwd(), alternative=args.alternative,
                         audio_dirs=args.audio_dir, fps=args.fps, embed=args.embed, progress=show)
    except (LogicFormatError, ValueError, OSError) as e:
        print("Conversion failed: %s" % e, file=sys.stderr)
        return 2
    print()
    print(result["report_text"])
    print("Done: %s" % result["folder"])
    return 0


def app_main(argv) -> int:
    """Machine-readable mode for the Mac app: JSON lines on stdout.

    usage: python3 -m logic2pt --app PROJECT [OUTPUT_PARENT_FOLDER]
    """
    import json
    import traceback

    def emit(obj):
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    if not argv:
        emit({"event": "error", "message": "No Logic song was given."})
        return 2
    src = argv[0]
    parent = argv[1] if len(argv) > 1 else os.path.dirname(os.path.abspath(src.rstrip("/")))
    try:
        import aaf2  # noqa: F401
        from .convert import convert
        if not (os.path.isdir(src) and src.rstrip("/").endswith(".logicx")):
            raise ValueError("That isn't a Logic Pro song (.logicx).")
        result = convert(src, parent=parent,
                         progress=lambda st, d, t, m: emit({"event": "progress", "stage": st,
                                                             "done": d, "total": t, "message": m}))
        result.pop("report_text", None)
        emit({"event": "done", "result": result})
        return 0
    except Exception as e:  # report everything to the app in plain words
        emit({"event": "error", "message": str(e) or e.__class__.__name__,
              "details": traceback.format_exc()})
        return 1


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
