"""Creative Studio Lite: independent, local-only MP4 assembly."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib.util
import math
import sys
import time
import wave
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
from typing import Callable
from assembly_workflow import parse_command, read_subtitles,compact_caption_text,compact_caption_style
from scene_dialogue import SceneDialogue

RATIOS = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".mkv"}
VOLUME_LEVELS = range(101)
TRANSITIONS = {"Không": 0, "Mờ chồng 0,2 giây": 200, "Mờ chồng 0,3 giây": 300, "Mờ chồng 0,5 giây": 500}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def natural_key(path: Path):
    tokens = re.split(r"(\d+)", path.name.casefold())
    return tuple((1, int(token)) if token.isdigit() else (0, token) for token in tokens), path.name


def ordered_inputs(files, reverse=False, *, preserve_order=False) -> list[Path]:
    paths = [Path(p).expanduser().resolve(strict=True) for p in files]
    if not 1 <= len(paths) <= 30:
        raise ValueError("Chọn từ 1 đến 30 video.")
    names = set()
    for path in paths:
        if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f"Tệp video không được hỗ trợ: {path.name}")
        if path.name.casefold() in names:
            raise ValueError(f"Tên tệp bị trùng: {path.name}")
        names.add(path.name.casefold())
    if preserve_order:return paths[::-1] if reverse else paths
    return sorted(paths, key=natural_key, reverse=reverse)



def clips_from_folder(folder, *, reverse=False):
    """Import direct video files only, in natural order; never trim an oversized set."""
    folder=project_path(Path(folder).expanduser().absolute())
    if not folder.is_dir():raise ValueError("Chọn thư mục chứa clip.")
    clips=[]
    for index,path in enumerate(folder.iterdir(),1):
        if index>5000:raise ValueError("Thư mục quá nhiều mục. Chọn thư mục riêng chứa clip.")
        if path.name.startswith(".") or path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        if path.is_symlink() or not path.is_file():continue
        source=project_path(path.name,folder)
        if not source.stat().st_size:raise ValueError(f"Tệp video rỗng: {path.name}")
        clips.append(source)
        if len(clips)>30:raise ValueError("Thư mục có hơn 30 clip. Chọn clip riêng; không tự cắt danh sách.")
    if not clips:raise ValueError("Không có video MP4/WebM/MOV/MKV trực tiếp trong thư mục.")
    return ordered_inputs(clips,reverse)


def update_clip_selection(current, incoming, dialogue, mode, *, preserve_order=False):
    """Edit a list of source references; preserve dialogue for unchanged clips."""
    if mode not in ("replace","add","remove"):
        raise ValueError("Thao tác danh sách clip không hợp lệ.")
    current=[Path(p).expanduser().resolve() for p in current]
    incoming=[Path(p).expanduser().resolve() for p in incoming]
    dialogue={Path(p).expanduser().resolve():value for p,value in dialogue.items()}
    if mode=="replace":
        candidates=incoming
    elif mode=="add":
        candidates=list(dict.fromkeys([*current,*incoming]))
    else:
        removed=set(incoming)
        candidates=[p for p in current if p not in removed]
    selected=ordered_inputs(candidates,preserve_order=preserve_order and mode!="replace") if candidates else []
    kept={p:value for p,value in dialogue.items() if p in selected}
    return selected,kept,len(dialogue)-len(kept)



def move_clip_order(paths, index, step):
    """Move one reference one position without changing the source files."""
    if type(index) is not int or step not in (-1,1) or not 0<=index<len(paths):
        raise ValueError("Chọn clip và vị trí hợp lệ.")
    result=list(paths);target=index+step
    if 0<=target<len(result):result[index],result[target]=result[target],result[index]
    return result


def winget_ffmpeg_pair(local_appdata):
    """Recognize the installed Gyan FFmpeg package, never search arbitrary folders."""
    if not local_appdata:return None
    package=Path(local_appdata)/"Microsoft"/"WinGet"/"Packages"/"Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    candidates=[]
    try:
        for folder in package.iterdir():
            match=re.fullmatch(r"ffmpeg-(\d+(?:\.\d+)*)(?:-full_build|-essentials_build)",folder.name,flags=re.I)
            if not match:continue
            pair=tuple(folder/"bin"/(name+".exe") for name in ("ffmpeg","ffprobe"))
            if all(p.is_file() for p in pair):
                candidates.append((tuple(map(int,match[1].split("."))),"full_build" in folder.name.casefold(),pair))
    except OSError:
        return None
    if not candidates:return None
    return tuple(str(p.resolve()) for p in max(candidates,key=lambda item:item[:2])[2])


def resolve_tool(name, folder=None, which=None, local_appdata=None):
    """Prefer a complete portable pair, then the known WinGet package, then PATH."""
    folder=Path(folder) if folder is not None else Path(__file__).resolve().parent
    # Tests and other callers supplying their own PATH lookup do not inspect the host.
    if local_appdata is None and os.name=="nt" and (which is None or which is shutil.which):
        local_appdata=os.environ.get("LOCALAPPDATA")
    which=which or shutil.which
    if name in ("ffmpeg","ffprobe"):
        portable=folder/"ffmpeg"/"bin"
        suffix=".exe" if os.name=="nt" else ""
        if portable.is_dir():
            paths=[portable/(tool+suffix) for tool in ("ffmpeg","ffprobe")]
            if not all(path.is_file() for path in paths):
                raise RuntimeError("Thư mục ffmpeg/bin thiếu ffmpeg hoặc ffprobe. Cần đủ cả hai từ cùng một bản FFmpeg.")
            return str(paths[0 if name=="ffmpeg" else 1].resolve())
        installed=winget_ffmpeg_pair(local_appdata)
        if installed:return installed[0 if name=="ffmpeg" else 1]
    return which(name)


def executable(name: str) -> str:
    path = resolve_tool(name)
    if not path:
        raise RuntimeError(f"Chưa tìm thấy {name}. Cần cài FFmpeg và FFprobe hoặc đặt cả hai trong ffmpeg/bin.")
    return path


def verify_h264_engine(ffmpeg, run=None):
    """Exercise the actual encoder/options rather than trusting -version alone."""
    run=run or subprocess.run
    args=[ffmpeg,"-nostdin","-hide_banner","-loglevel","error","-f","lavfi","-i",
          "color=black:s=64x64:r=30:d=0.1","-c:v","libx264","-preset","veryfast",
          "-crf","20","-pix_fmt","yuv420p","-frames:v","1","-f","null","-"]
    try:
        proc=run(args,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=15,check=False)
        if proc.returncode==0:return
        detail=(proc.stderr or proc.stdout or "Không mã hóa được H.264.")[-350:].strip()
    except (OSError,subprocess.TimeoutExpired) as error:
        detail=str(error)
    raise RuntimeError("FFmpeg không tương thích với bộ mã hóa H.264 (libx264).\n"
                       f"Đang dùng: {ffmpeg}\n{detail}\n"
                       "Dùng bản FFmpeg có libx264 từ https://ffmpeg.org/download.html; "
                       "đặt ffmpeg và ffprobe cùng bản trong ffmpeg/bin cạnh START-WINDOWS.cmd.")


def probe(path: Path, ffprobe: str) -> dict:
    process = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False,
    )
    if process.returncode:
        raise ValueError(f"Không đọc được tệp {path.name}: {process.stderr[-400:]}")
    data = json.loads(process.stdout)
    if not isinstance(data.get("streams"), list):
        raise ValueError(f"Không có thông tin media: {path.name}")
    return data


def clip_preview(path, ffmpeg=None, ffprobe=None):
    """Decode just one small PNG in memory; no output file or AI required."""
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("Chọn tệp video để xem trước.")
    ffmpeg=ffmpeg or executable("ffmpeg");ffprobe=ffprobe or executable("ffprobe")
    info=probe(path,ffprobe)
    stream=next((v for v in info["streams"] if v.get("codec_type")=="video" and not v.get("disposition",{}).get("attached_pic")),None)
    if not stream:raise ValueError("Tệp không có video.")
    result=subprocess.run([ffmpeg,"-nostdin","-v","error","-threads","1","-i",str(path),
        "-map","0:V:0","-frames:v","1","-vf","scale=300:260:force_original_aspect_ratio=decrease,setsar=1",
        "-an","-c:v","png","-threads","1","-f","image2pipe","-"],capture_output=True,timeout=15,check=False)
    if result.returncode or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Không đọc được ảnh xem trước của clip.")
    try:duration=float(stream.get("duration") or info.get("format",{}).get("duration") or 0)
    except (ValueError,TypeError):duration=0
    return result.stdout, int(stream["width"]), int(stream["height"]), duration


def open_local_video(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("Không tìm thấy video để mở.")
    if os.name=="nt":os.startfile(str(path))
    elif shutil.which("xdg-open"):subprocess.Popen(["xdg-open",str(path)],shell=False)
    elif sys.platform=="darwin":subprocess.Popen(["open",str(path)],shell=False)
    else:raise RuntimeError("Không tìm thấy trình phát video mặc định.")


def run_ffmpeg(ffmpeg, args, cancelled: threading.Event, cwd=None):
    if cancelled.is_set():
        raise RuntimeError("Đã dừng.")
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                              stdout=logs, stderr=logs, shell=False, cwd=cwd) as process:
            while process.poll() is None:
                if cancelled.wait(0.15):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    raise RuntimeError("Đã dừng.")
            if process.returncode:
                logs.seek(0, os.SEEK_END)
                logs.seek(max(0, logs.tell() - 1500))
                raise RuntimeError("FFmpeg lỗi: " + logs.read().decode("utf-8", "replace"))


def publish_exclusive(source: Path, dest: Path):
    """Do not overwrite a user's existing movie, even if a race occurs."""
    try:
        os.link(source, dest)
    except FileExistsError:
        raise
    except OSError:
        with dest.open("xb") as out:
            try:
                with source.open("rb") as inp:
                    shutil.copyfileobj(inp, out, length=1024 * 1024)
            except BaseException:
                out.close()
                dest.unlink(missing_ok=True)
                raise


def join_crossfade(work, count, transition_ms, keep_audio, ffmpeg, ffprobe, cancelled):
    """Overlap normalized 30fps clips; audio follows the same frame-based timeline."""
    fade_frames = transition_ms * 30 // 1000
    frames = []
    args = ["-filter_complex_threads", "1"]
    for i in range(1, count+1):
        path = work / f"clip-{i:03}.mp4"
        stream = next(s for s in probe(path, ffprobe)["streams"] if s["codec_type"] == "video")
        n = int(stream["nb_frames"])
        if n <= 2 * fade_frames:
            raise ValueError(f"Cảnh {i} quá ngắn cho chuyển cảnh đã chọn; giảm thời lượng mờ chồng.")
        frames.append(n)
        args += ["-threads", "1", "-i", path]
    filters = []
    for i, n in enumerate(frames):
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,fps=30,format=yuv444p[v{i}]")
        if keep_audio:
            filters.append(f"[{i}:a]aresample=48000,apad,atrim=end_sample={n*1600},asetpts=PTS-STARTPTS[a{i}]")
    total = frames[0]
    v, a = "v0", "a0"
    for i in range(1, count):
        filters.append(f"[{v}][v{i}]xfade=transition=fade:duration={transition_ms/1000:.3f}:offset={(total-fade_frames)/30:.6f},setpts=PTS-STARTPTS,fps=30,format=yuv444p[x{i}]")
        v = f"x{i}"
        if keep_audio:
            filters.append(f"[{a}][a{i}]acrossfade=ns={fade_frames*1600}[y{i}]")
            a = f"y{i}"
        total += frames[i]-fade_frames
    args += ["-filter_complex", ";".join(filters), "-map", f"[{v}]", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2"]
    if keep_audio:
        args += ["-map", f"[{a}]", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
    else:
        args += ["-an"]
    args += ["-t", f"{total/30:.6f}", "-movflags", "+faststart", work/"joined.mp4"]
    run_ffmpeg(ffmpeg, args, cancelled)

def timecode(ms):
    h, remain = divmod(ms, 3600000)
    m, remain = divmod(remain, 60000)
    sec, frac = divmod(remain, 1000)
    return f"{h:02}:{m:02}:{sec:02},{frac:03}"


@dataclass(frozen=True)
class LocalVoice:
    model: Path
    speaker: int = 0


def vietnamese_model(model):
    """Only explicit local Vietnamese eSpeak Piper models; no model lookup/download."""
    model = Path(model).expanduser().resolve(strict=True)
    config = Path(str(model)+".json")
    if model.suffix.lower()!=".onnx" or not model.is_file() or model.stat().st_size==0:
        raise ValueError("Chọn mô hình giọng Piper ONNX trên máy.")
    if not config.is_file() or config.stat().st_size>1_000_000:
        raise ValueError("Thiếu tệp cấu hình .onnx.json cùng thư mục với mô hình.")
    try:
        data=json.loads(config.read_text(encoding="utf-8-sig"))
        lang=data.get("espeak",{}).get("voice","").lower().replace("_","-")
        speakers=data.get("num_speakers",1)
        if data.get("phoneme_type","espeak")!="espeak" or not (lang=="vi" or lang.startswith("vi-")):
            raise ValueError("Chỉ nhận mô hình Piper tiếng Việt (espeak vi).")
        if type(speakers) is not int or not 1<=speakers<=1000:
            raise ValueError("Số giọng trong mô hình không hợp lệ.")
    except (AttributeError,TypeError,json.JSONDecodeError) as error:
        raise ValueError("Cấu hình giọng Piper không hợp lệ.") from error
    return model,config,speakers


def checked_voice(choice):
    model,_,speakers=vietnamese_model(choice.model)
    if type(choice.speaker) is not int or not 0<=choice.speaker<speakers:
        raise ValueError("Mã giọng vượt ngoài số giọng của mô hình.")
    return LocalVoice(model,choice.speaker)


def piper_command():
    for module in ("piper_tts","piper"):
        if importlib.util.find_spec(module) is not None:
            return [sys.executable,"-m",module]
    raise RuntimeError("Chưa cài Piper TTS. Cài gói piper-tts vào Python đang chạy ứng dụng; không tự tải hay dùng dịch vụ trả phí.")


def synthesize_piper(choice, text, output, cancelled):
    choice=checked_voice(choice)
    if cancelled.is_set():
        raise RuntimeError("Đã dừng.")
    model,config,_=vietnamese_model(choice.model)
    line=output.with_suffix(".txt")
    line.write_text(text+"\n",encoding="utf-8")
    args=piper_command()+["-m",str(model),"-c",str(config),"-s",str(choice.speaker),
        "--input-file",str(line),"-f",str(output)]
    env=dict(os.environ,PYTHONUTF8="1")
    deadline=time.monotonic()+120
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=logs,stderr=logs,shell=False,env=env,cwd=output.parent) as process:
            while process.poll() is None:
                if cancelled.wait(.15) or time.monotonic()>deadline:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                    raise RuntimeError("Đã dừng." if cancelled.is_set() else "Piper quá thời gian tạo giọng (120 giây).")
            if process.returncode:
                logs.seek(0,os.SEEK_END);logs.seek(max(0,logs.tell()-1000))
                raise RuntimeError("Piper không tạo được lời thoại: "+logs.read().decode("utf-8","replace"))
    try:
        with wave.open(str(output),"rb") as wav:
            if wav.getnframes()<=0 or wav.getframerate()<=0 or wav.getnchannels() not in (1,2):
                raise ValueError("WAV rỗng")
    except (OSError,EOFError,wave.Error,ValueError) as error:
        raise RuntimeError("Piper chưa tạo tệp WAV hợp lệ.") from error
    return output


def voice_library_path():
    base=Path(os.environ["LOCALAPPDATA"]) if os.name=="nt" and os.environ.get("LOCALAPPDATA") else Path.home()/".creative-studio-lite"
    return base/("CreativeStudioLite" if os.name=="nt" and os.environ.get("LOCALAPPDATA") else "data")/"voices.json"


def clean_profile_name(name):
    if not isinstance(name,str) or not name.strip() or len(name.strip())>60 or any(ord(c)<32 for c in name):
        raise ValueError("Tên giọng cần 1–60 ký tự, không xuống dòng.")
    return name.strip()


def load_voice_library(path):
    path=Path(path)
    if not path.exists():return {}
    if not path.is_file() or path.stat().st_size>256000:
        raise ValueError("Tệp thư viện giọng không hợp lệ.")
    try:
        data=json.loads(path.read_text(encoding="utf-8-sig"))
        rows=data["profiles"]
        if data["version"]!=1 or not isinstance(rows,list) or len(rows)>100:
            raise ValueError("Phiên bản hoặc số giọng không hợp lệ.")
        result={};names=set()
        for row in rows:
            name=clean_profile_name(row["name"])
            model=Path(row["model"]);speaker=row["speaker"]
            if name.casefold() in names or not model.is_absolute() or model.suffix.lower()!=".onnx" or type(speaker) is not int or not 0<=speaker<1000:
                raise ValueError("Mục giọng không hợp lệ.")
            names.add(name.casefold());result[name]=LocalVoice(model,speaker)
        return result
    except (KeyError,TypeError,AttributeError,json.JSONDecodeError) as error:
        raise ValueError("Thư viện giọng bị lỗi. Không ghi đè tệp hiện có.") from error


def write_voice_library(path,profiles):
    if len(profiles)>100:raise ValueError("Tối đa 100 tên giọng.")
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    data={"version":1,"profiles":[{"name":name,"model":str(v.model),"speaker":v.speaker} for name,v in profiles.items()]}
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".voices-",suffix=".tmp",delete=False) as handle:
            tmp=Path(handle.name)
            json.dump(data,handle,ensure_ascii=False,indent=2);handle.flush();os.fsync(handle.fileno())
        os.replace(tmp,path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)


def save_voice_profile(path,name,choice,replace=False):
    name=clean_profile_name(name);choice=checked_voice(choice)
    profiles=load_voice_library(path)
    old=next((k for k in profiles if k.casefold()==name.casefold()),None)
    if old is not None:
        if not replace:raise ValueError("Tên giọng đã có. Chọn tên mới hoặc xác nhận thay thế.")
        del profiles[old]
    profiles[name]=choice
    write_voice_library(path,profiles)
    return profiles


def remove_voice_profile(path,name):
    profiles=load_voice_library(path)
    if name not in profiles:raise ValueError("Tên giọng không còn trong thư viện.")
    del profiles[name]
    write_voice_library(path,profiles)
    return profiles


def preview_voice(choice,text,dest,cancelled):
    text=text.strip()
    if not text or len(text)>160 or any(ord(c)<32 for c in text):
        raise ValueError("Câu thử cần 1–160 ký tự trên một dòng.")
    dest=Path(dest).expanduser().resolve()
    if dest.suffix.lower()!=".wav" or not dest.parent.is_dir():
        raise ValueError("Chọn đường dẫn WAV trong thư mục hiện có.")
    if dest.exists():raise FileExistsError("Tệp WAV đã tồn tại; chọn tên mới.")
    with tempfile.TemporaryDirectory(prefix=".voice-preview-",dir=dest.parent) as temp:
        sample=synthesize_piper(choice,text,Path(temp)/"preview.wav",cancelled)
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        publish_exclusive(sample,dest)
    return dest


def build_dialogue(clips, dialogue, work, joined, transition_ms, ffmpeg, ffprobe, cancelled, progress):
    """Place recordings or local synthetic speech in each scene without overlap."""
    recordings = []
    captions = []
    intervals = []
    elapsed_frames = 0
    fade_frames = transition_ms * 30 // 1000
    total_frames = 0
    for i, clip in enumerate(clips):
        stream = next(s for s in probe(work / f"clip-{i+1:03}.mp4", ffprobe)["streams"] if s["codec_type"] == "video")
        n = int(stream["nb_frames"])
        start_frame=elapsed_frames + (fade_frames if i else 0)
        end_frame=elapsed_frames + n - (fade_frames if i < len(clips)-1 else 0)
        start_ms = round(start_frame * 1000 / 30)
        end_ms = round(end_frame * 1000 / 30)
        elapsed_frames += n - fade_frames
        total_frames = elapsed_frames + fade_frames
        if clip not in dialogue:
            continue
        path, text = dialogue[clip]
        if isinstance(path,LocalVoice):
            progress(f"Đang tạo giọng Việt cục bộ cảnh {i+1}…")
            path=synthesize_piper(path,text,work/f"tts-{i+1:03}.wav",cancelled)
        voice = work / f"voice-{i+1:03}.wav"
        progress(f"Đang đồng bộ lời thoại cảnh {i+1}…")
        if isinstance(text,SceneDialogue):text.verify_audio(path)
        run_ffmpeg(ffmpeg, ["-i", path, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", voice], cancelled)
        info = probe(voice, ffprobe)
        duration_ms = round(float(info["format"]["duration"])*1000)
        if duration_ms <= 0 or start_ms + duration_ms > end_ms:
            raise ValueError(f"Lời thoại cảnh {i+1} dài hơn phần cảnh không chuyển tiếp. Hãy rút ngắn câu thoại/bản thu hoặc giảm chuyển cảnh.")
        recordings.append((start_frame*1600,end_frame*1600,voice))
        if isinstance(text,SceneDialogue):
            text.verify_audio(path)
            text.check_duration(duration_ms,end_ms-start_ms)
            for cue in text.cues:
                a=start_ms+cue.start_ms;b=start_ms+cue.end_ms
                intervals.append((a/1000,b/1000))
                captions.append(f"{len(captions)+1}\n{timecode(a)} --> {timecode(b)}\n{cue.text}\n")
        else:
            intervals.append((start_ms/1000,(start_ms+duration_ms)/1000))
            captions.append(f"{len(captions)+1}\n{timecode(start_ms)} --> {timecode(start_ms+duration_ms)}\n{text}\n")
    duration = total_frames / 30
    # Speech is deliberately non-overlapping. Assemble a finite PCM track
    # instead of using an unbounded multi-input amix/apad mux graph.
    track=work/"dialogue.wav"
    with wave.open(str(track),"wb") as out:
        out.setparams((2,2,48000,0,"NONE","not compressed"))
        pos=0
        def silence(frames):
            while frames>0:
                if cancelled.is_set():raise RuntimeError("Đã dừng.")
                count=min(frames,48000)
                out.writeframesraw(bytes(count*4))
                frames-=count
        for start,end,voice in recordings:
            with wave.open(str(voice),"rb") as source:
                frames=source.getnframes()
                if start<pos or start+frames>end or start+frames>total_frames*1600:
                    raise ValueError("Lời thoại vượt quá phần cảnh không chuyển tiếp.")
                if (source.getnchannels(),source.getsampwidth(),source.getframerate())!=(2,2,48000):
                    raise ValueError("Định dạng PCM lời thoại không hợp lệ.")
                silence(start-pos)
                remaining=frames
                while remaining:
                    if cancelled.is_set():raise RuntimeError("Đã dừng.")
                    data=source.readframes(min(remaining,48000))
                    if not data or len(data)%4:raise ValueError("Tệp PCM lời thoại bị thiếu dữ liệu.")
                    out.writeframesraw(data)
                    remaining-=len(data)//4
                pos=start+frames
        silence(total_frames*1600-pos)
    final = work / "dubbed.mp4"
    run_ffmpeg(ffmpeg, ["-i",joined,"-i",track,"-map","0:v:0","-map","1:a:0",
        "-c:v","copy","-c:a","aac","-b:a","160k","-t",f"{duration:.6f}","-movflags","+faststart",final],cancelled)
    return final, ("\n".join(captions),duration), intervals


def mix_background(video, music, volume, work, ffmpeg, ffprobe, cancelled, intervals=()):
    """Mix local background audio using known dialogue timing for deterministic ducking."""
    info = probe(video, ffprobe)
    stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    duration = float(stream.get("duration") or info["format"]["duration"])
    if duration <= 0:
        raise ValueError("Không xác định được thời lượng video.")
    # Prepare a finite, frame-aligned bed before mixing: separate loop decoding
    # from the multi-input filtergraph to avoid early EOF at loop boundaries.
    bed = work / "background.wav"
    run_ffmpeg(ffmpeg, ["-stream_loop", "-1", "-i", music, "-map", "0:a:0", "-vn",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", "-t", f"{duration:.6f}", bed], cancelled)
    fade = min(0.35, duration / 3)
    # Lower the bed to 30% of its chosen level during each known dialogue interval.
    # Smooth ramps (120ms down, 250ms up), bounded even for adjacent lines.
    envelope = "1"
    for start,end in intervals:
        down=max(0,start-.12)
        # min/max expression with linear ramps; all values are from decoded audio timing.
        if start>down:
            before=f"if(lt(t,{start:.6f}),1-0.7*(t-{down:.6f})/{start-down:.6f},"
        else:
            before=""
        after=f"if(lte(t,{end:.6f}),0.3, min(1,0.3+0.7*(t-{end:.6f})/0.25))"
        if before:after=before+after+")"
        factor=f"if(lt(t,{down:.6f}),1,{after})"
        envelope=f"min({envelope},{factor})"
    gain=f"volume='{volume/100:.2f}*if(isnan(t),1,{envelope})':eval=frame"
    music_filter = (f"[1:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,"
                    f"atrim=duration={duration:.6f},{gain},"
                    f"afade=t=in:d={fade:.6f},afade=t=out:st={duration-fade:.6f}:d={fade:.6f}")
    if any(s["codec_type"] == "audio" for s in info["streams"]):
        graph = (music_filter + "[bg];"
                 f"[0:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad=whole_dur={duration:.6f},atrim=duration={duration:.6f}[main];"
                 "[main][bg]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95:level=0:latency=1[mix]")
    else:
        graph = music_filter + ",alimiter=limit=0.95:level=0:latency=1[mix]"
    final = work / "mixed.mp4"
    run_ffmpeg(ffmpeg, ["-filter_complex_threads", "1", "-i", video, "-i", bed, "-filter_complex", graph,
        "-map", "0:v:0", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        "-ar", "48000", "-ac", "2", "-t", f"{duration:.6f}", "-movflags", "+faststart", final], cancelled)
    return final


def validate_dialogue(clips, dialogue):
    result = {}
    for key, (voice, text) in dialogue.items():
        clip = Path(key).resolve(strict=True)
        if clip not in clips or clip in result:
            raise ValueError("Lời thoại phải gắn với một clip đang chọn.")
        if isinstance(voice,LocalVoice):
            voice=checked_voice(voice)
        else:
            voice = Path(voice).resolve(strict=True)
            if not voice.is_file() or voice.suffix.lower() not in AUDIO_EXTENSIONS:
                raise ValueError("Lời thoại cần bản thu hoặc mô hình Việt Piper trên máy.")
        if isinstance(text,SceneDialogue):
            if isinstance(voice,LocalVoice):raise ValueError("Phụ đề hội thoại nhiều vai cần bản thu đã tạo.")
            text.verify_audio(voice)
        else:
            if not isinstance(text,str) or not text.strip() or len(text.strip())>160 or any(ord(c)<32 for c in text):
                raise ValueError("Nhập lời thoại một dòng, tối đa 160 ký tự.")
            text=text.strip()
        result[clip] = (voice, text)
    return result


def match_dialogue_folder(clips, folder, existing):
    """Match exact case-insensitive stems, never overwrite existing scene dialogue."""
    clips=ordered_inputs(clips,preserve_order=True)
    folder=project_path(Path(folder).expanduser().absolute())
    if not folder.is_dir():raise ValueError("Chọn thư mục bản thu và lời thoại TXT.")
    existing=validate_dialogue(clips,existing)
    by_stem={}
    for clip in clips:by_stem.setdefault(clip.stem.casefold(),[]).append(clip)
    candidates={}
    for i,path in enumerate(folder.iterdir(),1):
        if i>5000:raise ValueError("Thư mục quá nhiều mục; chọn thư mục riêng.")
        kind="text" if path.suffix.lower()==".txt" else "audio" if path.suffix.lower() in AUDIO_EXTENSIONS else None
        stem=path.stem.casefold()
        if not kind or stem not in by_stem or path.name.startswith(".") or path.is_symlink() or not path.is_file():continue
        candidates.setdefault(stem,{}).setdefault(kind,[]).append(project_path(path.name,folder))
    added={};missing=[]
    for clip in clips:
        if clip in existing:continue
        stem=clip.stem.casefold();group=candidates.get(stem,{})
        if len(by_stem[stem])>1 and group:
            raise ValueError(f"Nhiều clip có cùng tên gốc {clip.stem}; không tự ghép.")
        audio=group.get("audio",[]);texts=group.get("text",[])
        if len(audio)>1 or len(texts)>1:
            raise ValueError(f"Trùng bản thu/TXT cho {clip.name}; giữ một cặp duy nhất.")
        if not audio or not texts:
            missing.append(clip);continue
        if not audio[0].stat().st_size:raise ValueError(f"Bản thu rỗng: {audio[0].name}")
        with texts[0].open("rb") as handle: raw=handle.read(4097)
        if len(raw)>4096:raise ValueError(f"Tệp lời thoại quá lớn: {texts[0].name}")
        try:line=raw.decode("utf-8-sig").strip()
        except UnicodeError as error:raise ValueError(f"TXT phải dùng UTF-8: {texts[0].name}") from error
        added[clip]=(audio[0],line)
    return validate_dialogue(clips,added),missing


def match_piper_script_folder(clips,folder,existing,profiles):
    """Read per-clip UTF-8 scripts: saved voice name on line one, speech on line two."""
    clips=ordered_inputs(clips,preserve_order=True)
    folder=project_path(Path(folder).expanduser().absolute())
    if not folder.is_dir():raise ValueError("Chọn thư mục kịch bản TXT.")
    existing=validate_dialogue(clips,existing)
    by_name={}
    for name,voice in profiles.items():
        key=clean_profile_name(name).casefold()
        if key in by_name:raise ValueError("Tên giọng trong thư viện bị trùng.")
        by_name[key]=voice
    by_stem={}
    for clip in clips:by_stem.setdefault(clip.stem.casefold(),[]).append(clip)
    candidates={}
    for i,path in enumerate(folder.iterdir(),1):
        if i>5000:raise ValueError("Thư mục quá nhiều mục; chọn thư mục kịch bản riêng.")
        stem=path.stem.casefold()
        if path.suffix.lower()!=".txt" or stem not in by_stem or path.name.startswith(".") or path.is_symlink() or not path.is_file():continue
        candidates.setdefault(stem,[]).append(project_path(path.name,folder))
    added={};missing=[]
    for clip in clips:
        if clip in existing:continue
        stem=clip.stem.casefold();texts=candidates.get(stem,[])
        if texts and (len(by_stem[stem])>1 or len(texts)>1):
            raise ValueError(f"Tên kịch bản trùng cho {clip.name}.")
        if not texts:missing.append(clip);continue
        with texts[0].open("rb") as handle:raw=handle.read(4097)
        if len(raw)>4096:raise ValueError(f"Tệp kịch bản quá lớn: {texts[0].name}")
        try:rows=raw.decode("utf-8-sig").strip().splitlines()
        except UnicodeError as error:raise ValueError(f"TXT phải dùng UTF-8: {texts[0].name}") from error
        if len(rows)!=2:raise ValueError(f"{texts[0].name}: cần đúng hai dòng, tên giọng đã lưu và lời thoại.")
        name=clean_profile_name(rows[0]);voice=by_name.get(name.casefold())
        if not isinstance(voice,LocalVoice):raise ValueError(f"Chưa có giọng Piper '{name}' trong thư viện ({clip.name}).")
        added[clip]=(LocalVoice(project_path(voice.model),voice.speaker),rows[1])
    return validate_dialogue(clips,added),missing


def checked_asr_model(model):
    model=Path(model).expanduser().resolve(strict=True)
    if not model.is_dir():raise ValueError("Chọn thư mục mô hình Whisper CTranslate2 trên máy.")
    for name in ("model.bin","config.json","tokenizer.json"):
        file=model/name
        if not file.is_file() or file.stat().st_size==0:
            raise ValueError(f"Mô hình Whisper thiếu {name}; không tự tải.")
    if not any((model/name).is_file() and (model/name).stat().st_size>0 for name in ("vocabulary.txt","vocabulary.json")):
        raise ValueError("Mô hình Whisper thiếu từ vựng cục bộ.")
    return model


def asr_worker_command():
    if importlib.util.find_spec("faster_whisper") is None:
        raise RuntimeError("Chưa cài faster-whisper vào Python của ứng dụng. Không tự tải hay sử dụng API.")
    return [sys.executable,str(Path(__file__).resolve()),"--asr-worker"]


def segments_to_srt(segments,duration):
    if not math.isfinite(duration) or duration<=0 or duration>359999:
        raise ValueError("Thời lượng nhận dạng không hợp lệ.")
    blocks=[];previous_end=0
    limit=round(duration*1000)
    for segment in segments:
        start=float(segment.start);end=float(segment.end)
        text=" ".join(segment.text.split())
        if not text:continue
        if not (math.isfinite(start) and math.isfinite(end) and 0<=start<end<=duration+.5):
            raise ValueError("Mốc phụ đề AI không hợp lệ.")
        a=max(previous_end,round(start*1000));b=min(limit,round(end*1000))
        if b<=a:continue
        if len(text)>500 or len(blocks)>=10000:
            raise ValueError("Phụ đề AI quá dài; cần xử lý đoạn ngắn hơn.")
        blocks.append(f"{len(blocks)+1}\n{timecode(a)} --> {timecode(b)}\n{text}\n")
        previous_end=b
    if not blocks:raise ValueError("Không phát hiện lời nói tiếng Việt; kiểm tra âm thanh nguồn.")
    result="\n".join(blocks)
    if len(result.encode("utf-8"))>1_000_000:raise ValueError("Phụ đề AI vượt quá 1 MB.")
    return result


def asr_worker(model,audio,out,duration):
    model=checked_asr_model(model)
    # Disable model-hub downloads and usage telemetry for this child process.
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
    from faster_whisper import WhisperModel
    engine=WhisperModel(str(model),device="cpu",compute_type="int8",local_files_only=True)
    if not engine.model.is_multilingual:
        raise ValueError("Mô hình chỉ hỗ trợ tiếng Anh; chọn Whisper đa ngôn ngữ.")
    segments,_=engine.transcribe(str(audio),language="vi",task="transcribe",beam_size=3,vad_filter=True,condition_on_previous_text=False)
    Path(out).write_text(segments_to_srt(segments,float(duration)),encoding="utf-8")


def recognize_captions(video,model,work,ffmpeg,ffprobe,cancelled):
    info=probe(video,ffprobe)
    if not any(s["codec_type"]=="audio" for s in info["streams"]):
        raise ValueError("Không có tiếng chính để tạo phụ đề tự động.")
    v=next(s for s in info["streams"] if s["codec_type"]=="video")
    duration=float(v.get("duration") or info["format"]["duration"])
    audio=work/"asr-input.wav";out=work/"asr-output.srt"
    run_ffmpeg(ffmpeg,["-i",video,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le","-t",f"{duration:.6f}",audio],cancelled)
    args=asr_worker_command()+[str(model),str(audio),str(out),str(duration)]
    env=dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONUTF8="1")
    deadline=time.monotonic()+1800
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=logs,stderr=logs,env=env,cwd=work,shell=False) as process:
            while process.poll() is None:
                if cancelled.wait(.15) or time.monotonic()>deadline:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                    raise RuntimeError("Đã dừng." if cancelled.is_set() else "Whisper quá thời gian nhận dạng (30 phút).")
            if process.returncode:
                logs.seek(0,os.SEEK_END);logs.seek(max(0,logs.tell()-1200))
                raise RuntimeError("Whisper không tạo được phụ đề: "+logs.read().decode("utf-8","replace"))
    captions=read_subtitles(out)
    if captions[1]>duration+.15:raise ValueError("Mốc phụ đề AI dài hơn phim.")
    return captions


def mix_original_ambience(video, original, volume, work, ffmpeg, ffprobe, cancelled):
    """Mix the aligned original soundtrack beneath new speech, never loop it."""
    info=probe(video,ffprobe)
    stream=next(s for s in info["streams"] if s["codec_type"]=="video")
    duration=float(stream.get("duration") or info["format"]["duration"])
    if duration<=0:raise ValueError("Không xác định được thời lượng phim.")
    graph=(f"[0:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,apad,atrim=duration={duration:.6f}[voice];"
           f"[1:a:0]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={volume/100:.2f},apad,atrim=duration={duration:.6f}[ambience];"
           "[voice][ambience]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95:level=0:latency=1[mix]")
    result=work/"ambience-mixed.mp4"
    run_ffmpeg(ffmpeg,["-filter_complex_threads","1","-i",video,"-i",original,"-filter_complex",graph,
        "-map","0:v:0","-map","[mix]","-c:v","copy","-c:a","aac","-b:a","160k","-ar","48000","-ac","2",
        "-t",f"{duration:.6f}","-movflags","+faststart",result],cancelled)
    return result


def preflight_clips(clips,ffprobe,transition_ms,caption_data,dialogue,sound_info,cancelled,progress):
    """Check all sources before the first expensive render; retain probe results."""
    from quality_check import duration as media_duration
    from lip_sync_bridge import lip_sync_alignment_note
    inspected=[];durations=[];warnings=[]
    fade=transition_ms/1000
    def check_cancel():
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
    def warn(message):
        warnings.append(message);progress("Cảnh báo: "+message)
    for i,clip in enumerate(clips,1):
        check_cancel()
        progress(f"Đang kiểm tra đầu vào {i}/{len(clips)}: {clip.name}")
        data=probe(clip,ffprobe);check_cancel()
        stream=next((x for x in data["streams"] if x.get("codec_type")=="video" and not x.get("disposition",{}).get("attached_pic")),None)
        if stream is None:raise ValueError(f"Tệp không có video: {clip.name}")
        # Stream duration only; the container may also include longer audio.
        d=media_duration(stream,{})
        durations.append(d);inspected.append(data)
        alignment=lip_sync_alignment_note(data,dialogue.get(clip,(None,))[0],
            transition_ms if i>1 else 0,transition_ms if i<len(clips) else 0,cancelled)
        if alignment is not None and alignment[0]=="warning":warn(f"Cảnh {i}: {alignment[1]}")
        if fade and d is not None and d+2/30<=2*fade:
            raise ValueError(f"Cảnh {i} ({clip.name}) quá ngắn cho chuyển cảnh đã chọn; giảm thời lượng mờ chồng.")
        if clip in dialogue:
            source,scene_text=dialogue[clip]
            if not isinstance(source,LocalVoice):
                voice_info=probe(source,ffprobe);check_cancel()
                voice_stream=next((x for x in voice_info["streams"] if x.get("codec_type")=="audio"),None)
                if voice_stream is None:raise ValueError(f"Lời thoại cảnh {i} không có luồng âm thanh.")
                length=media_duration(voice_stream,{})
                available=None if d is None else d-fade*((i>1)+(i<len(clips)))
                if isinstance(scene_text,SceneDialogue) and length is not None:
                    scene_text.check_duration(round(length*1000))
                if length is not None and available is not None and length>available+2/30:
                    raise ValueError(f"Lời thoại cảnh {i} dài hơn phần cảnh không chuyển tiếp. Hãy rút ngắn câu thoại/bản thu hoặc giảm chuyển cảnh.")
    numbers=[re.match(r"^shot[-_](\d{1,4})(?=[_.-]|$)",p.stem,re.I) for p in clips]
    if numbers and all(numbers):
        ids={int(x[1]) for x in numbers}
        if len(ids)==len(clips):
            gaps=sorted(set(range(min(ids),max(ids)+1))-ids)
            if gaps:
                detail=", ".join(str(x) for x in gaps[:12])+ (f"… ({len(gaps)} số)" if len(gaps)>12 else "")
                warn("Tên clip thiếu số cảnh "+detail+". Có thể bạn đã bỏ qua có chủ ý; vẫn giữ các clip đã chọn.")
    if all(d is not None for d in durations):
        total=sum(durations)-(len(clips)-1)*fade
        # A generous tolerance avoids rejecting normal frame-rate rounding.
        if caption_data and caption_data[1]>total+.15+len(clips)*2/30:
            raise ValueError("Phụ đề dài hơn video ước tính. Hãy chỉnh mốc thời gian SRT trước khi xuất.")
        if sound_info:
            audio_stream=next((s for s in sound_info["streams"] if s.get("codec_type")=="audio"),None)
            d=media_duration(audio_stream,sound_info) if audio_stream is not None else None
            if d is not None and d>total+.15+len(clips)*2/30:
                warn("Âm thanh mới dài hơn phim ước tính; phần dư sẽ bị cắt.")
    check_cancel()
    return inspected,warnings


def assemble(files, output, ratio="9:16", mute=False, audio=None, reverse=False,
             progress: Callable[[str], None] = print, cancelled: threading.Event | None = None, subtitles=None, transition_ms=0, dialogue=None, music=None, music_volume=25, asr_model=None, ambient_volume=0, *, preview=False, voice_volume=100, review_info=None, preserve_order=False, source_check=None) -> Path:
    cancelled = cancelled or threading.Event()
    clips = ordered_inputs(files, reverse,preserve_order=preserve_order)
    if transition_ms not in TRANSITIONS.values() or (transition_ms and len(clips)<2):
        raise ValueError("Chọn chuyển cảnh hợp lệ và ít nhất 2 clip.")
    if ratio not in RATIOS:
        raise ValueError("Tỷ lệ không hợp lệ.")
    if type(ambient_volume) is not int or ambient_volume not in VOLUME_LEVELS:
        raise ValueError("Chọn mức tiếng nền gốc hợp lệ.")
    if type(voice_volume) is not int or voice_volume not in VOLUME_LEVELS:
        raise ValueError("Chọn mức âm lượng lời thoại từ 0 đến 100%.")
    width, height = RATIOS[ratio]
    if preview:
        width, height = width//2, height//2
    preset, crf = ("ultrafast", "28") if preview else ("veryfast", "20")
    dest = Path(output).expanduser().resolve()
    if dest.suffix.lower() != ".mp4" or not dest.parent.is_dir():
        raise ValueError("Chọn thư mục có sẵn và tên kết thúc bằng .mp4.")
    if dest.exists() or dest in clips:
        raise FileExistsError("Tệp xuất đã tồn tại; chọn tên mới để bảo toàn dữ liệu.")
    ffmpeg, ffprobe = executable("ffmpeg"), executable("ffprobe")
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    verify_h264_engine(ffmpeg)
    sound = Path(audio).expanduser().resolve(strict=True) if audio else None
    sound_info=None
    if sound:
        if not sound.is_file() or sound.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError("Chỉ nhận tệp âm thanh đã có trên máy.")
        sound_info=probe(sound,ffprobe)
        if not any(s.get("codec_type") == "audio" for s in sound_info["streams"]):
            raise ValueError("Tệp không có luồng âm thanh.")
    background = Path(music).expanduser().resolve(strict=True) if music else None
    if background:
        if type(music_volume) is not int or music_volume not in VOLUME_LEVELS:
            raise ValueError("Chọn âm lượng nhạc nền từ 0 đến 100%.")
        if not background.is_file() or background.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError("Chọn tệp nhạc nền trên máy.")
        info = probe(background, ffprobe)
        if not any(s.get("codec_type")=="audio" for s in info["streams"]) or float(info["format"].get("duration",0)) <= 0:
            raise ValueError("Tệp nhạc nền không có âm thanh hoặc thời lượng hợp lệ.")
        if background == sound:
            raise ValueError("Tệp âm thanh chính và nhạc nền phải khác nhau.")
    caption_data=read_subtitles(subtitles) if subtitles else None
    dialogue = validate_dialogue(clips,dialogue) if dialogue else {}
    if any(isinstance(v,LocalVoice) for v,_ in dialogue.values()):piper_command()
    if dialogue and (sound or subtitles or not mute):
        raise ValueError("Lồng tiếng theo cảnh cần tắt âm thanh gốc và không chọn MP3/SRT chung.")
    asr=checked_asr_model(asr_model) if asr_model else None
    if asr:
        if subtitles or dialogue or (mute and not sound):
            raise ValueError("Phụ đề tự động cần âm thanh chính; không dùng cùng SRT hoặc lồng tiếng theo cảnh.")
        asr_worker_command()
    input_info,input_warnings=preflight_clips(clips,ffprobe,transition_ms,caption_data,dialogue,sound_info,cancelled,progress)
    if source_check is not None:
        progress("Đối chiếu SHA-256 nguồn trước khi mã hóa…")
        source_check()
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    if review_info is not None:review_info["inputWarnings"]=input_warnings
    mix_ambience = bool(ambient_volume and (sound or dialogue))
    keep_original = (not mute and not sound) or mix_ambience
    with tempfile.TemporaryDirectory(prefix=".creative-studio-", dir=dest.parent) as temp:
        work = Path(temp)
        for i, clip in enumerate(clips, 1):
            if cancelled.is_set():
                raise RuntimeError("Đã dừng.")
            data = input_info[i-1]
            streams = data["streams"]
            progress(f"Đang xử lý {i}/{len(clips)}: {clip.name}")
            args = ["-i", clip]
            has_audio = any(s.get("codec_type") == "audio" for s in streams)
            if keep_original and not has_audio:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            args += ["-map", "0:V:0", "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p",
                     "-c:v", "libx264", "-preset", preset, "-crf", crf]
            if keep_original:
                from quality_check import duration as media_duration
                source_stream=next(s for s in streams if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic"))
                seconds=media_duration(source_stream,{})
                args += ["-map", "0:a:0" if has_audio else "1:a:0", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
                if seconds is not None:
                    # Bound silence/padding to the known video duration. Infinite
                    # apad + shortest can overrun particularly short silent clips.
                    length=f"{seconds:.6f}"
                    args += ["-af",f"apad=whole_dur={length},atrim=duration={length}","-t",length]
                else:
                    args += ["-af","apad","-shortest"]
            else:
                args += ["-an"]
            # Do not expose the source voice fingerprint in the published movie.
            from lip_sync_bridge import LIP_SYNC_METADATA_KEY
            args += ["-metadata",f"{LIP_SYNC_METADATA_KEY}=",work / f"clip-{i:03}.mp4"]
            run_ffmpeg(ffmpeg, args, cancelled)
        manifest = work / "concat.txt"
        manifest.write_text("".join(f"file 'clip-{i:03}.mp4'\n" for i in range(1, len(clips)+1)), encoding="utf-8")
        joined = work / "joined.mp4"
        progress("Đang nối các cảnh…")
        if transition_ms:
            progress("Đang làm mượt chuyển cảnh và nối âm thanh gốc (nếu giữ)…")
            join_crossfade(work,len(clips),transition_ms,keep_original,ffmpeg,ffprobe,cancelled)
        else:
            run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "1", "-i", manifest, "-c", "copy", "-movflags", "+faststart", joined], cancelled)
        joined_duration=None
        if review_info is not None:
            # Optional postflight baseline. Failure to read it must not block export.
            try:
                from quality_check import duration as media_duration
                joined_info=probe(joined,ffprobe)
                joined_stream=next(x for x in joined_info["streams"] if x.get("codec_type")=="video")
                joined_duration=media_duration(joined_stream,joined_info)
            except Exception:
                joined_duration=None
        final = joined
        if sound:
            progress("Đang ghép âm thanh mới…")
            final = work / "final.mp4"
            # MP4 has a known, normalized video duration. Do not feed an infinite
            # apad stream into a shortest-mux operation: FFmpeg versions can differ
            # in how they stop stream copy when the other input never ends.
            joined_data=probe(joined,ffprobe)
            joined_video=next(x for x in joined_data["streams"] if x.get("codec_type")=="video")
            from quality_check import duration as media_duration
            seconds=media_duration(joined_video,joined_data)
            if seconds is None or not math.isfinite(seconds) or seconds<=0:
                raise RuntimeError("Không xác định được thời lượng video đã ghép để thay âm thanh.")
            length=f"{seconds:.6f}"
            run_ffmpeg(ffmpeg, ["-i", joined, "-i", sound, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-af", f"apad=whole_dur={length},atrim=duration={length}", "-t", length, "-movflags", "+faststart", final], cancelled)
        intervals=[]
        if dialogue:
            final,caption_data,intervals=build_dialogue(clips,dialogue,work,joined,transition_ms,ffmpeg,ffprobe,cancelled,progress)
        if asr:
            progress("Đang nhận dạng tiếng Việt bằng Whisper trên máy…")
            caption_data=recognize_captions(final,asr,work,ffmpeg,ffprobe,cancelled)
        if (sound or dialogue) and voice_volume != 100:
            progress("Đang chỉnh âm lượng lời thoại…")
            adjusted=work/"voice-volume.mp4"
            run_ffmpeg(ffmpeg,["-i",final,"-map","0:v:0","-map","0:a:0","-c:v","copy","-af",
                f"volume={voice_volume/100:.2f}","-c:a","aac","-b:a","160k","-movflags","+faststart",adjusted],cancelled)
            final=adjusted
        if mix_ambience:
            progress("Đang trộn tiếng môi trường gốc với lời thoại…")
            final=mix_original_ambience(final,joined,ambient_volume,work,ffmpeg,ffprobe,cancelled)
        if background:
            progress("Đang ghép nhạc nền theo mốc lời thoại…")
            final=mix_background(final,background,music_volume,work,ffmpeg,ffprobe,cancelled,intervals if voice_volume else ())
        if caption_data:
            caption_text,caption_end=caption_data
            video_info=probe(final,ffprobe)
            video=next(s for s in video_info["streams"] if s.get("codec_type")=="video")
            duration=float(video.get("duration") or video_info["format"]["duration"])
            if caption_end>duration+0.15:
                raise ValueError("Phụ đề dài hơn video. Hãy chỉnh mốc thời gian SRT trước khi xuất.")
            style,columns=compact_caption_style(width,height)
            (work/"captions.srt").write_text(compact_caption_text(caption_text,columns),encoding="utf-8")
            rendered=work/"captioned.mp4"
            progress("Đang chèn phụ đề SRT…")
            # Controlled relative filename avoids FFmpeg filter escaping and Windows drive-letter issues.
            filter_=f"subtitles=captions.srt:force_style='{style}'"
            run_ffmpeg(ffmpeg,["-i",final,"-map","0:v:0","-map","0:a:0?","-vf",filter_,"-c:v","libx264","-preset",preset,"-crf",crf,"-c:a","copy","-movflags","+faststart",rendered],cancelled,cwd=work)
            final=rendered
        if cancelled.is_set():
            raise RuntimeError("Đã dừng.")
        info = probe(final, ffprobe)
        if not any(s.get("codec_name") == "h264" and s.get("width") == width and s.get("height") == height for s in info["streams"]):
            raise RuntimeError("Video xuất không đúng định dạng hoặc kích thước.")
        if source_check is not None:
            progress("Đối chiếu SHA-256 nguồn trước khi công bố video…")
            source_check()
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        publish_exclusive(final, dest)
        if review_info is not None:review_info["joinedDuration"]=joined_duration
    progress("Hoàn thành: " + str(dest))
    return dest


# Shared, high-contrast palette. Text and status labels never rely on colour alone.
UI_COLORS = {
    # Cinematic charcoal and warm gold, aligned with the approved design concept.
    "bg": "#15141B", "panel": "#22212C", "field": "#111016", "text": "#F4F1F8",
    "muted": "#C3BFD0", "border": "#79758A", "primary": "#F2BA61",
    "primary_hover": "#FFD58A", "primary_text": "#201509",
    "secondary": "#302D3B", "secondary_hover": "#413C50",
    "selection": "#5D4526", "success": "#86EFAC", "warning": "#FDE68A",
    "error": "#FCA5A5", "stop_text": "#2B0D12", "disabled": "#302E3A",
    "disabled_text": "#BFBACB",
}


def contrast_ratio(first: str, second: str) -> float:
    def luminance(color):
        channels = [int(color[i:i+2], 16)/255 for i in (1, 3, 5)]
        channels = [x/12.92 if x <= 0.04045 else ((x+0.055)/1.055)**2.4 for x in channels]
        return sum(a*b for a,b in zip(channels, (0.2126, 0.7152, 0.0722)))
    a,b=sorted((luminance(first), luminance(second)))
    return (b+0.05)/(a+0.05)


def configure_dark_theme(root, ttk):
    c=UI_COLORS
    root.configure(background=c["bg"])
    root.option_add("*Font", ("Segoe UI", 11))
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 11), background=c["bg"], foreground=c["text"])
    style.configure("TFrame", background=c["bg"])
    style.configure("Panel.TFrame", background=c["panel"])
    style.configure("TLabel", background=c["bg"], foreground=c["text"])
    style.configure("Muted.TLabel", foreground=c["muted"])
    style.configure("Heading.TLabel", font=("Segoe UI", 18, "bold"))
    style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"))
    style.configure("TButton", background=c["secondary"], foreground=c["text"], bordercolor=c["border"],
                    lightcolor=c["secondary"], darkcolor=c["secondary"], padding=(8, 4), relief="flat")
    style.map("TButton", background=[("disabled",c["disabled"]),("active",c["secondary_hover"])],
              foreground=[("disabled",c["disabled_text"])], bordercolor=[("focus",c["primary"])])
    style.configure("Primary.TButton", background=c["primary"], foreground=c["primary_text"],
                    lightcolor=c["primary"], darkcolor=c["primary"], bordercolor=c["primary"], font=("Segoe UI",12,"bold"), padding=(12,7))
    style.map("Primary.TButton", background=[("disabled",c["disabled"]),("active",c["primary_hover"])],
              foreground=[("disabled",c["disabled_text"]),("!disabled",c["primary_text"])],
              bordercolor=[("focus",c["text"])])
    style.configure("Stop.TButton", background=c["error"], foreground=c["stop_text"],
                    lightcolor=c["error"], darkcolor=c["error"], bordercolor=c["error"])
    style.map("Stop.TButton", background=[("disabled",c["disabled"]),("active","#FECACA")],
              foreground=[("disabled",c["disabled_text"]),("!disabled",c["stop_text"])],
              bordercolor=[("focus",c["text"])])
    style.configure("TCheckbutton", background=c["bg"], foreground=c["text"], indicatorcolor=c["field"],
                    bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"], padding=2)
    style.map("TCheckbutton", background=[("active",c["panel"])],
              foreground=[("disabled",c["disabled_text"])],
              indicatorcolor=[("selected",c["selection"]),("!selected",c["field"])])
    style.configure("TMenubutton",background=c["secondary"],foreground=c["text"],
                    arrowcolor=c["text"],bordercolor=c["border"],padding=(8,4))
    style.map("TMenubutton",background=[("disabled",c["disabled"]),("active",c["secondary_hover"])],
              foreground=[("disabled",c["disabled_text"])],bordercolor=[("focus",c["primary"])])
    style.configure("TEntry",fieldbackground=c["field"],foreground=c["text"],insertcolor=c["text"],
                    bordercolor=c["border"],selectbackground=c["selection"],selectforeground=c["text"],padding=(5,3))
    style.map("TEntry",fieldbackground=[("disabled",c["disabled"]),("readonly",c["field"])],
              foreground=[("disabled",c["disabled_text"])],bordercolor=[("focus",c["primary"])])
    style.configure("TCombobox", fieldbackground=c["field"], background=c["secondary"],
                    foreground=c["text"], arrowcolor=c["text"], bordercolor=c["border"], padding=(5,3))
    style.map("TCombobox", fieldbackground=[("readonly",c["field"]),("disabled",c["disabled"])],
              foreground=[("readonly",c["text"]),("disabled",c["disabled_text"])],
              selectbackground=[("readonly",c["selection"])], selectforeground=[("readonly",c["text"])])
    root.option_add("*TCombobox*Listbox.background",c["field"])
    root.option_add("*TCombobox*Listbox.foreground",c["text"])
    root.option_add("*TCombobox*Listbox.selectBackground",c["selection"])
    root.option_add("*TCombobox*Listbox.selectForeground",c["text"])
    # ttk's default Treeview field is white under clam on Windows. Set both
    # row and empty-field backgrounds so light text is readable in dark mode.
    style.configure("Treeview", background=c["field"], fieldbackground=c["field"],
                    foreground=c["text"], bordercolor=c["border"], lightcolor=c["field"],
                    darkcolor=c["field"], rowheight=26)
    style.map("Treeview", background=[("selected",c["selection"]),("!selected",c["field"])],
              foreground=[("selected",c["text"]),("!selected",c["text"])])
    style.configure("Treeview.Heading", background=c["panel"], foreground=c["text"],
                    bordercolor=c["border"], lightcolor=c["panel"], darkcolor=c["panel"])
    style.map("Treeview.Heading", background=[("active",c["secondary_hover"]),("!active",c["panel"])],
              foreground=[("active",c["text"]),("!active",c["text"])])
    style.configure("TScrollbar", background=c["secondary"], troughcolor=c["field"], bordercolor=c["border"],
                    arrowcolor=c["text"], lightcolor=c["secondary"], darkcolor=c["secondary"])
    style.configure("Status.TLabel", background=c["panel"], foreground=c["text"], padding=7, anchor="w")
    for key in ("success","warning","error"):
        style.configure(key.capitalize()+".Status.TLabel", background=c["panel"], foreground=c[key], padding=7, anchor="w")
    return style


@dataclass(frozen=True)
class EditProject:
    clips: tuple[Path, ...]
    ratio: str = "9:16"
    mute: bool = True
    reverse: bool = False
    transition_ms: int = 0
    audio: Path | None = None
    subtitles: Path | None = None
    music: Path | None = None
    music_volume: int = 25
    asr_model: Path | None = None
    dialogue: dict | None = None
    ambient_volume: int = 0
    voice_volume: int = 100
    manual_order: bool = False



def plan_timeline_settings(command,source):
    """Return a new draft and review data, addressing visible positions, not shot IDs."""
    from dataclasses import replace
    from assembly_workflow import parse_timeline_settings_command
    updates=parse_timeline_settings_command(command,len(source.clips),
        has_voice=bool(source.audio or source.dialogue),has_music=bool(source.music))
    changes={k:v for k,v in updates.items() if k not in ("order","order_steps")}
    old_order=()
    if "order" in updates:
        old_order=tuple(ordered_inputs(source.clips,source.reverse,preserve_order=source.manual_order))
        proposed=tuple(old_order[i] for i in updates["order"])
        changes.update(clips=proposed,manual_order=True,reverse=False)
    return replace(source,**changes),updates,old_order


TIMELINE_EDIT_FIELDS=("clips","reverse","manual_order","transition_ms","ambient_volume","voice_volume","music_volume")


@dataclass(frozen=True)
class TimelineUndoReceipt:
    before: EditProject
    after: EditProject


def timeline_undo_receipt(before,after):
    """Record only a non-destructive edit, never a project/asset replacement."""
    from dataclasses import replace
    if before==after:return None
    if (not isinstance(before,EditProject) or not isinstance(after,EditProject)
            or len(before.clips)!=len(after.clips) or len(set(before.clips))!=len(before.clips) or set(before.clips)!=set(after.clips)
            or replace(before,**{key:getattr(after,key) for key in TIMELINE_EDIT_FIELDS})!=after):
        raise ValueError("Không thể ghi hoàn tác vì nguồn hoặc thiết lập ngoài Timeline đã thay đổi.")
    def copied(p):return replace(p,dialogue=None if p.dialogue is None else dict(p.dialogue))
    return TimelineUndoReceipt(copied(before),copied(after))


def prepare_timeline_undo(receipt,current):
    """Never overwrite edits made after the last accepted Timeline command."""
    if not isinstance(receipt,TimelineUndoReceipt):raise ValueError("Chưa có lệnh Timeline để hoàn tác trong phiên này.")
    if current!=receipt.after:raise ValueError("Dự án đã thay đổi sau lệnh Timeline; không tự hoàn tác.")
    if not timeline_undo_receipt(receipt.before,receipt.after):raise ValueError("Không có thay đổi để hoàn tác.")
    before=receipt.before
    order_changed=any(getattr(before,key)!=getattr(current,key) for key in ("clips","reverse","manual_order"))
    if order_changed:
        ordered_inputs(current.clips,current.reverse,preserve_order=current.manual_order)
        ordered_inputs(before.clips,before.reverse,preserve_order=before.manual_order)
    return before


def project_has_unsaved_changes(current, baseline):
    """Compare in-memory edit settings, without opening files or touching disk."""
    return bool(current.clips) and current!=baseline


def allow_project_replacement(current, baseline, ask, save):
    """Yes saves a new copy, No discards, Cancel keeps the current project."""
    if not project_has_unsaved_changes(current,baseline):return True
    decision=ask()
    if decision is None:return False
    if decision is False:return True
    return bool(save())


def project_path(value, folder=None):
    """Only native local path syntax, no URI, UNC, device paths or relative traversal."""
    raw=os.fspath(value)
    if not isinstance(raw,str) or not raw or len(raw)>4096 or any(ord(c)<32 for c in raw):
        raise ValueError("Đường dẫn dự án không hợp lệ.")
    portable=raw.replace(chr(92),"/")
    if portable.startswith("//") or "://" in portable or ":" in portable[2:] or (":" in portable and (os.name!="nt" or not re.match(r"^[A-Za-z]:/",portable))):
        raise ValueError("Dự án chỉ hỗ trợ đường dẫn tệp cục bộ, không nhận URL/UNC.")
    path=Path(raw)
    if folder is not None and not path.is_absolute():
        if path.anchor or ".." in path.parts or chr(92) in raw:
            raise ValueError("Đường dẫn tương đối trong dự án không hợp lệ.")
        resolved=(folder/path).resolve(strict=True)
        if not resolved.is_relative_to(folder):
            raise ValueError("Đường dẫn tương đối vượt khỏi thư mục dự án.")
    else:
        if not path.is_absolute():
            raise ValueError("Cần đường dẫn tuyệt đối của tệp nguồn.")
        resolved=path.resolve(strict=True)
    if str(resolved).replace(chr(92),"/").startswith("//"):
        raise ValueError("Không nhận đường dẫn mạng trong dự án.")
    return resolved


def recent_projects_path():
    return voice_library_path().with_name("recent-projects.json")


def recent_project_reference(value):
    """Validate history syntax without touching or opening the referenced file."""
    raw=os.fspath(value)
    if not isinstance(raw,str) or not raw or len(raw)>4096 or any(ord(c)<32 for c in raw):
        raise ValueError("Đường dẫn lịch sử không hợp lệ.")
    portable=raw.replace(chr(92),"/")
    if portable.startswith("//") or "://" in portable or ":" in portable[2:] or (":" in portable and (os.name!="nt" or not re.match(r"^[A-Za-z]:/",portable))):
        raise ValueError("Lịch sử chỉ nhận dự án cục bộ.")
    path=Path(raw)
    if not path.is_absolute() or ".." in path.parts or not path.name.lower().endswith(".cstudio.json"):
        raise ValueError("Đường dẫn lịch sử dự án không hợp lệ.")
    return path


def strict_project_json(raw):
    """Reject duplicate fields and excessive nesting rather than silently accepting ambiguity."""
    def unique_fields(pairs):
        data={}
        for key,value in pairs:
            if key in data:raise ValueError(f"Tệp JSON chứa trường trùng: {key}")
            data[key]=value
        return data
    try:return json.loads(raw,object_pairs_hook=unique_fields)
    except RecursionError as error:
        raise ValueError("Tệp JSON lồng quá sâu; không thể mở an toàn.") from error


def load_recent_projects(path):
    path=Path(path)
    if not path.exists():return []
    if not path.is_file() or path.stat().st_size>100_000:raise ValueError("Tệp lịch sử không hợp lệ.")
    try:
        data=strict_project_json(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data,dict) or set(data)!={"version","projects"} or type(data["version"]) is not int or data["version"]!=1 or not isinstance(data["projects"],list) or len(data["projects"])>15:
            raise ValueError("Định dạng lịch sử dự án không hợp lệ.")
        entries=[recent_project_reference(x) for x in data["projects"]]
        if len(set(entries))!=len(entries):raise ValueError("Lịch sử chứa mục trùng.")
        return entries
    except (TypeError,KeyError,UnicodeError,json.JSONDecodeError) as error:
        raise ValueError("Lịch sử dự án bị lỗi; không ghi đè.") from error


def write_recent_projects(path,entries):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".recent-",suffix=".tmp",delete=False) as handle:
            temp=Path(handle.name);json.dump({"version":1,"projects":[str(x) for x in entries]},handle,ensure_ascii=False,indent=2)
            handle.flush();os.fsync(handle.fileno())
        os.replace(temp,path)
    finally:
        if temp:temp.unlink(missing_ok=True)


def remember_recent_project(history,project):
    # Only called after a successful explicit open/save.
    project=recent_project_reference(project_path(Path(project).absolute()))
    entries=load_recent_projects(history)
    entries=[project,*[x for x in entries if x!=project]][:15]
    write_recent_projects(history,entries)
    return entries


def forget_recent_project(history,project):
    project=recent_project_reference(project)
    entries=load_recent_projects(history)
    if project not in entries:raise ValueError("Dự án không có trong lịch sử.")
    entries=[x for x in entries if x!=project]
    write_recent_projects(history,entries)
    return entries


def record_recent_project(project):
    """History failure must never turn a successful project save/open into failure."""
    try:remember_recent_project(recent_projects_path(),project);return ""
    except (OSError,ValueError,TypeError) as error:return "\nKhông cập nhật lịch sử: "+str(error)


def checked_project(project):
    if (not isinstance(project,EditProject) or project.ratio not in tuple(RATIOS)
        or type(project.mute) is not bool or type(project.reverse) is not bool or type(project.manual_order) is not bool
        or type(project.transition_ms) is not int or project.transition_ms not in TRANSITIONS.values()
        or type(project.music_volume) is not int or project.music_volume not in VOLUME_LEVELS
        or type(project.ambient_volume) is not int or project.ambient_volume not in VOLUME_LEVELS
        or type(project.voice_volume) is not int or project.voice_volume not in VOLUME_LEVELS):
        raise ValueError("Thiết lập dự án không hợp lệ.")
    clips=tuple(ordered_inputs([project_path(p) for p in project.clips],preserve_order=project.manual_order))
    def asset(value,extensions):
        if value is None:return None
        p=project_path(value)
        if not p.is_file() or p.suffix.lower() not in extensions or not p.stat().st_size:
            raise ValueError(f"Tệp dự án không hợp lệ: {p.name}")
        return p
    audio=asset(project.audio,AUDIO_EXTENSIONS)
    music=asset(project.music,AUDIO_EXTENSIONS)
    subtitles=asset(project.subtitles,{".srt"})
    if subtitles:read_subtitles(subtitles)
    asr=checked_asr_model(project_path(project.asr_model)) if project.asr_model is not None else None
    dialogue={}
    for key,(voice,line) in (project.dialogue or {}).items():
        p=project_path(key)
        if p in dialogue:raise ValueError("Trùng lời thoại của clip.")
        voice=LocalVoice(project_path(voice.model),voice.speaker) if isinstance(voice,LocalVoice) else asset(voice,AUDIO_EXTENSIONS)
        dialogue[p]=(voice,line)
    dialogue=validate_dialogue(clips,dialogue)
    # Drafts may temporarily contain incompatible render options. Check those at export,
    # not during save; the user can still preserve and fix unfinished work.
    return EditProject(clips,project.ratio,project.mute,project.reverse,project.transition_ms,audio,subtitles,music,project.music_volume,asr,dialogue,project.ambient_volume,project.voice_volume,project.manual_order)


def encode_project(project,folder):
    p=checked_project(project)
    def ref(path):
        if path is None:return None
        return path.relative_to(folder).as_posix() if path.is_relative_to(folder) else str(path)
    lines=[]
    for clip,(voice,line) in p.dialogue.items():
        source={"kind":"piper","path":ref(voice.model),"speaker":voice.speaker} if isinstance(voice,LocalVoice) else {"kind":"audio","path":ref(voice)}
        lines.append({"clip":ref(clip),"voice":source,"text":line.encode() if isinstance(line,SceneDialogue) else line})
    return {"schemaVersion":3 if any(isinstance(line,SceneDialogue) for _,line in p.dialogue.values()) else (2 if p.manual_order else 1),"kind":"creative-studio-edit","clips":[ref(x) for x in p.clips],"ratio":p.ratio,
        "mute":p.mute,"reverse":p.reverse,"transitionMs":p.transition_ms,"audio":ref(p.audio),"subtitles":ref(p.subtitles),
        "music":ref(p.music),"musicVolume":p.music_volume,"asrModel":ref(p.asr_model),"dialogue":lines,
        **({"ambientVolume":p.ambient_volume} if p.ambient_volume else {}),
        **({"voiceVolume":p.voice_volume} if p.voice_volume!=100 else {}),
        **({"manualOrder":True} if p.manual_order else {})}


def save_edit_project(path,project,*,before_publish=None,with_digest=False):
    path=Path(path).expanduser().absolute()
    folder=path.parent.resolve(strict=True)
    dest=folder/path.name
    if not folder.is_dir() or not path.name.lower().endswith(".cstudio.json"):
        raise ValueError("Tên dự án cần kết thúc bằng .cstudio.json.")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Chọn tên dự án mới; không ghi đè.")
    data=encode_project(project,folder)
    payload=(json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    if len(payload)>1_000_000:raise ValueError("Dự án vượt 1 MB.")
    with tempfile.TemporaryDirectory(prefix=".creative-project-",dir=folder) as temp:
        staged=Path(temp)/"project.json"
        staged.write_bytes(payload)
        if before_publish is not None:before_publish()
        publish_exclusive(staged,dest)
    if with_digest:
        import hashlib
        return dest,hashlib.sha256(payload).hexdigest()
    return dest


class MissingProjectMedia(FileNotFoundError):
    """Project exists but a referenced source no longer exists."""


MAX_RECOVERY_FOLDERS=8


def load_edit_project(path,*,recovery_folder=None,recovery_folders=None,recovered=None):
    path=project_path(Path(path).expanduser().absolute())
    if not path.is_file() or not path.name.lower().endswith(".cstudio.json"):
        raise ValueError("Chọn tệp dự án .cstudio.json.")
    with path.open("rb") as f:raw=f.read(1_000_001)
    if len(raw)>1_000_000:raise ValueError("Dự án vượt 1 MB.")
    data=strict_project_json(raw.decode("utf-8-sig"))
    fields={"schemaVersion","kind","clips","ratio","mute","reverse","transitionMs","audio","subtitles","music","musicVolume","asrModel","dialogue"}
    if (not isinstance(data,dict) or not fields <= set(data) <= fields|{"ambientVolume","voiceVolume","manualOrder"} or type(data["schemaVersion"]) is not int
        or data["schemaVersion"] not in (1,2,3)
        or (data["schemaVersion"]==1 and "manualOrder" in data)
        or (data["schemaVersion"]==2 and data.get("manualOrder") is not True)
        or (data["schemaVersion"]==3 and "manualOrder" in data and data["manualOrder"] is not True) or data["kind"]!="creative-studio-edit"
        or not isinstance(data["clips"],list) or not 1<=len(data["clips"])<=30
        or not isinstance(data["dialogue"],list) or len(data["dialogue"])>30):
        raise ValueError("Định dạng dự án Creative Studio Lite v1/v2/v3 không hợp lệ.")
    if recovery_folder is not None and recovery_folders is not None:
        raise ValueError("Chỉ dùng một cách chọn thư mục phục hồi.")
    if recovery_folders is None:recovery_folders=() if recovery_folder is None else (recovery_folder,)
    if not isinstance(recovery_folders,(list,tuple)) or len(recovery_folders)>MAX_RECOVERY_FOLDERS:
        raise ValueError(f"Chọn tối đa {MAX_RECOVERY_FOLDERS} thư mục nguồn.")
    folders=[]
    for choice in recovery_folders:
        folder=project_path(Path(choice).expanduser().absolute())
        if not folder.is_dir():raise ValueError("Chọn thư mục nguồn mới.")
        if folder not in folders:folders.append(folder)
    found={};resolved_refs={};claimed={}
    def ref(value,optional=False):
        if optional and value is None:return None
        if not isinstance(value,str):raise ValueError("Tham chiếu tệp dự án không hợp lệ.")
        if value in resolved_refs:return resolved_refs[value]
        try:resolved=project_path(value,path.parent)
        except FileNotFoundError as error:
            name=Path(value).name
            if not folders:raise MissingProjectMedia(f"Không tìm thấy nguồn: {name}") from error
            candidates=[]
            for folder in folders:
                try:candidate=project_path(name,folder)
                except FileNotFoundError:continue
                if candidate not in candidates:candidates.append(candidate)
            if not candidates:
                raise MissingProjectMedia(f"Không tìm thấy {name} trong {len(folders)} thư mục mới.") from error
            if len(candidates)>1:
                raise ValueError(f"Có nhiều tệp cùng tên {name} trong các thư mục đã chọn; không tự đoán nguồn. Hãy mở lại và chọn thư mục không trùng tên.")
            resolved=candidates[0]
            found[value]=resolved
        # Do not silently map different references to a single replacement.
        previous=claimed.get(resolved)
        if previous is not None and previous!=value and (previous in found or value in found):
            raise ValueError(f"Nhiều tham chiếu trùng tệp {resolved.name}; không tự phục hồi.")
        claimed[resolved]=value;resolved_refs[value]=resolved
        return resolved
    clips=tuple(ref(x) for x in data["clips"])
    dialogue={}
    for row in data["dialogue"]:
        if not isinstance(row,dict) or set(row)!={"clip","voice","text"} or not isinstance(row["voice"],dict):
            raise ValueError("Dữ liệu lời thoại không hợp lệ.")
        clip=ref(row["clip"]);voice=row["voice"]
        if clip in dialogue:raise ValueError("Trùng lời thoại của clip.")
        if voice.get("kind")=="piper" and set(voice)=={"kind","path","speaker"}:
            source=LocalVoice(ref(voice["path"]),voice["speaker"])
        elif voice.get("kind")=="audio" and set(voice)=={"kind","path"}:
            source=ref(voice["path"])
        else:raise ValueError("Loại giọng không hợp lệ.")
        line=row["text"]
        if isinstance(line,dict):
            if data["schemaVersion"]!=3:raise ValueError("Phụ đề nhiều vai cần dự án phiên bản 3.")
            line=SceneDialogue.decode(line)
        dialogue[clip]=(source,line)
    project=checked_project(EditProject(clips,data["ratio"],data["mute"],data["reverse"],data["transitionMs"],
        ref(data["audio"],True),ref(data["subtitles"],True),ref(data["music"],True),data["musicVolume"],ref(data["asrModel"],True),dialogue,data.get("ambientVolume",0),data.get("voiceVolume",100),data.get("manualOrder",False)))
    if recovered is not None:recovered.update(found)
    return project


class ProjectVerificationError(RuntimeError):
    """The requested technical quality gate could not be completed successfully."""


def render_edit_project(path,output,progress=print,cancelled=None,*,verify=False,on_report=None,on_export=None,on_written=None,verify_reviewed_source=None,on_prepared=None,on_prepared_sources=None):
    """Render saved settings, with optional technical and reviewed-source gates."""
    if verify_reviewed_source is not None and not verify:
        raise ValueError("Xác minh bộ cảnh cần bật kiểm tra trước/sau xuất.")
    project=load_edit_project(path)
    cancelled=cancelled or threading.Event()
    review_info={} if verify else None
    def report_result(stage,report):
        if on_report is None:progress(report.text())
        else:on_report(stage,report)
    if verify:
        progress("Kiểm tra kỹ thuật trước khi dựng")
        report,guard=audit_guarded_command(project,cancelled)
        report_result("before",report)
        if report.counts()["error"]:
            raise ProjectVerificationError("Kiểm tra trước khi dựng có lỗi; chưa xuất MP4.")
        if guard is None:raise ProjectVerificationError("Chưa có dấu kiểm tra nguồn; chưa xuất MP4.")
        if verify_reviewed_source is not None:verify_reviewed_source(project)
        verify_command_inputs(project,guard,cancelled)
        if on_prepared is not None:on_prepared()
        if on_prepared_sources is not None:on_prepared_sources(project,guard)
    def check_source():
        verify_command_inputs(project,guard,cancelled)
        if verify_reviewed_source is not None:verify_reviewed_source(project)
    movie=assemble(project.clips,output,project.ratio,project.mute,project.audio,project.reverse,
        progress=progress,cancelled=cancelled,subtitles=project.subtitles,transition_ms=project.transition_ms,
        dialogue=project.dialogue,music=project.music,music_volume=project.music_volume,asr_model=project.asr_model,ambient_volume=project.ambient_volume,voice_volume=project.voice_volume,preserve_order=project.manual_order,review_info=review_info,
        source_check=check_source if verify else None)
    if on_written is not None:on_written(movie)
    if verify:
        progress("Kiểm tra kỹ thuật sau khi xuất")
        from production_memory import snapshot
        settings=snapshot(project.ratio,project.transition_ms,project.mute,project.audio,
            project.dialogue,project.music,project.ambient_volume,project.voice_volume,project.music_volume)
        try:
            report=command_output_review(movie,settings,review_info,cancelled)
            report_result("after",report)
            if not report.counts()["error"]:check_source()
        except Exception as error:
            raise ProjectVerificationError(f"MP4 đã lưu tại {movie}; kiểm tra sau xuất chưa hoàn tất: {error}") from error
        if report.counts()["error"]:
            raise ProjectVerificationError(f"MP4 đã lưu tại {movie}; kiểm tra sau xuất có lỗi.")
        if on_export is not None and not cancelled.is_set():
            try:
                from production_memory import make_movie_receipt
                on_export(make_movie_receipt(movie,settings))
            except Exception as error:
                progress("MP4 đã xuất; không tạo được mục đánh giá kinh nghiệm: "+str(error))

    return movie


def default_piper_manifest(clips):
    """Only detect the explicitly documented local filename in a shared folder."""
    paths=ordered_inputs(clips,preserve_order=True)
    parents={clip.parent for clip in paths}
    if len(parents)!=1:return None
    candidate=next(iter(parents))/"loi-thoai.txt"
    if candidate.is_symlink() or not candidate.is_file():return None
    return project_path(candidate)


def match_piper_manifest(clips,script,existing,profiles):
    """Match planner-format dialogue by explicit shot number, never list position."""
    from comfy_bridge import read_movie_dialogue_text
    by_scene={}
    for clip in clips:
        match=re.match(r"shot[-_](\d{1,4})(?=[_.-]|$)",clip.stem,re.IGNORECASE)
        number=int(match[1]) if match else 0
        if not 1<=number<=30 or number in by_scene:
            raise ValueError(f"Tên clip cần số cảnh shot-1 đến shot-30 không trùng: {clip.name}")
        by_scene[number]=clip
    _,rows=read_movie_dialogue_text(script,max(by_scene),profiles)
    if set(rows)-set(by_scene):raise ValueError("Danh sách có số cảnh không thuộc các clip đã chọn.")
    added={}
    for number,clip in by_scene.items():
        if clip in existing:continue
        if number not in rows:raise ValueError(f"Thiếu lời thoại cảnh {number}. Không dựng thiếu lời thoại.")
        voice,words=rows[number]
        if not isinstance(voice,LocalVoice):raise ValueError(f"Cảnh {number}: giọng cần là Piper cục bộ.")
        added[clip]=(LocalVoice(project_path(voice.model),voice.speaker),words)
    return validate_dialogue(clips,added)


def resolve_command_dialogue(plan,clips,existing=None,folder=None,*,voice_profiles=None,script=None):
    """Resolve complete local dialogue before confirmation, without running synthesis."""
    if script is not None and not plan.piper_manifest:raise ValueError("Chỉ dùng danh sách TXT với lệnh Piper từ danh sách cảnh.")
    if plan.piper_manifest and folder is not None:raise ValueError("Chọn một danh sách TXT, không chọn thư mục lời thoại.")
    if voice_profiles is not None and not plan.piper_script:raise ValueError("Chỉ dùng thư viện giọng với lệnh Piper theo kịch bản.")
    if not plan.auto_dialogue:
        if folder is not None:raise ValueError("Chỉ dùng thư mục lời thoại với lệnh nhập lời thoại tự động.")
        return dict(existing or {})
    clips=ordered_inputs(clips,preserve_order=True)
    existing=validate_dialogue(clips,existing or {})
    if len(existing)==len(clips):return existing
    if plan.piper_manifest:
        if script is None and not plan.choose_dialogue_script:script=default_piper_manifest(clips)
        if script is None:raise ValueError("Chọn danh sách cảnh TXT hoặc dùng --dialogue-script; có thể đặt loi-thoai.txt cùng thư mục clip.")
        profiles=load_voice_library(voice_library_path()) if voice_profiles is None else voice_profiles
        return {**existing,**match_piper_manifest(clips,script,existing,profiles)}
    if folder is None:
        if plan.choose_dialogue_folder:raise ValueError("Chọn thư mục lời thoại hoặc dùng --dialogue-folder.")
        parents={clip.parent for clip in clips}
        if len(parents)!=1:raise ValueError("Clip nằm ở nhiều thư mục; cần chọn thư mục lời thoại riêng.")
        folder=next(iter(parents))
    if plan.piper_script:
        profiles=load_voice_library(voice_library_path()) if voice_profiles is None else voice_profiles
        added,missing=match_piper_script_folder(clips,folder,existing,profiles)
        if missing:raise ValueError("Thiếu kịch bản TXT cho: "+", ".join(p.name for p in missing)+". Không dựng thiếu lời thoại.")
    else:
        added,missing=match_dialogue_folder(clips,folder,existing)
        if missing:raise ValueError("Thiếu bản thu hoặc TXT cho: "+", ".join(p.name for p in missing)+". Không dựng thiếu lời thoại.")
    return {**existing,**added}


def command_output_review(movie,settings,review_info,cancelled=None):
    """Return a technical report; a review failure never removes a completed export."""
    from postflight import audit_export,signature
    return audit_export(Path(movie).resolve(),settings=settings,joined_duration=review_info.get("joinedDuration"),
        expected_signature=signature(movie),engine=sys.modules[__name__],cancelled=cancelled)


def resolve_command_media(plan,clips,*,audio=None,subtitles=None,music=None):
    """Choose local roles explicitly requested by command; selected files have priority."""
    paths=ordered_inputs(clips,preserve_order=True)
    parents={clip.parent for clip in paths}
    def resolve(enabled,find,selected,stem,extensions):
        if not enabled:return None
        if selected:return selected
        if not find:raise ValueError(f"Chưa chọn tệp {stem}.")
        if len(parents)!=1:raise ValueError(f"Cần chọn tệp {stem} vì clip nằm ở nhiều thư mục.")
        folder=next(iter(parents))
        candidates=[]
        for i,path in enumerate(folder.iterdir(),1):
            if i>5000:raise ValueError("Thư mục có quá nhiều mục; hãy chọn tệp âm thanh/phụ đề.")
            if path.stem.casefold()!=stem or path.suffix.casefold() not in extensions:continue
            if path.is_symlink() or not path.is_file():raise ValueError(f"Tệp tự tìm không phải tệp cục bộ hợp lệ: {path.name}")
            candidates.append(path)
        if not candidates:raise ValueError(f"Không tìm thấy {stem} trong thư mục clip.")
        if len(candidates)!=1:raise ValueError(f"Nhiều tệp {stem}; hãy chọn đúng một tệp.")
        return project_path(candidates[0])
    return {"audio":resolve(plan.use_audio,plan.find_audio,audio,"am-thanh-moi",AUDIO_EXTENSIONS),
            "subtitles":resolve(plan.use_subtitles,plan.find_subtitles,subtitles,"phu-de",{".srt"}),
            "music":resolve(plan.use_music,plan.find_music,music,"nhac-nen",AUDIO_EXTENSIONS)}


def command_export_folder(clips):
    """Fixed local output subfolder; never include rendered movies in source scans."""
    parents={clip.parent for clip in ordered_inputs(clips,preserve_order=True)}
    if len(parents)!=1:raise ValueError("Lưu phim tự động cần clip cùng thư mục; hãy chọn nơi xuất thủ công.")
    parent=project_path(next(iter(parents)))
    folder=parent/"exports"
    if os.path.lexists(folder) and (folder.is_symlink() or not folder.is_dir() or folder.resolve()!=folder):
        raise ValueError("Thư mục exports không phải thư mục cục bộ hợp lệ.")
    return folder


def paired_command_project(output):
    return Path(output).with_suffix(".cstudio.json")


def resolve_command_output(plan,clips,explicit=None):
    """Plan a free filename without writing files or creating directories."""
    if explicit:return explicit
    if not plan.auto_output:return None
    folder=command_export_folder(clips)
    for index in range(1,10000):
        name="Creative-Studio.mp4" if index==1 else f"Creative-Studio-{index:03d}.mp4"
        dest=folder/name
        if not os.path.lexists(dest) and (not plan.save_plan or not os.path.lexists(paired_command_project(dest))):return dest
    raise ValueError("Đã hết tên tệp xuất tự động; hãy chọn tên thủ công.")


def prepare_command_output(clips,dest,*,save_plan=False):
    """Create the confirmed output directory only; do not silently change the filename."""
    folder=command_export_folder(clips)
    dest=Path(dest)
    if dest.parent!=folder or not re.fullmatch(r"Creative-Studio(?:-\d{3,4})?\.mp4",dest.name):
        raise ValueError("Đường dẫn xuất tự động không khớp kế hoạch.")
    folder.mkdir(exist_ok=True)
    if command_export_folder(clips)!=folder or os.path.lexists(dest) or (save_plan and os.path.lexists(paired_command_project(dest))):
        raise FileExistsError("Nơi xuất đã thay đổi hoặc tên tệp đã tồn tại; hãy tạo lại kế hoạch.")
    return dest


def describe_assembly_plan(plan,clips,*,audio=None,subtitles=None,music=None,asr_model=None,dialogue=None):
    """Describe only the settings that the confirmed render will actually use."""
    clips=list(clips);dialogue=dialogue or {}
    if len(clips)!=plan.count:raise ValueError("Số clip không khớp kế hoạch.")
    if plan.auto_dialogue and len(dialogue)!=len(clips):raise ValueError("Lời thoại tự động cần đủ các cảnh.")
    for enabled,path,label in ((plan.use_audio,audio,"âm thanh mới"),(plan.use_subtitles,subtitles,"SRT"),(plan.use_music,music,"nhạc nền"),(plan.use_asr,asr_model,"Whisper")):
        if enabled and not path:raise ValueError("Chưa chọn "+label+".")
    if dialogue and (plan.use_audio or plan.use_subtitles or plan.use_asr or not plan.mute):
        raise ValueError("Lồng tiếng theo cảnh cần tắt âm thanh gốc và bỏ MP3/SRT chung, phụ đề Whisper.")
    w,h=RATIOS[plan.ratio]
    if plan.preview_only:w,h=w//2,h//2
    mode="Chỉ kiểm tra dự án" if plan.check_only else "Xem thử phim" if plan.preview_only else "Xuất MP4"
    lines=[f"{len(clips)} clip · {plan.ratio} · {w} × {h}",
           "Thứ tự: "+("Hiện tại" if plan.preserve_order else "Theo tên")+(" (đảo ngược)" if plan.reverse else "")]
    if dialogue:
        lines.append(f"Âm thanh: Lồng tiếng theo {len(dialogue)} cảnh")
        lines.append("Phụ đề: Tạo từ lời thoại theo cảnh")
    else:
        lines.append("Âm thanh: "+(f"Tệp mới — {Path(audio).name}" if plan.use_audio and audio else "Tắt tiếng gốc" if plan.mute else "Giữ tiếng gốc"))
        lines.append("Phụ đề: "+(f"Whisper cục bộ — {Path(asr_model).name}" if plan.use_asr and asr_model else f"SRT — {Path(subtitles).name}" if plan.use_subtitles and subtitles else "Không"))
    if plan.use_audio or dialogue:lines.append(f"Lời thoại: {plan.voice_volume}% · Tiếng nền gốc: {plan.ambient_volume}%")
    lines.append(f"Nhạc nền: {Path(music).name} · {plan.music_volume}%" if plan.use_music and music else "Nhạc nền: Không")
    if plan.transition_ms:
        lines.append(f"Mờ chồng {plan.transition_ms}ms · phim ngắn hơn {(plan.count-1)*plan.transition_ms/1000:g} giây.")
        lines.append("Kiểm tra mốc âm thanh và SRT theo thời lượng mới.")
    else:lines.append("Chuyển cảnh: Không mờ chồng")
    if plan.check_only:lines.append("Chỉ kiểm tra kỹ thuật; không tạo phim hay thư mục xuất.")
    if plan.check_before:lines.append("Cần hoàn tất kiểm tra trước khi dựng; nếu có lỗi thì dừng.")
    if plan.save_plan:lines.append("Lưu kế hoạch cạnh MP4 trước khi dựng; không ghi đè.")
    if plan.preview_only:lines.append("Bản xem thử tạm, không xuất phim chính thức.")
    if plan.audit_after:lines.append("Sau xuất: tự kiểm tra kỹ thuật, lấy mẫu tối đa 6 giây.")
    if plan.piper_manifest:lines.append("Tạo giọng Piper từ một danh sách TXT theo số cảnh và thư viện giọng; giữ các cảnh đã thiết lập. Không tải mô hình hoặc gọi API.")
    elif plan.piper_script:lines.append("Tạo giọng Piper cục bộ từ kịch bản TXT và thư viện giọng; giữ các cảnh đã thiết lập. Không tải mô hình hoặc gọi API.")
    elif plan.auto_dialogue:lines.append("Tự ghép bản thu/TXT theo tên; giữ lời thoại đã lưu. Không nhận dạng nội dung.")
    lines.append("");lines.append("DANH SÁCH CẢNH")
    lines.extend(f"{i:02}. {Path(p).name}" for i,p in enumerate(clips,1))
    if plan.auto_dialogue:
        for clip in clips:
            voice,line=dialogue[clip]
            source=f"{voice.model.name} (mã giọng {voice.speaker})" if isinstance(voice,LocalVoice) else Path(voice).name
            lines.append(f"{Path(clip).name} → {source}: {line}")

    return mode,"\n".join(lines)


def folder_command_source(folder):
    """Independent, read-only command context; do not inherit another project's media."""
    return EditProject(tuple(clips_from_folder(folder)))


def parse_project_command(command,source):
    """Apply command defaults from the selected source snapshot, not live widgets."""
    return parse_command(command,len(source.clips),source.ratio,source.mute,source.reverse,
        bool(source.audio),bool(source.subtitles),source.transition_ms,bool(source.music),bool(source.asr_model),
        preserve_order=source.manual_order,music_volume=source.music_volume,ambient_volume=source.ambient_volume,
        voice_volume=source.voice_volume,dialogue=bool(source.dialogue))


def prepare_checked_project_export(source):
    """Fixed checked export of the open editor snapshot; no discovery or mutations."""
    if not isinstance(source,EditProject) or not source.clips:
        raise ValueError("Mở dự án hoặc chọn clip trước khi xuất.")
    plan=parse_project_command(
        "Dựng tất cả clip; kiểm tra trước khi dựng; xuất MP4; lưu kế hoạch tự động; kiểm tra sau xuất",source)
    project=command_project_snapshot(plan,source.clips,audio=source.audio,subtitles=source.subtitles,
        music=source.music,asr_model=source.asr_model,dialogue=source.dialogue)
    return plan,project


def handoff_checked_draft_export(open_project,read_editor,close_planner,review_export):
    """Continue only after the exact draft was opened and the planner actually closed."""
    if open_project() is not True:return False
    source=read_editor()
    if close_planner() is not True:return False
    if read_editor()!=source:
        raise ProjectVerificationError("Dự án đang mở đã thay đổi khi đóng lập cảnh; không chuyển sang xuất.")
    review_export(source)
    return True


def is_timeline_render_command(command):
    from assembly_workflow import fold
    prefix,separator,_=command.partition(":")
    return bool(separator and fold(prefix)=="dung chuoi timeline")


def route_quick_local_command(command):
    """Route explicit editor/production intents; never infer or execute them."""
    from assembly_workflow import fold
    if not isinstance(command,str) or len(command.strip())>500:
        raise ValueError("Câu lệnh tối đa 500 ký tự.")
    draft=command.strip()
    actions={
        "hoan tac lenh timeline":"undo","hoan tac timeline":"undo",
        "mo lap canh":"planner","mo ai lap canh":"planner",
        "tiep tuc ho so phim":"planning_resume","khoi phuc ban tu luu":"planning_resume",
        "mo du an":"open_project",
        "kiem tra ky thuat du an":"source_check",
        "kiem tra mp4":"movie_check",
        "mo nhat ky hau ky":"journal",
        "tiep tuc ban dung da luu":"resume",
        "xuat du an dang mo":"checked_export","kiem tra va xuat du an dang mo":"checked_export",
    }
    if fold(draft).rstrip(".!?")=="hoan thien phim da luu":
        return "planning_resume","Hoàn thiện phim"
    if fold(draft).rstrip(".!?")=="xuat nhap hau ky da luu":
        return "planning_resume","Xuất nháp hậu kỳ đã lưu"
    action=actions.get(fold(draft).rstrip(".!?"))
    if action:return action,None
    prefix,separator,body=draft.partition(":")
    if fold(prefix)=="chi chinh timeline":
        if not separator or not body.strip():
            raise ValueError("Nhập Chỉ chỉnh Timeline: rồi ghi thiết lập cần chỉnh.")
        return "timeline",body.strip()
    if separator and actions.get(fold(prefix))=="planning_resume":
        if not body.strip():
            raise ValueError("Nhập lệnh sản xuất sau dấu hai chấm hoặc bỏ dấu hai chấm để chỉ khôi phục hồ sơ.")
        return "planning_resume",body.strip()
    if fold(prefix)=="lenh san xuat":
        if not separator or not body.strip():
            raise ValueError("Nhập Lệnh sản xuất: rồi ghi yêu cầu lập cảnh hoặc bước sản xuất.")
        return "planning",body.strip()
    return "render",draft or None


def prepare_timeline_render_command(command,source):
    """Compile explicit Timeline operations into a checked, recoverable export."""
    from assembly_workflow import command_parts
    if not isinstance(command,str) or len(command)>500 or not is_timeline_render_command(command):
        raise ValueError("Nhập Dựng chuỗi Timeline: ...; xuất MP4 (tối đa 500 ký tự).")
    parts=list(command_parts(command.partition(":")[2]))
    if not parts or parts[-1]!="xuat mp4" or parts.count("xuat mp4")!=1:
        raise ValueError("Kết thúc chuỗi bằng đúng một yêu cầu xuất MP4.")
    draft,updates,original=plan_timeline_settings("Chuỗi Timeline: "+"; ".join(parts[:-1]),source)
    plan=parse_project_command("Dựng tất cả clip theo thứ tự hiện tại; kiểm tra trước khi dựng; xuất MP4; lưu kế hoạch tự động; kiểm tra sau xuất",draft)
    lines=["DỰNG CHUỖI TIMELINE — không thay đổi dự án đang mở.",
           "Ban đầu: "+" → ".join(p.name for p in original)]
    lines.extend(f"Bước {i}: "+" → ".join(original[j].name for j in step)
                 for i,step in enumerate(updates["order_steps"],1))
    if draft.audio or draft.subtitles:
        lines.append("MP3/SRT chung giữ nguyên; cần kiểm tra nội dung và mốc thoại sau khi đổi thứ tự (kiểm tra kỹ thuật không xác nhận nội dung).")
    return plan,draft,"\n".join(lines)+"\n\n"


def command_project_snapshot(plan,files,*,audio=None,subtitles=None,music=None,asr_model=None,dialogue=None):
    """The audit reads the exact command settings rather than the sliders."""
    return EditProject(tuple(files),plan.ratio,plan.mute,plan.reverse,plan.transition_ms,
        audio if plan.use_audio else None,subtitles if plan.use_subtitles else None,
        music if plan.use_music else None,plan.music_volume,
        asr_model if plan.use_asr else None,dict(dialogue or {}),plan.ambient_volume,plan.voice_volume,plan.preserve_order)


def absolute_command_project(project):
    from dataclasses import replace
    def absolute(value):return Path(value).expanduser().absolute() if value else None
    return replace(project,clips=tuple(absolute(p) for p in project.clips),
                  audio=absolute(project.audio),subtitles=absolute(project.subtitles),
                  music=absolute(project.music),asr_model=absolute(project.asr_model))


def save_paired_command_project(output,project):
    """Persist the approved render settings before encoding; never replace a file."""
    dest=Path(output).expanduser().absolute()
    if dest.suffix.lower()!=".mp4" or not dest.parent.is_dir():
        raise ValueError("Chọn thư mục có sẵn và tên kết thúc bằng .mp4.")
    if os.path.lexists(dest):raise FileExistsError("Tệp MP4 đã tồn tại; chọn tên mới.")
    return save_edit_project(paired_command_project(dest),absolute_command_project(project))


def save_command_recovery(output,project):
    """Make a saved command discoverable before rendering; history is best effort."""
    saved=save_paired_command_project(output,project)
    return saved,record_recent_project(saved)


@dataclass(frozen=True)
class SavedRenderResume:
    plan_path: Path
    movie_path: Path
    plan_identity: tuple
    movie_identity: tuple | None
    project: EditProject | None


def inspect_saved_render(path):
    """Distinguish a missing output from a same-name MP4, without writing anything."""
    import hashlib
    plan_path=project_path(Path(path).expanduser().absolute())
    suffix=".cstudio.json"
    if not plan_path.name.lower().endswith(suffix) or not plan_path.is_file():
        raise ValueError("Chọn một bản kế hoạch .cstudio.json.")
    before=input_stat_signature(plan_path.stat())
    with plan_path.open("rb") as stream:raw=stream.read(1_000_001)
    if len(raw)>1_000_000:raise ValueError("Dự án vượt 1 MB.")
    data=strict_project_json(raw.decode("utf-8-sig"))
    if not isinstance(data,dict) or data.get("kind")!="creative-studio-edit" or type(data.get("schemaVersion")) is not int or data["schemaVersion"] not in (1,2,3):
        raise ValueError("Không phải kế hoạch Creative Studio Lite.")
    identity=(*before,hashlib.sha256(raw).hexdigest())
    stem=plan_path.name[:-len(suffix)]
    movie=plan_path.with_name(stem+".mp4")
    # MP4 extension is accepted case-insensitively by the exporter. Detect
    # every case variant without scanning unrelated files in the folder.
    candidates={plan_path.with_name(stem+"."+first+second+"4")
                for first in ("m","M") for second in ("p","P")}
    existing={candidate for candidate in candidates if os.path.lexists(candidate)}
    if len(existing)>1:raise ValueError("Có nhiều MP4 cùng tên khác cách viết đuôi; hãy kiểm tra từng phim riêng.")
    movie_identity=None
    project=None
    if existing:
        movie=next(iter(existing))
        if movie.is_symlink() or not movie.is_file() or project_path(movie)!=movie:
            raise ValueError("MP4 cùng tên không phải tệp cục bộ thông thường; không tự tiếp tục.")
        stat=input_stat_signature(movie.stat())
        movie_identity=(*stat,sample_input_digest(movie,stat[0]))
        if input_stat_signature(movie.stat())!=stat:raise ValueError("MP4 thay đổi trong lúc kiểm tra.")
    else:
        project=load_edit_project(plan_path)
    if input_stat_signature(plan_path.stat())!=before:raise ValueError("Kế hoạch đã thay đổi trong lúc đọc.")
    return SavedRenderResume(plan_path,movie,identity,movie_identity,project)


def verify_saved_render_resume(receipt):
    """Reject an edited plan or an output that appeared/changed during confirmation."""
    try:current=inspect_saved_render(receipt.plan_path)
    except (OSError,ValueError) as error:raise ProjectVerificationError("Không xác minh được bản dựng đã lưu: "+str(error)) from error
    if current!=receipt:raise ProjectVerificationError("Kế hoạch hoặc MP4 cùng tên đã thay đổi; hãy mở lại để tiếp tục.")
    return current


def render_journal_folder(receipt):
    return receipt.plan_path.with_name(receipt.plan_path.name+".crender")


def command_source_proof(guard):
    """Aggregate canonical resolved paths, sizes and full SHA-256; no paths in the saved proof."""
    import hashlib
    entries={}
    for value in guard.values():
        if (not isinstance(value,tuple) or len(value)!=7 or not isinstance(value[0],Path) or not value[0].is_absolute()
                or type(value[1]) is not int or value[1]<0 or not isinstance(value[-1],str)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}",value[-1])):
            raise ValueError("Cần dấu SHA-256 toàn bộ nguồn; không dùng dấu lấy mẫu cũ.")
        name=os.path.normcase(str(value[0]))
        item=(value[1],value[-1])
        if name in entries and entries[name]!=item:raise ValueError("Dấu nguồn không đồng nhất.")
        entries[name]=item
    if not 1<=len(entries)<=256:raise ValueError("Số nguồn trong dấu kiểm tra không hợp lệ.")
    payload=json.dumps(sorted(entries.items()),ensure_ascii=False,separators=(",",":")).encode("utf-8")
    return {"algorithm":"sha256-canonical-sources-v1","fileCount":len(entries),
            "sha256":hashlib.sha256(b"cstudio-render-sources-v1\0"+payload).hexdigest()}


def _checked_source_proof(value):
    if (not isinstance(value,dict) or set(value)!={"algorithm","fileCount","sha256"}
            or value["algorithm"]!="sha256-canonical-sources-v1" or type(value["fileCount"]) is not int
            or not 1<=value["fileCount"]<=256 or not isinstance(value["sha256"],str)
            or not re.fullmatch(r"[a-f0-9]{64}",value["sha256"])):
        raise ValueError("Dấu nguồn của nhật ký không hợp lệ.")
    return value["fileCount"],value["sha256"]


def _journal_stage(receipt,stage):
    folder=render_journal_folder(receipt)
    if folder.is_symlink() or not folder.is_dir() or project_path(folder)!=folder:
        raise ValueError("Thư mục nhật ký không hợp lệ.")
    path=folder/(stage+".json")
    if not os.path.lexists(path):return None
    if path.is_symlink() or not path.is_file():raise ValueError("Mốc nhật ký không hợp lệ.")
    with path.open("rb") as stream:raw=stream.read(16_385)
    if len(raw)>16_384:raise ValueError("Mốc nhật ký quá lớn.")
    data=strict_project_json(raw.decode("utf-8"))
    fields={"version","stage","planIdentity"}
    extras={"prepared":{"postflightRequested"},"encoded":{"movieIdentity","settings","joinedDuration"},
            "reviewed":{"movieIdentity","errors","warnings"}}[stage]
    version=data.get("version") if isinstance(data,dict) else None
    if stage=="prepared" and version==2:extras=extras|{"sourceProof"}
    if not isinstance(data,dict) or set(data)!=fields|extras or type(version) is not int or version not in ((1,2) if stage=="prepared" else (1,)) or data["stage"]!=stage or data["planIdentity"]!=list(receipt.plan_identity):
        raise ValueError("Mốc nhật ký không khớp kế hoạch hiện tại.")
    if stage=="prepared":
        if type(data["postflightRequested"]) is not bool:raise ValueError("Mốc chuẩn bị không hợp lệ.")
        if version==2:_checked_source_proof(data["sourceProof"])
    else:
        identity=data["movieIdentity"]
        if not isinstance(identity,list) or len(identity)!=6 or any(type(x) is not int for x in identity[:5]) or not isinstance(identity[-1],str) or not re.fullmatch(r"[a-f0-9]{64}",identity[-1]):
            raise ValueError("Dấu vân tay MP4 không hợp lệ.")
        if stage=="encoded":
            from production_memory import checked_settings
            checked_settings(data["settings"])
            duration=data["joinedDuration"]
            if duration is not None and (type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0):raise ValueError("Thời lượng nhật ký không hợp lệ.")
        elif any(type(data[key]) is not int or not 0<=data[key]<=100000 for key in ("errors","warnings")):
            raise ValueError("Kết quả kiểm tra không hợp lệ.")
    return data


def _write_render_stage(receipt,stage,*,version=1,**fields):
    folder=render_journal_folder(receipt)
    if folder.is_symlink() or not folder.is_dir() or project_path(folder)!=folder:
        raise ValueError("Thư mục nhật ký không hợp lệ.")
    data={"version":version,"stage":stage,"planIdentity":list(receipt.plan_identity),**fields}
    with tempfile.TemporaryDirectory(prefix=".stage-",dir=folder) as temp:
        staged=Path(temp)/"stage.json"
        with staged.open("w",encoding="utf-8",newline="\n") as stream:
            json.dump(data,stream,ensure_ascii=False,allow_nan=False);stream.flush();os.fsync(stream.fileno())
        publish_exclusive(staged,folder/(stage+".json"))


def begin_render_journal(saved_plan,postflight_requested,*,expected_project=None,source_guard=None,cancelled=None):
    """Only call after preflight succeeded and the approved plan was saved."""
    receipt=inspect_saved_render(saved_plan)
    if receipt.movie_identity is not None:raise ValueError("MP4 đã tồn tại trước khi dựng.")
    if expected_project is not None and receipt.project!=checked_project(absolute_command_project(expected_project)):
        raise ValueError("Kế hoạch đã lưu không khớp thiết lập được duyệt.")
    proof=None
    if source_guard is not None:
        proof=command_source_proof(source_guard)
        verify_command_inputs(expected_project if expected_project is not None else receipt.project,source_guard,cancelled)
    render_journal_folder(receipt).mkdir()
    _write_render_stage(receipt,"prepared",postflightRequested=bool(postflight_requested),
                        **({"version":2,"sourceProof":proof} if proof is not None else {}))
    return receipt


@dataclass(frozen=True)
class SavedSourceEvidence:
    state: str
    proof: tuple | None = None
    prepared_digest: str | None = None


def read_saved_source_evidence(receipt):
    """Read only the bounded prepared marker. Never inspect media or assume output provenance."""
    import hashlib
    if not os.path.lexists(render_journal_folder(receipt)):return SavedSourceEvidence("missing")
    try:
        prepared=_journal_stage(receipt,"prepared")
        if prepared is None:return SavedSourceEvidence("invalid")
        digest=hashlib.sha256(json.dumps(prepared,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()
        if prepared["version"]==1:return SavedSourceEvidence("legacy",prepared_digest=digest)
        return SavedSourceEvidence("recorded",_checked_source_proof(prepared["sourceProof"]),digest)
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        return SavedSourceEvidence("invalid")


def verify_saved_source_evidence(receipt,expected):
    if read_saved_source_evidence(receipt)!=expected:
        raise ProjectVerificationError("Dấu nguồn của lần dựng trước đã đổi; hãy mở lại kế hoạch để kiểm tra.")


def compare_saved_source_evidence(evidence,guard):
    """Use a fresh full-content guard; no metadata-only or sampled match claims."""
    current=_checked_source_proof(command_source_proof(guard))
    if evidence.state=="recorded":
        if current==evidence.proof:
            return "match","SHA-256 toàn bộ nguồn hiện tại khớp dấu lần chuẩn bị trước. Vẫn cần kiểm tra kỹ thuật mới và xuất bằng tên mới."
        return "changed","Nguồn hiện tại không khớp dấu SHA-256 lần chuẩn bị trước. Chỉ dựng phiên mới nếu bạn xác nhận dùng nguồn hiện tại."
    notices={"legacy":"Nhật ký cũ chưa lưu SHA-256 toàn bộ nguồn.","invalid":"Dấu nguồn của nhật ký không hợp lệ hoặc không đọc được.","missing":"Chưa có nhật ký nguồn của lần dựng trước."}
    return "unverified",notices.get(evidence.state,"Chưa xác minh được dấu nguồn lần trước.")+" Chỉ dựng phiên mới nếu bạn xác nhận dùng nguồn hiện tại."


def confirm_saved_source_use(comparison,confirm):
    """Only a verified match may proceed without a separate current-source decision."""
    if not isinstance(comparison,tuple) or len(comparison)!=2 or comparison[0] not in ("match","changed","unverified"):
        raise ProjectVerificationError("Chưa có kết quả đối chiếu nguồn hợp lệ.")
    if comparison[0]=="match":return True
    return confirm(comparison[1]+"\n\nTạo kế hoạch và MP4 tên mới, không sửa nhật ký cũ. Bạn đã kiểm tra nguồn và muốn tiếp tục?") is True


def audit_saved_render_resume(receipt,project,evidence,cancelled=None):
    """Fresh preflight and comparison against the same prepared marker observed on opening."""
    verify_saved_render_resume(receipt);verify_saved_source_evidence(receipt,evidence)
    if receipt.project is None or checked_project(absolute_command_project(project))!=receipt.project:
        raise ProjectVerificationError("Thiết lập dựng lại không khớp kế hoạch đã lưu.")
    report,guard=audit_guarded_command(project,cancelled)
    verify_saved_render_resume(receipt);verify_saved_source_evidence(receipt,evidence)
    if guard is None or report.counts()["error"]:return report,None,None
    state,notice=compare_saved_source_evidence(evidence,guard)
    report.add("info" if state=="match" else "warning","resume_sources",notice)
    return report,guard,(state,notice)


def record_render_encoded(prepared,movie,settings,review_info):
    receipt=inspect_saved_render(prepared.plan_path)
    if receipt.plan_identity!=prepared.plan_identity or receipt.movie_identity is None or receipt.movie_path.resolve()!=Path(movie).resolve():
        raise ValueError("MP4 hoặc kế hoạch không khớp lần dựng.")
    if _journal_stage(receipt,"prepared") is None:raise ValueError("Thiếu mốc chuẩn bị.")
    from production_memory import checked_settings
    duration=review_info.get("joinedDuration")
    if type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0:duration=None
    _write_render_stage(receipt,"encoded",movieIdentity=list(receipt.movie_identity),
                        settings=checked_settings(settings),joinedDuration=duration)
    return receipt


def record_render_review(receipt,report):
    verify_saved_render_resume(receipt)
    if _journal_stage(receipt,"prepared") is None:raise ValueError("Thiếu mốc chuẩn bị.")
    encoded=_journal_stage(receipt,"encoded")
    if encoded is None or encoded["movieIdentity"]!=list(receipt.movie_identity or ()):
        raise ValueError("Thiếu mốc xuất MP4 khớp tệp.")
    # A report about a file changing during sampling is not a completed review.
    if any(code in ("changed","changed_during") for _,code,_ in report.issues):
        raise ValueError("MP4 thay đổi trong lúc kiểm tra.")
    counts=report.counts()
    _write_render_stage(receipt,"reviewed",movieIdentity=list(receipt.movie_identity),errors=counts["error"],warnings=counts["warning"])


def render_journal_status(receipt):
    """Return a conservative stage label and optional matching export metadata."""
    folder=render_journal_folder(receipt)
    if not os.path.lexists(folder):return "Chưa có nhật ký lần dựng; không suy đoán công đoạn hoàn thành.",None
    try:
        prepared=_journal_stage(receipt,"prepared")
        encoded=_journal_stage(receipt,"encoded")
        reviewed=_journal_stage(receipt,"reviewed")
        if prepared is None or (reviewed is not None and (encoded is None or reviewed["movieIdentity"]!=encoded["movieIdentity"])):
            raise ValueError("Chuỗi mốc không đầy đủ.")
        if receipt.movie_identity is None:
            return ("Nhật ký: từng xuất MP4 nhưng tệp hiện không còn; kiểm tra lại nguồn trước khi dựng." if encoded else
                    "Nhật ký: đã lưu kế hoạch sau kiểm tra nguồn; chưa ghi nhận xuất MP4. Kiểm tra lại nguồn trước khi dựng.")+(" Có dấu SHA-256 nguồn cũ, chưa đối chiếu hiện tại." if prepared["version"]==2 else " Nhật ký cũ chưa lưu dấu toàn bộ nguồn."),None
        if encoded is None or encoded["movieIdentity"]!=list(receipt.movie_identity):
            return "Nhật ký: MP4 hiện có chưa khớp mốc xuất; chỉ kiểm tra độc lập.",None
        if reviewed:
            return f"Nhật ký: đã xuất và kiểm tra MP4, {reviewed['errors']} lỗi · {reviewed['warnings']} cảnh báo (kiểm tra lấy mẫu).",encoded
        return ("Nhật ký: đã xuất MP4; chưa ghi nhận kiểm tra sau xuất." if prepared["postflightRequested"] else
                "Nhật ký: đã xuất MP4; lần dựng trước không yêu cầu kiểm tra sau xuất."),encoded
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        return "Nhật ký không còn khớp hoặc không đọc được; không dùng làm bằng chứng hoàn thành.",None


def saved_render_resume_plan(receipt):
    """Rebuild only a missing export, preserving the saved project settings."""
    if receipt.project is None or receipt.movie_identity is not None:
        raise ValueError("MP4 cùng tên đã có; kiểm tra tệp trước, không tự dựng lại.")
    draft=receipt.project
    plan=parse_project_command("Dựng tất cả clip; kiểm tra trước khi dựng; xuất MP4; lưu kế hoạch tự động; kiểm tra sau xuất",draft)
    return plan,draft


def review_saved_render_movie(receipt,cancelled=None):
    """Inspect an existing candidate independently; filename is not provenance."""
    from postflight import audit_export
    if receipt.movie_identity is None:raise ValueError("Không có MP4 cùng tên để kiểm tra.")
    verify_saved_render_resume(receipt)
    status,encoded=render_journal_status(receipt)
    baseline={} if encoded is None else {"settings":encoded["settings"],"joined_duration":encoded["joinedDuration"],
                                         "expected_signature":receipt.movie_identity[:2]}
    report=audit_export(receipt.movie_path,engine=sys.modules[__name__],cancelled=cancelled,**baseline)
    verify_saved_render_resume(receipt)
    if encoded is None:
        report.add("info","resume_candidate","Chỉ kiểm tra MP4 cùng tên; chưa xác minh phim được dựng từ kế hoạch này.")
    else:
        report.add("info","resume_journal",status+" Đối chiếu thiết lập đã ghi; dấu vân tay chỉ lấy mẫu.")
        if not (cancelled and cancelled.is_set()):
            try:
                if _journal_stage(receipt,"reviewed") is None:record_render_review(receipt,report)
            except (OSError,ValueError,RuntimeError) as error:report.add("warning","resume_journal_write","Không lưu được mốc kiểm tra: "+str(error))
    return report


def audit_command_plan(project,cancelled=None):
    """Read-only media audit plus a tiny encoder capability test (no project render)."""
    from quality_check import audit_project
    cancelled=cancelled or threading.Event()
    report=audit_project(absolute_command_project(project),engine=sys.modules[__name__],cancelled=cancelled)
    if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    if not report.counts()["error"]:
        try:verify_h264_engine(executable("ffmpeg"))
        except (RuntimeError,OSError) as error:report.add("error","ffmpeg",str(error))
        else:report.add("info","ffmpeg","Bộ mã hóa H.264 đã chạy thử thành công.")
    if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    return report


INPUT_SAMPLE_BYTES=32*1024


def input_stat_signature(st):
    return st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_dev,st.st_ino


def sample_input_digest(path,size):
    """Read at most 96 KiB: whole small files, head/middle/tail of larger ones."""
    import hashlib
    digest=hashlib.sha256()
    block=INPUT_SAMPLE_BYTES
    offsets=(0,) if size<=3*block else (0,(size-block)//2,size-block)
    with path.open("rb") as stream:
        for offset in offsets:
            stream.seek(offset)
            length=size if len(offsets)==1 else block
            data=stream.read(length)
            if len(data)!=length:raise ValueError(f"Nguồn đổi kích thước khi kiểm tra: {path.name}")
            digest.update(data)
    return digest.hexdigest()


def full_input_digest(path,identity,cancelled=None):
    """Hash the full local file in bounded memory, checking handle/path stability."""
    import hashlib
    digest=hashlib.sha256();read=0
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
    def same_file(sig):return sig[:2]+sig[3:]  # Windows fstat ctime may differ from path stat.
    with path.open("rb") as stream:
        handle=input_stat_signature(os.fstat(stream.fileno()))
        if same_file(handle)!=same_file(identity):raise ValueError(f"Nguồn đã đổi: {path.name}")
        while True:
            if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
            data=stream.read(1024*1024)
            if not data:break
            read+=len(data);digest.update(data)
        if read!=identity[0] or input_stat_signature(os.fstat(stream.fileno()))!=handle:
            raise ValueError(f"Nguồn thay đổi trong lúc kiểm tra: {path.name}")
    if input_stat_signature(path.stat())!=identity:raise ValueError(f"Nguồn đã đổi: {path.name}")
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
    return "sha256:"+digest.hexdigest()


def command_input_manifest(project,*,full=False,cancelled=None):
    """In-memory source fingerprints; full SHA-256 for render guards, legacy samples for old recovery receipts."""
    sources=list(project.clips)
    sources.extend(p for p in (project.audio,project.subtitles,project.music) if p)
    for voice,_ in (project.dialogue or {}).values():
        if isinstance(voice,LocalVoice):
            sources.extend((voice.model,Path(str(voice.model)+".json")))
        else:sources.append(voice)
    if project.asr_model:
        raw_model=Path(project.asr_model).expanduser().absolute()
        model=checked_asr_model(project_path(raw_model))
        for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt","vocabulary.json","preprocessor_config.json"):
            if (model/name).exists():sources.append(raw_model/name)
    result={}
    for source in sources:
        if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
        raw=Path(source).expanduser().absolute()
        resolved=project_path(raw)
        if not resolved.is_file():raise ValueError(f"Nguồn không phải tệp cục bộ: {raw.name}")
        st=resolved.stat()
        identity=input_stat_signature(st)
        digest=full_input_digest(resolved,identity,cancelled) if full else sample_input_digest(resolved,st.st_size)
        if input_stat_signature(resolved.stat())!=identity or project_path(raw)!=resolved:
            raise ValueError(f"Nguồn thay đổi trong lúc kiểm tra: {raw.name}")
        result[raw]=(resolved,*identity,digest)
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
    return result


def verify_command_inputs(project,expected,cancelled=None):
    """Reject stale source results; use exactly the captured digest mode."""
    modes={value[-1].startswith("sha256:") for value in expected.values()}
    if len(modes)>1:raise ProjectVerificationError("Dấu kiểm tra nguồn không đồng nhất; hãy kiểm tra lại.")
    try:actual=command_input_manifest(project,full=True in modes,cancelled=cancelled)
    except (OSError,ValueError) as error:
        raise ProjectVerificationError("Nguồn đã thay đổi hoặc không còn đọc được; hãy kiểm tra lại. "+str(error)) from error
    changed=[p.name for p in sorted(expected.keys()|actual.keys(),key=str) if expected.get(p)!=actual.get(p)]
    if changed:
        raise ProjectVerificationError("Nguồn đã thay đổi sau kiểm tra: "+", ".join(changed[:8])+("…" if len(changed)>8 else "")+". Hãy kiểm tra lại trước khi dựng.")


def audit_command_with_repair_guard(project,cancelled=None):
    """Separate permission to render from permission to revise a timing setting."""
    before=None;capture_error=None
    try:before=command_input_manifest(project,full=True,cancelled=cancelled)
    except (OSError,ValueError) as error:capture_error=str(error)
    report=audit_command_plan(project,cancelled)
    failed=bool(report.counts()["error"])
    recommended=getattr(report,"suggested_transition_ms",None)
    from quality_check import TIMING_REPAIR_ERRORS
    if recommended is not None and any(level=="error" and code not in TIMING_REPAIR_ERRORS
                                      for level,code,_ in report.issues):
        report.suggested_transition_ms=recommended=None
    if failed and recommended is None:return report,None,None
    if capture_error is not None:
        report.suggested_transition_ms=None
        report.add("error","command_inputs","Không xác minh được nguồn trước kiểm tra: "+capture_error)
        return report,None,None
    try:verify_command_inputs(project,before,cancelled)
    except ProjectVerificationError as error:
        report.suggested_transition_ms=None
        report.add("error","command_inputs",str(error));return report,None,None
    report.add("info","command_inputs","Đã xác minh SHA-256 toàn bộ tệp nguồn; sẽ đối chiếu lại trước mã hóa và trước khi công bố video.")
    return report,None if failed else before,before if recommended is not None else None


def audit_guarded_command(project,cancelled=None):
    """Only return a usable render guard after successful preflight."""
    report,guard,_=audit_command_with_repair_guard(project,cancelled)
    return report,guard


def approved_transition_update(checked,current,guard,recommended):
    """Validate the checked project and files again before changing only the fade."""
    if checked!=current:
        raise ProjectVerificationError("Thiết lập dự án đã thay đổi; hãy kiểm tra lại.")
    if type(recommended) is not int or recommended not in TRANSITIONS.values() or recommended>=checked.transition_ms:
        raise ProjectVerificationError("Không có gợi ý chuyển cảnh hợp lệ.")
    if guard is None:
        raise ProjectVerificationError("Chưa xác minh được nguồn; hãy kiểm tra lại.")
    verify_command_inputs(checked,guard)
    return recommended


def revised_command_transition(plan,snapshot,guard,recommended):
    """Revise only the approved command; force a new preflight before rendering."""
    from dataclasses import replace
    if plan.check_only or plan.transition_ms!=snapshot.transition_ms:
        raise ProjectVerificationError("Kế hoạch không khớp kết quả kiểm tra.")
    value=approved_transition_update(snapshot,snapshot,guard,recommended)
    return replace(plan,transition_ms=value,check_before=True),replace(snapshot,transition_ms=value)


def verify_recovered_project(path,folders,checked,recovered,guard):
    """Ensure the reviewed mappings and source samples are still the same."""
    if guard is None:raise ProjectVerificationError("Chưa ghi nhận trạng thái nguồn phục hồi.")
    fresh={}
    try:project=load_edit_project(path,recovery_folders=folders,recovered=fresh)
    except (OSError,ValueError) as error:
        raise ProjectVerificationError("Không còn xác minh được bản phục hồi: "+str(error)) from error
    if project!=checked or fresh!=recovered:
        raise ProjectVerificationError("Dự án hoặc đường dẫn phục hồi đã thay đổi; hãy mở và kiểm tra lại.")
    verify_command_inputs(checked,guard)


def audit_recovered_project(path,folders,project,recovered,guard,cancelled=None):
    """Optional technical review of a draft; it does not render or prove identity."""
    from quality_check import audit_project,local_scene_sample
    cancelled=cancelled or threading.Event()
    def stop():
        if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    stop()
    verify_recovered_project(path,folders,project,recovered,guard)
    report=audit_project(project,engine=sys.modules[__name__],cancelled=cancelled)
    replacement_paths=set(recovered.values())
    clips=[clip for clip in project.clips if clip in replacement_paths]
    if clips:
        try:ffmpeg=executable("ffmpeg")
        except (OSError,RuntimeError,ValueError) as error:
            report.add("error","recovery_decode",str(error))
        else:
            for clip in clips:
                stop()
                try:local_scene_sample(clip,ffmpeg)
                except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as error:
                    report.add("error","recovery_decode",f"{clip.name}: {error}")
                else:report.add("info","recovery_decode_ok",f"{clip.name}: đã đọc một khung đầu của clip nối lại.")
    stop()
    verify_recovered_project(path,folders,project,recovered,guard)
    report.add("info","recovery_limit","Kiểm tra kỹ thuật không chứng minh đây là đúng nội dung nguồn cũ. Có thể mở bản nháp để sửa lỗi; hãy xem thử trước khi dựng.")
    return report


def choose_recent_project(parent,history,*,smoke=False):
    """Return a path, an empty string for browse, or None for cancel."""
    import tkinter as tk
    from tkinter import ttk,messagebox
    try:entries=load_recent_projects(history)
    except (OSError,ValueError) as error:
        if not smoke:messagebox.showwarning("Không đọc được lịch sử",str(error),parent=parent)
        return ""
    if not entries:return ""
    window=tk.Toplevel(parent);window.title("Dự án gần đây");window.transient(parent)
    window.geometry("640x365");window.minsize(480,300);window.configure(bg=UI_COLORS["bg"])
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="Dự án gần đây",style="Section.TLabel").pack(anchor="w",pady=(0,8))
    actions=ttk.Frame(frame);actions.pack(side="bottom",fill="x",pady=(8,0))
    path_text=tk.StringVar()
    ttk.Label(frame,textvariable=path_text,style="Muted.TLabel",wraplength=550).pack(side="bottom",fill="x",pady=(6,0))
    area=ttk.Frame(frame);area.pack(fill="both",expand=True)
    box=tk.Listbox(area,height=8,bg=UI_COLORS["field"],fg=UI_COLORS["text"],selectbackground=UI_COLORS["selection"],exportselection=False)
    scroll=ttk.Scrollbar(area,orient="vertical",command=box.yview);scroll.pack(side="right",fill="y")
    box.configure(yscrollcommand=scroll.set);box.pack(fill="both",expand=True)
    result=[]
    def selected():
        indices=box.curselection()
        return entries[indices[0]] if indices and indices[0]<len(entries) else None
    def update_selection(*_):
        path=selected();path_text.set(str(path) if path else "Không có dự án gần đây.")
        state="normal" if path else "disabled"
        open_button.configure(state=state);forget_button.configure(state=state)
    def reload():
        box.delete(0,"end")
        for p in entries:box.insert("end",p.name)
        if entries:box.selection_set(0)
        update_selection()
    def choose(path):
        result.append(path);window.destroy()
    def open_selected():
        p=selected()
        if p is not None:choose(str(p))
    def forget():
        nonlocal entries
        p=selected()
        if p is None:return
        if not messagebox.askyesno("Bỏ khỏi lịch sử","Chỉ bỏ mục khỏi danh sách. Không xóa dự án hoặc video. Tiếp tục?",parent=window):return
        try:entries=forget_recent_project(history,p);reload()
        except (OSError,ValueError) as error:messagebox.showerror("Không cập nhật lịch sử",str(error),parent=window)
    forget_button=ttk.Button(actions,text="Bỏ khỏi lịch sử",command=forget);forget_button.pack(side="left")
    ttk.Button(actions,text="Chọn tệp khác",command=lambda:choose("")).pack(side="left",padx=4)
    open_button=ttk.Button(actions,text="Mở",style="Primary.TButton",command=open_selected);open_button.pack(side="right")
    ttk.Button(actions,text="Hủy",command=window.destroy).pack(side="right",padx=4)
    box.bind("<<ListboxSelect>>",update_selection);box.bind("<Double-Button-1>",lambda _:open_selected())
    window.bind("<Escape>",lambda _:window.destroy());reload()
    window.update_idletasks();window.grab_set();box.focus_set()
    if smoke:
        window.update();open_selected()
        return result[0] if result else None
    parent.wait_window(window)
    return result[0] if result else None


def save_command_project_dialog(parent,snapshot):
    """Save the command's effective settings, not the current editor sliders."""
    from tkinter import filedialog,messagebox
    path=filedialog.asksaveasfilename(parent=parent,defaultextension=".cstudio.json",
        initialfile="Ke-hoach-dung.cstudio.json",filetypes=[("Dự án Creative Studio","*.cstudio.json")])
    if not path:return False
    try:
        saved=save_edit_project(path,snapshot)
    except Exception as error:
        messagebox.showerror("Không lưu được kế hoạch",str(error),parent=parent);return False
    messagebox.showinfo("Đã lưu kế hoạch",str(saved)+"\nMở tệp bằng Mở dự án khi cần tiếp tục. Chưa dựng phim, không đổi dự án hiện tại."+record_recent_project(saved),parent=parent)
    return True


def confirm_assembly_plan(parent,mode,description,*,check_task=None,save_task=None,smoke=False,title="Xác nhận kế hoạch dựng",require_check=False,revise_transition=None,allow_draft_open=False,check_title="Kiểm tra kế hoạch theo lệnh"):
    """Scrollable review, with fixed actions even for 30 long file names."""
    import tkinter as tk
    from tkinter import ttk
    window=tk.Toplevel(parent);window.title(title);window.transient(parent)
    window.geometry("640x450");window.minsize(480,330);window.configure(bg=UI_COLORS["bg"])
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    heading=ttk.Frame(frame);heading.pack(fill="x",pady=(0,8))
    ttk.Label(heading,text=mode,style="Section.TLabel").pack(side="left")
    if save_task is not None:
        save_button=ttk.Button(heading,text="Lưu kế hoạch",command=lambda:save_task(window));save_button.pack(side="right")

    actions=ttk.Frame(frame);actions.pack(side="bottom",fill="x",pady=(8,0))
    result=[]
    def confirm():
        result.append(True);window.destroy()
    go=ttk.Button(actions,text=mode,style="Primary.TButton",command=confirm);go.pack(side="right")
    cancel=ttk.Button(actions,text="Quay lại",command=window.destroy);cancel.pack(side="right",padx=(0,6))
    if require_check and check_task is None:
        window.destroy();raise ValueError("Thiếu tác vụ kiểm tra bắt buộc.")
    if allow_draft_open and (require_check or revise_transition is not None):
        window.destroy();raise ValueError("Không dùng chế độ mở bản nháp cho lệnh dựng bắt buộc kiểm tra.")
    if check_task is not None:
        must_recheck=require_check
        if require_check:go.configure(state="disabled")
        check_status=tk.StringVar(value="Cần kiểm tra trước khi dựng" if require_check else "Chưa kiểm tra nhanh")
        status_label=ttk.Label(frame,textvariable=check_status,style="Muted.TLabel",wraplength=550)
        status_label.pack(side="bottom",fill="x",pady=(6,0))
        def checked(report):
            if report is None:
                if must_recheck:go.configure(state="disabled")
                check_status.set("Kiểm tra chưa hoàn tất; có thể kiểm tra lại.")
                return
            counts=report.counts()
            go.configure(state="disabled" if counts["error"] and not allow_draft_open else "normal")
            advice=("Có thể mở bản nháp để sửa lỗi; chưa nên dựng." if allow_draft_open else "Sửa lỗi và kiểm tra lại trước khi dựng.") if counts["error"] else "Có thể tiếp tục; xem cảnh báo nếu có."
            check_status.set(f"{counts['error']} lỗi · {counts['warning']} cảnh báo. "+advice)
        def apply_revision(parent,report):
            nonlocal must_recheck
            if revise_transition is None:return False
            new_description=revise_transition(parent,report)
            if new_description is None:return False
            must_recheck=True
            go.configure(state="disabled")
            check_status.set("Đã đổi kế hoạch; cần kiểm tra lại trước khi dựng.")
            body.configure(state="normal");body.delete("1.0","end")
            body.insert("1.0",new_description);body.configure(state="disabled");body.yview_moveto(0)
            return True
        def check():
            from quality_gui import open_quality
            if must_recheck:
                go.configure(state="disabled");check_status.set("Chưa hoàn tất kiểm tra bắt buộc.")
            open_quality(window,UI_COLORS,check_task,title=check_title,smoke=smoke,on_report=checked,
                         on_apply_transition=apply_revision if revise_transition is not None else None)
        check_button=ttk.Button(actions,text="Kiểm tra nhanh",command=check);check_button.pack(side="left")

    review=ttk.Frame(frame);review.pack(fill="both",expand=True)
    body=tk.Text(review,wrap="word",height=10,bg=UI_COLORS["panel"],fg=UI_COLORS["text"],relief="solid",borderwidth=1)
    scrollbar=ttk.Scrollbar(review,orient="vertical",command=body.yview)
    body.configure(yscrollcommand=scrollbar.set);scrollbar.pack(side="right",fill="y");body.pack(side="left",fill="both",expand=True)
    body.insert("1.0",description);body.configure(state="disabled")
    window.bind("<Escape>",lambda _e:window.destroy());window.update_idletasks();window.grab_set();cancel.focus_set()
    if smoke:
        # Mapping and wrapped-text line metrics are asynchronous on Windows.
        window.update_idletasks();window.update()
        body.see("end-1c");body.yview_moveto(1);window.update_idletasks();window.update()
        mapped=tuple(bool(w.winfo_ismapped()) for w in (go,cancel,scrollbar))
        if not all(mapped) or body.yview()[1]<.99:
            raise RuntimeError(f"Scrollable plan or fixed actions unavailable: mapped={mapped}, scroll={body.yview()}")
        if save_task is not None:
            if not save_button.winfo_ismapped():raise RuntimeError("Plan save action missing")
            save_button.invoke()
            if window.grab_current()!=window:raise RuntimeError("Plan save released parent modal")
        if check_task is not None:
            if require_check and str(go.cget("state"))!="disabled":raise RuntimeError("Mandatory preflight did not block rendering")
            if not check_button.winfo_ismapped():raise RuntimeError("Plan check action missing")
            check_button.invoke()
            if window.grab_current()!=window:raise RuntimeError("Plan check did not restore parent modal")
            from quality_check import Report
            report=Report("Kiểm tra");report.add("error","test","Tệp lỗi")
            checked(report)
            expected_state="normal" if allow_draft_open else "disabled"
            if str(go.cget("state"))!=expected_state:raise RuntimeError("Report error handling did not match render/draft mode")
            report=Report("Kiểm tra");report.add("warning","test","Cảnh báo")
            checked(report)
            if str(go.cget("state"))!="normal":raise RuntimeError("Warnings blocked confirmed rendering")
            if revise_transition is not None:
                report.suggested_transition_ms=0
                if not apply_revision(window,report) or str(go.cget("state"))!="disabled":
                    raise RuntimeError("Revised command did not require a new check")
                checked(None)
                if str(go.cget("state"))!="disabled":raise RuntimeError("Incomplete recheck enabled revised command")
                checked(Report("Kiểm tra lại"))
                if str(go.cget("state"))!="normal":raise RuntimeError("Successful recheck did not enable revised command")


        window.destroy();return False
    if require_check:check()
    parent.wait_window(window)
    return bool(result)


def choose_assembly_command(parent,initial,library_path,*,smoke=False):
    """Reusable, local-only command editor. Saving a template never executes it."""
    import tkinter as tk
    from tkinter import ttk,messagebox,simpledialog
    from assembly_workflow import BUILTIN_COMMANDS,load_command_templates,save_command_template,remove_command_template
    window=tk.Toplevel(parent);window.title("Dựng theo lệnh");window.transient(parent)
    window.geometry("640x365");window.minsize(480,340);window.configure(bg=UI_COLORS["bg"])
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="Mẫu câu lệnh",style="Section.TLabel").pack(anchor="w")
    result=[];saved={}
    try:saved=load_command_templates(library_path)
    except (OSError,ValueError) as error:
        if not smoke:messagebox.showwarning("Không đọc được mẫu",str(error),parent=window)
    choices=tk.StringVar()
    row=ttk.Frame(frame);row.pack(fill="x",pady=(4,6))
    combo=ttk.Combobox(row,textvariable=choices,state="readonly");combo.pack(side="left",fill="x",expand=True)
    def reload(preferred=""):
        items=[("Mẫu sẵn: "+n) for n in BUILTIN_COMMANDS]+[("Đã lưu: "+n) for n in sorted(saved,key=str.casefold)]
        combo.configure(values=items);choices.set(preferred if preferred in items else items[0])
    reload()
    text=tk.Text(frame,height=5,wrap="word",bg=UI_COLORS["panel"],fg=UI_COLORS["text"],insertbackground=UI_COLORS["text"],relief="solid",borderwidth=1)
    def apply_template():
        item=choices.get()
        source=BUILTIN_COMMANDS if item.startswith("Mẫu sẵn: ") else saved
        command=source.get(item.split(": ",1)[-1])
        if command:text.delete("1.0","end");text.insert("1.0",command)
    ttk.Button(row,text="Dùng mẫu",command=apply_template).pack(side="left",padx=(4,0))
    ttk.Label(frame,text="Câu lệnh (tối đa 500 ký tự)",style="Muted.TLabel").pack(anchor="w")
    text.pack(fill="both",expand=True,pady=(4,6));text.insert("1.0",initial)
    ttk.Label(frame,text="Ví dụ: Ghép tất cả clip theo tên, chuyển cảnh 0,3 giây rồi xuất video MP4 dọc.\nDùng “Dựng chuỗi Timeline: ...; xuất MP4” để dựng chuỗi đã kiểm tra.",wraplength=550,style="Muted.TLabel").pack(anchor="w")
    actions=ttk.Frame(frame);actions.pack(fill="x",pady=(8,0))
    def save():
        nonlocal saved
        name=simpledialog.askstring("Lưu mẫu","Tên mẫu mới (dùng ‘tất cả clip’ để tái sử dụng):",parent=window)
        if name is None:return
        try:
            saved=save_command_template(library_path,name,text.get("1.0","end-1c"));reload("Đã lưu: "+name.strip())
        except (OSError,ValueError) as error:messagebox.showerror("Không lưu được mẫu",str(error),parent=window)
    def remove():
        nonlocal saved
        item=choices.get()
        if not item.startswith("Đã lưu: "):return
        name=item.split(": ",1)[1]
        if not messagebox.askyesno("Xóa mẫu",f"Xóa mẫu ‘{name}’?",parent=window):return
        try:saved=remove_command_template(library_path,name);reload()
        except (OSError,ValueError) as error:messagebox.showerror("Không xóa được mẫu",str(error),parent=window)
    def confirm():
        command=text.get("1.0","end-1c").strip()
        if not command or len(command)>500:
            messagebox.showwarning("Câu lệnh", "Nhập 1–500 ký tự.",parent=window);return
        result.append(command);window.destroy()
    ttk.Button(actions,text="Lưu mẫu",command=save).pack(side="left")
    delete_button=ttk.Button(actions,text="Xóa mẫu",command=remove,state="disabled");delete_button.pack(side="left",padx=4)
    choices.trace_add("write",lambda *_:delete_button.configure(state="normal" if choices.get().startswith("Đã lưu: ") else "disabled"))
    ttk.Button(actions,text="Tiếp tục",style="Primary.TButton",command=confirm).pack(side="right")
    ttk.Button(actions,text="Hủy",command=window.destroy).pack(side="right",padx=4)
    window.bind("<Escape>",lambda _e:window.destroy());window.update_idletasks();window.grab_set();text.focus_set()
    if smoke:
        window.update_idletasks();apply_template()
        if text.get("1.0","end-1c")!=next(iter(BUILTIN_COMMANDS.values())):raise RuntimeError("Command template did not fill editor")
        window.destroy();return None
    parent.wait_window(window)
    return result[0] if result else None



def choose_mix_command(parent,initial,summary,*,smoke=False):
    """Small, word-wrapped editor dedicated to settings-only commands."""
    import tkinter as tk
    from tkinter import ttk,messagebox
    window=tk.Toplevel(parent);window.title("Chỉnh Timeline bằng lệnh");window.transient(parent)
    window.geometry("560x300");window.minsize(420,285);window.configure(bg=UI_COLORS["bg"])
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    label=ttk.Label(frame,text=summary,wraplength=510,style="Section.TLabel");label.pack(fill="x",anchor="w")
    ttk.Label(frame,text="Nhập vị trí clip, chuyển cảnh hoặc mức âm lượng đích.",style="Muted.TLabel").pack(anchor="w",pady=(8,4))
    actions=ttk.Frame(frame);actions.pack(side="bottom",fill="x",pady=(8,0))
    hint=ttk.Label(frame,text="Ví dụ: Đưa vị trí 3 về vị trí 1. Dùng “Chuỗi Timeline:” cho 2–6 lần đổi thứ tự; vị trí theo kết quả bước trước.",wraplength=510,style="Muted.TLabel")
    hint.pack(side="bottom",fill="x",pady=(6,0))
    body=ttk.Frame(frame);body.pack(fill="both",expand=True)
    text=tk.Text(body,height=4,wrap="word",bg=UI_COLORS["panel"],fg=UI_COLORS["text"],
                 insertbackground=UI_COLORS["text"],relief="solid",borderwidth=1)
    scroll=ttk.Scrollbar(body,orient="vertical",command=text.yview)
    text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
    text.insert("1.0",initial)
    result=[]
    def submit():
        command=text.get("1.0","end-1c").strip()
        if not command or len(command)>500:
            messagebox.showwarning("Phối âm","Nhập 1–500 ký tự.",parent=window);return
        result.append(command);window.destroy()
    go=ttk.Button(actions,text="Xem thay đổi",command=submit,style="Primary.TButton");go.pack(side="right")
    cancel=ttk.Button(actions,text="Hủy",command=window.destroy);cancel.pack(side="right",padx=4)
    frame.bind("<Configure>",lambda e:(label.configure(wraplength=max(200,e.width-24)),hint.configure(wraplength=max(200,e.width-24))))
    window.bind("<Escape>",lambda _e:window.destroy());window.update_idletasks();window.grab_set();text.focus_set()
    if smoke:
        window.update();window.update_idletasks()
        if str(text.cget("wrap"))!="word" or not all(w.winfo_ismapped() for w in (go,cancel,scroll)):
            window.destroy();raise RuntimeError("Mix command controls unavailable")
        go.invoke()
        if result!=[initial]:raise RuntimeError("Mix command editor changed input")
        return result[0]
    parent.wait_window(window)
    return result[0] if result else None


def choose_quick_local_command(parent,initial,*,smoke=False):
    """Accessible command composer for narrow windows; only returns a draft."""
    import tkinter as tk
    from tkinter import ttk,messagebox
    window=tk.Toplevel(parent);window.title("Lệnh Creative Studio");window.transient(parent)
    window.geometry("600x350");window.minsize(440,300);window.configure(bg=UI_COLORS["bg"])
    frame=ttk.Frame(window,padding=12);frame.pack(fill="both",expand=True)
    heading=ttk.Label(frame,text="Nhập lệnh (tối đa 500 ký tự)",style="Section.TLabel")
    heading.pack(anchor="w",pady=(0,5))
    actions=ttk.Frame(frame);actions.pack(side="bottom",fill="x",pady=(8,0))
    hint=ttk.Label(frame,text="Lệnh sản xuất: Tạo phim tình cảm 8 cảnh 9:16 bằng Flow\n"
        "Hoàn thiện phim đã lưu · Xuất nháp hậu kỳ đã lưu\n"
        "Mở lập cảnh · Tiếp tục hồ sơ phim · Mở dự án · Kiểm tra MP4\n"
        "Xuất dự án đang mở · Mở nhật ký hậu kỳ · Chỉ chỉnh Timeline: …",
        wraplength=540,style="Muted.TLabel",justify="left")
    hint.pack(side="bottom",fill="x",pady=(6,0))
    body=ttk.Frame(frame);body.pack(fill="both",expand=True)
    text=tk.Text(body,height=4,width=1,wrap="word",bg=UI_COLORS["panel"],fg=UI_COLORS["text"],
                 insertbackground=UI_COLORS["text"],relief="solid",borderwidth=1)
    scroll=ttk.Scrollbar(body,orient="vertical",command=text.yview)
    text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
    text.insert("1.0",initial)
    result=[]
    def submit():
        draft=text.get("1.0","end-1c")
        try:route,draft_body=route_quick_local_command(draft)
        except ValueError as error:
            messagebox.showwarning("Lệnh Creative Studio",str(error),parent=window);return
        result.append((draft,route,draft_body));window.destroy()
    go=ttk.Button(actions,text="Tiếp tục",command=submit,style="Primary.TButton");go.pack(side="right")
    cancel=ttk.Button(actions,text="Hủy",command=window.destroy);cancel.pack(side="right",padx=4)
    frame.bind("<Configure>",lambda e:hint.configure(wraplength=max(200,e.width-24)))
    window.bind("<Escape>",lambda _e:window.destroy());window.update_idletasks();window.grab_set();text.focus_set()
    if smoke:
        window.geometry("440x300");window.update();window.update_idletasks()
        if not all(w.winfo_ismapped() for w in (text,scroll,go,cancel)):
            window.destroy();raise RuntimeError("Compact command composer controls unavailable")
        go.invoke()
    else:parent.wait_window(window)
    return result[0] if result else None


def gui(smoke=False):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    root = tk.Tk()
    root.title("Creative Studio Lite")
    # Leave room for the Windows title bar and taskbar, including small displays.
    root.geometry(f"{min(1250, root.winfo_screenwidth()-40)}x{min(700, root.winfo_screenheight()-100)}")
    root.minsize(650, 440)
    configure_dark_theme(root, ttk)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(1, weight=1)
    tools_open=tk.BooleanVar(value=True)
    toolbar=ttk.Frame(root,padding=(10,4));toolbar.grid(row=0,column=0,columnspan=2,sticky="ew")
    ttk.Label(toolbar,text="Creative Studio Lite",style="Section.TLabel").pack(side="left")
    scroll_host=ttk.Frame(root)
    scroll_host.grid(row=1,column=0,sticky="nsew")
    scroll_host.columnconfigure(0,weight=1)
    scroll_host.rowconfigure(0,weight=1)
    canvas=tk.Canvas(scroll_host,bg=UI_COLORS["bg"],highlightthickness=0,yscrollincrement=1,width=545)
    canvas.grid(row=0,column=0,sticky="nsew")
    page_scroll=ttk.Scrollbar(scroll_host,orient="vertical",command=canvas.yview)
    page_scroll.grid(row=0,column=1,sticky="ns")
    canvas.configure(yscrollcommand=page_scroll.set)
    panel=ttk.Frame(canvas,padding=12)
    page=canvas.create_window(0,0,window=panel,anchor="nw")
    panel.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",lambda e:canvas.itemconfigure(page,width=e.width))
    footer=ttk.Frame(root,padding=(16,8))
    footer.grid(row=2,column=0,columnspan=2,sticky="ew")
    def in_panel(widget):
        while widget is not None:
            if widget is panel:return True
            widget=getattr(widget,"master",None)
        return False
    def scroll_page(event):
        if event.widget is not canvas and not in_panel(event.widget):
            return
        if isinstance(event.widget,(tk.Listbox,ttk.Combobox)):
            return
        if getattr(event,"num",0) in (4,5):
            units=-1 if event.num==4 else 1
        else:
            delta=getattr(event,"delta",0)
            if not delta:return
            units= -max(1,abs(delta)//120) if delta>0 else max(1,abs(delta)//120)
        canvas.yview_scroll(units*72,"units")
        return "break"
    for sequence in ("<MouseWheel>","<Button-4>","<Button-5>"):
        root.bind(sequence,scroll_page,add="+")
    def reveal_focus(event):
        widget=event.widget
        if not in_panel(widget):return
        top=widget.winfo_rooty()-canvas.winfo_rooty()
        bottom=top+widget.winfo_height()
        if top<0 or bottom>canvas.winfo_height():
            current=canvas.canvasy(0)
            target=current+top-8 if top<0 else current+bottom-canvas.winfo_height()+8
            extent=max(1,panel.winfo_height())
            canvas.yview_moveto(max(0,target/extent))
    root.bind("<FocusIn>",reveal_focus,add="+")
    # Keep editing controls in the familiar scrollable column; reveal a lightweight
    # inspection pane only when enough width is available.
    preview_panel=ttk.Frame(root,padding=(12,16,16,12))
    ttk.Label(preview_panel,text="Xem trước cảnh",style="Heading.TLabel").pack(anchor="w")
    preview_name=tk.StringVar(value="Chưa chọn video")
    preview_info=tk.StringVar(value="Chọn một clip trong danh sách.")
    ttk.Label(preview_panel,textvariable=preview_name,wraplength=300,style="Section.TLabel").pack(anchor="w",pady=8)
    image_holder=tk.Frame(preview_panel,bg=UI_COLORS["field"],width=300,height=270)
    image_holder.pack(fill="both",expand=True);image_holder.pack_propagate(False)
    preview_image=tk.Label(image_holder,bg=UI_COLORS["field"],fg=UI_COLORS["muted"],text="Chưa có hình xem trước")
    preview_image.pack(fill="both",expand=True)
    ttk.Label(preview_panel,textvariable=preview_info,wraplength=300,style="Muted.TLabel").pack(anchor="w",pady=8)
    preview_events=queue.Queue();preview_busy=False;preview_pending=None;preview_current=None;preview_thread=None
    last_movie=None;last_review=None
    preview_dirs=[]
    def layout_preview(width):
        if not tools_open.get():
            scroll_host.grid_remove()
            root.columnconfigure(0,weight=1);root.columnconfigure(1,weight=1)
            preview_panel.grid(row=1,column=0,columnspan=2,sticky="nsew")
        elif width>=1180:
            scroll_host.grid(row=1,column=0,sticky="nsew")
            root.columnconfigure(0,weight=0);root.columnconfigure(1,weight=1)
            preview_panel.grid(row=1,column=1,columnspan=1,sticky="nsew")
        else:
            preview_panel.grid_remove()
            root.columnconfigure(0,weight=1);root.columnconfigure(1,weight=0)
            scroll_host.grid(row=1,column=0,sticky="nsew")
    def toggle_tools():
        tools_open.set(not tools_open.get())
        tool_toggle.configure(text="Ẩn công cụ" if tools_open.get() else "Mở công cụ")
        layout_preview(root.winfo_width())
    tool_toggle=ttk.Button(toolbar,text="Ẩn công cụ",command=toggle_tools)
    tool_toggle.pack(side="right")
    def responsive_layout(event):
        if event.widget is root:layout_preview(event.width)
    root.bind("<Configure>",responsive_layout,add="+")
    header=ttk.Frame(panel)
    header.pack(fill="x",pady=(0,6))
    ttk.Label(header,text="Công cụ",style="Section.TLabel").pack(side="left")
    def planner(*,initial_command=None,initial_recovery=False):
        try:
            from planner_gui import open_planner
            def import_clips(paths,new_ratio):
                selected=ordered_inputs(paths)
                if files and not messagebox.askyesno("Nhập clip mới","Thay danh sách clip đang chọn và bỏ lời thoại theo cảnh hiện có?",parent=root):
                    return
                files[:]=selected;dialogue.clear();dialogue_label.set("Chưa có lời thoại")
                ratio.set(new_ratio);reverse.set(False);manual_order.set(False);refresh()
                set_status(f"Đã nhập {len(files)} clip theo thứ tự cảnh. Kiểm tra âm thanh/phụ đề rồi xuất MP4.","success")
                return True
            def linked_export(path,owner,guard,close_planner,workspace,folder,hint):
                from planning_workspace import make_draft_project_guard
                from quality_check import verify_linked_draft_export
                try:
                    if make_draft_project_guard(hint)!=guard:raise ProjectVerificationError("Liên kết nháp không khớp tệp đã chọn.")
                    def recheck(project,cancelled):
                        return verify_linked_draft_export(workspace,folder,hint,project,cancelled)
                    return handoff_checked_draft_export(
                        lambda:open_project_ui(path,owner=owner,journal_guard=guard),snapshot_project,close_planner,
                        lambda source:checked_export_ui(expected_source=source,planning_check=recheck))
                except (RuntimeError,OSError,ValueError,TypeError) as error:
                    messagebox.showerror("Không tiếp tục xuất nháp",str(error),parent=root);return False
            from production_memory import audio_context
            open_planner(root,UI_COLORS,ratio.get(),on_clips=import_clips,
                         audio_hint=audio_context(mute.get(),audio.get(),dialogue,music_path.get()),
                         on_editor_settings=apply_experience,on_play=open_local_video,on_open_project=lambda path,owner,guard:open_project_ui(path,owner=owner,journal_guard=guard),
                         on_checked_export=linked_export,initial_command=initial_command,initial_recovery=initial_recovery,
                         lip_sync_settings=lip_sync_settings)
        except Exception as error:
            messagebox.showerror("Không mở được AI lập cảnh",str(error),parent=root)
    planner_button=ttk.Button(header,text="AI lập cảnh",command=planner)
    planner_button.pack(side="right")
    def open_voice_library(smoke=False):
        try:
            path=voice_library_path();profiles={} if smoke else load_voice_library(path)
        except Exception as error:
            messagebox.showerror("Không mở được thư viện",str(error),parent=root);return
        window=tk.Toplevel(root);window.title("Thư viện giọng tiếng Việt")
        window.geometry("640x540");window.transient(root);window.grab_set()
        body=ttk.Frame(window,padding=16);body.pack(fill="both",expand=True)
        name=tk.StringVar();model=tk.StringVar();speaker=tk.StringVar(value="0")
        sample=tk.StringVar(value="Xin chào, đây là giọng đọc thử tiếng Việt.")
        notice=tk.StringVar(value="Đặt tên theo giọng bạn đã nghe thử; phần mềm không tự xác định vùng miền.")
        ttk.Label(body,text="Giọng đã lưu",style="Section.TLabel").pack(anchor="w")
        picker=ttk.Combobox(body,values=list(profiles),state="readonly");picker.pack(fill="x",pady=4)
        def entry(label,var):
            ttk.Label(body,text=label).pack(anchor="w",pady=(6,0))
            widget=tk.Entry(body,textvariable=var,bg=UI_COLORS["field"],fg=UI_COLORS["text"],insertbackground=UI_COLORS["text"],font=("Segoe UI",11))
            widget.pack(fill="x",ipady=5);return widget
        name_entry=entry("Tên giọng (ví dụ: Đinh – Nam Bắc)",name)
        def set_choice(choice):
            model.set(str(choice.model));speaker.set(str(choice.speaker))
            try:
                _,_,n=vietnamese_model(choice.model)
                speaker_box.configure(values=[str(k) for k in range(n)],state="readonly")
            except Exception:
                speaker_box.configure(values=[str(choice.speaker)],state="disabled")
                notice.set("Mô hình đã di chuyển hoặc không còn hợp lệ. Chọn lại mô hình.")
        def select_profile(*_):
            if picker.get() in profiles:
                name.set(picker.get());set_choice(profiles[picker.get()])
        picker.bind("<<ComboboxSelected>>",select_profile)
        row=ttk.Frame(body);row.pack(fill="x",pady=8)
        def choose_model():
            picked=filedialog.askopenfilename(parent=window,filetypes=[("Mô hình Piper","*.onnx")])
            if picked:
                try:
                    valid,_,_=vietnamese_model(picked);set_choice(LocalVoice(valid));notice.set("Đã chọn mô hình. Hãy nghe thử trước khi đặt tên.")
                except Exception as error:messagebox.showerror("Mô hình không hợp lệ",str(error),parent=window)
        model_button=ttk.Button(row,text="Chọn mô hình",command=choose_model);model_button.pack(side="left")
        ttk.Label(row,text="Mã giọng:").pack(side="left",padx=(10,4))
        speaker_box=ttk.Combobox(row,textvariable=speaker,values=["0"],state="disabled",width=6);speaker_box.pack(side="left")
        ttk.Label(body,textvariable=model,style="Muted.TLabel",wraplength=570).pack(anchor="w")
        def choice():
            return checked_voice(LocalVoice(Path(model.get()),int(speaker.get())))
        def refresh(selected=""):
            picker.configure(values=list(profiles))
            picker.set(selected if selected in profiles else "")
        def save_profile():
            nonlocal profiles
            try:
                n=clean_profile_name(name.get());v=choice()
                exists=any(k.casefold()==n.casefold() for k in load_voice_library(path))
                if exists and not messagebox.askyesno("Thay tên giọng","Cập nhật cấu hình đã lưu với tên này?",parent=window):return
                profiles=save_voice_profile(path,n,v,replace=exists);refresh(n)
                notice.set("Đã lưu tên giọng trên máy.")
            except Exception as error:messagebox.showerror("Không lưu được",str(error),parent=window)
        def delete_profile():
            nonlocal profiles
            n=picker.get()
            if n not in profiles:return
            if not messagebox.askyesno("Xóa tên giọng","Chỉ xóa tên đã lưu, không xóa mô hình. Tiếp tục?",parent=window):return
            try:
                profiles=remove_voice_profile(path,n);refresh();name.set("");model.set("");speaker.set("0")
                speaker_box.configure(state="disabled",values=["0"]);notice.set("Đã xóa tên giọng.")
            except Exception as error:messagebox.showerror("Không xóa được",str(error),parent=window)
        action_row=ttk.Frame(body);action_row.pack(fill="x",pady=6)
        save_button=ttk.Button(action_row,text="Lưu giọng",command=save_profile,style="Primary.TButton");save_button.pack(side="left")
        delete_button=ttk.Button(action_row,text="Xóa tên đã lưu",command=delete_profile);delete_button.pack(side="left",padx=8)
        sample_entry=entry("Câu đọc thử (tối đa 160 ký tự)",sample)
        preview_events=queue.Queue();preview_cancel=threading.Event();preview_worker=None;closing=False
        def start_preview():
            nonlocal preview_worker
            if preview_worker and preview_worker.is_alive():return
            try:
                v=choice();piper_command()
                sentence=sample.get()
                dest=filedialog.asksaveasfilename(parent=window,defaultextension=".wav",filetypes=[("WAV","*.wav")],initialfile="giong-doc-thu.wav")
                if not dest:return
                if os.path.lexists(dest):raise FileExistsError("Chọn tên WAV mới.")
            except Exception as error:messagebox.showerror("Không tạo được bản thử",str(error),parent=window);return
            preview_cancel.clear()
            for item in (picker,name_entry,model_button,speaker_box,save_button,delete_button,sample_entry,preview_button):item.configure(state="disabled")
            stop_preview.configure(state="normal");notice.set("Đang tạo giọng thử trên máy…")
            def task():
                try:preview_events.put((True,str(preview_voice(v,sentence,dest,preview_cancel))))
                except Exception as error:preview_events.put((False,str(error)))
            preview_worker=threading.Thread(target=task,daemon=True);preview_worker.start()
        def poll_preview():
            try:
                ok,value=preview_events.get_nowait()
                if closing:window.destroy();return
                for item in (name_entry,model_button,save_button,delete_button,sample_entry,preview_button):item.configure(state="normal")
                picker.configure(state="readonly");stop_preview.configure(state="disabled")
                if model.get():
                    try:set_choice(choice())
                    except Exception:pass
                if ok:
                    notice.set("Đã tạo WAV. Có thể mở nghe bằng trình phát âm thanh.")
                    if messagebox.askyesno("Bản đọc thử","Đã lưu WAV. Mở bằng trình phát âm thanh mặc định?",parent=window):
                        try:
                            if os.name=="nt":os.startfile(value)
                            elif shutil.which("xdg-open"):subprocess.Popen(["xdg-open",value],shell=False)
                            else:messagebox.showinfo("Tệp WAV",value,parent=window)
                        except OSError as error:messagebox.showerror("Không mở được WAV",str(error),parent=window)
                else:
                    notice.set("Không tạo được bản thử.");messagebox.showerror("Bản đọc thử",value,parent=window)
            except queue.Empty:pass
            window.after(100,poll_preview)
        def close_library():
            nonlocal closing
            if preview_worker and preview_worker.is_alive():
                closing=True;preview_cancel.set();notice.set("Đang dừng…")
            else:window.destroy()
        preview_row=ttk.Frame(body);preview_row.pack(fill="x",pady=8)
        preview_button=ttk.Button(preview_row,text="Tạo WAV nghe thử",command=start_preview);preview_button.pack(side="left")
        stop_preview=ttk.Button(preview_row,text="Dừng",command=preview_cancel.set,state="disabled");stop_preview.pack(side="left",padx=8)
        ttk.Label(body,textvariable=notice,style="Muted.TLabel",wraplength=570).pack(anchor="w")
        if smoke:
            window.update_idletasks();window.destroy();return
        window.protocol("WM_DELETE_WINDOW",close_library);window.after(100,poll_preview)
        if profiles:refresh(next(iter(profiles)));select_profile()
    library_button=ttk.Button(header,text="Thư viện giọng",command=open_voice_library)
    library_button.pack(side="right",padx=6)
    def voice_bridge():
        from voice_bridge_gui import open_voice_bridge
        def use_audio(path,_text):
            if dialogue:
                messagebox.showwarning("Lồng tiếng theo cảnh","Đã có lời thoại theo cảnh. Tệp đã lưu; bạn có thể nhập riêng vào một cảnh mà không mất thiết lập.",parent=root)
                return False
            if audio.get() and not messagebox.askyesno("Thay âm thanh","Thay âm thanh chính đang chọn bằng bản thu mới?",parent=root):return False
            audio.set(str(path));mute.set(True)
            set_status(f"Đã chọn giọng AI · nền gốc: {ambient_level.get()}%","success")
            return True
        open_voice_bridge(root,on_audio=use_audio,palette=UI_COLORS)
    def local_voice_bridge(*,multi=False):
        from local_voice_gui import open_local_voice
        from local_dialogue_gui import open_local_dialogue
        from local_voice_source import checked_srt_for_audio,file_signature
        from vietnamese_voice_bridge import checked_movie_take
        def use_audio(path,_text,*,srt=None):
            if multi and srt is None:raise ValueError("Hội thoại nhiều vai cần SRT theo lượt.")
            if dialogue:
                messagebox.showwarning("Lồng tiếng theo cảnh","Đã có lời thoại từng cảnh; không thay bằng bản thu chung.",parent=root);return False
            if srt and asr_model.get():
                messagebox.showwarning("Phụ đề","Bỏ Whisper trước khi dùng SRT của Voice AI.",parent=root);return False
            take=checked_movie_take(path,music_path.get())
            sub=checked_srt_for_audio(take,srt) if srt else None
            before=(audio.get(),subtitle_path.get(),asr_model.get(),music_path.get(),mute.get(),ambient_level.get(),voice_level.get(),dict(dialogue))
            stamp=file_signature(take);sub_stamp=file_signature(sub) if sub else None
            note="Dùng bản thu này làm lời thoại phim?\n"+take.name
            if audio.get():note+="\nThay bản âm thanh chính đang chọn."
            if sub:note+="\n"+("Thay SRT hiện tại bằng " if subtitle_path.get() else "Dùng SRT ")+sub.name
            elif subtitle_path.get():note+="\nGiữ SRT hiện tại; kiểm tra lại mốc thời gian."
            note+=f"\nGiữ mức nền gốc {ambient_level.get()}% và lời thoại {voice_level.get()}%."
            if not messagebox.askyesno("Voice AI nội bộ",note,parent=root):return False
            if before!=(audio.get(),subtitle_path.get(),asr_model.get(),music_path.get(),mute.get(),ambient_level.get(),voice_level.get(),dict(dialogue)):
                raise ValueError("Thiết lập phim đã đổi. Chọn lại bản thu.")
            if checked_movie_take(path,music_path.get())!=take or file_signature(take)!=stamp or (sub and (checked_srt_for_audio(take,srt)!=sub or file_signature(sub)!=sub_stamp)):
                raise ValueError("Bản thu hoặc SRT đã đổi. Chọn lại.")
            audio.set(str(take))
            if sub:subtitle_path.set(str(sub))
            mute.set(True);set_status("Đã chọn Voice AI nội bộ · giữ âm lượng đã chọn.","success")
            return True
        opener=open_local_dialogue if multi else open_local_voice
        opener(root,on_audio=use_audio,palette=UI_COLORS)
    lip_sync_settings = {}  # Remember only within this application session.
    def lip_sync_dialog():
        from lip_sync_gui import open_lip_sync
        clip=selected_clip()
        if clip is None and len(files)==1:clip=files[0]
        take=""
        if clip in dialogue:
            source,scene_text=dialogue[clip]
            if isinstance(scene_text,SceneDialogue):
                messagebox.showwarning("Khẩu hình nhiều vai","Chưa hỗ trợ gán khẩu hình riêng từng nhân vật trong cùng cảnh. Không đưa toàn bộ hội thoại vào một khuôn mặt.",parent=root);return
            if isinstance(source,Path):take=str(source)
        elif len(files)==1:
            take=audio.get()
        open_lip_sync(root,video=str(clip or ""),voice=take,settings=lip_sync_settings)
    def quick_voice():
        from quick_voice_gui import open_quick_voice
        try:
            clip=selected_clip()
            if clip is None and len(files)==1:clip=files[0]
            open_quick_voice(root,initial_video=clip)
        except Exception as error:messagebox.showerror("Thay giọng thoại nhanh",str(error),parent=root)
    quick_button=ttk.Button(panel,text="Thay giọng thoại nhanh…",style="Primary.TButton",command=quick_voice)
    quick_button.pack(fill="x",pady=(0,5))
    ttk.Label(panel,text="Chuyên sâu · Tạo lời thoại",style="Muted.TLabel").pack(anchor="w",pady=(0,3))
    voice_sources=ttk.Frame(panel);voice_sources.pack(fill="x",pady=(0,5))
    local_bridge_button=ttk.Button(voice_sources,text="Voice AI nội bộ",command=local_voice_bridge)
    local_bridge_button.pack(side="left")
    bridge_button=ttk.Button(voice_sources,text="Giọng AI v4.0",command=voice_bridge)
    bridge_button.pack(side="left",padx=6)
    dialogue_bridge_button=ttk.Button(voice_sources,text="Hội thoại nhiều vai",command=lambda:local_voice_bridge(multi=True))
    dialogue_bridge_button.pack(side="left")
    ai_row=ttk.Frame(panel);ai_row.pack(fill="x",pady=(0,5))
    lip_button=ttk.Button(ai_row,text="Khẩu hình AI",command=lip_sync_dialog)
    lip_button.pack(side="left",padx=(0,6))
    files = []
    dialogue = {}
    dialogue_label = tk.StringVar(value="Chưa có lời thoại")
    audio = tk.StringVar()
    music_path = tk.StringVar()
    music_name = tk.StringVar(value="Chưa chọn")
    music_volume = tk.IntVar(value=25)
    ambient_level = tk.IntVar(value=25)
    voice_level = tk.IntVar(value=100)
    subtitle_path=tk.StringVar()
    asr_model=tk.StringVar()
    asr_name=tk.StringVar(value="Chưa chọn")
    ratio = tk.StringVar(value="9:16")
    mute = tk.BooleanVar(value=True)
    reverse = tk.BooleanVar(value=False)
    manual_order=tk.BooleanVar(value=False)
    transition = tk.StringVar(value="Không")
    status = tk.StringVar(value="Chọn các clip video để bắt đầu.")
    events = queue.Queue()
    cancel = threading.Event()
    worker = None
    controls = [quick_button,planner_button,library_button,bridge_button,local_bridge_button,dialogue_bridge_button,lip_button]
    def quality_dialog(smoke=False):
        from quality_check import audit_project
        from quality_gui import open_quality
        snapshot=snapshot_project()
        checked_inputs=None
        def review(cancel):
            nonlocal checked_inputs
            from quality_lessons import append_reminders,lesson_path,load_lessons
            before=None
            try:before=command_input_manifest(snapshot)
            except (OSError,ValueError):pass
            report=audit_project(snapshot,engine=sys.modules[__name__],cancelled=cancel)
            if report.suggested_transition_ms is not None:
                try:
                    if before is None:raise ProjectVerificationError("Không đọc được trạng thái nguồn.")
                    verify_command_inputs(snapshot,before)
                except ProjectVerificationError as error:
                    report.suggested_transition_ms=None
                    report.add("warning","command_inputs",str(error)+" Hãy kiểm tra lại trước khi áp dụng gợi ý.")
                else:checked_inputs=before
            try:
                append_reminders(report,load_lessons(lesson_path()),bool(snapshot.audio or snapshot.dialogue or snapshot.music or not snapshot.mute))
            except (ValueError,OSError) as error:report.add("info","memory_unavailable","Không đọc được nhắc việc chất lượng: "+str(error))
            return report
        def apply_transition(parent,report):
            try:
                new_ms=approved_transition_update(snapshot,snapshot_project(),checked_inputs,report.suggested_transition_ms)
                label=next(k for k,v in TRANSITIONS.items() if v==new_ms)
                if not messagebox.askyesno("Áp dụng chuyển cảnh",
                    f"Đổi chuyển cảnh thành: {label}?\nChỉ đổi chuyển cảnh, không sửa nguồn. Mốc hình có thể đổi; cần kiểm tra lại lời thoại và SRT.",parent=parent):
                    return False
                approved_transition_update(snapshot,snapshot_project(),checked_inputs,new_ms)
                transition.set(label)
                set_status("Đã đổi chuyển cảnh. Hãy kiểm tra lại trước khi dựng.","success")
                return True
            except (ProjectVerificationError,OSError,ValueError) as error:
                messagebox.showwarning("Chưa áp dụng gợi ý",str(error),parent=parent)
                return False
        open_quality(root,UI_COLORS,review,smoke=smoke,on_apply_transition=apply_transition)
    quality_button=ttk.Button(ai_row,text="Kiểm tra",command=quality_dialog)
    quality_button.pack(side="left");controls.append(quality_button)
    last_experience=None
    def apply_experience(settings,parent):
        from production_memory import applicable_settings,settings_text
        updates,skipped=applicable_settings(settings,len(files))
        note="\nÁp dụng vào trình dựng chính đang mở. Chỉ thay tỷ lệ, chuyển cảnh và mức âm lượng đã lưu; không chọn/tắt nguồn âm thanh hoặc thay clip."
        if skipped:note+="\nGiữ nguyên chuyển cảnh hiện tại vì chỉ có một clip."
        if not messagebox.askyesno("Dùng kinh nghiệm",settings_text(settings)+note,parent=parent):return False
        ratio.set(updates["ratio"])
        if "transitionMs" in updates:
            transition.set(next(k for k,v in TRANSITIONS.items() if v==updates["transitionMs"]))
        for key,variable in (("ambientVolume",ambient_level),("voiceVolume",voice_level),("musicVolume",music_volume)):
            if key in updates:variable.set(updates[key])
        set_status("Đã nạp thiết lập kinh nghiệm. Không thay đổi tệp nguồn.","success")
        return True
    def experience_dialog(smoke=False):
        from production_memory import audio_context
        from production_memory_gui import open_production_memory
        context=audio_context(mute.get(),audio.get(),dialogue,music_path.get())
        open_production_memory(root,UI_COLORS,last_experience,context,apply_experience,smoke=smoke)
    experience_button=ttk.Button(ai_row,text="Kinh nghiệm",command=experience_dialog)
    experience_button.pack(side="left",padx=(6,0));controls.append(experience_button)
    project_name=tk.StringVar(value="Chưa lưu dự án")
    project_baseline=None
    last_timeline_edit=None
    project_display="Chưa lưu dự án"
    project_row=ttk.Frame(panel);project_row.pack(fill="x",pady=(0,5))
    def snapshot_project():
        def opt(value):return Path(value.get()) if value.get() else None
        return EditProject(tuple(files),ratio.get(),mute.get(),reverse.get(),TRANSITIONS[transition.get()],
            opt(audio),opt(subtitle_path),opt(music_path),music_volume.get(),opt(asr_model),dict(dialogue),ambient_level.get(),voice_level.get(),manual_order.get())
    def update_project_indicator():
        label=("• Chưa lưu thay đổi" if project_has_unsaved_changes(snapshot_project(),project_baseline)
               else project_display)
        if project_name.get()!=label:project_name.set(label)
    def save_project_ui(owner=None):
        owner=owner or root
        nonlocal project_baseline,project_display
        if not files:
            messagebox.showwarning("Chưa có clip","Chọn ít nhất một clip trước khi lưu dự án.",parent=owner);return False
        path=filedialog.asksaveasfilename(parent=owner,defaultextension=".cstudio.json",initialfile="Creative-Studio.cstudio.json",
            filetypes=[("Dự án Creative Studio","*.cstudio.json")])
        if not path:return False
        try:
            snapshot=snapshot_project()
            saved=save_edit_project(path,snapshot)
            project_baseline=snapshot;project_display="Bản lưu: "+saved.name
            update_project_indicator();set_status("Đã lưu thiết lập dự án: "+str(saved)+record_recent_project(saved),"success")
            return True
        except Exception as error:
            messagebox.showerror("Không lưu được dự án",str(error),parent=owner);return False
    def confirm_unsaved(owner=None):
        owner=owner or root
        return allow_project_replacement(snapshot_project(),project_baseline,
            lambda:messagebox.askyesnocancel("Dự án chưa lưu",
                "Thiết lập dựng phim đã thay đổi. Lưu một bản dự án mới trước khi tiếp tục?\n"
                "Có: lưu bản mới. Không: bỏ thay đổi chưa lưu. Hủy: giữ dự án đang mở.",parent=owner),
            lambda:save_project_ui(owner))
    def open_project_ui(path=None,*,owner=None,journal_guard=None):
        nonlocal project_baseline,project_display,last_timeline_edit
        owner=owner or root
        if path is None:
            path=choose_recent_project(owner,recent_projects_path())
            if path is None:return False
            if not path:path=filedialog.askopenfilename(parent=owner,filetypes=[("Dự án Creative Studio","*.cstudio.json")])
        if not path:return False
        def verify_journal():
            if journal_guard is None:return
            from comfy_bridge import MovieRecoveryProjectGuard
            from planning_workspace import PlanningDraftGuard
            if not isinstance(journal_guard,(MovieRecoveryProjectGuard,PlanningDraftGuard)) or journal_guard.verify()!=Path(path):
                raise ProjectVerificationError("Dự án không khớp nhật ký đã chọn.")
        if not messagebox.askyesno("Mở dự án","Chỉ mở dự án bạn tin cậy. Phần mềm sẽ kiểm tra đường dẫn tệp/mô hình trên máy, không chạy AI. Nếu hợp lệ, thay thiết lập đang mở?",parent=owner):return False
        recovered={}
        recovery_folders=[]
        while True:
            try:
                verify_journal()
                p=load_edit_project(path,recovery_folders=recovery_folders,recovered=recovered)
                verify_journal()
                break
            except MissingProjectMedia as error:
                if len(recovery_folders)>=MAX_RECOVERY_FOLDERS:
                    messagebox.showerror("Không phục hồi được",str(error)+"\nĐã chọn tối đa thư mục nguồn. Giữ nguyên dự án đang mở.",parent=owner);return False
                if not messagebox.askyesno("Thiếu tệp nguồn",str(error)+
                    f"\nChọn thêm thư mục chứa đúng tên tệp? ({len(recovery_folders)}/{MAX_RECOVERY_FOLDERS} thư mục đã chọn) Chỉ tìm trực tiếp trong thư mục đã chọn.",parent=owner):return False
                folder=filedialog.askdirectory(parent=owner,title="Chọn thêm thư mục nguồn mới")
                if not folder:return False
                try:canonical=project_path(Path(folder).expanduser().absolute())
                except (ValueError,OSError) as invalid:
                    messagebox.showerror("Không đọc được thư mục",str(invalid),parent=owner);return False
                if canonical in recovery_folders:
                    messagebox.showwarning("Đã chọn thư mục","Thư mục này đã được tìm. Hãy chọn thư mục khác chứa tệp còn thiếu.",parent=owner)
                    continue
                recovery_folders.append(canonical)
            except Exception as error:
                messagebox.showerror("Không mở được dự án (giữ nguyên thiết lập cũ)",str(error),parent=owner);return False
        if recovered:
            try:recovery_guard=command_input_manifest(p)
            except (OSError,ValueError) as error:
                messagebox.showerror("Không xác minh được nguồn phục hồi",str(error),parent=owner);return False
            description="Kiểm tra các đường dẫn thay thế bên dưới. Chỉ khớp tên tệp, chưa xác minh đúng nội dung nguồn cũ.\nCó thể kiểm tra kỹ thuật trước khi mở bản nháp; dữ liệu gốc không đổi. Lưu bản mới sau khi mở.\n\n"
            description+="\n\n".join(f"{old}\n→ {new}" for old,new in recovered.items())
            def review_recovery(cancel):
                verify_journal()
                report=audit_recovered_project(path,recovery_folders,p,recovered,recovery_guard,cancel)
                verify_journal()
                return report
            if not confirm_assembly_plan(owner,"Mở bản phục hồi",description,title="Xác nhận phục hồi nguồn",
                check_task=review_recovery,check_title="Kiểm tra nguồn phục hồi",allow_draft_open=True):return False
        if not confirm_unsaved(owner):return False
        try:
            verify_journal()
            if recovered:verify_recovered_project(path,recovery_folders,p,recovered,recovery_guard)
            elif journal_guard is not None and load_edit_project(path)!=p:
                raise ProjectVerificationError("Đường dẫn nguồn đã thay đổi trong lúc xác nhận; mở lại nhật ký.")
            verify_journal()
        except (RuntimeError,OSError,ValueError,TypeError) as error:
            messagebox.showerror("Nguồn phục hồi đã thay đổi",str(error),parent=owner);return False
        last_timeline_edit=None
        files[:]=p.clips;ratio.set(p.ratio);mute.set(p.mute);reverse.set(p.reverse);manual_order.set(p.manual_order)
        transition.set(next(k for k,v in TRANSITIONS.items() if v==p.transition_ms))
        audio.set(str(p.audio or ""));subtitle_path.set(str(p.subtitles or ""))
        music_path.set(str(p.music or ""));music_name.set(p.music.name if p.music else "Chưa chọn")
        music_volume.set(p.music_volume)
        ambient_level.set(p.ambient_volume)
        voice_level.set(p.voice_volume)
        asr_model.set(str(p.asr_model or ""));asr_name.set(p.asr_model.name if p.asr_model else "Chưa chọn")
        dialogue.clear();dialogue.update(p.dialogue);dialogue_label.set(f"Đã thiết lập {len(dialogue)} cảnh" if dialogue else "Chưa có lời thoại")
        project_baseline=None if recovered else snapshot_project()
        project_display="Đã mở: "+Path(path).name
        update_project_indicator();refresh()
        if recovered:set_status(f"Đã nối lại {len(recovered)} nguồn. Kiểm tra nội dung và lưu dự án mới trước khi đóng.","success")
        elif journal_guard is not None:
            set_status(f"Đã mở dự án phục hồi: {len(files)} clip. Dùng Xuất dự án đang mở để kiểm tra và xuất; kết quả lịch sử không cấp phép xuất."+record_recent_project(path),"success")
        else:set_status(f"Đã mở dự án: {len(files)} clip. Kiểm tra thiết lập rồi xuất MP4."+record_recent_project(path),"success")
        return True
    open_project_button=ttk.Button(project_row,text="Mở dự án",command=open_project_ui);open_project_button.pack(side="left")
    save_project_button=ttk.Button(project_row,text="Lưu dự án mới",command=save_project_ui);save_project_button.pack(side="left",padx=6)
    project_label=ttk.Label(project_row,textvariable=project_name,style="Muted.TLabel",width=1)
    project_label.pack(side="left",fill="x",expand=True,padx=6)
    def postflight_dialog(smoke=False):
        from postflight import audit_export
        from quality_gui import open_quality
        if smoke:
            open_quality(root,UI_COLORS,lambda cancel:None,smoke=True,title="Kiểm tra phim sau xuất");return
        options={"parent":root,"title":"Chọn MP4 để kiểm tra sau xuất","filetypes":[("MP4","*.mp4")]}
        if last_movie is not None and last_movie.is_file():
            options.update(initialdir=str(last_movie.parent),initialfile=last_movie.name)
        selected=filedialog.askopenfilename(**options)
        if not selected:return
        baseline={}
        try:
            if last_movie is not None and last_review is not None and Path(selected).resolve()==last_movie.resolve():
                baseline=dict(last_review)
        except OSError:pass
        open_quality(root,UI_COLORS,lambda cancel:audit_export(selected,engine=sys.modules[__name__],cancelled=cancel,**baseline),
                     title="Kiểm tra phim sau xuất")
    postflight_button=ttk.Button(project_row,text="Kiểm tra MP4",command=postflight_dialog)
    postflight_button.pack(side="left",before=project_label,padx=(0,4))
    controls.extend([open_project_button,save_project_button,postflight_button])
    list_heading = tk.StringVar(value="0 clip · Xem danh sách")
    list_open=tk.BooleanVar(value=False)
    def update_list_label():
        list_heading.set(f"{len(files)} clip · "+("Thu gọn" if list_open.get() else "Xem danh sách"))
    def toggle_list():
        list_open.set(not list_open.get())
        if list_open.get():list_frame.pack(fill="x",pady=(4,6),before=clip_actions)
        else:list_frame.pack_forget()
        update_list_label()
    ttk.Button(panel,textvariable=list_heading,command=toggle_list).pack(anchor="w")
    list_frame = ttk.Frame(panel)
    order_row=ttk.Frame(list_frame);order_row.pack(side="bottom",fill="x",pady=(4,0))
    order_label=tk.StringVar(value="Theo tên")
    c=UI_COLORS
    listbox=tk.Listbox(list_frame,height=4,exportselection=False,bg=c["field"],fg=c["text"],selectbackground=c["selection"],
                      selectforeground=c["text"],highlightbackground=c["border"],highlightcolor=c["primary"],
                      highlightthickness=1,borderwidth=0,activestyle="dotbox",font=("Segoe UI",11))
    scrollbar=ttk.Scrollbar(list_frame,orient="vertical",command=listbox.yview)
    listbox.configure(yscrollcommand=scrollbar.set)
    listbox.pack(side="left",fill="both",expand=True)
    scrollbar.pack(side="right",fill="y")
    display_paths=[]
    def selected_clip():
        selection=listbox.curselection()
        return display_paths[selection[0]] if selection and selection[0]<len(display_paths) else None
    def play_selected():
        path=selected_clip()
        if path is None:
            messagebox.showwarning("Chưa chọn cảnh","Chọn một clip trong danh sách.",parent=root);return
        try:open_local_video(path)
        except Exception as error:messagebox.showerror("Không mở được video",str(error),parent=root)
    def play_last():
        if last_movie is None:return
        try:open_local_video(last_movie)
        except Exception as error:messagebox.showerror("Không mở được phim",str(error),parent=root)
    def launch_preview():
        nonlocal preview_busy,preview_pending,preview_thread
        if preview_busy or preview_pending is None or (worker and worker.is_alive()):return
        path=preview_pending;preview_pending=None;preview_busy=True
        def task():
            try:preview_events.put((path,clip_preview(path),None))
            except Exception as error:preview_events.put((path,None,str(error)))
        preview_thread=threading.Thread(target=task,daemon=True);preview_thread.start()
    def request_preview(*_):
        nonlocal preview_current,preview_pending
        path=selected_clip();preview_current=path;preview_pending=None
        preview_image.configure(image="",text="Chưa có hình xem trước");preview_image.image=None
        preview_name.set(path.name if path else "Chưa chọn video")
        preview_info.set("Đang đọc ảnh đầu cảnh…" if path else "Chọn một clip trong danh sách.")
        if path:
            preview_pending=path
            launch_preview()
    def poll_preview():
        nonlocal preview_busy
        try:
            while True:
                path,result,error=preview_events.get_nowait();preview_busy=False
                if path!=preview_current:continue
                if error:preview_info.set("Không xem được ảnh. Có thể thử mở clip bằng trình phát.");continue
                png,width,height,duration=result
                try:
                    photo=tk.PhotoImage(data=png,format="png")
                    preview_image.configure(image=photo,text="");preview_image.image=photo
                    preview_info.set(f"{width} × {height} · {duration:.1f} giây · ảnh đầu cảnh")
                except tk.TclError:preview_info.set("Không hiển thị được ảnh PNG.")
        except queue.Empty:pass
        launch_preview()
    playback_row=ttk.Frame(preview_panel)
    playback_row.pack(fill="x",pady=(4,0))
    ttk.Button(playback_row,text="Phát clip gốc",command=play_selected).pack(side="left",padx=(0,6))
    output_button=ttk.Button(playback_row,text="Mở phim vừa xuất",state="disabled",command=play_last)
    output_button.pack(side="left")
    listbox.bind("<<ListboxSelect>>",request_preview)
    def refresh(selected_path=None):
        display_paths[:]=ordered_inputs(files,reverse.get(),preserve_order=manual_order.get()) if files else []
        listbox.delete(0, tk.END)
        for i,p in enumerate(display_paths,1):listbox.insert(tk.END,f"{i:02}. {p.name}")
        update_list_label()
        order_label.set("Tùy chỉnh" if manual_order.get() else "Theo tên")
        if display_paths:
            i=display_paths.index(selected_path) if selected_path in display_paths else 0
            listbox.selection_set(i);listbox.see(i)
        request_preview()
    def move_selected(step):
        path=selected_clip()
        if path is None:return
        ordered=move_clip_order(display_paths,display_paths.index(path),step)
        if ordered==display_paths:return
        files[:]=ordered;manual_order.set(True);reverse.set(False)
        refresh(path)
        set_status("Đã đổi thứ tự cảnh. Kiểm tra mốc âm thanh và phụ đề.", "success")
    def sort_by_name():
        current=selected_clip()
        files[:]=ordered_inputs(files) if files else []
        manual_order.set(False);reverse.set(False);refresh(current)
    for label,callback in (("↑ Lên",lambda:move_selected(-1)),("↓ Xuống",lambda:move_selected(1)),("Theo tên",sort_by_name)):
        button=ttk.Button(order_row,text=label,command=callback)
        button.pack(side="left",padx=(0,4));controls.append(button)
    ttk.Label(order_row,textvariable=order_label,style="Muted.TLabel").pack(side="left",padx=4)
    def update_selection(incoming,mode):
        nonlocal last_timeline_edit
        try:
            selected,kept,lost=update_clip_selection(files,incoming,dialogue,mode,preserve_order=manual_order.get())
            if lost and not messagebox.askyesno("Bỏ lời thoại",
                f"{lost} cảnh bị bỏ khỏi danh sách sẽ mất thiết lập lời thoại. Các cảnh còn lại giữ nguyên. Tiếp tục?",parent=root):
                return
            if mode=="replace" or selected!=files:last_timeline_edit=None
            files[:]=selected
            if mode=="replace" or not files:manual_order.set(False)
            dialogue.clear();dialogue.update(kept)
            dialogue_label.set(f"Đã thiết lập {len(dialogue)} cảnh" if dialogue else "Chưa có lời thoại")
            refresh()
            set_status(f"Đã chọn {len(files)} clip. Không thay đổi tệp nguồn.", "success")
        except (OSError,ValueError) as error:
            messagebox.showerror("Không thể cập nhật clip",str(error),parent=root)
    def choose(mode="replace"):
        picked=filedialog.askopenfilenames(parent=root,filetypes=[("Video","*.mp4 *.webm *.mov *.mkv")])
        if picked:update_selection(picked,mode)
    def choose_folder():
        folder=filedialog.askdirectory(parent=root,title="Chọn thư mục chứa clip")
        if not folder:return
        try:
            picked=clips_from_folder(folder,reverse=reverse.get())
        except (OSError,ValueError) as error:
            messagebox.showerror("Không nhập được thư mục",str(error),parent=root);return
        description=(f"Thư mục: {folder}\n"+"\n"
            f"Thay danh sách hiện tại bằng {len(picked)} clip, theo tên "
            +("giảm dần." if reverse.get() else "tăng dần.")
            +"\nKhông tìm thư mục con, không nhập liên kết tượng trưng hoặc tệp bắt đầu bằng dấu chấm."
            +"\nKiểm tra danh sách; có thể có phim đã xuất trước đó trong cùng thư mục.\n\n"
            +"\n".join(f"{i:02}. {path.name}" for i,path in enumerate(picked,1)))
        if confirm_assembly_plan(root,"Nhập thư mục",description,title="Xác nhận danh sách clip"):
            update_selection(picked,"replace")

    def remove_selected():
        if not list_open.get():
            toggle_list()
            set_status("Chọn clip cần bỏ khỏi dự án, rồi bấm Bỏ clip.")
            return
        path=selected_clip()
        if path is None:
            messagebox.showwarning("Chưa chọn cảnh","Chọn một clip trong danh sách.",parent=root);return
        if messagebox.askyesno("Bỏ clip khỏi dự án",
            f"Bỏ {path.name} khỏi danh sách dựng? Tệp gốc không bị xóa.",parent=root):
            update_selection([path],"remove")
    clip_actions=ttk.Frame(panel);clip_actions.pack(fill="x")
    add=ttk.Button(clip_actions,text="Chọn clip",command=choose)
    add.pack(side="left")
    folder_button=ttk.Button(clip_actions,text="Thư mục",command=choose_folder)
    folder_button.pack(side="left",padx=(4,0))
    append_button=ttk.Button(clip_actions,text="Thêm clip",command=lambda:choose("add"))
    append_button.pack(side="left",padx=(4,0))
    remove_button=ttk.Button(clip_actions,text="Bỏ clip",command=remove_selected)
    remove_button.pack(side="left",padx=(4,0))
    play_button=ttk.Button(clip_actions,text="Phát clip",command=play_selected)
    play_button.pack(side="left",padx=(4,0))
    controls.extend([add,folder_button,append_button,remove_button,play_button])
    opts = ttk.Frame(panel)
    opts.pack(fill="x", pady=4)
    ttk.Label(opts, text="Tỷ lệ:").pack(side="left")
    sizes = ttk.Combobox(opts, textvariable=ratio, values=list(RATIOS), state="readonly", width=8)
    sizes.pack(side="left", padx=6)
    controls.append(sizes)
    rev = ttk.Checkbutton(opts, text="Thứ tự đảo ngược", variable=reverse, command=refresh)
    rev.pack(side="left", padx=8)
    controls.append(rev)
    fade_row=ttk.Frame(panel);fade_row.pack(fill="x",pady=(0,4))
    ttk.Label(fade_row,text="Chuyển cảnh:").pack(side="left")
    fades=ttk.Combobox(fade_row,textvariable=transition,values=list(TRANSITIONS),state="readonly",width=22)
    fades.pack(side="left",padx=6);controls.append(fades)
    ttk.Label(fade_row,text="Mờ chồng rút ngắn phim.",style="Muted.TLabel").pack(side="left")
    original_row=ttk.Frame(panel);original_row.pack(fill="x",pady=(0,3))
    mic = ttk.Checkbutton(original_row, text="Tắt gốc (không thoại)", variable=mute)
    mic.pack(side="left")
    controls.append(mic)
    def volume_slider(parent,variable,label,length=120):
        group=ttk.Frame(parent);group.pack(side="right",padx=(4,0))
        ttk.Label(group,text=label).pack(side="left",padx=(0,3))
        readout=tk.StringVar()
        def update(*_):readout.set(f"{variable.get()}%")
        variable.trace_add("write",update);update()
        ttk.Label(group,textvariable=readout,width=5,anchor="e").pack(side="right")
        slider=tk.Scale(group,from_=0,to=100,resolution=1,orient="horizontal",variable=variable,
                        length=length,width=9,sliderlength=16,showvalue=False,takefocus=True,
                        bg=UI_COLORS["bg"],fg=UI_COLORS["text"],troughcolor=UI_COLORS["field"],
                        activebackground=UI_COLORS["primary"],highlightbackground=UI_COLORS["bg"],
                        highlightcolor=UI_COLORS["primary"],highlightthickness=1,borderwidth=0)
        slider.pack(side="left");controls.append(slider)
        return slider,readout
    ambient_slider,ambient_readout=volume_slider(original_row,ambient_level,"Nền gốc",120)
    def pick_audio():
        picked = filedialog.askopenfilename(filetypes=[("Âm thanh", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg")])
        if picked:
            audio.set(picked)
    row = ttk.Frame(panel)
    row.pack(fill="x", pady=4)
    sound_button = ttk.Button(row, text="Thay âm thanh", width=19, command=pick_audio)
    sound_button.pack(side="left")
    controls.append(sound_button)
    def filename_label(variable):
        shown=tk.StringVar()
        def sync(*_):shown.set(Path(variable.get()).name if variable.get() else "Chưa chọn")
        variable.trace_add("write",sync);sync()
        return shown
    audio_name=filename_label(audio)
    clear = ttk.Button(row, text="Bỏ", width=4, command=lambda: audio.set(""))
    clear.pack(side="right")
    voice_slider,voice_readout=volume_slider(row,voice_level,"Lời thoại",90)
    ttk.Label(row,textvariable=audio_name,width=1,style="Muted.TLabel").pack(side="left",fill="x",expand=True,padx=6)
    controls.append(clear)
    subtitle_row=ttk.Frame(panel);subtitle_row.pack(fill="x",pady=(4,0))
    def pick_subtitles():
        if asr_model.get():
            messagebox.showwarning("Chọn một kiểu phụ đề","Bỏ phụ đề tự động trước khi chọn SRT.");return
        picked=filedialog.askopenfilename(filetypes=[("Phụ đề SRT","*.srt")])
        if picked:
            try:read_subtitles(picked);subtitle_path.set(picked)
            except Exception as error:messagebox.showerror("Phụ đề không hợp lệ",str(error))
    sub_button=ttk.Button(subtitle_row,text="Chọn phụ đề SRT",width=19,command=pick_subtitles);sub_button.pack(side="left")
    subtitle_name=filename_label(subtitle_path)
    sub_clear=ttk.Button(subtitle_row,text="Bỏ",width=4,command=lambda:subtitle_path.set(""));sub_clear.pack(side="right")
    ttk.Label(subtitle_row,textvariable=subtitle_name,width=1,style="Muted.TLabel").pack(side="left",fill="x",expand=True,padx=6)
    controls.extend([sub_button,sub_clear])
    asr_row=ttk.Frame(panel);asr_row.pack(fill="x",pady=(4,0))
    def choose_asr():
        path=filedialog.askdirectory(title="Chọn thư mục mô hình Whisper đa ngôn ngữ trên máy")
        if not path:return
        try:
            model=checked_asr_model(path);asr_worker_command()
            if subtitle_path.get() or dialogue:
                messagebox.showwarning("Chọn một kiểu phụ đề","Bỏ SRT và lời thoại theo cảnh trước khi bật nhận dạng.");return
            if mute.get() and not audio.get():
                if not messagebox.askyesno("Cần tiếng nói","Giữ âm thanh gốc để nhận dạng tiếng Việt?"):return
                mute.set(False)
            asr_model.set(str(model));asr_name.set(model.name)
        except Exception as error:messagebox.showerror("Whisper chưa sẵn sàng",str(error))
    def clear_asr():
        asr_model.set("");asr_name.set("Chưa chọn")
    asr_button=ttk.Button(asr_row,text="Phụ đề tự động",width=19,command=choose_asr);asr_button.pack(side="left")
    asr_clear=ttk.Button(asr_row,text="Bỏ",width=4,command=clear_asr);asr_clear.pack(side="right")
    ttk.Label(asr_row,text="Whisper:",style="Muted.TLabel").pack(side="left",padx=(6,2))
    ttk.Label(asr_row,textvariable=asr_name,width=1,style="Muted.TLabel").pack(side="left",fill="x",expand=True)
    controls.extend([asr_button,asr_clear])
    def edit_dialogue():
        if not files:
            messagebox.showwarning("Chưa có clip","Chọn clip video trước.");return
        window=tk.Toplevel(root);window.title("Lồng tiếng và phụ đề theo cảnh")
        window.geometry("720x580");window.transient(root);window.grab_set()
        body=ttk.Frame(window,padding=16);body.pack(fill="both",expand=True)
        working=dict(dialogue)
        paths=ordered_inputs(files,reverse.get(),preserve_order=manual_order.get())
        labels=[f"{i+1}. {p.name}" for i,p in enumerate(paths)]
        selected=tk.StringVar(value=labels[0])
        voice=tk.StringVar();line=tk.StringVar();count=tk.StringVar();speaker=tk.StringVar(value="0")
        timed_caption=None
        ttk.Label(body,text="Chọn cảnh, giọng đọc và lời thoại tương ứng.",style="Section.TLabel",wraplength=570).pack(anchor="w")
        ttk.Label(body,text="Chọn Voice AI nội bộ, Giọng AI v4.0, Piper hoặc bản thu. Lưu từng cảnh; tiếng nền gốc theo mức đã chọn ở màn hình chính.",wraplength=570,style="Muted.TLabel").pack(anchor="w",pady=6)
        combo=ttk.Combobox(body,textvariable=selected,values=labels,state="readonly");combo.pack(fill="x")
        def current():return paths[labels.index(selected.get())]
        def show_choice(v,t):
            nonlocal timed_caption
            timed_caption=t if isinstance(t,SceneDialogue) else None
            line.set(f"{len(t.cues)} mốc phụ đề · {t.end_ms/1000:.2f}s (bản thu nhiều vai)" if timed_caption else t)
            entry.configure(state="readonly" if timed_caption else "normal")
            if isinstance(v,LocalVoice):
                voice.set(str(v.model));speaker.set(str(v.speaker))
                try:
                    _,_,n=vietnamese_model(v.model)
                    speaker_box.configure(values=[str(k) for k in range(n)],state="readonly")
                except Exception:
                    speaker_box.configure(state="disabled")
            else:
                voice.set(str(v));speaker.set("0");speaker_box.configure(state="disabled",values=["0"])
        def draft():
            v=voice.get()
            return (LocalVoice(Path(v),int(speaker.get())) if Path(v).suffix.lower()==".onnx" else v,timed_caption if timed_caption else line.get())
        def comparable(v,t):
            return (v if isinstance(v,LocalVoice) else str(v),t)
        def load_scene(*_):
            v,t=working.get(current(),("",""));show_choice(v,t)
            count.set(f"Đã thiết lập {len(working)}/{len(paths)} cảnh")
        previous=[labels[0]]
        def scene_changed(*_):
            old=paths[labels.index(previous[0])]
            before=working.get(old,("",""))
            if draft()!=comparable(*before):
                if not messagebox.askyesno("Chưa lưu cảnh","Bỏ thay đổi chưa lưu của cảnh trước?",parent=window):
                    selected.set(previous[0]);return
            previous[0]=selected.get();load_scene()
        combo.bind("<<ComboboxSelected>>",scene_changed)
        def pick_voice():
            path=filedialog.askopenfilename(parent=window,filetypes=[("Âm thanh","*.mp3 *.wav *.m4a *.aac *.flac *.ogg")])
            if path:show_choice(path,"" if timed_caption else line.get())
        def pick_model():
            path=filedialog.askopenfilename(parent=window,filetypes=[("Mô hình Piper","*.onnx")])
            if not path:return
            try:
                model,_,_=vietnamese_model(path);piper_command();show_choice(LocalVoice(model),"" if timed_caption else line.get())
            except Exception as error:messagebox.showerror("Giọng cục bộ chưa sẵn sàng",str(error),parent=window)
        def pick_external_voice():
            from voice_bridge_gui import open_voice_bridge
            target=current()
            def use_take(path,text):
                # The child is modal; still verify the selected clip before changing its draft.
                if current()!=target:raise ValueError("Cảnh đã thay đổi. Chọn lại cảnh cần lồng tiếng.")
                validated=validate_dialogue(paths,{target:(path,text)})[target]
                show_choice(*validated)
                return True
            open_voice_bridge(window,on_audio=use_take,initial_text="" if timed_caption else line.get(),scene=True,palette=UI_COLORS)
        def pick_local_voice():
            from local_voice_gui import open_local_voice
            from local_voice_source import file_signature
            target=current();before=draft()
            def use_take(path,text):
                if current()!=target or draft()!=before:raise ValueError("Cảnh hoặc bản nháp đã đổi. Chọn lại.")
                validated=validate_dialogue(paths,{target:(path,text)})[target]
                stamp=file_signature(path)
                if not messagebox.askyesno("Voice AI nội bộ","Gán bản thu vào cảnh đang chọn? Bấm Lưu cảnh để giữ thiết lập.",parent=window):return False
                if current()!=target or draft()!=before or file_signature(path)!=stamp:
                    raise ValueError("Cảnh hoặc bản thu đã đổi. Chọn lại.")
                show_choice(*validated)
                return True
            from local_dialogue_source import scene_dialogue_budget
            budget=None
            try:budget=scene_dialogue_budget(target,paths.index(target),len(paths),TRANSITIONS[transition.get()])
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):pass
            open_local_voice(window,on_audio=use_take,initial_text="" if timed_caption else line.get(),scene=True,palette=UI_COLORS,scene_budget=budget)
        def pick_scene_dialogue():
            from local_dialogue_gui import open_local_dialogue
            from scene_dialogue import from_srt
            from quality_check import duration as media_duration
            from local_voice_source import file_signature
            target=current();before=draft();settings=(reverse.get(),manual_order.get(),transition.get())
            def use_take(path,_text,*,srt=None):
                if srt is None:raise ValueError("Thiếu SRT hội thoại.")
                if current()!=target or draft()!=before or (reverse.get(),manual_order.get(),transition.get())!=settings:
                    raise ValueError("Cảnh hoặc thiết lập đã đổi. Chọn lại.")
                timed=from_srt(path,srt)
                checked=validate_dialogue(paths,{target:(path,timed)})[target]
                stamps=(file_signature(path),file_signature(srt),file_signature(target))
                ffprobe=executable("ffprobe")
                vid=probe(target,ffprobe);rec=probe(path,ffprobe)
                length=media_duration(next(x for x in rec["streams"] if x.get("codec_type")=="audio"),rec)
                clip_len=media_duration(next(x for x in vid["streams"] if x.get("codec_type")=="video" and not x.get("disposition",{}).get("attached_pic")),vid)
                if length is None or clip_len is None:raise ValueError("Chưa xác định được thời lượng cảnh/bản thu.")
                index=paths.index(target);fade=TRANSITIONS[settings[2]]/1000
                available=clip_len-fade*((index>0)+(index<len(paths)-1))
                if length>available+.033:raise ValueError(f"Bản thu {length:.2f}s dài hơn phần cảnh {available:.2f}s. Rút ngắn hội thoại hoặc giảm chuyển cảnh.")
                timed.check_duration(round(length*1000),round(available*1000))
                if not messagebox.askyesno("Hội thoại theo cảnh",f"Gán {len(timed.cues)} lượt thoại vào cảnh {index+1}?\nBản thu {length:.2f}s / phần cảnh {available:.2f}s.\nLời thoại cũ của cảnh sẽ được thay khi áp dụng.",parent=window):return False
                if current()!=target or draft()!=before or (reverse.get(),manual_order.get(),transition.get())!=settings or stamps!=(file_signature(path),file_signature(srt),file_signature(target)) or from_srt(path,srt)!=timed:
                    raise ValueError("Cảnh hoặc bản thu đã đổi. Chọn lại.")
                show_choice(*checked)
                return True
            from local_dialogue_source import scene_dialogue_budget,make_scene_preview
            scene_index=paths.index(target);fade_ms=TRANSITIONS[settings[2]]
            budget=None;preview_spec=None
            try:
                budget=scene_dialogue_budget(target,scene_index,len(paths),fade_ms)
                if budget is not None:preview_spec=make_scene_preview(target,scene_index,len(paths),fade_ms,ratio.get(),ambient_level.get(),voice_level.get())
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):pass
            open_local_dialogue(window,on_audio=use_take,palette=UI_COLORS,scene=True,scene_budget=budget,scene_preview=preview_spec)
        voice_row=ttk.Frame(body);voice_row.pack(fill="x",pady=(8,0))
        ttk.Button(voice_row,text="Chọn bản thu",command=pick_voice).pack(side="left")
        ttk.Button(voice_row,text="Piper",command=pick_model).pack(side="left",padx=6)
        ttk.Button(voice_row,text="Giọng AI v4.0",command=pick_external_voice).pack(side="left",padx=(0,6))
        ttk.Button(voice_row,text="Voice AI nội bộ",command=pick_local_voice).pack(side="left",padx=(0,6))
        multi_row=ttk.Frame(body);multi_row.pack(fill="x",pady=(6,0))
        ttk.Button(multi_row,text="Hội thoại nhiều vai cho cảnh…",command=pick_scene_dialogue).pack(side="left")
        saved_row=ttk.Frame(body);saved_row.pack(fill="x",pady=(8,0))
        ttk.Label(saved_row,text="Mã Piper:").pack(side="right")
        speaker_box=ttk.Combobox(saved_row,textvariable=speaker,values=["0"],state="disabled",width=5)
        speaker_box.pack(side="right",padx=6)
        saved=tk.StringVar()
        try:
            profiles=load_voice_library(voice_library_path())
        except Exception as error:
            profiles={};messagebox.showwarning("Thư viện giọng",str(error),parent=window)
        saved_box=ttk.Combobox(saved_row,textvariable=saved,values=list(profiles),state="readonly",width=28)
        saved_box.pack(side="left",padx=(0,6))
        def use_saved():
            if saved.get() not in profiles:return
            try:show_choice(checked_voice(profiles[saved.get()]),"" if timed_caption else line.get())
            except Exception as error:messagebox.showerror("Giọng đã lưu không hợp lệ",str(error),parent=window)
        ttk.Button(saved_row,text="Dùng giọng đã lưu",command=use_saved).pack(side="left")
        ttk.Label(body,textvariable=voice,wraplength=570).pack(anchor="w")
        ttk.Label(body,text="Lời thoại một vai (tối đa 160 ký tự) hoặc mốc hội thoại nhiều vai đã gán",wraplength=570).pack(anchor="w",pady=(8,0))
        entry=tk.Entry(body,textvariable=line,bg=c["field"],fg=c["text"],insertbackground=c["text"],font=("Segoe UI",11));entry.pack(fill="x",ipady=6)
        def store_scene():
            try:
                working.update(validate_dialogue(paths,{current():draft()}));load_scene()
            except Exception as error:messagebox.showerror("Lời thoại chưa hợp lệ",str(error),parent=window)
        def batch_dialogue():
            if draft()!=comparable(*working.get(current(),("",""))):
                messagebox.showwarning("Chưa lưu cảnh","Bấm Lưu cảnh này trước khi nhập hàng loạt.",parent=window);return
            folder=filedialog.askdirectory(parent=window,title="Chọn thư mục bản thu và TXT cùng tên clip")
            if not folder:return
            try:new,missing=match_dialogue_folder(paths,folder,working)
            except (OSError,ValueError) as error:
                messagebox.showerror("Không nhập được lời thoại",str(error),parent=window);return
            if not new:
                messagebox.showinfo("Không có cặp mới","Không tìm thấy cặp âm thanh + TXT cùng tên clip chưa có lời thoại.",parent=window);return
            description=(f"Thêm {len(new)} cảnh; giữ nguyên {len(working)} cảnh đã thiết lập; "
                f"bỏ qua {len(missing)} cảnh thiếu cặp.\nKiểm tra nội dung bản thu và TXT: phần mềm chỉ đối chiếu tên, chưa nhận dạng tiếng nói.\n\n"
                +"\n\n".join(f"{clip.name} → {voice.name}\n{line}" for clip,(voice,line) in new.items()))
            if missing:description+="\n\nThiếu cặp:\n"+"\n".join(clip.name for clip in missing)
            try:confirmed=confirm_assembly_plan(window,"Nhập lời thoại",description,title="Xác nhận lời thoại hàng loạt")
            finally:window.grab_set()
            if confirmed:
                working.update(new);load_scene()

        def remove_scene():
            working.pop(current(),None);load_scene()
        def apply_dialogue():
            before=working.get(current(),("",""))
            if draft()!=comparable(*before):
                try:
                    working.update(validate_dialogue(paths,{current():draft()}))
                except Exception as error:
                    messagebox.showerror("Lời thoại chưa hợp lệ",str(error),parent=window);return
            if working and asr_model.get():
                messagebox.showwarning("Chọn một kiểu phụ đề","Bỏ phụ đề tự động trước khi áp dụng lời thoại theo cảnh.",parent=window);return
            if working and (audio.get() or subtitle_path.get() or not mute.get()):
                if not messagebox.askyesno("Thay âm thanh và phụ đề","Bỏ MP3/SRT chung và dùng lời thoại theo cảnh? Tiếng nền gốc theo mức đã chọn.",parent=window):return
            if working:
                audio.set("");subtitle_path.set("");mute.set(True)
            dialogue.clear();dialogue.update(working);dialogue_label.set(f"Đã thiết lập {len(dialogue)} cảnh" if dialogue else "Chưa có lời thoại");window.destroy()
        actions=ttk.Frame(body);actions.pack(fill="x",pady=8)
        ttk.Button(actions,text="Lưu cảnh này",command=store_scene).pack(side="left")
        ttk.Button(actions,text="Bỏ lời thoại cảnh",command=remove_scene).pack(side="left",padx=6)
        ttk.Button(actions,text="Nhập thư mục",command=batch_dialogue).pack(side="left")
        ttk.Label(body,textvariable=count).pack(anchor="w")
        ttk.Button(body,text="Áp dụng",command=apply_dialogue,style="Primary.TButton").pack(anchor="e",pady=6)
        load_scene()
    dialogue_row=ttk.Frame(panel);dialogue_row.pack(fill="x",pady=(4,0))
    dialogue_button=ttk.Button(dialogue_row,text="Lồng tiếng theo cảnh",width=19,command=edit_dialogue);dialogue_button.pack(side="left")
    def clear_dialogue():
        dialogue.clear();dialogue_label.set("Chưa có lời thoại")
    dialogue_clear=ttk.Button(dialogue_row,text="Bỏ",width=4,command=clear_dialogue);dialogue_clear.pack(side="right")
    ttk.Label(dialogue_row,textvariable=dialogue_label,width=1,style="Muted.TLabel").pack(side="left",fill="x",expand=True,padx=6)
    controls.extend([dialogue_button,dialogue_clear])
    music_row=ttk.Frame(panel);music_row.pack(fill="x",pady=(4,0))
    def pick_music():
        path=filedialog.askopenfilename(filetypes=[("Âm thanh","*.mp3 *.wav *.m4a *.aac *.flac *.ogg")])
        if path:
            music_path.set(path);music_name.set(Path(path).name)
    def clear_music():
        music_path.set("");music_name.set("Chưa chọn")
    music_button=ttk.Button(music_row,text="Chọn nhạc nền",width=19,command=pick_music);music_button.pack(side="left")
    music_clear=ttk.Button(music_row,text="Bỏ",width=4,command=clear_music);music_clear.pack(side="right")
    music_slider,music_readout=volume_slider(music_row,music_volume,"Âm lượng",90)
    ttk.Label(music_row,textvariable=music_name,width=1,style="Muted.TLabel").pack(side="left",fill="x",expand=True,padx=6)
    controls.extend([music_button,music_clear])
    def start(plan=None, *, preview=False, dialogue_override=None,media_override=None,output_override=None,command_source=None,input_guard=None,initial_output_name="Creative-Studio.mp4",resume_receipt=None,resume_evidence=None,expected_editor=None,planning_check=None,forbidden_output=None):
        nonlocal worker
        if worker and worker.is_alive():return
        if expected_editor is not None and snapshot_project()!=expected_editor:
            messagebox.showwarning("Dự án đã thay đổi","Kiểm tra lại dự án đang mở trước khi xuất.",parent=root);return
        source=command_source if command_source is not None else snapshot_project()
        selected_files=list(source.clips)
        if not selected_files:
            messagebox.showwarning("Chưa có clip", "Hãy chọn clip trước.")
            return
        fade_ms=plan.transition_ms if plan else source.transition_ms
        if fade_ms and len(selected_files)<2:
            messagebox.showwarning("Chuyển cảnh","Cần ít nhất 2 clip.");return
        if fade_ms and not plan and not messagebox.askyesno("Xác nhận mờ chồng",f"Phim ngắn hơn {(len(selected_files)-1)*fade_ms/1000:g} giây. Âm thanh mới và SRT cần khớp thời gian mới. Tiếp tục?"):
            return
        dest = None
        if not preview:
            if output_override is not None:
                try:dest=prepare_command_output(selected_files,output_override,save_plan=bool(plan and plan.save_plan))
                except (ValueError,OSError) as error:messagebox.showerror("Không chọn được nơi xuất",str(error),parent=root);return
            else:
                dest = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4", "*.mp4")], initialfile=initial_output_name)
            if not dest:
                return
            if expected_editor is not None and snapshot_project()!=expected_editor:
                messagebox.showwarning("Dự án đã thay đổi","Thiết lập đã đổi trong lúc chọn nơi xuất. Kiểm tra lại trước khi dựng.",parent=root);return
            if forbidden_output is not None and Path(dest).resolve()==Path(forbidden_output).resolve():
                messagebox.showwarning("Chọn tên mới","Không dùng lại đường dẫn MP4 của nhật ký cũ.",parent=root);return
            if Path(dest).exists():
                messagebox.showwarning("Chọn tên mới", "Không ghi đè video đã có.")
                return
        resolved=media_override if media_override is not None else {
            "audio":source.audio if not plan or plan.use_audio else None,
            "subtitles":source.subtitles if not plan or plan.use_subtitles else None,
            "music":source.music if not plan or plan.use_music else None}
        values=(selected_files,dest,plan.ratio if plan else source.ratio,plan.mute if plan else source.mute,
                resolved["audio"],plan.reverse if plan else source.reverse)
        captions=resolved["subtitles"]
        selected_dialogue=dict((source.dialogue or {}) if dialogue_override is None else dialogue_override)
        selected_asr=source.asr_model if not plan or plan.use_asr else None
        if selected_asr and (captions or selected_dialogue or (values[3] and not values[4])):
            messagebox.showwarning("Phụ đề tự động","Cần giữ âm thanh gốc hoặc chọn âm thanh mới; không dùng đồng thời SRT/lời thoại theo cảnh.");return
        selected_music=resolved["music"]
        selected_volume=plan.music_volume if plan else source.music_volume
        selected_ambient=plan.ambient_volume if plan else source.ambient_volume
        selected_voice=plan.voice_volume if plan else source.voice_volume
        selected_manual_order=plan.preserve_order if plan else source.manual_order
        if selected_dialogue and (values[4] or captions or not values[3]):
            messagebox.showwarning("Lồng tiếng theo cảnh","Tắt tiếng gốc và bỏ MP3/SRT chung, hoặc bỏ lời thoại theo cảnh.");return
        if preview:
            try:
                folder = Path(tempfile.mkdtemp(prefix="Creative-Studio-preview-"))
            except OSError as error:
                messagebox.showerror("Không tạo được bản xem thử",str(error),parent=root);return
            preview_dirs.append(folder)
            values=(values[0],folder/"Xem-thu.mp4",*values[2:])
        from production_memory import snapshot,export_snapshot
        used_settings=None if preview else export_snapshot(snapshot(values[2],fade_ms,values[3],values[4],
            selected_dialogue,selected_music,selected_ambient,selected_voice,selected_volume))
        review_info=None if preview else {}
        cancel.clear()
        set_status("Đang dựng bản xem thử…" if preview else "Đang dựng phim…")
        for item in controls:
            item.configure(state="disabled")
        start_button.configure(state="disabled")
        stop_button.configure(state="normal")
        def task():
            saved_plan=None
            history_warning=""
            journal=encoded_receipt=None
            try:
                project=command_project_snapshot(plan,values[0],audio=values[4],subtitles=captions,music=selected_music,asr_model=selected_asr,dialogue=selected_dialogue) if plan else None
                guard=input_guard
                if project is not None and guard is None:
                    events.put(("status","Đang ghi nhận SHA-256 toàn bộ nguồn cho lệnh dựng…"))
                    guard=command_input_manifest(project,full=True,cancelled=cancel)
                def check_source():
                    if guard is not None:verify_command_inputs(project,guard,cancel)
                    if planning_check is not None:planning_check(project,cancel)
                    if resume_receipt is not None:
                        verify_saved_render_resume(resume_receipt)
                        verify_saved_source_evidence(resume_receipt,resume_evidence)
                if input_guard is not None or planning_check is not None:check_source()
                if plan and plan.save_plan:
                    if cancel.is_set():raise RuntimeError("Đã dừng.")
                    saved_plan,history_warning=save_command_recovery(values[1],project)
                    events.put(("status",f"Đã lưu kế hoạch: {saved_plan}"+history_warning))
                if saved_plan is not None:check_source()
                if saved_plan is not None and input_guard is not None:
                    try:journal=begin_render_journal(saved_plan,plan.audit_after,expected_project=project,source_guard=guard,cancelled=cancel)
                    except (OSError,ValueError,RuntimeError) as error:history_warning+="\nKhông lưu được nhật ký chuẩn bị: "+str(error)
                assembled = assemble(*values, progress=lambda s: events.put(("status", s)), cancelled=cancel,subtitles=captions,transition_ms=fade_ms,dialogue=selected_dialogue,music=selected_music,music_volume=selected_volume,asr_model=selected_asr,ambient_volume=selected_ambient,preview=preview,voice_volume=selected_voice,review_info=review_info,preserve_order=selected_manual_order,
                    source_check=check_source if guard is not None or planning_check is not None else None)
                if journal is not None:
                    try:encoded_receipt=record_render_encoded(journal,assembled,used_settings["settings"],review_info)
                    except (OSError,ValueError,RuntimeError) as error:history_warning+="\nKhông lưu được mốc xuất: "+str(error)
                baseline=None
                if not preview:
                    try:
                        from postflight import signature
                        baseline={"settings":used_settings["settings"],"joined_duration":review_info.get("joinedDuration"),"expected_signature":signature(assembled)}
                    except Exception:pass  # Review metadata is optional; the movie is already saved.
                review_text="";review_warning=False
                if not preview and plan and plan.audit_after:
                    events.put(("status","Đã xuất MP4. Đang kiểm tra kỹ thuật…"))
                    try:
                        report=command_output_review(assembled,used_settings["settings"],review_info,cancel)
                        review_text=report.text();review_warning=bool(report.counts()["error"] or report.counts()["warning"])
                        if not report.counts()["error"]:check_source()
                        if encoded_receipt is not None and not cancel.is_set():
                            try:record_render_review(encoded_receipt,report)
                            except (OSError,ValueError,RuntimeError) as error:history_warning+="\nKhông lưu được mốc kiểm tra: "+str(error)
                    except Exception as error:
                        review_text="MP4 đã lưu; kiểm tra sau xuất chưa hoàn tất: "+str(error);review_warning=True
                events.put(("preview_done",str(assembled)) if preview else ("done",(str(assembled),used_settings,baseline,review_info.get("inputWarnings",[])+([history_warning.strip()] if history_warning else []),review_text,review_warning)))
            except Exception as e:
                events.put(("error", str(e)+(f"\nKế hoạch đã lưu: {saved_plan}" if saved_plan else "")+history_warning))
        worker = threading.Thread(target=task, daemon=True)
        worker.start()
    ttk.Separator(footer,orient="horizontal").pack(fill="x",pady=(0,8))
    buttons = ttk.Frame(footer)
    buttons.pack(fill="x", pady=(0,6))
    start_button = ttk.Button(buttons, text="Dựng và xuất MP4", command=start, style="Primary.TButton")
    start_button.pack(side="left")
    preview_button=ttk.Button(buttons,text="Xem thử phim",command=lambda:start(preview=True))
    preview_button.pack(side="left",padx=(8,0));controls.append(preview_button)
    last_commands={}
    def command_dialog(from_folder=False,*,initial_command=None):
        if worker and worker.is_alive():return
        if from_folder or not files:
            folder=filedialog.askdirectory(parent=root,title="Chọn thư mục riêng chứa clip cần dựng")
            if not folder:return
            try:source=folder_command_source(folder)
            except (ValueError,OSError) as error:
                messagebox.showerror("Không đọc được thư mục clip",str(error),parent=root);return
            from_folder=True
        else:source=snapshot_project()
        base_source=source
        source_files=source.clips
        key=(from_folder,source_files)
        initial=initial_command or last_commands.get(key)
        if initial is None:
            initial=("Dựng tất cả clip theo tên; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; lưu kế hoạch tự động; kiểm tra sau xuất"
                     if from_folder else f"Dựng {len(source_files)} clip; xuất MP4")
        while True:
            command=choose_assembly_command(root,initial,voice_library_path().with_name("commands.json"))
            if command is None:return
            initial=command
            try:
                source=base_source
                sequence_description=""
                if is_timeline_render_command(command):
                    plan,source,sequence_description=prepare_timeline_render_command(command,source)
                else:plan=parse_project_command(command,source)
                source_files=source.clips
                source_dialogue=source.dialogue or {}
                folder=None;script=None
                if plan.piper_manifest and len(source_dialogue)<len(source_files):
                    if not plan.choose_dialogue_script:script=default_piper_manifest(source_files)
                    if script is None:
                        script=filedialog.askopenfilename(parent=root,title="Chọn danh sách cảnh TXT",filetypes=[("TXT","*.txt")])
                        if not script:return
                elif plan.auto_dialogue and (plan.choose_dialogue_folder or len({Path(p).parent for p in source_files})>1) and len(source_dialogue)<len(source_files):
                    folder=filedialog.askdirectory(parent=root,title="Chọn thư mục lời thoại cho các clip")
                    if not folder:return
                effective_dialogue=resolve_command_dialogue(plan,source_files,source_dialogue,folder,script=script)
                media=resolve_command_media(plan,source_files,audio=source.audio,subtitles=source.subtitles,music=source.music)
                output=resolve_command_output(plan,source_files)
                def describe_current_plan(candidate):
                    mode,description=describe_assembly_plan(candidate,ordered_inputs(source_files,candidate.reverse,preserve_order=candidate.preserve_order),
                        **media,asr_model=source.asr_model,dialogue=effective_dialogue)
                    if script is not None:description=f"Danh sách lời thoại: {Path(script).name}\n"+description
                    if output is not None:
                        description=f"Nơi xuất: {output}\n"+description
                        if candidate.save_plan:description=f"Kế hoạch: {paired_command_project(output)}\n"+description
                    if from_folder:
                        description=f"Nguồn riêng: {source_files[0].parent}\nKhông thay đổi dự án đang mở.\n"+description
                    return mode,sequence_description+description
                mode,description=describe_current_plan(plan)
                snapshot=command_project_snapshot(plan,source_files,**media,asr_model=source.asr_model,dialogue=effective_dialogue)
                checked_inputs=None
                repair_guard=None
                revised=False
                def review_command(cancel_event):
                    nonlocal checked_inputs,repair_guard
                    checked_snapshot=snapshot
                    checked_inputs=repair_guard=None
                    report,guard,can_repair=audit_command_with_repair_guard(checked_snapshot,cancel_event)
                    if checked_snapshot is snapshot and not cancel_event.is_set():
                        checked_inputs,repair_guard=guard,can_repair
                    return report
                def revise(parent,report):
                    nonlocal plan,snapshot,checked_inputs,repair_guard,revised
                    try:
                        new_plan,new_snapshot=revised_command_transition(plan,snapshot,repair_guard,report.suggested_transition_ms)
                        label=next(k for k,v in TRANSITIONS.items() if v==new_plan.transition_ms)
                        if not messagebox.askyesno("Đổi kế hoạch theo lệnh",
                            f"Đổi chuyển cảnh thành: {label}?\nChỉ sửa kế hoạch này, không sửa câu lệnh đã lưu hoặc dự án đang mở. Cần kiểm tra lại trước khi dựng.",parent=parent):
                            return None
                        new_plan,new_snapshot=revised_command_transition(plan,snapshot,repair_guard,report.suggested_transition_ms)
                        _,updated_description=describe_current_plan(new_plan)
                        plan,snapshot=new_plan,new_snapshot
                        checked_inputs=repair_guard=None
                        revised=True
                        return updated_description
                    except (ProjectVerificationError,OSError,ValueError) as error:
                        messagebox.showwarning("Chưa đổi kế hoạch",str(error),parent=parent)
                        return None
                if plan.check_only:
                    from quality_gui import open_quality
                    open_quality(root,UI_COLORS,review_command,title="Kiểm tra dự án theo lệnh (không dựng)")
                    return
                if confirm_assembly_plan(root,mode,description,check_task=review_command,save_task=lambda parent:save_command_project_dialog(parent,snapshot),require_check=plan.check_before,revise_transition=revise):
                    if plan.check_before and checked_inputs is None:
                        raise ProjectVerificationError("Chưa có kết quả kiểm tra nguồn hợp lệ.")
                    # Remember only the most recently confirmed command in each source mode.
                    for old_key in list(last_commands):
                        if old_key[0]==from_folder:del last_commands[old_key]
                    if not revised:last_commands[key]=command
                    start(plan,preview=plan.preview_only,dialogue_override=effective_dialogue,media_override=media,output_override=output,command_source=source,input_guard=checked_inputs)
                    return
            except Exception as error:messagebox.showerror("Không thực hiện lệnh",str(error),parent=root)
    def checked_export_ui(*,expected_source=None,planning_check=None):
        """Explicit one-step export review; never fall back to another source."""
        if worker and worker.is_alive():return
        source=snapshot_project()
        if expected_source is not None and source!=expected_source:
            messagebox.showwarning("Dự án đã thay đổi","Không xuất nháp khác với dự án vừa mở.",parent=root);return
        if not source.clips:
            messagebox.showwarning("Chưa có clip","Mở dự án hoặc chọn clip trước khi xuất.",parent=root);return
        try:
            plan,project=prepare_checked_project_export(source)
            media={"audio":project.audio,"subtitles":project.subtitles,"music":project.music}
            mode,description=describe_assembly_plan(plan,ordered_inputs(project.clips,plan.reverse,preserve_order=plan.preserve_order),
                **media,asr_model=project.asr_model,dialogue=project.dialogue)
            description="XUẤT DỰ ÁN ĐANG MỞ — giữ nguyên các thiết lập hiện tại.\nChọn tên MP4 mới sau khi kiểm tra và xác nhận. Không đổi dự án hoặc clip nguồn.\n\n"+description
            if planning_check is not None:
                description="NHÁP GẮN HỒ SƠ PHIM — đối chiếu lại dấu duyệt, bộ cảnh và tệp nháp trước khi xuất.\n"+description
            checked_inputs=None
            def review(cancel_event):
                nonlocal checked_inputs
                checked_inputs=None
                try:
                    if planning_check is not None:planning_check(project,cancel_event)
                    report,guard=audit_guarded_command(project,cancel_event)
                    if guard is not None and not cancel_event.is_set() and not report.counts()["error"]:
                        if planning_check is not None:planning_check(project,cancel_event)
                        checked_inputs=guard
                    return report
                except (RuntimeError,OSError,ValueError,TypeError) as error:
                    from quality_check import Report
                    report=Report("Kiểm tra nháp hậu kỳ")
                    report.add("error","linked_draft",str(error))
                    return report
            if not confirm_assembly_plan(root,mode,description,check_task=review,require_check=True,
                    title="Kiểm tra và xuất dự án đang mở"):return
            if checked_inputs is None:raise ProjectVerificationError("Chưa có kết quả kiểm tra nguồn hợp lệ.")
            if snapshot_project()!=source:raise ProjectVerificationError("Dự án đã thay đổi sau khi kiểm tra; mở lại lệnh.")
            start(plan,dialogue_override=project.dialogue,media_override=media,command_source=project,input_guard=checked_inputs,
                  expected_editor=source,planning_check=planning_check)
        except (RuntimeError,OSError,ValueError,TypeError) as error:
            messagebox.showerror("Không xuất được dự án",str(error),parent=root)
    # Both command entry points route into existing editors or confirmations;
    # the launcher itself never sends a prompt to a model or starts rendering.
    quick_command=ttk.Frame(preview_panel)
    quick_command.pack(fill="x",pady=(0,8),before=image_holder)
    ttk.Label(quick_command,text="Lệnh Creative Studio",style="Section.TLabel").pack(anchor="w",pady=(0,3))
    quick_row=ttk.Frame(quick_command);quick_row.pack(fill="x")
    quick_text=tk.StringVar()
    quick_entry=ttk.Entry(quick_row,textvariable=quick_text,width=1)
    quick_entry.pack(side="left",fill="x",expand=True)
    def dispatch_quick_command(route,draft):
        if worker and worker.is_alive():return
        if route=="timeline":mix_command_dialog(initial_command=draft)
        elif route=="undo":undo_timeline_command()
        elif route=="planner":planner()
        elif route=="planning":planner(initial_command=draft)
        elif route=="planning_resume":planner(initial_recovery=True,initial_command=draft)
        elif route=="open_project":open_project_ui()
        elif route=="source_check":quality_dialog()
        elif route=="movie_check":postflight_dialog()
        elif route=="journal":recent_movie_recovery_ui()
        elif route=="resume":resume_saved_render_ui()
        elif route=="checked_export":checked_export_ui()
        elif route=="render":command_dialog(initial_command=draft)
    def open_quick_command():
        if worker and worker.is_alive():return
        try:route,draft=route_quick_local_command(quick_text.get())
        except ValueError as error:
            messagebox.showwarning("Lệnh Creative Studio",str(error),parent=root);return
        dispatch_quick_command(route,draft)
    def open_command_center():
        if worker and worker.is_alive():return
        selected=choose_quick_local_command(root,quick_text.get())
        if selected is None:return
        content,route,draft=selected
        quick_text.set(content)
        dispatch_quick_command(route,draft)
    command_center_button=ttk.Button(toolbar,text="Lệnh",command=open_command_center)
    command_center_button.pack(side="right",padx=(0,6))
    controls.append(command_center_button)
    quick_button=ttk.Button(quick_row,text="Tiếp tục",command=open_quick_command)
    quick_button.pack(side="right",padx=(6,0))
    def quick_enter(_event):
        if not quick_button.instate(["disabled"]):open_quick_command()
        return "break"
    quick_entry.bind("<Return>",quick_enter)
    controls.extend([quick_entry,quick_button])
    def apply_timeline_draft(source,proposed):
        for key,variable in (("ambient_volume",ambient_level),("voice_volume",voice_level),("music_volume",music_volume)):
            if getattr(source,key)!=getattr(proposed,key):variable.set(getattr(proposed,key))
        if source.transition_ms!=proposed.transition_ms:transition.set(next(k for k,v in TRANSITIONS.items() if v==proposed.transition_ms))
        if any(getattr(source,key)!=getattr(proposed,key) for key in ("clips","reverse","manual_order")):
            selected=selected_clip();files[:]=proposed.clips;manual_order.set(proposed.manual_order);reverse.set(proposed.reverse);refresh(selected)
        update_project_indicator()
    def undo_timeline_command():
        from assembly_workflow import MIX_LABELS
        nonlocal last_timeline_edit
        if worker and worker.is_alive():return
        current=snapshot_project();receipt=last_timeline_edit
        try:
            target=prepare_timeline_undo(receipt,current)
            lines=[f"{MIX_LABELS[key]}: {getattr(current,key)}% → {getattr(target,key)}%" for key in MIX_LABELS if getattr(current,key)!=getattr(target,key)]
            if current.transition_ms!=target.transition_ms:lines.append(f"Chuyển cảnh: {current.transition_ms}ms → {target.transition_ms}ms")
            if any(getattr(current,key)!=getattr(target,key) for key in ("clips","reverse","manual_order")):
                for label,p in (("Thứ tự hiện tại",current),("Thứ tự khôi phục",target)):
                    lines.append(label+":")
                    lines.extend(f"{i:02}. {clip.name}" for i,clip in enumerate(ordered_inputs(p.clips,p.reverse,preserve_order=p.manual_order),1))
            lines.append("Chỉ hoàn tác lệnh Timeline gần nhất trong phiên; không sửa tệp nguồn, dự án đã lưu hoặc phim đã xuất. Kiểm tra lại trước khi dựng.")
            if not confirm_assembly_plan(root,"Hoàn tác", "\n".join(lines),title="Xác nhận hoàn tác Timeline"):return
            if (worker and worker.is_alive()) or last_timeline_edit is not receipt:raise ValueError("Lệnh Timeline đã thay đổi; hãy kiểm tra lại.")
            target=prepare_timeline_undo(receipt,snapshot_project())
        except (OSError,ValueError) as error:
            messagebox.showwarning("Chưa hoàn tác",str(error),parent=root);return
        apply_timeline_draft(current,target);last_timeline_edit=None
        set_status("Đã hoàn tác lệnh Timeline gần nhất; không đổi nguồn hoặc bản đã lưu.","success")
    def mix_command_dialog(*,initial_command=None):
        from assembly_workflow import MIX_LABELS,fold
        nonlocal last_timeline_edit
        if worker and worker.is_alive():return
        source=snapshot_project()
        has_voice=bool(source.audio or source.dialogue);has_music=bool(source.music)
        active=([k for k in MIX_LABELS if k!="music_volume"] if has_voice else [])+(["music_volume"] if has_music else [])
        if not source.clips:
            messagebox.showinfo("Thiết lập dựng","Chọn ít nhất một clip trước.",parent=root);return
        parts=[f"{MIX_LABELS[k]} {getattr(source,k)}%" for k in active]
        if len(source.clips)>=2 or source.transition_ms:
            parts.append(f"chuyển cảnh {source.transition_ms}ms" if source.transition_ms else "không chuyển cảnh")
        initial="; ".join(parts) or "Không chuyển cảnh"
        summary="Mức hiện tại: "+initial
        if initial_command is not None:initial=initial_command
        while True:
            command=choose_mix_command(root,initial,summary)
            if command is None:return
            initial=command
            if fold(command).rstrip(".!?") in ("hoan tac lenh timeline","hoan tac timeline"):
                undo_timeline_command();return
            try:proposed,updates,old_order=plan_timeline_settings(command,source)
            except (OSError,ValueError) as error:
                messagebox.showwarning("Chưa áp dụng thiết lập",str(error),parent=root);continue
            details="\n".join(f"{MIX_LABELS[k]}: {getattr(source,k)}% → {updates[k]}%" for k in active if k in updates)
            if "transition_ms" in updates:
                details+=("\n" if details else "")+f"Chuyển cảnh: {source.transition_ms}ms → {updates['transition_ms']}ms"
            note="\n\nChỉ chỉnh thiết lập. Nguồn không đổi; 0% không xóa tệp. Nếu đổi thứ tự hoặc chuyển cảnh, hãy kiểm tra lại mốc lời thoại/SRT. Chưa dựng hoặc xuất phim. Áp dụng?"
            if old_order:
                before="\n".join(f"{i:02}. {p.name}" for i,p in enumerate(old_order,1))
                after="\n".join(f"{i:02}. {p.name}" for i,p in enumerate(proposed.clips,1))
                intermediate=""
                if "order_steps" in updates:
                    intermediate="\n\nChuỗi thao tác (vị trí theo kết quả bước trước):\n"+"\n".join(
                        f"Bước {i}: "+" → ".join(old_order[j].name for j in step) for i,step in enumerate(updates["order_steps"],1))
                description=(details+"\n\n" if details else "")+"Thứ tự hiện tại:\n"+before+intermediate+"\n\nThứ tự mới:\n"+after+note
                if not confirm_assembly_plan(root,"Áp dụng thiết lập",description,title="Xác nhận thứ tự Timeline"):return
            elif not messagebox.askyesno("Xác nhận thiết lập dựng",details+note,parent=root):return
            if (worker and worker.is_alive()) or snapshot_project()!=source:
                messagebox.showwarning("Chưa áp dụng thiết lập","Dự án đã thay đổi. Mở lại lệnh và xác nhận mức mới.",parent=root);return
            if old_order:
                try:
                    if plan_timeline_settings(command,source)!=(proposed,updates,old_order):raise ValueError("Thứ tự nguồn đã thay đổi.")
                except (OSError,ValueError) as error:
                    messagebox.showwarning("Chưa áp dụng thiết lập",str(error)+" Hãy kiểm tra lại danh sách.",parent=root);return
            try:receipt=timeline_undo_receipt(source,proposed)
            except ValueError as error:
                messagebox.showwarning("Chưa áp dụng thiết lập",str(error),parent=root);return
            apply_timeline_draft(source,proposed)
            if receipt is not None:last_timeline_edit=receipt
            set_status("Đã chỉnh thiết lập; giữ nguyên nguồn. Kiểm tra lại trước khi dựng.","success")
            return
    def resume_saved_render_ui():
        if worker and worker.is_alive():return
        path=choose_recent_project(root,recent_projects_path())
        if path is None:return
        if not path:path=filedialog.askopenfilename(parent=root,title="Chọn kế hoạch dựng đã lưu",filetypes=[("Dự án Creative Studio","*.cstudio.json")])
        if not path:return
        if not messagebox.askyesno("Tiếp tục bản dựng","Chỉ chọn kế hoạch cục bộ bạn tin cậy. Kiểm tra tệp MP4 cùng tên hoặc dựng lại từ bản kế hoạch; không thay dự án đang mở.",parent=root):return
        try:
            receipt=inspect_saved_render(path)
            journal_status,_=render_journal_status(receipt)
            if receipt.movie_identity is not None:
                if messagebox.askyesno("Có MP4 cùng tên",f"{receipt.movie_path}\n{journal_status}\nChỉ kiểm tra kỹ thuật MP4 hiện có, không dựng hay ghi đè. Tiếp tục?",parent=root):
                    from quality_gui import open_quality
                    open_quality(root,UI_COLORS,lambda cancel:review_saved_render_movie(receipt,cancel),title="Kiểm tra MP4 đã có")
                return
            plan,source=saved_render_resume_plan(receipt)
            clips=source.clips
            media=resolve_command_media(plan,clips,audio=source.audio,subtitles=source.subtitles,music=source.music)
            effective_dialogue=resolve_command_dialogue(plan,clips,source.dialogue)
            mode,details=describe_assembly_plan(plan,ordered_inputs(clips,plan.reverse,preserve_order=plan.preserve_order),**media,asr_model=source.asr_model,dialogue=effective_dialogue)
            snapshot=command_project_snapshot(plan,clips,**media,asr_model=source.asr_model,dialogue=effective_dialogue)
            guard=None;comparison=None
            evidence=read_saved_source_evidence(receipt)
            def check(cancel_event):
                nonlocal guard,comparison
                guard=comparison=None
                report,checked,result=audit_saved_render_resume(receipt,snapshot,evidence,cancel_event)
                if not cancel_event.is_set():guard,comparison=checked,result
                return report
            description=f"Không thấy MP4 cùng tên: {receipt.movie_path}\n{journal_status}\nDựng từ kế hoạch đã lưu {receipt.plan_path.name}. Kiểm tra lại nguồn, chọn tên MP4 mới và lưu kế hoạch mới. Không phục hồi phần mã hóa dang dở, không thay dự án đang mở.\n\n"+details
            if not confirm_assembly_plan(root,mode,description,check_task=check,require_check=True,title="Tiếp tục bản dựng đã lưu"):return
            if guard is None or comparison is None:raise ProjectVerificationError("Chưa kiểm tra nguồn thành công.")
            verify_saved_source_evidence(receipt,evidence)
            if not confirm_saved_source_use(comparison,lambda notice:messagebox.askyesno("Xác nhận nguồn hiện tại",notice,parent=root)):return
            start(plan,dialogue_override=effective_dialogue,media_override=media,command_source=source,input_guard=guard,
                  initial_output_name="Creative-Studio-tiep-tuc.mp4",resume_receipt=receipt,resume_evidence=evidence)
        except Exception as error:messagebox.showerror("Không tiếp tục được",str(error)+"\nNếu thiếu nguồn, dùng Mở dự án để nối lại tệp.",parent=root)
    def resume_movie_run_ui(state):
        if worker and worker.is_alive():return
        from comfy_bridge import verify_movie_run_resume,audit_movie_run_resume
        try:
            source=verify_movie_run_resume(state)
            plan=parse_project_command("Dựng tất cả clip; kiểm tra trước khi dựng; xuất MP4; lưu kế hoạch tự động; kiểm tra sau xuất",source)
            clips=source.clips
            media=resolve_command_media(plan,clips,audio=source.audio,subtitles=source.subtitles,music=source.music)
            effective_dialogue=resolve_command_dialogue(plan,clips,source.dialogue)
            mode,details=describe_assembly_plan(plan,ordered_inputs(clips,plan.reverse,preserve_order=plan.preserve_order),**media,asr_model=source.asr_model,dialogue=effective_dialogue)
            snapshot=command_project_snapshot(plan,clips,**media,asr_model=source.asr_model,dialogue=effective_dialogue)
            guard=None;comparison=None
            def check(cancel_event):
                nonlocal guard,comparison
                guard=comparison=None
                report,checked,result=audit_movie_run_resume(state,snapshot,cancel_event)
                if not cancel_event.is_set():guard,comparison=checked,result
                return report
            if not confirm_assembly_plan(root,mode,"Dựng phiên mới từ dự án trong nhật ký. Không phục hồi phần mã hóa dang dở, không thay dự án đang mở hoặc MP4 cũ.\n\n"+details,check_task=check,require_check=True,title="Dựng bản phục hồi mới"):return
            if guard is None or comparison is None:raise ProjectVerificationError("Chưa kiểm tra nguồn thành công.")
            verify_movie_run_resume(state,snapshot)
            if not confirm_saved_source_use(comparison,lambda notice:messagebox.askyesno("Xác nhận nguồn hiện tại",notice,parent=root)):return
            start(plan,dialogue_override=effective_dialogue,media_override=media,command_source=source,input_guard=guard,
                  initial_output_name="Creative-Studio-phuc-hoi.mp4",forbidden_output=state["output"],
                  planning_check=lambda project,cancel:verify_movie_run_resume(state,project))
        except Exception as error:messagebox.showerror("Không dựng được bản phục hồi",str(error),parent=root)
    def recent_movie_recovery_ui():
        if worker and worker.is_alive():return
        from quality_gui import open_recent_movie_recovery
        open_recent_movie_recovery(root,UI_COLORS,recent_projects_path(),
            lambda path,owner,guard:open_project_ui(path,owner=owner,journal_guard=guard),on_resume_run=resume_movie_run_ui)
    command_button=ttk.Menubutton(buttons,text="Dựng theo lệnh")
    command_menu=tk.Menu(command_button,tearoff=False,bg=UI_COLORS["panel"],fg=UI_COLORS["text"],
        activebackground=UI_COLORS["selection"],activeforeground=UI_COLORS["text"])
    command_menu.add_command(label="Từ dự án đang mở",command=command_dialog)
    command_menu.add_command(label="Từ thư mục clip riêng…",command=lambda:command_dialog(True))
    command_menu.add_command(label="Chỉ chỉnh Timeline…",command=mix_command_dialog)
    command_menu.add_command(label="Hoàn tác lệnh Timeline…",command=undo_timeline_command)
    command_menu.add_command(label="Tiếp tục bản dựng đã lưu…",command=resume_saved_render_ui)
    command_menu.add_command(label="Nhật ký hậu kỳ gần đây…",command=recent_movie_recovery_ui)
    command_menu.add_command(label="Kiểm tra và xuất dự án đang mở…",command=checked_export_ui)
    command_button.configure(menu=command_menu)
    command_button.pack(side="left",padx=8);controls.append(command_button)
    stop_button = ttk.Button(buttons, text="Dừng", command=cancel.set, state="disabled", style="Stop.TButton")
    stop_button.pack(side="left", padx=8)
    status_label=ttk.Label(footer,textvariable=status,style="Status.TLabel",wraplength=560)
    status_label.pack(fill="x")
    def set_status(value, kind="normal"):
        status.set(value)
        status_label.configure(style="Status.TLabel" if kind=="normal" else kind.capitalize()+".Status.TLabel")
    footer.bind("<Configure>",lambda e:status_label.configure(wraplength=max(200,e.width-52)))
    def poll():
        nonlocal last_movie,last_experience,last_review
        poll_preview()
        update_project_indicator()
        try:
            while True:
                kind, value = events.get_nowait()
                if kind=="done":value,last_experience,last_review,input_warnings,review_text,review_warning=value
                set_status(("Hoàn thành: " if kind=="done" else "Lỗi / dừng: " if kind=="error" else "")+value, "success" if kind=="done" else "error" if kind=="error" else "warning")
                if kind in {"done", "preview_done", "error"}:
                    for item in controls:
                        item.configure(state="readonly" if item in (sizes,fades) else "normal")
                    start_button.configure(state="normal")
                    stop_button.configure(state="disabled")
                    if kind == "done":
                        last_movie=Path(value);output_button.configure(state="normal")
                        if review_warning:set_status("MP4 đã lưu · kiểm tra sau xuất có lưu ý.", "warning")
                        warning_text=("\n\nLưu ý đầu vào:\n"+"\n".join(input_warnings)) if input_warnings else ""
                        if review_text:warning_text+="\n\n"+review_text
                        if messagebox.askyesno("Hoàn thành",value+warning_text+"\nMở phim vừa xuất?",parent=root):play_last()
                    elif kind == "preview_done":
                        set_status("Bản xem thử đã sẵn sàng · chưa xuất phim chính thức.", "success")
                        try:open_local_video(Path(value))
                        except Exception as error:
                            messagebox.showerror("Không mở được bản xem thử",str(error)+"\n"+value,parent=root)
                    else:
                        messagebox.showerror("Dừng / lỗi", value)
        except queue.Empty:
            pass
        root.after(100, poll)
    def destroy_window():
        for folder in preview_dirs:
            shutil.rmtree(folder,ignore_errors=True)
        root.destroy()
    def close():
        if worker and worker.is_alive():
            if not messagebox.askyesno("Đang dựng", "Dừng dựng phim trước khi đóng?"):
                return
            cancel.set()
            set_status("Đang dừng…", "warning")
            root.after(200, close_when_stopped)
        elif confirm_unsaved():
            destroy_window()
    def close_when_stopped():
        if worker and worker.is_alive():
            root.after(200, close_when_stopped)
        elif confirm_unsaved():
            destroy_window()
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, poll)
    if smoke:
        # Regression: a 768px-high Windows screen clipped the export buttons.
        # Test an even shorter client area, then verify scrolling reaches music.
        root.geometry("800x520")
        root.update_idletasks()
        root.update()
        def verify_layout():
            if not start_button.winfo_ismapped() or not command_button.winfo_ismapped() or not preview_button.winfo_ismapped():
                raise RuntimeError("Export controls are not visible")
            for button in (start_button,preview_button,command_button,stop_button,status_label):
                top=button.winfo_rooty()-root.winfo_rooty()
                if top<0 or top+button.winfo_height()>root.winfo_height():
                    raise RuntimeError("Fixed footer clipped: "+str(button))
            if canvas.winfo_height()<100:
                raise RuntimeError("Settings viewport too small")
        verify_layout()
        files.append(Path("smoke-test.mp4"))
        update_project_indicator()
        if "Chưa lưu thay đổi" not in project_name.get():raise RuntimeError("Unsaved project indicator missing")
        project_baseline=snapshot_project();project_display="Đã lưu kiểm thử"
        update_project_indicator()
        if project_name.get()!=project_display:raise RuntimeError("Saved indicator missing")
        voice_level.set(77);update_project_indicator()
        if "Chưa lưu thay đổi" not in project_name.get():raise RuntimeError("Changed volume not detected")
        voice_level.set(100);update_project_indicator()
        if project_name.get()!=project_display:raise RuntimeError("Reverted edit should be clean")
        files.clear();project_baseline=None;project_display="Chưa lưu dự án";update_project_indicator()
        if not folder_button.winfo_ismapped() or not remove_button.winfo_ismapped() or play_button.winfo_rootx()+play_button.winfo_width()>panel.winfo_rootx()+panel.winfo_width():
            raise RuntimeError("Clip list actions clipped")
        if not postflight_button.winfo_ismapped() or postflight_button.winfo_rootx()+postflight_button.winfo_width()>panel.winfo_rootx()+panel.winfo_width():
            raise RuntimeError("Postflight action clipped")
        ambient_slider.set(37);music_slider.set(63);voice_slider.set(82);root.update_idletasks()
        if ambient_level.get()!=37 or music_volume.get()!=63 or ambient_readout.get()!="37%" or music_readout.get()!="63%" or voice_level.get()!=82 or voice_readout.get()!="82%":
            raise RuntimeError("Volume sliders do not preserve arbitrary percentages")
        ambient_level.set(25);music_volume.set(25);voice_level.set(100)
        canvas.yview_moveto(1)
        root.update_idletasks()
        y=music_clear.winfo_rooty()-canvas.winfo_rooty()
        if y<0 or y+music_clear.winfo_height()>canvas.winfo_height()+1:
            raise RuntimeError("Scrolling cannot reach background audio controls")
        for button in (clear,sub_clear,asr_clear,dialogue_clear,music_clear):
            if button.winfo_reqwidth()>=sound_button.winfo_reqwidth()/2:
                raise RuntimeError("Clear control is not compact")
        if sound_button.winfo_reqheight()>=start_button.winfo_reqheight():
            raise RuntimeError("Secondary action should be shorter than export")
        verify_layout()
        canvas.yview_moveto(0)
        root.geometry("1200x650")
        root.update_idletasks()
        root.update()
        verify_layout()
        # Windows runners may clamp the requested width to a smaller work area.
        # Check the real geometry and additionally exercise the wide layout rule.
        layout_preview(root.winfo_width());root.update_idletasks()
        if bool(preview_panel.winfo_ismapped())!=(root.winfo_width()>=1180):
            raise RuntimeError("Preview panel does not match actual window width")
        layout_preview(1200)
        if not preview_panel.grid_info():raise RuntimeError("Wide preview layout missing")
        layout_preview(800)
        if preview_panel.grid_info():raise RuntimeError("Narrow preview layout crowds settings")
        root.geometry("800x520");root.update_idletasks();root.update()
        if not command_center_button.winfo_ismapped():raise RuntimeError("Command center missing in narrow layout")
        verify_layout()
        toggle_list();root.update_idletasks()
        if not list_frame.winfo_ismapped() or not order_row.winfo_ismapped():raise RuntimeError("Clip list or order controls did not expand")
        toggle_list();root.update_idletasks()
        if list_frame.winfo_ismapped():raise RuntimeError("Clip list did not collapse")
        toggle_tools();root.update_idletasks()
        if scroll_host.winfo_ismapped() or not preview_panel.winfo_ismapped():raise RuntimeError("Collapsed controls should reveal preview")
        if not quick_entry.winfo_ismapped() or not quick_button.winfo_ismapped():
            raise RuntimeError("Quick command launcher not visible with preview")
        if quick_button.winfo_rootx()+quick_button.winfo_width()>root.winfo_rootx()+root.winfo_width():
            raise RuntimeError("Quick command launcher clipped")
        toggle_tools();root.update_idletasks();verify_layout()
        with tempfile.TemporaryDirectory() as test_dir:
            choose_assembly_command(root,"Dựng 2 clip",Path(test_dir)/"commands.json",smoke=True)
            demo_history=Path(test_dir)/"recent.json"
            recent_file=Path(test_dir).resolve()/"test-plan.cstudio.json"
            write_recent_projects(demo_history,[recent_file])
            if choose_recent_project(root,demo_history,smoke=True)!=str(recent_file):raise RuntimeError("Recent project selection failed")
            demo=parse_command("Dựng 30 clip; xem thử phim",30)
            mode,description=describe_assembly_plan(demo,[f"shot-{i:03d}-"+("long-name-"*10)+".mp4" for i in range(1,31)])
            save_clicked=[]
            confirm_assembly_plan(root,mode,description,check_task=lambda _:None,save_task=lambda _:save_clicked.append(True),smoke=True,require_check=True,revise_transition=lambda _parent,_report:"Kế hoạch đã sửa")
            if save_clicked!=[True]:raise RuntimeError("Plan save callback did not run")
            confirm_assembly_plan(root,"Mở bản phục hồi",description,check_task=lambda _:None,
                                  smoke=True,allow_draft_open=True,check_title="Kiểm tra nguồn phục hồi")
            # Exercise the actual menu callbacks, including cancellation and the
            # confirmed worker arguments, while an unrelated edit is unsaved.
            from unittest.mock import patch
            engine=sys.modules[__name__]
            before_journal=snapshot_project()
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Must not choose unrelated folder")),patch.object(messagebox,"showwarning") as warn,patch.object(engine,"assemble") as render:
                command_menu.invoke(6)
                warn.assert_called_once();render.assert_not_called()
            with patch("quality_gui.open_recent_movie_recovery",return_value=False) as journal,patch.object(engine,"assemble",side_effect=AssertionError("Journal must not render")):
                command_menu.invoke(5)
                journal.assert_called_once()
                if snapshot_project()!=before_journal:raise RuntimeError("Cancel journal changed editor")
            separate=Path(test_dir).resolve()/"new-clips";separate.mkdir()
            a=separate/"scene-2.mp4";b=separate/"scene-10.mp4"
            for path in (a,b):path.write_bytes(b"fixture")
            old=Path(test_dir).resolve()/"old.mp4";old.write_bytes(b"fixture")
            files.append(old);ratio.set("16:9");audio.set(str(Path(test_dir)/"old.wav"));voice_level.set(61)
            editor_before=snapshot_project()
            draft="Dựng tất cả clip; xem thử phim"
            quick_text.set(draft)
            with patch.object(engine,"choose_assembly_command",return_value=None) as chooser,patch.object(engine,"assemble") as render:
                quick_button.invoke()
                chooser.assert_called_once();render.assert_not_called()
                if chooser.call_args.args[1]!=draft:raise RuntimeError("Quick command draft not passed to editor")
            if snapshot_project()!=editor_before or quick_text.get()!=draft:raise RuntimeError("Cancelled quick command changed project or lost draft")
            production="Lệnh sản xuất: Tạo phim tình cảm 8 cảnh 9:16 bằng Flow"
            chosen=choose_quick_local_command(root,production,smoke=True)
            if chosen!=(production,"planning",production.partition(":")[2].strip()):
                raise RuntimeError("Command center did not preserve the production draft")
            with patch.object(engine,"choose_quick_local_command",return_value=None) as chooser,patch("planner_gui.open_planner") as launch:
                command_center_button.invoke();chooser.assert_called_once();launch.assert_not_called()
            if quick_text.get()!=draft or snapshot_project()!=editor_before:raise RuntimeError("Cancelled command center changed state")
            with patch.object(engine,"choose_quick_local_command",return_value=chosen),patch("planner_gui.open_planner") as launch,patch.object(engine,"assemble") as render:
                command_center_button.invoke();launch.assert_called_once();render.assert_not_called()
                if launch.call_args.kwargs["initial_command"]!=chosen[2]:raise RuntimeError("Production draft not forwarded to planner")
            if quick_text.get()!=production or snapshot_project()!=editor_before:raise RuntimeError("Production command changed editor state")
            quick_text.set("Mở lập cảnh")
            with patch("planner_gui.open_planner") as launch:
                quick_button.invoke();launch.assert_called_once()
                if launch.call_args.kwargs["initial_command"] is not None:raise RuntimeError("Plain planner route changed draft")
            quick_text.set("Tiếp tục hồ sơ phim")
            with patch("planner_gui.open_planner") as launch,patch.object(engine,"assemble") as render:
                quick_button.invoke();launch.assert_called_once();render.assert_not_called()
                if launch.call_args.kwargs["initial_recovery"] is not True or launch.call_args.kwargs["initial_command"] is not None:
                    raise RuntimeError("Plain planning resume did not open checkpoint selection alone")
            resume_command="Tiếp tục hồ sơ phim: Tiếp tục phim"
            if choose_quick_local_command(root,resume_command,smoke=True)!=(resume_command,"planning_resume","Tiếp tục phim"):
                raise RuntimeError("Resume command center did not preserve the production draft")
            quick_text.set(resume_command)
            with patch("planner_gui.open_planner") as launch,patch.object(engine,"assemble") as render:
                quick_button.invoke();launch.assert_called_once();render.assert_not_called()
                if launch.call_args.kwargs["initial_recovery"] is not True or launch.call_args.kwargs["initial_command"]!="Tiếp tục phim":
                    raise RuntimeError("Resume production draft not forwarded to planner")
            if snapshot_project()!=editor_before:raise RuntimeError("Resume command changed editor state")
            quick_text.set("Xuất nháp hậu kỳ đã lưu")
            with patch("planner_gui.open_planner") as launch,patch.object(engine,"assemble") as render:
                quick_button.invoke();launch.assert_called_once();render.assert_not_called()
                if (launch.call_args.kwargs["initial_recovery"] is not True or
                    launch.call_args.kwargs["initial_command"]!="Xuất nháp hậu kỳ đã lưu" or
                    not callable(launch.call_args.kwargs["on_checked_export"])):
                    raise RuntimeError("Linked draft export did not route through recovery and progress")
            finish_command="Hoàn thiện phim đã lưu"
            if choose_quick_local_command(root,finish_command,smoke=True)!=(finish_command,"planning_resume","Hoàn thiện phim"):
                raise RuntimeError("Completion command center did not preserve the recovery intent")
            quick_text.set(finish_command)
            with patch("planner_gui.open_planner") as launch,patch.object(engine,"assemble") as render:
                quick_button.invoke();launch.assert_called_once();render.assert_not_called()
                if (launch.call_args.kwargs["initial_recovery"] is not True or
                    launch.call_args.kwargs["initial_command"]!="Hoàn thiện phim"):
                    raise RuntimeError("Guided completion did not route through confirmed recovery")
            for text in ("Mở dự án","Tiếp tục bản dựng đã lưu"):
                quick_text.set(text)
                with patch.object(engine,"choose_recent_project",return_value=None) as recent,patch.object(engine,"assemble") as render:
                    quick_button.invoke();recent.assert_called_once();render.assert_not_called()
            quick_text.set("Mở nhật ký hậu kỳ")
            with patch("quality_gui.open_recent_movie_recovery") as journal:
                quick_button.invoke();journal.assert_called_once()
            quick_text.set("Kiểm tra kỹ thuật dự án")
            with patch("quality_gui.open_quality") as check,patch.object(engine,"assemble") as render:
                quick_button.invoke();check.assert_called_once();render.assert_not_called()
            quick_text.set("Kiểm tra MP4")
            with patch.object(filedialog,"askopenfilename",return_value="") as chooser,patch("quality_gui.open_quality") as check:
                quick_button.invoke();chooser.assert_called_once();check.assert_not_called()
            if snapshot_project()!=editor_before:raise RuntimeError("Cancelled or opened navigation changed editor")
            quick_text.set("x"*501)
            with patch.object(messagebox,"showwarning") as warn,patch.object(engine,"choose_assembly_command") as chooser:
                quick_button.invoke();warn.assert_called_once();chooser.assert_not_called()
            timeline_draft="Chỉ chỉnh Timeline: đặt giọng đọc 84%"
            quick_text.set(timeline_draft)
            with patch.object(engine,"choose_mix_command",return_value=None) as chooser,patch.object(engine,"choose_assembly_command") as assembly:
                quick_button.invoke();chooser.assert_called_once();assembly.assert_not_called()
                if chooser.call_args.args[1]!="đặt giọng đọc 84%":raise RuntimeError("Quick Timeline draft not passed to editor")
            if snapshot_project()!=editor_before or quick_text.get()!=timeline_draft:raise RuntimeError("Cancelled quick Timeline changed project or lost draft")
            with patch.object(engine,"choose_mix_command",return_value="đặt giọng đọc 84%"),patch.object(messagebox,"askyesno",return_value=True),patch.object(engine,"assemble") as render:
                quick_button.invoke();render.assert_not_called()
            from dataclasses import replace
            if snapshot_project()!=replace(editor_before,voice_volume=84):raise RuntimeError("Quick Timeline changed unrelated settings")
            quick_text.set("Hoàn tác lệnh Timeline")
            with patch.object(engine,"confirm_assembly_plan",return_value=False) as confirm,patch.object(engine,"assemble") as render:
                quick_button.invoke();confirm.assert_called_once();render.assert_not_called()
            if snapshot_project()!=replace(editor_before,voice_volume=84):raise RuntimeError("Declined quick undo changed project")
            with patch.object(engine,"confirm_assembly_plan",return_value=True) as confirm,patch.object(engine,"assemble") as render:
                quick_button.invoke();confirm.assert_called_once();render.assert_not_called()
            if snapshot_project()!=editor_before:raise RuntimeError("Confirmed quick undo failed")
            quick_text.set("")
            choose_mix_command(root,"Giảm giọng đọc xuống 45%","Mức hiện tại: Lời thoại 61%",smoke=True)
            with patch.object(engine,"choose_mix_command",return_value="Giữ tiếng môi trường ở 37% và đặt giọng đọc 84%"),patch.object(messagebox,"askyesno",return_value=False),patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
            if snapshot_project()!=editor_before:raise RuntimeError("Declined mix command modified project")
            with patch.object(engine,"choose_mix_command",side_effect=["Giọng đọc 70%; nhạc nền 20%",None]),patch.object(messagebox,"showwarning") as warn,patch.object(messagebox,"askyesno") as approve:
                command_menu.invoke(2);warn.assert_called_once();approve.assert_not_called()
            if snapshot_project()!=editor_before:raise RuntimeError("Invalid mix command changed sliders")
            with patch.object(engine,"choose_mix_command",return_value="Giữ tiếng môi trường ở 37% và đặt giọng đọc 84%"),patch.object(messagebox,"askyesno",return_value=True) as approve,patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
                desc=approve.call_args.args[1]
                if "25% → 37%" not in desc or "61% → 84%" not in desc:raise RuntimeError("Mix confirmation differs from selected values")
            from dataclasses import replace
            if snapshot_project()!=replace(editor_before,ambient_volume=37,voice_volume=84):
                raise RuntimeError("Approved mix command changed unrelated project state")
            ambient_level.set(editor_before.ambient_volume);voice_level.set(editor_before.voice_volume)
            files.append(a);before_transition=snapshot_project()
            with patch.object(engine,"choose_mix_command",return_value="Giảm chuyển cảnh xuống 0,2 giây và đặt giọng đọc 90%"),patch.object(messagebox,"askyesno",return_value=False),patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
            if snapshot_project()!=before_transition:raise RuntimeError("Declined transition command modified project")
            with patch.object(engine,"choose_mix_command",return_value="Giảm chuyển cảnh xuống 0,2 giây và đặt giọng đọc 90%"),patch.object(messagebox,"askyesno",return_value=True) as approve,patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
                if "0ms → 200ms" not in approve.call_args.args[1]:raise RuntimeError("Transition confirmation missing")
            if snapshot_project()!=replace(before_transition,transition_ms=200,voice_volume=90):raise RuntimeError("Settings command changed unrelated project state")
            before_order=snapshot_project()
            command="Đưa vị trí 2 về vị trí 1; đặt giọng đọc 80%"
            with patch.object(engine,"choose_mix_command",return_value=command),patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
                if "Thứ tự hiện tại:\n01. old.mp4\n02. scene-2.mp4" not in review.call_args.args[2] or "Thứ tự mới:\n01. scene-2.mp4\n02. old.mp4" not in review.call_args.args[2]:raise RuntimeError("Order command review missing")
            if snapshot_project()!=before_order:raise RuntimeError("Declined order command changed project")
            with patch.object(engine,"choose_mix_command",return_value=command),patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
            if snapshot_project()!=replace(before_order,clips=(a,old),manual_order=True,reverse=False,voice_volume=80):raise RuntimeError("Order command changed unrelated project state")
            after_order=snapshot_project()
            with patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(3);render.assert_not_called()
                if "Thứ tự khôi phục:\n01. old.mp4\n02. scene-2.mp4" not in review.call_args.args[2]:raise RuntimeError("Undo review missing")
            if snapshot_project()!=after_order:raise RuntimeError("Cancelled undo changed project")
            voice_level.set(81)
            with patch.object(messagebox,"showwarning") as warn,patch.object(engine,"confirm_assembly_plan") as review:
                command_menu.invoke(3);warn.assert_called_once();review.assert_not_called()
            if snapshot_project()!=replace(after_order,voice_volume=81):raise RuntimeError("Stale undo changed project")
            voice_level.set(80)
            with patch.object(engine,"choose_mix_command",return_value="Hoàn tác lệnh Timeline"),patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
            if snapshot_project()!=before_order:raise RuntimeError("Timeline undo did not restore exact draft")
            with patch.object(messagebox,"showwarning") as warn:command_menu.invoke(3);warn.assert_called_once()
            files.append(b);before_sequence=snapshot_project()
            sequence="Chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; giọng đọc 85%"
            with patch.object(engine,"choose_mix_command",return_value=sequence),patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
                details=review.call_args.args[2]
                if "Bước 1: scene-10.mp4 → old.mp4 → scene-2.mp4" not in details or "Bước 2: scene-10.mp4 → scene-2.mp4 → old.mp4" not in details:raise RuntimeError("Sequence review missing")
            if snapshot_project()!=before_sequence:raise RuntimeError("Cancelled sequence changed project")
            with patch.object(engine,"choose_mix_command",return_value=sequence),patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(engine,"assemble") as render:
                command_menu.invoke(2);render.assert_not_called()
            if snapshot_project()!=replace(before_sequence,clips=(b,a,old),manual_order=True,reverse=False,voice_volume=85):raise RuntimeError("Timeline sequence changed unrelated state")
            with patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(engine,"assemble") as render:
                command_menu.invoke(3);render.assert_not_called()
            if snapshot_project()!=before_sequence:raise RuntimeError("Sequence undo did not restore original draft")
            render_sequence="Dựng chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; giọng đọc 85%; xuất MP4"
            with patch.object(engine,"choose_assembly_command",side_effect=[render_sequence,None]),patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(0);render.assert_not_called()
                details=review.call_args.args[2]
                if not review.call_args.kwargs["require_check"] or "Bước 2: scene-10.mp4 → scene-2.mp4 → old.mp4" not in details or "Lưu kế hoạch cạnh MP4" not in details:raise RuntimeError("Timeline export review missing")
            if snapshot_project()!=before_sequence:raise RuntimeError("Cancelled Timeline export changed project")
            # A declined sequence must not become the source of a subsequent normal command.
            with patch.object(engine,"choose_assembly_command",side_effect=[render_sequence,"Dựng tất cả clip theo thứ tự hiện tại; xuất MP4",None]),patch.object(engine,"confirm_assembly_plan",return_value=False) as review:
                command_menu.invoke(0)
                if "01. old.mp4\n02. scene-2.mp4\n03. scene-10.mp4" not in review.call_args.args[2]:raise RuntimeError("Declined sequence leaked into next command")
            if snapshot_project()!=before_sequence:raise RuntimeError("Timeline export changed editor")
            files[:]=before_order.clips;manual_order.set(before_order.manual_order);reverse.set(before_order.reverse)
            files.pop();transition.set(next(k for k,v in TRANSITIONS.items() if v==editor_before.transition_ms));voice_level.set(editor_before.voice_volume)
            refresh()
            with patch.object(filedialog,"askdirectory",return_value=""), patch.object(engine,"choose_assembly_command") as chooser:
                command_menu.invoke(1);chooser.assert_not_called()
            def fail_dialog(_title,message,**_kwargs):raise RuntimeError(message)
            with patch.object(filedialog,"askdirectory",return_value=str(separate)), patch.object(messagebox,"showerror",side_effect=fail_dialog):
                with patch.object(engine,"choose_assembly_command",side_effect=["Dựng tất cả clip theo tên; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; lưu kế hoạch tự động; kiểm tra sau xuất",None]), patch.object(engine,"confirm_assembly_plan",return_value=False) as review:
                    command_menu.invoke(1)
                    description=review.call_args.args[2]
                    if (not review.call_args.kwargs["require_check"] or "Nguồn riêng" not in description or "9:16" not in description or "scene-2.mp4" not in description or "old.mp4" in description or "old.wav" in description):
                        raise RuntimeError("Independent folder command review is incorrect")
                    if (separate/"exports").exists():raise RuntimeError("Cancelled folder command created output")
                with patch.object(engine,"choose_assembly_command",return_value="Dựng tất cả clip theo tên; xem thử phim"),patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(engine,"assemble",side_effect=lambda *args,**kwargs:args[1]) as render,patch.object(engine,"open_local_video") as open_movie:
                    command_menu.invoke(1)
                    if worker is None:raise RuntimeError("Folder command did not start worker")
                    worker.join(timeout=10)
                    if worker.is_alive():raise RuntimeError("Folder command worker stalled")
                    poll()
                    render.assert_called_once();open_movie.assert_called_once()
                    if (render.call_args.args[0]!=[a,b] or render.call_args.args[2:6]!=("9:16",True,None,False) or render.call_args.kwargs["voice_volume"]!=100 or not render.call_args.kwargs["preview"]):
                        raise RuntimeError("Folder command rendered unrelated editor settings")
                # Exercise a revision through the actual command callback, then
                # assert that only the freshly checked plan reaches the renderer.
                from quality_check import Report
                before_report=Report("Before",suggested_transition_ms=200)
                before_report.add("error","dialogue_timing","Cảnh thử")
                def revise_review(parent,mode,description,**kwargs):
                    if "Mờ chồng 500ms" not in description:raise RuntimeError("Initial transition missing")
                    report=kwargs["check_task"](threading.Event())
                    updated=kwargs["revise_transition"](parent,report)
                    if updated is None or "Mờ chồng 200ms" not in updated or "Cần hoàn tất kiểm tra" not in updated:
                        raise RuntimeError("Revised command description missing")
                    if kwargs["check_task"](threading.Event()).counts()["error"]:
                        raise RuntimeError("Revised command recheck failed")
                    return True
                with patch.object(engine,"choose_assembly_command",return_value="Dựng tất cả clip theo tên; chuyển cảnh 500ms; xem thử phim"),patch.object(engine,"confirm_assembly_plan",side_effect=revise_review),patch.object(engine,"audit_command_plan",side_effect=[before_report,Report("After")]),patch.object(messagebox,"askyesno",return_value=True),patch.object(engine,"assemble",side_effect=lambda *args,**kwargs:args[1]) as render,patch.object(engine,"open_local_video"):
                    command_menu.invoke(1)
                    if worker is None:raise RuntimeError("Revised command did not start worker")
                    worker.join(timeout=10)
                    if worker.is_alive():raise RuntimeError("Revised command worker stalled")
                    poll()
                    render.assert_called_once()
                    if render.call_args.kwargs["transition_ms"]!=200:raise RuntimeError("Renderer used old transition")
            if snapshot_project()!=editor_before:raise RuntimeError("Folder workflow modified open project")
            resume_plan=save_edit_project(Path(test_dir).resolve()/"resume.cstudio.json",EditProject((a,b),manual_order=True))
            with patch.object(engine,"choose_recent_project",return_value=str(resume_plan)),patch.object(messagebox,"askyesno",return_value=True),patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(4);render.assert_not_called()
                if not review.call_args.kwargs["require_check"] or "Không thấy MP4 cùng tên" not in review.call_args.args[2]:raise RuntimeError("Missing resume check requirement")
            candidate=resume_plan.with_name("resume.mp4");candidate.write_bytes(b"fixture")
            with patch.object(engine,"choose_recent_project",return_value=str(resume_plan)),patch.object(messagebox,"askyesno",return_value=True),patch("quality_gui.open_quality") as review,patch.object(engine,"assemble") as render:
                command_menu.invoke(4);render.assert_not_called();review.assert_called_once()
            if snapshot_project()!=editor_before:raise RuntimeError("Saved render resume modified open editor")
            files.clear();ratio.set("9:16");audio.set("");voice_level.set(100);update_project_indicator()
            with patch.object(filedialog,"askdirectory",return_value=str(separate)),patch.object(engine,"choose_assembly_command",return_value=None) as chooser:
                command_menu.invoke(0);chooser.assert_called_once()
            if files or (separate/"exports").exists():raise RuntimeError("Empty editor folder fallback mutated state")
            # Recover a project with sources split across two moved directories.
            before_recovery=snapshot_project()
            old_video=Path(test_dir).resolve()/"recovery-video";old_voice=Path(test_dir).resolve()/"recovery-voice"
            old_video.mkdir();old_voice.mkdir()
            moved_clip=old_video/"recovery.mp4";moved_voice=old_voice/"voice.wav"
            moved_clip.write_bytes(b"fixture");moved_voice.write_bytes(b"fixture")
            recovery_file=Path(test_dir).resolve()/"recover.cstudio.json"
            save_edit_project(recovery_file,EditProject((moved_clip,),audio=moved_voice))
            saved_bytes=recovery_file.read_bytes()
            new_video=old_video.rename(old_video.with_name("new-video"))
            new_voice=old_voice.rename(old_voice.with_name("new-voice"))
            with patch.object(engine,"choose_recent_project",return_value=str(recovery_file)),patch.object(messagebox,"askyesno",return_value=True),patch.object(filedialog,"askdirectory",side_effect=[str(new_video),""]),patch.object(engine,"confirm_assembly_plan") as confirm:
                open_project_ui();confirm.assert_not_called()
            if snapshot_project()!=before_recovery:raise RuntimeError("Cancelled recovery changed open project")
            with patch.object(engine,"choose_recent_project",return_value=str(recovery_file)),patch.object(messagebox,"askyesno",return_value=True),patch.object(filedialog,"askdirectory",side_effect=[str(new_video),str(new_voice)]),patch.object(engine,"confirm_assembly_plan",return_value=True) as confirm:
                open_project_ui()
                confirm.assert_called_once()
                if "new-video" not in confirm.call_args.args[2] or "new-voice" not in confirm.call_args.args[2]:
                    raise RuntimeError("Recovery confirmation did not list both source folders")
            if files!=[new_video/moved_clip.name] or Path(audio.get())!=new_voice/moved_voice.name or recovery_file.read_bytes()!=saved_bytes:
                raise RuntimeError("Multi-folder recovery did not restore expected sources")
            direct_file=save_edit_project(Path(test_dir).resolve()/"direct.cstudio.json",EditProject((new_video/moved_clip.name,),ratio="16:9"))
            before_direct=snapshot_project()
            with patch.object(engine,"choose_recent_project",side_effect=AssertionError("Direct recovery must not open chooser")),patch.object(messagebox,"askyesno",return_value=False):
                if open_project_ui(direct_file,owner=root):raise RuntimeError("Declined direct project open returned success")
            if snapshot_project()!=before_direct:raise RuntimeError("Declined direct open modified current project")
            with patch.object(engine,"choose_recent_project",side_effect=AssertionError("Direct recovery must not open chooser")),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",return_value=None):
                if open_project_ui(direct_file,owner=root):raise RuntimeError("Cancelled unsaved changes prompt returned success")
            if snapshot_project()!=before_direct:raise RuntimeError("Cancelled direct open modified current project")
            with patch.object(engine,"choose_recent_project",side_effect=AssertionError("Direct recovery must not open chooser")),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",return_value=False),patch.object(engine,"record_recent_project",return_value=""):
                if not open_project_ui(direct_file,owner=root):raise RuntimeError("Direct recovery project failed to open")
            if files!=[new_video/moved_clip.name] or ratio.get()!="16:9" or audio.get():raise RuntimeError("Direct recovery restored wrong settings")
            # A linked post-production draft is also bound to the exact saved bytes.
            from planning_workspace import PlanningDraftGuard
            import hashlib
            direct_bytes=direct_file.read_bytes()
            draft_guard=PlanningDraftGuard(direct_file,hashlib.sha256(direct_bytes).hexdigest())
            ratio.set("9:16");before_linked_open=snapshot_project()
            with patch.object(messagebox,"askyesno",return_value=False),patch.object(PlanningDraftGuard,"verify",side_effect=AssertionError("Unapproved draft access")):
                if open_project_ui(direct_file,owner=root,journal_guard=draft_guard):raise RuntimeError("Declined linked draft reported success")
            if snapshot_project()!=before_linked_open:raise RuntimeError("Declined linked draft replaced project")
            def change_draft(*args,**kwargs):
                direct_file.write_bytes(direct_bytes+b" ")
                return False
            with patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",side_effect=change_draft) as confirm,patch.object(messagebox,"showerror") as warning:
                if open_project_ui(direct_file,owner=root,journal_guard=draft_guard):raise RuntimeError("Changed linked draft opened")
                confirm.assert_called_once();warning.assert_called_once()
            if snapshot_project()!=before_linked_open:raise RuntimeError("Changed linked draft replaced project")
            direct_file.write_bytes(direct_bytes)
            with patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",return_value=False),patch.object(engine,"record_recent_project",return_value=""):
                if not open_project_ui(direct_file,owner=root,journal_guard=draft_guard):raise RuntimeError("Exact linked draft failed to open")
            if ratio.get()!="16:9":raise RuntimeError("Linked draft restored wrong settings")
            checked_before=snapshot_project()
            quick_text.set("Xuất dự án đang mở")
            with patch.object(engine,"choose_assembly_command",side_effect=AssertionError("Preset must not ask for command again")),patch.object(engine,"confirm_assembly_plan",return_value=False) as review,patch.object(filedialog,"asksaveasfilename",side_effect=AssertionError("Unconfirmed export opened picker")),patch.object(engine,"assemble") as render:
                quick_button.invoke()
                if not review.call_args.kwargs["require_check"] or "Lưu kế hoạch cạnh MP4" not in review.call_args.args[2] or "Sau xuất:" not in review.call_args.args[2]:
                    raise RuntimeError("Checked export disabled required steps")
                review.assert_called_once();render.assert_not_called()
            with patch.object(engine,"confirm_assembly_plan",return_value=True),patch.object(messagebox,"showerror") as error,patch.object(engine,"assemble") as render:
                command_menu.invoke(6);error.assert_called_once();render.assert_not_called()
            from quality_check import Report
            def approve_checked_export(parent,mode,description,**kwargs):
                report=kwargs["check_task"](threading.Event())
                if report.counts()["error"]:raise RuntimeError("Fixture preflight failed")
                return True
            def valid_checked_export(project,cancel_event):
                if project!=checked_before:raise RuntimeError("Export changed saved editor settings")
                return Report("Fixture"),command_input_manifest(project)
            with patch.object(engine,"confirm_assembly_plan",side_effect=approve_checked_export),patch.object(engine,"audit_guarded_command",side_effect=valid_checked_export),patch.object(filedialog,"asksaveasfilename",return_value="") as output,patch.object(engine,"assemble") as render:
                quick_button.invoke();output.assert_called_once();render.assert_not_called()
            # Mutating editor settings while the output picker is open must block.
            def change_in_picker(**kwargs):
                ratio.set("9:16")
                return str(Path(test_dir)/"must-not-exist.mp4")
            with patch.object(engine,"confirm_assembly_plan",side_effect=approve_checked_export),patch.object(engine,"audit_guarded_command",side_effect=valid_checked_export),patch.object(filedialog,"asksaveasfilename",side_effect=change_in_picker),patch.object(messagebox,"showwarning") as warn,patch.object(engine,"assemble") as render:
                command_menu.invoke(6);warn.assert_called_once();render.assert_not_called()
            ratio.set("16:9")
            if snapshot_project()!=checked_before or (Path(test_dir)/"must-not-exist.mp4").exists():raise RuntimeError("Checked export changed project or wrote cancelled output")
            # Open from the historical journal, not just from an unbound path.
            from comfy_bridge import begin_movie_run,load_movie_run,movie_project_digest,make_movie_recovery_project_guard,record_movie_run_stage
            journal_folder=Path(test_dir).resolve()/"journal-open";journal_folder.mkdir()
            journal_project=save_edit_project(journal_folder/"film.cstudio.json",EditProject((new_video/moved_clip.name,),ratio="16:9"))
            journal_path=begin_movie_run(journal_project,journal_folder/"movie.mp4",movie_project_digest(journal_project))
            guard=make_movie_recovery_project_guard(load_movie_run(journal_path))
            ratio.set("9:16");before_journal_open=snapshot_project()
            def advance_journal(*args,**kwargs):
                record_movie_run_stage(journal_path,"prepared")
                return False
            with patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",side_effect=advance_journal) as confirm,patch.object(messagebox,"showerror") as warning:
                if open_project_ui(journal_project,owner=root,journal_guard=guard):raise RuntimeError("Changed journal opened stale project")
                confirm.assert_called_once();warning.assert_called_once()
            if snapshot_project()!=before_journal_open:raise RuntimeError("Stale journal replaced the open draft")
            guard=make_movie_recovery_project_guard(load_movie_run(journal_path))
            with patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",return_value=False),patch.object(engine,"record_recent_project",return_value=""):
                if not open_project_ui(journal_project,owner=root,journal_guard=guard):raise RuntimeError("Fresh journal project failed to open")
            if ratio.get()!="16:9" or "dự án phục hồi" not in status.get():raise RuntimeError("Recovery next-step guidance missing")
            files.clear();audio.set("");ratio.set(before_recovery.ratio);ambient_level.set(before_recovery.ambient_volume)
            project_baseline=None;project_display="Chưa lưu dự án";update_project_indicator();refresh()
            # On Windows ffprobe may still hold a fixture open after refresh.
            # Drain the actual preview thread before TemporaryDirectory deletes it.
            if preview_thread is not None:
                preview_thread.join(timeout=50)
                if preview_thread.is_alive():raise RuntimeError("Preview worker did not release smoke media")
            poll_preview()

        from voice_bridge_gui import open_voice_bridge
        from quick_voice_gui import open_quick_voice
        open_quick_voice(root,smoke=True)
        from quick_timeline_gui import open_quick_timeline
        from quick_voice import ClipInfo as TimelineClip,Turn as TimelineTurn
        with tempfile.TemporaryDirectory(prefix="creative-timeline-smoke-") as timeline_folder:
            audio=Path(timeline_folder)/"voice.wav";audio.write_bytes(b"fixture")
            clip=TimelineClip(Path(timeline_folder)/"clip.mp4",8.,384000,"h264",720,1280,0.,"")
            open_quick_timeline(root,clip,[TimelineTurn(1000,2500,"Lời thoại thử","Đinh","replace",replacement=audio)],
                                lambda _:None,smoke=True)
        open_voice_bridge(root,smoke=True,palette=UI_COLORS)
        from local_voice_gui import open_local_voice
        open_local_voice(root,smoke=True,palette=UI_COLORS)
        from local_dialogue_gui import open_local_dialogue
        open_local_dialogue(root,smoke=True,palette=UI_COLORS,on_audio=lambda *_args,**_kwargs:True,scene=True,scene_budget=8)
        from lip_sync_gui import open_lip_sync
        open_lip_sync(root,smoke=True)
        open_lip_sync(root,smoke=True,video="shot-001.mp4",voice="voice.wav",input_guard=lambda:None,on_import=lambda *_:True)
        modal=tk.Toplevel(root);modal.transient(root);modal.update_idletasks();modal.grab_set()
        open_voice_bridge(modal,smoke=True,scene=True,initial_text="Chào em",palette=UI_COLORS,character="Ninh")
        if modal.grab_current()!=modal:raise RuntimeError("Voice dialog did not restore parent modal")
        open_local_voice(modal,smoke=True,scene=True,initial_text="Chào em",palette=UI_COLORS,character="Ninh")
        if modal.grab_current()!=modal:raise RuntimeError("Local Voice AI did not restore parent modal")
        open_local_dialogue(modal,smoke=True,palette=UI_COLORS)
        if modal.grab_current()!=modal:raise RuntimeError("Dialogue workspace did not restore parent modal")
        modal.destroy()
        open_voice_library(smoke=True)
        quality_dialog(smoke=True)
        postflight_dialog(smoke=True)
        experience_dialog(smoke=True)
        from planner_gui import open_planner
        opened=[];linked_calls=[]
        def cancel_fixture_export(path,owner,guard,close_planner,workspace,folder,hint):
            linked_calls.append((path,guard,folder,hint))
            # The actual renderer is not needed to exercise the planner callback.
            return False
        open_planner(root,UI_COLORS,ratio.get(),smoke=True,on_play=opened.append,on_checked_export=cancel_fixture_export)
        if len(linked_calls)!=1 or linked_calls[0][0]!=linked_calls[0][1].project or linked_calls[0][2].name!="draft-progress-fixture" or linked_calls[0][3]["sha256"]!=linked_calls[0][1].digest:
            raise RuntimeError("Planner linked export confirmation did not preserve the exact handoff")
        if (len(opened)!=2 or opened[0].name!="shot-001.mp4" or opened[1].name!="shot-001.mp4"
                or not opened[1].parent.name.startswith("creative-studio-backup-001-")):
            raise RuntimeError("Scene review or archive preview did not open selected clip")
        root.update_idletasks()
        root.update()
        destroy_window()
        return
    root.mainloop()


if __name__ == "__main__":
    # Windows redirected stdout/stderr can default to an ANSI code page that
    # cannot represent Vietnamese progress. Keep CLI output deterministic.
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    if len(sys.argv)>1 and sys.argv[1]=="check-resume":
        resume_parser=argparse.ArgumentParser(description="Đối chiếu nguồn kế hoạch đã lưu mà không dựng hay ghi tệp.")
        resume_parser.add_argument("project")
        resume_args=resume_parser.parse_args(sys.argv[2:])
        try:
            receipt=inspect_saved_render(resume_args.project)
            if receipt.movie_identity is not None:
                resume_parser.exit(2,"MP4 cùng tên đã có; chỉ kiểm tra phim độc lập, không giả định nguồn khớp.\n")
            evidence=read_saved_source_evidence(receipt)
            report,guard,comparison=audit_saved_render_resume(receipt,receipt.project,evidence)
            print(report.text())
            raise SystemExit(0 if guard is not None and comparison is not None and comparison[0]=="match" else 2)
        except (OSError,ValueError,RuntimeError) as error:resume_parser.exit(2,"Chưa xác minh được nguồn: "+str(error)+"\n")
    if len(sys.argv)>1 and sys.argv[1]=="render-project":
        project_parser=argparse.ArgumentParser(description="Dựng MP4 từ dự án Creative Studio Lite đã lưu.")
        project_parser.add_argument("project");project_parser.add_argument("--out",required=True)
        project_parser.add_argument("--verify",action="store_true",help="Kiểm tra kỹ thuật trước và sau khi dựng.")
        project_args=project_parser.parse_args(sys.argv[2:])
        try:render_edit_project(project_args.project,project_args.out,verify=project_args.verify)
        except ProjectVerificationError as error:project_parser.exit(2,f"Lỗi kiểm tra dự án: {error}\n")
        except Exception as error:project_parser.exit(1,f"Lỗi dựng dự án: {error}\n")
        raise SystemExit(0)
    parser = argparse.ArgumentParser(description="Creative Studio Lite: dựng MP4 cục bộ")
    parser.add_argument("clips", nargs="*")
    parser.add_argument("--out")
    parser.add_argument("--ratio", choices=RATIOS, default="9:16")
    parser.add_argument("--mute", action="store_true")
    parser.add_argument("--audio")
    parser.add_argument("--music")
    parser.add_argument("--music-volume",type=int,choices=VOLUME_LEVELS,default=25)
    parser.add_argument("--ambient-volume",type=int,choices=VOLUME_LEVELS,default=0)
    parser.add_argument("--voice-volume",type=int,choices=VOLUME_LEVELS,default=100)
    parser.add_argument("--subtitles")
    parser.add_argument("--asr-model")
    parser.add_argument("--asr-worker",nargs=4,help=argparse.SUPPRESS)
    parser.add_argument("--command")
    parser.add_argument("--clips-folder")
    parser.add_argument("--dialogue-folder")
    parser.add_argument("--dialogue-script",help="Danh sách TXT: số cảnh | tên giọng | lời thoại.")
    parser.add_argument("--voice-library",help="Tệp thư viện Piper đã lưu, chỉ dùng với lệnh tạo giọng theo kịch bản.")
    parser.add_argument("--transition-ms",type=int,choices=list(TRANSITIONS.values()),default=0)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--ui-smoke", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.clips_folder:
        if args.clips or not args.command:parser.error("--clips-folder cần --command và không dùng kèm danh sách clip.")
        try:args.clips=clips_from_folder(args.clips_folder)
        except (ValueError,OSError) as error:parser.error(str(error))
    if (args.dialogue_folder or args.dialogue_script) and (not args.command or not args.clips):parser.error("Lời thoại tự động cần clip và --command.")
    if args.voice_library and (not args.command or not args.clips):parser.error("--voice-library cần clip và --command.")
    if args.asr_worker:
        asr_worker(*args.asr_worker)
    elif args.clips:
        if not args.out and not args.command:
            parser.error("Cần --out.")
        if args.command:
            plan=parse_command(args.command,len(args.clips),args.ratio,args.mute,args.reverse,bool(args.audio),bool(args.subtitles),args.transition_ms,bool(args.music),bool(args.asr_model),music_volume=args.music_volume,ambient_volume=args.ambient_volume,voice_volume=args.voice_volume)
            if args.voice_library and not plan.piper_script:parser.error("--voice-library chỉ dùng với lệnh Piper theo kịch bản.")
            profiles=load_voice_library(project_path(Path(args.voice_library).expanduser().absolute())) if args.voice_library else None
            effective_dialogue=resolve_command_dialogue(plan,args.clips,folder=args.dialogue_folder,voice_profiles=profiles,script=args.dialogue_script)
            media=resolve_command_media(plan,args.clips,audio=args.audio,subtitles=args.subtitles,music=args.music)
            if plan.check_only and args.out:parser.error("Chỉ kiểm tra dự án không dùng --out.")
            checked_inputs=None
            project=command_project_snapshot(plan,args.clips,**media,asr_model=args.asr_model,dialogue=effective_dialogue)
            if plan.check_only or plan.check_before:
                report,checked_inputs=audit_guarded_command(project)
                print(report.text())
                if report.counts()["error"]:raise SystemExit(2)
                if plan.check_only:raise SystemExit(0)
                if checked_inputs is None:parser.exit(2,"Chưa có dấu kiểm tra nguồn; chưa xuất MP4.\n")
            try:
                guard=checked_inputs if checked_inputs is not None else command_input_manifest(project,full=True)
                if checked_inputs is not None:verify_command_inputs(project,guard)
            except (OSError,ValueError,ProjectVerificationError) as error:
                parser.exit(2,"Chưa xuất MP4: "+str(error)+"\n")
            output=resolve_command_output(plan,args.clips,args.out)
            if output is None:parser.error("Cần --out hoặc lệnh lưu phim tự động.")
            if not args.out:output=prepare_command_output(args.clips,output,save_plan=plan.save_plan)
            saved_plan=journal=encoded_receipt=None
            if plan.save_plan:
                saved_plan,history_warning=save_command_recovery(output,project)
                print(f"Kế hoạch đã lưu: {saved_plan}"+history_warning,flush=True)
            if saved_plan is not None:
                try:verify_command_inputs(project,guard)
                except ProjectVerificationError as error:parser.exit(2,"Chưa xuất MP4: "+str(error)+"\n")
            if saved_plan is not None and checked_inputs is not None:
                try:journal=begin_render_journal(saved_plan,plan.audit_after,expected_project=project,source_guard=guard)
                except (OSError,ValueError,RuntimeError) as error:print("Không lưu được nhật ký chuẩn bị: "+str(error))
            review_info={}
            try:
                movie=assemble(args.clips,output,plan.ratio,plan.mute,media["audio"],plan.reverse,subtitles=media["subtitles"],transition_ms=plan.transition_ms,music=media["music"],music_volume=plan.music_volume,asr_model=args.asr_model if plan.use_asr else None,ambient_volume=plan.ambient_volume,voice_volume=plan.voice_volume,preserve_order=plan.preserve_order,preview=plan.preview_only,dialogue=effective_dialogue,review_info=review_info,
                    source_check=lambda:verify_command_inputs(project,guard))
            except ProjectVerificationError as error:
                parser.exit(2,"Chưa xuất MP4: "+str(error)+"\n")
            print(f"Phim đã lưu: {movie}")
            if plan.audit_after or journal is not None:
                from production_memory import snapshot
                settings=snapshot(plan.ratio,plan.transition_ms,plan.mute,media["audio"],effective_dialogue,media["music"],plan.ambient_volume,plan.voice_volume,plan.music_volume)
            if journal is not None:
                try:encoded_receipt=record_render_encoded(journal,movie,settings,review_info)
                except (OSError,ValueError,RuntimeError) as error:print("Không lưu được mốc xuất: "+str(error))
            if plan.audit_after:
                try:
                    report=command_output_review(movie,settings,review_info)
                    if not report.counts()["error"]:verify_command_inputs(project,guard)
                except Exception as error:parser.exit(2,f"MP4 đã lưu; kiểm tra sau xuất chưa hoàn tất: {error}\n")
                print(report.text())
                if encoded_receipt is not None:
                    try:record_render_review(encoded_receipt,report)
                    except (OSError,ValueError,RuntimeError) as error:print("Không lưu được mốc kiểm tra: "+str(error))
                if report.counts()["error"]:raise SystemExit(2)
        else:
            assemble(args.clips, args.out, args.ratio, args.mute, args.audio, args.reverse,subtitles=args.subtitles,transition_ms=args.transition_ms,music=args.music,music_volume=args.music_volume,asr_model=args.asr_model,ambient_volume=args.ambient_volume,voice_volume=args.voice_volume)
    else:
        gui(smoke=args.ui_smoke)

