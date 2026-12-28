"""Approved-export preferences; never store media paths, dialogue, or unapproved runs."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
import tempfile
import uuid

MAX_RECORDS=200
MAX_BYTES=4096
ID=re.compile(r"[0-9a-f]{32}")
MODES=("silent","original","replacement","scene-dialogue")
RATIOS=("9:16","16:9","1:1")
FADES=(0,200,300,500)


def memory_folder():
    from creative_studio_lite import voice_library_path
    return voice_library_path().parent/"production-memory"


def audio_context(mute, audio, dialogue, music):
    return {"audioMode":"scene-dialogue" if dialogue else "replacement" if audio else "silent" if mute else "original",
            "hasMusic":bool(music)}


def checked_settings(value):
    keys={"ratio","transitionMs","audioMode","hasMusic","ambientVolume","voiceVolume","musicVolume"}
    if (not isinstance(value,dict) or set(value)!=keys or value["ratio"] not in RATIOS
            or type(value["transitionMs"]) is not int or value["transitionMs"] not in FADES
            or value["audioMode"] not in MODES or type(value["hasMusic"]) is not bool):
        raise ValueError("Thiết lập ghi nhớ không hợp lệ.")
    uses_voice=value["audioMode"] in ("replacement","scene-dialogue")
    for key,active in (("ambientVolume",uses_voice),("voiceVolume",uses_voice),("musicVolume",value["hasMusic"])):
        x=value[key]
        if active:
            if type(x) is not int or not 0<=x<=100:raise ValueError("Âm lượng ghi nhớ không hợp lệ.")
        elif x is not None:raise ValueError("Không ghi mức âm lượng của nguồn chưa dùng.")
    return dict(value)


def snapshot(ratio,transition_ms,mute,audio,dialogue,music,ambient,voice,music_volume):
    context=audio_context(mute,audio,dialogue,music)
    uses_voice=context["audioMode"] in ("replacement","scene-dialogue")
    return checked_settings({"ratio":ratio,"transitionMs":transition_ms,**context,
        "ambientVolume":ambient if uses_voice else None,"voiceVolume":voice if uses_voice else None,
        "musicVolume":music_volume if context["hasMusic"] else None})


def export_snapshot(settings):
    return {"id":uuid.uuid4().hex,"settings":checked_settings(settings)}


@dataclass(frozen=True)
class MovieReceipt:
    """Session-only link between a completed movie and its actual render settings."""
    movie: Path
    signature: tuple
    export: dict


def _movie_signature(movie):
    if movie.is_symlink() or movie.suffix.lower()!=".mp4" or not movie.is_file():
        raise ValueError("Không còn tệp MP4 hợp lệ để đánh giá.")
    info=movie.stat()
    if not info.st_size:raise ValueError("Tệp phim trống.")
    return info.st_size,info.st_mtime_ns,info.st_ino,info.st_dev


def make_movie_receipt(movie,settings):
    path=Path(movie).expanduser().absolute()
    signature=_movie_signature(path)
    return MovieReceipt(path.resolve(strict=True),signature,export_snapshot(settings))


def verify_movie_receipt(receipt):
    if not isinstance(receipt,MovieReceipt) or _movie_signature(receipt.movie)!=receipt.signature:
        raise ValueError("Phim đã thay đổi sau khi xuất. Không dùng đánh giá cho bản khác.")
    return receipt.movie


def approve_movie_receipt(folder,receipt,name):
    verify_movie_receipt(receipt)
    return approve_export(folder,receipt.export,name)


def checked_record(value):
    if (not isinstance(value,dict) or set(value)!={"schemaVersion","id","name","settings"}
        or type(value["schemaVersion"]) is not int or value["schemaVersion"]!=1
        or not isinstance(value["id"],str) or not ID.fullmatch(value["id"])):
        raise ValueError("Mẫu kinh nghiệm không hợp lệ.")
    name=value["name"]
    if not isinstance(name,str) or not name.strip() or len(name.strip())>60 or any(ord(c)<32 for c in name):
        raise ValueError("Tên kinh nghiệm cần 1–60 ký tự, không xuống dòng.")
    return {"schemaVersion":1,"id":value["id"],"name":name.strip(),"settings":checked_settings(value["settings"])}


def record_paths(folder):
    folder=Path(folder)
    if not folder.exists():return []
    if not folder.is_dir():raise ValueError("Thư mục kinh nghiệm không hợp lệ.")
    paths=[]
    for p in folder.iterdir():
        if p.suffix==".json" and ID.fullmatch(p.stem):
            paths.append(p)
            if len(paths)>MAX_RECORDS:raise ValueError("Bộ nhớ vượt giới hạn 200 đánh giá; giữ nguyên dữ liệu.")
    return sorted(paths)


def load_record(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:raise ValueError("Tệp kinh nghiệm không hợp lệ.")
    with path.open("rb") as file:raw=file.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Tệp kinh nghiệm quá lớn.")
    try:value=checked_record(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeError,json.JSONDecodeError):raise ValueError("Tệp kinh nghiệm bị lỗi.") from None
    if value["id"]!=path.stem:raise ValueError("Mã đánh giá không khớp tên tệp.")
    return value


def list_records(folder):
    result={};invalid=0
    for p in record_paths(folder):
        try:result[p.stem]=load_record(p)
        except (ValueError,OSError):invalid+=1
    return result,invalid


def approve_export(folder,last_export,name):
    """One explicit positive vote per successful export ID; never overwrite."""
    from creative_studio_lite import publish_exclusive
    if not isinstance(last_export,dict) or set(last_export)!={"id","settings"}:
        raise ValueError("Chưa có phim xuất thành công để ghi nhớ.")
    value=checked_record({"schemaVersion":1,"id":last_export["id"],"name":name,"settings":last_export["settings"]})
    folder=Path(folder);dest=folder/(value["id"]+".json")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Phim này đã được ghi nhớ.")
    if len(record_paths(folder))>=MAX_RECORDS:raise ValueError("Đã đủ 200 đánh giá. Bỏ bớt đánh giá cũ trước.")
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".memory-",dir=folder) as temp:
        draft=Path(temp)/"record.json";draft.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        publish_exclusive(draft,dest)
    return value


def revoke_record(folder,record):
    record=checked_record(record);path=Path(folder)/(record["id"]+".json")
    if load_record(path)!=record:raise ValueError("Đánh giá đã thay đổi. Hãy mở lại bộ nhớ.")
    path.unlink()


def recommendation(records,context):
    """Require at least two matching approvals and a strict majority in the same audio context."""
    if (not isinstance(context,dict) or set(context)!={"audioMode","hasMusic"}
        or context["audioMode"] not in MODES or type(context["hasMusic"]) is not bool):
        raise ValueError("Ngữ cảnh âm thanh không hợp lệ.")
    groups=Counter();seen=set()
    for raw in records:
        record=checked_record(raw)
        if record["id"] in seen:continue
        seen.add(record["id"]);s=record["settings"]
        if any(s[k]!=v for k,v in context.items()):continue
        groups[tuple(s[k] for k in ("ratio","transitionMs","ambientVolume","voiceVolume","musicVolume"))]+=1
    total=sum(groups.values())
    if not total:return None
    winner,count=groups.most_common(1)[0]
    if count<2 or 2*count<=total:return None
    return checked_settings(dict(zip(("ratio","transitionMs","ambientVolume","voiceVolume","musicVolume"),winner),**context)),count,total


def applicable_settings(settings,clip_count):
    """Only update safe scalar controls. Never switch sources or overwrite a project."""
    s=checked_settings(settings)
    result={k:s[k] for k in ("ratio","transitionMs","ambientVolume","voiceVolume","musicVolume") if s[k] is not None}
    skipped=clip_count==1 and bool(s["transitionMs"])
    if skipped:result.pop("transitionMs")
    return result,skipped


def settings_text(settings):
    s=checked_settings(settings)
    mode={"silent":"Tắt gốc","original":"Giữ gốc","replacement":"Âm thanh mới","scene-dialogue":"Lồng tiếng theo cảnh"}[s["audioMode"]]
    lines=[f"{s['ratio']} · "+("Không mờ chồng" if not s["transitionMs"] else f"Mờ chồng {s['transitionMs']}ms"),
        mode+(" · Có nhạc nền" if s["hasMusic"] else " · Không chọn nhạc nền")]
    for key,legend in (("ambientVolume","Nền gốc"),("voiceVolume","Lời thoại"),("musicVolume","Nhạc nền")):
        if s[key] is not None:lines.append(f"{legend}: {s[key]}%")
    return " · ".join(lines)


def recommend_for_plan(records,ratio,count,context):
    """Match the requested film rather than silently choosing a different aspect ratio."""
    if ratio not in RATIOS or type(count) is not int or not 1<=count<=30:
        raise ValueError("Số cảnh hoặc tỷ lệ không hợp lệ.")
    eligible=[]
    for raw in records:
        record=checked_record(raw);s=record["settings"]
        if s["ratio"]==ratio and (count>1 or s["transitionMs"]==0):eligible.append(record)
    return recommendation(eligible,context)


def movie_experience_controls(settings,ratio,count,context):
    """Return only applicable scalar render options, never media or aspect ratio."""
    s=checked_settings(settings)
    experience_context(s,count,ratio)
    if (not isinstance(context,dict) or set(context)!={"audioMode","hasMusic"} or
            context["audioMode"] not in MODES or type(context["hasMusic"]) is not bool):
        raise ValueError("Ngữ cảnh âm thanh không hợp lệ.")
    if any(s[k]!=v for k,v in context.items()):
        raise ValueError("Kinh nghiệm khác kiểu âm thanh hoặc chọn nhạc nền hiện tại.")
    result={"transition_ms":s["transitionMs"]}
    for source,dest in (("ambientVolume","ambient_volume"),("voiceVolume","voice_volume"),("musicVolume","music_volume")):
        if s[source] is not None:result[dest]=s[source]
    return result


def choose_movie_experience(approved,records,ratio,count,context):
    """Prioritize explicitly approved compatible settings; otherwise offer a local majority."""
    if approved is not None:
        s=checked_settings(approved)
        try:controls=movie_experience_controls(s,ratio,count,context)
        except ValueError:pass
        else:return {"settings":s,"controls":controls,"source":"approved","support":None}
    result=recommend_for_plan(records,ratio,count,context)
    if result is None:return None
    s,votes,total=result
    return {"settings":s,"controls":movie_experience_controls(s,ratio,count,context),
            "source":"library","support":(votes,total)}



def resolve_movie_command(command,count,ratio,approved,records,**current):
    """Opt-in, compatible local experience as defaults; explicit settings override it."""
    from assembly_workflow import command_parts,parse_movie_settings_command
    if not isinstance(command,str) or not command.strip() or len(command)>500:
        raise ValueError("Nhập câu lệnh tối đa 500 ký tự.")
    parts=list(command_parts(command))
    marker="dung kinh nghiem"
    if marker not in parts:
        return parse_movie_settings_command(command,count,ratio,**current),None
    if parts[0]!=marker or parts.count(marker)!=1:
        raise ValueError("Đặt ‘Dùng kinh nghiệm’ một lần ở đầu lệnh.")
    context=audio_context(not current.get("keep_original",False),current.get("audio",False),
                          current.get("dialogue",False),current.get("music",False))
    choice=choose_movie_experience(approved,records,ratio,count,context)
    if choice is None:
        raise ValueError("Chưa có kinh nghiệm đã duyệt phù hợp tỷ lệ, số cảnh và nguồn âm thanh.")
    base={**current,**choice["controls"]}
    controls=parse_movie_settings_command("; ".join(["Dựng tất cả cảnh",*parts[1:]]),count,ratio,**base)
    if controls["keep_original"]!=current.get("keep_original",False):
        raise ValueError("Kinh nghiệm chỉ dùng cùng kiểu âm thanh. Bỏ ‘Dùng kinh nghiệm’ nếu muốn đổi kiểu.")
    return controls,choice


def experience_context(settings,count,ratio):
    """Post-production guidance only: never alter the storyboard schema or select media."""
    if settings is None:return ""
    s=checked_settings(settings)
    if type(count) is not int or not 1<=count<=30 or s["ratio"]!=ratio or (count==1 and s["transitionMs"]):
        raise ValueError("Kinh nghiệm không phù hợp số cảnh/tỷ lệ hiện tại. Hãy chọn lại.")
    text=("Kinh nghiệm hậu kỳ người dùng đã duyệt (chỉ tham khảo; không đổi số cảnh, tỷ lệ, "
          "không chọn tệp âm thanh hoặc thay đổi cấu trúc JSON): "+settings_text(s)+".")
    if s["transitionMs"]:
        text+=f" Dành khoảng hình chuyển tiếp phù hợp ở đầu/cuối cảnh để mờ chồng {s['transitionMs']}ms; không tự chèn hiệu ứng hoặc cắt chính xác theo video cũ."
    if s["audioMode"] in ("replacement","scene-dialogue"):
        text+=" Dự kiến lồng tiếng hậu kỳ, chừa khoảng diễn xuất tự nhiên; không tự viết lời thoại, không tạo tiếng nói trong clip."
    return "\n"+text
