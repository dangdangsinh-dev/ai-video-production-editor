"""Portable redo flags and explicit approvals tied to storyboard and clip bytes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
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
