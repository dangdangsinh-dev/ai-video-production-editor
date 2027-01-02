"""Non-destructive quick dialogue from the original clip, with a fixed timeline.

Mixed source audio is never labelled as an isolated voice. A modified render
requires an explicitly clean speech track or user-supplied aligned stems.
Model inference stays external and optional; no SDK, models or credentials
are included in the editor.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from pathlib import Path
import math
import json
from array import array
import sys
import os
import re
import subprocess
import tempfile
import threading
import time
import wave

from assembly_workflow import read_subtitles
from voice_video_bridge import digest

RATE=48000
MAX_SEC=120
MAX_TURNS=60
EFFECTS={"natural":"Tự nhiên","deep":"Trầm","bright":"Cao, sáng","child":"Trẻ em (giả lập)",
         "robot":"Robot","phone":"Điện thoại","radio":"Bộ đàm"}
ACTIONS={"keep":"Giữ nguyên","effect":"Hiệu ứng trực tiếp","replace":"Thay bản thu/TTS","seed":"Seed-VC (thử nghiệm)"}

@dataclass(frozen=True)
class ClipInfo:
    path:Path
    seconds:float
    frames:int
    video_codec:str
    width:int
    height:int
    audio_offset:float
    source_hash:str

@dataclass(frozen=True)
class Turn:
    start_ms:int
    end_ms:int
    text:str
    speaker:str=""
    action:str="keep"
    effect:str="natural"
    pitch:float=0.
    volume:float=0.
    replacement:Path|None=None
    reference:Path|None=None
    consent:bool=False
    source_start_ms:int|None=None
    source_end_ms:int|None=None

@dataclass(frozen=True)
class AnalysisResult:
    turns:tuple[Turn,...]
    speech:Path
    background:Path
    pitches:tuple[float|None,...]

@dataclass(frozen=True)
class SeedConfig:
    script:Path
    python:Path

@dataclass(frozen=True)
class ExportResult:
    movie:Path
    srt:Path|None
    changed:int

def _media(path,extensions):
    p=Path(path).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in extensions or not 0<p.stat().st_size<=750*1024*1024:
        raise ValueError("Chọn tệp media hợp lệ trên máy (tối đa 750 MB).")
    return p

def _audio(path):return _media(path,{".wav",".mp3",".m4a",".aac",".flac",".ogg",".opus"})

def inspect_clip(path):
    from creative_studio_lite import probe,executable
    p=_media(path,{".mp4",".mov",".m4v"})
    info=probe(p,executable("ffprobe"))
    v=next((x for x in info["streams"] if x.get("codec_type")=="video"),None)
    a=next((x for x in info["streams"] if x.get("codec_type")=="audio"),None)
    if v is None or a is None:raise ValueError("Video phải có hình ảnh và âm thanh gốc.")
    try:
        # Require the video stream duration, not a possibly longer audio stream.
        seconds=float(v["duration"]);offset=float(a.get("start_time",0))-float(v.get("start_time",0))
        w,h=int(v["width"]),int(v["height"])
    except (KeyError,ValueError,TypeError) as ex:raise ValueError("Không xác định được thời lượng hoặc mốc luồng.") from ex
    if not math.isfinite(seconds) or not .1<=seconds<=MAX_SEC or not math.isfinite(offset) or abs(offset)>2 or not (w>0 and h>0):
        raise ValueError("Chế độ nhanh nhận clip 0,1–120 giây, mốc audio/video lệch tối đa 2 giây.")
    return ClipInfo(p,seconds,round(seconds*RATE),v["codec_name"],w,h,offset,digest(p))

def verify_clip(info):
    if digest(info.path)!=info.source_hash:raise ValueError("Video nguồn đã thay đổi; chọn lại clip.")

def _new_output(path,suffix):
    p=Path(path).expanduser().absolute()
    if p.suffix.lower()!=suffix or not p.parent.is_dir():raise ValueError("Chọn tên đầu ra "+suffix+" trong thư mục đã có.")
    if p.exists() or p.is_symlink():raise FileExistsError("Chọn tên tệp mới; không ghi đè.")
    return p

def _pcm(path):
    with wave.open(str(path),"rb") as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth(),f.getcomptype())!=(RATE,2,2,"NONE"):
            raise ValueError("PCM phải là WAV 48 kHz stereo 16 bit.")
        if f.getnframes()<=0 or f.getnframes()>RATE*(MAX_SEC+5):raise ValueError("Thời lượng PCM ngoài giới hạn.")
        frames=f.getnframes();data=f.readframes(frames)
        if len(data)!=frames*4:raise ValueError("WAV thiếu dữ liệu.")
        return data

def _write_pcm(path,data):
    if not data or len(data)%4:raise ValueError("PCM không hợp lệ.")
    with wave.open(str(path),"wb") as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(RATE);f.writeframes(data)

def _decode(path,output,cancelled,filters="",limit=MAX_SEC+3):
    from creative_studio_lite import executable,run_ffmpeg
    args=["-i",path,"-map","0:a:0","-vn","-t",str(limit),"-ac","2","-ar",str(RATE),"-c:a","pcm_s16le"]
    if filters:args+=["-af",f"aresample={RATE},"+filters]
    run_ffmpeg(executable("ffmpeg"),args+[output],cancelled)
    return _pcm(output)

def _source_pcm(info,work,cancelled):
    filters=["asetpts=PTS-STARTPTS"]
    if info.audio_offset>.0005:filters.append(f"adelay={round(info.audio_offset*1000)}:all=1")
    elif info.audio_offset<-.0005:filters.extend([f"atrim=start={-info.audio_offset:.8f}","asetpts=PTS-STARTPTS"])
    # The complete video slot is represented; silence padding is only for the
    # track edges, never an attempt to shorten a spoken take.
    filters.extend([f"apad=whole_dur={info.frames/RATE:.8f}",f"atrim=end_sample={info.frames}"])
    raw=_decode(info.path,work/"original.wav",cancelled,",".join(filters),info.seconds+.10)
    if abs(len(raw)//4-info.frames)>2:raise ValueError("Không chuẩn hóa được mốc âm thanh của video.")
    raw=(raw+b"\0"*8)[:info.frames*4]
    _write_pcm(work/"original.wav",raw)
    return raw

def extract_audio(info,output,cancelled=None):
    from creative_studio_lite import publish_exclusive
    cancelled=cancelled or threading.Event();output=_new_output(output,".wav");verify_clip(info)
    with tempfile.TemporaryDirectory(prefix=".quick-extract-",dir=output.parent) as tmp:
        work=Path(tmp);_source_pcm(info,work,cancelled);verify_clip(info)
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        publish_exclusive(work/"original.wav",output)
    return output

def load_turns(path,info,*,speaker_prefix=True):
    normalized,_,intervals=read_subtitles(path,include_intervals=True)
    blocks=normalized.strip().split("\n\n")
    rows=[]
    for block,(a,b) in zip(blocks,intervals):
        text=" ".join(block.splitlines()[2:]);name,sep,rest=text.partition(":")
        # A short prefix is merely a label from existing SRT, not diarization.
        speaker=name.strip() if speaker_prefix and sep and 1<=len(name)<=28 and rest.strip() else ""
        rows.append(Turn(round(a*1000),round(b*1000),rest.strip() if speaker else text,speaker))
    return checked_turns(rows,info)

def checked_turns(turns,info):
    if not 1<=len(turns)<=MAX_TURNS:raise ValueError("Cần 1–60 đoạn thoại mỗi clip.")
    result=[];previous=0
    for t in turns:
        if (not isinstance(t,Turn) or type(t.start_ms) is not int or type(t.end_ms) is not int
            or not previous<=t.start_ms<t.end_ms<=math.floor(info.frames/RATE*1000+1e-8)
            or t.end_ms-t.start_ms<100 or not isinstance(t.text,str) or len(t.text)>500
            or not isinstance(t.speaker,str) or len(t.speaker)>40 or ":" in t.speaker
            or any(ord(c)<32 and c not in "\t" for c in t.text+t.speaker)
            or t.action not in ACTIONS or t.effect not in EFFECTS
            or type(t.pitch) not in (int,float) or not math.isfinite(t.pitch) or not -12<=t.pitch<=12
            or type(t.volume) not in (int,float) or not math.isfinite(t.volume) or not -18<=t.volume<=6):
            raise ValueError("Mốc lời thoại phải theo thứ tự, không chồng lấn, từ 100 ms và nằm trong clip.")
        if t.action=="replace":
            if t.replacement is None or not t.text.strip():raise ValueError("Thay lời thoại cần bản thu mới và nội dung.")
            _audio(t.replacement)
        if t.action=="seed":
            if t.reference is None or t.consent is not True:raise ValueError("Seed-VC cần mẫu giọng và xác nhận quyền sử dụng.")
            _audio(t.reference)
        if (t.source_start_ms is None)!=(t.source_end_ms is None):
            raise ValueError("Thiếu mốc lời thoại gốc.")
        if t.source_start_ms is not None:
            if (t.action!="replace" or type(t.source_start_ms) is not int or type(t.source_end_ms) is not int
                or not 0<=t.source_start_ms<t.source_end_ms<=info.frames//48
                or t.source_end_ms-t.source_start_ms!=t.end_ms-t.start_ms):
                raise ValueError("Kéo lời thoại giữ nguyên độ dài và mốc nguồn; chỉ áp dụng bản thu mới.")
        previous=t.end_ms;result.append(t)
    spans=sorted(source_span(t) for t in result)
    if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):
        raise ValueError("Mốc lời thoại gốc chồng nhau; không thể xác định vùng cần thay.")
    return tuple(result)


def source_span(turn):
    return (turn.start_ms,turn.end_ms) if turn.source_start_ms is None else (turn.source_start_ms,turn.source_end_ms)


def move_turn(turns,index,start_ms,info):
    """Move one replacement without stretching; clamp to neighboring slots.
    The original interval stays anchored even through repeated drags."""
    rows=list(checked_turns(turns,info))
    if type(index) is not int or not 0<=index<len(rows) or type(start_ms) is not int:
        raise ValueError("Chọn đoạn và mốc mili giây hợp lệ.")
    old=rows[index]
    if old.action!="replace":raise ValueError("Tạo hoặc nạp bản thu mới cho đoạn trước khi kéo.")
    length=old.end_ms-old.start_ms
    lo=rows[index-1].end_ms if index else 0
    hi=(rows[index+1].start_ms if index+1<len(rows) else info.frames//48)-length
    start=max(lo,min(hi,start_ms));end=start+length
    a,b=source_span(old)
    rows[index]=replace(old,start_ms=start,end_ms=end,
                        source_start_ms=None if (start,end)==(a,b) else a,
                        source_end_ms=None if (start,end)==(a,b) else b)
    return checked_turns(rows,info)


def preview_video_frame(info,ms,output,cancelled):
    """A frame near the requested cut; no video modification or external model."""
    from creative_studio_lite import executable,run_ffmpeg
    if type(ms) is not int or not 0<=ms<=info.frames//48:raise ValueError("Mốc xem ngoài clip.")
    verify_clip(info)
    p=_new_output(output,".png")
    # At exact EOF there is no frame. Seek slightly earlier.
    at=min(ms/1000,max(0,info.seconds-.06))
    run_ffmpeg(executable("ffmpeg"),["-ss",f"{at:.6f}","-i",info.path,"-map","0:v:0","-frames:v","1",
        "-vf","scale=360:220:force_original_aspect_ratio=decrease","-threads","1",p],cancelled)
    if not p.is_file() or p.stat().st_size==0:raise ValueError("Không lấy được khung hình.")
    verify_clip(info);return p

def _aligned_stem(path,info,work,name,cancelled):
    from creative_studio_lite import probe,executable
    from quality_check import duration
    p=_audio(path);report=probe(p,executable("ffprobe"));a=next((s for s in report["streams"] if s.get("codec_type")=="audio"),None)
    n=duration(a,report) if a else None
    if n is None or abs(n-info.frames/RATE)>.06:raise ValueError("Stem phải cùng thời gian và độ dài clip (sai lệch tối đa 60 ms).")
    raw=_decode(p,work/name,cancelled)
    if abs(len(raw)//4-info.frames)>round(.06*RATE):raise ValueError("PCM stem không khớp độ dài.")
    # Small codec padding can be rounded, but never silently trim a turn.
    return (raw[:info.frames*4]+b"\0"*max(0,info.frames*4-len(raw)))

def analyze_quick(info,python,folder,cancelled):
    """Run the bundled lightweight analyzer in an existing trusted Python.
    No installation, model download or online service. Verify exact stems."""
    from quick_analysis import LABELS,MAX_SEC
    if not 1<=info.seconds<=MAX_SEC:raise ValueError("Phân tích nhanh nhận clip 1–30 giây.")
    folder=Path(folder).resolve(strict=True)
    python=Path(python).expanduser().absolute()
    if not python.is_file() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("Chọn môi trường Python và thư mục xử lý mới.")
    verify_clip(info)
    raw=_source_pcm(info,folder,cancelled);source=folder/"original.wav"
    stamp=digest(source)
    script=Path(__file__).with_name("quick_analysis.py").resolve(strict=True)
    env=dict(os.environ,PYTHONUTF8="1",HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",OMP_NUM_THREADS="2",OPENBLAS_NUM_THREADS="2")
    _run_local([str(python),str(script),str(source),str(folder)],folder,cancelled,env,180,"Phân tích nhanh")
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    speech,background,report=(folder/n for n in ("speech.wav","background.wav","analysis.json"))
    if any(not p.is_file() or p.is_symlink() for p in (speech,background,report)) or report.stat().st_size>64*1024:
        raise ValueError("Kết quả phân tích thiếu hoặc không hợp lệ.")
    if digest(source)!=stamp:raise ValueError("PCM đầu vào đã đổi.")
    a,b=_pcm(speech),_pcm(background)
    if len(a)!=len(raw) or len(b)!=len(raw):raise ValueError("Hai stem không cùng độ dài nguồn.")
    if any(x!=y+z for x,y,z in zip(_pcm_array(raw),_pcm_array(a),_pcm_array(b))):
        raise ValueError("Hai stem không tái hợp đúng PCM nguồn.")
    data=json.loads(report.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or data.get("version")!=1 or not isinstance(data.get("rows"),list):
        raise ValueError("Kết quả mốc không hợp lệ.")
    turns=[];pitches=[]
    for row in data["rows"]:
        if not isinstance(row,dict) or set(row)!={"start_ms","end_ms","speaker","pitch_hz"} or row["speaker"] not in LABELS:
            raise ValueError("Kết quả nhóm không hợp lệ.")
        pitch=row["pitch_hz"]
        if pitch is not None and (type(pitch) not in (int,float) or not math.isfinite(pitch) or not 65<=pitch<=500):
            raise ValueError("Cao độ phân tích không hợp lệ.")
        turns.append(Turn(row["start_ms"],row["end_ms"],"",row["speaker"]));pitches.append(pitch)
    rows=checked_turns(turns,info);verify_clip(info)
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    return AnalysisResult(rows,speech,background,tuple(pitches))

def label_recognized_turns(rows,groups,info):
    """Keep ASR text and timestamps; transfer a label only when the cue has
    one dominant prior group. Ambiguous/cross-group cues remain unassigned."""
    result=[]
    for row in checked_turns(rows,info):
        if row.speaker:
            result.append(row);continue
        overlaps={}
        for g in groups:
            n=max(0,min(row.end_ms,g.end_ms)-max(row.start_ms,g.start_ms))
            if n and g.speaker:overlaps[g.speaker]=overlaps.get(g.speaker,0)+n
        label=""
        if len(overlaps)==1:
            candidate,n=next(iter(overlaps.items()))
            if n>=.8*(row.end_ms-row.start_ms):label=candidate
        result.append(replace(row,speaker=label))
    return checked_turns(result,info)

def recognize_quick(info,model,python,folder,cancelled,*,speech=None,turns=(),fill=False):
    """Recognize aligned original speech, optionally using an isolated stem.
    Keep existing edits in fill mode. All model execution is local/optional."""
    from creative_studio_lite import checked_asr_model,executable,run_ffmpeg
    from quick_asr import validate_plan
    model=checked_asr_model(model)
    folder=Path(folder).resolve(strict=True);python=Path(python).expanduser().absolute()
    if not python.is_file() or not folder.is_dir() or any(folder.iterdir()):
        raise ValueError("Chọn Python Whisper đáng tin cậy và thư mục xử lý mới.")
    rows=checked_turns(turns,info) if turns else ()
    duration_ms=info.frames//48
    slots=[{"index":i,"start_ms":t.start_ms,"end_ms":t.end_ms}
           for i,t in enumerate(rows) if not t.text.strip()] if fill else []
    if fill and not slots:raise ValueError("Không còn đoạn trống để điền lời.")
    plan=validate_plan({"version":1,"mode":"fill" if fill else "split","duration_ms":duration_ms,"slots":slots})
    verify_clip(info)
    stamp=None
    if speech is not None:
        p=_audio(speech);stamp=digest(p)
        raw=_aligned_stem(p,info,folder,"stem-decoded.wav",cancelled)
        source=folder/"aligned-speech.wav";_write_pcm(source,raw)
        if digest(p)!=stamp:raise ValueError("Stem đã đổi; chọn lại.")
    else:
        _source_pcm(info,folder,cancelled);source=folder/"original.wav"
    audio=folder/"asr-input.wav"
    run_ffmpeg(executable("ffmpeg"),["-i",source,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le","-t",f"{duration_ms/1000:.3f}",audio],cancelled)
    control=folder/"asr-plan.json";control.write_text(json.dumps(plan),encoding="utf-8")
    script=Path(__file__).with_name("quick_asr.py").resolve(strict=True)
    env=dict(os.environ,PYTHONUTF8="1",HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
    _run_local([str(python),str(script),str(model),str(audio),str(control),str(folder)],folder,cancelled,env,1800,"Whisper cục bộ")
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    verify_clip(info)
    if speech is not None and digest(p)!=stamp:raise ValueError("Stem đã đổi khi nhận dạng.")
    report=folder/("recognized.json" if fill else "recognized.srt")
    if not report.is_file() or report.is_symlink() or report.stat().st_size>1_000_000:
        raise ValueError("Kết quả nhận dạng thiếu hoặc không hợp lệ.")
    if not fill:
        return label_recognized_turns(load_turns(report,info,speaker_prefix=False),rows,info)
    data=json.loads(report.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or type(data.get("version")) is not int or data["version"]!=1 or not isinstance(data.get("rows"),list):
        raise ValueError("Kết quả điền lời không hợp lệ.")
    expected={s["index"] for s in slots};seen=set();updated=list(rows)
    for result in data["rows"]:
        if (not isinstance(result,dict) or set(result)!={"index","text"} or type(result["index"]) is not int
            or result["index"] not in expected or result["index"] in seen or not isinstance(result["text"],str)
            or len(result["text"])>500 or any(ord(c)<32 for c in result["text"])):
            raise ValueError("Kết quả đoạn không khớp kế hoạch.")
        i=result["index"];seen.add(i)
        updated[i]=replace(rows[i],text=result["text"].strip())
    if seen!=expected:raise ValueError("Whisper bỏ sót kết quả đoạn; giữ nguyên bảng.")
    return checked_turns(updated,info)

def group_edit(turns,index,line,info):
    """Apply name and non-text-specific processing to same named group.
    Never duplicate a replacement recording into unrelated dialogue."""
    if index is None or not 0<=index<len(turns) or not turns[index].speaker:
        raise ValueError("Chọn đoạn có tên hoặc nhóm trước.")
    original=turns[index];name=original.speaker
    if line.action=="replace":raise ValueError("Bản thu mới chỉ dành cho một đoạn; không áp dụng cả nhóm.")
    rows=list(turns);rows[index]=line
    for i,old in enumerate(turns):
        if i!=index and old.speaker==name:
            if old.action=="replace":
                # Preserve recording and edit its speaker label only.
                rows[i]=replace(old,speaker=line.speaker)
            else:
                rows[i]=replace(old,speaker=line.speaker,action=line.action,effect=line.effect,
                                pitch=line.pitch,volume=line.volume,reference=line.reference,consent=line.consent)
    return checked_turns(sorted(rows,key=lambda t:t.start_ms),info)

def extract_turn_audio(info,turn,folder,cancelled,speech=None):
    """Preview a candidate (source or isolated speech) without editing it."""
    folder=Path(folder).resolve(strict=True);checked_turns([turn],info)
    verify_clip(info)
    if speech is not None:
        p=_audio(speech);stamp=digest(p)
        raw=_aligned_stem(p,info,folder,"preview-source.wav",cancelled)
        if digest(p)!=stamp:raise ValueError("Stem đã thay đổi.")
    else:raw=_source_pcm(info,folder,cancelled)
    result=folder/"listen-turn.wav"
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    _write_pcm(result,raw[turn.start_ms*48*4:turn.end_ms*48*4])
    verify_clip(info)
    return result

def _effect_filters(t):
    pitch=t.pitch+{"deep":-4,"bright":4,"child":7}.get(t.effect,0)
    pitch=max(-12,min(12,pitch));rate=round(RATE*2**(pitch/12))
    factor=rate/RATE
    filters=[]
    if rate!=RATE:filters.extend([f"asetrate={rate}",f"aresample={RATE}",f"atempo={1/factor:.9f}"])
    if t.effect=="robot":filters.append("tremolo=f=35:d=0.75")
    if t.effect=="phone":filters.extend(["highpass=f=300","lowpass=f=3400"])
    if t.effect=="radio":filters.extend(["highpass=f=450","lowpass=f=2500","acompressor=threshold=0.125:ratio=4"])
    if t.volume:filters.append(f"volume={t.volume:.2f}dB")
    return ",".join(filters)

def _fit_piece(raw,slot,work,name,cancelled):
    actual=len(raw)//4
    if actual>slot:
        ratio=actual/slot
        if ratio>1.15:raise ValueError(f"Bản thu {actual/RATE:.2f}s dài hơn khung {slot/RATE:.2f}s; hãy rút ngắn câu hoặc căn lại.")
        # Leave a tiny silence margin after tempo conversion; no speech trimming.
        target=max(1,slot-min(240,slot//100))
        adjust=actual/target
        if adjust>1.16:raise ValueError("Bản thu quá dài để căn an toàn.")
        source=work/(name+"-fit-in.wav");_write_pcm(source,raw)
        raw=_decode(source,work/(name+"-fit-out.wav"),cancelled,f"atempo={adjust:.9f}")
    if len(raw)>slot*4:raise ValueError("Bản thu sau căn vẫn dài hơn lượt; không cắt lời.")
    return raw+b"\0"*(slot*4-len(raw))

def preview_replacement(info,turn,folder,cancelled):
    """Render a replacement's effects and fixed slot without exporting a movie."""
    checked_turns([turn],info)
    if turn.action!="replace":raise ValueError("Chưa có bản thu mới.")
    verify_clip(info)
    source=_audio(turn.replacement);stamp=digest(source)
    raw=_decode(source,folder/"preview-fx.wav",cancelled,_effect_filters(turn))
    pcm=_fit_piece(raw,(turn.end_ms-turn.start_ms)*48,folder,"preview",cancelled)
    result=folder/"preview-new.wav";_write_pcm(result,pcm)
    if digest(source)!=stamp:raise ValueError("Bản thu đã thay đổi.")
    verify_clip(info)
    return result


@dataclass(frozen=True)
class BatchVoiceChoice:
    key:str
    speed:float=1.

@dataclass(frozen=True)
class BatchVoiceResult:
    turns:tuple[Turn,...]
    generated:tuple[tuple[int,float,float],...]  # original row index, seconds, TTS speed


def batch_roles(turns):
    """Only unrendered named groups; manual takes and VC are never overwritten."""
    groups={}
    for i,t in enumerate(turns):
        if t.action in ("keep","effect") and t.speaker.strip():
            groups.setdefault(t.speaker,[]).append(i)
    return groups


def saved_batch_choices(groups,mode,catalog,install,settings):
    """Reuse exact installed stable IDs only, and never persist consent."""
    from vietnamese_voice_bridge import character_voice_key
    if settings.get("install")!=str(Path(install).resolve()):return {}
    available=set(catalog)
    result={}
    for name in groups:
        try:row=settings.get("characters",{}).get(character_voice_key(name))
        except ValueError:continue
        if row and row["mode"]==mode and row["key"] in available:
            result[name]=BatchVoiceChoice(row["key"],row["speed"])
    return result


def batch_voice_plan(info,turns,mode,choices,catalog,*,consent=False,auto_fit=True):
    """Compile the selected roles into a single verified Voice AI dialogue job."""
    from local_dialogue_source import KIND,make_line,checked_render_project
    from speech_clock import estimate_speech
    rows=checked_turns(turns,info);groups=batch_roles(rows)
    if not choices or any(name not in groups for name in choices):
        raise ValueError("Chọn ít nhất một nhóm có tên và chưa có bản thu.")
    chars={};lines=[];indices=[]
    for i,t in enumerate(rows):
        if t.action not in ("keep","effect") or t.speaker not in choices:continue
        choice=choices[t.speaker]
        if not isinstance(choice,BatchVoiceChoice) or type(choice.speed) not in (int,float) or not math.isfinite(choice.speed) or not .75<=choice.speed<=1.25:
            raise ValueError("Tốc độ Voice AI phải từ 0,75–1,25.")
        if not t.text.strip():
            raise ValueError(f"Đoạn {i+1} ({t.speaker}) chưa có lời; nhận dạng hoặc nhập lời trước.")
        speed=choice.speed;slot=(t.end_ms-t.start_ms)/1000
        try:
            if auto_fit:
                speed=min(1.25,round(max(speed,speed*estimate_speech(t.text,speed)/slot),3))
            line=make_line(t.speaker,t.text,speed,0)
        except ValueError as ex:raise ValueError(f"Đoạn {i+1}: {ex}") from ex
        if line["speaker"] in chars and chars[line["speaker"]]!=choice.key:
            raise ValueError("Tên nhóm trùng sau chuẩn hóa; đổi tên nhóm trước.")
        chars[line["speaker"]]=choice.key;lines.append(line);indices.append(i)
    project=checked_render_project({"kind":KIND,"schema_version":1,"mode":mode,"characters":chars,"lines":lines},catalog,consent)
    return tuple(indices),project


def render_batch_voices(info,turns,client,folder,mode,choices,catalog,*,consent=False,auto_fit=True,
                        cancelled=None,progress=lambda _:None):
    """One local model load for the first pass, optionally one for overlong rows.

    Only commit the new row tuple after every selected take has been verified.
    The isolated folder is session-temporary and owned by the caller.
    Existing recordings and source video are not modified.
    """
    from local_dialogue_source import render_dialogue_take,checked_render_project
    import shutil
    cancelled=cancelled or threading.Event()
    rows=checked_turns(turns,info)
    indices,project=batch_voice_plan(info,rows,mode,choices,catalog,consent=consent,auto_fit=auto_fit)
    folder=Path(folder).resolve(strict=True)
    if not folder.is_dir() or any(folder.iterdir()):raise ValueError("Cần thư mục xử lý mới và trống.")
    verify_clip(info)
    work=folder/"takes";work.mkdir()
    new=list(rows);measured={};pending=list(zip(indices,project["lines"]))
    try:
        for attempt in range(2):
            if not pending:break
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            requested=[line for i,line in pending]
            subproject=checked_render_project({**project,"lines":requested,
                "characters":{line["speaker"]:project["characters"][line["speaker"]] for line in requested}},catalog,consent)
            progress(f"Voice AI: {'tạo' if attempt==0 else 'đọc lại'} {len(pending)} lượt cùng mô hình {mode}…")
            # Voice AI's verified dialogue protocol returns measured PCM boundaries.
            # A stop requested during the external job is honored before any rows are applied.
            batch=render_dialogue_take(client,work/f"batch-{attempt}.wav",subproject,catalog=catalog,consent=consent)
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            batch.verify();retry=[]
            with wave.open(str(batch.audio.path),"rb") as wav:
                rate=wav.getframerate();n=wav.getnframes();channels=wav.getnchannels()
                if wav.getsampwidth()!=2 or channels not in (1,2):raise ValueError("PCM hội thoại không hợp lệ.")
                if abs(n/rate-batch.audio.seconds)>.002:raise ValueError("PCM hội thoại lệch mốc.")
                for j,((i,line),timing) in enumerate(zip(pending,batch.turns)):
                    if cancelled.is_set():raise RuntimeError("Đã dừng.")
                    t=rows[i];slot=(t.end_ms-t.start_ms)*48
                    # Shared measured ms boundaries round to the same PCM cut.
                    a=round(timing.start_ms*rate/1000);b=n if j==len(pending)-1 else round(timing.end_ms*rate/1000)
                    if not 0<=a<b<=n or (b-a)/rate>MAX_SEC+1:
                        raise ValueError(f"Đoạn {i+1}: thời lượng bản thu không hợp lệ.")
                    wav.setpos(a);raw=wav.readframes(b-a)
                    if len(raw)!=(b-a)*channels*2:raise ValueError("Bản thu thiếu PCM.")
                    take=work/f"turn-{i}-{attempt}.wav"
                    with wave.open(str(take),"wb") as w:
                        w.setparams((channels,2,rate,0,"NONE","not compressed"));w.writeframes(raw)
                    candidate=replace(t,action="replace",replacement=take,reference=None,consent=False)
                    processed=_decode(take,work/f"fx-{i}-{attempt}.wav",cancelled,_effect_filters(candidate))
                    try:_fit_piece(processed,slot,work,f"check-{i}-{attempt}",cancelled)
                    except ValueError as ex:
                        seconds=len(processed)/4/RATE;budget=slot/RATE
                        faster=min(1.25,round(max(line["speed"]+.025,line["speed"]*seconds/budget*1.02),3))
                        if auto_fit and attempt==0 and faster>line["speed"]+.001:
                            retry.append((i,{**line,"speed":faster}));continue
                        raise ValueError(f"Đoạn {i+1} ({t.speaker}): bản thu {seconds:.2f}s / khung {budget:.2f}s. Rút ngắn câu hoặc chỉnh mốc; không cắt lời. {ex}") from ex
                    new[i]=candidate;measured[i]=(i,(b-a)/rate,line["speed"])
                    progress(f"Đã kiểm tra khung đoạn {i+1}: {(b-a)/rate:.2f}s / {slot/RATE:.2f}s")
            # Keep raw single-turn recordings, never reuse the combined dialogue.
            batch.verify();pending=retry
        if pending or set(measured)!=set(indices):raise ValueError("Chưa tạo đầy đủ các đoạn.")
        verify_clip(info)
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        return BatchVoiceResult(checked_turns(new,info),tuple(measured[i] for i in indices))
    except BaseException:
        shutil.rmtree(work,ignore_errors=True)
        raise


def _run_local(args,cwd,cancelled,env,deadline_seconds,label):
    deadline=time.monotonic()+deadline_seconds
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=logs,stderr=logs,env=env,cwd=cwd,shell=False) as p:
            while p.poll() is None:
                if cancelled.wait(.15) or time.monotonic()>deadline:
                    p.terminate()
                    try:p.wait(timeout=5)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
                    raise RuntimeError("Đã dừng hoặc "+label+" quá thời gian.")
            if p.returncode:
                logs.seek(0,os.SEEK_END);logs.seek(max(0,logs.tell()-1600))
                raise RuntimeError(label+" chưa chạy được. Kiểm tra môi trường và mô hình cục bộ: "+logs.read().decode("utf-8","replace"))

def separate_stems(info,python,repo,folder,cancelled,model="htdemucs"):
    """Demucs adapter: require an explicitly selected local weights repository."""
    python=Path(python).resolve(strict=True);repo=Path(repo).resolve(strict=True)
    folder=Path(folder).resolve(strict=True)
    if not python.is_file() or not repo.is_dir() or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",model):
        raise ValueError("Chọn Python Demucs, thư mục trọng số cục bộ và tên mô hình.")
    if not any(p.is_file() for p in repo.glob("*.th")):raise ValueError("Thư mục mô hình chưa có tệp trọng số Demucs .th.")
    verify_clip(info)
    with tempfile.TemporaryDirectory(prefix=".demucs-",dir=folder) as temp:
        work=Path(temp);_source_pcm(info,work,cancelled)
        out=work/"stems"
        args=[str(python),"-m","demucs","--repo",str(repo),"-n",model,"-d","cpu","--two-stems","vocals","-o",str(out),str(work/"original.wav")]
        env=dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",PYTHONUTF8="1")
        _run_local(args,work,cancelled,env,1800,"Demucs")
        base=out/model/"original"
        v=_aligned_stem(base/"vocals.wav",info,work,"vocals-pcm.wav",cancelled)
        b=_aligned_stem(base/"no_vocals.wav",info,work,"background-pcm.wav",cancelled)
        voice=folder/"vocals.wav";bed=folder/"background.wav"
        if voice.exists() or bed.exists():raise FileExistsError("Chọn thư mục làm việc mới.")
        _write_pcm(voice,v);_write_pcm(bed,b)
        verify_clip(info)
        return voice,bed

def seed_convert(config,source,reference,work,cancelled):
    """Call a separately installed Seed-VC v1 CLI, explicitly selected by user."""
    script=Path(config.script).resolve(strict=True);python=Path(config.python).resolve(strict=True)
    if script.name!="inference.py" or not script.is_file() or not python.is_file():raise ValueError("Chọn inference.py và Python của môi trường Seed-VC đã cài.")
    reference=_audio(reference);work.mkdir()
    args=[str(python),str(script),"--source",str(source),"--target",str(reference),"--output",str(work),
          "--diffusion-steps","10","--length-adjust","1.0","--f0-condition","False","--fp16","False"]
    env=dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONUTF8="1")
    _run_local(args,script.parent,cancelled,env,1200,"Seed-VC")
    wavs=list(work.glob("*.wav"))
    if len(wavs)!=1 or wavs[0].is_symlink():raise ValueError("Seed-VC không trả về đúng một bản thu WAV.")
    return wavs[0]

def _pcm_array(data):
    a=array("h");a.frombytes(data)
    if sys.byteorder!="little":a.byteswap()
    return a

def _pcm_bytes(a):
    if sys.byteorder!="little":a.byteswap()
    return a.tobytes()

def _scaled_background(voice,bed,normal_pct,duck_db,cancelled):
    """Speech-keyed background-only gain; 20 ms RMS, 40 ms lookahead,
    ~40 ms attack, 140 ms hold and ~350 ms release. No model or numpy.
    A gain of 100% / 0 dB is an exact bypass."""
    if len(voice)!=len(bed) or len(voice)%4:raise ValueError("Stem không cùng mốc.")
    if normal_pct==100 and duck_db==0:return bed
    v=_pcm_array(voice);b=_pcm_array(bed)
    step=RATE//50*2 # interleaved stereo, 20 ms
    levels=[math.sqrt(sum(x*x for x in v[i:i+step])/min(step,len(v)-i))
            for i in range(0,len(v),step)]
    peak=max(levels,default=0.)
    # Use a relative threshold too, so very quiet samples can trigger ducking
    # without letting nearly silent stem leakage keep the bed permanently down.
    threshold=max(90.,peak*.065)
    base=normal_pct/100.;reduced=base*10**(-duck_db/20.)
    gain=base;hold=0
    for j,i in enumerate(range(0,len(b),step)):
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        active=duck_db>0 and max(levels[j:j+3],default=0)>threshold
        if active:hold=7
        elif hold:hold-=1
        target=reduced if active or hold else base
        # A linear ramp inside each block avoids abrupt gain jumps.
        alpha=1-math.exp(-.02/(.012 if target<gain else .117))
        next_gain=gain+(target-gain)*alpha
        stop=min(i+step,len(b));n=stop-i
        for k in range(i,stop,2):
            g=gain+(next_gain-gain)*(k-i)/max(1,n)
            b[k]=max(-32768,min(32767,round(b[k]*g)))
            b[k+1]=max(-32768,min(32767,round(b[k+1]*g)))
        gain=next_gain
    return _pcm_bytes(b)

def _adjust_unchanged_mix(original_mix,bed,scaled):
    """Outside edited segments, preserve the original mix (only its isolated
    background component changes). Avoid separation artifacts on untouched voice."""
    if len(original_mix)!=len(bed) or len(bed)!=len(scaled):raise ValueError("Stem không cùng mốc.")
    if bed==scaled:return bytearray(original_mix)
    x=_pcm_array(original_mix);old=_pcm_array(bed);new=_pcm_array(scaled)
    result=array("h",(max(-32768,min(32767,int(a)-int(b)+int(c))) for a,b,c in zip(x,old,new)))
    return bytearray(_pcm_bytes(result))

def render_quick(info,turns,output,*,clean_voice=False,speech=None,background=None,seed=None,
                 export_srt=True,cancelled=None,progress=lambda _:None,converter=seed_convert,
                 background_pct=100,duck_db=0):
    from creative_studio_lite import executable,run_ffmpeg,probe,publish_exclusive,timecode
    from quality_check import duration
    cancelled=cancelled or threading.Event();turns=checked_turns(turns,info);output=_new_output(output,".mp4")
    srt=_new_output(output.with_suffix(".srt"),".srt") if export_srt and any(t.text.strip() for t in turns) else None
    modified=sum(t.action!="keep" for t in turns)
    if (type(background_pct) not in (int,float) or not math.isfinite(background_pct) or not 0<=background_pct<=150
        or type(duck_db) not in (int,float) or not math.isfinite(duck_db) or not 0<=duck_db<=18):
        raise ValueError("Mức nền 0–150%, mức giảm khi nói 0–18 dB.")
    adjust_bed=background_pct!=100 or duck_db!=0
    if adjust_bed and speech is None:raise ValueError("Tự giảm/tăng nền cần hai stem thoại và môi trường.")
    if (speech is None)!=(background is None):raise ValueError("Chọn đủ hai stem thoại và nền của cùng clip.")
    if modified and speech is None and clean_voice is not True:raise ValueError("Âm thanh hỗn hợp cần tách thoại/nền trước. Chỉ xác nhận nếu clip thực sự chỉ có lời thoại.")
    if any(t.action=="seed" for t in turns) and not isinstance(seed,SeedConfig):raise ValueError("Chưa cấu hình Seed-VC.")
    if speech and (_audio(speech)==_audio(background)):raise ValueError("Hai stem phải khác nhau.")
    verify_clip(info)
    refs={_audio(p):digest(_audio(p)) for p in (speech,background,*(t.replacement for t in turns if t.action=="replace"),*(t.reference for t in turns if t.action=="seed")) if p}
    with tempfile.TemporaryDirectory(prefix=".quick-voice-",dir=output.parent) as tmp:
        work=Path(tmp);original_mix=_source_pcm(info,work,cancelled); original=original_mix
        if speech and (modified or adjust_bed):
            original=_aligned_stem(speech,info,work,"speech.wav",cancelled)
            bed=_aligned_stem(background,info,work,"bed.wav",cancelled);_write_pcm(work/"bed.wav",bed)
        edited=bytearray(original)
        # Clear the OLD speech before placing any shifted replacement. Otherwise
        # a drag into a quiet gap leaves the original voice audible.
        for t in turns:
            if t.source_start_ms is not None:
                a,b=source_span(t);edited[a*48*4:b*48*4]=b"\0"*((b-a)*48*4)
        for i,t in enumerate(turns):
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            if t.action=="keep":continue
            progress(f"Đang xử lý lượt {i+1}/{len(turns)}: {ACTIONS[t.action]}")
            a,b=t.start_ms*48,t.end_ms*48;slot=b-a;piece=work/f"turn-{i}.wav"
            _write_pcm(piece,original[a*4:b*4]);source=piece
            if t.action=="replace":source=_audio(t.replacement)
            elif t.action=="seed":source=converter(seed,piece,_audio(t.reference),work/f"seed-{i}",cancelled)
            raw=_decode(source,work/f"converted-{i}.wav",cancelled,_effect_filters(t))
            edited[a*4:b*4]=_fit_piece(raw,slot,work,f"turn-{i}",cancelled)
        _write_pcm(work/"edited.wav",edited)
        mix=work/"edited.wav";ffmpeg=executable("ffmpeg")
        if speech and (modified or adjust_bed):
            if adjust_bed:
                progress("Đang tự điều chỉnh tiếng môi trường theo lời thoại…")
                scaled=_scaled_background(edited,bed,background_pct,duck_db,cancelled)
                _write_pcm(work/"bed.wav",scaled)
                restored=_adjust_unchanged_mix(original_mix,bed,scaled)
            else:
                restored=bytearray(original_mix)
            mix=work/"mixed.wav"
            run_ffmpeg(ffmpeg,["-i",work/"edited.wav","-i",work/"bed.wav","-filter_complex",
                "[0:a][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0:latency=1","-c:a","pcm_s16le",mix],cancelled)
            mixed=_pcm(mix)
            if abs(len(mixed)//4-info.frames)>2:raise ValueError("Audio ghép không đúng khung.")
            # Keep original soundtrack outside modified slots, so separation
            # artifacts cannot alter unaffected dialogue or ambience.
            mixed=(mixed+b"\0"*8)[:info.frames*4]
            for t in turns:
                if t.action!="keep":
                    a,b=t.start_ms*48*4,t.end_ms*48*4
                    restored[a:b]=mixed[a:b]
                    if t.source_start_ms is not None:
                        a,b=source_span(t);a*=48*4;b*=48*4
                        restored[a:b]=mixed[a:b]
            mix=work/"restored.wav";_write_pcm(mix,restored)
        movie=work/"movie.mp4"
        progress("Đang ghép âm thanh mới, giữ nguyên luồng hình ảnh…")
        run_ffmpeg(ffmpeg,["-i",info.path,"-i",mix,"-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","160k","-movflags","+faststart",movie],cancelled)
        report=probe(movie,executable("ffprobe"));v=next((x for x in report["streams"] if x.get("codec_type")=="video"),None);a=next((x for x in report["streams"] if x.get("codec_type")=="audio"),None)
        if (not v or not a or v.get("codec_name")!=info.video_codec or (v.get("width"),v.get("height"))!=(info.width,info.height)
            or any(n is None or abs(n-info.seconds)>.05 for n in (duration(v,report),duration(a,report)))):
            raise ValueError("Kết quả không khớp video nguồn; không xuất.")
        verify_clip(info)
        if any(digest(p)!=h for p,h in refs.items()):raise ValueError("Bản thu/mẫu giọng/stem đã thay đổi; xuất lại.")
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        if srt:
            blocks=[]
            for t in turns:
                if t.text.strip():
                    text=(t.speaker+": " if t.speaker else "")+t.text.strip()
                    blocks.append(f"{len(blocks)+1}\n{timecode(t.start_ms)} --> {timecode(t.end_ms)}\n{text}\n")
            sub=work/"captions.srt";sub.write_text("\n".join(blocks),encoding="utf-8");read_subtitles(sub)
            publish_exclusive(sub,srt)
            try:publish_exclusive(movie,output)
            except BaseException:
                if srt.is_file() and digest(srt)==digest(sub):srt.unlink()
                raise
        else:publish_exclusive(movie,output)
    return ExportResult(output,srt,modified)
