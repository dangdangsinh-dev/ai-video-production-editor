"""Validated, local-only assembly commands and UTF-8 SRT subtitles."""
from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata
import json
import os
import tempfile

@dataclass(frozen=True)
class AssemblyPlan:
    count:int
    reverse:bool
    mute:bool
    ratio:str
    use_audio:bool
    use_subtitles:bool
    transition_ms:int=0
    use_music:bool=False
    use_asr:bool=False
    preserve_order:bool=False
    music_volume:int=25
    ambient_volume:int=0
    voice_volume:int=100
    preview_only:bool=False
    auto_dialogue:bool=False
    audit_after:bool=False
    choose_dialogue_folder:bool=False
    piper_script:bool=False
    piper_manifest:bool=False
    choose_dialogue_script:bool=False
    find_audio:bool=False
    find_subtitles:bool=False
    find_music:bool=False
    auto_output:bool=False
    check_only:bool=False
    check_before:bool=False
    save_plan:bool=False

def fold(text):
    text=unicodedata.normalize("NFD",text.casefold()).replace("đ","d")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())

def command_parts(command):
    """Split only recognized connectors; preserve decimal commas and dots."""
    normalized=fold(command.replace("\n",";")).rstrip(".!?")
    if not normalized.endswith("chuyen canh nhe"):
        normalized=re.sub(r"\s+nhe$","",normalized)
    for part in re.split(r"\s*;\s*|(?<!\d)[,.]|[,.](?!\d)|\s+(?:va sau do|va roi|sau do|tiep theo|roi|va)\s+",normalized):
        part=part.strip()
        if part.startswith("hay "):part=part[4:]
        if part:yield part


# Only three independently adjustable layers in the existing mixer. "Tiếng
# môi trường" means the whole original track, not AI extraction of rain/noise.
MIX_LABELS={"ambient_volume":"Tiếng nền gốc","voice_volume":"Lời thoại","music_volume":"Nhạc nền"}
_MIX_ALIASES={
    "nhac nen":"music_volume",
    "tieng nen goc":"ambient_volume","nen goc":"ambient_volume","am thanh nen goc":"ambient_volume",
    "tieng moi truong":"ambient_volume","am thanh moi truong":"ambient_volume",
    "loi thoai":"voice_volume","giong doc":"voice_volume","giong noi":"voice_volume",
}
_MIX_LAYER="("+"|".join(re.escape(x) for x in sorted(_MIX_ALIASES,key=len,reverse=True))+")"
_MIX_AMOUNT=r"(\d{1,3})\s*(?:%|phan tram)"
_MIX_PATTERNS=tuple(re.compile(prefix+_MIX_LAYER+connector+_MIX_AMOUNT) for prefix,connector in (
    (r"(?:am luong )?",r" (?:(?:o muc|o|muc|la|bang) )?"),
    (r"(?:dat|chinh|de|giu)(?: am luong)? ",r" (?:(?:o muc|o|muc|la|bang|ve muc|ve|thanh) )?"),
    (r"giam(?: am luong)? ",r" (?:xuong(?: con)?|con|ve muc|ve) "),
    (r"tang(?: am luong)? ",r" (?:len(?: muc)?|den|toi|ve muc|ve) "),
))
def mix_level(part):
    """Recognize an absolute target, never interpret 'giảm 20%' as a relative change."""
    silent=re.fullmatch(r"tat (?:am luong )?"+_MIX_LAYER,part)
    if silent:return _MIX_ALIASES[silent[1]],0
    for pattern in _MIX_PATTERNS:
        match=pattern.fullmatch(part)
        if match:
            amount=int(match[2])
            if amount>100:raise ValueError("Âm lượng phải từ 0 đến 100%.")
            return _MIX_ALIASES[match[1]],amount
    return None

def parse_mix_command(command,*,has_voice=False,has_music=False):
    """Return only explicit slider updates; no source switch, file access or export."""
    if not isinstance(command,str) or not command.strip() or len(command)>500:
        raise ValueError("Nhập câu lệnh phối âm 1–500 ký tự.")
    result={}
    for part in command_parts(command):
        level=mix_level(part)
        if level is None:
            raise ValueError("Chưa hỗ trợ phần lệnh: "+part+". Nêu mức đích, ví dụ ‘giảm nhạc nền xuống 20%’.")
        key,amount=level
        if key in result:raise ValueError("Lệnh âm lượng bị lặp: "+MIX_LABELS[key])
        if key=="music_volume" and not has_music:
            raise ValueError("Chưa chọn tệp nhạc nền.")
        if key!="music_volume" and not has_voice:
            raise ValueError("Cần âm thanh mới hoặc lồng tiếng theo cảnh để chỉnh lời thoại và tiếng nền gốc.")
        result[key]=amount
    if not result:raise ValueError("Chưa có mức âm lượng cần chỉnh.")
    return result


def transition_level(part):
    """Explicit supported fade target, never a relative change or an inferred value."""
    if part in ("khong chuyen canh","bo chuyen canh","bo mo chong","khong mo chong","tat chuyen canh"):
        return 0
    if part=="chuyen canh nhe":return 300
    amount=r"(?:0[,.]([235]) giay|([235]00)\s*ms)"
    subject=r"(?:thoi luong )?(?:chuyen canh(?: mo chong)?|mo chong)"
    patterns=(r"chuyen canh (?:mo chong )?",r"(?:dat|chinh) "+subject+r" (?:ve(?: muc)?|thanh|o(?: muc)?|la) ",
              r"giam "+subject+r" (?:xuong(?: con)?|con|ve(?: muc)?) ",
              r"tang "+subject+r" (?:len(?: muc)?|den|toi|ve(?: muc)?) ")
    for prefix in patterns:
        match=re.fullmatch(prefix+amount,part)
        if match:return int(match[1])*100 if match[1] else int(match[2])
    return None


def parse_edit_settings_command(command,count,*,has_voice=False,has_music=False):
    """Prepare settings-only updates; never open files, render or change sources."""
    if type(count) is not int or not 1<=count<=30 or not isinstance(command,str) or not command.strip() or len(command)>500:
        raise ValueError("Chọn 1–30 clip và nhập câu lệnh tối đa 500 ký tự.")
    result={}
    for part in command_parts(command):
        fade=transition_level(part)
        if fade is not None:
            if fade and count<2:raise ValueError("Chuyển cảnh cần ít nhất 2 clip.")
            updates={"transition_ms":fade}
        else:updates=parse_mix_command(part,has_voice=has_voice,has_music=has_music)
        for key,value in updates.items():
            if key in result:raise ValueError("Lệnh bị lặp: "+(MIX_LABELS.get(key) or "Chuyển cảnh"))
            result[key]=value
    if not result:raise ValueError("Chưa có thiết lập cần chỉnh.")
    return result


def parse_timeline_settings_command(command,count,*,has_voice=False,has_music=False):
    """Plan one permutation, or an explicitly opted-in sequence of up to six."""
    if type(count) is not int or not 1<=count<=30 or not isinstance(command,str) or not command.strip() or len(command)>500:
        raise ValueError("Chọn 1–30 clip và nhập câu lệnh tối đa 500 ký tự.")
    prefix,separator,body=command.partition(":")
    sequential=bool(separator and fold(prefix)=="chuoi timeline")
    if sequential:command=body
    result={};steps=[]
    for part in command_parts(command):
        move=re.fullmatch(r"(?:di chuyen|dua) (?:clip o )?vi tri (\d{1,2}) (?:den|ve|sang) vi tri (\d{1,2})",part)
        swap=re.fullmatch(r"doi cho (?:clip o )?vi tri (\d{1,2}) voi vi tri (\d{1,2})",part)
        if move or swap or part=="dao thu tu hien tai":
            if count<2:raise ValueError("Đổi thứ tự cần ít nhất hai clip.")
            order=list(range(count))
            if move or swap:
                match=move or swap
                a,b=int(match[1])-1,int(match[2])-1
                if not 0<=a<count or not 0<=b<count or a==b:
                    raise ValueError("Chọn hai vị trí khác nhau trong danh sách đang hiển thị.")
                if move:order.insert(b,order.pop(a))
                else:order[a],order[b]=order[b],order[a]
            else:order.reverse()
            if sequential:
                previous=steps[-1] if steps else tuple(range(count))
                steps.append(tuple(previous[i] for i in order))
                if len(steps)>6:raise ValueError("Chuỗi Timeline tối đa 6 thao tác thứ tự.")
                continue
            updates={"order":tuple(order)}
        else:updates=parse_edit_settings_command(part,count,has_voice=has_voice,has_music=has_music)
        for key,value in updates.items():
            if key in result:raise ValueError("Lệnh bị lặp: "+(MIX_LABELS.get(key) or {"transition_ms":"Chuyển cảnh","order":"Thứ tự"}[key]))
            result[key]=value
    if sequential:
        if len(steps)<2:raise ValueError("Chuỗi Timeline cần ít nhất hai thao tác thứ tự; dùng lệnh thường cho một thao tác.")
        if steps[-1]==tuple(range(count)):raise ValueError("Chuỗi đưa thứ tự về trạng thái cũ; kiểm tra lại yêu cầu.")
        result.update(order=steps[-1],order_steps=tuple(steps))
    if not result:raise ValueError("Chưa có thiết lập cần chỉnh.")
    return result


def parse_command(command, count, ratio="9:16", mute=True, reverse=False, audio=False, subtitles=False, transition_ms=0, music=False, asr=False, *, preserve_order=False, music_volume=25, ambient_volume=0, voice_volume=100, dialogue=False):
    if not isinstance(command,str) or not command.strip() or len(command)>500 or not 1<=count<=30:
        raise ValueError("Chọn 1–30 clip và nhập câu lệnh tối đa 500 ký tự.")
    if ratio not in ("9:16","16:9","1:1"):raise ValueError("Tỷ lệ không hợp lệ.")
    if transition_ms not in (0,200,300,500):raise ValueError("Chuyển cảnh không hợp lệ.")
    if any(type(x) is not int or not 0<=x<=100 for x in (music_volume,ambient_volume,voice_volume)):
        raise ValueError("Âm lượng phải từ 0 đến 100%.")
    seen=set()
    def once(key):
        if key in seen:raise ValueError("Lệnh mâu thuẫn hoặc bị lặp: "+key)
        seen.add(key)
    keep_explicit=False
    preview_only=False
    auto_dialogue=False
    audit_after=False
    choose_dialogue_folder=False
    piper_script=False
    piper_manifest=False
    choose_dialogue_script=False
    find_audio=find_subtitles=find_music=False
    auto_output=False
    check_only=check_before=save_plan=False
    for part in command_parts(command):
        if not part:continue
        match=re.fullmatch(r"(?:dung|ghep noi|ghep|noi)(?: phim| video)?(?: (?:tat ca(?: \d{1,2})?|\d{1,2}) (?:clip|canh|video)| (?:clip|canh|video))?(?: theo (?:thu tu )?(?:ten(?: tep)?|so(?: thu tu)?)(?: (tang dan|giam dan))?| theo thu tu(?: hien tai)?)?",part)
        if match:
            once("dựng")
            requested=re.search(r"\b(\d{1,2}) (?:clip|canh|video)\b",part)
            if requested and int(requested[1])!=count:raise ValueError("Số clip đã chọn không khớp câu lệnh; không tự bỏ clip.")
            if " theo " in part:
                once("thứ tự")
                if part.endswith("thu tu hien tai"):preserve_order=True
                else:preserve_order=False;reverse=match[1]=="giam dan"
        elif part in ("ten tang dan","ten giam dan","theo ten tang dan","theo ten giam dan"):
            once("thứ tự");preserve_order=False;reverse=part.endswith("giam dan")
        elif part in ("theo thu tu hien tai","giu thu tu hien tai","dao thu tu hien tai"):
            once("thứ tự");preserve_order=True
            if part.startswith("dao"):reverse=not reverse
        elif re.fullmatch(r"(?:tat|bo|loai bo) (?:am thanh|tieng) goc",part):
            once("âm thanh gốc");mute=True
        elif re.fullmatch(r"giu(?: nguyen)? (?:am thanh|tieng) goc",part):
            once("âm thanh gốc");mute=False;keep_explicit=True
        elif (aspect:=re.fullmatch(r"(?:(?:ty le|khung hinh) )?(9:16|16:9|1:1)|(?:phim|video|khung hinh) (doc|ngang|vuong)(?: (9:16|16:9|1:1))?",part)):
            once("tỷ lệ")
            if aspect[1]:ratio=aspect[1]
            else:
                ratio={"doc":"9:16","ngang":"16:9","vuong":"1:1"}[aspect[2]]
                if aspect[3] and aspect[3]!=ratio:raise ValueError("Hướng khung hình và tỷ lệ mâu thuẫn.")
        elif part in ("tu tim am thanh moi","tu dong tim am thanh moi"):
            once("âm thanh mới");audio=True;find_audio=True
        elif part in ("ghep am thanh moi","chen am thanh moi"):
            once("âm thanh mới")
            if not audio:raise ValueError("Chưa chọn tệp âm thanh mới.")
            audio=True
        elif part in ("khong ghep am thanh moi","khong chen am thanh moi"):
            once("âm thanh mới");audio=False
        elif part in ("tu tim phu de srt","tu dong tim phu de srt"):
            once("phụ đề");subtitles=True;asr=False;find_subtitles=True
        elif part in ("chen phu de","ghep phu de","chen phu de srt"):
            once("phụ đề")
            if not subtitles:raise ValueError("Chưa chọn tệp phụ đề SRT.")
            subtitles=True;asr=False
        elif part in ("khong chen phu de","khong ghep phu de"):
            once("phụ đề");subtitles=False;asr=False
        elif part in ("tao phu de tu loi thoai","tu dong tao phu de tu loi thoai","chen phu de tu loi thoai"):
            once("phụ đề lời thoại")
        elif part in ("tao phu de tu dong","nhan dang loi noi"):
            once("phụ đề")
            if not asr:raise ValueError("Chưa chọn mô hình Whisper cục bộ.")
            asr=True;subtitles=False
        elif part in ("khong tao phu de tu dong","khong nhan dang loi noi"):
            once("phụ đề");asr=False
        elif part in ("tu tim nhac nen","tu dong tim nhac nen"):
            once("nhạc nền");music=True;find_music=True
        elif part in ("chen nhac nen","ghep nhac nen"):
            once("nhạc nền")
            if not music:raise ValueError("Chưa chọn tệp nhạc nền.")
            music=True
        elif part in ("khong chen nhac nen","khong ghep nhac nen"):
            once("nhạc nền");music=False
        elif (level:=mix_level(part)) is not None:
            kind,amount=level
            if kind=="music_volume":once("âm lượng nhạc nền");music_volume=amount
            elif kind=="ambient_volume":once("âm lượng tiếng nền gốc");ambient_volume=amount
            else:once("âm lượng lời thoại");voice_volume=amount
        elif (fade:=transition_level(part)) is not None:
            once("chuyển cảnh");transition_ms=fade
        elif part in ("nhap loi thoai tu dong","ghep loi thoai tu dong","nhap loi thoai tu thu muc"):
            once("lời thoại tự động");auto_dialogue=True;choose_dialogue_folder=part.endswith("tu thu muc")
        elif part in ("tao giong piper theo kich ban","tao giong piper tu thu muc"):
            once("lời thoại tự động");auto_dialogue=True;piper_script=True;choose_dialogue_folder=part.endswith("tu thu muc")
        elif part in ("tao giong piper tu danh sach canh","long tieng piper tu danh sach canh","long tieng bang piper tu danh sach canh","tao giong piper tu tep danh sach canh"):
            once("lời thoại tự động");auto_dialogue=True;piper_script=True;piper_manifest=True;choose_dialogue_script="tu tep" in part
        elif part in ("chi kiem tra","chi kiem tra du an","chi kiem tra truoc khi dung"):
            once("kiểu xuất");check_only=True
        elif part in ("kiem tra truoc khi dung","kiem tra du an truoc khi dung","tu dong kiem tra truoc khi dung"):
            once("kiểm tra trước");check_before=True
        elif part in ("kiem tra phim sau xuat","kiem tra sau xuat","kiem tra phim sau khi xuat","kiem tra sau khi xuat"):
            once("kiểm tra sau xuất");audit_after=True
        elif part in ("luu phim tu dong","luu ket qua tu dong","luu vao thu muc ket qua"):
            once("nơi xuất");auto_output=True
        elif part in ("luu ke hoach tu dong","luu du an tu dong"):
            once("lưu kế hoạch");save_plan=True
        elif (export:=re.fullmatch(r"xuat (?:file |tep |video |phim )?mp4(?: (?:ty le )?(9:16|16:9|1:1)| (doc|ngang|vuong)(?: (9:16|16:9|1:1))?)?",part)):
            once("kiểu xuất");preview_only=False
            if any(export.groups()):
                once("tỷ lệ")
                ratio=export[1] or {"doc":"9:16","ngang":"16:9","vuong":"1:1"}[export[2]]
                if export[3] and export[3]!=ratio:raise ValueError("Hướng khung hình và tỷ lệ mâu thuẫn.")
        elif part in ("xem thu","xem thu phim","dung ban xem thu","chi xem thu"):
            once("kiểu xuất");preview_only=True
        else:raise ValueError("Chưa hỗ trợ phần lệnh: "+part+". Không thực hiện một phần lệnh.")
    if "dựng" not in seen:raise ValueError("Bắt đầu bằng ‘Dựng … clip’.")
    if "phụ đề lời thoại" in seen and (not (auto_dialogue or dialogue) or "phụ đề" in seen):
        raise ValueError("Phụ đề từ lời thoại cần lồng tiếng theo cảnh, không dùng cùng SRT/Whisper.")
    if auto_dialogue:
        if keep_explicit or ("âm thanh mới" in seen and audio) or "phụ đề" in seen:
            raise ValueError("Lời thoại tự động tự tạo phụ đề và thay âm thanh/SRT chung; không dùng lệnh phụ đề riêng hoặc giữ tiếng gốc.")
        mute=True;audio=False;subtitles=False;asr=False
    if check_only and (auto_output or audit_after or check_before or save_plan):raise ValueError("Chỉ kiểm tra không xuất phim; không dùng cùng lưu tự động, kiểm tra sau xuất hoặc kiểm tra rồi dựng.")
    if save_plan and preview_only:raise ValueError("Lưu kế hoạch tự động chỉ dùng khi xuất MP4, không phải xem thử.")
    if auto_output and preview_only:raise ValueError("Lưu phim tự động chỉ dùng khi xuất MP4, không phải xem thử.")
    if audit_after and preview_only:raise ValueError("Kiểm tra phim sau xuất cần xuất MP4, không phải xem thử.")
    if keep_explicit and audio:raise ValueError("Âm thanh mới sẽ thay âm thanh gốc; hai yêu cầu đang mâu thuẫn.")
    if transition_ms and count<2:raise ValueError("Chuyển cảnh cần ít nhất 2 clip.")
    if asr and (subtitles or (mute and not audio)):raise ValueError("Phụ đề tự động cần âm thanh chính và không ghép đồng thời SRT.")
    if "âm lượng nhạc nền" in seen and not music:raise ValueError("Chưa chọn hoặc đã tắt nhạc nền.")
    if seen & {"âm lượng tiếng nền gốc","âm lượng lời thoại"} and not (audio or dialogue or auto_dialogue):
        raise ValueError("Âm lượng lời thoại/tiếng nền gốc cần âm thanh mới hoặc lồng tiếng theo cảnh.")
    return AssemblyPlan(count,reverse,mute,ratio,audio,subtitles,transition_ms,music,asr,preserve_order,music_volume,ambient_volume,voice_volume,preview_only,auto_dialogue,audit_after,choose_dialogue_folder,piper_script,piper_manifest,choose_dialogue_script,find_audio,find_subtitles,find_music,auto_output,check_only,check_before,save_plan)

def parse_movie_settings_command(command,count,ratio,*,keep_original=False,audio=False,subtitles=False,
                                 music=False,asr=False,dialogue=False,transition_ms=0,music_volume=25,
                                 ambient_volume=25,voice_volume=100):
    """Reuse the local command parser without changing the existing storyboard or selected media."""
    if type(count) is not int or any(type(v) is not bool for v in (keep_original,audio,subtitles,music,asr,dialogue)):
        raise ValueError("Thiết lập nguồn phim không hợp lệ.")
    if dialogue and (audio or subtitles or asr):
        raise ValueError("Chọn một kiểu lời thoại/phụ đề trước khi dùng câu lệnh.")
    if asr and (not audio or subtitles):
        raise ValueError("Whisper cần âm thanh mới và không dùng cùng SRT.")
    voice=audio or dialogue
    if (isinstance(command,str) and command.strip() and len(command)<=500 and
            1<=count<=30 and ratio in ("9:16","16:9","1:1") and
            transition_ms in (0,200,300,500) and (not transition_ms or count>=2) and
            all(type(v) is int and 0<=v<=100 for v in (ambient_volume,voice_volume,music_volume))):
        parts=list(command_parts(command))
        if parts and all(mix_level(part) is not None or transition_level(part) is not None for part in parts):
            return {"keep_original":keep_original,"transition_ms":transition_ms,
                    "ambient_volume":ambient_volume,"voice_volume":voice_volume,"music_volume":music_volume,
                    **parse_edit_settings_command(command,count,has_voice=voice,has_music=music)}
    parsed=parse_command(command,count,ratio,mute=voice or not keep_original,audio=audio,
        subtitles=subtitles,transition_ms=transition_ms,music=music,asr=asr,
        preserve_order=True,music_volume=music_volume,ambient_volume=ambient_volume,
        voice_volume=voice_volume,dialogue=dialogue)
    if parsed.ratio!=ratio or parsed.reverse or not parsed.preserve_order:
        raise ValueError("Câu lệnh tạo phim không đổi tỷ lệ hoặc thứ tự cảnh đã lập.")
    if (parsed.find_audio or parsed.find_subtitles or parsed.find_music or parsed.auto_dialogue or
            parsed.preview_only or parsed.check_only or parsed.auto_output):
        raise ValueError("Chọn nguồn, chế độ xem thử hoặc tự tìm tệp trong màn hình dựng chính; câu lệnh này chỉ nạp thiết lập.")
    if (parsed.use_audio,parsed.use_subtitles,parsed.use_music,parsed.use_asr)!=(audio,subtitles,music,asr):
        raise ValueError("Chọn hoặc bỏ tệp âm thanh/phụ đề trên giao diện trước; câu lệnh không thay nguồn.")
    if voice and not parsed.mute:
        raise ValueError("Khi có lời thoại, dùng ‘tiếng nền gốc …%’ để giữ tiếng môi trường.")
    return {"keep_original":keep_original if voice else not parsed.mute,
            "transition_ms":parsed.transition_ms,"ambient_volume":parsed.ambient_volume,
            "voice_volume":parsed.voice_volume,"music_volume":parsed.music_volume}


def movie_settings_command_text(count,ratio,*,keep_original=False,audio=False,dialogue=False,
                                music=False,transition_ms=0,ambient_volume=25,voice_volume=100,music_volume=25):
    """Editable example reflecting the current render settings, without file paths."""
    parts=["Dựng tất cả cảnh",f"tỷ lệ {ratio}"]
    if audio or dialogue:parts.extend((f"tiếng nền gốc {ambient_volume}%",f"lời thoại {voice_volume}%"))
    else:parts.append("giữ tiếng gốc" if keep_original else "tắt tiếng gốc")
    if music:parts.append(f"nhạc nền {music_volume}%")
    parts.append(f"chuyển cảnh {transition_ms}ms" if transition_ms else "không chuyển cảnh")
    parts.append("xuất MP4")
    return "; ".join(parts)


BUILTIN_COMMANDS={
    "Phim dọc — xem thử":"Dựng tất cả clip; tỷ lệ 9:16; xem thử phim",
    "Chỉ kiểm tra dự án":"Dựng tất cả clip theo tên; chỉ kiểm tra dự án",
    "Xuất MP4 và lưu kế hoạch":"Dựng tất cả clip theo tên; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; lưu kế hoạch tự động; kiểm tra sau xuất",
    "Xuất phim tự động — MP4":"Dựng tất cả clip theo tên; tỷ lệ 9:16; xuất MP4; lưu phim tự động; kiểm tra phim sau xuất",
    "Tự tìm âm thanh/SRT — MP4":"Dựng tất cả clip; tự tìm âm thanh mới; tự tìm phụ đề SRT; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất",
    "Phim dọc — xuất MP4":"Dựng tất cả clip; tỷ lệ 9:16; xuất MP4",
    "Phim ngang — xuất MP4":"Dựng tất cả clip; tỷ lệ 16:9; xuất MP4",
    "Chuyển cảnh nhẹ — xem thử":"Dựng tất cả clip; chuyển cảnh nhẹ; xem thử phim",
    "Lời thoại tự động — MP4":"Dựng tất cả clip; nhập lời thoại tự động; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất",
    "Piper từ danh sách cảnh — MP4":"Dựng tất cả clip; tạo giọng Piper từ danh sách cảnh; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất",
    "Piper theo kịch bản — MP4":"Dựng tất cả clip; tạo giọng Piper theo kịch bản; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất",
}

def checked_command_template(name,command):
    if not isinstance(name,str) or not name.strip() or len(name.strip())>60 or any(ord(c)<32 for c in name):
        raise ValueError("Tên mẫu cần 1–60 ký tự, không xuống dòng.")
    if not isinstance(command,str) or not command.strip() or len(command.strip())>500 or any(ord(c)<32 and c not in "\n\t" for c in command):
        raise ValueError("Câu lệnh mẫu cần 1–500 ký tự.")
    return name.strip(),command.strip()

def load_command_templates(path):
    path=Path(path)
    if not path.exists():return {}
    if not path.is_file() or path.stat().st_size>256000:
        raise ValueError("Tệp mẫu lệnh không hợp lệ.")
    try:
        data=json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data,dict) or set(data)!={"version","templates"} or type(data["version"]) is not int or data["version"]!=1:
            raise ValueError("Phiên bản mẫu lệnh không hợp lệ.")
        rows=data["templates"]
        if not isinstance(rows,dict) or len(rows)>50:raise ValueError("Tối đa 50 mẫu lệnh.")
        result={};seen=set()
        for name,command in rows.items():
            name,command=checked_command_template(name,command)
            if name.casefold() in seen:raise ValueError("Tên mẫu bị trùng.")
            seen.add(name.casefold());result[name]=command
        return result
    except (TypeError,KeyError,json.JSONDecodeError,UnicodeError) as error:
        raise ValueError("Thư viện mẫu lệnh bị lỗi; không ghi đè.") from error

def _write_command_templates(path,templates):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".commands-",suffix=".tmp",delete=False) as handle:
            temp=Path(handle.name)
            json.dump({"version":1,"templates":templates},handle,ensure_ascii=False,indent=2)
            handle.flush();os.fsync(handle.fileno())
        os.replace(temp,path)
    finally:
        if temp:temp.unlink(missing_ok=True)

def save_command_template(path,name,command):
    name,command=checked_command_template(name,command)
    templates=load_command_templates(path)
    if any(n.casefold()==name.casefold() for n in templates):raise ValueError("Tên mẫu đã tồn tại; chọn tên mới.")
    if len(templates)>=50:raise ValueError("Tối đa 50 mẫu lệnh.")
    templates[name]=command
    _write_command_templates(path,templates)
    return templates

def remove_command_template(path,name):
    templates=load_command_templates(path)
    if name not in templates:raise ValueError("Không tìm thấy mẫu đã lưu.")
    del templates[name];_write_command_templates(path,templates)
    return templates

STAMP=r"(\d{2}):(\d{2}):(\d{2}),(\d{3})"
TIMING=re.compile(rf"^{STAMP}\s+-->\s+{STAMP}$")
def _seconds(parts):
    h,m,s,ms=map(int,parts)
    if m>59 or s>59:raise ValueError("Mốc phụ đề không hợp lệ.")
    return ((h*60+m)*60+s)+ms/1000

def read_subtitles(path, *, include_intervals=False):
    path=Path(path).expanduser().resolve(strict=True)
    if path.suffix.lower()!=".srt" or not path.is_file() or path.stat().st_size>1_000_000:
        raise ValueError("Chỉ nhận SRT UTF-8, tối đa 1 MB.")
    raw=path.read_text(encoding="utf-8-sig")
    blocks=re.split(r"\n[ \t]*\n",raw.strip())
    if not raw.strip() or len(blocks)>10000:raise ValueError("Phụ đề trống hoặc quá nhiều dòng.")
    normalized=[];intervals=[];last_start=-1;max_end=0
    for index,block in enumerate(blocks,1):
        lines=block.splitlines()
        if len(lines)<3 or not lines[0].strip().isdigit():raise ValueError(f"SRT mục {index}: thiếu số thứ tự hoặc nội dung.")
        match=TIMING.fullmatch(lines[1].strip())
        if not match:raise ValueError(f"SRT mục {index}: mốc thời gian sai.")
        start,end=_seconds(match.groups()[:4]),_seconds(match.groups()[4:])
        if start<last_start or end<=start:raise ValueError(f"SRT mục {index}: thời gian không hợp lệ.")
        text="\n".join(lines[2:]).strip()
        if not text or len(text)>500 or any(ord(c)<32 and c not in "\n\t" for c in text):
            raise ValueError(f"SRT mục {index}: nội dung trống hoặc quá dài.")
        normalized.append(f"{index}\n{lines[1].strip()}\n"+text)
        if include_intervals:intervals.append((start,end))
        last_start=start;max_end=max(max_end,end)
    result=("\n\n".join(normalized)+"\n",max_end)
    return (*result,tuple(intervals)) if include_intervals else result


def compact_caption_style(width,height):
    """Libass font size is on its default 288-line SRT canvas, not pixels."""
    if width<height:
        return "FontName=Arial,FontSize=11,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=1,Shadow=0,Alignment=2,MarginV=34,MarginL=12,MarginR=12,WrapStyle=0",26
    if width==height:
        return "FontName=Arial,FontSize=14,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=1.2,Shadow=0,Alignment=2,MarginV=28,MarginL=16,MarginR=16,WrapStyle=0",30
    return "FontName=Arial,FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=1.3,Shadow=0,Alignment=2,MarginV=22,MarginL=24,MarginR=24,WrapStyle=0",40


def compact_caption_text(normalized,columns):
    """Format display-only SRT. Reflow plain captions to at most 2 lines.

    For a cue too long to fit, apportion its existing time range by number of
    visible characters. This is not word-level alignment. Keep authored SRT
    untouched; do not strip unknown tags or split markup. Pure effect captions
    remain visible for accessibility. Keep speaker prefixes.
    """
    import textwrap
    from speech_clock import TAGS,NATIVE_SECONDS,EFFECT_SECONDS,PAUSE
    def stamp(ms):
        secs,ms=divmod(ms,1000);mins,secs=divmod(secs,60);hours,mins=divmod(mins,60)
        return f"{hours:02}:{mins:02}:{secs:02},{ms:03}"
    chunks=[]
    for block in re.split(r"\n[ \t]*\n",normalized.strip()):
        lines=block.splitlines()
        if len(lines)<3:raise ValueError("SRT hiển thị không hợp lệ.")
        m=TIMING.fullmatch(lines[1].strip())
        if not m:raise ValueError("SRT hiển thị thiếu mốc thời gian.")
        start=round(_seconds(m.groups()[:4])*1000);end=round(_seconds(m.groups()[4:])*1000)
        raw="\n".join(lines[2:])
        # Recognized speech/effect instructions are not dialog text. If removing
        # them would leave only a name (or nothing), retain the original cue.
        def clean_tag(match):
            tag=match.group(0)
            if tag.startswith("<|"):return " "
            key=tag[1:-1].strip().casefold()
            return " " if key in NATIVE_SECONDS or key in EFFECT_SECONDS or PAUSE.fullmatch(key) else tag
        clean=" ".join(TAGS.sub(clean_tag,raw).split())
        if not clean or clean.endswith(":"):clean=" ".join(raw.split())
        # Leave styling in place: do not split HTML/ASS tags across cue boundaries.
        if re.search(r"<[^>]+>|\{[^}]+\}",clean):
            chunks.append((start,end,raw));continue
        wrapped=textwrap.wrap(clean,width=columns,break_long_words=True,break_on_hyphens=False)
        pages=["\n".join(wrapped[i:i+2]) for i in range(0,len(wrapped),2)]
        if not pages:pages=[raw]
        if len(pages)==1 or end-start<len(pages):
            chunks.append((start,end,pages[0] if len(pages)==1 else raw));continue
        weights=[max(1,len(page.replace("\n"," "))) for page in pages];total=sum(weights);used=0;last=start
        for i,(page,weight) in enumerate(zip(pages,weights)):
            used+=weight
            stop=end if i==len(pages)-1 else min(end-(len(pages)-1-i),max(last+1,start+round((end-start)*used/total)))
            chunks.append((last,stop,page));last=stop
    chunks.sort(key=lambda t:t[0])
    return "\n\n".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{line}" for i,(a,b,line) in enumerate(chunks,1))+"\n"
