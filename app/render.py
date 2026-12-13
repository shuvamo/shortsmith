"""Turns images + voiceover into a 1080x1920 MP4 with burned-in captions."""
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30


@lru_cache
def font_path(devanagari: bool) -> str:
    family = "Noto Sans Devanagari:bold" if devanagari else "DejaVu Sans:bold"
    return subprocess.check_output(["fc-match", "-f", "%{file}", family], text=True)


def chunks(text: str, size: int = 3):
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


def caption_png(text: str, path: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    face = font_path(any("ऀ" <= ch <= "ॿ" for ch in text))
    size = 84
    while True:
        font = ImageFont.truetype(face, size)
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and draw.textlength(trial, font=font) > W - 160:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        if size <= 40 or all(draw.textlength(x, font=font) <= W - 160 for x in lines):
            break
        size -= 6
    y = int(H * 0.66)
    for x in lines:
        draw.text((W / 2, y), x, font=font, anchor="ma", fill="white",
                  stroke_width=8, stroke_fill="black")
        y += int(size * 1.35)
    img.save(path)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def ffmpeg(*args):
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)],
                         capture_output=True, text=True, timeout=900)
    if res.returncode:
        raise RuntimeError("ffmpeg failed: " + res.stderr[-500:])


def render_scene(image: Path, audio: Path, narration: str, out: Path):
    duration = wav_seconds(audio) + 0.25
    frames = int(duration * FPS) + 1
    parts = chunks(narration)
    total = sum(len(p) for p in parts)
    inputs = ["-i", image, "-i", audio]
    graph = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
             f"zoompan=z='1+0.10*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
             f":d={frames}:s={W}x{H}:fps={FPS}[v0]")
    start = 0.0
    for i, part in enumerate(parts):
        # Caption timing is estimated from text length within the scene.
        end = start + wav_seconds(audio) * len(part) / total
        png = out.with_name(f"{out.stem}_c{i}.png")
        caption_png(part, png)
        inputs += ["-i", png]
        graph += f";[v{i}][{i+2}:v]overlay=enable='gte(t,{start:.3f})*lt(t,{end:.3f})'[v{i+1}]"
        start = end
    ffmpeg(*inputs, "-filter_complex", graph, "-map", f"[v{len(parts)}]", "-map", "1:a",
           "-af", "apad", "-t", f"{duration:.3f}", "-r", FPS,
           "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", out)


def concat(clips: list, out: Path):
    listing = out.with_name("clips.txt")
    listing.write_text("".join(f"file '{c.name}'\n" for c in clips))
    ffmpeg("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy",
           "-movflags", "+faststart", out)
