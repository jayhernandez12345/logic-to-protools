"""One function that does the whole conversion; used by the CLI and the Mac app."""

from __future__ import annotations

import os
from typing import Callable, Dict, List, Optional

from .projectdata import Project, read_project

# progress(stage, done, total, message)
Progress = Callable[[str, int, int, str], None]


def _quiet(stage: str, done: int, total: int, message: str) -> None:
    pass


def unique_folder(path: str) -> str:
    if not os.path.exists(path):
        return path
    n = 2
    while os.path.exists("%s %d" % (path, n)):
        n += 1
    return "%s %d" % (path, n)


def default_output(project: Project, parent: str) -> str:
    from .session import safe_name
    return unique_folder(os.path.join(parent, "%s (Pro Tools)" % safe_name(project.name)))


def convert(src: str, out: Optional[str] = None, parent: Optional[str] = None,
            alternative: Optional[int] = None, audio_dirs: Optional[List[str]] = None,
            fps: Optional[str] = None, embed: bool = False,
            progress: Progress = _quiet) -> Dict:
    """Convert one .logicx project. Returns a summary dict (see bottom)."""
    from .aafwriter import write_aaf
    from .midiwriter import write_tempo_midi
    from .report import build_report
    from .session import build_layout, safe_name, write_media

    src = os.path.abspath(src.rstrip("/"))
    progress("read", 0, 1, "Reading the Logic song")
    project = read_project(src, alternative, audio_dirs or [], fps)

    if out is None:
        out = default_output(project, parent or os.getcwd())
    out = os.path.abspath(out)
    if out.startswith(src + os.sep):
        raise ValueError("the output folder must not be inside the Logic project")
    media_dir = os.path.join(out, "Audio Files")
    os.makedirs(media_dir, exist_ok=True)

    layout = build_layout(project, media_dir)
    n_src = len({m.source_path for m in layout.media.values()})
    progress("copy", 0, max(n_src, 1), "Copying the audio")
    problems = write_media(layout, log=lambda s: None,
                           progress=lambda i, n, name: progress("audio", i, n, name))

    base = safe_name(project.name)
    aaf_name = base + ".aaf"
    midi_name = base + " tempo map.mid"
    progress("session", 0, 1, "Writing the Pro Tools session")
    stats = write_aaf(os.path.join(out, aaf_name), project, layout, embed=embed)
    write_tempo_midi(os.path.join(out, midi_name), project)
    if embed:
        for m in layout.media.values():
            if m.out_path and os.path.exists(m.out_path):
                os.remove(m.out_path)
        try:
            os.rmdir(media_dir)
        except OSError:
            pass

    report = build_report(project, layout, stats, problems, aaf_name, midi_name, embed)
    report_path = os.path.join(out, "conversion report.txt")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write(report)
    progress("done", 1, 1, "Done")

    converted = []
    seen = set()
    for pt in layout.tracks:
        if id(pt.logic_track) not in seen:
            seen.add(id(pt.logic_track))
            converted.append(pt.logic_track.name)
    missing = sorted({project.files[pl.region.file_key].name for t in project.tracks for pl in t.placements
                      if pl.region.file_key in project.files and not project.files[pl.region.file_key].path})
    return {
        "project": project.name,
        "folder": out,
        "aaf": os.path.join(out, aaf_name),
        "midi": os.path.join(out, midi_name),
        "report": report_path,
        "report_text": report,
        "tracks": converted,
        "pro_tools_tracks": stats.get("tracks", 0),
        "clips": stats.get("clips", 0),
        "sample_rate": project.sample_rate,
        "frame_rate": project.fps_label,
        "frame_rate_guessed": not project.fps_confirmed,
        "start": project.start_timecode,
        "tempo": [{"bar_tick": t.tick, "bpm": t.bpm} for t in project.tempo],
        "midi_tracks": [t.name for t in project.tracks if t.midi_regions],
        "missing_files": missing,
        "problems": problems + layout.skipped,
    }
