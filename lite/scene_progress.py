"""Portable redo flags and explicit approvals tied to storyboard and clip bytes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import tempfile
from dataclasses import dataclass
from pathlib import Path
from production_planner import scene_file_status,validate_saved_plan,scan_scene_clips,apply_continuity


def plan_digest(plan):
    return hashlib.sha256(json.dumps(plan,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()


def new_progress(plan):
    return None if plan is None else {"planSha256":plan_digest(plan),"redo":[]}


def validate_progress(value,plan):
    if plan is None:
        if value is not None:raise ValueError("Không có danh sách cảnh để lưu tiến độ.")
        return None
    if (not isinstance(value,dict) or set(value) not in ({"planSha256","redo"},{"planSha256","redo","approved"})
            or value["planSha256"]!=plan_digest(plan) or not isinstance(value["redo"],list)
            or any(type(i) is not int or not 1<=i<=len(plan["shots"]) for i in value["redo"])
            or len(value["redo"])!=len(set(value["redo"]))):
        raise ValueError("Tiến độ không khớp danh sách cảnh.")
    result={"planSha256":value["planSha256"],"redo":sorted(value["redo"])}
    if "approved" in value:
        rows=value["approved"];seen=set()
        if not isinstance(rows,list) or not rows or len(rows)>len(plan["shots"]):
            raise ValueError("Danh sách duyệt không hợp lệ.")
        for row in rows:
            if (not isinstance(row,dict) or set(row)!={"shot","sha256"} or type(row["shot"]) is not int
                    or not 1<=row["shot"]<=len(plan["shots"]) or row["shot"] in seen or row["shot"] in result["redo"]
                    or not isinstance(row["sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",row["sha256"])):
                raise ValueError("Dấu duyệt clip không hợp lệ.")
            seen.add(row["shot"])
        result["approved"]=sorted((dict(row) for row in rows),key=lambda row:row["shot"])
    return result


def progress_value(plan,redo,approved):
    value={"planSha256":plan_digest(plan),"redo":sorted(redo)}
    if approved:value["approved"]=[{"shot":number,"sha256":digest} for number,digest in sorted(approved.items())]
    return validate_progress(value,plan)


def approval_map(progress):
    return {row["shot"]:row["sha256"] for row in progress.get("approved",[])}


def revise_progress(plan,current,changed):
    changed=set(changed)
    return progress_value(plan,set(current["redo"])|changed,
                          {i:d for i,d in approval_map(current).items() if i not in changed})


def set_redo(plan,progress,numbers,*,remove=False):
    """Mark exactly the requested scenes; clearing a flag never restores approval."""
    current=validate_progress(progress,plan)
    numbers=tuple(numbers)
    if current is None or any(type(i) is not int or not 1<=i<=len(plan["shots"]) for i in numbers):
        raise ValueError("Số cảnh không hợp lệ.")
    selected=set(numbers)
    if remove:
        return progress_value(plan,set(current["redo"])-selected,approval_map(current))
    return revise_progress(plan,current,selected)


def sync_progress(value,plan):
    """A changed storyboard cannot inherit the old scene flags by number."""
    if plan is None:return None
    if value is None or value["planSha256"]!=plan_digest(plan):return new_progress(plan)
    return validate_progress(value,plan)


def pending_numbers(inventory,redo):
    """Export missing/explicit redo, never assume duplicate or invalid needs recreation."""
    pending=set(redo)
    if inventory is not None:
        pending.update(i for i,row in inventory["rows"].items() if scene_file_status(row)=="missing")
    return sorted(pending)


def generation_selection(plan,progress,folder):
    """Select missing and explicitly marked scenes; never resolve conflicts automatically."""
    state=validate_progress(progress,plan)
    if state is None:raise ValueError("Chưa có danh sách cảnh.")
    inventory=scan_scene_clips(folder,len(plan["shots"]))
    pending=pending_numbers(inventory,state["redo"])
    conflicts=[n for n,row in inventory["rows"].items() if scene_file_status(row) in ("duplicate","invalid")]
    eligible=[n for n in pending if n not in conflicts]
    return {"folder":inventory["folder"],"selected":eligible,"conflicts":conflicts,
            "extra":len(inventory["extra"]),"redo":list(state["redo"])}


def visible_scene_numbers(plan,inventory,redo,mode="all"):
    """Filter the checklist, without changing scene identities or redo flags."""
    if mode not in ("all","pending","conflicts","redo","present"):
        raise ValueError("Bộ lọc cảnh không hợp lệ.")
    marked=set(redo)
    pending=set(pending_numbers(inventory,marked))
    result=[]
    for shot in plan["shots"]:
        i=shot["shot"]
        status=scene_file_status(inventory["rows"][i]) if inventory is not None else "unchecked"
        if (mode=="all" or (mode=="pending" and i in pending)
                or (mode=="conflicts" and status in ("invalid","duplicate"))
                or (mode=="redo" and i in marked) or (mode=="present" and status=="present")):
            result.append(i)
    return result

def edit_scene(plan,progress,number,fields):
    """Explicit, single-scene revision; retain other flags and scene identities."""
    current=validate_progress(progress,plan)
    if type(number) is not int or not 1<=number<=len(plan["shots"]):
        raise ValueError("Số cảnh không hợp lệ.")
    if not isinstance(fields,dict) or set(fields)!={"description","prompt","motionPrompt","characters","environment"}:
        raise ValueError("Trường sửa cảnh không hợp lệ.")
    candidate={**plan,"shots":[{**shot,**fields} if shot["shot"]==number else shot for shot in plan["shots"]]}
    revised,_=validate_saved_plan(candidate)
    if revised==plan:return plan,current
    return revised,revise_progress(revised,current,[number])


def scene_review_clip(folder,count,number):
    """Rescan before opening or approving; one nonempty, nonlinked clip only."""
    if type(number) is not int or not 1<=number<=count:
        raise ValueError("Chọn đúng một cảnh để xem.")
    inventory=scan_scene_clips(folder,count)
    row=inventory["rows"][number]
    if scene_file_status(row)!="present":
        raise ValueError("Cảnh chưa có đúng một clip hợp lệ. Hãy quét lại.")
    path=row["files"][0]
    if path.is_symlink() or not path.is_file():
        raise ValueError("Tệp clip không còn hợp lệ.")
    stat=path.stat()
    if not stat.st_size:raise ValueError("Tệp clip trống.")
    # Session-local evidence only: do not claim cryptographic content identity.
    return path,(stat.st_size,stat.st_mtime_ns,stat.st_ino,stat.st_dev)

def update_continuity(plan,progress,memory):
    """Explicit revision of existing prompts; only changed scenes need new clips."""
    state=validate_progress(progress,plan)
    revised=apply_continuity(plan,memory)
    changed=[old["shot"] for old,new in zip(plan["shots"],revised["shots"]) if old!=new]
    if not changed:return plan,state,[]
    return revised,revise_progress(revised,state,changed),changed

def update_style(plan,progress,profile):
    """Only changed prompt scenes lose prior approval and acquire a redo flag."""
    from style_profiles import revise_style_in_plan
    state=validate_progress(progress,plan)
    revised=revise_style_in_plan(plan,profile)
    changed=[old["shot"] for old,new in zip(plan["shots"],revised["shots"]) if old!=new]
    if not changed:return plan,state,[]
    return revised,revise_progress(revised,state,changed),changed


def scene_review_digest(folder,count,number,cancelled=None):
    """Hash the exact unique clip; abort on replacement or cancellation."""
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng xác minh clip.")
    def signature(stat):
        return stat.st_size,stat.st_mtime_ns,stat.st_ino,stat.st_dev
    stop()
    path,expected=scene_review_clip(folder,count,number)
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        if signature(os.fstat(stream.fileno()))!=expected:raise ValueError("Clip đã thay đổi.")
        while True:
            stop()
            chunk=stream.read(1024*1024)
            if not chunk:break
            digest.update(chunk)
        if signature(os.fstat(stream.fileno()))!=expected:raise ValueError("Clip đã thay đổi.")
    stop()
    if scene_review_clip(folder,count,number)!=(path,expected):raise ValueError("Clip đã thay đổi.")
    return path,digest.hexdigest()


def verify_approvals(folder,count,approvals,cancelled=None):
    """Return only exact-content matches; do not forget records for missing media."""
    cancel=cancelled or threading.Event()
    verified=set()
    for number,digest in sorted(approvals.items()):
        if cancel.is_set():raise RuntimeError("Đã dừng xác minh clip.")
        try:_,actual=scene_review_digest(folder,count,number,cancel)
        except (OSError,ValueError):continue
        if actual==digest:verified.add(number)
    if cancel.is_set():raise RuntimeError("Đã dừng xác minh clip.")
    return verified


def review_existing_assembly(plan,progress,folder,cancelled=None):
    """Review exact numbered inputs, verify saved approvals, and capture a session guard."""
    from production_planner import find_scene_clips
    state=validate_progress(progress,plan)
    if state is None:raise ValueError("Chưa có danh sách cảnh.")
    cancel=cancelled or threading.Event()
    count=len(plan["shots"]);folder=Path(folder).expanduser().resolve(strict=True)
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra bộ cảnh.")
    def snapshot():
        stop()
        return tuple((path,_clip_signature(path)) for path in find_scene_clips(folder,count))
    before=snapshot()
    saved=approval_map(state);verified=[];stale=[];hashes=[]
    for number,digest in sorted(saved.items()):
        stop()
        path,actual=scene_review_digest(folder,count,number,cancel)
        if path!=before[number-1][0]:raise ValueError("Bộ cảnh đã thay đổi. Hãy kiểm tra lại.")
        hashes.append((number,actual))
        (verified if actual==digest else stale).append(number)
    if snapshot()!=before:raise ValueError("Bộ cảnh đã thay đổi trong lúc kiểm tra. Hãy kiểm tra lại.")
    redo=tuple(state["redo"])
    return {"folder":folder,"files":before,"hashes":tuple(hashes),"approved":tuple(verified),
            "stale":tuple(stale),"redo":redo,
            "unreviewed":tuple(n for n in range(1,count+1) if n not in saved and n not in redo)}


def assembly_review_summary(review):
    lines=[f"Đã xác minh dấu duyệt: {len(review['approved'])}/{len(review['files'])} cảnh."]
    for key,label in (("redo","Cần làm lại"),("stale","Dấu duyệt không còn khớp"),("unreviewed","Chưa có dấu duyệt")):
        if review[key]:lines.append(label+": "+", ".join(map(str,review[key]))+".")
    return "\n".join(lines)


# Import/replace a numbered local clip only after explicit user selection.
@dataclass(frozen=True)
class ClipImport:
    folder: Path
    count: int
    number: int
    source: Path
    source_signature: tuple
    old: Path | None
    old_signature: tuple | None
    target: Path


def _clip_signature(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Tệp clip không hợp lệ hoặc là liên kết.")
    info=path.stat()
    if not info.st_size:raise ValueError("Tệp clip trống.")
    return info.st_size,info.st_mtime_ns,info.st_ino,info.st_dev


def prepare_clip_import(folder,count,number,source):
    """Snapshot the explicit selection, never guess from download names."""
    if type(number) is not int or not 1<=number<=count:raise ValueError("Số cảnh không hợp lệ.")
    inventory=scan_scene_clips(folder,count);folder=inventory["folder"]
    row=inventory["rows"][number];status=scene_file_status(row)
    if status not in ("missing","present"):
        raise ValueError("Cảnh có tệp lỗi/trùng. Xử lý thủ công trước khi thay clip.")
    path=Path(source).expanduser().absolute()
    if path.suffix.lower() not in (".mp4",".mov",".webm",".mkv"):
        raise ValueError("Chọn clip MP4, MOV, WEBM hoặc MKV.")
    if path.is_symlink():raise ValueError("Không nhập clip từ liên kết.")
    path=path.resolve(strict=True);source_signature=_clip_signature(path)
    # A numbered file already in this project belongs to a scene; do not
    # reinterpret it as a different download or copy over itself.
    from production_planner import _NUMBERED_VIDEO
    if path.parent==folder and _NUMBERED_VIDEO.fullmatch(path.name):
        raise ValueError("Chọn bản video mới, không chọn clip đánh số đang trong dự án.")
    old=row["files"][0] if status=="present" else None
    if old is not None and os.path.samefile(path,old):
        raise ValueError("Video mới và clip cũ là cùng một tệp.")
    return ClipImport(folder,count,number,path,source_signature,old,_clip_signature(old) if old else None,
                      folder/f"shot-{number:03}{path.suffix.lower()}")


def import_scene_clip(prepared,*,cancelled=None,verify=None):
    """Copy and sample a new clip, archive old bytes, publish without overwrite.

    Once archival starts, finish publication or attempt no-overwrite recovery.
    An interrupted process can always leave the old file in its backup folder.
    """
    from creative_studio_lite import executable,publish_exclusive
    from quality_check import local_probe,local_scene_sample
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng nhập clip.")
    def check_target():
        current=prepare_clip_import(prepared.folder,prepared.count,prepared.number,prepared.source)
        if current!=prepared:raise ValueError("Clip nguồn hoặc thư mục đã thay đổi. Chọn lại trước khi nhập.")
    stop();check_target()
    if verify is None:
        probe=executable("ffprobe");decoder=executable("ffmpeg")
        def verify(path):
            data=local_probe(path,probe)
            if not any(v.get("codec_type")=="video" and not v.get("disposition",{}).get("attached_pic") for v in data.get("streams",[])):
                raise ValueError("Tệp mới không có luồng hình ảnh video.")
            local_scene_sample(path,decoder)
    backup=None
    with tempfile.TemporaryDirectory(prefix=".creative-studio-import-",dir=prepared.folder) as staging:
        staged=Path(staging)/prepared.target.name
        with prepared.source.open("rb") as src,staged.open("xb") as dst:
            before=os.fstat(src.fileno())
            if (before.st_size,before.st_mtime_ns,before.st_ino,before.st_dev)!=prepared.source_signature:
                raise ValueError("Tệp nguồn đã thay đổi.")
            while True:
                stop();chunk=src.read(1024*1024)
                if not chunk:break
                dst.write(chunk)
            dst.flush();os.fsync(dst.fileno())
            after=os.fstat(src.fileno())
            if (after.st_size,after.st_mtime_ns,after.st_ino,after.st_dev)!=prepared.source_signature:
                raise ValueError("Tệp nguồn đã thay đổi trong lúc sao chép.")
        stop()
        if staged.stat().st_size!=prepared.source_signature[0]:raise ValueError("Sao chép clip chưa đầy đủ.")
        verify(staged)
        stop();check_target();stop()
        # Commit begins only after successful validation of the staged clip.
        # The archive directory is unique and never scanned as active clips.
        if prepared.old is not None:
            archive=Path(tempfile.mkdtemp(prefix=f"creative-studio-backup-{prepared.number:03}-",dir=prepared.folder))
            backup=archive/prepared.old.name
            try:os.rename(prepared.old,backup)
            except OSError:
                if not backup.exists():archive.rmdir()
                raise
        try:
            if backup is not None and _clip_signature(backup)!=prepared.old_signature:
                raise ValueError("Clip cũ đã thay đổi trước khi lưu bản dự phòng.")
            row=scan_scene_clips(prepared.folder,prepared.count)["rows"][prepared.number]
            if scene_file_status(row)!="missing":raise ValueError("Cảnh có tệp khác vừa xuất hiện. Không ghi đè.")
            publish_exclusive(staged,prepared.target)
        except BaseException as error:
            if backup is not None:
                try:publish_exclusive(backup,prepared.old)
                except (OSError,ValueError) as recovery:
                    raise RuntimeError(f"Không nhập clip mới; không tự ghi đè khi khôi phục. Clip cũ được giữ tại: {backup}. {recovery}") from error
                raise RuntimeError(f"Không nhập clip mới; đã khôi phục clip cũ. Bản dự phòng: {backup}. {error}") from error
            raise
    return prepared.target,backup

 
def prepare_numbered_import(plan,progress,folder,source):
    """Plan a batch for missing/redo scenes only; skip conflicts on either side."""
    state=validate_progress(progress,plan)
    if state is None:raise ValueError("Chưa có danh sách cảnh.")
    count=len(plan["shots"])
    target=scan_scene_clips(folder,count);incoming=scan_scene_clips(source,count)
    if target["folder"]==incoming["folder"]:
        raise ValueError("Chọn thư mục bản clip mới khác thư mục clip đang dùng.")
    jobs=[];skipped={"conflict":[],"notNeeded":[],"noSource":[],"unavailable":[]}
    marked=set(state["redo"])
    for n in range(1,count+1):
        a,b=(scene_file_status(inv["rows"][n]) for inv in (target,incoming))
        if a in ("invalid","duplicate") or b in ("invalid","duplicate"):
            skipped["conflict"].append(n);continue
        if a=="present" and n not in marked:
            if b=="present":skipped["notNeeded"].append(n)
            continue
        if b=="missing":skipped["noSource"].append(n);continue
        try:jobs.append(prepare_clip_import(target["folder"],count,n,incoming["rows"][n]["files"][0]))
        except (ValueError,OSError):skipped["unavailable"].append(n)
    return {"jobs":tuple(jobs),"skipped":skipped,"extra":len(incoming["extra"]),
            "folder":target["folder"],"source":incoming["folder"]}


def import_numbered_batch(prepared,*,cancelled=None,verify=None):
    """Commit valid snapshots one at a time; stop on first failure, report partial success."""
    cancel=cancelled or threading.Event()
    jobs=tuple(prepared)
    if (not jobs or any(not isinstance(job,ClipImport) for job in jobs) or
            len({job.number for job in jobs})!=len(jobs) or
            len({(job.folder,job.count) for job in jobs})!=1):
        raise ValueError("Danh sách nhập clip không hợp lệ.")
    completed=[];failure=None
    # Revalidate all snapshots before the first write. Per-scene import checks
    # again before publishing, so a later external change stops the batch safely.
    for job in jobs:
        if cancel.is_set():break
        try:
            if prepare_clip_import(job.folder,job.count,job.number,job.source)!=job:
                raise ValueError("Clip nguồn hoặc đích đã thay đổi. Hãy chuẩn bị lại danh sách.")
        except (OSError,ValueError) as error:
            failure={"number":job.number,"message":str(error)};break
    if not failure:
        for job in jobs:
            if cancel.is_set():break
            try:target,backup=import_scene_clip(job,cancelled=cancel,verify=verify)
            except Exception as error:
                failure={"number":job.number,"message":str(error)};break
            completed.append({"number":job.number,"target":target,"backup":backup})
    successful={row["number"] for row in completed}
    return {"completed":completed,"remaining":[job.number for job in jobs if job.number not in successful],
            "failure":failure,"cancelled":cancel.is_set()}



@dataclass(frozen=True)
class ClipBackup:
    path: Path
    signature: tuple
    directory_mtime_ns: int


def list_scene_backups(folder,count,number):
    """Discover only unambiguous per-scene archives made by clip replacement."""
    if type(number) is not int or type(count) is not int or not 1<=number<=count<=30:
        raise ValueError("Số cảnh không hợp lệ.")
    folder=Path(folder).expanduser().resolve(strict=True)
    if not folder.is_dir():raise ValueError("Chọn thư mục clip.")
    from production_planner import _NUMBERED_VIDEO
    pattern=re.compile(rf"creative-studio-backup-{number:03}-[a-zA-Z0-9_-]{{1,64}}")
    backups=[]
    for archive in folder.iterdir():
        if not pattern.fullmatch(archive.name):continue
        try:
            if archive.is_symlink() or not archive.is_dir() or archive.resolve()!=archive:continue
            members=[path for path in archive.iterdir() if _NUMBERED_VIDEO.fullmatch(path.name)]
            if len(members)!=1:continue
            path=members[0]
            match=_NUMBERED_VIDEO.fullmatch(path.name)
            if int(match[1])!=number or path.resolve()!=path:continue
            backups.append(ClipBackup(path,_clip_signature(path),archive.stat().st_mtime_ns))
        except (ValueError,OSError,RuntimeError):
            # Missing/invalid/ambiguous archives are never interpreted as clips.
            continue
    return sorted(backups,key=lambda item:(-item.directory_mtime_ns,item.path.parent.name))


def validate_scene_backup(folder,count,number,backup):
    if not isinstance(backup,ClipBackup) or backup not in list_scene_backups(folder,count,number):
        raise ValueError("Bản dự phòng đã thay đổi hoặc không thuộc cảnh này. Hãy tải lại danh sách.")
    return backup.path


def prepare_backup_restore(folder,count,number,backup):
    """Restoration is another safe import: the archive is copied, never moved."""
    path=validate_scene_backup(folder,count,number,backup)
    prepared=prepare_clip_import(folder,count,number,path)
    if prepared.source_signature!=backup.signature:
        raise ValueError("Bản dự phòng đã thay đổi. Hãy tải lại danh sách.")
    return prepared
