# logic-to-protools

Turn a **Logic Pro project** (`.logicx`) into files **Pro Tools** can open:

- an **AAF session** with every audio region on its track, at the right time, with each track's fader level, pan, and volume/pan automation
- a **MIDI file with the tempo map** (tempo changes and time signature)
- a **report** listing what came across and what you need to redo

It reads the Logic project file directly. **Logic Pro does not need to be installed or open**, and nothing in your Logic project is changed.

> Status: early (v0.1). It's tested on Logic Pro 12.4 projects (including older projects saved by earlier versions) and on Apple's demo songs. The Pro Tools side still needs real-world testing. Please open an issue with what you see.

## The easy way: the Mac app

**Logic to Pro Tools.app** has big buttons and step-by-step help:
drag your Logic song onto the window, wait for the green tick, then follow the steps it shows for Pro Tools.

<p align="center"><img src="docs/app-start.png" width="420" alt="The app's start screen"> <img src="docs/app-done.png" width="420" alt="The app after converting a song"></p>

**[Read the simple guide →](docs/HOW_TO_USE.md)** (installing, converting, opening in Pro Tools, and what to do if something goes wrong).

The app needs macOS 13 or newer. It uses Apple's free Command Line Tools; if they're missing, the app offers to install them.

To build the app yourself: `python3 -m pip install pyaaf2`, then `./app/build.sh`. The app and a zip of it appear in `dist/`.

## What carries over

| Carried over | Not carried over (redo in Pro Tools) |
|---|---|
| Audio regions, including split/trimmed regions | Plug-ins, sends, buses, aux tracks, routing |
| Track names and order | Region fades, region gain, Flex Time/Pitch |
| Fader level and pan of every track | MIDI / software-instrument tracks (bounce them to audio first) |
| Volume and pan automation | Mute/solo, markers, colours, plug-in/send/mute automation |
| Tempo, tempo changes, time signature (MIDI file) | |
| SMPTE start time, sample rate | |

Stereo Logic tracks arrive in Pro Tools as **two mono tracks** (`name L` panned hard left, `name R` panned hard right). This is how Logic's own AAF export does it, and it's the layout Pro Tools imports most reliably. On stereo tracks, Logic's pan knob is a balance control, so it is folded into the level of each side.

## Command line

### Install

You need Python 3.8 or newer (macOS: `python3` comes with the Xcode command-line tools, or get it from python.org).

```bash
git clone https://github.com/jayhernandez12345/logic-to-protools.git
cd logic-to-protools
python3 -m pip install .
```

That installs the `logic-to-protools` command and its one dependency, [pyaaf2](https://github.com/markreidvfx/pyaaf2) (MIT licence).

Without installing, you can also run it from the folder: `python3 -m pip install pyaaf2` once, then `./logic-to-protools "My Song.logicx"`.

### Use

```bash
logic-to-protools "/path/to/My Song.logicx"
```

This creates a folder called `My Song (Pro Tools)` in the current folder:

```
My Song (Pro Tools)/
  My Song.aaf               <- open / import this in Pro Tools
  My Song tempo map.mid     <- import this for the tempo map
  Audio Files/              <- mono WAVs the AAF points to (keep next to the .aaf)
  conversion report.txt
```

Options:

| Option | What it does |
|---|---|
| `-o FOLDER` | where to put the result |
| `--info` | just list what's in the project, write nothing |
| `--embed` | put the audio inside the .aaf (one big file, no Audio Files folder) |
| `--fps 29.97df` | override the frame rate if the report says it was guessed |
| `--audio-dir FOLDER` | extra place to look for audio files that were moved |
| `--alternative N` | use project alternative N instead of the first |

Audio in WAV and AIFF is copied exactly, bit for bit. CAF, Apple Lossless, AAC/m4a and MP3 files are decoded to 24-bit WAV with macOS's built-in `afconvert`, or with `ffmpeg` if it's installed.

## Opening the result in Pro Tools

1. Create a new Pro Tools session with the **same sample rate** and **frame rate** as in `conversion report.txt`.
2. **File > Import > Session Data…**, then choose the `.aaf`.
   - Timecode mapping: *Maintain absolute timecode values* puts bar 1 at the Logic SMPTE start.
   - Tick the options that import **volume automation** and **pan automation** from the AAF. The wording differs between Pro Tools versions.
   - Audio media: *Copy from source media* is the safest choice.
3. **File > Import > MIDI…**, choose `… tempo map.mid` and tick **Import tempo map from MIDI file**. Don't import MIDI tracks; there are none.
4. Check the points in [docs/PRO_TOOLS_CHECKLIST.md](docs/PRO_TOOLS_CHECKLIST.md).

You can also open the `.aaf` directly with **File > Open Session**. Pro Tools then asks for a new session name and settings.

## How it works

A `.logicx` project is a folder. Inside it, `Alternatives/000/ProjectData` is a binary file made of tagged records: tracks, channel strips, audio files, regions, and event lists for arrangement, tempo and automation. This tool decodes those records. [docs/FORMAT.md](docs/FORMAT.md) explains the parts it uses, so others can build on them.

## Credits

The ProjectData format is undocumented. This work builds on earlier public research:

- **logic-format-kit** by ALTARFRIFF: https://github.com/ALTARFRIFF/logic-format-kit (code MIT, docs CC BY 4.0). Channel-strip fader/pan offsets, the fader curve and the automation record layout for Logic 12.4.
- **LogicProFormatWriter** by jonkubis: https://github.com/jonkubis/LogicProFormatWriter (MIT). The record framing and sequence/event structure (`PROJECTDATA_FORMAT.md`).
- Other open projects that explored the format: logicx-analyzer, lpx-explorer, progic, chimera.
- AAF writing uses **pyaaf2** by Mark Reid (MIT).

Logic Pro and Pro Tools are trademarks of Apple Inc. and Avid Technology, Inc. This project isn't affiliated with either company.

## Licence

MIT. See [LICENSE](LICENSE).
