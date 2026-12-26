"""Optional local FaceFusion CPU bridge. No model or dependency installation."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from creative_studio_lite import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS, executable, probe, run_ffmpeg, publish_exclusive

MAX_CLIP_SECONDS = 8.1
MAX_ENGINE_SECONDS = 45 * 60


@dataclass(frozen=True)
class LipSyncResult:
    folder: Path
    review: Path
    editor: Path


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


def _run_engine(command, cwd, ffmpeg, cancel):
    env = dict(os.environ)
    env["PATH"] = str(Path(ffmpeg).parent) + os.pathsep + env.get("PATH", "")
    env.update({"OMP_NUM_THREADS":"1", "MKL_NUM_THREADS":"1", "OPENBLAS_NUM_THREADS":"1",
                "CUDA_VISIBLE_DEVICES":"-1"})
    settings = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    deadline = time.monotonic() + MAX_ENGINE_SECONDS
    _check_cancel(cancel)
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=logs, stderr=logs, shell=False, **settings) as process:
            try:
                while process.poll() is None:
                    if cancel.wait(.25):
                        raise RuntimeError("Đã dừng khẩu hình.")
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Đã đạt giới hạn 45 phút thử nghiệm.")
            finally:
                _stop_engine(process)
            if process.returncode:
                logs.seek(0, os.SEEK_END)
                logs.seek(max(0, logs.tell()-1800))
                raise RuntimeError("FaceFusion báo lỗi: "+logs.read().decode("utf-8","replace"))
    _check_cancel(cancel)


def run_lip_sync(video, voice, python, repo, output_parent, *, progress=print, cancelled=None):
    """Create review with speech and editor clip with original audio. No auto import."""
    cancel = cancelled or threading.Event()
    _check_cancel(cancel)
    video = _file(video, VIDEO_EXTENSIONS)
    voice = _file(voice, AUDIO_EXTENSIONS)
    python = Path(python).expanduser().resolve(strict=True)
    if not python.is_file() or not python.name.lower().startswith("python"):
        raise ValueError("Chọn python.exe của môi trường FaceFusion đã cài.")
    repo = Path(repo).expanduser().resolve(strict=True)
    engine = repo/"facefusion.py"
    if not repo.is_dir() or not engine.is_file():
        raise ValueError("Chọn thư mục FaceFusion có facefusion.py.")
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
    if speech_duration > duration + .02:
        raise ValueError("Lời đọc dài hơn clip. Hãy rút ngắn trước khi chạy.")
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
        if speech_duration > length + .02:
            raise ValueError("Lời đọc dài hơn clip sau khi chuẩn hóa 25 fps.")
        run_ffmpeg(ffmpeg,["-i",voice,"-map","0:a:0","-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",
                           "-af","apad","-t",f"{length:.6f}",source],cancel)
        (work/"bridge.ini").write_text("[processors]\nprocessors = lip_syncer\n",encoding="utf-8")
        raw=work/"engine-output.mp4"
        progress("Đang chạy FaceFusion EDTalk trên CPU · có thể mất nhiều phút…")
        _run_engine(facefusion_command(python,engine,source,target,raw,work),repo,ffmpeg,cancel)
        if not raw.is_file():
            raise RuntimeError("FaceFusion chưa tạo video kết quả.")
        raw_info=probe(raw,ffprobe)
        out=_video(raw_info)
        actual=_duration(raw_info,out)
        if (out.get("codec_name")!="h264" or (out.get("width"),out.get("height"))!=(v.get("width"),v.get("height"))
                or abs(actual-length)>.13):
            raise RuntimeError("Kết quả AI sai kích thước hoặc thời lượng. Không thay thế clip gốc.")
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
        run_ffmpeg(ffmpeg,[*args,"-movflags","+faststart",editor],cancel)
        for path, requires_audio in [(review,True),(editor,has_original)]:
            check=probe(path,ffprobe)
            if abs(_duration(check,_video(check))-actual)>.13 or (requires_audio and not any(s.get("codec_type")=="audio" for s in check["streams"])):
                raise RuntimeError("Không xác minh được bản kết quả.")
        _check_cancel(cancel)
        folder=Path(tempfile.mkdtemp(prefix="LipSync-",dir=output_parent))
        try:
            publish_exclusive(review,folder/review.name)
            publish_exclusive(editor,folder/editor.name)
        except BaseException:
            shutil.rmtree(folder,ignore_errors=True)
            raise
        return LipSyncResult(folder,folder/review.name,folder/editor.name)
