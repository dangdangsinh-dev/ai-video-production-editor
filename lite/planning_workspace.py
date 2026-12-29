"""Portable, versioned planning drafts. No credentials, media, or network activity."""
from __future__ import annotations

import json
import os
import re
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

# Local recovery snapshots are deliberately separate from portable .cplan files.
RESUME_KIND="creative-studio-resume"
RESUME_SUFFIX=".cresume.json"
RESUME_MAX_BYTES=MAX_BYTES+20000


def checked_resume_hint(value):
    """Validate path syntax as inert text, without touching or resolving its target."""
    if value is None:return None
    if not isinstance(value,str) or not value or len(value)>4096 or any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in value):
        raise ValueError("Gợi ý thư mục không hợp lệ.")
    portable=value.replace(chr(92),"/")
    if portable.startswith("//") or "://" in portable or ":" in portable[2:] or ".." in portable.split("/"):
        raise ValueError("Điểm tiếp tục chỉ nhận thư mục cục bộ, không nhận URL/UNC hoặc đường dẫn vượt cấp.")
    if os.name=="nt":
        if not re.match(r"^[A-Za-z]:/",portable):raise ValueError("Cần đường dẫn thư mục tuyệt đối.")
    elif not value.startswith("/") or ":" in value or chr(92) in value:
        raise ValueError("Cần đường dẫn thư mục tuyệt đối trên máy này.")
    return value


def validate_resume(value,skills=None):
    if (not isinstance(value,dict) or set(value)!={"schemaVersion","kind","workspace","folderHint"}
            or type(value["schemaVersion"]) is not int or value["schemaVersion"]!=1 or value["kind"]!=RESUME_KIND):
        raise ValueError("Điểm tiếp tục không đúng định dạng.")
    return {"schemaVersion":1,"kind":RESUME_KIND,"workspace":validate_workspace(value["workspace"],skills),
            "folderHint":checked_resume_hint(value["folderHint"])}


def make_resume(workspace,folder=None,skills=None):
    """Store no credentials/source media; only an expressly selected local folder hint."""
    state=validate_workspace(workspace,skills)
    hint=None
    if folder is not None:
        from creative_studio_lite import project_path
        raw=checked_resume_hint(str(Path(folder).expanduser().absolute()))
        path=project_path(raw)
        if not path.is_dir():raise ValueError("Chọn thư mục clip có sẵn.")
        hint=checked_resume_hint(str(path))
    return validate_resume({"schemaVersion":1,"kind":RESUME_KIND,"workspace":state,"folderHint":hint},skills)


def load_resume(path,skills=None):
    """Read the selected snapshot; never inspect any referenced folder on load."""
    path=Path(path).expanduser()
    if not path.name.lower().endswith(RESUME_SUFFIX) or path.is_symlink() or not path.is_file() or path.stat().st_size>RESUME_MAX_BYTES:
        raise ValueError("Chọn tệp .cresume.json hợp lệ.")
    with path.open("rb") as file:raw=file.read(RESUME_MAX_BYTES+1)
    if len(raw)>RESUME_MAX_BYTES:raise ValueError("Điểm tiếp tục quá lớn.")
    try:value=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique_pairs)
    except (UnicodeError,json.JSONDecodeError,RecursionError):raise ValueError("Điểm tiếp tục không phải JSON UTF-8 hợp lệ.") from None
    return validate_resume(value,skills)


def confirmed_resume_folder(value):
    """Call only after explicit user consent to inspect the saved folder."""
    hint=checked_resume_hint(value)
    if hint is None:return None
    from creative_studio_lite import project_path
    folder=project_path(hint)
    if not folder.is_dir():raise ValueError("Thư mục clip đã chuyển hoặc không tồn tại.")
    return folder


def save_resume(path,workspace,folder=None,skills=None):
    path=Path(path).expanduser().absolute()
    if not path.name.lower().endswith(RESUME_SUFFIX):raise ValueError("Tên tệp cần kết thúc bằng .cresume.json.")
    data=(json.dumps(make_resume(workspace,folder,skills),ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
    if len(data)>RESUME_MAX_BYTES:raise ValueError("Điểm tiếp tục quá lớn.")
    if path.exists() or path.is_symlink():raise FileExistsError("Chọn tệp mới; không ghi đè điểm tiếp tục.")
    from creative_studio_lite import publish_exclusive
    with tempfile.TemporaryDirectory(prefix=".cresume-",dir=path.parent) as temp:
        draft=Path(temp)/"draft.json";draft.write_bytes(data);publish_exclusive(draft,path)
    return path

def autosave_folder():
    """Private local app data, separate from user-selected portable files."""
    from creative_studio_lite import voice_library_path
    return voice_library_path().parent/"planning-recovery"


class AutoResume:
    """One independently named, atomically replaced checkpoint per editing session."""
    def __init__(self,folder=None):
        import uuid
        from datetime import datetime
        self.folder=Path(folder) if folder is not None else autosave_folder()
        self.path=self.folder/("Tu-luu-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex+RESUME_SUFFIX)
        self._data=None

    def write(self,workspace,folder_hint=None,skills=None):
        # The hint is already user-selected; keep it inert even if the drive is gone.
        hint=checked_resume_hint(str(folder_hint)) if folder_hint is not None else None
        value=validate_resume({"schemaVersion":1,"kind":RESUME_KIND,"workspace":workspace,"folderHint":hint},skills)
        data=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
        if len(data)>RESUME_MAX_BYTES:raise ValueError("Điểm tự lưu quá lớn.")
        if data==self._data:return False
        self.folder.mkdir(parents=True,exist_ok=True)
        if self.folder.is_symlink() or self.path.is_symlink():raise ValueError("Không tự lưu qua liên kết.")
        if self.path.exists():
            if self._data is None or self.path.stat().st_size!=len(self._data) or self.path.read_bytes()!=self._data:
                raise ValueError("Tệp tự lưu đã thay đổi bên ngoài; giữ nguyên.")
        elif self._data is not None:raise ValueError("Tệp tự lưu đã bị chuyển/xóa.")
        with tempfile.TemporaryDirectory(prefix=".autosave-",dir=self.folder) as temp:
            draft=Path(temp)/"draft.json"
            with draft.open("wb") as file:
                file.write(data);file.flush();os.fsync(file.fileno())
            os.replace(draft,self.path)
        self._data=data
        return True
