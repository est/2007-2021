#!/usr/bin/env python3
"""Generate the published AVIF posters from the archived originals.

Writes 300px-wide AVIF (quality 58) to assets/posters/<id>.avif, which is the
only poster format tracked in git and served by the page. The WebP files that
fetch_posters.py drops into assets/posters/ are local-only intermediates
(git-ignored) and are left untouched.

Usage:
  python scripts/convert_avif.py [--width 300] [--quality 58] [--speed 6] [--workers 6] [--force]
"""
from __future__ import annotations

import argparse
import io
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / "cache" / "posters-orig"
PUBLIC = ROOT / "assets" / "posters"


def original_for(sid: str) -> Path | None:
    for ext in (".jpg", ".png", ".webp"):
        p = ORIG / f"{sid}{ext}"
        if p.exists():
            return p
    return None


def convert(sid: str, width: int, quality: int, speed: int, force: bool) -> tuple[str, int, int]:
    """Returns (sid, avif_bytes, elapsed_ms); avif_bytes == -1 means skipped."""
    out = PUBLIC / f"{sid}.avif"
    if out.exists() and not force:
        return sid, -1, 0
    src = original_for(sid)
    if src is None:
        return sid, -2, 0
    t0 = time.time()
    im = Image.open(src).convert("RGB")
    w, h = im.size
    if w > width:
        im = im.resize((width, max(1, round(h * width / w))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "AVIF", quality=quality, speed=speed)
    data = buf.getvalue()
    out.write_bytes(data)
    return sid, len(data), int((time.time() - t0) * 1000)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=300)
    ap.add_argument("--quality", type=int, default=58)
    ap.add_argument("--speed", type=int, default=6, help="libavif speed (0 slowest/best .. 10 fastest)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    ids = sorted({p.stem for p in PUBLIC.glob("*.webp")} | {p.stem for p in PUBLIC.glob("*.avif")})
    print(f"posters: {len(ids)}")
    t0 = time.time()
    done = 0
    avif_total = 0
    webp_total = sum((PUBLIC / f"{sid}.webp").stat().st_size for sid in ids if (PUBLIC / f"{sid}.webp").exists())
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(convert, sid, args.width, args.quality, args.speed, args.force) for sid in ids]
        for fut in as_completed(futs):
            sid, nbytes, _ms = fut.result()
            done += 1
            if nbytes >= 0:
                avif_total += nbytes
            elif nbytes == -2:
                failed.append(sid)
            if done % 100 == 0 or done == len(ids):
                print(f"  {done}/{len(ids)}  {time.time() - t0:.0f}s  avif_total={avif_total/1e6:.1f}MB")
    avif_total = sum(p.stat().st_size for p in PUBLIC.glob("*.avif"))
    n_avif = len(list(PUBLIC.glob("*.avif")))
    ratio = avif_total / webp_total if webp_total else 0.0
    print(f"avif files: {n_avif}  total={avif_total/1e6:.1f}MB  webp total={webp_total/1e6:.1f}MB  "
          f"ratio={ratio:.2f}  elapsed={time.time() - t0:.0f}s  failed={len(failed)}")
    if failed:
        print("failed:", failed[:10])


if __name__ == "__main__":
    main()
