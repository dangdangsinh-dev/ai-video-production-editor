"""Experimental seeded mouth-region motion probe, not facial landmark recognition.

Local FFmpeg, standard library. A manually marked mouth anchor is required at
the start and after cuts/lost tracking. No image modification or auto-import.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import subprocess

FPS=25
MAX_FRAMES=205


@dataclass(frozen=True)
class MotionFrame:
    frame: int
    center: tuple[int,int] | None
    motion: float | None
    reason: str


def _patch(frame,w,h,x,y,rx,ry,step=2):
    if not (rx<=x<w-rx and ry<=y<h-ry):return None
    return tuple(frame[j*w+i] for j in range(y-ry,y+ry+1,step)
                 for i in range(x-rx,x+rx+1,step))


def _difference(a,b):
    if a is None or b is None or len(a)!=len(b):return math.inf
    return sum(abs(x-y) for x,y in zip(a,b))/len(a)


def _texture(p):
    return max(p)-min(p) if p else 0


def _cut_difference(a,b,w,h):
    return sum(abs(a[y*w+x]-b[y*w+x]) for y in range(0,h,12) for x in range(0,w,12))/(
        math.ceil(w/12)*math.ceil(h/12))


def track_motion(frames,w,h,seeds,*,search=5,match_limit=18.0,motion_threshold=8.0,max_anchor_gap=25):
    """Seeds map frame index to integer (center x,y, radii x,y) on decoded gray grid.
    Track a patch above mouth using bounded template matching; disable on poor match/cut.
    Motion is gray patch difference after approximate translation compensation.
    """
    if type(w) is not int or type(h) is not int or not (32<=w<=720 and 32<=h<=720):
        raise ValueError("Invalid probe dimensions")
    if (type(search) is not int or not 1<=search<=8 or not 0<match_limit<=50 or not 0<motion_threshold<=50
            or type(max_anchor_gap) is not int or not 1<=max_anchor_gap<=25):
        raise ValueError("Invalid tracker settings")
    if not isinstance(seeds,dict) or not seeds or 0 not in seeds:
        raise ValueError("First mouth seed required")
    for idx,anchor in seeds.items():
        if (type(idx) is not int or not 0<=idx<MAX_FRAMES or not isinstance(anchor,(tuple,list)) or len(anchor)!=4
            or any(type(v) is not int for v in anchor)):
            raise ValueError("Invalid mouth seed")
        x,y,rx,ry=anchor
        if not (4<=rx<=w//5 and 3<=ry<=h//8 and rx<=x<w-rx and 2*ry<=y<h-ry):
            raise ValueError("Seed outside supported region")
    output=[];template=None;previous=None;prior_mouth=None;center=None;anchor_frame=None
    for idx,frame in enumerate(frames):
        if idx>=MAX_FRAMES or len(frame)!=w*h:raise ValueError("Unexpected frame count or dimensions")
        reason="tracked";motion=None
        if idx in seeds:
            x,y,rx,ry=seeds[idx];anchor_frame=idx
            # Upper lip and chin are deforming; use upper-face texture instead.
            tx=max(3,round(rx*.95));ty=max(2,round(ry*.75));offset=round(ry*1.4)
            template=_patch(frame,w,h,x,y-offset,tx,ty)
            center=(x,y) if _texture(template)>=12 else None
            reason="seed" if center else "low-texture seed"
            prior_mouth=None
        elif center is not None:
            if idx-anchor_frame>=max_anchor_gap:
                center=None;reason="anchor expired"
            elif _cut_difference(previous,frame,w,h)>32:
                center=None;reason="possible cut"
            else:
                x,y=center;matches=[]
                for dy in range(-search,search+1):
                    for dx in range(-search,search+1):
                        nx,ny=x+dx,y+dy
                        if not (rx<=nx<w-rx and 2*ry<=ny<h-ry):continue
                        patch=_patch(frame,w,h,nx,ny-offset,tx,ty)
                        score=_difference(template,patch)
                        matches.append((score,abs(dx)+abs(dy),ny,nx))
                best=min(matches,default=(math.inf,0,0,0))
                # Reject weak or ambiguous matching far away from the best location.
                alternative=min((m[0] for m in matches if abs(m[2]-best[2])+abs(m[3]-best[3])>=4),default=math.inf)
                if best[0]>match_limit or alternative-best[0]<.35:
                    center=None;reason="uncertain tracking"
                else:center=(best[3],best[2])
        else:reason="needs new seed"
        if center is not None:
            mouth=_patch(frame,w,h,*center,rx,ry,step=2)
            if prior_mouth is not None:motion=round(_difference(prior_mouth,mouth),2)
            prior_mouth=mouth
        else:prior_mouth=None
        output.append(MotionFrame(idx,center,motion,reason))
        previous=frame
    if not output or max(seeds)>=len(output):raise ValueError("Seed outside decoded clip")
    # Require >=2 consecutive moving measurements; isolated spikes not windows.
    windows=[];start=None
    for idx in range(len(output)+1):
        active=idx<len(output) and output[idx].motion is not None and output[idx].motion>=motion_threshold
        if active and start is None:start=idx
        elif not active and start is not None:
            if idx-start>=2:windows.append((start/FPS,idx/FPS))
            start=None
    return tuple(output),tuple(windows)


def probe_video(path,seeds,*,ffmpeg="ffmpeg",ffprobe="ffprobe",motion_threshold=8.0):
    """Inputs use original frame pixels. Decode downscaled gray, at most 205 frames."""
    path=Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {".mp4",".mov",".mkv",".webm",".avi"}:
        raise ValueError("Select local video")
    info=json.loads(subprocess.check_output([ffprobe,"-v","error","-protocol_whitelist","file,pipe","-show_streams","-of","json",str(path)],timeout=15))
    v=next(s for s in info["streams"] if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic"))
    ow,oh=v["width"],v["height"]
    duration=float(v["duration"])
    if not math.isfinite(duration) or not 0<duration<=MAX_FRAMES/FPS:
        raise ValueError("Mouth probe supports clips up to 8.2s")
    scale=min(.5,360/max(ow,oh));w,h=round(ow*scale),round(oh*scale)
    if min(w,h)<32:raise ValueError("Video too small")
    if not isinstance(seeds,list):raise ValueError("Seeds must be [frame,x,y,rx,ry] list")
    scaled={}
    for point in seeds:
        if (not isinstance(point,list) or len(point)!=5 or type(point[0]) is not int or
            any(type(n) not in (int,float) or not math.isfinite(n) for n in point[1:]) or point[0] in scaled):
            raise ValueError("Invalid or repeated seed")
        i,x,y,rx,ry=point;scaled[i]=(round(x*w/ow),round(y*h/oh),round(rx*w/ow),round(ry*h/oh))
    data=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-protocol_whitelist","file,pipe","-i",str(path),
        "-map","0:V:0","-an","-sn","-dn","-vf",f"fps=25,scale={w}:{h},format=gray",
        "-frames:v",str(MAX_FRAMES+1),"-f","rawvideo","-"],timeout=30)
    size=w*h
    if len(data)%size or len(data)//size>MAX_FRAMES:raise ValueError("Unexpected frame count")
    rows,windows=track_motion((data[i:i+size] for i in range(0,len(data),size)),w,h,scaled,motion_threshold=motion_threshold)
    return {"schemaVersion":1,"fps":FPS,"width":w,"height":h,"frames":len(rows),
            "tracked":sum(r.center is not None for r in rows),
            "windows":[list(x) for x in windows],
            "samples":[{"frame":r.frame,"center":r.center,"motion":r.motion,"status":r.reason} for r in rows],
            "note":"Review-only movement proxy. Seeds required at least every second and after cuts/loss. Tracking can drift despite acceptance; no automatic facial landmarks, speech, emotion, or lip-sync guarantee."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path);parser.add_argument("seeds",type=Path)
    args=parser.parse_args()
    print(json.dumps(probe_video(args.video,json.loads(args.seeds.read_text(encoding="utf-8"))),ensure_ascii=False))


if __name__=="__main__":main()
