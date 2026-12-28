"""Bounded local visual pacing and color statistics. No audio decoding or model training."""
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

# Analyze low-resolution 5 fps samples across the video, at most 90 seconds total.
SAMPLE_FPS=5
MAX_SECONDS=90
FRAME_WIDTH=96
FRAME_HEIGHT=54
FRAME_SIZE=FRAME_WIDTH*FRAME_HEIGHT
RGB_FRAME_SIZE=FRAME_SIZE*3
THRESHOLD=.20
MIN_GAP=.6


@dataclass(frozen=True)
class VisualStats:
    brightness: float
    contrast: float
    chroma: float
    red_blue: float
    within_change: float | None
    within_samples: int = 0

    def profile(self):
        return {"brightness":round(self.brightness,4),"contrast":round(self.contrast,4),
                "chroma":round(self.chroma,4),"redBlueBalance":round(self.red_blue,4),
                "withinFrameChange":None if self.within_change is None else round(self.within_change,4)}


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
    visual: VisualStats | None = None
    sample_ranges: tuple[tuple[float,float],...] = ()

    @property
    def profile(self):
        result={"schemaVersion":1,"analyzedSeconds":round(self.analyzed,2),
                "changeCount":len(self.changes),"medianSegmentSeconds":round(self.median_segment,2)}
        if self.visual is not None:
            result.update(schemaVersion=2,visual=self.visual.profile())
        return result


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


def analyze_rgb_samples(raw,cancel=None):
    """Use one RGB pass; measures pixels, not semantic camera motion or lighting."""
    if not raw or len(raw)%RGB_FRAME_SIZE or len(raw)>RGB_FRAME_SIZE*SAMPLE_FPS*MAX_SECONDS:
        raise ValueError("Mẫu RGB không hợp lệ.")
    cancel=cancel or threading.Event()
    changes=[];within=[];previous=None
    brightness=contrast=chroma=red_blue=0.
    count=len(raw)//RGB_FRAME_SIZE
    for index in range(count):
        if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
        frame=raw[index*RGB_FRAME_SIZE:(index+1)*RGB_FRAME_SIZE]
        # Approximate display-referred weighted luma (not physical light).
        y=bytearray();total_chroma=total_rb=0
        for r,g,b in zip(frame[0::3],frame[1::3],frame[2::3]):
            y.append((54*r+183*g+19*b)//256)
            total_chroma+=max(r,g,b)-min(r,g,b)
            total_rb+=r-b
        average=sum(y)/FRAME_SIZE
        brightness+=average/255
        contrast+=math.sqrt(max(0,sum(v*v for v in y)/FRAME_SIZE-average*average))/255
        chroma+=total_chroma/(FRAME_SIZE*255)
        red_blue+=total_rb/(FRAME_SIZE*255)
        if previous is not None:
            difference=sum(abs(a-b) for a,b in zip(previous,y))/(FRAME_SIZE*255)
            position=index/SAMPLE_FPS
            if difference>=THRESHOLD:
                if not changes or position-changes[-1]>=MIN_GAP:changes.append(position)
            else:within.append(difference)
        previous=y
    visual=VisualStats(brightness/count,contrast/count,chroma/count,red_blue/count,
                       statistics.mean(within) if within else None,len(within))
    return tuple(changes),visual

def sample_windows(duration):
    """Cover beginning, middle, and end without exceeding the existing CPU budget."""
    if not math.isfinite(duration) or duration<=0:raise ValueError("Thời lượng video không hợp lệ.")
    if duration<=MAX_SECONDS:return ((0.,duration),)
    length=MAX_SECONDS/3
    return ((0.,length),((duration-length)/2,length),(duration-length,length))


def combine_window_stats(samples):
    """Each sample: (frame count, visual statistics); weight by observed samples."""
    frames=sum(count for count,_ in samples)
    within_count=sum(visual.within_samples for _,visual in samples)
    weighted=lambda key:sum(count*getattr(visual,key) for count,visual in samples)/frames
    within=sum(visual.within_samples*visual.within_change for _,visual in samples
               if visual.within_change is not None)
    return VisualStats(weighted("brightness"),weighted("contrast"),weighted("chroma"),
                       weighted("red_blue"),within/within_count if within_count else None,within_count)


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
    changes=[];segments=[];visual_samples=[];ranges=[]
    deadline=time.monotonic()+180
    for start,length in sample_windows(duration):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise RuntimeError("Phân tích đã quá thời gian chờ.")
        frame_limit=math.ceil(length*SAMPLE_FPS)
        args=[ffmpeg,"-nostdin","-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm","-threads","1"]
        if start:args+=["-ss",f"{start:.6f}"]
        args+=["-i",str(path),"-map","0:V:0","-an","-sn","-dn","-filter_threads","1",
               "-t",f"{length:.6f}","-vf",f"fps={SAMPLE_FPS},scale={FRAME_WIDTH}:{FRAME_HEIGHT},format=rgb24",
               "-frames:v",str(frame_limit),"-c:v","rawvideo","-threads","1","-f","rawvideo","-"]
        frames=_capture(args,cancel,remaining,RGB_FRAME_SIZE*frame_limit)
        local_changes,visual=analyze_rgb_samples(frames,cancel)
        count=len(frames)//RGB_FRAME_SIZE
        analyzed=min(length,count/SAMPLE_FPS)
        if analyzed<.2:raise ValueError("Video quá ngắn hoặc không đủ khung mẫu.")
        local_changes=tuple(x for x in local_changes if x<analyzed)
        # Never compare frames across a skipped region or count that gap as a scene.
        points=(0.,*local_changes,analyzed)
        segments.extend(b-a for a,b in zip(points,points[1:]))
        changes.extend(start+x for x in local_changes)
        ranges.append((start,analyzed))
        visual_samples.append((count,visual))
        del frames
    if cancel.is_set():raise RuntimeError("Đã dừng phân tích.")
    analyzed=sum(length for _,length in ranges)
    return ReferenceReport(duration,analyzed,width,height,fps,any(s.get("codec_type")=="audio" for s in streams),
                           tuple(changes),statistics.median(segments),combine_window_stats(visual_samples),tuple(ranges))


def validate_profile(profile):
    base={"schemaVersion","analyzedSeconds","changeCount","medianSegmentSeconds"}
    if (not isinstance(profile,dict) or type(profile.get("schemaVersion")) is not int
        or profile["schemaVersion"] not in (1,2)
        or set(profile)!=(base if profile["schemaVersion"]==1 else base|{"visual"})):
        raise ValueError("Hồ sơ nhịp dựng không hợp lệ.")
    a,m=profile["analyzedSeconds"],profile["medianSegmentSeconds"]
    count=profile["changeCount"]
    if (type(a) not in (int,float) or type(m) not in (int,float)
        or not .2<=a<=MAX_SECONDS or not 0<m<=a or type(count) is not int or not 0<=count<SAMPLE_FPS*MAX_SECONDS
        or count>=math.ceil(a*SAMPLE_FPS)):
        raise ValueError("Thông số nhịp dựng không hợp lệ.")
    result=dict(profile)
    if profile["schemaVersion"]==2:
        visual=profile["visual"]
        keys={"brightness","contrast","chroma","redBlueBalance","withinFrameChange"}
        if not isinstance(visual,dict) or set(visual)!=keys:raise ValueError("Hồ sơ màu sắc không hợp lệ.")
        for name,value in visual.items():
            if name=="withinFrameChange" and value is None:continue
            if type(value) not in (int,float):
                raise ValueError("Chỉ số hình ảnh không hợp lệ.")
            lower=-1 if name=="redBlueBalance" else 0
            upper=.5 if name=="contrast" else (.20 if name=="withinFrameChange" else 1)
            if not lower<=value<=upper:raise ValueError("Chỉ số hình ảnh vượt giới hạn.")
        result["visual"]=dict(visual)
    return result


def visual_text(profile):
    p=validate_profile(profile)
    if p["schemaVersion"]==1:return ""
    v=p["visual"]
    tone="thiên đỏ" if v["redBlueBalance"]>.05 else "thiên xanh lam" if v["redBlueBalance"]<-.05 else "cân bằng đỏ/lam gần trung tính"
    motion=v["withinFrameChange"]
    return (f"Độ sáng mẫu: {v['brightness']*100:.0f}/100 · tương phản mẫu: {v['contrast']*100:.0f}/100\n"
            f"Chênh lệch kênh màu: {v['chroma']*100:.0f}/100 · {tone}\n"
            +("Biến đổi hình ảnh giữa các mẫu không đột biến: chưa đủ mẫu" if motion is None else
               f"Biến đổi hình ảnh giữa các mẫu không đột biến: {motion*100:.1f}/100"))

def pacing_context(profile):
    if profile is None:return ""
    p=validate_profile(profile)
    # Do not transmit source paths, individual timestamps, frames, or audio.
    return ("\nTham khảo NHỊP DỰNG (thống kê mẫu thô, không phải timeline gốc): "
        f"{p['changeCount']} điểm đổi hình mạnh trong {p['analyzedSeconds']:.1f} giây phân tích; "
        f"trung vị khoảng giữa các điểm {p['medianSegmentSeconds']:.1f} giây. "
        "Chỉ dùng như gợi ý nhịp nhanh/chậm; tự tạo nội dung, bố cục và thứ tự cảnh mới, "
        "không khôi phục video mẫu. Ưu tiên số cảnh và thời lượng người dùng yêu cầu."
        + ("\nChỉ số màu/độ sáng/chuyển động ảnh tham khảo (không phải phân tích ngữ nghĩa):\n"
           +visual_text(p) if p["schemaVersion"]==2 else ""))


def report_text(report):
    fps=f"{report.fps:.2f} fps" if report.fps is not None else "fps chưa rõ"
    times=", ".join(f"{p:.1f}s" for p in report.changes[:40]) or "Không thấy đổi hình mạnh"
    if len(report.changes)>40:times+="…"
    coverage=""
    if report.sample_ranges:
        coverage="Vùng lấy mẫu: "+", ".join(f"{start:.1f}–{start+length:.1f}s" for start,length in report.sample_ranges)+"\n"
        if len(report.sample_ranges)>1:coverage+="Không tính khoảng bị bỏ qua là chuyển cảnh hoặc thời lượng cảnh.\n"
    return (f"Video: {report.width} × {report.height} · {fps} · {report.duration:.1f} giây\n"
            f"Có luồng âm thanh: {'Có' if report.audio else 'Không'} (không đọc nội dung âm thanh)\n"
            f"Đã lấy mẫu {report.analyzed:.1f}/{report.duration:.1f} giây ở {SAMPLE_FPS} fps\n"
            f"{coverage}\n"
            f"Điểm đổi hình mạnh (ước tính): {len(report.changes)}\n"
            f"Trung vị đoạn giữa các điểm: {report.median_segment:.1f} giây\n"
            f"Vị trí gần đúng: {times}\n\n"
            + (visual_text(report.profile)+"\n\n" if report.visual is not None else "")
            + "Chỉ số pixel lấy mẫu thô, không phải đánh giá ánh sáng thực, nhiệt độ màu hoặc tốc độ camera. "
            "Chớp sáng/chuyển động nhanh có thể bị tính là chuyển cảnh; chuyển cảnh nhẹ có thể bị bỏ sót. "
            "Chưa phân tích góc máy, khuôn mặt, lời thoại hoặc âm nhạc.")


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
