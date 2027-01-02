"""Experimental, local foreground/ambience analysis for short dialogue clips.

This is a signal-processing heuristic, NOT ASR, AI source separation or
speaker diarization. Require clear quiet intervals and a dominant center
foreground; keep stereo residual from the source, not synthesized ambience.
The parent validates exact PCM reconstruction before accepting a result.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import sys

RATE=48000
MAX_SEC=30
LABELS=("","Nhóm A · âm vực thấp","Nhóm B · âm vực cao")

def _runs(mask):
    result=[];start=None
    for i,yes in enumerate(mask):
        if yes and start is None:start=i
        elif not yes and start is not None:result.append((start,i));start=None
    if start is not None:result.append((start,len(mask)))
    return result

def _pitch_profile(samples,np,signal):
    # Periodicity only, not a speaker embedding. Use the first strong peak
    # to reduce octave errors, and leave irregular/unvoiced sections unknown.
    y=signal.resample_poly(samples,1,6)
    y=signal.sosfilt(signal.butter(2,[70,1200],btype="bandpass",fs=8000,output="sos"),y)
    vals=[]
    for i in range(0,len(y)-400+1,160):
        w=y[i:i+400];w=w-w.mean()
        if np.sqrt(np.mean(w*w))<.003:continue
        ac=signal.correlate(w,w,mode="full",method="fft")[399:]
        ac/=max(float(ac[0]),1e-10)
        peaks=signal.find_peaks(ac[16:115])[0]+16
        if not len(peaks):continue
        peak=max(float(ac[p]) for p in peaks)
        if peak<.42:continue
        p=next(p for p in peaks if ac[p]>=max(.42,peak*.88))
        vals.append(8000./p)
    if len(vals)<8:return None
    low,med,high=[float(x) for x in np.percentile(vals,[20,50,80])]
    if high/low>1.8:return None
    return low,med,high,len(vals)

def _groups(profiles):
    """Two *acoustic* groups only when ranges are disjoint by a margin.
    A single speaker can still change pitch; labels must be reviewed."""
    labels=[""]*len(profiles)
    known=sorted((p[1],i,p) for i,p in enumerate(profiles) if p is not None)
    if len(known)<2:return labels
    candidates=[]
    for k in range(1,len(known)):
        left,right=known[:k],known[k:]
        gap=min(x[2][0] for x in right)/max(x[2][2] for x in left)
        ratio=min(x[0] for x in right)/max(x[0] for x in left)
        if gap>=1.15 and ratio>=1.40:candidates.append((gap,k))
    if not candidates:return labels
    _,k=max(candidates)
    for _,i,_ in known[:k]:labels[i]=LABELS[1]
    for _,i,_ in known[k:]:labels[i]=LABELS[2]
    return labels

def analyze_pcm(raw):
    """Return exact complementary stereo PCM16 bytes and tentative slots."""
    try:import numpy as np;from scipy import signal,ndimage
    except ImportError as e:raise RuntimeError("Cần NumPy và SciPy đã cài; có thể dùng Python trong Voice AI.") from e
    if len(raw)%4 or not RATE<=len(raw)//4<=RATE*MAX_SEC:
        raise ValueError("Phân tích nhanh nhận clip 1–30 giây.")
    pcm=np.frombuffer(raw,dtype="<i2").reshape(-1,2).astype(np.int32)
    center=pcm.mean(axis=1,dtype=np.float32)/32768.
    side=(pcm[:,0]-pcm[:,1]).astype(np.float32)/65536.
    frames=len(center);step=960
    pad=(-frames)%step
    m=np.pad(center,(0,pad)).reshape(-1,step);d=np.pad(side,(0,pad)).reshape(-1,step)
    mr=np.sqrt(np.mean(m*m,axis=1));sr=np.sqrt(np.mean(d*d,axis=1))
    noise=float(np.percentile(mr,20));loud=float(np.percentile(mr,95))
    if not math.isfinite(noise+loud) or loud<.006 or loud<max(noise,1e-6)*5:
        raise ValueError("Không đủ khoảng nổi bật và khoảng nghỉ rõ. Dùng SRT/Whisper hoặc Demucs.")
    activity=(mr>max(noise*3.0,loud*.045,.0015))&(mr>sr*2.7)
    quiet=(mr<=max(noise*1.7,.00035)) & (mr <= sr*3.3+.0003)
    # A quiet stereo component must be measurable; never call a mono vocal
    # cancellation a complete extraction of the original environment.
    if np.count_nonzero(quiet)<max(16,round(len(mr)*.07)) or max((b-a for a,b in _runs(quiet)),default=0)<10:
        raise ValueError("Không tìm được khoảng nền stereo đủ rõ; hãy dùng stem riêng hoặc Demucs.")
    if float(np.median(sr[quiet]))<.00015 or np.mean(activity)>.88:
        raise ValueError("Audio gần mono hoặc ít khoảng nghỉ; chưa thể tách nền an toàn bằng chế độ nhẹ.")
    if not np.any(activity) or float(np.median(mr[activity]/(sr[activity]+1e-7)))<4.0:
        raise ValueError("Âm thanh nổi bật không đủ tập trung ở giữa stereo.")
    # Join syllable gaps up to 280 ms; remove isolated activity below 120 ms.
    for a,b in _runs(~activity):
        if a and b<len(activity) and b-a<=14:activity[a:b]=True
    for a,b in _runs(activity):
        if b-a<6:activity[a:b]=False
    intervals=[]
    for a,b in _runs(activity):
        start=max(0,a*20-140);end=min(frames//48,b*20+140)
        if intervals and start<=intervals[-1][1]:
            intervals[-1]=(intervals[-1][0],max(end,intervals[-1][1]))
        elif end-start>=100:intervals.append((start,end))
    if not 1<=len(intervals)<=60:raise ValueError("Không có đoạn thoại ứng viên rõ hoặc vượt 60 đoạn.")
    profiles=[_pitch_profile(center[a*48:b*48],np,signal) for a,b in intervals]
    labels=_groups(profiles)
    # Learn stationary center noise only from quiet regions, excluding short
    # boundaries (where words can leak into the estimate).
    f,t,z=signal.stft(center,fs=RATE,nperseg=1536,noverlap=1152,boundary="zeros")
    qindex=np.clip((t*50).astype(int),0,len(quiet)-1)
    qframes=quiet[qindex]
    if np.count_nonzero(qframes)<15:raise ValueError("Mẫu nền quá ngắn.")
    power=np.abs(z)**2
    n=np.maximum(np.median(power[:,qframes],axis=1)*1.6,1e-14)
    ratio=power/(n[:,None]+1e-20)
    mask=ndimage.gaussian_filter(np.maximum(0,(ratio-1.6)/(ratio+.001)),(.7,1.0))
    gate=np.zeros_like(t)
    for a,b in intervals:
        # Work only in proposed windows. Soft edges protect short pauses.
        aa=a/1000;bb=b/1000
        rising=np.clip((t-aa)/.035,0,1) if a else np.ones_like(t)
        falling=np.clip((bb-t)/.035,0,1) if b<frames//48 else np.ones_like(t)
        gate=np.maximum(gate,rising*falling)
    mask=np.clip(mask,0,.998)*gate[None,:]
    _,v=signal.istft(z*mask,fs=RATE,nperseg=1536,noverlap=1152)
    v=np.pad(v,(0,max(0,frames-len(v))))[:frames]
    vi=np.repeat(np.rint(v*32768).clip(-32768,32767).astype(np.int32)[:,None],2,axis=1)
    # Clamp voice estimate to the feasible range so both PCM16 stems sum to
    # the source without wraparound, even on a clipped transient.
    lo=np.maximum(-32768,np.max(pcm-32767,axis=1))[:,None]
    hi=np.minimum(32767,np.min(pcm+32768,axis=1))[:,None]
    vi=np.clip(vi,lo,hi);bed=pcm-vi
    if not np.array_equal(vi+bed,pcm):raise RuntimeError("Tách PCM không tái hợp được.")
    rows=[{"start_ms":a,"end_ms":b,"speaker":label,
           "pitch_hz":round(p[1],1) if p else None} for (a,b),label,p in zip(intervals,labels,profiles)]
    return vi.astype("<i2").tobytes(),bed.astype("<i2").tobytes(),rows

def main():
    from quick_voice import _pcm,_write_pcm
    parser=argparse.ArgumentParser()
    parser.add_argument("original");parser.add_argument("folder")
    args=parser.parse_args();folder=Path(args.folder)
    if not folder.is_dir():raise ValueError("Thiếu thư mục xử lý.")
    voice,bed,rows=analyze_pcm(_pcm(Path(args.original)))
    for name in ("speech.wav","background.wav","analysis.json"):
        if (folder/name).exists() or (folder/name).is_symlink():raise FileExistsError("Tệp phân tích đã tồn tại.")
    _write_pcm(folder/"speech.wav",voice);_write_pcm(folder/"background.wav",bed)
    (folder/"analysis.json").write_text(json.dumps({"version":1,"rows":rows},ensure_ascii=False),encoding="utf-8")

if __name__=="__main__":
    try:main()
    except Exception as e:
        print(str(e),file=sys.stderr);sys.exit(1)
