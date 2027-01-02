"""Experimental, manual mouth-only post-processing of a Creative Studio comparison.

Left = normalized original, right = AI result. Neither source nor project is
modified. This is a review clip, NOT an approved/importable lip-sync result.
Requires FFmpeg/FFprobe; no model, NumPy, network or new inference.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import struct
import tempfile

FPS = 25
MAX_FRAMES = 205


def validate_track(track, width, height, count):
    """Keyframes: [frame, mouth_x, mouth_y, radius_x, radius_y] in half-frame pixels."""
    if not isinstance(track, list) or not 1 <= len(track) <= count:
        raise ValueError("Invalid mouth keyframe list")
    last = -1
    for point in track:
        if not isinstance(point, list) or len(point) != 5:
            raise ValueError("Expected [frame,x,y,rx,ry]")
        frame, x, y, rx, ry = point
        if type(frame) is not int or not last < frame < count:
            raise ValueError("Keyframes must be strictly increasing")
        if any(type(n) not in (int, float) or not math.isfinite(n) for n in point[1:]):
            raise ValueError("Invalid keyframe coordinates")
        if not (2 <= rx <= width / 5 and 2 <= ry <= height / 8
                and rx <= x < width - rx and ry <= y < height - ry):
            raise ValueError("Mouth mask outside allowed bounds")
        last = frame
    if track[0][0] != 0 or last != count - 1:
        raise ValueError("Track must cover first and last frame")


def region_at(track, frame):
    for a, b in zip(track, track[1:]):
        if a[0] <= frame <= b[0]:
            f = (frame-a[0])/(b[0]-a[0])
            return tuple(x+(y-x)*f for x,y in zip(a[1:],b[1:]))
    if frame == track[-1][0]:
        return tuple(track[-1][1:])
    raise ValueError("Untracked frame")


def checked_strength(strength):
    if type(strength) not in (int, float) or not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError("Strength must be between 0 and 1")
    return strength


def intervention_schedule(count, strength=1.0, protected=(), fade_frames=3):
    """Protected ranges are inclusive frame pairs; ramp outside those ranges."""
    strength = checked_strength(strength)
    if type(count) is not int or not 1 <= count <= MAX_FRAMES:
        raise ValueError("Invalid frame count")
    if type(fade_frames) is not int or not 0 <= fade_frames <= FPS:
        raise ValueError("Invalid fade length")
    ranges = []
    for span in protected:
        if (not isinstance(span, (list, tuple)) or len(span) != 2 or
                any(type(n) is not int for n in span) or not 0 <= span[0] <= span[1] < count):
            raise ValueError("Invalid protected frame range")
        ranges.append(span)
    result = []
    for frame in range(count):
        distance = min((max(start-frame, frame-end, 0) for start,end in ranges), default=fade_frames+1)
        t = min(1.0, distance/(fade_frames+1))
        result.append(strength*t*t*(3-2*t))
    return result


def quiet_ranges(pcm, count, *, dbfs=-40, min_frames=4):
    """Find sustained low RMS, not speech, emotion, or lip-motion recognition."""
    if type(count) is not int or not 1 <= count <= MAX_FRAMES:
        raise ValueError("Invalid frame count")
    samples_per_frame = 16000 // FPS
    if len(pcm) != count*samples_per_frame*2:
        raise ValueError("PCM does not match preview duration")
    threshold = 32768**2 * 10**(dbfs/10)
    ranges = []
    start = None
    for frame in range(count+1):
        quiet = False
        if frame < count:
            samples = struct.unpack_from(f"<{samples_per_frame}h", pcm, frame*samples_per_frame*2)
            quiet = sum(s*s for s in samples) <= threshold*samples_per_frame
        if quiet and start is None:
            start = frame
        elif not quiet and start is not None:
            if frame-start >= min_frames:
                ranges.append((start, frame-1))
            start = None
    return ranges


def blend_frame(pair, width, height, region, strength=1.0):
    """Copy original RGB bytes outside a feathered ellipse; only mix inside."""
    strength = checked_strength(strength)
    stride = width * 3
    if len(pair) != stride * 2 * height:
        raise ValueError("Incomplete comparison frame")
    out = bytearray(stride * height)
    for row in range(height):
        out[row*stride:(row+1)*stride] = pair[row*stride*2:row*stride*2+stride]
    if strength == 0:
        return bytes(out)
    x, y, rx, ry = region
    for iy in range(max(0, math.floor(y-ry)), min(height, math.ceil(y+ry)+1)):
        for ix in range(max(0, math.floor(x-rx)), min(width, math.ceil(x+rx)+1)):
            distance = math.hypot((ix-x)/rx,(iy-y)/ry)
            if distance >= 1:
                continue
            t = min(1.0, (1-distance)/0.42)
            weight = strength*t*t*(3-2*t)
            dst = iy*stride+ix*3
            src = iy*stride*2+stride+ix*3
            for c in range(3):
                out[dst+c] = round(out[dst+c]*(1-weight)+pair[src+c]*weight)
    return bytes(out)


def preview(source, output, track, *, ffmpeg="ffmpeg", ffprobe="ffprobe",
            strength=1.0, protected=(), preserve_quiet=False):
    source = Path(source).resolve(strict=True)
    output = Path(output).absolute()
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_symlink():
        raise ValueError("Choose a NEW MP4 output")
    info = json.loads(subprocess.check_output([ffprobe,"-v","error","-show_streams","-of","json",str(source)],timeout=15))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    w, h = v["width"]//2, v["height"]
    n = int(v["nb_frames"])
    if (v["width"] != w*2 or w%2 or h%2 or not (16<=w<=720 and 16<=h<=720)
            or not 1<=n<=MAX_FRAMES or v["r_frame_rate"]!="25/1" or v["avg_frame_rate"]!="25/1"):
        raise ValueError("Expected Creative Studio 25fps side-by-side comparison, max 8.2s")
    if not any(s["codec_type"]=="audio" for s in info["streams"]):
        raise ValueError("Comparison has no review audio")
    validate_track(track,w,h,n)
    # Validate manually protected ranges before decoding audio.
    protected = tuple(protected)
    intervention_schedule(n,strength,protected)
    if preserve_quiet:
        pcm = subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(source),
            "-map","0:a:0","-vn","-ac","1","-ar","16000","-af","apad",
            "-t",f"{n/FPS:.6f}","-f","s16le","-"],timeout=30)
        protected += tuple(quiet_ranges(pcm,n))
    schedule = intervention_schedule(n,strength,protected)
    # Stream frames: bounded RAM, no multi-hundred-MB raw video temp file.
    with tempfile.TemporaryDirectory(prefix=".mouth-preview-",dir=output.parent) as tmp:
        staged = Path(tmp)/"preview.mp4"
        with tempfile.TemporaryFile() as logs:
            dec = subprocess.Popen([ffmpeg,"-nostdin","-v","error","-i",str(source),"-map","0:v:0",
                "-an","-threads","1","-pix_fmt","rgb24","-f","rawvideo","-"],stdout=subprocess.PIPE,stderr=logs)
            enc = None
            try:
                enc = subprocess.Popen([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
                    "-s",f"{w}x{h}","-r",str(FPS),"-i","-","-i",str(source),"-map","0:v:0","-map","1:a:0",
                    "-c:v","libx264","-preset","fast","-crf","17","-pix_fmt","yuv420p","-threads","1",
                    "-c:a","copy","-t",f"{n/FPS:.6f}","-movflags","+faststart",str(staged)],stdin=subprocess.PIPE,stderr=logs)
                for frame in range(n):
                    data = dec.stdout.read(w*h*6)
                    enc.stdin.write(blend_frame(data,w,h,region_at(track,frame),schedule[frame]))
                if dec.stdout.read(1) or dec.wait(timeout=15):
                    raise RuntimeError("Unexpected decoded frame count")
                enc.stdin.close()
                if enc.wait(timeout=30):
                    raise RuntimeError("Preview encode failed")
            finally:
                for proc in (dec,enc):
                    if proc is not None:
                        if proc.poll() is None:
                            proc.kill()
                        proc.wait()
                        if proc.stdin is not None: proc.stdin.close()
                        if proc.stdout is not None: proc.stdout.close()
        check=json.loads(subprocess.check_output([ffprobe,"-v","error","-show_streams","-of","json",str(staged)],timeout=15))
        video=next(s for s in check["streams"] if s["codec_type"]=="video")
        if (video["width"],video["height"],int(video["nb_frames"]))!=(w,h,n) or not any(s["codec_type"]=="audio" for s in check["streams"]):
            raise RuntimeError("Preview verification failed")
        os.link(staged, output)  # exclusive publication; never replace an existing clip
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison",type=Path)
    parser.add_argument("track",type=Path,help="JSON keyframe list; manually mark mouth on both halves")
    parser.add_argument("output",type=Path)
    parser.add_argument("--strength",type=float,default=1.0,help="AI blend strength from 0 to 1")
    parser.add_argument("--protect",type=Path,help="JSON list of inclusive protected frame ranges")
    parser.add_argument("--preserve-quiet",action="store_true",help="Preserve sustained low-energy audio sections")
    args=parser.parse_args()
    protected=json.loads(args.protect.read_text(encoding="utf-8")) if args.protect else ()
    print(preview(args.comparison,args.output,json.loads(args.track.read_text(encoding="utf-8")),
                  strength=args.strength,protected=protected,preserve_quiet=args.preserve_quiet))


if __name__=="__main__":
    main()
