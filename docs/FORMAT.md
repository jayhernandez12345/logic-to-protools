# Logic Pro ProjectData: the parts this tool reads

These notes come from comparing saves of the same project before and after one edit at a time (Logic Pro 12.4), checked against Apple's demo songs. They build on public work by [logic-format-kit](https://github.com/ALTARFRIFF/logic-format-kit) (docs CC BY 4.0) and [LogicProFormatWriter](https://github.com/jonkubis/LogicProFormatWriter) (MIT). All integers are little-endian. Offsets are into a record's **payload**, which comes after its 36-byte header, unless stated otherwise.

## File and records

- `My Song.logicx/Alternatives/000/ProjectData` (each alternative has its own). `MetaData.plist` next to it holds `SampleRate`, `FrameRateIndex`, `SongSignatureNumerator/Denominator`, `BeatsPerMinute` and the audio file list.
- File header: 24 bytes, starting with `23 47 c0 ab`.
- After that: records back to back, up to the end of the file. Each record has a 36-byte header:

| offset | size | meaning |
|---|---|---|
| 0x00 | 4 | tag, ASCII reversed (`gnoS` = Song, `karT` = Track, `qeSM` = sequence, `qSvE` = event list, `ivnE` = environment object, `OCuA` = audio channel strip, `lFuA` = audio file, `gRuA` = audio region) |
| 0x06 | 2 | class |
| 0x08 | 4 | idx (often a key in the high 16 bits) |
| 0x0C | 4 | ordinal (high 16 bits) |
| 0x1C | 4 | payload length |

## Sequences and events

A `qeSM` record is followed by zero or more `karT` rows and one `qSvE` event list. An event list is a stream of **16-byte units** that ends with a unit `f1 00 00 00 ff ff ff 3f …`. One event can span several units.

Timing: 960 ticks per quarter note. Positions are u32 @4 in ticks plus a 16-bit fraction @2. Bar 1 is tick **34560** in arrange events and tick **38400** in tempo and automation events.

| qeSM class | contents |
|---|---|
| 3 | tempo |
| 1 | signature / key |
| 0x16 | markers |
| 0x17 | arrangement (track rows + region placements) or one automation lane |

### Region placement (80 bytes, 5 units)

| offset | meaning |
|---|---|
| 0x00 | `0x24` audio region, `0x20` MIDI region |
| 0x02 | u16 position fraction |
| 0x04 | u32 position (− 34560 = ticks from bar 1) |
| 0x10 | u32 key of the track's `ivnE` object |
| 0x14 | track row (1-based, = order of `karT` rows) |
| 0x17 | `0x89` |
| 0x1C | `ff ff ff 3f` |
| 0x28 | u16 region number (= `gRuA` ordinal >> 16) |
| 0x2C | u16 file key (= `gRuA` idx >> 16) |
| 0x47 | `0x89` (audio) / `0x88` (MIDI) |

The arrangement is the class-0x17 sequence with the most placements that point at existing `ivnE` objects. `karT` payload @0x08 = `ivnE` key of that row.

### Tempo (32 bytes)

`0x60` | u32 @4 position (− 38400) | u32 @0x10 = BPM × 10000 | u32 @0x18 = absolute time in **1/80 frame** units.

The first tempo event's time field gives the **SMPTE start of bar 1**: field / 80 = frames at the project's nominal frame rate (checked at 25 and 30 fps).

### Automation (16 bytes)

The lane's `qeSM` payload u32 @0xEA = owning `ivnE` key. Each event: `0x50` | u32 @4 position (− 38400) | u32 @8 value / 2^24 | byte @12 parameter | byte @15 flags.

- Parameter 7 = volume (same units as the fader), 10 = pan (value − 64). Other numbers are mute, sends and plug-in parameters.
- Flag bit 0x40 marks points Logic interpolated itself (a dense cache of the curve). Other points are the user's.

## Tracks and channel strips

- **`ivnE`** (environment object): name length byte @0x9E, name @0xA0. Right after the name, padded to an even length: u16 = **channel strip ordinal + 1**. Projects saved by 12.4+ also end with a 16-byte UUID equal to the strip's `OCuA` payload `[len−48 : len−32]`.
- **`OCuA`** (channel strip):
  - @4 type: 0x40 audio, 0x41 input, 0x42 aux, 0x43 instrument, 0x46 master, 0x4c output
  - @0x3C default name (" Audio 15")
  - @0x56 format: 0 mono, 1 stereo
  - @0x58 bit0 solo
  - @0x59 pan + 64
  - @0x5A bit0 mute
  - u32 @0x74 fader / 2^24, where dB = 40·log10(v/90): 90 = 0 dB, 0 = −∞. At save time this is the automated value if the track has automation.

## Audio files and regions

- **`lFuA`**:
  - u16 @8 character count, UTF-16LE file name @10
  - folder as a C string @192 (absolute, `~/…`, or relative like `Audio Files`)
  - a descriptor starting `EVAW` (WAV) or `FFIA` (AIFF): +0x0C frames, +0x14 sample rate, +0x18 u16 channels, +0x1A u16 bits
  - compressed files (m4a/CAF) have no such descriptor
- **`gRuA`** (region): idx == its `lFuA` idx.
  - u32 @0x06 **start offset inside the file** in samples
  - u32 @0x16 **length** in samples
  - u16 @0x4A name length, name @0x4C
  - the region number is the record's ordinal >> 16
