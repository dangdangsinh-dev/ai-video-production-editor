"""Bounded local visual pacing analysis. No audio decoding, copying, or model training."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import statistics
import subprocess
import threading
import time
import tempfile

# Analyze a low-resolution 5 fps sample, at most the first 90 seconds.
SAMPLE_FPS=5
MAX_SECONDS=90
FRAME_WIDTH=96
FRAME_HEIGHT=54
FRAME_SIZE=FRAME_WIDTH*FRAME_HEIGHT
THRESHOLD=.20
MIN_GAP=.6


@dataclass(frozen=True)
class ReferenceReport:
    duration: float
    analyzed: float
    width: int
    height: int
    fps: float | None
    audio: bool
    changes: tuple[float,...]
    median_segment: float

    @property
    def profile(self):
        return {"schemaVersion":1,"analyzedSeconds":round(self.analyzed,2),
                "changeCount":len(self.changes),"medianSegmentSeconds":round(self.median_segment,2)}


def _capture(args,cancel,timeout,max_bytes):
    if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
    deadline=time.monotonic()+timeout
    with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False) as process:
        try:
            while True:
                if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
                if time.monotonic()>=deadline:raise RuntimeError("Phân tích đã quá thời gian chờ.")
                try:
                    raw,err=process.communicate(timeout=.25)
                    break
                except subprocess.TimeoutExpired:pass
            if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
            if process.returncode:
                raise RuntimeError("Không đọc được video tham chiếu: "+err[-350:].decode("utf-8","replace"))
            if len(raw)>max_bytes:raise ValueError("Dữ liệu phân tích vượt giới hạn.")
            return raw
        finally:
            if process.poll() is None:
                process.kill();process.communicate()


def _positive_number(value):
    try:v=float(value)
    except (ValueError,TypeError):return None
    return v if math.isfinite(v) and v>0 else None


def sampled_changes(raw,cancel=None):
    if not raw or len(raw)%FRAME_SIZE or len(raw)>FRAME_SIZE*SAMPLE_FPS*MAX_SECONDS:
        raise ValueError("Mẫu khung hình không hợp lệ.")
    cancel=cancel or threading.Event()
    changes=[]
    previous=raw[:FRAME_SIZE]
    for index in range(1,len(raw)//FRAME_SIZE):
        if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
        frame=raw[index*FRAME_SIZE:(index+1)*FRAME_SIZE]
        difference=sum(abs(a-b) for a,b in zip(previous,frame))/(FRAME_SIZE*255)
        position=index/SAMPLE_FPS
        if difference>=THRESHOLD and (not changes or position-changes[-1]>=MIN_GAP):
            changes.append(position)
        previous=frame
    return tuple(changes)


def analyze_reference(path,cancelled=None):
    from creative_studio_lite import VIDEO_EXTENSIONS,executable
    cancel=cancelled or threading.Event()
    path=Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("Chọn video tham chiếu cục bộ hợp lệ.")
    ffprobe,ffmpeg=executable("ffprobe"),executable("ffmpeg")
    # Only allow local file/pipe protocols even for a mislabeled media container.
    raw=_capture([ffprobe,"-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm","-show_entries",
        "stream=codec_type,width,height,avg_frame_rate,duration:stream_disposition=attached_pic:format=duration",
        "-of","json",str(path)],cancel,30,1_000_000)
    try:info=json.loads(raw)
    except (ValueError,UnicodeError):raise ValueError("Thông tin video không hợp lệ.") from None
    streams=info.get("streams",[])
    stream=next((v for v in streams if v.get("codec_type")=="video" and not v.get("disposition",{}).get("attached_pic")),None)
    if stream is None:raise ValueError("Không tìm thấy video hình động.")
    duration=_positive_number(stream.get("duration")) or _positive_number(info.get("format",{}).get("duration"))
    if duration is None:raise ValueError("Không xác định được thời lượng video.")
    width,height=stream.get("width"),stream.get("height")
    if type(width) is not int or type(height) is not int or not 1<=width<=8192 or not 1<=height<=8192:
        raise ValueError("Kích thước video không được hỗ trợ.")
    try:
        numerator,denominator=stream.get("avg_frame_rate","0/0").split("/")
        fps=_positive_number(float(numerator)/float(denominator))
    except (ValueError,TypeError,ZeroDivisionError):fps=None
    duration_limit=min(duration,MAX_SECONDS)
    frames=_capture([ffmpeg,"-nostdin","-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm",
        "-threads","1","-i",str(path),"-map","0:V:0","-an","-sn","-dn","-filter_threads","1",
        "-t",str(duration_limit),"-vf",f"fps={SAMPLE_FPS},scale={FRAME_WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={FRAME_WIDTH}:{FRAME_HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=gray",
        "-frames:v",str(SAMPLE_FPS*MAX_SECONDS),"-c:v","rawvideo","-threads","1","-f","rawvideo","-"],cancel,180,
        FRAME_SIZE*SAMPLE_FPS*MAX_SECONDS)
    changes=sampled_changes(frames,cancel)
    analyzed=min(duration_limit,len(frames)/FRAME_SIZE/SAMPLE_FPS)
    if analyzed<.2:raise ValueError("Video quá ngắn hoặc không đủ khung mẫu.")
    changes=tuple(x for x in changes if x<analyzed)
    points=(0.,*changes,analyzed)
    median=statistics.median(b-a for a,b in zip(points,points[1:]))
    return ReferenceReport(duration,analyzed,width,height,fps,any(s.get("codec_type")=="audio" for s in streams),changes,median)


def validate_profile(profile):
    if (not isinstance(profile,dict) or set(profile)!={"schemaVersion","analyzedSeconds","changeCount","medianSegmentSeconds"}
        or type(profile["schemaVersion"]) is not int or profile["schemaVersion"]!=1):
        raise ValueError("Hồ sơ nhịp dựng không hợp lệ.")
    a,m=profile["analyzedSeconds"],profile["medianSegmentSeconds"]
    count=profile["changeCount"]
    if (type(a) not in (int,float) or type(m) not in (int,float) or not math.isfinite(a) or not math.isfinite(m)
        or not .2<=a<=MAX_SECONDS or not 0<m<=a or type(count) is not int or not 0<=count<SAMPLE_FPS*MAX_SECONDS
        or count>=math.ceil(a*SAMPLE_FPS)):
        raise ValueError("Thông số nhịp dựng không hợp lệ.")
    return dict(profile)


def pacing_context(profile):
    if profile is None:return ""
    p=validate_profile(profile)
    # Do not transmit source paths, individual timestamps, frames, or audio.
    return ("\nTham khảo NHỊP DỰNG (thống kê mẫu thô, không phải timeline gốc): "
        f"{p['changeCount']} điểm đổi hình mạnh trong {p['analyzedSeconds']:.1f} giây phân tích; "
        f"trung vị khoảng giữa các điểm {p['medianSegmentSeconds']:.1f} giây. "
        "Chỉ dùng như gợi ý nhịp nhanh/chậm; tự tạo nội dung, bố cục và thứ tự cảnh mới, "
        "không khôi phục video mẫu. Ưu tiên số cảnh và thời lượng người dùng yêu cầu.")


def report_text(report):
    fps=f"{report.fps:.2f} fps" if report.fps is not None else "fps chưa rõ"
    times=", ".join(f"{p:.1f}s" for p in report.changes[:40]) or "Không thấy đổi hình mạnh"
    if len(report.changes)>40:times+="…"
    return (f"Video: {report.width} × {report.height} · {fps} · {report.duration:.1f} giây\n"
            f"Có luồng âm thanh: {'Có' if report.audio else 'Không'} (không đọc nội dung âm thanh)\n"
            f"Đã lấy mẫu {report.analyzed:.1f}/{report.duration:.1f} giây ở {SAMPLE_FPS} fps\n\n"
            f"Điểm đổi hình mạnh (ước tính): {len(report.changes)}\n"
            f"Trung vị đoạn giữa các điểm: {report.median_segment:.1f} giây\n"
            f"Vị trí gần đúng: {times}\n\n"
            "Đây là phát hiện thay đổi độ sáng/hình ảnh đơn giản. Chuyển động nhanh hoặc chớp sáng có thể bị tính là chuyển cảnh; "
            "chuyển cảnh nhẹ có thể bị bỏ sót. Chưa phân tích góc máy, khuôn mặt, lời thoại hoặc âm nhạc.")


def load_profile(path):
    path=Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower()!=".json" or path.stat().st_size>8192:
        raise ValueError("Chọn hồ sơ nhịp dựng JSON tối đa 8 KB.")
    with path.open("rb") as file:raw=file.read(8193)
    if len(raw)>8192:raise ValueError("Hồ sơ quá lớn.")
    try:return validate_profile(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeError,json.JSONDecodeError):
        raise ValueError("Hồ sơ JSON không hợp lệ.") from None


def save_profile(path,profile):
    from creative_studio_lite import publish_exclusive
    path=Path(path).expanduser().absolute()
    if path.suffix.lower()!=".json":raise ValueError("Chọn tên JSON.")
    if path.exists() or path.is_symlink():raise FileExistsError("Chọn tên mới; không ghi đè.")
    content=json.dumps(validate_profile(profile),ensure_ascii=False,indent=2)+"\n"
    with tempfile.TemporaryDirectory(prefix=".reference-",dir=path.parent) as temp:
        draft=Path(temp)/"profile.json";draft.write_text(content,encoding="utf-8")
        publish_exclusive(draft,path)
    return path
