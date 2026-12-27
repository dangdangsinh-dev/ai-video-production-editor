"""Portable redo flags tied to an exact storyboard; scan results stay session-local."""
from __future__ import annotations

import hashlib
import json
from production_planner import scene_file_status


def plan_digest(plan):
    return hashlib.sha256(json.dumps(plan,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()


def new_progress(plan):
    return None if plan is None else {"planSha256":plan_digest(plan),"redo":[]}


def validate_progress(value,plan):
    if plan is None:
        if value is not None:raise ValueError("Không có danh sách cảnh để lưu tiến độ.")
        return None
    if (not isinstance(value,dict) or set(value)!={"planSha256","redo"}
            or value["planSha256"]!=plan_digest(plan) or not isinstance(value["redo"],list)
            or any(type(i) is not int or not 1<=i<=len(plan["shots"]) for i in value["redo"])
            or len(value["redo"])!=len(set(value["redo"]))):
        raise ValueError("Tiến độ không khớp danh sách cảnh.")
    return {"planSha256":value["planSha256"],"redo":sorted(value["redo"])}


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
