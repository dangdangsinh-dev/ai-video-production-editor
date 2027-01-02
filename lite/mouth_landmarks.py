"""Review-only 68-point mouth geometry and optional local FaceFusion 2DFAN4 probe.

No downloads, no automatic model selection, no image/voice modification.
Optional OpenCV/ONNX Runtime/NumPy are imported only for local inference.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import statistics

FPS=25
MAX_FRAMES=205


@dataclass(frozen=True)
class MouthGeometry:
    aperture: float
    width: float


def mouth_geometry(points,confidence,*,minimum=.65):
    """68-point iBUG layout; normalize lengths by inter-eye distance.
    Return None on missing/low confidence or implausible geometry.
    """
    if type(confidence) not in (int,float) or not math.isfinite(confidence) or not minimum<=confidence<=1:
        return None
    if not isinstance(points,(tuple,list)) or len(points)!=68:
        return None
    if any(not isinstance(p,(tuple,list)) or len(p)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in p) for p in points):
        return None
    def mean(indices):
        return tuple(sum(points[i][axis] for i in indices)/len(indices) for axis in (0,1))
    eyes=math.dist(mean(range(36,42)),mean(range(42,48)))
    if eyes<8:return None
    width=math.dist(points[48],points[54])/eyes
    gap=sum(math.dist(points[a],points[b]) for a,b in ((61,67),(62,66),(63,65)))/3/eyes
    if not .2<=width<=1.6 or not 0<=gap<=.8:return None
    return MouthGeometry(gap,width)


def summarize_motion(rows,*,threshold=.025):
    """Rows are geometry or None per sequential 25fps frame.
    Deltas are proxies, not speech. Gaps never become quiet or get bridged.
    """
    if not isinstance(rows,(list,tuple)) or not 1<=len(rows)<=MAX_FRAMES:
        raise ValueError("Invalid geometry sequence")
    if type(threshold) not in (int,float) or not math.isfinite(threshold) or not 0<threshold<1:
        raise ValueError("Invalid movement threshold")
    if any(r is not None and (not isinstance(r,MouthGeometry) or
        not math.isfinite(r.aperture) or not math.isfinite(r.width) or not 0<=r.aperture<=.8 or not .2<=r.width<=1.6) for r in rows):
        raise ValueError("Invalid mouth geometry")
    # Three-frame median within contiguous valid segments to soften jitter.
    filtered=[]
    for i,r in enumerate(rows):
        if r is None:filtered.append(None);continue
        vicinity=[r]
        if i and rows[i-1] is not None:vicinity.append(rows[i-1])
        if i+1<len(rows) and rows[i+1] is not None:vicinity.append(rows[i+1])
        filtered.append(MouthGeometry(statistics.median(x.aperture for x in vicinity),
                                      statistics.median(x.width for x in vicinity)))
    changes=[None]
    for a,b in zip(filtered,filtered[1:]):
        changes.append(None if a is None or b is None else round(math.hypot(a.aperture-b.aperture,a.width-b.width),5))
    windows=[];start=None
    for i in range(len(changes)+1):
        active=i<len(changes) and changes[i] is not None and changes[i]>=threshold
        if active and start is None:start=i
        elif not active and start is not None:
            if i-start>=2:windows.append([start/FPS,i/FPS])
            start=None
    return {"frames":len(rows),"valid":sum(r is not None for r in rows),
            "unknown":sum(r is None for r in rows),"motion_windows":windows,"deltas":changes,
            "note":"Mouth geometry movement only; not speech, emotion, identity, or phoneme match."}


def _local_model_path(path):
    model=Path(path).expanduser().resolve(strict=True)
    if not model.is_file() or model.name.lower()!="2dfan4.onnx":
        raise ValueError("Select existing local FaceFusion 2dfan4.onnx; no downloads.")
    return model


def _roi_pixels(roi,w,h):
    if (not isinstance(roi,(list,tuple)) or len(roi)!=4 or
        any(type(v) not in (int,float) or not math.isfinite(v) for v in roi) or
        not 0<=roi[0]<roi[2]<=1 or not 0<=roi[1]<roi[3]<=1):
        raise ValueError("ROI must be normalized x0,y0,x1,y1 within frame")
    return (round(roi[0]*w),round(roi[1]*h),round(roi[2]*w),round(roi[3]*h))


def _load_runtime(model):
    """Load an existing CPU model and validate local detector, without downloading."""
    try:
        import cv2
        import numpy as np
        import onnxruntime as ort
    except ImportError as ex:
        raise RuntimeError("Run using the existing FaceFusion Python environment; no automatic installation.") from ex
    cv2.setNumThreads(1)
    if "CPUExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("CPU ONNX provider unavailable")
    opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
    session=ort.InferenceSession(str(model),sess_options=opts,providers=["CPUExecutionProvider"])
    inputs=session.get_inputs()
    if len(inputs)!=1 or inputs[0].name!="input" or inputs[0].type!="tensor(float)" or len(inputs[0].shape)!=4 or list(inputs[0].shape)[-3:]!=[3,256,256]:
        raise RuntimeError("Unsupported 2DFAN4 model input layout")
    cascade_path=Path(cv2.data.haarcascades)/"haarcascade_frontalface_default.xml"
    if not cascade_path.is_file():raise RuntimeError("Local OpenCV frontal-face detector missing")
    detector=cv2.CascadeClassifier(str(cascade_path))
    if detector.empty():raise RuntimeError("Local frontal-face detector unavailable")
    return cv2,np,session,detector


def check_local_model(model):
    model=_local_model_path(model)
    _load_runtime(model)
    return {"check":"ready","provider":"CPUExecutionProvider","note":"Model input and detector loaded; no landmark inference yet."}


def probe_local(video,model,roi=(0,0,1,1)):
    """Experimental CPU adapter: local Haar frontal face + existing 2DFAN4.
    Refuse ambiguous/no faces and incompatible model outputs; never identify people.
    """
    video=Path(video).expanduser().resolve(strict=True)
    if not video.is_file() or video.suffix.lower() not in {".mp4",".mov",".avi",".mkv",".webm"}:
        raise ValueError("Select local video")
    model=_local_model_path(model)
    _roi_pixels(roi,100,100)
    cv2,np,session,detector=_load_runtime(model)
    cap=cv2.VideoCapture(str(video))
    rows=[];statuses=[];previous_small=None
    try:
        fps=cap.get(cv2.CAP_PROP_FPS);count=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not cap.isOpened() or not math.isfinite(fps) or abs(fps-FPS)>.01 or not math.isfinite(count) or not 1<=count<=MAX_FRAMES or count!=int(count):
            raise ValueError("Expected local 25fps clip, at most 205 frames")
        for _ in range(int(count)):
            ok,frame=cap.read()
            if not ok:raise RuntimeError("Incomplete decode")
            h,w=frame.shape[:2]
            scale=min(1,720/max(h,w))
            if scale<1:frame=cv2.resize(frame,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
            h,w=frame.shape[:2]
            # Do not compute a geometry delta across a possible scene cut.
            small=cv2.resize(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(24,24),interpolation=cv2.INTER_AREA)
            cut=previous_small is not None and float(cv2.absdiff(previous_small,small).mean())>32
            previous_small=small
            if cut:
                rows.append(None);statuses.append("possible scene cut");continue
            x0,y0,x1,y1=_roi_pixels(roi,w,h)
            if x1-x0<32 or y1-y0<32:raise ValueError("Face ROI too small")
            gray=cv2.cvtColor(frame[y0:y1,x0:x1],cv2.COLOR_BGR2GRAY)
            boxes=detector.detectMultiScale(gray,scaleFactor=1.1,minNeighbors=5,minSize=(32,32))
            if len(boxes)!=1:
                rows.append(None);statuses.append("no unique frontal face");continue
            x,y,bw,bh=(int(v) for v in boxes[0]);x+=x0;y+=y0
            # Map face box into centered 256px crop with a surrounding margin.
            factor=195/max(bw,bh)
            matrix=np.array([[factor,0,128-factor*(x+bw/2)],[0,factor,128-factor*(y+bh/2)]],dtype=np.float32)
            crop=cv2.warpAffine(frame,matrix,(256,256),borderMode=cv2.BORDER_REPLICATE)
            tensor=np.ascontiguousarray(crop.transpose(2,0,1)[None],dtype=np.float32)/255
            outputs=session.run(None,{"input":tensor})
            if len(outputs)!=2:raise RuntimeError("Unsupported 2DFAN4 output count")
            points,heat=outputs
            if (points.ndim!=3 or points.shape[0]!=1 or points.shape[1]!=68 or points.shape[2]<2 or
                heat.ndim!=4 or heat.shape[:2]!=(1,68) or not np.isfinite(points).all() or not np.isfinite(heat).all()):
                raise RuntimeError("Unsupported or nonfinite 2DFAN4 output layout")
            xy=points[0,:,:2]*4
            xy=cv2.transform(xy.reshape(1,68,2),cv2.invertAffineTransform(matrix)).reshape(68,2)
            confidence=float(np.clip(heat.max(axis=(2,3)).mean()/.9,0,1))
            geometry=mouth_geometry(xy.astype(float).tolist(),confidence)
            rows.append(geometry);statuses.append("geometry" if geometry else "low confidence or invalid geometry")
        ok,_=cap.read()
        if ok:raise RuntimeError("Unexpected additional video frames")
    finally:cap.release()
    result=summarize_motion(rows);result["status"]=statuses
    result["geometry"]=[None if r is None else {"aperture":r.aperture,"width":r.width} for r in rows]
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video",type=Path,nargs="?");parser.add_argument("model",type=Path,nargs="?")
    parser.add_argument("--check-model",type=Path)
    parser.add_argument("--roi",type=float,nargs=4,default=(0,0,1,1))
    args=parser.parse_args()
    if args.check_model is not None:
        if args.video or args.model:parser.error("--check-model is exclusive")
        print(json.dumps(check_local_model(args.check_model),ensure_ascii=False))
    else:
        if not args.video or not args.model:parser.error("video and model required")
        print(json.dumps(probe_local(args.video,args.model,args.roi),ensure_ascii=False))


if __name__=="__main__":main()
