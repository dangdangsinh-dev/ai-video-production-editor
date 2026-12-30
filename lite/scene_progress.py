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


def guard_pending_scene(plan,progress,selection,number,cancelled=None):
    """Stop before a new prompt if the target inventory changed during the batch."""
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng.")
    if type(number) is not int or number not in selection["selected"]:
        raise ValueError("Cảnh không thuộc lựa chọn đã xác nhận.")
    if generation_selection(plan,progress,selection["folder"])!=selection:
        raise ValueError("Bộ cảnh đã thay đổi trong lúc tạo clip; kiểm tra lại trước khi gửi cảnh tiếp theo.")
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng.")


def visible_scene_numbers(plan,inventory,redo,mode="all",*,approved=()):
    """Filter the checklist, without changing scene identities or redo flags."""
    if mode not in ("all","pending","conflicts","redo","present","review"):
        raise ValueError("Bộ lọc cảnh không hợp lệ.")
    marked=set(redo);verified=set(approved)-marked
    pending=set(pending_numbers(inventory,marked))
    result=[]
    for shot in plan["shots"]:
        i=shot["shot"]
        status=scene_file_status(inventory["rows"][i]) if inventory is not None else "unchecked"
        if (mode=="all" or (mode=="pending" and i in pending)
                or (mode=="conflicts" and status in ("invalid","duplicate"))
                or (mode=="redo" and i in marked) or (mode=="present" and status=="present")
                or (mode=="review" and status=="present" and i not in verified)):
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


SCENE_BATCH_FOLDER=".creative-scene-batch"


def _batch_directory(folder):
    from creative_studio_lite import project_path
    folder=project_path(Path(folder).expanduser().absolute())
    journal=folder/SCENE_BATCH_FOLDER
    if journal.is_symlink() or not journal.is_dir() or project_path(journal)!=journal:
        raise ValueError("Thư mục nhật ký cảnh không hợp lệ.")
    return journal


def _write_batch_record(folder,name,data):
    from creative_studio_lite import publish_exclusive
    journal=_batch_directory(folder)
    with tempfile.TemporaryDirectory(prefix=".record-",dir=journal) as temp:
        draft=Path(temp)/"record.json"
        with draft.open("w",encoding="utf-8",newline="\n") as stream:
            json.dump(data,stream,ensure_ascii=False,allow_nan=False);stream.flush();os.fsync(stream.fileno())
        publish_exclusive(draft,journal/name)


def _read_batch_record(folder,name):
    from creative_studio_lite import strict_project_json
    path=_batch_directory(folder)/name
    if not os.path.lexists(path):return None
    if path.is_symlink() or not path.is_file():raise ValueError("Mốc nhật ký cảnh không hợp lệ.")
    with path.open("rb") as stream:raw=stream.read(16_385)
    if len(raw)>16_384:raise ValueError("Mốc nhật ký cảnh quá lớn.")
    return strict_project_json(raw.decode("utf-8"))


def _server_scope(folder,batch_id,save_node):
    if (not isinstance(batch_id,str) or not re.fullmatch(r"[a-f0-9]{32}",batch_id)
            or Path(folder).name!="CreativeStudio-"+batch_id[:10]
            or not isinstance(save_node,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",save_node)):
        raise ValueError("Định danh batch ComfyUI không hợp lệ.")
    return {"batchId":batch_id,"saveNode":save_node}


def begin_scene_batch(folder,plan,selected,*,batch_id=None,save_node=None):
    """Create an immutable batch scope before sending any scene job."""
    from creative_studio_lite import project_path
    count=len(plan["shots"]);numbers=sorted(selected)
    if not 1<=count<=30 or not numbers or len(set(numbers))!=len(numbers) or any(type(n) is not int or not 1<=n<=count for n in numbers):
        raise ValueError("Danh sách cảnh nhật ký không hợp lệ.")
    folder=project_path(Path(folder).expanduser().absolute())
    scope={"version":1,"planSha256":plan_digest(plan),"count":count,"selected":numbers}
    if batch_id is not None or save_node is not None:
        scope.update(version=2,**_server_scope(folder,batch_id,save_node))
    (folder/SCENE_BATCH_FOLDER).mkdir()
    _write_batch_record(folder,"batch.json",scope)


def _batch_scope(folder,plan):
    data=_read_batch_record(folder,"batch.json")
    count=len(plan["shots"])
    keys={"version","planSha256","count","selected"}
    if (not isinstance(data,dict) or type(data.get("version")) is not int or data["version"] not in (1,2)
            or set(data)!=(keys if data["version"]==1 else keys|{"batchId","saveNode"})
            or type(data["count"]) is not int or data["count"]!=count or data["planSha256"]!=plan_digest(plan)
            or not isinstance(data["selected"],list) or not data["selected"]
            or any(type(n) is not int or not 1<=n<=count for n in data["selected"])
            or sorted(set(data["selected"]))!=data["selected"]):
        raise ValueError("Nhật ký batch không khớp kế hoạch cảnh đang mở; không nhập tự động.")
    if data["version"]==2:_server_scope(folder,data["batchId"],data["saveNode"])
    return data


def _job_marker(scope,number):
    if scope["version"]!=2 or type(number) is not int or number not in scope["selected"]:
        raise ValueError("Cảnh không thuộc batch ComfyUI v2.")
    return {"version":1,"shot":number,"planSha256":scope["planSha256"],"batchId":scope["batchId"]}


def record_scene_intent(folder,plan,number):
    """Exclusive durable intent BEFORE POST: a crash here never licenses a retry."""
    scope=_batch_scope(folder,plan)
    _write_batch_record(folder,f"submit-{number:03}.json",_job_marker(scope,number))


def _valid_intent(folder,scope,number):
    expected=_job_marker(scope,number)
    value=_read_batch_record(folder,f"submit-{number:03}.json")
    if value is not None and (not isinstance(value,dict) or type(value.get("version")) is not int
            or type(value.get("shot")) is not int or value!=expected):
        raise ValueError("Mốc gửi cảnh không khớp batch.")
    return value


def record_scene_ack(folder,plan,number,prompt_id):
    """Record the exact accepted prompt ID, never workflow or credentials."""
    scope=_batch_scope(folder,plan)
    intent=_valid_intent(folder,scope,number)
    if intent is None or not isinstance(prompt_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",prompt_id):
        raise ValueError("Mã tác vụ ComfyUI không hợp lệ.")
    _write_batch_record(folder,f"ack-{number:03}.json",{**intent,"promptId":prompt_id})


def read_scene_jobs(folder,plan):
    """Validate all job markers before any server request. Legacy batches remain readable."""
    scope=_batch_scope(folder,plan);jobs={};ids=set()
    if scope["version"]==1:return scope,{n:("legacy",None) for n in scope["selected"]}
    for number in scope["selected"]:
        intent=_valid_intent(folder,scope,number)
        ack=_read_batch_record(folder,f"ack-{number:03}.json")
        failed=_read_batch_record(folder,f"failed-{number:03}.json")
        if ack is None:
            if failed is not None:raise ValueError("Mốc lỗi không có mã tác vụ xác nhận.")
            jobs[number]=("uncertain" if intent else "not-submitted",None);continue
        pid=ack.get("promptId") if isinstance(ack,dict) else None
        if (intent is None or not isinstance(pid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",pid)
                or type(ack.get("version")) is not int or type(ack.get("shot")) is not int
                or ack!={**intent,"promptId":pid} or pid in ids):
            raise ValueError("Mã xác nhận tác vụ không khớp batch hoặc bị trùng.")
        if failed is not None and (not isinstance(failed,dict) or type(failed.get("version")) is not int
                or type(failed.get("shot")) is not int or failed!={**ack,"status":"error"}):
            raise ValueError("Mốc lỗi không khớp mã tác vụ.")
        ids.add(pid);jobs[number]=("failed" if failed is not None else "acknowledged",pid)
    return scope,jobs


def pending_batch_handoff(plan,target,source,completed,*,selected=None,interrupted=False):
    """Resolve the exact new child batch, without reading media or contacting the server."""
    from creative_studio_lite import project_path
    target=project_path(Path(target).expanduser().absolute())
    candidate=Path(source).expanduser().absolute()
    source=project_path(candidate)
    if (candidate.is_symlink() or source!=candidate or source.parent!=target
            or not re.fullmatch(r"CreativeStudio-[a-f0-9]{10}",source.name)):
        raise ValueError("Batch không còn là thư mục con đúng của bộ cảnh đang làm.")
    scope,jobs=read_scene_jobs(source,plan)
    if selected is not None and list(selected)!=scope["selected"]:
        raise ValueError("Danh sách cảnh batch không khớp tác vụ vừa chạy.")
    completed=tuple(completed)
    if (any(type(n) is not int or n not in scope["selected"] for n in completed)
            or len(set(completed))!=len(completed)
            or (not interrupted and sorted(completed)!=scope["selected"])):
        raise ValueError("Danh sách cảnh đã tải không khớp nhật ký batch.")
    # No clip approval is implied here. Import and recovery must revalidate.
    return {"folder":target,"batch_hint":source if completed else None,
            "job_hint":source if interrupted and set(completed)!=set(scope["selected"]) else None}


def record_scene_failure(folder,plan,number,prompt_id):
    """Persist only a bridge-observed, identity-checked terminal error; not permission to retry."""
    scope,jobs=read_scene_jobs(folder,plan)
    if type(number) is not int or jobs.get(number) not in (("acknowledged",prompt_id),("failed",prompt_id)):
        raise ValueError("Mã lỗi không khớp tác vụ đã xác nhận.")
    if jobs[number][0]=="failed":return False
    marker={**_job_marker(scope,number),"promptId":prompt_id,"status":"error"}
    _write_batch_record(folder,f"failed-{number:03}.json",marker)
    return True


def record_scene_download(folder,plan,number,cancelled=None,*,expected_sha256=None):
    """Record only a published clip, using its full SHA-256 rather than filename."""
    scope=_batch_scope(folder,plan)
    if type(number) is not int or number not in scope["selected"]:raise ValueError("Cảnh không thuộc batch.")
    path,digest=scene_review_digest(folder,scope["count"],number,cancelled)
    if path.name!=f"shot-{number:03}.mp4":raise ValueError("Tên clip không khớp kết quả đã tải.")
    if expected_sha256 is not None and digest!=expected_sha256:
        raise ValueError("Clip không khớp kết quả đã xác minh.")
    if cancelled is not None and cancelled.is_set():raise RuntimeError("Đã dừng xác minh clip.")
    _write_batch_record(folder,f"shot-{number:03}.json",
                        {"version":1,"shot":number,"planSha256":scope["planSha256"],"sha256":digest})
    return digest


def inspect_scene_batch(folder,plan,cancelled=None,*,numbers=None):
    """Verify downloaded scenes only; missing/changed files never inherit completion."""
    folder=Path(folder).expanduser().resolve(strict=True)
    if not os.path.lexists(folder/SCENE_BATCH_FOLDER):return None
    scope=_batch_scope(folder,plan)
    cancel=cancelled or threading.Event()
    inventory=scan_scene_clips(folder,scope["count"])
    selected=scope["selected"] if numbers is None else [n for n in scope["selected"] if n in numbers]
    result={"selected":selected,"verified":{},"pending":[],"unrecorded":[],"stale":[]}
    for number in selected:
        if cancel.is_set():raise RuntimeError("Đã dừng xác minh batch.")
        try:
            row=_read_batch_record(folder,f"shot-{number:03}.json")
            status=scene_file_status(inventory["rows"][number])
            if row is None:
                result["pending" if status=="missing" else "unrecorded"].append(number);continue
            if (not isinstance(row,dict) or set(row)!={"version","shot","planSha256","sha256"} or type(row["version"]) is not int
                    or row["version"]!=1 or type(row["shot"]) is not int or row["shot"]!=number or row["planSha256"]!=scope["planSha256"]
                    or not isinstance(row["sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",row["sha256"])):
                raise ValueError("Mốc cảnh không hợp lệ.")
            path,actual=scene_review_digest(folder,scope["count"],number,cancel)
            if path.name!=f"shot-{number:03}.mp4" or actual!=row["sha256"]:raise ValueError("Clip không còn khớp mốc.")
            result["verified"][number]=actual
        except (OSError,ValueError):
            result["stale"].append(number)
    if cancel.is_set():raise RuntimeError("Đã dừng xác minh batch.")
    return result


def scene_batch_summary(batch):
    if batch is None:return ""
    parts=[f"Batch: {len(batch['verified'])}/{len(batch['selected'])} cảnh đã tải và khớp SHA-256."]
    for key,label in (("pending","Chưa ghi nhận tải"),("unrecorded","Có tệp nhưng thiếu mốc"),("stale","Mốc không còn khớp")):
        if batch[key]:parts.append(label+": "+", ".join(map(str,batch[key]))+".")
    return " ".join(parts)+" Chưa duyệt nội dung."


def empty_scene_recovery():
    return {"recoverable":[],"already":[],"awaiting":[],"unsubmitted":[],"failed":[],"failed_refs":[],
            "batch_hint":None,"batch_count":0,"job_hint":None,"job_numbers":[],"job_count":0,"uncertain":False}


def discover_scene_recovery(plan,progress,folder,cancelled=None,*,root_batch=None):
    """Read local evidence in the selected folder and at most 16 direct child batches.
    No server query or decision to retry; only a uniquely identified relevant batch is suggested.
    """
    state=validate_progress(progress,plan)
    if state is None:raise ValueError("Chưa có danh sách cảnh.")
    cancel=cancelled or threading.Event()
    count=len(plan["shots"]);inventory=scan_scene_clips(folder,count);folder=inventory["folder"]
    pending={n for n in pending_numbers(inventory,state["redo"]) if scene_file_status(inventory["rows"][n]) in ("missing","present")}
    result=empty_scene_recovery()
    if not pending:return result
    verified={};current={};waiting={};acknowledged={};unsubmitted=set();failures=[]
    def classify(path,batch):
        if not batch["pending"]:return
        _,jobs=read_scene_jobs(path,plan)
        for number in batch["pending"]:
            if number not in pending:continue
            kind,pid=jobs[number]
            if kind=="failed":failures.append((path,number,pid));continue
            if kind=="not-submitted":unsubmitted.add(number);continue
            waiting.setdefault(path,set()).add(number)
            if kind=="acknowledged":acknowledged.setdefault(path,set()).add(number)
    if root_batch is None:root_batch=inspect_scene_batch(folder,plan,cancel,numbers=pending)
    if root_batch is not None:
        if root_batch["stale"] or root_batch["unrecorded"]:result["uncertain"]=True
        classify(folder,root_batch)
    candidates=[]
    for child in folder.iterdir():
        if cancel.is_set():raise RuntimeError("Đã dừng tìm batch.")
        if not re.fullmatch(r"CreativeStudio-[a-f0-9]{10}",child.name) or child.is_symlink() or not child.is_dir():continue
        if not os.path.lexists(child/SCENE_BATCH_FOLDER):continue
        candidates.append(child)
        if len(candidates)>16:
            result["uncertain"]=True;return result
    for child in sorted(candidates):
        if cancel.is_set():raise RuntimeError("Đã dừng tìm batch.")
        try:
            raw=_read_batch_record(child,"batch.json")
            # A different valid plan digest is unrelated, not evidence for this plan.
            if isinstance(raw,dict) and isinstance(raw.get("planSha256"),str) and re.fullmatch(r"[a-f0-9]{64}",raw["planSha256"]) and raw["planSha256"]!=plan_digest(plan):continue
            batch=inspect_scene_batch(child,plan,cancel,numbers=pending)
            if batch is None:continue
            if batch["stale"] or batch["unrecorded"]:result["uncertain"]=True
            classify(child,batch)
            for number,digest in batch["verified"].items():
                if number not in current:
                    current[number]=None
                    if scene_file_status(inventory["rows"][number])=="present":
                        _,current[number]=scene_review_digest(folder,count,number,cancel)
                verified.setdefault(number,[]).append((child,digest))
        except (OSError,ValueError):
            result["uncertain"]=True
    already={number for number,rows in verified.items() if any(digest==current[number] for _,digest in rows)}
    recoverable={number:rows for number,rows in verified.items() if number not in already}
    parents={path for rows in recoverable.values() for path,_ in rows}
    waiting={path:nums-set(verified) for path,nums in waiting.items() if nums-set(verified)}
    awaiting=set().union(*waiting.values())
    failed_refs=sorted((path,n,pid) for path,n,pid in failures if n not in verified and n not in awaiting)
    failed_numbers={n for _,n,_ in failed_refs}
    if len(failed_refs)>30:result["uncertain"]=True
    result.update(recoverable=sorted(recoverable),already=sorted(already),awaiting=sorted(awaiting),
                  unsubmitted=sorted(unsubmitted-set(verified)-awaiting-failed_numbers),failed=sorted(failed_numbers),
                  failed_refs=failed_refs,batch_count=len(parents),job_count=len(waiting))
    if len(parents)==1 and not result["uncertain"]:result["batch_hint"]=next(iter(parents))
    if len(waiting)==1 and not result["uncertain"]:
        path=next(iter(waiting));numbers=waiting[path]&acknowledged.get(path,set())
        if numbers:result.update(job_hint=path,job_numbers=sorted(numbers))
    return result


def guard_recommended_generation(plan,progress,selection,cancelled=None,*,verify_failed=None):
    """Last read-only check after the user confirmed a recommended pending generation."""
    cancel=cancelled or threading.Event()
    if cancel.is_set():raise RuntimeError("Đã dừng.")
    folder=selection["folder"]
    if generation_selection(plan,progress,folder)!=selection:
        raise ValueError("Danh sách cảnh thay đổi sau xác nhận; mở lại Tiến độ sản xuất.")
    evidence=discover_scene_recovery(plan,progress,folder,cancel)
    if evidence["uncertain"] or evidence["recoverable"] or evidence["already"] or evidence["awaiting"]:
        raise ValueError("Có bằng chứng phục hồi/chưa xác định mới; mở Tiến độ sản xuất trước khi gửi prompt.")
    if evidence["failed_refs"]:
        if verify_failed is None:raise ValueError("Cần xác minh lại lỗi máy chủ trước khi thử lại.")
        if verify_failed(evidence["failed_refs"]) is not True:raise ValueError("Chưa xác minh được lỗi máy chủ; không thử lại.")
        if discover_scene_recovery(plan,progress,folder,cancel)!=evidence:
            raise ValueError("Nhật ký phục hồi thay đổi sau xác minh lỗi; kiểm tra lại.")
    if generation_selection(plan,progress,folder)!=selection:
        raise ValueError("Danh sách cảnh thay đổi khi kiểm tra; mở lại Tiến độ sản xuất.")
    if cancel.is_set():raise RuntimeError("Đã dừng.")
    return selection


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
    """Hash every numbered input; approval remains independent of content identity."""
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
    for number in range(1,count+1):
        stop()
        path,actual=scene_review_digest(folder,count,number,cancel)
        if path!=before[number-1][0]:raise ValueError("Bộ cảnh đã thay đổi. Hãy kiểm tra lại.")
        hashes.append((number,actual))
        if number in saved:(verified if actual==saved[number] else stale).append(number)
    if snapshot()!=before:raise ValueError("Bộ cảnh đã thay đổi trong lúc kiểm tra. Hãy kiểm tra lại.")
    redo=tuple(state["redo"])
    return {"folder":folder,"files":before,"hashes":tuple(hashes),"approved":tuple(verified),
            "stale":tuple(stale),"redo":redo,
            "unreviewed":tuple(n for n in range(1,count+1) if n not in saved and n not in redo)}


def assembly_review_summary(review):
    lines=[f"Đã xác minh dấu duyệt: {len(review['approved'])}/{len(review['files'])} cảnh.",
           "Đã đối chiếu nội dung toàn bộ clip; không tự duyệt cảnh."]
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
    source_digest: str | None = None


def _clip_signature(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Tệp clip không hợp lệ hoặc là liên kết.")
    info=path.stat()
    if not info.st_size:raise ValueError("Tệp clip trống.")
    return info.st_size,info.st_mtime_ns,info.st_ino,info.st_dev


def prepare_clip_import(folder,count,number,source,*,source_digest=None):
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
    if source_digest is not None and (not isinstance(source_digest,str) or not re.fullmatch(r"[a-f0-9]{64}",source_digest)):
        raise ValueError("Dấu vân tay clip nguồn không hợp lệ.")
    return ClipImport(folder,count,number,path,source_signature,old,_clip_signature(old) if old else None,
                      folder/f"shot-{number:03}{path.suffix.lower()}",source_digest)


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
        current=prepare_clip_import(prepared.folder,prepared.count,prepared.number,prepared.source,source_digest=prepared.source_digest)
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
        digest=hashlib.sha256() if prepared.source_digest is not None else None
        with prepared.source.open("rb") as src,staged.open("xb") as dst:
            before=os.fstat(src.fileno())
            if (before.st_size,before.st_mtime_ns,before.st_ino,before.st_dev)!=prepared.source_signature:
                raise ValueError("Tệp nguồn đã thay đổi.")
            while True:
                stop();chunk=src.read(1024*1024)
                if not chunk:break
                dst.write(chunk)
                if digest is not None:digest.update(chunk)
            dst.flush();os.fsync(dst.fileno())
            after=os.fstat(src.fileno())
            if (after.st_size,after.st_mtime_ns,after.st_ino,after.st_dev)!=prepared.source_signature:
                raise ValueError("Tệp nguồn đã thay đổi trong lúc sao chép.")
        stop()
        if staged.stat().st_size!=prepared.source_signature[0]:raise ValueError("Sao chép clip chưa đầy đủ.")
        if digest is not None and digest.hexdigest()!=prepared.source_digest:raise ValueError("Clip tải về không còn khớp SHA-256 của batch.")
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

 
def prepare_numbered_import(plan,progress,folder,source,*,cancelled=None,require_batch=False):
    """Plan a batch for missing/redo scenes only; skip conflicts on either side."""
    if type(require_batch) is not bool:raise ValueError("Chế độ nhập batch không hợp lệ.")
    expected=Path(source).expanduser().absolute() if require_batch else None
    if expected is not None and (expected.is_symlink() or expected.resolve(strict=True)!=expected):
        raise ValueError("Thư mục batch đã thay đổi; chọn lại nguồn.")
    state=validate_progress(progress,plan)
    if state is None:raise ValueError("Chưa có danh sách cảnh.")
    count=len(plan["shots"])
    target=scan_scene_clips(folder,count);incoming=scan_scene_clips(source,count)
    if target["folder"]==incoming["folder"]:
        raise ValueError("Chọn thư mục bản clip mới khác thư mục clip đang dùng.")
    if expected is not None and incoming["folder"]!=expected:
        raise ValueError("Thư mục batch đã thay đổi; chọn lại nguồn.")
    batch=inspect_scene_batch(incoming["folder"],plan,cancelled)
    if require_batch and batch is None:
        raise ValueError("Thiếu nhật ký batch đã đề xuất; không chuyển sang nhập clip thủ công.")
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
        if batch is not None and n not in batch["verified"]:skipped["unavailable"].append(n);continue
        try:
            if batch is not None and a=="present":
                _,current=scene_review_digest(target["folder"],count,n,cancelled)
                if current==batch["verified"][n]:skipped["notNeeded"].append(n);continue
            jobs.append(prepare_clip_import(target["folder"],count,n,incoming["rows"][n]["files"][0],
                                          source_digest=batch["verified"][n] if batch is not None else None))
        except (ValueError,OSError):skipped["unavailable"].append(n)
    return {"jobs":tuple(jobs),"skipped":skipped,"extra":len(incoming["extra"]),
            "folder":target["folder"],"source":incoming["folder"],"batch":batch}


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
            if prepare_clip_import(job.folder,job.count,job.number,job.source,source_digest=job.source_digest)!=job:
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
