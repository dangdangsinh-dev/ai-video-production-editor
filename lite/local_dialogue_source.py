"""Portable Voice AI dialogue drafts and verified per-turn timing for Video Studio.

No SDK, model weights, voice samples or stored consent in the Video process.
The Voice AI CLI performs final synthesis/asset validation in its own install.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
import unicodedata

from assembly_workflow import read_subtitles
from local_voice_source import LocalTake, MODES
from vietnamese_voice_bridge import character_voice_key, checked_movie_take
from voice_video_bridge import checked_voice, publish_new

KIND="creative-studio-dialogue"
MAX_TURNS=40
MAX_ROLES=12
MAX_LINE=240
MAX_TEXT=3000
MAX_PROJECT_BYTES=128*1024
PRESETS={"natural":"Tự nhiên","high":"Cao, sáng","deep":"Trầm, ấm",
         "child":"Trẻ em (giả lập)","older":"Già / khàn (giả lập)",
         "robot":"Robot","ghost":"Ma quái","monster":"Quái vật",
         "phone":"Điện thoại","radio":"Bộ đàm","echo":"Tiếng vọng","room":"Âm vang phòng"}
DEFAULT_CHANGER={"preset":"natural","pitch":0.0,"strength":100.0,"volume":0.0}


def speaker_name(name):
    if not isinstance(name,str):raise ValueError("Tên nhân vật không hợp lệ.")
    name=unicodedata.normalize("NFC",name.strip())
    if not 1<=len(name)<=40 or ":" in name or any(unicodedata.category(c).startswith("C") for c in name):
        raise ValueError("Tên nhân vật cần 1–40 ký tự, không có dấu hai chấm.")
    return name


def normalize_line(text):
    if not isinstance(text,str):raise ValueError("Lời thoại phải là văn bản.")
    text=unicodedata.normalize("NFC",text).strip()
    if not 1<=len(text)<=MAX_LINE or not any(c.isalnum() for c in text):
        raise ValueError("Mỗi lượt cần 1–240 ký tự có chữ hoặc số.")
    if any(unicodedata.category(c) in {"Cc","Cs"} and c not in "\r\n\t" for c in text):
        raise ValueError("Lời thoại chứa ký tự điều khiển.")
    return text


def numeric(value,lo,hi,label):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError(f"{label} phải từ {lo} đến {hi}.")
    return float(value)


def make_line(speaker,text,speed=1,pause=.3,changer=None):
    if changer is None:changer=DEFAULT_CHANGER
    if not isinstance(changer,dict) or set(changer)!=set(DEFAULT_CHANGER) or changer["preset"] not in PRESETS:
        raise ValueError("Hiệu ứng giọng không hợp lệ.")
    fx={"preset":changer["preset"],"pitch":numeric(changer["pitch"],-12,12,"Cao độ"),
        "strength":numeric(changer["strength"],0,100,"Cường độ"),
        "volume":numeric(changer["volume"],-18,6,"Âm lượng")}
    return {"speaker":speaker_name(speaker),"text":normalize_line(text),
            "speed":numeric(speed,.75,1.25,"Tốc độ"),"pause":numeric(pause,0,10,"Khoảng nghỉ"),"changer":fx}


def validate_project(raw,*,draft=True):
    if (not isinstance(raw,dict) or set(raw)!={"kind","schema_version","mode","characters","lines"}
            or raw["kind"]!=KIND or type(raw["schema_version"]) is not int or raw["schema_version"]!=1
            or raw["mode"] not in MODES):
        raise ValueError("Không đúng dự án Creative Studio Voice AI phiên bản 1.")
    mode=raw["mode"];characters=raw["characters"];lines=raw["lines"]
    if not isinstance(characters,dict) or not 1<=len(characters)<=MAX_ROLES or not isinstance(lines,list) or not 1<=len(lines)<=MAX_TURNS:
        raise ValueError("Tối đa 12 nhân vật, 40 lượt; cần ít nhất một lượt thoại.")
    chars={};names=set()
    for name,key in characters.items():
        name=speaker_name(name)
        folded=name.casefold()
        if folded in names:raise ValueError("Trùng tên nhân vật (kể cả khác hoa/thường).")
        names.add(folded)
        if key is not None or not draft:
            try:checked_voice(key,mode)
            except ValueError as ex:raise ValueError(name+": chưa gán giọng đúng mô hình.") from ex
        chars[name]=key
    result=[]
    for i,raw_line in enumerate(lines,1):
        try:
            if not isinstance(raw_line,dict) or set(raw_line)!={"speaker","text","speed","pause","changer"}:
                raise ValueError("Sai cấu trúc lượt thoại.")
            line=make_line(**raw_line)
            if line["speaker"] not in chars:raise ValueError("Nhân vật chưa khai báo.")
            result.append(line)
        except (ValueError,TypeError) as ex:raise ValueError(f"Lượt {i}: {ex}") from ex
    if sum(len(line["text"]) for line in result)>MAX_TEXT:raise ValueError("Tổng lời thoại tối đa 3000 ký tự.")
    return {"kind":KIND,"schema_version":1,"mode":mode,"characters":chars,"lines":result}


def parse_script(text,mode="v3turbo",previous=None):
    if not isinstance(text,str) or len(text)>16000:raise ValueError("Văn bản hội thoại quá lớn.")
    chars={};lines=[]
    for i,raw in enumerate(text.splitlines(),1):
        if not raw.strip():continue
        name,sep,spoken=raw.partition(":")
        if not sep:raise ValueError(f"Dòng {i}: dùng Tên nhân vật: Lời thoại.")
        try:line=make_line(name,spoken)
        except ValueError as ex:raise ValueError(f"Dòng {i}: {ex}") from ex
        name=line["speaker"]
        old=(previous or {}).get("characters",{}) if (previous or {}).get("mode")==mode else {}
        chars.setdefault(name,old.get(name));lines.append(line)
    if lines:lines[-1]["pause"]=0.0
    return validate_project({"kind":KIND,"schema_version":1,"mode":mode,"characters":chars,"lines":lines})


def edit_turn(project,index,line,voice_key):
    p=validate_project(project)
    if index is not None and (type(index) is not int or not 0<=index<len(p["lines"])):raise ValueError("Lượt thoại đã đổi.")
    if not isinstance(line,dict):raise ValueError("Lượt thoại không hợp lệ.")
    line=make_line(**line)
    if voice_key is not None:checked_voice(voice_key,p["mode"])
    if index is None:p["lines"].append(line)
    else:p["lines"][index]=line
    p["characters"][line["speaker"]]=voice_key
    used={row["speaker"] for row in p["lines"]}
    p["characters"]={name:key for name,key in p["characters"].items() if name in used}
    return validate_project(p)


def remove_turn(project,index):
    p=validate_project(project)
    if type(index) is not int or not 0<=index<len(p["lines"]) or len(p["lines"])==1:
        raise ValueError("Cần giữ ít nhất một lượt thoại.")
    p["lines"].pop(index)
    used={row["speaker"] for row in p["lines"]}
    p["characters"]={name:key for name,key in p["characters"].items() if name in used}
    return validate_project(p)


def move_turn(project,index,delta):
    p=validate_project(project)
    if type(index) is not int or delta not in (-1,1) or not 0<=index<len(p["lines"]) or not 0<=index+delta<len(p["lines"]):
        raise ValueError("Không thể đổi thứ tự lượt.")
    p["lines"][index],p["lines"][index+delta]=p["lines"][index+delta],p["lines"][index]
    return p


def apply_saved_roles(project,saved,catalog):
    p=validate_project(project);known=set(catalog)
    count=0
    for name,key in p["characters"].items():
        try:row=saved.get(character_voice_key(name))
        except ValueError:continue
        if key is None and row and row["mode"]==p["mode"] and row["key"] in known:
            p["characters"][name]=row["key"];count+=1
    return p,count


def checked_render_project(project,catalog,consent):
    p=validate_project(project,draft=False);known=set(catalog)
    for name,key in p["characters"].items():
        if key not in known:raise ValueError(name+": giọng không còn trong danh mục; chọn lại.")
        if key.startswith("profile:") and consent is not True:
            raise ValueError("Xác nhận quyền sử dụng mọi mẫu giọng cá nhân.")
    return p


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Dự án JSON có trường trùng lặp.")
        result[key]=value
    return result


def read_project(path):
    path=Path(path)
    if path.suffix.lower()!=".json" or not path.is_file():raise ValueError("Chọn dự án hội thoại JSON.")
    with path.open("rb") as f:raw=f.read(MAX_PROJECT_BYTES+1)
    if not raw or len(raw)>MAX_PROJECT_BYTES:raise ValueError("Tệp dự án trống hoặc vượt 128 KB.")
    return validate_project(json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique))


def save_project(project,dest):
    dest=Path(dest).absolute()
    if dest.suffix.lower()!=".json" or not dest.parent.is_dir() or dest.exists() or dest.is_symlink():
        raise ValueError("Chọn tệp JSON mới; không ghi đè dự án.")
    data=json.dumps(validate_project(project),ensure_ascii=False,indent=2,allow_nan=False)
    with tempfile.TemporaryDirectory(prefix=".voice-dialogue-save-",dir=dest.parent) as tmp:
        temp=Path(tmp)/"project.json";temp.write_text(data,encoding="utf-8")
        publish_new(temp,dest)
    return dest


@dataclass(frozen=True)
class TurnTiming:
    number:int
    speaker:str
    text:str
    start_ms:int
    end_ms:int

    @property
    def seconds(self):return (self.end_ms-self.start_ms)/1000


def verify_turn_subtitles(turns,srt):
    normalized,end,intervals=read_subtitles(srt,include_intervals=True)
    blocks=normalized.strip().split("\n\n")
    if len(blocks)!=len(turns) or len(intervals)!=len(turns):
        raise ValueError("Số mốc SRT không khớp số lượt thoại.")
    for turn,interval,block in zip(turns,intervals,blocks):
        if tuple(round(t*1000) for t in interval)!=(turn.start_ms,turn.end_ms):
            raise ValueError(f"Mốc SRT lượt {turn.number} không khớp timeline Voice AI.")
        text=" ".join(" ".join(block.splitlines()[2:]).split())
        if text!=" ".join((turn.speaker+": "+turn.text).split()):
            raise ValueError(f"Nội dung SRT lượt {turn.number} không khớp nhân vật/lời thoại.")
    return end


def verify_timeline(project,receipt,srt):
    """Check all measured boundaries against immutable requested turns, including gaps."""
    p=validate_project(project,draft=False);timeline=receipt.get("timeline");seconds=receipt.get("seconds")
    if (not isinstance(timeline,list) or len(timeline)!=len(p["lines"])
            or type(seconds) not in (int,float) or not math.isfinite(seconds) or not 0<seconds<=3600):
        raise ValueError("Voice AI chưa trả về timeline/thời lượng hội thoại đầy đủ.")
    turns=[];expected_start=0.0
    for i,(line,row) in enumerate(zip(p["lines"],timeline),1):
        if (not isinstance(row,dict) or type(row.get("turn")) is not int or row["turn"]!=i
                or row.get("speaker")!=line["speaker"] or row.get("text")!=line["text"]):
            raise ValueError(f"Voice AI trả sai lời thoại hoặc thứ tự ở lượt {i}.")
        start,end=row.get("start_ms"),row.get("end_ms")
        if (type(start) is not int or type(end) is not int or not 0<=start<end<=3600000
                or abs(start-expected_start)>2 or (turns and start<turns[-1].end_ms)):
            raise ValueError(f"Voice AI trả sai mốc thời gian lượt {i}.")
        if i==1 and start!=0:raise ValueError("Hội thoại phải bắt đầu tại mốc 0.")
        turns.append(TurnTiming(i,line["speaker"],line["text"],start,end))
        expected_start=end+line["pause"]*1000
    if abs(expected_start-seconds*1000)>2:
        raise ValueError("Tổng thời lượng không khớp lời thoại và khoảng nghỉ.")
    if srt is None:raise ValueError("Hội thoại Video Studio cần SRT theo lượt.")
    verify_turn_subtitles(turns,srt)
    return tuple(turns)


@dataclass(frozen=True)
class DialogueTake:
    audio:LocalTake
    turns:tuple[TurnTiming,...]

    def verify(self):
        self.audio.verify()
        verify_turn_subtitles(self.turns,self.audio.srt)
        return self


def render_dialogue_take(client,output,project,*,catalog,consent=False):
    p=checked_render_project(project,catalog,consent)
    # Verify the original staged files and all timings before final publication.
    # This leaves the user destination untouched if the worker receipt is wrong.
    def validator(receipt,audio,srt):
        checked_movie_take(audio)
        verify_timeline(p,receipt,srt)
    receipt=client.dialogue(output,project=p,consent=consent,export_srt=True,validator=validator)
    sub=receipt.get("srt")
    if not isinstance(sub,dict):raise ValueError("Thiếu SRT hội thoại.")
    turns=verify_timeline(p,receipt,sub["output"])
    take=LocalTake(Path(receipt["output"]).resolve(strict=True),
        "\n".join(f"{line['speaker']}: {line['text']}" for line in p["lines"]),
        receipt["seconds"],receipt["sha256"],Path(sub["output"]).resolve(strict=True),sub["sha256"])
    return DialogueTake(take,turns).verify()


# Leave a small margin for codec padding, rounding and video frame boundaries.
FIT_MARGIN=.08
FIT_MIN_GAP=.1
FIT_MAX_SPEED=1.25
FIT_ATTEMPTS=2


def scene_dialogue_budget(clip,index,count,transition_ms,*,inspect=None):
    """Read the video stream only. Never guess a scene budget from container audio."""
    from creative_studio_lite import TRANSITIONS
    from quality_check import duration,local_probe
    if (type(index) is not int or type(count) is not int or not 0<=index<count
            or type(transition_ms) is not int or transition_ms not in TRANSITIONS.values()):
        raise ValueError("Cảnh hoặc chuyển cảnh không hợp lệ.")
    if clip is None:return None
    clip=Path(clip).resolve(strict=True)
    from local_voice_source import file_signature
    stamp=file_signature(clip)
    if inspect is None:
        from creative_studio_lite import executable
        binary=executable("ffprobe")
        inspect=lambda p:local_probe(p,binary)
    data=inspect(clip)
    stream=next((x for x in data["streams"] if x.get("codec_type")=="video"
                 and not x.get("disposition",{}).get("attached_pic")),None)
    seconds=duration(stream,{}) if stream else None
    if file_signature(clip)!=stamp:raise ValueError("Clip đã đổi trong lúc kiểm tra.")
    if seconds is None:return None
    fade=transition_ms/1000
    if fade and seconds<=2*fade+1/30:return None
    available=seconds-fade*((index>0)+(index<count-1))
    return available if 0<available<=3600 else None


@dataclass(frozen=True)
class FitPlan:
    project:dict
    estimated_seconds:float
    target_seconds:float


def scene_fit_plan(project,take,budget):
    """Estimate a bounded edit from measured speech intervals, never shorten text.

    The next real synthesis is mandatory: TTS duration can vary and effects may
    contain tails. No predicted duration is treated as an actual measured fit.
    """
    budget=numeric(budget,.001,3600,"Thời lượng cảnh")
    p=validate_project(project,draft=False);take.verify()
    timeline=[{"turn":t.number,"speaker":t.speaker,"text":t.text,
               "start_ms":t.start_ms,"end_ms":t.end_ms} for t in take.turns]
    verify_timeline(p,{"timeline":timeline,"seconds":take.audio.seconds},take.audio.srt)
    if take.audio.seconds<=budget:
        return FitPlan(p,take.audio.seconds,budget)
    target=budget-min(FIT_MARGIN,budget*.02)
    lines=p["lines"];durations=[t.seconds for t in take.turns]
    # Remove excess trailing silence first, then share the remaining reduction
    # across breaks. Preserve short breaks and never increase any break.
    excess=sum(durations)+sum(line["pause"] for line in lines)-target
    remove=min(lines[-1]["pause"],max(0,excess))
    lines[-1]["pause"]=round(max(0,lines[-1]["pause"]-remove),8)
    excess-=remove
    available=[max(0,line["pause"]-FIT_MIN_GAP) for line in lines[:-1]]
    total=sum(available)
    ratio=min(1,max(0,excess)/total) if total else 0
    for line,room in zip(lines[:-1],available):
        if room and ratio:
            floor=min(line["pause"],FIT_MIN_GAP)
            line["pause"]=round(max(floor,math.floor((line["pause"]-room*ratio)*100+1e-8)/100),8)
    speech_target=target-sum(line["pause"] for line in lines)
    speeds=[line["speed"] for line in lines]
    def estimate(factor):
        return sum(length*old/min(FIT_MAX_SPEED,old*factor) for length,old in zip(durations,speeds))
    if speech_target<estimate(2)-1e-8:
        shortest=estimate(2)+sum(line["pause"] for line in lines)
        raise ValueError(f"Với tốc độ tối đa 1,25× và khoảng nghỉ tự nhiên, dự kiến vẫn cần {shortest:.2f}s. "
                         "Hãy rút ngắn lời thoại, giảm khoảng nghỉ thủ công hoặc dùng cảnh dài hơn.")
    if sum(durations)>speech_target:
        low,high=1.,2.
        for _ in range(40):
            mid=(low+high)/2
            if estimate(mid)<=speech_target:high=mid
            else:low=mid
        for line,old in zip(lines,speeds):
            line["speed"]=min(FIT_MAX_SPEED,max(old,math.ceil(old*high*100-1e-8)/100))
    estimate_seconds=sum(length*old/line["speed"]+line["pause"] for length,old,line in zip(durations,speeds,lines))
    return FitPlan(validate_project(p,draft=False),estimate_seconds,budget)


# Tiny overrun: a uniform sample-rate correction maps every PCM boundary to
# the same time scale, unlike a fresh (variable) model inference or trimming.
# Never apply it to a substantial mismatch; user must confirm the new file.
MICROFIT_OVERRUN=.10
MICROFIT_MAX_RATE=1.02


def microfit_target(seconds,budget,fmt):
    """Return a conservative target when the final correction is at most 2%."""
    if fmt not in ("wav","mp3"):raise ValueError("Chọn WAV hoặc MP3.")
    seconds=numeric(seconds,.001,3600,"Thời lượng bản thu")
    budget=numeric(budget,.001,3600,"Thời lượng cảnh")
    # Leave room for normalizing to 30 FPS and, for MP3, encoder padding.
    target=budget-min(.080 if fmt=="mp3" else .050,budget*.01)
    if 0<seconds-budget<=MICROFIT_OVERRUN+1e-8 and target>0 and seconds/target<=MICROFIT_MAX_RATE:
        return target
    return None


@dataclass(frozen=True)
class FitResult:
    project:dict
    take:DialogueTake
    attempts:int
    correction_rate:float=1.


def _fit_timing_receipt(take):
    return {"timeline":[{"turn":t.number,"speaker":t.speaker,"text":t.text,
        "start_ms":t.start_ms,"end_ms":t.end_ms} for t in take.turns],"seconds":take.audio.seconds}


def _microfit_candidate(project,take,output,budget,target,measure):
    """Resample all of the verified take, then scale all subtitle boundaries.

    FFmpeg decodes both formats into PCM. Uniform rate correction preserves the
    waveform order and relative timing with a tiny corresponding pitch change;
    no speech is cut and no voice model is called. The reported model speed
    stays as the original synthesis setting; only measured pauses are updated.
    """
    import threading,wave
    from creative_studio_lite import executable,run_ffmpeg,timecode
    from voice_video_bridge import digest
    p=validate_project(project,draft=False);take.verify()
    verify_timeline(p,_fit_timing_receipt(take),take.audio.srt)
    ffmpeg=executable("ffmpeg");cancel=threading.Event()
    work=Path(output).parent;original_pcm=work/"micro-source.wav";adjusted=work/"micro-adjusted.wav"
    run_ffmpeg(ffmpeg,["-i",take.audio.path,"-map","0:a:0","-vn","-ar","48000","-c:a","pcm_s16le",original_pcm],cancel)
    with wave.open(str(original_pcm),"rb") as audio:
        frames=audio.getnframes();rate=audio.getframerate();channels=audio.getnchannels()
        if rate!=48000 or channels not in (1,2) or audio.getsampwidth()!=2 or frames<=0:
            raise ValueError("Không đọc được PCM để căn tinh.")
    if abs(frames/rate-take.audio.seconds)>.030:
        raise ValueError("Thời lượng giải mã không khớp bản thu; cần tạo lại hội thoại.")
    new_rate=math.ceil(frames/target)
    factor=new_rate/rate
    if not 1<factor<=MICROFIT_MAX_RATE:
        raise ValueError("Cần căn quá 2%; hãy rút ngắn câu hoặc dùng Căn vừa cảnh thông thường.")
    run_ffmpeg(ffmpeg,["-i",original_pcm,"-map","0:a:0","-af",f"asetrate={new_rate},aresample={rate}",
                       "-c:a","pcm_s16le",adjusted],cancel)
    with wave.open(str(adjusted),"rb") as audio:
        if (audio.getframerate(),audio.getnchannels(),audio.getsampwidth())!=(rate,channels,2):
            raise ValueError("PCM căn tinh không đúng định dạng.")
        new_frames=audio.getnframes();seconds=new_frames/rate
    if new_frames<=0 or abs(new_frames-frames/factor)>2 or seconds>target+.00005:
        raise ValueError("Căn tinh không đạt số mẫu âm thanh dự kiến; giữ bản thu cũ.")
    # Map from the old verified receipt to the actual new PCM frame count.
    scale=seconds/take.audio.seconds
    turns=tuple(TurnTiming(t.number,t.speaker,t.text,round(t.start_ms*scale),round(t.end_ms*scale))
                for t in take.turns)
    if any(t.end_ms<=t.start_ms or (i and t.start_ms<turns[i-1].end_ms) for i,t in enumerate(turns)):
        raise ValueError("Mốc phụ đề sau căn tinh không hợp lệ.")
    for i,line in enumerate(p["lines"]):
        end=turns[i].end_ms/1000
        next_start=turns[i+1].start_ms/1000 if i+1<len(turns) else seconds
        line["pause"]=round(max(0,next_start-end),8)
    p=validate_project(p,draft=False)
    output=Path(output)
    if output.suffix.lower()==".mp3":
        # Verify the actual encoded duration in addition to the PCM duration.
        run_ffmpeg(ffmpeg,["-i",adjusted,"-map","0:a:0","-c:a","libmp3lame","-b:a","192k",output],cancel)
    else:publish_new(adjusted,output)
    srt=output.with_suffix(".srt")
    blocks=[f"{t.number}\n{timecode(t.start_ms)} --> {timecode(t.end_ms)}\n{t.speaker}: {t.text}\n" for t in turns]
    srt.write_text("\n".join(blocks),encoding="utf-8")
    measured=measure(output)
    if (type(measured) not in (int,float) or not math.isfinite(measured) or measured<=0
            or max(measured,seconds)>budget or turns[-1].end_ms>math.floor(budget*1000)):
        raise ValueError("Bản thu căn tinh vẫn vượt thời lượng cảnh sau mã hóa; không lưu.")
    result=DialogueTake(LocalTake(output.resolve(),take.audio.caption,seconds,digest(output),srt.resolve(),digest(srt)),turns)
    verify_timeline(p,_fit_timing_receipt(result),srt);result.verify();take.verify()
    return p,result,factor


def _publish_fit(project,candidate,original,output,attempts,correction_rate=1.):
    from dataclasses import replace
    from local_voice_source import file_signature
    candidate.verify();original.verify();subtitle=output.with_suffix(".srt")
    publish_new(candidate.audio.srt,subtitle);stamp=file_signature(subtitle)
    try:publish_new(candidate.audio.path,output)
    except BaseException:
        try:
            if file_signature(subtitle)==stamp:subtitle.unlink()
        except OSError:pass
        raise
    final=replace(candidate,audio=replace(candidate.audio,path=output.resolve(),srt=subtitle.resolve()))
    return FitResult(project,final.verify(),attempts,correction_rate)


def fit_dialogue_take(client,output,project,original,budget,*,catalog,consent=False,measure=None):
    """One explicit new destination; bounded retries; publish only a measured fit.

    All trial files stay in a private temporary directory. If no fit is
    achieved, the caller's current project, audio and SRT remain untouched.
    """
    from quality_check import duration,local_probe
    from creative_studio_lite import executable
    p=checked_render_project(project,catalog,consent);original.verify()
    budget=numeric(budget,.001,3600,"Thời lượng cảnh")
    if original.audio.seconds<=budget:
        raise ValueError("Bản thu đã vừa cảnh; không cần tạo lại.")
    output=Path(output).expanduser().absolute();subtitle=output.with_suffix(".srt")
    if output.suffix.lower() not in (".wav",".mp3") or not output.parent.is_dir():
        raise ValueError("Chọn WAV/MP3 trong thư mục đã có.")
    if any(x.exists() or x.is_symlink() for x in (output,subtitle)):
        raise FileExistsError("Chọn tên đầu ra mới; không ghi đè.")
    if measure is None:
        binary=executable("ffprobe")
        def measure(path):
            data=local_probe(path,binary)
            stream=next((x for x in data["streams"] if x.get("codec_type")=="audio"),None)
            return duration(stream,data) if stream else None
    fmt=output.suffix.lower()[1:]
    with tempfile.TemporaryDirectory(prefix=".cstudio-fit-",dir=output.parent) as directory:
        work=Path(directory);current=original
        target=microfit_target(current.audio.seconds,budget,fmt)
        if target is not None:
            p,new,rate=_microfit_candidate(p,current,work/("micro."+fmt),budget,target,measure)
            return _publish_fit(p,new,original,output,0,rate)
        for attempt in range(1,FIT_ATTEMPTS+1):
            plan=scene_fit_plan(p,current,budget)
            if plan.project==p:raise ValueError("Không còn thông số để căn vừa cảnh.")
            candidate=render_dialogue_take(client,work/f"fit-{attempt}{output.suffix.lower()}",
                                           plan.project,catalog=catalog,consent=consent)
            measured=measure(candidate.audio.path)
            if type(measured) not in (int,float) or not math.isfinite(measured) or measured<=0:
                raise ValueError("Không xác minh được thời lượng bản thu mới bằng FFprobe.")
            p=plan.project;current=candidate
            if (max(measured,candidate.audio.seconds)<=budget
                    and candidate.turns[-1].end_ms<=math.floor(budget*1000)):
                return _publish_fit(p,candidate,original,output,attempt)
            # Tiny residual overrun after synthesis: avoid another unpredictable
            # inference. Coded padding alone is handled using the PCM duration.
            target=microfit_target(max(measured,current.audio.seconds),budget,fmt)
            if target is not None:
                p,new,rate=_microfit_candidate(p,current,work/("micro."+fmt),budget,target,measure)
                return _publish_fit(p,new,original,output,attempt,rate)
            if candidate.audio.seconds<=budget:
                raise ValueError(f"Bản thu mới {measured:.3f}s vẫn vượt cảnh {budget:.3f}s sau mã hóa. "
                                 "Hãy giảm thêm thời lượng lời thoại.")
        raise ValueError(f"Sau {FIT_ATTEMPTS} lần thử, bản thu vẫn dài {max(measured,current.audio.seconds):.3f}s / {budget:.3f}s. "
                         "Giữ nguyên bản thu cũ; hãy rút ngắn lời thoại hoặc dùng cảnh dài hơn.")


def timeline_revision(project,take,revision):
    """Validate a timing-only revision against the actual immutable take.

    Predictions are never exported as subtitles. The actual Voice AI render
    measures fresh PCM boundaries; subsequent turns move with the revision.
    The first turn still starts at zero and the final pause is preserved.
    """
    p=validate_project(project,draft=False);new=validate_project(revision,draft=False);take.verify()
    timeline=[{"turn":t.number,"speaker":t.speaker,"text":t.text,
               "start_ms":t.start_ms,"end_ms":t.end_ms} for t in take.turns]
    verify_timeline(p,{"timeline":timeline,"seconds":take.audio.seconds},take.audio.srt)
    estimate_timeline(p,new,take.turns)
    if new["lines"][-1]["pause"]!=p["lines"][-1]["pause"]:
        raise ValueError("Timeline chỉnh khoảng nghỉ trước lượt, không thay đổi nghỉ cuối bản thu.")
    return new


def estimate_timeline(original,revision,turns):
    """Draw an estimate, using the old measured speech duration and speed ratio.

    A changed speed is not an edit of the old audio; a model may produce a
    different actual length. Keeping unchanged turns uses their measured bounds.
    """
    original=validate_project(original,draft=False);revision=validate_project(revision,draft=False)
    if (original["mode"],original["characters"],len(original["lines"]))!=(revision["mode"],revision["characters"],len(revision["lines"])) or len(turns)!=len(original["lines"]):
        raise ValueError("Timeline không khớp hội thoại.")
    for a,b,t in zip(original["lines"],revision["lines"],turns):
        if (a["speaker"],a["text"],a["changer"])!=(b["speaker"],b["text"],b["changer"]) or (t.speaker,t.text)!=(a["speaker"],a["text"]):
            raise ValueError("Lời thoại, giọng hoặc hiệu ứng đã thay đổi.")
    elapsed=0.;rows=[]
    for a,b,t in zip(original["lines"],revision["lines"],turns):
        start=round(elapsed);elapsed+=(t.end_ms-t.start_ms)*a["speed"]/b["speed"]
        end=max(start+1,round(elapsed))
        rows.append(TurnTiming(t.number,t.speaker,t.text,start,end))
        elapsed+=b["pause"]*1000
    return tuple(rows),round(elapsed)/1000


@dataclass(frozen=True)
class ScenePreviewSpec:
    clip:Path
    index:int
    count:int
    transition_ms:int
    ratio:str
    ambient:int
    voice:int
    signature:tuple

    @property
    def head_ms(self):return self.transition_ms if self.index>0 else 0

    @property
    def tail_ms(self):return self.transition_ms if self.index<self.count-1 else 0

    def verify(self):
        from local_voice_source import file_signature
        if file_signature(self.clip)!=self.signature:raise ValueError("Clip đã đổi; mở lại cảnh để xem thử.")
        return self


def make_scene_preview(clip,index,count,transition_ms,ratio,ambient,voice):
    from creative_studio_lite import RATIOS,TRANSITIONS,VOLUME_LEVELS,VIDEO_EXTENSIONS
    from local_voice_source import file_signature
    if (type(index) is not int or type(count) is not int or not 0<=index<count
            or type(transition_ms) is not int or transition_ms not in TRANSITIONS.values()
            or ratio not in RATIOS or type(ambient) is not int or ambient not in VOLUME_LEVELS
            or type(voice) is not int or voice not in VOLUME_LEVELS):
        raise ValueError("Thiết lập xem thử cảnh không hợp lệ.")
    if clip is None:return None
    clip=Path(clip).resolve(strict=True)
    if not clip.is_file() or clip.suffix.lower() not in VIDEO_EXTENSIONS:raise ValueError("Chọn clip video cục bộ.")
    return ScenePreviewSpec(clip,index,count,transition_ms,ratio,ambient,voice,file_signature(clip))


def render_scene_preview(spec,take,output,*,cancelled=None):
    """Render a separate preview of exactly the selected scene, with timed cues.

    Use the established Video Studio renderer for final size, ambience and
    subtitles. Incoming/outgoing transition time is reserved, but neighbouring
    pictures and external soundtrack are not part of this single-scene preview.
    """
    import threading,wave
    from creative_studio_lite import executable,run_ffmpeg,assemble,timecode,publish_exclusive
    from quality_check import duration,local_probe
    if not isinstance(spec,ScenePreviewSpec):raise ValueError("Chưa có clip cảnh để xem thử.")
    cancelled=cancelled or threading.Event()
    def guard():
        if cancelled.is_set():raise RuntimeError("Đã dừng xem thử.")
        spec.verify();take.verify()
    guard()
    dest=Path(output).expanduser().absolute()
    if dest.suffix.lower()!=".mp4" or not dest.parent.is_dir():raise ValueError("Chọn tên MP4 mới trong thư mục đã có.")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Tệp xem thử đã tồn tại; chọn tên mới.")
    budget=scene_dialogue_budget(spec.clip,spec.index,spec.count,spec.transition_ms)
    if budget is None or take.audio.seconds>budget:raise ValueError("Bản thu chưa vừa phần cảnh; hãy căn vừa cảnh trước.")
    ffmpeg=executable("ffmpeg");ffprobe=executable("ffprobe")
    with tempfile.TemporaryDirectory(prefix=".cstudio-scene-preview-",dir=dest.parent) as directory:
        work=Path(directory);padded=work/"voice.wav";shifted=work/"dialogue.srt";movie=work/"preview.mp4"
        # PCM padding, not a cut; the configured first gap is reserved by the renderer.
        run_ffmpeg(ffmpeg,["-i",take.audio.path,"-map","0:a:0","-vn","-af",f"aresample=48000,aformat=channel_layouts=stereo,adelay={spec.head_ms}:all=1",
                           "-ar","48000","-ac","2","-c:a","pcm_s16le",padded],cancelled)
        with wave.open(str(padded),"rb") as audio:
            seconds=audio.getnframes()/audio.getframerate()
        if seconds>budget+spec.head_ms/1000+1e-6:
            raise ValueError("Âm thanh giải mã vượt phần cảnh; không cắt lời thoại.")
        blocks=[]
        for t in take.turns:
            a=t.start_ms+spec.head_ms;b=t.end_ms+spec.head_ms
            if b>math.floor((budget+spec.head_ms/1000)*1000+1e-6):raise ValueError("Mốc phụ đề vượt phần cảnh.")
            blocks.append(f"{t.number}\n{timecode(a)} --> {timecode(b)}\n{t.speaker}: {t.text}\n")
        shifted.write_text("\n".join(blocks),encoding="utf-8")
        guard()
        assemble([spec.clip],movie,ratio=spec.ratio,mute=True,audio=padded,subtitles=shifted,
                 ambient_volume=spec.ambient,voice_volume=spec.voice,preview=True,
                 cancelled=cancelled,source_check=guard,progress=lambda _:None)
        data=local_probe(movie,ffprobe)
        stream=next((x for x in data["streams"] if x.get("codec_type")=="video"),None)
        length=duration(stream,{}) if stream else None
        if (length is None or not any(x.get("codec_type")=="audio" for x in data["streams"])
                or max(seconds,(take.turns[-1].end_ms+spec.head_ms)/1000)+spec.tail_ms/1000>length+.001):
            raise ValueError("Xem thử không còn đủ thời lượng sau chuẩn hóa video; không xuất bản xem thử.")
        guard();publish_exclusive(movie,dest)
    return dest.resolve(strict=True)
