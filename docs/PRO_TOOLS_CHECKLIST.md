# Checking a converted session in Pro Tools

The converter was built and tested without Pro Tools (it reads back its own output and compares the audio with Logic's own export). Please run through this the first time you use it, and report anything that's off.

## Import

1. New session: same **sample rate** as the report (e.g. 44.1 kHz), any bit depth, and the **timecode rate** from the report (Session Setup).
2. **File > Import > Session Data**, then pick the `.aaf`.
   - Note any error or "missing media" message. If media is missing, point Pro Tools at the `Audio Files` folder next to the `.aaf`.
   - Timecode mapping: *Maintain absolute*.
   - Tick the options for importing **volume** and **pan** automation if they're offered.
3. **File > Import > MIDI**, then pick `… tempo map.mid`. Tick *Import tempo map from MIDI file*.

## What to check

- [ ] Every Logic audio track is there. Stereo tracks show up as `name L` + `name R`.
- [ ] Clips start where they did in Logic. Compare a few bar positions, especially after any tempo change.
- [ ] Split/trimmed regions start on the right part of the audio, with no doubled or missing hits.
- [ ] Fader levels: the volume automation of each track matches the Logic fader (e.g. a track at −6 dB in Logic reads −6 dB).
- [ ] Pan: mono tracks are panned like Logic. Stereo `L`/`R` tracks are hard left/right.
- [ ] Automated tracks follow the same rides as in Logic.
- [ ] Bar 1 sits at the SMPTE start shown in the report.
- [ ] The tempo ruler matches Logic, including tempo changes.
- [ ] Play it back: it should sound like Logic with all plug-ins bypassed.

## If something is wrong

Open an issue with:
- the `conversion report.txt`
- your Pro Tools version
- what you expected vs what you saw (screenshots help)
