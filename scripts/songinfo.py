"""Read local music tags and embedded cover art without fetching external data."""
from functools import lru_cache
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess

from PIL import Image


def _clean(text):
    value = " ".join(str(text or "").replace("\x00", " ").split())
    if value.casefold().strip(" <>[]()") in {
        "unknown", "unknown artist", "unknown title", "untitled", "none", "n/a",
        "未知", "未知歌手", "未知艺术家", "未知标题", "无标题", "-", "—", "",
    }:
        return ""
    return value


def _filename(stem):
    # Only split spaced dashes, preserving hyphens in band names and titles.
    stem = re.sub(r"^\d{1,3}\s*[-–—.]\s+", "", stem)
    parts = re.split(r"\s+[-–—]\s+", stem, maxsplit=1)
    artist = _clean(parts[0]) if len(parts) == 2 else ""
    title = _clean(parts[-1])
    if re.fullmatch(r"(?:track|audio|recording)[ ._-]*\d*|\d{8,}|[a-f0-9]{24,}", title, re.I):
        title = ""
    return title, artist


def _probe_path(ff):
    binary = Path(ff)
    sibling = binary.with_name("ffprobe" + binary.suffix)
    return os.getenv("VLOG_FFPROBE") or (str(sibling) if sibling.is_file() else "ffprobe")


@lru_cache(maxsize=128)
def _probe(path, fp, mtime):
    """Cache metadata only. A changed file invalidates the entry."""
    fields = ("format_tags=title,artist,album_artist,albumartist:"
              "stream=index,codec_type:stream_disposition=attached_pic:"
              "stream_tags=title,artist,album_artist,albumartist,comment")
    raw = subprocess.check_output(
        [fp, "-v", "error", "-protocol_whitelist", "file", "-show_entries",
         fields, "-of", "json", path], stderr=subprocess.DEVNULL, timeout=12)
    data = json.loads(raw)
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    tags = {}
    for source in (audio, data.get("format", {})):
        for name, value in source.get("tags", {}).items():
            clean = _clean(value)
            if clean:
                tags[name.casefold()] = clean
    images = [s for s in streams if s.get("codec_type") == "video" and
              s.get("disposition", {}).get("attached_pic") == 1]
    # ID3 files can contain back covers as well as front covers.
    images.sort(key=lambda s: "front" not in str(s.get("tags", {})).casefold())
    return tags, images[0]["index"] if images else None


def _read(path, fp):
    try:
        if path.is_file():
            return _probe(str(path.resolve()), str(fp), path.stat().st_mtime_ns)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {}, None


def inspect_song(path, ff, fp):
    """Return a JSON-ready title, artist and has_cover flag. Prefer tagged text."""
    path = Path(path)
    tags, index = _read(path, fp or _probe_path(ff))
    title, artist = _filename(path.stem)
    return {
        "title": tags.get("title") or title,
        "artist": (tags.get("artist") or tags.get("album_artist")
                   or tags.get("albumartist") or artist),
        "has_cover": index is not None,
    }


def artwork(path, ff):
    """Decode just one attached picture as a square RGB image, or return None."""
    path = Path(path)
    _, index = _read(path, _probe_path(ff))
    if index is None:
        return None
    try:
        # Crop before scaling to preserve the aspect ratio and bound pipe size.
        filters = r"crop=min(iw\,ih):min(iw\,ih):exact=1,scale=min(768\,iw):-1:flags=lanczos"
        data = subprocess.check_output(
            [ff, "-nostdin", "-v", "error", "-protocol_whitelist", "file",
             "-i", str(path.resolve()), "-map", f"0:{index}", "-frames:v", "1",
             "-vf", filters, "-c:v", "png", "-f", "image2pipe", "-"],
            stderr=subprocess.DEVNULL, timeout=12)
        with Image.open(BytesIO(data)) as image:
            return image.convert("RGB")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
