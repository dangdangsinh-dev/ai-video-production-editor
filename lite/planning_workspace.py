"""Portable, versioned planning drafts. No credentials, media, or network activity."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from production_planner import RATIOS, load_skills, validate_saved_plan
from character_memory import validate_memory
from reference_video import validate_profile
from style_profiles import validate_style
from style_library import normalize_references
from production_memory import checked_settings, experience_context
from scene_progress import validate_progress

KIND="creative-studio-planning"
SUFFIX=".cplan.json"
MAX_BYTES=5_000_000
SOURCES=("Clip có sẵn (Flow/Muse)","ComfyUI cục bộ")
KEYS={"schemaVersion","kind","idea","skillId","count","ratio","source","memory","reference",
      "style","styleReferences","styleSkill","experience","plan"}


def validate_workspace(value,skills=None):
    if (not isinstance(value,dict) or type(value.get("schemaVersion")) is not int
            or value["schemaVersion"] not in (1,2,3) or value.get("kind")!=KIND
            or set(value)!=(KEYS if value["schemaVersion"]==1 else KEYS|{"sceneProgress"})):
        raise ValueError("Hồ sơ phim không đúng định dạng v1/v2/v3.")
    skills=load_skills() if skills is None else skills
    ids=tuple(s["id"] for s in skills)
    idea=value["idea"]
    if (not isinstance(idea,str) or len(idea)>50000
            or any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in idea)):
        raise ValueError("Ý tưởng tối đa 50.000 ký tự hợp lệ.")
    if (type(value["count"]) is not int or not 1<=value["count"]<=30
            or value["ratio"] not in RATIOS or value["source"] not in SOURCES
            or (value["skillId"] is not None and value["skillId"] not in ids)
            or (value["styleSkill"] is not None and value["styleSkill"] not in ids)):
        raise ValueError("Skill, số cảnh, tỷ lệ hoặc nguồn video không hợp lệ.")
    if value["style"] is None and (value["styleReferences"] is not None or value["styleSkill"] is not None):
        raise ValueError("Hồ sơ không có phong cách nhưng chứa dữ liệu phong cách.")
    plan=value["plan"]
    result={**value,"memory":validate_memory(value["memory"]),
            "reference":None if value["reference"] is None else validate_profile(value["reference"]),
            "style":None if value["style"] is None else validate_style(value["style"]),
            "styleReferences":None if value["styleReferences"] is None else normalize_references(value["styleReferences"]),
            "experience":None if value["experience"] is None else checked_settings(value["experience"]),
            "plan":None if plan is None else validate_saved_plan(plan,skills)[0]}
    if value["schemaVersion"] in (2,3):
        progress=validate_progress(value["sceneProgress"],result["plan"])
        has_approvals=bool(progress and progress.get("approved"))
        if has_approvals!=(value["schemaVersion"]==3):
            raise ValueError("Phiên bản hồ sơ không khớp dữ liệu duyệt clip.")
        result["sceneProgress"]=progress
    # Reject isolated Unicode surrogates before passing any restored text to Tk.
    try:json.dumps(result,ensure_ascii=False,allow_nan=False).encode("utf-8")
    except (UnicodeError,ValueError):raise ValueError("Hồ sơ chứa dữ liệu Unicode hoặc số không hợp lệ.") from None
    return result


def plan_settings_mismatch(plan,count,ratio,skill_id):
    return plan is not None and (len(plan["shots"])!=count or plan["ratio"]!=ratio
                                 or skill_id not in (None,plan["skillId"]))


def workspace_warnings(value):
    warnings=[]
    if plan_settings_mismatch(value["plan"],value["count"],value["ratio"],value["skillId"]):
        warnings.append("Danh sách cảnh đã lưu khác thiết lập hiện tại; cần rà soát trước khi dùng.")
    if value["experience"] is not None:
        try:experience_context(value["experience"],value["count"],value["ratio"])
        except ValueError:warnings.append("Kinh nghiệm hậu kỳ cần duyệt lại.")
    return warnings


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Hồ sơ có khóa JSON trùng.")
        result[key]=value
    return result


def load_workspace(path,skills=None):
    path=Path(path).expanduser()
    if not path.name.lower().endswith(SUFFIX) or path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:
        raise ValueError("Chọn hồ sơ .cplan.json tối đa 5 MB.")
    with path.open("rb") as f:raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Hồ sơ quá lớn.")
    try:value=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique_pairs)
    except (UnicodeError,json.JSONDecodeError,RecursionError):raise ValueError("Hồ sơ không phải JSON UTF-8 hợp lệ.") from None
    return validate_workspace(value,skills)


def save_workspace(path,value,skills=None):
    path=Path(path).expanduser().absolute()
    if not path.name.lower().endswith(SUFFIX):raise ValueError("Tên hồ sơ phải kết thúc bằng .cplan.json.")
    data=(json.dumps(validate_workspace(value,skills),ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
    if len(data)>MAX_BYTES:raise ValueError("Hồ sơ quá lớn.")
    if path.exists() or path.is_symlink():raise FileExistsError("Chọn tên hồ sơ mới; không ghi đè.")
    from creative_studio_lite import publish_exclusive
    with tempfile.TemporaryDirectory(prefix=".cplan-",dir=path.parent) as temp:
        draft=Path(temp)/"draft.json";draft.write_bytes(data)
        publish_exclusive(draft,path)
    return path
