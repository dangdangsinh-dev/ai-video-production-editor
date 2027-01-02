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
