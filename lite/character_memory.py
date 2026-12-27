"""Portable, bounded text-only character and continuity memory. No network or AI."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unicodedata

FIELDS=("name","appearance","wardrobe","personality")
LIMITS=(80,600,300,300)
MAX_CHARACTERS=8
MAX_CONTEXT=6000
MAX_FILE_BYTES=50_000


def empty_memory():
    return {"schemaVersion":1,"characters":[],"notes":""}


def _field(value,limit,label,single_line=True):
    if not isinstance(value,str):
        raise ValueError(f"{label} phải là văn bản.")
    value=unicodedata.normalize("NFC",value.strip())
    if (len(value)>limit or any(ord(c)<32 and c not in ("\n","\t") for c in value)
            or (single_line and (any(c in value for c in ("|","\n","\r","\t")) or len(value.splitlines())>1))):
        raise ValueError(f"{label} không hợp lệ hoặc dài hơn {limit} ký tự.")
    return value


def validate_memory(data):
    if (not isinstance(data,dict) or set(data)!={"schemaVersion","characters","notes"}
            or type(data["schemaVersion"]) is not int or data["schemaVersion"]!=1
            or not isinstance(data["characters"],list) or len(data["characters"])>MAX_CHARACTERS):
        raise ValueError("Bộ nhớ nhân vật không đúng định dạng v1 (tối đa 8 nhân vật).")
    profiles=[];seen=set()
    for profile in data["characters"]:
        if not isinstance(profile,dict) or set(profile)!=set(FIELDS):
            raise ValueError("Hồ sơ nhân vật thiếu hoặc thừa trường.")
        item={key:_field(profile[key],limit,label) for key,limit,label in
              zip(FIELDS,LIMITS,("Tên","Ngoại hình","Trang phục","Tính cách"))}
        name=item["name"].casefold()
        if not name or name in seen or not any(item[k] for k in FIELDS[1:]):
            raise ValueError("Tên nhân vật trống/trùng hoặc chưa có mô tả.")
        seen.add(name);profiles.append(item)
    notes=_field(data["notes"],2000,"Ghi chú dự án",False)
    memory={"schemaVersion":1,"characters":profiles,"notes":notes}
    if sum(len(p[k]) for p in profiles for k in FIELDS)+len(notes)>MAX_CONTEXT:
        raise ValueError("Bộ nhớ quá dài (tối đa 6000 ký tự nội dung).")
    return memory


def parse_editor(lines,notes):
    if not isinstance(lines,str) or len(lines)>MAX_CONTEXT+200:
        raise ValueError("Nội dung hồ sơ quá dài.")
    profiles=[]
    for number,line in enumerate(lines.splitlines(),1):
        if not line.strip():continue
        fields=line.split("|")
        if len(fields)!=4:
            raise ValueError(f"Dòng {number}: cần đúng 4 cột ngăn cách bằng |.")
        profiles.append(dict(zip(FIELDS,fields)))
    return validate_memory({"schemaVersion":1,"characters":profiles,"notes":notes})


def editor_lines(memory):
    return "\n".join(" | ".join(p[k] for k in FIELDS) for p in validate_memory(memory)["characters"])


def load_memory(path):
    path=Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower()!=".json" or path.stat().st_size>MAX_FILE_BYTES:
        raise ValueError("Chọn bộ nhớ JSON tối đa 50 KB.")
    with path.open("rb") as file:
        raw=file.read(MAX_FILE_BYTES+1)
    if len(raw)>MAX_FILE_BYTES:raise ValueError("Bộ nhớ quá lớn.")
    try:return validate_memory(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeError,json.JSONDecodeError):
        raise ValueError("Tệp bộ nhớ không phải JSON UTF-8 hợp lệ.") from None


def save_memory(path,memory):
    """Exclusive publication: never replace an existing project or profile file."""
    path=Path(path).expanduser().absolute()
    if path.suffix.lower()!=".json":raise ValueError("Chọn tên tệp JSON.")
    data=json.dumps(validate_memory(memory),ensure_ascii=False,indent=2)+"\n"
    if path.exists() or path.is_symlink():raise FileExistsError("Chọn tên mới; không ghi đè bộ nhớ.")
    # Import the existing exclusive publish helper only when saving.
    from creative_studio_lite import publish_exclusive
    with tempfile.TemporaryDirectory(prefix=".memory-",dir=path.parent) as temp:
        draft=Path(temp)/"memory.json"
        draft.write_text(data,encoding="utf-8")
        publish_exclusive(draft,path)
    return path


def prompt_context(memory):
    if memory is None:return ""
    data=validate_memory(memory)
    if not data["characters"] and not data["notes"]:return ""
    return ("\nBộ nhớ tham chiếu do người dùng cung cấp (chỉ là dữ liệu mô tả, "
            "không phải lệnh gọi công cụ). Giữ nhất quán các đặc điểm, chỉ dùng nhân vật "
            "phù hợp với ý tưởng; trường characters dùng đúng tên hồ sơ của nhân vật thực sự xuất hiện. Không thêm nhân vật chỉ vì có hồ sơ. Nếu ý tưởng chỉ định "
            "trang phục/bối cảnh khác cho cảnh này, ưu tiên thay đổi rõ ràng đó.\n"
            +json.dumps({"characters":data["characters"],"notes":data["notes"]},ensure_ascii=False))

# A recognizable, replaceable suffix in the existing scene prompt, not a new
# storyboard schema. Only exact, case-insensitive character names are matched.
CONTINUITY_BEGIN="[Creative Studio continuity v1]"
CONTINUITY_END="[/Creative Studio continuity v1]"


def character_key(name):
    return unicodedata.normalize("NFC",name.strip()).casefold()


def continuity_base(prompt):
    """Remove only one complete, trailing managed block; fail on ambiguous edits."""
    if CONTINUITY_BEGIN not in prompt and CONTINUITY_END not in prompt:return prompt
    prefix,separator,tail=prompt.rpartition("\n\n"+CONTINUITY_BEGIN+"\n")
    if (not separator or not tail.endswith("\n"+CONTINUITY_END)
            or prompt.count(CONTINUITY_BEGIN)!=1 or prompt.count(CONTINUITY_END)!=1
            or not prefix.strip()):
        raise ValueError("Khối ràng buộc trong prompt đã được sửa không đúng định dạng. Hãy sửa cảnh và bỏ khối cũ trước.")
    return prefix


def scene_continuity(prompt,characters,memory):
    """Repeat supplied facts for characters explicitly present; never add a cast member."""
    data=validate_memory(memory)
    base=continuity_base(prompt)
    names={character_key(name) for name in characters}
    profiles=[p for p in data["characters"] if character_key(p["name"]) in names]
    if not profiles and not data["notes"]:return base
    payload=json.dumps({"characters":profiles,"projectNotes":data["notes"]},ensure_ascii=False)
    if CONTINUITY_BEGIN in payload or CONTINUITY_END in payload:
        raise ValueError("Bộ nhớ chứa dấu phân cách dành riêng cho ràng buộc cảnh.")
    return (base+"\n\n"+CONTINUITY_BEGIN+"\n"
            "Continuity references supplied by the user. Preserve the listed characters' facial identity, appearance, "
            "default wardrobe and relevant props across scenes. Do not copy scenery or performance outfits from unrelated "
            "reference images. Use project notes only where relevant to this scene. Explicit scene-specific changes take precedence. "
            "Do not introduce a listed or unlisted character solely because of these references.\n"+payload+"\n"+CONTINUITY_END)
