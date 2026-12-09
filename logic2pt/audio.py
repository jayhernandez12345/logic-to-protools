"""Minimal, dependency-free WAV/AIFF reading and mono WAV writing.

Pro Tools imports AAF sessions most reliably when every clip points at a
mono WAV file (this is also how Logic's own AAF export does it), so each
channel of a source file is written out as its own mono WAV.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass

WAVE_FORMAT_PCM = 1
WAVE_FORMAT_FLOAT = 3
WAVE_FORMAT_EXTENSIBLE = 0xFFFE


class AudioFormatError(Exception):
    pass


@dataclass
class AudioInfo:
    channels: int
    sample_rate: int
    bits: int
    frames: int
    is_float: bool
    big_endian: bool
    data_offset: int
    data_size: int


def _ext80(b: bytes) -> float:
    exp = ((b[0] & 0x7F) << 8) | b[1]
    mant = int.from_bytes(b[2:10], "big")
    if exp == 0 and mant == 0:
        return 0.0
    sign = -1 if b[0] & 0x80 else 1
    return sign * mant * 2.0 ** (exp - 16383 - 63)


def probe(path: str) -> AudioInfo:
    with open(path, "rb") as fh:
        head = fh.read(12)
        if len(head) < 12:
            raise AudioFormatError("file too short")
        if head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE":
            return _probe_wav(fh)
        if head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
            return _probe_aiff(fh, head[8:12] == b"AIFC")
    raise AudioFormatError("not a plain WAV or AIFF file")


def _probe_wav(fh) -> AudioInfo:
    fmt = None
    while True:
        h = fh.read(8)
        if len(h) < 8:
            break
        cid, size = h[:4], struct.unpack("<I", h[4:])[0]
        if cid == b"fmt ":
            fmt = fh.read(size)
            if size & 1:
                fh.read(1)
        elif cid == b"data":
            if fmt is None:
                raise AudioFormatError("WAV data before fmt chunk")
            tag, ch, sr, _, align, bits = struct.unpack("<HHIIHH", fmt[:16])
            if tag == WAVE_FORMAT_EXTENSIBLE and len(fmt) >= 26:
                tag = struct.unpack("<H", fmt[24:26])[0]
            if tag not in (WAVE_FORMAT_PCM, WAVE_FORMAT_FLOAT):
                raise AudioFormatError("compressed WAV (format %d) not supported" % tag)
            start = fh.tell()
            fh.seek(0, 2)
            size = min(size, fh.tell() - start)
            width = (bits + 7) // 8
            return AudioInfo(ch, sr, bits, size // (width * ch), tag == WAVE_FORMAT_FLOAT,
                             False, start, size)
        else:
            fh.seek(size + (size & 1), 1)
    raise AudioFormatError("WAV file has no data chunk")


def _probe_aiff(fh, aifc: bool) -> AudioInfo:
    comm = None
    while True:
        h = fh.read(8)
        if len(h) < 8:
            break
        cid, size = h[:4], struct.unpack(">I", h[4:])[0]
        if cid == b"COMM":
            comm = fh.read(size)
            if size & 1:
                fh.read(1)
        elif cid == b"SSND":
            if comm is None:
                raise AudioFormatError("AIFF sound data before COMM chunk")
            ch, frames, bits = struct.unpack(">hIh", comm[:8])
            sr = int(round(_ext80(comm[8:18])))
            is_float = False
            big = True
            if aifc and len(comm) >= 22:
                comp = comm[18:22]
                if comp in (b"NONE", b"twos"):
                    pass
                elif comp == b"sowt":
                    big = False
                elif comp in (b"fl32", b"FL32"):
                    is_float, bits = True, 32
                elif comp in (b"fl64", b"FL64"):
                    is_float, bits = True, 64
                else:
                    raise AudioFormatError("compressed AIFF (%s) not supported" % comp.decode("latin1"))
            offset = struct.unpack(">I", fh.read(4))[0]
            fh.read(4)
            start = fh.tell() + offset
            width = (bits + 7) // 8
            return AudioInfo(ch, sr, bits, frames, is_float, big, start, frames * width * ch)
        else:
            fh.seek(size + (size & 1), 1)
    raise AudioFormatError("AIFF file has no sound data")


def decode_to_wav(src: str, dst: str) -> str:
    """Decode any other audio file (CAF, m4a, ALAC, MP3...) to 24-bit WAV.

    Uses macOS's built-in afconvert, or ffmpeg if installed. Returns "" on
    success or a short error message.
    """
    import shutil
    import subprocess

    tools = []
    if shutil.which("afconvert"):
        tools.append(["afconvert", "-f", "WAVE", "-d", "LEI24", src, dst])
    if shutil.which("ffmpeg"):
        tools.append(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-c:a", "pcm_s24le", dst])
    if not tools:
        return "install ffmpeg to convert this kind of file"
    last = ""
    for cmd in tools:
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
        except (OSError, subprocess.SubprocessError) as e:
            last = str(e)
            continue
        if r.returncode == 0 and os.path.isfile(dst):
            try:
                probe(dst)
                return ""
            except AudioFormatError as e:
                last = str(e)
        else:
            last = (r.stderr or b"").decode("utf-8", "replace").strip()[:200] or "decoder failed"
    return last


def wav_header(channels: int, sample_rate: int, bits: int, frames: int, is_float: bool) -> bytes:
    width = (bits + 7) // 8
    data_size = frames * width * channels
    tag = WAVE_FORMAT_FLOAT if is_float else WAVE_FORMAT_PCM
    fmt = struct.pack("<HHIIHH", tag, channels, sample_rate, sample_rate * width * channels,
                      width * channels, bits)
    pad = data_size & 1     # RIFF chunks are padded to an even length
    return (b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + data_size + pad) + b"WAVE" +
            b"fmt " + struct.pack("<I", len(fmt)) + fmt +
            b"data" + struct.pack("<I", data_size))


def split_to_mono(path: str, info: AudioInfo, outputs: dict) -> None:
    """Write channels of `path` to mono WAV files.

    outputs: {channel_index: output_path}
    """
    width = (info.bits + 7) // 8
    with open(path, "rb") as fh:
        fh.seek(info.data_offset)
        data = fh.read(info.data_size)
    frames = len(data) // (width * info.channels)
    data = data[:frames * width * info.channels]
    stride = width * info.channels
    for ch, out_path in outputs.items():
        mono = bytearray(frames * width)
        for k in range(width):
            # little-endian output: byte k of each output sample comes from
            # byte k (LE source) or byte width-1-k (BE source)
            src = (width - 1 - k) if info.big_endian else k
            mono[k::width] = data[ch * width + src::stride]
        if width == 1 and info.big_endian:
            # AIFF 8-bit is signed, WAV 8-bit is unsigned
            mono = bytearray((b + 128) & 0xFF for b in mono)
        with open(out_path, "wb") as out:
            out.write(wav_header(1, info.sample_rate, info.bits, frames, info.is_float))
            out.write(mono)
            if len(mono) & 1:
                out.write(b"\0")
