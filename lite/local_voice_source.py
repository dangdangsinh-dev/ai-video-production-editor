"""Creative Studio Voice AI selection and verified local takes for Video Studio."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from assembly_workflow import read_subtitles
from vietnamese_voice_bridge import (
    checked_movie_take, checked_scene_text, character_voice_key,
    voice_preferences_path, _save_voice_json,
)
from voice_video_bridge import VoiceClient, checked_voice, digest

MODES=("v3turbo","v3nano")
CUES=("[cười]","[thở dài]","[hắng giọng]","[khóc]","[ho]","[hít thở]",
      "[nức nở]","[ngáp]","[thở gấp]","[nghỉ 0.5s]","[nghỉ 1s]","[nghỉ 2s]")
MAX_SETTINGS=128*1024


def settings_path():
    return voice_preferences_path().with_name("voice-ai-local.json")


def choice(mode,key,speed,fmt):
    checked_voice(key,mode)
    if type(speed) not in (int,float) or not math.isfinite(speed) or not .75<=speed<=1.25 or fmt not in ("wav","mp3"):
        raise ValueError("Chọn tốc độ 0.75–1.25 và định dạng WAV/MP3.")
    return {"mode":mode,"key":key,"speed":float(speed),"format":fmt}


def load_settings(path):
    path=Path(path)
    try:
        with path.open("rb") as f:raw=f.read(MAX_SETTINGS+1)
    except FileNotFoundError:
        if path.is_symlink():raise ValueError("Liên kết cấu hình bị hỏng.")
        return {"version":1,"install":"","characters":{}}
    if len(raw)>MAX_SETTINGS:raise ValueError("Cấu hình Voice AI quá lớn.")
    data=json.loads(raw.decode("utf-8"))
    if not isinstance(data,dict) or set(data)!={"version","install","characters"} or type(data["version"]) is not int or data["version"]!=1:
        raise ValueError("Cấu hình Voice AI không hợp lệ.")
    install=data["install"];chars=data["characters"]
    if not isinstance(install,str) or len(install)>4096 or (install and (not Path(install).is_absolute() or any(ord(c)<32 for c in install))):
        raise ValueError("Đường dẫn Voice AI không hợp lệ.")
    if not isinstance(chars,dict) or len(chars)>64:raise ValueError("Danh mục giọng nhân vật không hợp lệ.")
    for key,row in chars.items():
        if character_voice_key(key)!=key or not isinstance(row,dict) or set(row)!={"mode","key","speed","format"}:
            raise ValueError("Cấu hình nhân vật không hợp lệ.")
        choice(row["mode"],row["key"],row["speed"],row["format"])
    return data


def remember_install(path,install):
    install=str(Path(install).resolve(strict=True))
    data=load_settings(path)
    # A different installation may have unrelated personal voice IDs.
    if data["install"]!=install:
        if data["characters"]:
            raise ValueError("Đang có giọng nhân vật ở thư mục Voice AI khác; kết nối phiên này, giữ cấu hình cũ.")
        data={"version":1,"install":install,"characters":{}}
        _save_voice_json(path,data)
    return data


def remember_character(path,install,character,prefs,*,expected):
    data=load_settings(path)
    if data["install"]!=str(Path(install).resolve(strict=True)):
        raise ValueError("Thư mục Voice AI đã đổi; kết nối lại.")
    key=character_voice_key(character)
    if data["characters"].get(key)!=expected:
        raise ValueError("Giọng đã lưu đã thay đổi; mở lại cửa sổ.")
    if key not in data["characters"] and len(data["characters"])>=64:
        raise ValueError("Tối đa 64 nhân vật.")
    data["characters"][key]=choice(prefs["mode"],prefs["key"],prefs["speed"],prefs["format"])
    _save_voice_json(path,data)
    return data["characters"][key]


def label_catalog(rows):
    # Stable IDs are never inferred from names, including duplicate names.
    result={}
    keys=set()
    for row in rows:
        key=row["key"]
        if key in keys:continue
        keys.add(key)
        name=" ".join(row["name"].split())[:100]
        if not name:continue
        number=row.get("number")
        prefix=f"{number:02d} · " if type(number) is int and 0<number<=99999 else ""
        label=prefix+name+(" · cá nhân" if key.startswith("profile:") else "")
        if label in result:
            suffix=2
            while f"{label} ({suffix})" in result:suffix+=1
            label=f"{label} ({suffix})"
        result[label]=key
    return result


def normalized_caption(text,scene):
    # Existing scene renderer accepts one caption per clip, not arbitrary
    # multi-cue timing. Remove pause commands, preserve audible expressions.
    if not isinstance(text,str):raise ValueError("Lời thoại không hợp lệ.")
    text=text.strip()
    if scene:
        checked_scene_text(text)
        caption=re.sub(r"\[(?:nghỉ|nghi|pause)\s+\d+(?:[.,]\d+)?\s*(?:s|giây)?\]"," ",text,flags=re.I)
        return checked_scene_text(" ".join(caption.split()))
    if not 1<=len(text)<=3000 or any(ord(c)<32 and c not in "\r\n\t" for c in text):
        raise ValueError("Lời thoại cần 1–3000 ký tự.")
    return text


def checked_srt_for_audio(audio,srt):
    audio=Path(audio).resolve(strict=True)
    srt=Path(srt)
    if srt.is_symlink() or srt.resolve(strict=True)!=audio.with_suffix(".srt"):
        raise ValueError("SRT phải cùng tên và thư mục với bản thu.")
    srt=srt.resolve(strict=True)
    read_subtitles(srt)
    return srt


def file_signature(path):
    st=Path(path).stat()
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)


@dataclass(frozen=True)
class LocalTake:
    path:Path
    caption:str
    seconds:float
    sha256:str
    srt:Path|None=None
    srt_sha256:str|None=None

    def verify(self):
        path=checked_movie_take(self.path)
        if path!=self.path or digest(path)!=self.sha256:
            raise ValueError("Bản thu đã đổi từ lúc tạo; hãy tạo lại.")
        if self.srt:
            if checked_srt_for_audio(path,self.srt)!=self.srt or digest(self.srt)!=self.srt_sha256:
                raise ValueError("Phụ đề đã đổi từ lúc tạo; hãy tạo lại.")
            _,end=read_subtitles(self.srt)
            if end>self.seconds+.15:raise ValueError("Phụ đề dài hơn bản thu.")
        return self


def render_take(client,output,*,text,mode,key,speed,fmt,scene=False,consent=False,export_srt=True):
    caption=normalized_caption(text,scene)
    choice(mode,key,speed,fmt)
    output=Path(output).absolute()
    if output.suffix.lower()!="."+fmt:raise ValueError("Đuôi tệp không khớp định dạng.")
    if key.startswith("profile:") and consent is not True:raise ValueError("Xác nhận quyền sử dụng mẫu giọng.")
    # Client validates protocol, file hashes, receipt and exclusive publication.
    receipt=client.synthesize(output,text=text.strip(),mode=mode,voice_key=key,
                              speed=speed,consent=consent,export_srt=export_srt)
    st=receipt.get("srt")
    if export_srt and not isinstance(st,dict):raise ValueError("Thiếu kết quả SRT.")
    take=LocalTake(Path(receipt["output"]).resolve(strict=True),caption,receipt["seconds"],
                   receipt["sha256"],Path(st["output"]).resolve(strict=True) if st else None,st["sha256"] if st else None)
    return take.verify()
