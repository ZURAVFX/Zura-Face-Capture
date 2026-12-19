"""Normalise the selected section before tracking so all consumers share one clock."""

import json
import math
import os
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess

from . import MAX_EDGE, MAX_FRAMES


@dataclass(frozen=True)
class Video:
    path: Path
    count: int
    fps: Fraction
    width: int
    height: int
    audio: bool

    @property
    def size(self):
        return self.width, self.height


def run(tool, *args):
    exe = shutil.which(tool)
    if not exe:
        raise ValueError(f"Install FFmpeg with ffprobe and add its bin folder to PATH. Missing {tool}.")
    result = subprocess.run(
        [exe, "-hide_banner", "-loglevel", "error", *args], stdin=subprocess.DEVNULL,
        capture_output=True, encoding="utf-8", errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode:
        detail = result.stderr.strip()[-500:]
        raise ValueError(f"{tool} could not process the video. {detail}")
    return result.stdout


def probe(path):
    if not path.is_file():
        raise ValueError(f"Video not found: {path.name}")
    info = json.loads(run("ffprobe", "-protocol_whitelist", "file", "-show_streams",
                          "-show_format", "-print_format", "json", str(path)))
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("Choose footage with a video stream.")
    w, h = video.get("width", 0), video.get("height", 0)
    if min(w, h) < 32 or max(w, h) > MAX_EDGE:
        raise ValueError(f"Video dimensions must be between 32 and {MAX_EDGE} pixels per side.")
    for field in ("avg_frame_rate", "r_frame_rate"):
        try:
            fps = Fraction(video[field]).limit_denominator(100000)
            if fps > 0:
                break
        except (ZeroDivisionError, ValueError, KeyError):
            pass
    else:
        raise ValueError("The frame rate could not be read. Convert to constant frame rate MP4.")
    if not 1 <= fps <= 120:
        raise ValueError("Use footage between 1 and 120 frames per second.")
    count = int(video.get("nb_frames") or 0)
    return Video(path, count, fps, w, h, any(s["codec_type"] == "audio" for s in streams))


def prepare(path, output, start, duration):
    original = probe(path)
    fps = original.fps
    if duration and round(duration * fps) < 1:
        raise ValueError("Select at least one video frame.")
    # Cap the encode even if source metadata is missing or wrong.
    clip = ["-t", f"{duration:.9f}"] if duration else []
    filters = f"fps={fps}:start_time=0,pad=ceil(iw/2)*2:ceil(ih/2)*2"
    run("ffmpeg", "-nostdin", "-n", "-protocol_whitelist", "file", "-ss", f"{start:.9f}",
        "-i", str(path), *clip, "-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "-1",
        "-map_chapters", "-1", "-vf", filters, "-frames:v", str(MAX_FRAMES + 1),
        "-c:v", "libx264", "-preset", "veryfast", "-threads", "4", "-crf", "14",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-af", "aresample=async=1:first_pts=0", "-movflags", "+faststart", str(output))
    result = probe(output)
    if not result.count:
        raise ValueError("No video frames in the selected time range.")
    if result.count > MAX_FRAMES:
        raise ValueError(f"Select up to {MAX_FRAMES} frames ({MAX_FRAMES / float(fps):.2f} seconds here).")
    return result


class FrameStream:
    """Provide the two sequential passes that GNM needs without buffering the shot."""

    def __init__(self, video, progress):
        self.video = video
        self.progress = progress

    def __len__(self):
        return self.video.count

    def __getitem__(self, index):
        # GNM only queries video[0] for dimensions before iterating the footage.
        if index != 0:
            raise IndexError(index)
        import numpy as np
        return np.empty((self.video.height, self.video.width, 3), dtype=np.uint8)

    def __iter__(self):
        import cv2
        cap = cv2.VideoCapture(str(self.video.path), cv2.CAP_FFMPEG,
                               [cv2.CAP_PROP_N_THREADS, 2])
        try:
            for i in range(len(self)):
                ok, bgr = cap.read()
                if not ok or bgr.shape[1::-1] != self.video.size:
                    raise ValueError(f"Frame {i + 1} did not decode at the expected size.")
                if self.progress and i % 5 == 0:
                    self.progress(8 + int(22 * i / len(self)), f"Tracking frame {i + 1} of {len(self)}")
                yield cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        finally:
            cap.release()
