"""Read-only camera and music inventory. Contact sheets show relative source seconds."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fractions import Fraction
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import av
except (ImportError, OSError):
    av = None

VIDEO = set("mp4 mov m4v mkv avi webm mts m2ts mxf mpg mpeg wmv 3gp flv ts".split())
AUDIO = set("mp3 wav flac aif aiff m4a aac alac wma ac3 opus ogg oga mka caf weba mp2".split())
TILE = (320, 180)


def _natural(path):
    return [int(x) if i % 2 else x for i, x in enumerate(re.split(r"(\d+)", str(path).casefold()))]


def _discover(inputs, out, skipped):
    paths = set()
    for raw in inputs:
        src = Path(raw).expanduser().resolve()
        if src.is_file():
            paths.add(src)
        elif src.is_dir():
            for root, dirs, files in os.walk(src):
                p = Path(root)
                dirs[:] = [s for s in dirs if not s.casefold().startswith((".", "vlogoutput"))
                           and (p / s).resolve() != out]
                for s in files:
                    if not s.startswith(".") and Path(s).suffix[1:].lower() in VIDEO | AUDIO:
                        paths.add((p / s).resolve())
        else:
            skipped.append({"path": str(src), "reason": "File or directory missing"})
    seen = set()
    for path in sorted(paths, key=_natural):
        if out in path.parents or any(d.name.lower().startswith("vlogoutput") for d in path.parents):
            continue
        ext = path.suffix[1:].lower()
        if ext not in VIDEO | AUDIO:
            skipped.append({"path": str(path), "reason": "Unsupported input"})
            continue
        try:
            stat = path.stat()
            key = (stat.st_dev, stat.st_ino) if stat.st_ino else path
            if key not in seen:
                seen.add(key)
                yield path
        except OSError as error:
            skipped.append({"path": str(path), "reason": str(error)})


def _capture_time(path, stream, container):
    # e.g. CAM_20240101120000, PXL_20240101_120000, 2024-01-01 12.00.00
    match = re.search(r"(?<!\d)(20\d\d)[-_.]?(\d\d)[-_.]?(\d\d)[ T_.-]?(\d\d)[-_.:]?(\d\d)[-_.:]?(\d\d)", path.stem)
    if match:
        try:
            return datetime(*map(int, match.groups())).isoformat(), "filename"
        except ValueError:
            pass
    for key, label in [("com.apple.quicktime.creationdate", "quicktime"), ("creation_time", "creation_time")]:
        for meta in [container, stream]:
            try:
                stamp = datetime.fromisoformat(meta["tags"][key].replace("Z", "+00:00"))
                if stamp.year >= 1980:
                    if stamp.tzinfo and label == "creation_time":
                        stamp = stamp.astimezone()
                    return stamp.replace(tzinfo=None).isoformat(timespec="seconds"), label
            except (KeyError, ValueError, OverflowError):
                pass
    return datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"), "mtime"


def _rate(*values):
    for value in values:
        try:
            n = float(Fraction(str(value).replace(":", "/")))
            if 0 < n and math.isfinite(n):
                return n
        except (ValueError, ZeroDivisionError, OverflowError):
            pass
    return 0.


def _probe(path, fp):
    fields = ("format=duration:format_tags=creation_time,com.apple.quicktime.creationdate:"
              "stream=index,codec_type,width,height,duration,r_frame_rate,avg_frame_rate,"
              "color_transfer,sample_aspect_ratio:stream_disposition=attached_pic:"
              "stream_tags=creation_time,rotate:stream_side_data=rotation")
    raw = subprocess.run([fp, "-v", "error", "-show_entries", fields, "-of", "json", str(path)],
                         capture_output=True, check=True, timeout=60)
    data = json.loads(raw.stdout)
    streams, fmt = data["streams"], data.get("format", {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    video = next((s for s in streams if s["codec_type"] == "video" and not
                  s.get("disposition", {}).get("attached_pic") and s.get("width") and s.get("height")), None)
    primary = audio if path.suffix[1:].lower() in AUDIO else video
    if not primary:
        raise ValueError("Missing playable stream")
    duration = _rate(primary.get("duration"), fmt.get("duration"))
    if not duration:
        raise ValueError("No finite duration")
    item = dict(path=str(path), duration=duration)
    if primary is audio:
        return item
    rotation = next((s["rotation"] for s in video.get("side_data_list", []) if "rotation" in s),
                    video.get("tags", {}).get("rotate", 0))
    rotation = int(round(float(rotation))) % 360
    sar = _rate(video.get("sample_aspect_ratio"), 1)
    w, h = max(1, round(video["width"] * sar)), video["height"]
    if rotation in (90, 270):
        w, h = h, w
    stamp, source = _capture_time(path, video, fmt)
    item.update(width=w, height=h, rotation=rotation, stream_index=video["index"], has_audio=bool(audio),
                fps=_rate(video.get("avg_frame_rate"), video.get("r_frame_rate"), 30),
                time=stamp, time_source=source, color_transfer=video.get("color_transfer", ""))
    return item


def _quality(im, t):
    # Rank comparable source instants. Never discard a narrative moment solely for darkness.
    y = np.asarray(im.convert("L"), dtype=np.float32)
    contrast = float(y.std())
    lap = 4*y[1:-1, 1:-1] - y[2:, 1:-1] - y[:-2, 1:-1] - y[1:-1, 2:] - y[1:-1, :-2]
    detail = float(lap.std()) if lap.size else 0.
    clipped = float(((y < 10) | (y > 248)).mean())
    score = (1 - clipped)**.7 * min(1, contrast / 21) * (1 - math.exp(-detail / 17))
    return dict(t=round(t, 5), score=round(score, 4), luma=round(float(y.mean()), 1),
                detail=round(detail, 1), clipped=round(clipped, 3))


def _ff_still(item, t, ff):
    cmd = [ff, "-nostdin", "-v", "error", "-ss", f"{t:.6f}", "-threads", "2", "-i", item["path"],
           "-map", f"0:{item['stream_index']}", "-frames:v", "1", "-vf",
           "scale=320:180:force_original_aspect_ratio=decrease", "-c:v", "png", "-f", "image2pipe", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True, timeout=40)
    return Image.open(BytesIO(raw.stdout)).convert("RGB")


def _stills(item, ff):
    dur = item["duration"]
    count = min(42, max(1, min(3, math.ceil(dur / 3)), math.ceil(dur / 14)))
    targets = [(i + .5)*dur / count for i in range(count)]
    images = []
    if av is not None:
        try:
            with av.open(item["path"]) as reader:
                stream = reader.streams[item["stream_index"]]
                stream.thread_count = 2
                if dur / count >= 3:
                    stream.codec_context.skip_frame = "NONKEY"
                base = float(stream.time_base)
                start = stream.start_time or 0
                w, h = item["width"], item["height"]
                scale = min(TILE[0] / w, TILE[1] / h)
                tw, th = max(2, round(w * scale)), max(2, round(h * scale))
                if item["rotation"] in (90, 270):
                    tw, th = th, tw
                for t in targets:
                    reader.seek(start + int(t/base), stream=stream)
                    for frame in reader.decode(stream):
                        second = (frame.pts - start)*base if frame.pts is not None else t
                        if second < 0 or (not frame.key_frame and second < t-.04):
                            continue
                        if second >= dur or abs(second - t) > min(1.5, dur / count * .46):
                            break
                        im = frame.reformat(width=tw, height=th, format="rgb24").to_image()
                        if item["rotation"]:
                            im = im.rotate(item["rotation"], expand=True)
                        images.append((t, second, im))
                        break
        except Exception:
            # Some container/codec pairs only support seeking through FFmpeg.
            pass
    found = {t for t, _, _ in images}
    for t in targets:
        if t not in found:
            try:
                images.append((t, t, _ff_still(item, t, ff)))
            except (subprocess.SubprocessError, OSError):
                continue
    if not images:
        images.append((0, 0, _ff_still(item, 0, ff)))
    images.sort(key=lambda row: row[0])
    item["samples"] = [_quality(im, stamp) for _, stamp, im in images]
    return [im for _, _, im in images]


def _sheets(videos, frames, out):
    try:
        font = ImageFont.truetype("arialbd.ttf", 16)
    except OSError:
        try:
            font = ImageFont.load_default(size=16)
        except TypeError:
            font = ImageFont.load_default()
    pages = []
    entries = [(item["id"], sample, im) for item in videos
               for sample, im in zip(item["samples"], frames[item["path"]])]
    for offset in range(0, len(entries), 20):
        batch = entries[offset:offset+20]
        page = Image.new("RGB", (4*324, math.ceil(len(batch)/4)*207), "#16191f")
        draw = ImageDraw.Draw(page)
        for i, (code, sample, im) in enumerate(batch):
            x, y = 324*(i % 4), 207*(i // 4)
            page.paste(ImageOps.pad(im, TILE, color="#07080a"), (x+2, y+2))
            draw.text((x+6, y+184), f"{code}    +{sample['t']:.2f}s", fill="#ffdf8c", font=font)
            draw.text((x+242, y+184), f"Q {sample['score']:.2f}", fill="#b6c8dd", font=font)
        target = out / f"sheet-{len(pages)+1:03d}.jpg"
        page.save(target, quality=90)
        pages.append(str(target))
    return pages


def scan(inputs, out, ff, fp):
    """Read mixed files/folders, returning JSON-safe inventory and paths to review JPEGs.

    Video timestamps are local wall-clock values. mtime is a sorting hint only.
    Dimensions include display rotation. Scores are 0..1 and measure visual clarity only.
    """
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    videos, music, skipped, frames = [], [], [], {}

    def inspect(path):
        try:
            item = _probe(path, fp)
            return item, _stills(item, ff) if "width" in item else None
        except Exception as error:
            err = getattr(error, "stderr", None)
            reason = err.decode("utf-8", errors="replace").strip() if err else str(error)
            return None, dict(path=str(path), reason=reason[:350])

    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, result in pool.map(inspect, _discover(inputs, out, skipped)):
            if item is None:
                skipped.append(result)
            elif result is None:
                music.append(item)
            else:
                frames[item["path"]] = result
                videos.append(item)
    videos.sort(key=lambda item: (item["time"], _natural(item["path"])))
    for i, item in enumerate(videos, 1):
        item["id"] = f"V{i:03}"
    for i, item in enumerate(music, 1):
        item["id"] = f"M{i:02}"
    return dict(videos=videos, music=music, skipped=skipped, sheets=_sheets(videos, frames, out))
