"""Offline Whisper adapter for Quick Voice. A single model instance is reused
for blank slots, without shifting their timing or modifying existing edits."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import wave

SR=16000
MAX_MS=120000
MAX_ROWS=60

def validate_plan(plan):
    if (not isinstance(plan,dict) or set(plan)!={"version","mode","duration_ms","slots"}
        or type(plan["version"]) is not int or plan["version"]!=1
        or plan["mode"] not in ("fill","split") or type(plan["duration_ms"]) is not int
        or not 100<=plan["duration_ms"]<=MAX_MS or not isinstance(plan["slots"],list)):
        raise ValueError("Kế hoạch nhận dạng không hợp lệ.")
    slots=plan["slots"]
    if plan["mode"]=="split":
        if slots:raise ValueError("Chế độ tự chia mốc không nhận đoạn cố định.")
    elif not 1<=len(slots)<=MAX_ROWS:raise ValueError("Cần 1–60 đoạn trống.")
    last=0;seen=set()
    for row in slots:
        if (not isinstance(row,dict) or set(row)!={"index","start_ms","end_ms"}
            or any(type(row[k]) is not int for k in ("index","start_ms","end_ms"))
            or not 0<=row["index"]<MAX_ROWS or row["index"] in seen
            or not last<=row["start_ms"]<=row["end_ms"]-100
            or row["end_ms"]>plan["duration_ms"]):
            raise ValueError("Mốc nhận dạng bị lỗi hoặc chồng lấn.")
        seen.add(row["index"]);last=row["end_ms"]
    return plan

def _read_mono(path,ms):
    with wave.open(str(path),"rb") as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth(),f.getcomptype())!=(SR,1,2,"NONE"):
            raise ValueError("Whisper cần WAV mono PCM 16 kHz.")
        n=f.getnframes();expected=ms*16
        if abs(n-expected)>16 or n>SR*121:raise ValueError("WAV không cùng thời lượng kế hoạch.")
        raw=f.readframes(n)
    if len(raw)!=n*2:raise ValueError("WAV thiếu dữ liệu.")
    return (raw+b"\0"*32)[:expected*2]

def _write_mono(path,raw):
    if path.exists() or path.is_symlink():raise FileExistsError("Tệp tạm đã tồn tại.")
    with wave.open(str(path),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(SR);f.writeframes(raw)

def _segments(engine,path):
    segments,_=engine.transcribe(str(path),language="vi",task="transcribe",beam_size=3,
                                 vad_filter=True,condition_on_previous_text=False)
    return segments

def run(model,audio,plan,folder,engine_factory=None):
    """Use only the given local model; return text per slot or whole-clip SRT."""
    from creative_studio_lite import checked_asr_model,segments_to_srt
    plan=validate_plan(plan);model=checked_asr_model(model);folder=Path(folder)
    audio=Path(audio);raw=_read_mono(audio,plan["duration_ms"])
    out=folder/("recognized.json" if plan["mode"]=="fill" else "recognized.srt")
    if out.exists() or out.is_symlink():raise FileExistsError("Kết quả nhận dạng đã tồn tại.")
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
    if engine_factory is None:
        try:from faster_whisper import WhisperModel as engine_factory
        except ImportError as e:raise RuntimeError("Python đã chọn chưa có faster-whisper.") from e
    engine=engine_factory(str(model),device="cpu",compute_type="int8",local_files_only=True)
    if not engine.model.is_multilingual:raise ValueError("Chọn Whisper đa ngôn ngữ, không chọn bản chỉ tiếng Anh.")
    if plan["mode"]=="split":
        text=segments_to_srt(_segments(engine,audio),plan["duration_ms"]/1000)
        with out.open("x",encoding="utf-8") as f:f.write(text)
        return out
    results=[]
    for slot in plan["slots"]:
        i,a,b=(slot[k] for k in ("index","start_ms","end_ms"))
        piece=folder/f"asr-slot-{i}.wav"
        _write_mono(piece,raw[a*32:b*32])
        try:
            # Empty or unrecognized segments remain blank. No generated
            # transcript is ever treated as a confirmed quote.
            text=" ".join(" ".join(s.text.split()) for s in _segments(engine,piece)).strip()
            if len(text)>500 or any(ord(c)<32 for c in text):
                raise ValueError("Lời nhận dạng quá dài hoặc không hợp lệ; chia đoạn ngắn hơn.")
            results.append({"index":i,"text":text})
        finally:piece.unlink(missing_ok=True)
    with out.open("x",encoding="utf-8") as f:
        json.dump({"version":1,"rows":results},f,ensure_ascii=False)
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("model");parser.add_argument("audio");parser.add_argument("plan");parser.add_argument("folder")
    args=parser.parse_args();p=Path(args.plan)
    if p.stat().st_size>64*1024:raise ValueError("Kế hoạch nhận dạng quá lớn.")
    run(args.model,args.audio,json.loads(p.read_text(encoding="utf-8")),args.folder)

if __name__=="__main__":
    try:main()
    except Exception as e:
        print(str(e),file=sys.stderr);sys.exit(1)
