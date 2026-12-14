import os
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

_FONT_CANDIDATES = (
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def _find_font() -> str:
    for candidate in _FONT_CANDIDATES:
        if os.path.exists(candidate):
            return candidate
    return ""


def _ff_path(path: str) -> str:
    """Escape a filesystem path for ffmpeg filter option values."""
    return Path(path).as_posix().replace(":", r"\:")


def _build_overlay_texts(item) -> tuple[str, str, str]:
    badges = [f"[{item.source}]"]
    if item.cve:
        badges.append(item.cve)
    if item.cvss:
        badges.append(f"CVSS {item.cvss}")
    if item.ransomware:
        badges.append("RANSOMWARE")
    header = " | ".join(badges)

    title = textwrap.fill(item.title.strip(), width=26)
    summary_raw = " ".join((item.summary or "").split())[:260]
    summary = textwrap.fill(summary_raw, width=38) if summary_raw else ""
    return header, title, summary


def render_video(item, out_path: str, duration: int = 8) -> str:
    """Render a 1080x1920 vertical MP4 video card for an Item using ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg no está instalado o no está disponible en PATH")

    header, title, summary = _build_overlay_texts(item)
    font_path = _find_font()
    font_opt = f"fontfile='{_ff_path(font_path)}':" if font_path else ""

    with tempfile.TemporaryDirectory() as tmpdir:
        header_file = os.path.join(tmpdir, "header.txt")
        title_file = os.path.join(tmpdir, "title.txt")
        summary_file = os.path.join(tmpdir, "summary.txt")

        with open(header_file, "w", encoding="utf-8") as f:
            f.write(header)
        with open(title_file, "w", encoding="utf-8") as f:
            f.write(title)
        with open(summary_file, "w", encoding="utf-8") as f:
            f.write(summary)

        filters = [
            (
                f"drawtext={font_opt}textfile='{_ff_path(header_file)}':expansion=none:"
                f"fontcolor=#38bdf8:fontsize=38:x=80:y=240"
            ),
            (
                f"drawtext={font_opt}textfile='{_ff_path(title_file)}':expansion=none:"
                f"fontcolor=#f8fafc:fontsize=56:line_spacing=14:x=80:y=350"
            ),
        ]
        if summary:
            filters.append(
                f"drawtext={font_opt}textfile='{_ff_path(summary_file)}':expansion=none:"
                f"fontcolor=#cbd5e1:fontsize=36:line_spacing=12:x=80:y=980"
            )

        vf = ",".join(filters)
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#0f172a:s=1080x1920:d={duration}:r=30",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            out_path,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg falló ({res.returncode}): {res.stderr.strip()}")

    return out_path
