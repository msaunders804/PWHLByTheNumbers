"""
download_clips.py — Cut a list of YouTube clips into clips/<YYYY-MM-DD>/.

Manifest is a JSON list (written by the what-we-learned-clips skill):
    [
      {"name": "BOS_Fillier_goahead", "url": "https://youtu.be/...", "start": "1:02:10", "end": "1:02:28"},
      {"name": "NY_Fillier_EN",       "url": "https://youtu.be/...", "start": "1:44:05", "duration": 15}
    ]
Times are H:MM:SS, MM:SS or seconds. Use "end" or "duration" (seconds).

Usage:
    python -m pwhl_btn.jobs.download_clips manifest.json
    python -m pwhl_btn.jobs.download_clips manifest.json --date 2026-12-07 --vertical
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CLIPS_DIR = REPO_ROOT / "clips"

WINGET = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
YTDLP_FALLBACK  = WINGET / "yt-dlp.yt-dlp_Microsoft.Winget.Source_8wekyb3d8bbwe/yt-dlp.exe"
FFMPEG_FALLBACK = WINGET / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"


def find_ytdlp() -> str:
    exe = shutil.which("yt-dlp") or (str(YTDLP_FALLBACK) if YTDLP_FALLBACK.exists() else None)
    if not exe:
        sys.exit("yt-dlp not found. Install with: winget install yt-dlp.yt-dlp")
    return exe


def find_ffmpeg_dir() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return str(Path(exe).parent)
    hits = sorted(FFMPEG_FALLBACK.glob("ffmpeg-*/bin/ffmpeg.exe"))
    if not hits:
        sys.exit("ffmpeg not found. Install with: winget install Gyan.FFmpeg")
    return str(hits[-1].parent)


def to_seconds(t) -> float:
    if isinstance(t, (int, float)):
        return float(t)
    parts = [float(p) for p in str(t).strip().split(":")]
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs


def hms(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "clip"


def make_vertical(src: Path, dst: Path, ffmpeg_dir: str):
    """1080x1920: center-crop landscape sources to 9:16, scale vertical ones."""
    ffmpeg = str(Path(ffmpeg_dir) / "ffmpeg")
    vf = ("crop='if(gt(iw/ih,9/16),ih*9/16,iw)':'if(gt(iw/ih,9/16),ih,iw*16/9)',"
          "scale=1080:1920,setsar=1")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-vf", vf,
                    "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", str(dst)],
                   check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--date", default=date.today().isoformat(), help="subfolder name (default: today)")
    ap.add_argument("--vertical", action="store_true", help="also write 1080x1920 copies to <date>/vertical/")
    ap.add_argument("--pad", type=float, default=0, help="seconds of padding added before start and after end")
    args = ap.parse_args()

    clips = json.loads(args.manifest.read_text(encoding="utf-8"))
    out_dir = CLIPS_DIR / args.date
    out_dir.mkdir(parents=True, exist_ok=True)
    ytdlp, ffmpeg_dir = find_ytdlp(), find_ffmpeg_dir()

    ok, failed = [], []
    for i, c in enumerate(clips, 1):
        name = safe_name(c["name"])
        start = max(0.0, to_seconds(c["start"]) - args.pad)
        end = (to_seconds(c["end"]) if "end" in c else to_seconds(c["start"]) + float(c["duration"])) + args.pad
        if end <= start:
            print(f"[{i}/{len(clips)}] {name}: end is before start, skipped")
            failed.append(name); continue
        dst = out_dir / f"{name}.mp4"
        print(f"[{i}/{len(clips)}] {name}: {hms(start)} - {hms(end)}", flush=True)
        r = subprocess.run([
            ytdlp, c["url"],
            "-S", "vcodec:h264,acodec:aac",
            "--download-sections", f"*{hms(start)}-{hms(end)}",
            "--force-keyframes-at-cuts",
            "--merge-output-format", "mp4",
            "--ffmpeg-location", ffmpeg_dir,
            "--no-playlist", "--force-overwrites", "--quiet", "--no-warnings", "--progress",
            "-o", str(dst),
        ])
        if r.returncode != 0 or not dst.exists():
            print(f"    FAILED (yt-dlp exit {r.returncode})")
            failed.append(name); continue
        if args.vertical:
            (out_dir / "vertical").mkdir(exist_ok=True)
            make_vertical(dst, out_dir / "vertical" / dst.name, ffmpeg_dir)
        ok.append(dst)

    print(f"\nSaved {len(ok)} clip(s) to {out_dir}")
    for p in ok:
        print(f"  {p.name}")
    if failed:
        print(f"Failed: {', '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
