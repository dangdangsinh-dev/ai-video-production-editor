"""Read-only, deterministic preflight. Timing is estimated before frame normalization."""
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import subprocess
import threading


@dataclass
class Report:
    summary: str
    issues: list = field(default_factory=list)
    def add(self, level, code, message):
        self.issues.append((level, code, message))
    def text(self):
        names={"error":"Lỗi","warning":"Cảnh báo","info":"Thông tin"}
        counts={k:sum(i[0]==k for i in self.issues) for k in names}
        lines=[self.summary, f"{counts['error']} lỗi · {counts['warning']} cảnh báo · {counts['info']} thông tin", ""]
        if not self.issues:
            lines.append("Không phát hiện vấn đề trong phạm vi kiểm tra.")
        for level in names:
            lines.extend(f"[{names[level]}] {message}" for kind,_,message in self.issues if kind==level)
        return "\n".join(lines)+"\n\nKhông thay đổi dữ liệu. Kiểm tra kỹ thuật không thay thế việc xem thử phim."


def audit_storyboard(plan, selected_count, selected_ratio):
    shots=plan["shots"]
    report=Report(f"Danh sách {len(shots)} cảnh · {plan['ratio']}")
    if selected_count!=len(shots) or selected_ratio!=plan["ratio"]:
        report.add("warning","settings","Số cảnh/tỷ lệ đang chọn khác danh sách đã tạo hoặc mở.")
    def norm(s):return " ".join(s.casefold().split())
    seen={"description":{},"prompt":{}}
    for shot in shots:
        n=shot["shot"]
        for key,label in (("description","Mô tả"),("prompt","Prompt")):
            value=shot[key]
            if key=="prompt":value=value.split("\nApproved visual direction (where appropriate): ",1)[0]
            keyvalue=norm(value)
            if keyvalue and keyvalue in seen[key]:
                report.add("warning","duplicate",f"Cảnh {n}: {label} trùng nguyên văn cảnh {seen[key][keyvalue]} (sau chuẩn hóa khoảng trắng/chữ hoa). Có thể là chủ ý.")
            elif keyvalue:seen[key][keyvalue]=n
        for key,label in (("motionPrompt","chuyển động"),("environment","bối cảnh")):
            if not shot[key].strip():report.add("warning","empty_field",f"Cảnh {n}: chưa có mô tả {label}.")
        chars=[norm(c) for c in shot["characters"]]
        if len(set(chars))<len(chars):report.add("warning","duplicate_character",f"Cảnh {n}: tên nhân vật lặp trong danh sách.")
    return report


def local_probe(path, ffprobe):
    """No render, no remote protocol, no playlist demuxer."""
    p=subprocess.run([ffprobe,"-v","error","-protocol_whitelist","file,pipe",
        "-format_whitelist","mov,matroska,webm,mp3,wav,aac,flac,ogg",
        "-show_streams","-show_format","-of","json",str(path)],
        capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=15)
    if p.returncode:raise ValueError(f"Không đọc được media: {path.name}")
    return json.loads(p.stdout)


def duration(stream, data):
    for value in (stream.get("duration"),data.get("format",{}).get("duration")):
        try:
            n=float(value)
            if math.isfinite(n) and n>0:return n
        except (ValueError,TypeError):pass
    return None


def display_ratio(stream):
    try:
        w,h=int(stream["width"]),int(stream["height"])
        sar=stream.get("sample_aspect_ratio","1:1")
        if sar not in ("N/A",None,"0:1"):
            a,b=map(int,sar.split(":"));w=w*a/b
        rotation=next((x["rotation"] for x in stream.get("side_data_list",[]) if "rotation" in x),stream.get("tags",{}).get("rotate",0))
        angle=float(rotation)%360
        if abs(angle-90)<1 or abs(angle-270)<1:w,h=h,w
        elif min(angle,360-angle,abs(angle-180))>=1:return None
        return w/h if w>0 and h>0 else None
    except (ValueError,KeyError,TypeError,ZeroDivisionError):return None


def audit_project(project, *, engine=None, inspect=None, cancelled=None):
    if engine is None:
        import creative_studio_lite as engine
    cancelled=cancelled or threading.Event()
    report=Report("Kiểm tra kỹ thuật trước khi dựng")
    def add(level,code,msg):report.add(level,code,msg)
    def check_cancel():
        if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    try:
        clips=engine.ordered_inputs([engine.project_path(x) for x in project.clips],project.reverse)
    except (OSError,ValueError) as err:
        add("error","clips",str(err));return report
    if inspect is None:
        try:
            binary=engine.executable("ffprobe")
        except Exception as err:
            add("error","ffprobe",str(err));return report
        inspect=lambda p:local_probe(p,binary)
    fade=project.transition_ms/1000
    if project.transition_ms not in engine.TRANSITIONS.values() or (fade and len(clips)<2):
        add("error","transition","Chuyển cảnh cần ít nhất hai clip và mức mờ chồng hợp lệ.")
    target=engine.RATIOS.get(project.ratio)
    if target is None:add("error","ratio","Tỷ lệ xuất không hợp lệ.")
    cache={}
    def read(path,kind,role,allowed):
        check_cancel()
        try:
            p=engine.project_path(path)
            if not p.is_file() or p.suffix.lower() not in allowed:raise ValueError("Định dạng/tệp không hợp lệ.")
            if p not in cache:cache[p]=inspect(p)
            data=cache[p]
            stream=next((s for s in data["streams"] if s.get("codec_type")==kind and not s.get("disposition",{}).get("attached_pic")),None)
            if stream is None:raise ValueError("Không có luồng "+("video" if kind=="video" else "âm thanh")+".")
            d=duration(stream,data)
            if d is None:add("warning","duration",f"{role}: chưa xác định được thời lượng.")
            return p,data,stream,d
        except Exception as err:
            add("error","media",f"{role}: {err}");return None
    durations={}
    missing_ambient=0
    for i,clip in enumerate(clips,1):
        role=f"Cảnh {i} ({clip.name})"
        result=read(clip,"video",role,engine.VIDEO_EXTENSIONS)
        if result is None:continue
        _,data,stream,d=result
        durations[clip]=d
        actual=display_ratio(stream)
        if actual and target and abs(actual/(target[0]/target[1])-1)>.05:
            add("warning","aspect",f"{role}: khác tỷ lệ xuất; có thể xuất hiện viền đen.")
        if fade and d is not None and d<=2*fade+1/30:
            add("warning","short_transition",f"{role}: {d:.2f}s quá sát hoặc ngắn hơn mức cần thiết cho chuyển cảnh; giảm mờ chồng.")
        if not any(s.get("codec_type")=="audio" for s in data["streams"]):missing_ambient+=1
    total=None
    if len(durations)==len(clips) and all(v is not None for v in durations.values()):
        total=sum(durations.values())-(len(clips)-1)*fade
    report.summary=f"{len(clips)} clip · {project.ratio}"+(f" · khoảng {total:.2f} giây sau chuyển cảnh" if total is not None and total>0 else " · chưa xác định thời lượng")
    audio=read(project.audio,"audio","Âm thanh chính",engine.AUDIO_EXTENSIONS) if project.audio else None
    if audio and audio[3] is not None and total is not None and audio[3]>total+.15:
        add("warning","voice_trim",f"Âm thanh chính dài {audio[3]:.2f}s, phim khoảng {total:.2f}s; phần cuối có thể bị cắt.")
    if project.music:
        music=read(project.music,"audio","Nhạc nền",engine.AUDIO_EXTENSIONS)
        if audio and music and audio[0]==music[0]:add("error","same_audio","Âm thanh chính và nhạc nền phải là hai tệp khác nhau.")
    if project.subtitles:
        try:
            _,end=engine.read_subtitles(engine.project_path(project.subtitles))
            if total is not None and end>total+.15:add("warning","srt_end",f"SRT kết thúc {end:.2f}s, vượt thời lượng phim ước tính {total:.2f}s.")
        except Exception as err:add("error","srt",str(err))
    dialogue=project.dialogue or {}
    if dialogue and (project.audio or project.subtitles or not project.mute):
        add("error","dialogue_conflict","Lồng tiếng theo cảnh cần tắt tiếng gốc và bỏ MP3/SRT chung; vẫn có thể trộn nền gốc.")
    if project.asr_model:
        try:
            engine.checked_asr_model(engine.project_path(project.asr_model));engine.asr_worker_command()
        except Exception as err:add("error","asr",str(err))
        if project.subtitles or dialogue or (project.mute and not project.audio):
            add("error","asr_conflict","Phụ đề tự động cần âm thanh chính và không dùng cùng SRT/lồng tiếng theo cảnh.")
    try:dialogue=engine.validate_dialogue(clips,dialogue)
    except Exception as err:add("error","dialogue",str(err));dialogue={}
    for i,clip in enumerate(clips):
        if clip not in dialogue:continue
        source,_=dialogue[clip]
        if isinstance(source,engine.LocalVoice):
            try:engine.piper_command()
            except Exception as err:add("error","piper",str(err))
            add("info","piper_timing",f"Cảnh {i+1}: chưa biết thời lượng giọng Piper trước khi tạo.")
            continue
        take=read(source,"audio",f"Lời thoại cảnh {i+1}",engine.AUDIO_EXTENSIONS)
        d=durations.get(clip)
        if take and take[3] is not None and d is not None:
            available=d-fade*((i>0)+(i<len(clips)-1))
            if take[3]>available+1/30:add("warning","dialogue_timing",f"Cảnh {i+1}: lời thoại {take[3]:.2f}s vượt phần cảnh không chuyển tiếp khoảng {available:.2f}s.")
    if missing_ambient and ((not project.mute and not project.audio) or (project.ambient_volume and (project.audio or dialogue))):
        add("info","silent_clips",f"{missing_ambient} clip không có âm thanh gốc để giữ/trộn.")
    if (project.audio or dialogue) and not project.voice_volume:add("warning","muted_voice","Âm lượng lời thoại đang ở 0%.")
    if project.mute and not project.audio and not dialogue and not (project.music and project.music_volume):
        add("info","silent_movie","Thiết lập hiện tại tạo phim không tiếng.")
    check_cancel()
    return report
