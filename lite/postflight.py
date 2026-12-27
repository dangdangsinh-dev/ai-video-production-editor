"""Read-only output review: metadata plus up to six seconds of local samples."""
from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path
import struct
import threading
from quality_check import Report,display_ratio
from reference_video import _capture

WIDTH,HEIGHT,FPS=64,36,4
FRAME=WIDTH*HEIGHT
AUDIO_RATE=48000


def positive(value):
    try:n=float(value)
    except (ValueError,TypeError):return None
    return n if math.isfinite(n) and n>0 else None


def sample_windows(seconds):
    seconds=positive(seconds)
    if seconds is None:return []
    if seconds<=6:
        count=math.ceil(seconds/2)
        return [(i*seconds/count,seconds/count) for i in range(count)]
    return [(0.,2.),(seconds/2-1,2.),(seconds-2,2.)]


def video_sample(raw):
    if not raw or len(raw)%FRAME or len(raw)>FRAME*9:return None
    frames=[raw[i:i+FRAME] for i in range(0,len(raw),FRAME)]
    dark=all(sum(x<=22 for x in f)/FRAME>=.98 for f in frames)
    still=len(frames)>=4 and all(sum(abs(a-b) for a,b in zip(frames[0],f))/FRAME<=.5 for f in frames[1:])
    return {"frames":len(frames),"dark":dark,"still":still}


def audio_sample(raw):
    if not raw or len(raw)%4 or len(raw)>AUDIO_RATE*2*4*2+4096:return None
    peak=energy=0.;n=0
    for (sample,) in struct.iter_unpack("<f",raw):
        if not math.isfinite(sample):return None
        peak=max(peak,abs(sample));energy+=sample*sample;n+=1
    return {"peak":peak,"rms":math.sqrt(energy/n),"samples":n}


def signature(path):
    stat=Path(path).stat()
    return stat.st_size,stat.st_mtime_ns


def probe_export(path,binary,cancel):
    raw=_capture([binary,"-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov",
        "-show_streams","-show_format","-of","json",str(path)],cancel,15,1_000_000)
    return json.loads(raw)


def decode_sample(path,binary,cancel,start,length,kind):
    cmd=[binary,"-nostdin","-v","error","-protocol_whitelist","file,pipe","-format_whitelist","mov",
         "-threads","1","-filter_threads","1","-ss",f"{start:.6f}","-i",str(path),"-t",f"{length:.6f}"]
    if kind=="video":
        cmd+=["-map","0:V:0","-an","-sn","-dn","-vf",f"fps={FPS},scale={WIDTH}:{HEIGHT},format=gray",
              "-frames:v","9","-threads","1","-pix_fmt","gray","-f","rawvideo","pipe:1"]
        return video_sample(_capture(cmd,cancel,15,FRAME*9))
    cmd+=["-map","0:a:0","-vn","-sn","-dn","-ac","2","-ar",str(AUDIO_RATE),"-c:a","pcm_f32le","-f","f32le","pipe:1"]
    return audio_sample(_capture(cmd,cancel,15,AUDIO_RATE*2*4*2+4096))


def audit_export(path,*,settings=None,joined_duration=None,expected_signature=None,engine=None,
                 cancelled=None,inspect=None,decode=None):
    if engine is None:
        import creative_studio_lite as engine
    cancel=cancelled or threading.Event()
    report=Report("Kiểm tra kỹ thuật sau khi xuất")
    def add(level,code,msg):report.add(level,code,msg)
    def check():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra phim.")
    check()
    try:
        p=engine.project_path(path)
        if not p.is_file() or p.suffix.lower()!=".mp4":raise ValueError("Chọn tệp MP4 cục bộ.")
        before=signature(p)
        if expected_signature is not None and before!=expected_signature:
            add("warning","changed","Tệp đã thay đổi kể từ khi xuất; chỉ kiểm tra MP4 hiện tại, không đối chiếu cấu hình cũ.")
            settings=None;joined_duration=None
        if inspect is None:
            ffprobe=engine.executable("ffprobe")
            inspect=lambda p:probe_export(p,ffprobe,cancel)
        data=inspect(p)
        if decode is None:
            ffmpeg=engine.executable("ffmpeg")
            decode=lambda p,start,length,kind:decode_sample(p,ffmpeg,cancel,start,length,kind)
        streams=data["streams"]
        video=next((x for x in streams if x.get("codec_type")=="video" and not x.get("disposition",{}).get("attached_pic")),None)
        if video is None:raise ValueError("Tệp không có luồng hình ảnh.")
    except Exception as error:
        check();add("error","media",str(error));return report
    check()
    if settings is not None:
        from production_memory import checked_settings
        settings=checked_settings(settings)
    audio=next((x for x in streams if x.get("codec_type")=="audio"),None)
    seconds=positive(video.get("duration")) or positive(data.get("format",{}).get("duration"))
    try:fps=float(Fraction(video.get("avg_frame_rate","0/0")))
    except (ValueError,TypeError,ZeroDivisionError):fps=None
    w,h=video.get("width"),video.get("height")
    report.summary=f"{p.name}\n{w} × {h} · "+(f"{fps:.2f} fps" if fps and math.isfinite(fps) else "fps chưa rõ")+(f" · {seconds:.2f} giây" if seconds else " · chưa rõ thời lượng")+f" · {before[0]/1024**2:.2f} MB"
    if video.get("codec_name")!="h264":
        add("warning","codec","Không phải H.264; cân nhắc xuất H.264 để tương thích rộng hơn.")
    if video.get("pix_fmt")!="yuv420p":
        add("info","pixel_format","Định dạng pixel khác yuv420p; khả năng hiển thị có thể khác theo trình phát.")
    if settings:
        width,height=engine.RATIOS[settings["ratio"]]
        actual_ratio=display_ratio(video)
        if (w,h)!=(width,height) or actual_ratio is None or abs(actual_ratio/(width/height)-1)>.02:
            add("error","resolution",f"Không khớp thiết lập xuất {settings['ratio']} ({width} × {height}, pixel vuông).")
        if fps is None or abs(fps-30)>.05:add("warning","fps","Tốc độ khung hình không khớp thiết lập 30 fps.")
        expected_audio=settings["audioMode"]!="silent" or settings["hasMusic"]
        if expected_audio and audio is None:add("error","missing_audio","Thiết lập xuất có âm thanh nhưng MP4 không có luồng tiếng.")
        if not expected_audio and audio is not None:add("warning","unexpected_audio","Có luồng tiếng dù thiết lập xuất tắt hoàn toàn âm thanh.")
    else:
        expected_audio=None
        if audio is None:add("info","no_audio","MP4 không có luồng âm thanh; có thể là chủ ý.")
    joined=positive(joined_duration)
    if joined and seconds and abs(joined-seconds)>.25:
        add("warning","duration_change",f"Hình sau nối dài khoảng {joined:.2f}s, MP4 cuối dài {seconds:.2f}s. Kiểm tra phần cuối phim và phụ đề.")
    if audio:
        if audio.get("codec_name")!="aac":add("info","audio_codec","Âm thanh khác AAC; cân nhắc AAC nếu cần tương thích rộng.")
        vd=positive(video.get("duration"));ad=positive(audio.get("duration"))
        if vd and ad and abs(vd-ad)>.35:add("warning","av_duration",f"Chênh thời lượng luồng hình/tiếng {abs(vd-ad):.2f}s. Đây không phải phép đo khớp khẩu hình.")
    if not seconds:
        add("warning","duration_unknown","Không xác định được thời lượng; không lấy mẫu.");return report
    windows=sample_windows(seconds);sampled_video=sampled_audio=0;quiet=0;max_peak=0.
    for start,length in windows:
        check();period=f"{start:.2f}–{start+length:.2f}s"
        try:
            frame=decode(p,start,length,"video")
            if frame is None:add("warning","sample_video",f"{period}: chưa đọc được đủ mẫu hình.")
            else:
                sampled_video+=1
                if frame["dark"]:add("warning","dark_sample",f"{period}: mẫu hình gần đen; xem lại nếu không phải chuyển cảnh có chủ ý.")
                elif frame["still"]:add("info","still_sample",f"{period}: mẫu hình gần như không đổi; có thể là cảnh tĩnh có chủ ý.")
        except Exception as error:
            check();add("warning","sample_video",f"{period}: không hoàn tất lấy mẫu hình ({error}).")
        if audio:
            try:
                sound=decode(p,start,length,"audio")
                if sound is None:add("warning","sample_audio",f"{period}: chưa đọc được đủ mẫu tiếng.")
                else:
                    sampled_audio+=1;max_peak=max(max_peak,sound["peak"])
                    quiet+=sound["rms"]<.0018
            except Exception as error:
                check();add("warning","sample_audio",f"{period}: không hoàn tất lấy mẫu tiếng ({error}).")
    add("info","sample_scope",f"Đọc mẫu hình {sampled_video}/{len(windows)} đoạn"+(f", tiếng {sampled_audio}/{len(windows)} đoạn" if audio else "")+". Tổng vùng lấy mẫu tối đa 6 giây; không kiểm tra toàn phim.")
    if sampled_audio:
        if max_peak>=.99:add("warning","near_peak","Đỉnh mẫu tiếng sát hoặc vượt 0 dBFS; nghe thử và cân nhắc giảm âm lượng. Chưa kết luận méo tiếng.")
        if quiet:
            muted_by_choice=(settings is not None and settings["audioMode"] in ("silent","scene-dialogue","replacement")
                and not (settings["voiceVolume"] or settings["ambientVolume"] or settings["musicVolume"]))
            level="warning" if quiet==sampled_audio and expected_audio and not muted_by_choice else "info"
            add(level,"quiet_sample",f"{quiet}/{sampled_audio} đoạn tiếng gần im lặng. Có thể là chủ ý; nghe thử trước khi thay âm lượng.")
    check()
    try:
        if signature(p)!=before:add("warning","changed_during","Tệp thay đổi trong lúc kiểm tra; kết quả không còn đáng tin, hãy kiểm tra lại.")
    except OSError:add("warning","changed_during","Không xác nhận được tệp sau kiểm tra.")
    return report
