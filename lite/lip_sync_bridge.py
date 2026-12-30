"""Optional local FaceFusion CPU bridge. No model or dependency installation."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
import hashlib
import re
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import struct
import wave

from creative_studio_lite import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS, executable, probe, run_ffmpeg, publish_exclusive

MAX_CLIP_SECONDS = 8.1
MAX_ENGINE_SECONDS = 45 * 60
LIP_SYNC_METADATA_KEY = "creative_studio_lip_sync"
PCM_ACTIVITY_DBFS = -55


@dataclass(frozen=True)
class LipSyncAssessment:
    compared_frames: int
    changed_frames: int
    inference_seconds: float
    active_frames: int
    active_changed_frames: int

    @property
    def can_import(self):
        return 0 < self.active_changed_frames <= self.active_frames <= self.compared_frames

    @property
    def status(self):
        return (f"Khung khác: {self.changed_frames}/{self.compared_frames}; có tín hiệu: {self.active_changed_frames}/{self.active_frames} khung khác; "
                f"xử lý {self.inference_seconds:.1f} giây. "
                + ("Cần xem và duyệt khẩu hình bằng mắt." if self.can_import else "Không đổi tại phần có tín hiệu; không nhập tự động."))


@dataclass(frozen=True)
class LipSyncResult:
    folder: Path
    review: Path
    editor: Path
    speech_delay_ms: int = 0
    speech_tail_ms: int = 0
    voice_sha256: str | None = None
    comparison: Path | None = None
    report: Path | None = None
    assessment: LipSyncAssessment | None = None
    video_sha256: str | None = None


def checked_lip_sync_window(delay_ms=0,tail_ms=0):
    """Use exactly the supported movie transition lengths, not free-form delays."""
    from creative_studio_lite import TRANSITIONS
    if any(type(n) is not int or n not in TRANSITIONS.values() for n in (delay_ms,tail_ms)):
        raise ValueError("Khoảng mờ chồng khẩu hình không hợp lệ.")
    return delay_ms,tail_ms


@dataclass(frozen=True)
class SealedLipSyncResult:
    result: LipSyncResult
    review_sha256: str
    editor_sha256: str
    comparison_sha256: str | None = None
    report_sha256: str | None = None


def _result_digest(path, cancel):
    from creative_studio_lite import input_stat_signature, project_path
    path=Path(path)
    if path.is_symlink() or project_path(path)!=path or not path.is_file():
        raise ValueError("Tệp kết quả khẩu hình không hợp lệ.")
    expected=input_stat_signature(path.stat())
    if expected[0]<=0:raise ValueError("Tệp kết quả trống.")
    digest=hashlib.sha256()
    with path.open("rb") as src:
        handle=input_stat_signature(os.fstat(src.fileno()))
        # Windows path-stat and fstat may report different creation/change
        # timestamps for a hard-linked file. Match size, mtime and identity
        # across the two views; independently require each view to stay stable.
        def identity(sig):return sig[:2]+sig[3:]
        if identity(handle)!=identity(expected):raise ValueError("Kết quả đã đổi.")
        while True:
            _check_cancel(cancel)
            chunk=src.read(1024*1024)
            if not chunk:break
            digest.update(chunk)
        if input_stat_signature(os.fstat(src.fileno()))!=handle:raise ValueError("Kết quả đã đổi.")
    if input_stat_signature(path.stat())!=expected or path.is_symlink():raise ValueError("Kết quả đã đổi.")
    return digest.hexdigest()


def seal_lip_sync_result(result, cancelled=None):
    """Seal all four distinct artifacts of this run, not arbitrary paths."""
    from creative_studio_lite import project_path
    cancel=cancelled or threading.Event()
    if not isinstance(result,LipSyncResult):raise ValueError("Thiếu kết quả khẩu hình của phiên này.")
    checked_lip_sync_window(result.speech_delay_ms,result.speech_tail_ms)
    if any(not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha) for sha in (result.voice_sha256,result.video_sha256)):
        raise ValueError("Thiếu dấu SHA-256 nguồn của phiên khẩu hình.")
    a=result.assessment
    if (not isinstance(a,LipSyncAssessment) or any(type(n) is not int for n in (a.compared_frames,a.changed_frames,a.active_frames,a.active_changed_frames))
            or not 0<=a.changed_frames<=a.compared_frames<=205 or not 0<a.active_frames<=a.compared_frames
            or not 0<=a.active_changed_frames<=min(a.active_frames,a.changed_frames)
            or a.changed_frames-a.active_changed_frames>a.compared_frames-a.active_frames
            or not math.isfinite(a.inference_seconds) or a.inference_seconds<0):
        raise ValueError("Thiếu báo cáo kiểm tra khẩu hình hợp lệ.")
    folder=result.folder
    if (folder.is_symlink() or project_path(folder)!=folder or not folder.is_dir()
            or result.review!=folder/"Xem-thu-khau-hinh.mp4" or result.editor!=folder/"Canh-da-chinh.mp4"
            or result.comparison!=folder/"So-sanh-khau-hinh.mp4" or result.report!=folder/"Kiem-tra-khau-hinh.txt"
            or os.path.samefile(result.review,result.editor)):
        raise ValueError("Các bản kết quả khẩu hình không hợp lệ.")
    files=(result.review,result.editor,result.comparison,result.report)
    if any(os.path.samefile(p,q) for i,p in enumerate(files) for q in files[i+1:]):
        raise ValueError("Các tệp kết quả không phân biệt được.")
    if result.report.read_text(encoding="utf-8")!=_assessment_report(a):
        raise ValueError("Báo cáo kiểm tra không khớp kết quả.")
    sealed=SealedLipSyncResult(result,*(_result_digest(p,cancel) for p in files))
    if sealed.review_sha256==sealed.editor_sha256:raise ValueError("Bản xem thử và bản dựng không phân biệt được.")
    return sealed


def verify_lip_sync_result(sealed,cancelled=None):
    if not isinstance(sealed,SealedLipSyncResult) or seal_lip_sync_result(sealed.result,cancelled)!=sealed:
        raise ValueError("Kết quả khẩu hình đã đổi sau khi xử lý. Chạy lại hoặc nhập riêng bằng Tiến độ cảnh.")


def lip_sync_voice_digest(path,cancelled=None):
    """Full file SHA-256, with stable path/open-handle identity checks."""
    return _result_digest(Path(path).resolve(strict=True),cancelled or threading.Event())


def lip_sync_alignment_note(info,source,delay,tail,cancelled=None):
    """Inspect an optional local provenance hint, not proof of actual mouth motion."""
    tags=(info.get("format") or {}).get("tags") or {}
    if not isinstance(tags,dict) or LIP_SYNC_METADATA_KEY not in tags:return None
    raw=tags[LIP_SYNC_METADATA_KEY]
    match=re.fullmatch(r"v1:([a-f0-9]{64}):(0|200|300|500):(0|200|300|500)",raw) if isinstance(raw,str) else None
    if not match:return "warning","Dấu thiết lập khẩu hình không hợp lệ; cần xem lại."
    expected,head,end=match.groups()
    if (int(head),int(end))!=(delay,tail):
        return "warning",f"Mờ chồng khẩu hình đã đổi ({head}/{end} ms → {delay}/{tail} ms); cần đồng bộ lại và xem thử."
    if not isinstance(source,(str,Path)):
        return "warning","Không còn bản thu riêng theo cảnh khớp với dấu khẩu hình; cần xem lại."
    try:actual=lip_sync_voice_digest(source,cancelled)
    except (OSError,ValueError):return "warning","Không đối chiếu được bản thu khẩu hình; cần xem lại."
    if actual!=expected:return "warning","Bản thu đã đổi so với dấu khẩu hình; cần đồng bộ lại và xem thử."
    return "info","Bản thu và mờ chồng khớp dấu thiết lập khẩu hình; chưa xác nhận chuyển động môi."


def _file(value, suffixes):
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in suffixes:
        raise ValueError("Chọn đúng loại tệp trên máy.")
    return path


def _duration(data, stream):
    value = float(stream.get("duration") or data["format"]["duration"])
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Không đọc được thời lượng hợp lệ.")
    return value


def _video(data):
    for stream in data["streams"]:
        if stream.get("codec_type") == "video" and not stream.get("disposition", {}).get("attached_pic"):
            return stream
    raise ValueError("Tệp không có video.")


def _audio(data):
    for stream in data["streams"]:
        if stream.get("codec_type") == "audio":
            return stream
    raise ValueError("Tệp không có âm thanh.")


def _check_cancel(cancel):
    if cancel.is_set():
        raise RuntimeError("Đã dừng khẩu hình.")


def facefusion_command(python, engine, voice, video, result, work):
    """Fixed local processor, CPU only, one worker thread, no shell."""
    return [str(python), str(engine), "headless-run",
            "--config-path", str(work/"bridge.ini"), "--temp-path", str(work/"temp"),
            "--jobs-path", str(work/"jobs"), "--source-paths", str(voice),
            "--target-path", str(video), "--output-path", str(result),
            "--processors", "lip_syncer", "--lip-syncer-model", "edtalk_256",
            "--face-selector-mode", "one", "--face-selector-order", "large-small",
            "--execution-providers", "cpu", "--execution-thread-count", "1",
            "--video-memory-strategy", "strict", "--output-video-encoder", "libx264",
            "--output-video-scale", "1.0", "--output-video-fps", "25"]


def _stop_engine(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run([str(Path(os.environ.get("SystemRoot", r"C:\Windows"))/"System32"/"taskkill.exe"),
                            "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.wait()


def _python_and_repo(python, repo):
    # Keep a venv's python symlink path; resolving it to the base interpreter
    # would silently bypass the selected environment on Linux.
    python = Path(os.path.abspath(os.path.expanduser(os.fspath(python))))
    if not python.is_file() or not python.name.lower().startswith("python"):
        raise ValueError("Chọn python.exe của môi trường FaceFusion đã cài.")
    repo = Path(repo).expanduser().resolve(strict=True)
    if not repo.is_dir() or not (repo/"facefusion.py").is_file():
        raise ValueError("Chọn thư mục FaceFusion có facefusion.py.")
    return python, repo


def engine_environment(python, ffmpeg):
    env = dict(os.environ)
    # Prevent an unrelated Python/Conda session from loading the wrong libraries.
    for key in ("PYTHONHOME","PYTHONPATH","CONDA_PREFIX","CONDA_READY","CONDA_DEFAULT_ENV"):
        env.pop(key,None)
    folder=Path(python).parent
    prefix=folder.parent if folder.name.lower() in ("bin","scripts") else folder
    paths=[str(folder)]
    if (prefix/"conda-meta").is_dir():
        env["CONDA_PREFIX"]=str(prefix)
        paths += [str(prefix/"Library"/"bin"),str(prefix/"Scripts"),str(prefix/"bin")]
    paths.append(str(Path(ffmpeg).parent))
    env["PATH"]=os.pathsep.join(paths+[env.get("PATH","")])
    env.update({"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1",
                "CUDA_VISIBLE_DEVICES":"-1"})
    return env


def _run_child(command, cwd, ffmpeg, cancel, timeout, *, capture=False):
    env=engine_environment(command[0],ffmpeg)
    settings={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    deadline=time.monotonic()+timeout
    _check_cancel(cancel)
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                              stdout=logs,stderr=logs,shell=False,**settings) as process:
            try:
                while process.poll() is None:
                    if cancel.wait(.25):
                        raise RuntimeError("Đã dừng khẩu hình.")
                    if time.monotonic()>=deadline:
                        raise RuntimeError("Đã đạt giới hạn thời gian chờ FaceFusion.")
            finally:
                _stop_engine(process)
            logs.seek(0,os.SEEK_END)
            logs.seek(max(0,logs.tell()-(131072 if capture and not process.returncode else 1800)))
            output=logs.read().decode("utf-8","replace")
            if process.returncode:
                raise RuntimeError("FaceFusion báo lỗi: "+output)
    _check_cancel(cancel)
    return output if capture else ""


def _run_engine(command,cwd,ffmpeg,cancel):
    return _run_child(command,cwd,ffmpeg,cancel,MAX_ENGINE_SECONDS)


def available_ram_mib():
    """Report available physical RAM, not GPU shared memory; None if unknown."""
    try:
        if os.name=="nt":
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[
                    (name,ctypes.c_ulonglong) for name in ("total","available","page_total","page_available",
                        "virtual_total","virtual_available","extended")]
            status=MemoryStatus()
            status.length=ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.available//(1024*1024)
        elif Path("/proc/meminfo").is_file():
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])//1024
    except (OSError,ValueError,AttributeError):
        pass
    return None


def suggest_python(repo):
    """Only inspect conventional environment locations, not the whole drive."""
    repo=Path(repo).expanduser()
    exe="python.exe" if os.name=="nt" else "bin/python"
    paths=[repo/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python"),
           repo/"venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")]
    bases=[Path.home()/"miniconda3",Path.home()/"anaconda3",Path.home()/"miniforge3"]
    if os.environ.get("LOCALAPPDATA"):
        bases.append(Path(os.environ["LOCALAPPDATA"])/"miniconda3")
    paths += [base/"envs"/"facefusion"/exe for base in bases]
    for path in paths:
        if path.is_file():
            return Path(os.path.abspath(path))
    return None


@dataclass(frozen=True)
class SetupReport:
    ram_mib: int | None

    @property
    def status(self):
        message="Đã nhận diện Python CPU và CLI EDTalk."
        if self.ram_mib is not None:
            message+=f" RAM khả dụng: {self.ram_mib/1024:.1f} GB."
            if self.ram_mib<3072:
                message+=" RAM thấp; nên đóng bớt ứng dụng trước khi thử."
        return message+" Chưa kiểm tra trọng số hoặc chất lượng khẩu hình."


def check_lip_sync_setup(python,repo,*,cancelled=None):
    """Check selected interpreter and CLI only, without invoking inference."""
    cancel=cancelled or threading.Event()
    _check_cancel(cancel)
    python,repo=_python_and_repo(python,repo)
    ffmpeg=executable("ffmpeg")
    executable("ffprobe")
    try:
        output=_run_child([str(python),"-I","-c",
             "import onnxruntime as o; assert 'CPUExecutionProvider' in o.get_available_providers(); print('CSTUDIO_CPU_OK')"],
             repo,ffmpeg,cancel,30,capture=True)
    except RuntimeError as error:
        _check_cancel(cancel)
        raise RuntimeError("Python đã chọn chưa chạy được ONNX Runtime CPU. "+str(error)) from error
    if "CSTUDIO_CPU_OK" not in output:
        raise RuntimeError("Chưa nhận diện được ONNX Runtime CPU.")
    help_text=_run_child([str(python),str(repo/"facefusion.py"),"headless-run","--help"],repo,ffmpeg,cancel,45,capture=True)
    required=("--source-paths","--target-path","--output-path","--processors","--lip-syncer-model",
              "--execution-providers","--execution-thread-count","--video-memory-strategy","edtalk_256")
    missing=[flag for flag in required if flag not in help_text]
    if missing:
        raise RuntimeError("Phiên bản FaceFusion chưa hỗ trợ cầu nối EDTalk CPU: "+", ".join(missing))
    return SetupReport(available_ram_mib())


def _frame_hashes(ffmpeg,path,output,cancel):
    run_ffmpeg(ffmpeg,["-i",path,"-map","0:V:0","-an","-sn","-dn","-vf",
        "setpts=PTS-STARTPTS,fps=25,format=yuv420p","-frames:v","205","-f","framehash","-hash","sha256",output],cancel)
    hashes=[]
    for line in output.read_text(encoding="ascii").splitlines():
        if not line.strip() or line.startswith("#"):continue
        fields=[s.strip() for s in line.split(",")]
        if len(fields)!=6 or fields[0]!="0" or int(fields[2])!=len(hashes) or not re.fullmatch(r"[a-f0-9]{64}",fields[5]):
            raise RuntimeError("Không xác minh được chuỗi khung hình 25 fps.")
        hashes.append(fields[5])
    return hashes


def _assessment_report(a):
    return ("KIỂM TRA KỸ THUẬT KHẨU HÌNH\n"+a.status+"\n"
            "So sánh SHA-256 khung hình giải mã 25 fps trong khoảng lời thoại.\n"
            f"Khung có tín hiệu: RMS PCM mono 16 kHz trong 40 ms đạt ít nhất {PCM_ACTIVITY_DBFS} dBFS. "
            "Đây là kiểm tra năng lượng, không phải nhận dạng tiếng nói; tiếng ồn/nhạc cũng có thể được tính.\n"
            "Khác biệt có thể do nén hoặc thay đổi hình ảnh bất kỳ; không chứng minh chuyển động môi, độ khớp hay mô hình AI thật.\n"
            "Video đối chiếu: bên trái là gốc đã chuẩn hóa, bên phải là kết quả.\n")


def _active_pcm_frames(path,first,end,cancel):
    """Use exactly the normalized 25 fps time grid; no model, ASR or VAD claim."""
    if type(first) is not int or type(end) is not int or not 0<=first<end<=205:
        raise ValueError("Khoảng khung hình lời thoại không hợp lệ.")
    frame_samples=640  # 16000 / 25
    threshold_sq=32768**2*10**(PCM_ACTIVITY_DBFS/10)
    active=[]
    with wave.open(str(path),"rb") as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate(),wav.getcomptype())!=(1,2,16000,"NONE"):
            raise RuntimeError("Không kiểm tra được PCM mono 16 kHz của khẩu hình.")
        if first*frame_samples>=wav.getnframes():
            raise ValueError("Không đủ mẫu âm thanh trong khoảng lời thoại.")
        wav.setpos(first*frame_samples)
        for i in range(first,end):
            _check_cancel(cancel)
            data=wav.readframes(frame_samples)
            if not data or len(data)%2:
                raise ValueError("Không đủ mẫu âm thanh trong khoảng lời thoại.")
            samples=struct.unpack(f"<{len(data)//2}h",data)
            if sum(s*s for s in samples)>=len(samples)*threshold_sq:
                active.append(i)
    return tuple(active)


def run_lip_sync(video, voice, python, repo, output_parent, *, progress=print, cancelled=None,
                 speech_delay_ms=0,speech_tail_ms=0):
    """Create review with speech and editor clip with original audio. No auto import."""
    cancel = cancelled or threading.Event()
    _check_cancel(cancel)
    delay,tail=checked_lip_sync_window(speech_delay_ms,speech_tail_ms)
    reserved=(delay+tail)/1000
    video = _file(video, VIDEO_EXTENSIONS)
    voice = _file(voice, AUDIO_EXTENSIONS)
    voice_sha=lip_sync_voice_digest(voice,cancel)
    video_sha=lip_sync_voice_digest(video,cancel)
    python,repo=_python_and_repo(python,repo)
    engine=repo/"facefusion.py"
    output_parent = Path(output_parent).expanduser().resolve(strict=True)
    if not output_parent.is_dir():
        raise ValueError("Chọn thư mục lưu kết quả.")
    ffmpeg, ffprobe = executable("ffmpeg"), executable("ffprobe")
    info = probe(video, ffprobe)
    original_video = _video(info)
    duration = _duration(info, original_video)
    speech_info = probe(voice, ffprobe)
    speech_duration = _duration(speech_info, _audio(speech_info))
    if duration > MAX_CLIP_SECONDS:
        raise ValueError("Bản thử CPU chỉ nhận clip tối đa 8 giây.")
    if speech_duration + reserved > duration + .02:
        raise ValueError("Lời đọc dài hơn phần clip không mờ chồng. Hãy rút ngắn trước khi chạy.")
    with tempfile.TemporaryDirectory(prefix=".lip-sync-", dir=output_parent) as temp:
        work = Path(temp)
        progress("Chuẩn bị clip nhẹ 25 fps và giọng đọc riêng…")
        target, source = work/"target.mp4", work/"speech.wav"
        run_ffmpeg(ffmpeg, ["-i",video,"-map","0:V:0","-an","-vf",
            "scale='min(iw,720)':'min(ih,720)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,fps=25,format=yuv420p",
            "-c:v","libx264","-preset","ultrafast","-crf","23","-threads","1",target],cancel)
        normalized = probe(target,ffprobe)
        v = _video(normalized)
        length = _duration(normalized,v)
        # Measure the decoded PCM before padding. Never silently trim speech
        # to make it fit the non-overlapping part of the normalized scene.
        decoded=work/"speech-input.wav"
        run_ffmpeg(ffmpeg,["-i",voice,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",
                           "-t",f"{length+1:.6f}",decoded],cancel)
        pcm=probe(decoded,ffprobe);spoken=_duration(pcm,_audio(pcm))
        if spoken+reserved>length+1/16000:
            raise ValueError("Lời đọc dài hơn phần clip không mờ chồng sau khi chuẩn hóa 25 fps.")
        padding=(f"adelay={delay}:all=1,apad" if delay else "apad")
        run_ffmpeg(ffmpeg,["-i",decoded,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",
                           "-af",padding,"-t",f"{length:.6f}",source],cancel)
        first=math.ceil(delay/1000*25-1e-8)
        end=math.ceil((delay/1000+spoken)*25-1e-8)
        active_frames=_active_pcm_frames(source,first,end,cancel)
        if not active_frames:
            raise ValueError(f"Bản thu quá nhỏ hoặc im lặng (không có khung PCM đạt {PCM_ACTIVITY_DBFS} dBFS). Kiểm tra giọng đọc trước khi chạy AI.")
        (work/"bridge.ini").write_text("[processors]\nprocessors = lip_syncer\n",encoding="utf-8")
        raw=work/"engine-output.mp4"
        progress("Đang chạy FaceFusion EDTalk trên CPU · có thể mất nhiều phút…")
        started=time.monotonic()
        _run_engine(facefusion_command(python,engine,source,target,raw,work),repo,ffmpeg,cancel)
        elapsed=time.monotonic()-started
        if not raw.is_file():
            raise RuntimeError("FaceFusion chưa tạo video kết quả.")
        raw_info=probe(raw,ffprobe)
        out=_video(raw_info)
        actual=_duration(raw_info,out)
        if (out.get("codec_name")!="h264" or (out.get("width"),out.get("height"))!=(v.get("width"),v.get("height"))
                or abs(actual-length)>.13 or spoken+reserved>actual+1/16000):
            raise RuntimeError("Kết quả AI sai kích thước hoặc thời lượng. Không thay thế clip gốc.")
        progress("Đối chiếu khung hình trong khoảng lời thoại…")
        before=_frame_hashes(ffmpeg,target,work/"before.hash",cancel)
        after=_frame_hashes(ffmpeg,raw,work/"after.hash",cancel)
        if end>min(len(before),len(after)) or first>=end:
            raise RuntimeError("Không đủ khung hình đối chiếu toàn bộ lời thoại.")
        assessment=LipSyncAssessment(end-first,sum(before[i]!=after[i] for i in range(first,end)),elapsed,
                                     len(active_frames),sum(before[i]!=after[i] for i in active_frames))
        comparison,report=work/"So-sanh-khau-hinh.mp4",work/"Kiem-tra-khau-hinh.txt"
        run_ffmpeg(ffmpeg,["-i",target,"-i",raw,"-i",source,"-filter_complex_threads","1","-filter_complex",
            "[0:v]setpts=PTS-STARTPTS,fps=25,format=yuv420p[l];[1:v]setpts=PTS-STARTPTS,fps=25,format=yuv420p[r];[l][r]hstack=inputs=2:shortest=1[v]",
            "-map","[v]","-map","2:a:0","-c:v","libx264","-preset","ultrafast","-crf","24","-threads","1",
            "-c:a","aac","-t",f"{min(actual,length):.6f}","-movflags","+faststart",comparison],cancel)
        compared=probe(comparison,ffprobe);cv=_video(compared)
        if ((cv.get("width"),cv.get("height"))!=(2*v["width"],v["height"]) or abs(_duration(compared,cv)-min(actual,length))>.13
                or not any(s.get("codec_type")=="audio" for s in compared["streams"])):
            raise RuntimeError("Không xác minh được video đối chiếu.")
        report.write_text(_assessment_report(assessment),encoding="utf-8")
        progress("Tạo hai bản kết quả, giữ tiếng nền gốc cho bản dựng…")
        review, editor = work/"Xem-thu-khau-hinh.mp4",work/"Canh-da-chinh.mp4"
        common=["-map","0:v:0","-c:v","copy"]
        run_ffmpeg(ffmpeg,["-i",raw,"-i",source,*common,"-map","1:a:0","-c:a","aac","-af","apad",
            "-t",f"{actual:.6f}","-movflags","+faststart",review],cancel)
        has_original=any(s.get("codec_type")=="audio" for s in info["streams"])
        args=["-i",raw]
        if has_original:
            args += ["-i",video,*common,"-map","1:a:0","-c:a","aac","-af","apad","-t",f"{actual:.6f}"]
        else:
            args += [*common,"-an"]
        marker=f"v1:{voice_sha}:{delay}:{tail}"
        run_ffmpeg(ffmpeg,[*args,"-metadata",f"{LIP_SYNC_METADATA_KEY}={marker}",
                           "-movflags","+faststart+use_metadata_tags",editor],cancel)
        for path, requires_audio in [(review,True),(editor,has_original)]:
            check=probe(path,ffprobe)
            if abs(_duration(check,_video(check))-actual)>.13 or (requires_audio and not any(s.get("codec_type")=="audio" for s in check["streams"])):
                raise RuntimeError("Không xác minh được bản kết quả.")
            if path==editor and check.get("format",{}).get("tags",{}).get(LIP_SYNC_METADATA_KEY)!=marker:
                raise RuntimeError("Không lưu được dấu thiết lập khẩu hình trong clip dựng.")
        if lip_sync_voice_digest(voice,cancel)!=voice_sha:raise ValueError("Bản thu đã đổi trong lúc xử lý khẩu hình.")
        if lip_sync_voice_digest(video,cancel)!=video_sha:raise ValueError("Clip gốc đã đổi trong lúc xử lý khẩu hình.")
        _check_cancel(cancel)
        folder=Path(tempfile.mkdtemp(prefix="LipSync-",dir=output_parent))
        try:
            for path in (review,editor,comparison,report):publish_exclusive(path,folder/path.name)
        except BaseException:
            shutil.rmtree(folder,ignore_errors=True)
            raise
        return LipSyncResult(folder,folder/review.name,folder/editor.name,delay,tail,voice_sha,folder/comparison.name,folder/report.name,assessment,video_sha)
