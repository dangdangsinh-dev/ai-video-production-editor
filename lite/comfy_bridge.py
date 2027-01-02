"""Loopback-only bridge for a user-prepared, core-node ComfyUI video workflow."""
from __future__ import annotations

import copy
from dataclasses import dataclass,field
import hashlib
import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid
from urllib.parse import quote, urlencode

from creative_studio_lite import executable, probe, publish_exclusive

HOST="127.0.0.1"
PORT=8188
MAX_JSON=8_000_000
MAX_VIDEO=512*1024*1024
# Conservative initial support for local video workflows; no custom/API nodes.
CORE_NODES=frozenset("""
CLIPTextEncode CLIPTextEncodeSDXL SaveVideo CreateVideo VAEDecode VAEEncode VAELoader
CLIPLoader DualCLIPLoader TripleCLIPLoader UNETLoader CheckpointLoaderSimple
ModelSamplingSD3 ModelSamplingDiscrete ModelSamplingFlux KSampler KSamplerAdvanced
EmptyHunyuanLatentVideo EmptyHunyuanVideo15Latent EmptyLatentVideo EmptyLatentImage
WanImageToVideo Wan22ImageToVideoLatent WanFirstLastFrameToVideo EmptyLTXVLatentVideo
LTXVConditioning LTXVImgToVideo LoadImage ImageScale ImageScaleBy CLIPVisionLoader
CLIPVisionEncode ConditioningZeroOut LoraLoaderModelOnly LoraLoader
VideoLinearCFGGuidance SVD_img2vid_Conditioning BasicGuider KSamplerSelect RandomNoise
BasicScheduler SamplerCustomAdvanced
""".split())
ID=re.compile(r"[A-Za-z0-9_-]{1,80}")

def load_workflow(path):
    path=Path(path).expanduser().resolve(strict=True)
    if path.suffix.lower()!=".json" or not path.is_file() or path.stat().st_size>1_000_000:
        raise ValueError("Chọn workflow API JSON tối đa 1 MB.")
    return validate_workflow(json.loads(path.read_text(encoding="utf-8-sig")))

def validate_workflow(graph):
    if not isinstance(graph,dict) or not 1<=len(graph)<=100:
        raise ValueError("Workflow API cần 1–100 node.")
    prompt_ids=[];save_ids=[]
    for node_id,node in graph.items():
        if not isinstance(node_id,str) or not ID.fullmatch(node_id) or not isinstance(node,dict):
            raise ValueError("Workflow không phải định dạng API JSON.")
        cls=node.get("class_type");inputs=node.get("inputs")
        if not isinstance(cls,str) or cls not in CORE_NODES or not isinstance(inputs,dict):
            raise ValueError(f"Node chưa được hỗ trợ cục bộ: {cls!s}. Không chạy node tùy chỉnh/API.")
        if set(node)-{"class_type","inputs","_meta"}:
            raise ValueError("Workflow chứa trường node không được hỗ trợ.")
        if cls=="CLIPTextEncode" and inputs.get("text")=="{{PROMPT}}":prompt_ids.append(node_id)
        if cls=="SaveVideo":
            save_ids.append(node_id)
            fmt=inputs.get("format")
            if fmt!="mp4" and not (isinstance(fmt,dict) and fmt.get("format")=="mp4"):
                raise ValueError("SaveVideo cần chọn định dạng MP4.")
    if len(prompt_ids)!=1 or len(save_ids)!=1:
        raise ValueError("Cần đúng một CLIPTextEncode chứa {{PROMPT}} và đúng một SaveVideo MP4.")
    return graph,prompt_ids[0],save_ids[0]

def json_request(path,payload=None):
    if not (path.startswith("/object_info/") or path=="/prompt" or path.startswith("/history/") or (path=="/queue" and payload is None)):
        raise ValueError("Đường dẫn ComfyUI không được hỗ trợ.")
    conn=http.client.HTTPConnection(HOST,PORT,timeout=10)
    try:
        conn.request("GET" if payload is None else "POST",path,body=None if payload is None else json.dumps(payload,ensure_ascii=False).encode("utf-8"),headers={"Content-Type":"application/json","Accept":"application/json"})
        with conn.getresponse() as res:
            if res.status!=200:raise RuntimeError(f"ComfyUI trả HTTP {res.status}; không chuyển sang dịch vụ khác.")
            raw=res.read(MAX_JSON+1)
            if len(raw)>MAX_JSON:raise ValueError("Phản hồi ComfyUI quá lớn.")
            return json.loads(raw)
    except OSError as error:
        raise RuntimeError("Không kết nối được ComfyUI tại 127.0.0.1:8188.") from error
    finally:conn.close()

def preflight(graph,request=json_request):
    for cls in sorted({node["class_type"] for node in graph.values()}):
        response=request("/object_info/"+quote(cls,safe=""))
        info=response.get(cls) if isinstance(response,dict) else None
        mod=info.get("python_module","") if isinstance(info,dict) else ""
        if not isinstance(mod,str) or not (mod=="nodes" or mod.startswith("comfy_extras.")) or info.get("api_node") or info.get("dev_only"):
            raise ValueError(f"Node {cls} thiếu thông tin core cục bộ hoặc là API node; không gửi workflow.")

def extract_output(record,save_id,folder,stem):
    status=record.get("status",{})
    if not isinstance(status,dict):raise ValueError("Trạng thái ComfyUI không hợp lệ.")
    if status.get("status_str")=="error" or status.get("completed") is not True:
        raise RuntimeError("ComfyUI chưa hoàn thành thành công.")
    outputs=record.get("outputs",{})
    data=outputs.get(save_id,{}) if isinstance(outputs,dict) else {}
    if not isinstance(data,dict):raise ValueError("Kết quả SaveVideo không hợp lệ.")
    matches=[]
    for value in data.values():
        if not isinstance(value,list):continue
        for item in value:
            if not isinstance(item,dict):continue
            name=item.get("filename");sub=item.get("subfolder")
            if (isinstance(name,str) and re.fullmatch(re.escape(stem)+r"_[A-Za-z0-9_-]+\.mp4",name,re.I)
                and isinstance(sub,str) and sub.replace("\\","/")==folder and item.get("type")=="output"):
                matches.append((name,folder))
    if len(set(matches))!=1:
        raise ValueError("Không tìm thấy đúng một MP4 của cảnh trong SaveVideo.")
    return matches[0]

def download_output(name,folder,target,cancelled):
    query=urlencode({"filename":name,"subfolder":folder,"type":"output"})
    conn=http.client.HTTPConnection(HOST,PORT,timeout=15)
    try:
        conn.request("GET","/view?"+query)
        with conn.getresponse() as res:
            if res.status!=200:raise RuntimeError(f"Không tải được MP4 (HTTP {res.status}).")
            size=int(res.getheader("Content-Length","0"))
            if size>MAX_VIDEO:raise ValueError("MP4 vượt giới hạn 512 MB.")
            total=0
            with target.open("xb") as file:
                while True:
                    if cancelled.is_set():raise RuntimeError("Đã dừng; tác vụ hiện tại có thể còn chạy trong ComfyUI.")
                    data=res.read(1024*1024)
                    if not data:break
                    total+=len(data)
                    if total>MAX_VIDEO:raise ValueError("MP4 vượt giới hạn 512 MB.")
                    file.write(data)
            if not total or (size and size!=total):raise ValueError("Tệp MP4 chưa tải đủ.")
    finally:conn.close()

def _validate_scene_mp4(path):
    data=probe(path,executable("ffprobe"))
    if "mp4" not in data.get("format",{}).get("format_name","").split(",") or float(data.get("format",{}).get("duration",0))<=0:
        raise ValueError("Tệp tải về không phải MP4 có thời lượng hợp lệ.")
    if not any(s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic") for s in data["streams"]):
        raise ValueError("Tệp tải về không có video.")

def _publish_scene_output(dest,plan,number,name,folder,cancelled,download,*,before_publish=None):
    """Validate downloaded bytes and refuse to replace any numbered source."""
    from production_planner import scan_scene_clips,scene_file_status
    from scene_progress import record_scene_download
    def check_missing():
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        row=scan_scene_clips(dest,len(plan["shots"]))["rows"][number]
        if scene_file_status(row)!="missing":raise ValueError("Cảnh đã có tệp hoặc xung đột; không ghi đè.")
    check_missing()
    stem=f"shot-{number:03}"
    with tempfile.TemporaryDirectory(prefix=".download-",dir=dest) as work:
        tmp=Path(work)/"clip.mp4"
        download(name,folder,tmp,cancelled)
        _validate_scene_mp4(tmp)
        if before_publish is not None:before_publish()
        check_missing()
        path=dest/(stem+".mp4");publish_exclusive(tmp,path)
    record_scene_download(dest,plan,number,cancelled)
    return path


def _observed_queue(queue,pid,save_id,prefix):
    """Only call a job queued/running when its ID AND output namespace match."""
    if not isinstance(queue,dict):return "unknown"
    matches=[]
    for key,label in (("queue_running","running"),("queue_pending","queued")):
        rows=queue.get(key)
        if not isinstance(rows,list):return "unknown"
        for row in rows:
            if not isinstance(row,(list,tuple)) or len(row)<3 or row[1]!=pid:continue
            graph=row[2]
            node=graph.get(save_id) if isinstance(graph,dict) else None
            inputs=node.get("inputs") if isinstance(node,dict) else None
            if (not isinstance(inputs,dict) or node.get("class_type")!="SaveVideo" or inputs.get("filename_prefix")!=prefix):return "unknown"
            matches.append(label)
    return matches[0] if len(matches)==1 else "unknown"


def _terminal_history_matches(record,pid,scope,number):
    """Require the actual history prompt identity, terminal status and no SaveVideo output."""
    if not isinstance(record,dict):return False
    status=record.get("status");row=record.get("prompt");outputs=record.get("outputs")
    if (not isinstance(status,dict) or status.get("status_str")!="error" or status.get("completed") is not False
            or not isinstance(row,(list,tuple)) or len(row)<3 or row[1]!=pid
            or not isinstance(outputs,dict) or outputs.get(scope["saveNode"],{})!={}):return False
    graph=row[2]
    node=graph.get(scope["saveNode"]) if isinstance(graph,dict) else None
    inputs=node.get("inputs") if isinstance(node,dict) else None
    prefix="CreativeStudioLite/"+scope["batchId"]+f"/shot-{number:03}"
    return (isinstance(inputs,dict) and node.get("class_type")=="SaveVideo" and inputs.get("filename_prefix")==prefix)


def _queue_absent(queue,ids):
    """Absence is evidence only with both well-formed queue lists, no matching prompt ID."""
    if not isinstance(queue,dict):return False
    for key in ("queue_running","queue_pending"):
        rows=queue.get(key)
        if not isinstance(rows,list):return False
        for row in rows:
            if not isinstance(row,(list,tuple)) or len(row)<2 or not isinstance(row[1],str) or row[1] in ids:return False
    return True


def verify_failed_scene_jobs(plan,refs,confirmed,cancelled=None,*,request=json_request):
    """Fresh, read-only recheck of all relevant failed attempts immediately before retry."""
    from scene_progress import read_scene_jobs
    if confirmed is not True:raise ValueError("Cần xác nhận kiểm tra ComfyUI cục bộ.")
    if not refs or len(refs)>30:raise ValueError("Số mốc lỗi cần xác minh vượt phạm vi thử lại.")
    cancel=cancelled or threading.Event();snapshots={};ids=set()
    for path,number,pid in refs:
        if cancel.is_set():raise RuntimeError("Đã dừng.")
        if path not in snapshots:snapshots[path]=read_scene_jobs(path,plan)
        scope,jobs=snapshots[path]
        if jobs.get(number)!=("failed",pid) or pid in ids:raise ValueError("Mốc lỗi đã thay đổi hoặc trùng; không thử lại.")
        history=request("/history/"+quote(pid,safe=""))
        record=history.get(pid) if isinstance(history,dict) else None
        if not _terminal_history_matches(record,pid,scope,number):
            raise ValueError(f"Cảnh {number}: máy chủ không còn xác minh lỗi kết thúc; không thử lại.")
        ids.add(pid)
    if cancel.is_set():raise RuntimeError("Đã dừng.")
    if not _queue_absent(request("/queue"),ids):
        raise ValueError("Hàng đợi chưa xác minh được hoặc tác vụ vẫn hiện diện; không thử lại.")
    if cancel.is_set():raise RuntimeError("Đã dừng.")
    if any(read_scene_jobs(path,plan)!=snapshot for path,snapshot in snapshots.items()):
        raise ValueError("Nhật ký thay đổi khi xác minh lỗi; không thử lại.")
    return True


def _reconcile_scene_marker(dest,plan,scope,jobs,number,pid,cancel,request,download):
    """Repair only a missing receipt for a verified, already published result."""
    from scene_progress import read_scene_jobs,record_scene_download,scene_review_clip
    count=scope["count"]
    stem=f"shot-{number:03}"
    path,signature=scene_review_clip(dest,count,number)
    if path.name!=stem+".mp4" or signature[0]>MAX_VIDEO:return "conflict"
    lookup=request("/history/"+quote(pid,safe=""))
    record=lookup.get(pid) if isinstance(lookup,dict) else None
    if not isinstance(record,dict):return "conflict"
    name,sub=extract_output(record,scope["saveNode"],"CreativeStudioLite/"+scope["batchId"],stem)
    with tempfile.TemporaryDirectory(prefix=".download-",dir=dest) as work:
        candidate=Path(work)/"clip.mp4"
        download(name,sub,candidate,cancel)
        _validate_scene_mp4(candidate)
        digest=hashlib.sha256()
        with candidate.open("rb") as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b""):
                if cancel.is_set():raise RuntimeError("Đã dừng.")
                digest.update(chunk)
        if read_scene_jobs(dest,plan)!=(scope,jobs) or scene_review_clip(dest,count,number)!=(path,signature):
            return "conflict"
        record_scene_download(dest,plan,number,cancel,expected_sha256=digest.hexdigest())
    return "verified"


def recover_scene_jobs(plan,folder,confirmed,cancelled=None,*,request=json_request,download=download_output):
    """One explicit read/download pass on the local server. Never POST or retry."""
    from creative_studio_lite import project_path
    from scene_progress import read_scene_jobs,inspect_scene_batch,record_scene_failure
    if confirmed is not True:raise ValueError("Cần xác nhận kiểm tra ComfyUI cục bộ.")
    cancel=cancelled or threading.Event()
    if cancel.is_set():raise RuntimeError("Đã dừng.")
    dest=project_path(Path(folder).expanduser().absolute())
    scope,jobs=read_scene_jobs(dest,plan)
    batch=inspect_scene_batch(dest,plan,cancel)
    result={};queue=None;queue_read=False
    for number,(state,pid) in jobs.items():
        if cancel.is_set():raise RuntimeError("Đã dừng.")
        if number in batch["verified"]:result[number]="verified";continue
        if state in ("acknowledged","failed") and number in batch["unrecorded"]:
            try:result[number]=_reconcile_scene_marker(dest,plan,scope,jobs,number,pid,cancel,request,download)
            except (OSError,ValueError,RuntimeError,http.client.HTTPException):
                if cancel.is_set():raise
                result[number]="conflict"
            continue
        if number not in batch["pending"]:result[number]="conflict";continue
        if state not in ("acknowledged","failed"):result[number]=state;continue
        history=request("/history/"+quote(pid,safe=""))
        record=history.get(pid) if isinstance(history,dict) else None
        status=record.get("status",{}) if isinstance(record,dict) else {}
        namespace="CreativeStudioLite/"+scope["batchId"]
        stem=f"shot-{number:03}"
        if isinstance(status,dict) and status.get("status_str")=="error":
            result[number]="failed"
            if _terminal_history_matches(record,pid,scope,number):
                if cancel.is_set():raise RuntimeError("Đã dừng.")
                queue=request("/queue");queue_read=True
                if _queue_absent(queue,{pid}):
                    if cancel.is_set():raise RuntimeError("Đã dừng.")
                    if read_scene_jobs(dest,plan)!=(scope,jobs):raise ValueError("Nhật ký thay đổi; kiểm tra lại.")
                    record_scene_failure(dest,plan,number,pid)
                    jobs={**jobs,number:("failed",pid)}
                    if read_scene_jobs(dest,plan)!=(scope,jobs):raise ValueError("Nhật ký thay đổi; kiểm tra lại.")
                    result[number]="failed-confirmed"
            continue
        if isinstance(status,dict) and status.get("completed") is True:
            try:name,sub=extract_output(record,scope["saveNode"],namespace,stem)
            except (ValueError,RuntimeError):result[number]="conflict";continue
            def recheck():
                if read_scene_jobs(dest,plan)!=(scope,jobs):raise ValueError("Nhật ký thay đổi; kiểm tra lại.")
            recheck()
            _publish_scene_output(dest,plan,number,name,sub,cancel,download,before_publish=recheck)
            result[number]="downloaded";continue
        if cancel.is_set():raise RuntimeError("Đã dừng.")
        if not queue_read:
            queue=request("/queue");queue_read=True
        result[number]=_observed_queue(queue,pid,scope["saveNode"],namespace+"/"+stem)
    return result


class BatchInterrupted(RuntimeError):
    """Known partial batch output; never infer or retry server-side jobs."""
    def __init__(self,error,folder,completed,selected):
        self.folder=Path(folder)
        self.completed=tuple(completed)
        self.selected=tuple(selected)
        super().__init__(f"{error}\nĐã lưu {len(self.completed)}/{len(self.selected)} cảnh đã chọn tại {self.folder}. Không tự gửi lại.")


class MovieInterrupted(RuntimeError):
    """Known artifacts after the video source was prepared, never a success receipt."""
    def __init__(self,error,source_folder,project,movie,stage,*,checks=(),cancelled=False):
        self.source_folder=Path(source_folder)
        self.project=Path(project) if project is not None else None
        self.movie=Path(movie) if movie is not None else None
        self.stage=stage
        self.checks=tuple(checks)
        self.cancelled=bool(cancelled)
        self.cause=str(error)
        self.recovery_path=None;self.recovery_notice="";self.project_digest=None
        detail=(f"Mở lại dự án {self.project} để sửa và xuất lại." if self.project is not None else
                "Có thể nhập các clip vào trình dựng; chưa lưu dự án.")
        if self.project is not None:detail+=f" Báo cáo kiểm tra (nếu đã hoàn tất): {self.project.parent}."
        if self.movie is not None:detail+=f" MP4 đã lưu tại {self.movie}; chưa nghiệm thu, cần kiểm tra lại."
        super().__init__(f"{error}\nCác clip đã tạo vẫn ở {self.source_folder}. {detail}")


MOVIE_RECOVERY_NAME="movie-interrupted.crecovery.json"
MOVIE_RECOVERY_LIMIT=1_000_000


def movie_project_digest(path):
    """Bounded hash of the exact saved edit project, never its media."""
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError("Dự án phục hồi không còn là tệp cục bộ hợp lệ.")
    with path.open("rb") as handle:data=handle.read(MOVIE_RECOVERY_LIMIT+1)
    if not data or len(data)>MOVIE_RECOVERY_LIMIT:raise ValueError("Dự án phục hồi trống hoặc quá lớn.")
    return hashlib.sha256(data).hexdigest()


def _checked_movie_recovery(value,folder):
    """Strict, historical data only; never resolve or open a referenced media path."""
    from planning_workspace import checked_resume_hint
    from quality_check import MovieCheckEvidence
    keys={"schemaVersion","kind","projectSha256","sourceFolder","movie","stage","cancelled","cause","checks"}
    if (not isinstance(value,dict) or set(value)!=keys or type(value["schemaVersion"]) is not int or
        value["schemaVersion"]!=1 or value["kind"]!="creative-studio-movie-interrupted" or
        value["stage"] not in ("before","render","after") or type(value["cancelled"]) is not bool or
        not isinstance(value["projectSha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",value["projectSha256"])):
        raise ValueError("Nhật ký phục hồi dựng phim không hợp lệ.")
    def checked_text(text,limit):
        if not isinstance(text,str) or len(text)>limit or any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in text):
            raise ValueError("Nội dung nhật ký phục hồi không hợp lệ.")
        return text
    source=checked_resume_hint(value["sourceFolder"])
    movie=checked_resume_hint(value["movie"])
    if source is None or (movie is not None and Path(movie).suffix.lower()!=".mp4") or (value["stage"]=="after")!=(movie is not None):
        raise ValueError("Đường dẫn hoặc giai đoạn phục hồi không khớp.")
    rows=value["checks"];checks=[];seen=[]
    if not isinstance(rows,list) or len(rows)>2:raise ValueError("Danh sách kiểm tra phục hồi không hợp lệ.")
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={"phase","summary","issues","reportSaved","suggestedTransitionMs"} or
            row["phase"] not in ("before","after") or row["phase"] in seen or
            (row["phase"]=="after" and (seen!=["before"] or value["stage"]!="after")) or
            type(row["reportSaved"]) is not bool or not isinstance(row["issues"],list) or len(row["issues"])>1000):
            raise ValueError("Dấu kiểm tra phục hồi không hợp lệ.")
        seen.append(row["phase"]);issues=[]
        for issue in row["issues"]:
            if (not isinstance(issue,list) or len(issue)!=3 or issue[0] not in ("info","warning","error")):
                raise ValueError("Chi tiết kiểm tra phục hồi không hợp lệ.")
            issues.append((issue[0],checked_text(issue[1],100),checked_text(issue[2],20000)))
        suggestion=row["suggestedTransitionMs"]
        if suggestion is not None and (type(suggestion) is not int or suggestion not in (0,200,300,500) or row["phase"]!="before"):
            raise ValueError("Gợi ý chuyển cảnh phục hồi không hợp lệ.")
        path=folder/("quality-"+row["phase"]+".txt") if row["reportSaved"] else None
        checks.append(MovieCheckEvidence(row["phase"],checked_text(row["summary"],20000),tuple(issues),path,suggestion))
    failure=MovieInterrupted(checked_text(value["cause"],100000),Path(source),folder/"film.cstudio.json",
        Path(movie) if movie is not None else None,value["stage"],checks=checks,cancelled=value["cancelled"])
    failure.project_digest=value["projectSha256"]
    return failure


def save_movie_recovery(failure,project_digest):
    """Publish one local diagnostic snapshot beside an already-saved project."""
    if failure.project is None or failure.project.name!="film.cstudio.json":raise ValueError("Chưa có dự án để lưu nhật ký.")
    folder=failure.project.parent;dest=folder/MOVIE_RECOVERY_NAME
    rows=[]
    for check in failure.checks:
        if check.path is not None and check.path!=folder/("quality-"+check.phase+".txt"):
            raise ValueError("Đường dẫn báo cáo không khớp dự án.")
        rows.append({"phase":check.phase,"summary":check.summary,"issues":[list(i) for i in check.issues],
                     "reportSaved":check.path is not None,"suggestedTransitionMs":check.suggested_transition_ms})
    value={"schemaVersion":1,"kind":"creative-studio-movie-interrupted","projectSha256":project_digest,
           "sourceFolder":str(failure.source_folder),"movie":str(failure.movie) if failure.movie is not None else None,
           "stage":failure.stage,"cancelled":failure.cancelled,"cause":failure.cause,"checks":rows}
    _checked_movie_recovery(value,folder)
    data=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
    if len(data)>MOVIE_RECOVERY_LIMIT:raise ValueError("Nhật ký phục hồi quá lớn.")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Nhật ký phục hồi đã có; không ghi đè.")
    with tempfile.TemporaryDirectory(prefix=".movie-recovery-",dir=folder) as temp:
        draft=Path(temp)/"journal.json";draft.write_bytes(data);publish_exclusive(draft,dest)
    return dest


def load_movie_recovery(path):
    """Load only the selected journal; referenced files remain unverified."""
    from creative_studio_lite import project_path,strict_project_json
    raw=Path(path).expanduser().absolute()
    if raw.name!=MOVIE_RECOVERY_NAME or raw.is_symlink():raise ValueError("Chọn đúng nhật ký movie-interrupted.crecovery.json.")
    path=project_path(raw)
    if not path.is_file():raise ValueError("Nhật ký phục hồi không phải tệp.")
    with path.open("rb") as handle:data=handle.read(MOVIE_RECOVERY_LIMIT+1)
    if len(data)>MOVIE_RECOVERY_LIMIT:raise ValueError("Nhật ký phục hồi quá lớn.")
    try:value=strict_project_json(data.decode("utf-8-sig"))
    except (UnicodeError,json.JSONDecodeError) as error:raise ValueError("Nhật ký phục hồi không phải JSON UTF-8 hợp lệ.") from error
    result=_checked_movie_recovery(value,path.parent)
    result.recovery_path=path
    return result


def verify_movie_recovery_project(failure):
    """Only on explicit Open; stale or missing project is not the previous draft."""
    return make_movie_recovery_project_guard(failure).verify()


MOVIE_RUN_NAME="movie-run.crecovery.json"
MOVIE_RUN_STAGES=("prepared","encoded","reviewed")


def _run_marker_path(folder,stage):
    return folder/("movie-"+stage+".crecovery.json")


def _read_run_marker(path):
    from creative_studio_lite import strict_project_json
    if path.is_symlink() or not path.is_file():raise ValueError("Mốc dựng phim không phải tệp cục bộ hợp lệ.")
    with path.open("rb") as f:raw=f.read(16385)
    if len(raw)>16384:raise ValueError("Mốc dựng phim quá lớn.")
    return strict_project_json(raw.decode("utf-8-sig"))


def _write_run_marker(path,value):
    import os
    with tempfile.TemporaryDirectory(prefix=".movie-stage-",dir=path.parent) as temp:
        draft=Path(temp)/"stage.json"
        with draft.open("w",encoding="utf-8",newline="\n") as f:
            json.dump(value,f,ensure_ascii=False,allow_nan=False);f.flush();os.fsync(f.fileno())
        publish_exclusive(draft,path)
    # On a filesystem supporting directory fsync, flush the new directory entry.
    if os.name!="nt":
        try:
            fd=os.open(path.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        except OSError:pass


def _movie_run_identity(path):
    from creative_studio_lite import project_path,input_stat_signature,sample_input_digest
    path=Path(path)
    if path.is_symlink() or not path.is_file() or project_path(path)!=path:
        raise ValueError("MP4 không phải tệp cục bộ hợp lệ.")
    stat=input_stat_signature(path.stat())
    if not stat[0]:raise ValueError("MP4 trống.")
    digest=sample_input_digest(path,stat[0])
    if input_stat_signature(path.stat())!=stat:raise ValueError("MP4 thay đổi trong lúc kiểm tra.")
    return [*stat,digest]


def load_movie_run(path):
    """Read only fixed local stage markers; no project/media reads."""
    import os
    from creative_studio_lite import project_path
    from planning_workspace import checked_resume_hint
    raw=Path(path).expanduser().absolute()
    if raw.name!=MOVIE_RUN_NAME or raw.is_symlink():raise ValueError("Chọn movie-run.crecovery.json.")
    path=project_path(raw);root=_read_run_marker(path)
    common={"version","runId","projectSha256","stage"}
    def valid_digest(value):return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{64}",value) is not None
    if (not isinstance(root,dict) or set(root)!=common|{"output"} or type(root["version"]) is not int or
        root["version"]!=1 or root["stage"]!="saved" or not isinstance(root["runId"],str) or
        not re.fullmatch(r"[a-f0-9]{32}",root["runId"]) or not valid_digest(root["projectSha256"])):
        raise ValueError("Mốc lưu dự án dựng phim không hợp lệ.")
    output=checked_resume_hint(root["output"])
    if output is None or Path(output).suffix.lower()!=".mp4":raise ValueError("Đường dẫn MP4 không hợp lệ.")
    stage="saved";identity=None;warnings=None;proof=None;missing=False
    for name in MOVIE_RUN_STAGES:
        marker=_run_marker_path(path.parent,name)
        if not os.path.lexists(marker):missing=True;continue
        row=_read_run_marker(marker)
        extra={"prepared":set(),"encoded":{"movieIdentity"},"reviewed":{"movieIdentity","warnings"}}[name]
        version=row.get("version") if isinstance(row,dict) else None
        if name=="prepared" and version==2:extra={"sourceProof"}
        if (missing or not isinstance(row,dict) or set(row)!=common|extra or type(row["version"]) is not int or
            row["version"] not in ((1,2) if name=="prepared" else (1,)) or row["stage"]!=name or row["runId"]!=root["runId"] or row["projectSha256"]!=root["projectSha256"]):
            raise ValueError("Chuỗi mốc dựng phim thiếu hoặc không khớp.")
        if name=="prepared" and version==2:
            from creative_studio_lite import _checked_source_proof
            proof=_checked_source_proof(row["sourceProof"])
        if name=="encoded":
            identity=row["movieIdentity"]
            if (not isinstance(identity,list) or len(identity)!=6 or any(type(v) is not int for v in identity[:5]) or
                identity[0]<=0 or not valid_digest(identity[-1])):raise ValueError("Dấu vân tay MP4 không hợp lệ.")
        if name=="reviewed":
            warnings=row["warnings"]
            if row["movieIdentity"]!=identity or type(warnings) is not int or not 0<=warnings<=100000:
                raise ValueError("Mốc kiểm tra MP4 không khớp.")
        stage=name
    return {"path":path,"project":path.parent/"film.cstudio.json","output":Path(output),"stage":stage,
            "projectSha256":root["projectSha256"],"runId":root["runId"],"movieIdentity":identity,"warnings":warnings,"sourceProof":proof}


def begin_movie_run(project,output,digest):
    import os
    from planning_workspace import checked_resume_hint
    if project.name!="film.cstudio.json" or movie_project_digest(project)!=digest:
        raise ValueError("Dự án đã lưu không khớp.")
    target=checked_resume_hint(str(output))
    if target is None or Path(target).suffix.lower()!=".mp4" or os.path.lexists(output):
        raise ValueError("Đích MP4 không hợp lệ hoặc đã tồn tại.")
    path=project.parent/MOVIE_RUN_NAME
    _write_run_marker(path,{"version":1,"runId":uuid.uuid4().hex,"projectSha256":digest,"stage":"saved","output":target})
    return path


def record_movie_run_stage(path,stage,*,movie=None,warnings=None,source_guard=None,cancelled=None):
    """Record actual milestones, never infer them from an existing filename."""
    import os
    state=load_movie_run(path)
    expected={"prepared":"saved","encoded":"prepared","reviewed":"encoded"}
    if stage not in expected or state["stage"]!=expected[stage] or movie_project_digest(state["project"])!=state["projectSha256"]:
        raise ValueError("Mốc dựng phim hoặc dự án không còn khớp.")
    row={"version":1,"runId":state["runId"],"projectSha256":state["projectSha256"],"stage":stage}
    if stage=="prepared":
        if os.path.lexists(state["output"]):raise ValueError("MP4 xuất hiện trước khi dựng.")
        if source_guard is not None:
            from creative_studio_lite import load_edit_project,command_source_proof,verify_command_inputs
            proof=command_source_proof(source_guard)
            verify_command_inputs(load_edit_project(state["project"]),source_guard,cancelled)
            if movie_project_digest(state["project"])!=state["projectSha256"] or os.path.lexists(state["output"]):
                raise ValueError("Dự án hoặc MP4 thay đổi khi ghi dấu nguồn.")
            row.update(version=2,sourceProof=proof)
    else:
        if movie is None or Path(movie)!=state["output"]:raise ValueError("MP4 không khớp đích dựng.")
        row["movieIdentity"]=_movie_run_identity(movie)
        if stage=="reviewed":
            if row["movieIdentity"]!=state["movieIdentity"] or type(warnings) is not int or not 0<=warnings<=100000:
                raise ValueError("MP4 đã thay đổi hoặc chưa có kết quả kiểm tra.")
            row["warnings"]=warnings
    _write_run_marker(_run_marker_path(path.parent,stage),row)


def movie_run_text(state):
    labels={"saved":"Đã lưu dự án; chưa ghi nhận kiểm tra trước dựng.",
            "prepared":"Đã kiểm tra nguồn; chưa ghi nhận xuất MP4.",
            "encoded":"Đã ghi nhận xuất MP4; chưa có mốc kiểm tra đạt.",
            "reviewed":f"Đã ghi nhận kiểm tra kỹ thuật đạt, {state['warnings']} cảnh báo."}
    return labels[state["stage"]]+"\n\nDự án: "+str(state["project"])+"\nMP4 dự kiến: "+str(state["output"])+("\n\nCó dấu SHA-256 toàn bộ nguồn; chưa đối chiếu hiện tại." if state.get("sourceProof") else "\n\nChưa có dấu SHA-256 toàn bộ nguồn.")+(
        "\n\nĐây là mốc lịch sử, không xác nhận tệp hiện còn nguyên, không chứng minh tác vụ đã dừng. "
        "Kiểm tra MP4 hiện có trước khi dựng lại; không ghi đè hay tự gửi AI. Kiểm tra kỹ thuật không thay thế xem thử phim.")


def verify_movie_run_project(state):
    return make_movie_recovery_project_guard(state).verify()



@dataclass(frozen=True)
class MovieRecoveryCandidate:
    """A read-only, session-local snapshot of a validated journal."""
    path: Path
    kind: str
    stage: str
    evidence: tuple = field(repr=False)


def _inspect_recent_movie_recovery(path):
    from creative_studio_lite import project_path
    # History was canonical when saved. Do not follow newly redirected folders
    # or journal links to discover unrelated files.
    path=Path(path)
    if project_path(path.parent)!=path.parent or path.is_symlink() or project_path(path)!=path:
        raise ValueError("Đường dẫn nhật ký đã đổi hoặc là liên kết.")
    if path.name==MOVIE_RUN_NAME:value=load_movie_run(path)
    elif path.name==MOVIE_RECOVERY_NAME:value=load_movie_recovery(path)
    else:raise ValueError("Không phải tên nhật ký hậu kỳ đã hỗ trợ.")
    return _movie_recovery_snapshot(path,value),value


def _movie_recovery_snapshot(path,value):
    """Freeze all validated semantic fields shown in the journal."""
    if isinstance(value,MovieInterrupted):
        evidence=(value.project,value.source_folder,value.movie,value.project_digest,
                  value.cancelled,value.cause,value.checks)
        return MovieRecoveryCandidate(path,"interrupted",value.stage,evidence)
    evidence=(value["project"],value["output"],value["projectSha256"],value["runId"],
              tuple(value["movieIdentity"] or ()),value["warnings"],value.get("sourceProof"))
    return MovieRecoveryCandidate(path,"run",value["stage"],evidence)


def recent_movie_recoveries(history,cancelled=None):
    """Discover only known journal names beside the latest 15 history entries.

    The history order is last opened/saved project, not inferred render time.
    No project, media or report contents are opened and no history is changed.
    """
    from creative_studio_lite import load_recent_projects,project_path
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng tìm nhật ký hậu kỳ.")
    stop()
    projects=load_recent_projects(history)
    candidates=[];unavailable=0;invalid=0
    for project in projects:
        stop()
        if project.name!="film.cstudio.json":continue
        folder=project.parent
        try:
            if project_path(folder)!=folder or not folder.is_dir():
                unavailable+=1;continue
        except (OSError,ValueError,TypeError,RuntimeError):
            unavailable+=1;continue
        # Both forms may coexist: the interruption explains the error, and the
        # run markers show durable stages. Do not merge or prefer one as truth.
        for name in (MOVIE_RECOVERY_NAME,MOVIE_RUN_NAME):
            stop()
            path=folder/name
            try:path.lstat()
            except FileNotFoundError:continue
            except OSError:
                invalid+=1;continue
            try:
                entry,_=_inspect_recent_movie_recovery(path)
            except (OSError,ValueError,TypeError,RuntimeError):
                invalid+=1;continue
            candidates.append(entry)
    stop()
    return tuple(candidates),invalid,unavailable


def reopen_recent_movie_recovery(candidate):
    """Reject changed/deleted/corrupt evidence between listing and selection."""
    if not isinstance(candidate,MovieRecoveryCandidate):raise ValueError("Chưa chọn nhật ký hợp lệ.")
    try:current,value=_inspect_recent_movie_recovery(candidate.path)
    except (OSError,ValueError,TypeError,RuntimeError) as error:
        raise ValueError("Nhật ký không còn đọc được; mở lại danh sách: "+str(error)) from error
    if current!=candidate:
        raise ValueError("Nhật ký đã thay đổi sau khi tìm; mở lại danh sách để xem mốc mới.")
    return value


def movie_recovery_candidate_label(candidate):
    labels={"run":{"saved":"Đã lưu dự án","prepared":"Qua kiểm tra trước dựng",
                   "encoded":"Đã ghi MP4, chưa có mốc đạt","reviewed":"Đã ghi nhận kiểm tra kỹ thuật đạt"},
            "interrupted":{"before":"Dừng trước dựng","render":"Dừng khi dựng","after":"Dừng sau xuất"}}
    return ("Mốc dựng · " if candidate.kind=="run" else "Lần dừng · ")+labels[candidate.kind][candidate.stage]


@dataclass(frozen=True)
class MovieRecoveryProjectGuard:
    """Bind a displayed recovery snapshot to its exact saved project bytes.

    This is not a render permit or an assertion about old source media.
    """
    project: Path
    digest: str
    output_recorded: bool
    journal: MovieRecoveryCandidate | None = field(repr=False)

    def verify(self):
        from creative_studio_lite import project_path
        if self.journal is not None:reopen_recent_movie_recovery(self.journal)
        try:
            if project_path(self.project.parent)!=self.project.parent:
                raise ValueError("Thư mục dự án đã đổi hoặc là liên kết.")
            actual=movie_project_digest(self.project)
        except (OSError,ValueError,TypeError,RuntimeError) as error:
            raise ValueError("Dự án phục hồi không còn đọc được; mở riêng để kiểm tra: "+str(error)) from error
        if actual!=self.digest:
            raise ValueError("Dự án đã thay đổi sau khi ghi nhật ký; mở riêng bằng Mở dự án và kiểm tra lại.")
        if self.journal is not None:reopen_recent_movie_recovery(self.journal)
        return self.project


def make_movie_recovery_project_guard(value):
    """Create an inert guard from already-displayed evidence, with no file reads."""
    from creative_studio_lite import recent_project_reference
    if isinstance(value,MovieInterrupted):
        project=value.project;digest=value.project_digest
        path=value.recovery_path
        expected_name=MOVIE_RECOVERY_NAME
        output_recorded=value.stage=="after" and value.movie is not None
    elif isinstance(value,dict):
        project=value["project"];digest=value["projectSha256"]
        path=value["path"];expected_name=MOVIE_RUN_NAME
        output_recorded=value["stage"] in ("encoded","reviewed")
    else:raise ValueError("Chưa có bằng chứng phục hồi hợp lệ.")
    if project is None or not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("Chưa có dấu SHA-256 của dự án đã lưu. Có thể mở dự án riêng để kiểm tra, không gán cho lần dựng này.")
    project=recent_project_reference(project)
    if project.name!="film.cstudio.json":raise ValueError("Dự án không khớp tên bản phục hồi.")
    journal=None
    if path is not None:
        path=Path(path)
        if path.parent!=project.parent or path.name!=expected_name:
            raise ValueError("Nhật ký không khớp dự án.")
        journal=_movie_recovery_snapshot(path,value)
    return MovieRecoveryProjectGuard(project,digest,output_recorded,journal)



@dataclass(frozen=True)
class MovieRecoveryTransition:
    """One current, measured timing proposal bound to journal and source identity."""
    guard: MovieRecoveryProjectGuard
    manifest: tuple = field(repr=False)
    before_ms: int
    after_ms: int
    before_check: object = field(repr=False)

    def verify(self):
        from creative_studio_lite import load_edit_project,approved_transition_update
        path=self.guard.verify()
        current=load_edit_project(path)
        if current.transition_ms!=self.before_ms:
            raise ValueError("Chuyển cảnh gốc đã thay đổi; kiểm tra lại.")
        approved_transition_update(current,current,dict(self.manifest),self.after_ms)
        self.guard.verify()
        return current

    def new_path(self):
        return self.guard.project.parent/f"film-repair-{self.after_ms}ms-{uuid.uuid4().hex[:12]}.cstudio.json"



# A separate historical receipt: no media paths imported from JSON, no render
# permission and no automatic training. Bound to same-folder project names.
_REPAIR_RECEIPT_PATTERN=r"film-repair-(0|200|300|500)ms-[a-f0-9]{12}\.crepair\.json"

def _repair_json_digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()


def _repair_manifest_digest(manifest):
    rows=[[str(raw),str(value[0]),*value[1:]] for raw,value in sorted(manifest.items(),key=lambda item:str(item[0]))]
    return _repair_json_digest(rows)


@dataclass(frozen=True)
class MovieRepairReceipt:
    path: Path
    original_digest: str
    repaired_digest: str
    source_digest: str
    comparison: object

    @property
    def original(self):return self.path.parent/"film.cstudio.json"

    @property
    def repaired(self):return self.path.with_name(self.path.name.removesuffix(".crepair.json")+".cstudio.json")


def _repair_snapshot_json(snapshot):
    return {"findings":[list(row) for row in snapshot.findings],"duration":snapshot.duration,"encoder":snapshot.encoder}


def _repair_receipt_payload(receipt):
    value=receipt.comparison
    return {"schemaVersion":1,"kind":"creative-studio-repair-receipt","repairName":receipt.repaired.name,
            "originalSha256":receipt.original_digest,"repairSha256":receipt.repaired_digest,
            "sourceManifestSha256":receipt.source_digest,"beforeMs":value.before_ms,"afterMs":value.after_ms,
            "before":_repair_snapshot_json(value.before),"after":_repair_snapshot_json(value.after)}


def _checked_repair_receipt(value,path):
    import math
    from quality_check import RecoveryTechnicalSnapshot,RecoveryRepairComparison,TIMING_REPAIR_ERRORS
    keys={"schemaVersion","kind","repairName","originalSha256","repairSha256","sourceManifestSha256","beforeMs","afterMs","before","after"}
    match=re.fullmatch(_REPAIR_RECEIPT_PATTERN,path.name)
    if (match is None or not isinstance(value,dict) or set(value)!=keys or type(value["schemaVersion"]) is not int
            or value["schemaVersion"]!=1 or value["kind"]!="creative-studio-repair-receipt"
            or value["repairName"]!=path.name.removesuffix(".crepair.json")+".cstudio.json"
            or type(value["beforeMs"]) is not int or type(value["afterMs"]) is not int
            or value["beforeMs"] not in (0,200,300,500) or value["afterMs"]!=int(match.group(1))
            or value["afterMs"]>=value["beforeMs"]):
        raise ValueError("Định dạng hồ sơ bản sửa không hợp lệ.")
    for key in ("originalSha256","repairSha256","sourceManifestSha256"):
        if not isinstance(value[key],str) or not re.fullmatch(r"[a-f0-9]{64}",value[key]):
            raise ValueError("Dấu xác minh hồ sơ không hợp lệ.")
    def snapshot(row):
        if not isinstance(row,dict) or set(row)!={"findings","duration","encoder"}:
            raise ValueError("Ảnh chụp kiểm tra không hợp lệ.")
        duration=row["duration"]
        if duration is not None and (type(duration) not in (int,float) or not 0<duration<=1e12 or not math.isfinite(duration)):
            raise ValueError("Thời lượng hồ sơ không hợp lệ.")
        if row["encoder"] not in ("Không đạt","Đã chạy thử đạt","Chưa ghi nhận chạy thử"):
            raise ValueError("Trạng thái bộ mã hóa không hợp lệ.")
        findings=row["findings"]
        if not isinstance(findings,list) or len(findings)>1000:raise ValueError("Số mục hồ sơ không hợp lệ.")
        def valid_text(text,limit):
            return isinstance(text,str) and 0<len(text)<=limit and not any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in text)
        for item in findings:
            if (not isinstance(item,list) or len(item)!=3 or item[0] not in ("error","warning")
                    or not valid_text(item[1],100) or not valid_text(item[2],20000)):
                raise ValueError("Chi tiết kiểm tra không hợp lệ.")
        return RecoveryTechnicalSnapshot(tuple(tuple(item) for item in findings),duration,row["encoder"])
    before,after=snapshot(value["before"]),snapshot(value["after"])
    if (after.counts()[0] or after.encoder!="Đã chạy thử đạt"
        or not any(code in TIMING_REPAIR_ERRORS|{"voice_trim"} for _,code,_ in before.findings)
        or any(level=="error" and code not in TIMING_REPAIR_ERRORS for level,code,_ in before.findings)):
        raise ValueError("Hồ sơ chưa có bằng chứng sửa thời lượng và kiểm tra lại đạt.")
    return MovieRepairReceipt(path,value["originalSha256"],value["repairSha256"],value["sourceManifestSha256"],
        RecoveryRepairComparison(value["beforeMs"],value["afterMs"],before,after,"saved"))


def load_movie_repair_receipt(path):
    """Read only the selected bounded JSON; never open its project or sources."""
    from creative_studio_lite import project_path,strict_project_json
    raw=Path(path).expanduser().absolute()
    if not re.fullmatch(_REPAIR_RECEIPT_PATTERN,raw.name) or raw.is_symlink():raise ValueError("Chọn hồ sơ bản sửa .crepair.json.")
    path=project_path(raw)
    if not path.is_file():raise ValueError("Hồ sơ không phải tệp cục bộ.")
    with path.open("rb") as handle:data=handle.read(MOVIE_RECOVERY_LIMIT+1)
    if len(data)>MOVIE_RECOVERY_LIMIT:raise ValueError("Hồ sơ bản sửa quá lớn.")
    try:value=strict_project_json(data.decode("utf-8-sig"))
    except (UnicodeError,json.JSONDecodeError) as error:raise ValueError("Hồ sơ JSON không hợp lệ.") from error
    if not isinstance(value,dict) or set(value)!={"payload","payloadSha256"}:
        raise ValueError("Hồ sơ bản sửa không hợp lệ.")
    receipt=_checked_repair_receipt(value["payload"],path)
    if value["payloadSha256"]!=_repair_json_digest(value["payload"]):raise ValueError("Checksum hồ sơ không khớp.")
    return receipt


def _verify_movie_repair_files(receipt):
    from dataclasses import replace
    from creative_studio_lite import project_path,load_edit_project,command_input_manifest
    if project_path(receipt.path.parent)!=receipt.path.parent:raise ValueError("Thư mục hồ sơ đã đổi.")
    def check_bytes():
        if movie_project_digest(receipt.original)!=receipt.original_digest or movie_project_digest(receipt.repaired)!=receipt.repaired_digest:
            raise ValueError("Dự án gốc hoặc bản sửa đã thay đổi.")
    check_bytes()
    original,repaired=load_edit_project(receipt.original),load_edit_project(receipt.repaired)
    if original.transition_ms!=receipt.comparison.before_ms or repaired!=replace(original,transition_ms=receipt.comparison.after_ms):
        raise ValueError("Bản sửa không còn khớp thay đổi chuyển cảnh đã ghi.")
    if any(_repair_manifest_digest(command_input_manifest(project))!=receipt.source_digest for project in (original,repaired)):
        raise ValueError("Nguồn đã thay đổi hoặc không còn khớp dấu lấy mẫu.")
    check_bytes()


def save_movie_repair_receipt(proposal,saved,comparison,confirmed,cancelled=None):
    """Publish one bounded receipt after explicit consent, never overwrite."""
    import os
    from dataclasses import replace
    from creative_studio_lite import load_edit_project
    if confirmed is not True:raise ValueError("Cần xác nhận lưu hồ sơ bản sửa.")
    if not isinstance(proposal,MovieRecoveryTransition):raise ValueError("Chưa có gợi ý phục hồi hợp lệ.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng lưu hồ sơ.")
    stop()
    saved=Path(saved)
    if saved.parent!=proposal.guard.project.parent or comparison.state!="saved" or (comparison.before_ms,comparison.after_ms,comparison.before)!=(proposal.before_ms,proposal.after_ms,proposal.before_check):
        raise ValueError("Hồ sơ không khớp gợi ý đã xác minh.")
    if load_edit_project(saved)!=replace(proposal.verify(),transition_ms=proposal.after_ms):raise ValueError("Bản sửa đã đổi.")
    path=saved.with_name(saved.name.removesuffix(".cstudio.json")+".crepair.json")
    receipt=MovieRepairReceipt(path,proposal.guard.digest,movie_project_digest(saved),_repair_manifest_digest(dict(proposal.manifest)),comparison)
    payload=_repair_receipt_payload(receipt);_checked_repair_receipt(payload,path)
    data=(json.dumps({"payload":payload,"payloadSha256":_repair_json_digest(payload)},ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
    if len(data)>MOVIE_RECOVERY_LIMIT:raise ValueError("Hồ sơ bản sửa quá lớn.")
    if path.exists() or path.is_symlink():raise FileExistsError("Hồ sơ đã tồn tại; không ghi đè.")
    with tempfile.TemporaryDirectory(prefix=".movie-repair-",dir=path.parent) as temp:
        draft=Path(temp)/"receipt.json"
        with draft.open("wb") as handle:handle.write(data);handle.flush();os.fsync(handle.fileno())
        stop();proposal.verify();_verify_movie_repair_files(receipt);stop()
        publish_exclusive(draft,path)
    return receipt


def review_movie_repair_receipt(receipt,cancelled=None):
    """Explicit local verification; old observations remain historical."""
    from dataclasses import replace
    from quality_check import Report
    if not isinstance(receipt,MovieRepairReceipt):raise ValueError("Chưa chọn hồ sơ hợp lệ.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng đối chiếu hồ sơ.")
    stop()
    if load_movie_repair_receipt(receipt.path)!=receipt:raise ValueError("Hồ sơ đã đổi sau khi chọn.")
    report=Report("Hồ sơ bản sửa · kết quả lịch sử",recovery_comparison=receipt.comparison,
                  recovery_receipt_path=receipt.path,recovery_historical=True)
    try:_verify_movie_repair_files(receipt)
    except (OSError,ValueError,TypeError,RuntimeError) as error:
        report.recovery_comparison=replace(receipt.comparison,state="unverified")
        report.add("error","repair_copy_unverified","Không còn xác minh được dữ liệu hiện tại: "+str(error))
    else:report.add("info","repair_receipt_matched","Dấu hai dự án và nguồn lấy mẫu còn khớp. Chưa chạy lại FFprobe/H.264 hoặc nghiệm thu phim.")
    stop()
    if load_movie_repair_receipt(receipt.path)!=receipt:raise ValueError("Hồ sơ đã thay đổi trong lúc đối chiếu.")
    return report


def save_movie_recovery_transition_copy(proposal,dest,confirmed,cancelled=None):
    """Recheck the changed draft, then exclusively save a new sibling project.

    No media copy, render, history, editor state, or original journal change.
    A failed second preflight leaves no new project.
    """
    from dataclasses import replace
    from creative_studio_lite import audit_command_plan,save_edit_project,load_edit_project,verify_command_inputs
    from quality_check import RecoveryTechnicalSnapshot,RecoveryRepairComparison
    if confirmed is not True:raise ValueError("Cần xác nhận tạo bản sửa mới.")
    if not isinstance(proposal,MovieRecoveryTransition) or not isinstance(proposal.before_check,RecoveryTechnicalSnapshot):raise ValueError("Chưa có gợi ý chuyển cảnh hợp lệ và kết quả kiểm tra gốc.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng tạo bản sửa.")
    stop()
    dest=Path(dest)
    if dest.parent!=proposal.guard.project.parent or not re.fullmatch(r"film-repair-[0-9]+ms-[a-f0-9]{12}\.cstudio\.json",dest.name):
        raise ValueError("Chỉ lưu bản sửa tên mới cạnh dự án gốc.")
    if not dest.name.startswith(f"film-repair-{proposal.after_ms}ms-"):raise ValueError("Tên bản sửa không khớp gợi ý.")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Bản sửa đã tồn tại; không ghi đè.")
    original=proposal.verify();stop()
    proposed=replace(original,transition_ms=proposal.after_ms)
    def verify_current():
        stop()
        if proposal.verify()!=original:raise ValueError("Dự án hoặc nguồn đã thay đổi; kiểm tra lại.")
        stop()
    report=audit_command_plan(proposed,cancel)
    verify_current()
    report.recovery_phase="source"
    report.recovery_transition=None
    report.suggested_transition_ms=None
    blocked=bool(report.counts()["error"])
    comparison=RecoveryRepairComparison(proposal.before_ms,proposal.after_ms,proposal.before_check,
        RecoveryTechnicalSnapshot.capture(report,len(proposed.clips)),"blocked" if blocked else "saved")
    report.recovery_comparison=comparison
    if blocked:
        report.add("info","repair_not_saved","Bản sửa vẫn có lỗi kỹ thuật; chưa lưu tệp nào. Giữ nguyên dự án gốc.")
        return report
    saved=save_edit_project(dest,proposed,before_publish=verify_current)
    report.recovery_copy_path=saved
    # Publication is exclusive. Never delete or overwrite even if subsequent
    # verification fails: report the actual saved path and require a fresh audit.
    report.add("info","repair_saved",f"Đã lưu bản dự án mới: {saved}. Chỉ đổi chuyển cảnh {proposal.before_ms/1000:g}s → {proposal.after_ms/1000:g}s.")
    try:
        if proposal.verify()!=original or load_edit_project(saved)!=proposed:
            raise ValueError("Bản sửa hoặc dữ liệu gốc đã thay đổi.")
        verify_command_inputs(proposed,dict(proposal.manifest))
    except (OSError,ValueError,TypeError,RuntimeError) as error:
        report.recovery_comparison=replace(comparison,state="unverified")
        report.add("error","repair_copy_unverified","Đã lưu bản mới nhưng chưa xác minh được sau lưu: "+str(error)+". Không sử dụng kết quả kiểm tra này; mở bản mới và kiểm tra lại.")
    else:
        report.add("info","repair_verified","Đã đọc lại bản sửa và đối chiếu nguồn. Bản gốc không bị sửa. Có thể quay lại bản gốc bằng Mở dự án; chưa dựng hoặc nghiệm thu phim.")
        try:receipt=save_movie_repair_receipt(proposal,saved,comparison,True,cancel)
        except (OSError,ValueError,TypeError,RuntimeError) as error:
            report.add("warning","repair_receipt_not_saved","Bản dự án mới đã lưu, chưa ghi được hồ sơ bản sửa: "+str(error))
            # A filesystem/state change while writing the receipt may also
            # invalidate the previously checked comparison.
            try:verify_command_inputs(proposed,dict(proposal.manifest));proposal.verify()
            except (OSError,ValueError,TypeError,RuntimeError):
                report.recovery_comparison=replace(comparison,state="unverified")
                report.add("error","repair_copy_unverified","Dữ liệu thay đổi khi lưu hồ sơ; cần kiểm tra lại bản mới.")
            else:
                try:
                    if load_edit_project(saved)!=proposed:raise ValueError("Bản sửa đã đổi.")
                except (OSError,ValueError,TypeError,RuntimeError):
                    report.recovery_comparison=replace(comparison,state="unverified")
                    report.add("error","repair_copy_unverified","Bản sửa thay đổi khi lưu hồ sơ; cần kiểm tra lại.")
        else:
            report.recovery_receipt_path=receipt.path
            try:
                if load_movie_repair_receipt(receipt.path)!=receipt:raise ValueError("Hồ sơ đã đổi.")
                _verify_movie_repair_files(receipt);proposal.verify()
            except (OSError,ValueError,TypeError,RuntimeError) as error:
                report.recovery_comparison=replace(comparison,state="unverified")
                report.add("error","repair_copy_unverified","Đã ghi hồ sơ nhưng chưa xác minh được sau lưu: "+str(error))
            else:report.add("info","repair_receipt_saved",f"Đã lưu hồ sơ kiểm tra lịch sử: {receipt.path}. Không dùng làm lệnh dựng hoặc tự học.")
    return report


def movie_run_source_evidence(state):
    from creative_studio_lite import SavedSourceEvidence
    proof=state.get("sourceProof")
    return SavedSourceEvidence("recorded",proof) if proof else SavedSourceEvidence("missing" if state["stage"]=="saved" else "legacy")


def movie_recovery_source_evidence(guard):
    """Use only the bound run, or a matching sibling journal for an interrupted run."""
    from creative_studio_lite import SavedSourceEvidence
    import os
    if guard.journal is not None and guard.journal.kind=="run":
        state=reopen_recent_movie_recovery(guard.journal)
        return movie_run_source_evidence(state),guard.journal
    path=guard.project.parent/MOVIE_RUN_NAME
    if not os.path.lexists(path):return SavedSourceEvidence("missing"),None
    # An interruption journal has no run ID; do not attribute a sibling's
    # history to it merely because the project bytes happen to match.
    return SavedSourceEvidence("unverified"),None


def audit_movie_recovery_project(guard,cancelled=None):
    """Run a new, read-only preflight on exactly the chosen saved draft.

    No source relocation, project open, generated movie, persisted report, or
    reuse of a previous quality receipt. Check the journal and inputs again
    even if technical review reports an error.
    """
    from creative_studio_lite import (MissingProjectMedia,load_edit_project,command_input_manifest,
                                      audit_command_plan,verify_command_inputs,compare_saved_source_evidence)
    from quality_check import Report,recovery_transition_recommendation,RecoveryTechnicalSnapshot
    if not isinstance(guard,MovieRecoveryProjectGuard):raise ValueError("Chưa chọn dự án phục hồi hợp lệ.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra nguồn.")
    def next_step(report,message):
        report.recovery_phase="source"
        report.add("info","recovery_next",message)
        if guard.output_recorded:
            report.add("info","recovery_output_hint","Nhật ký đã ghi nhận MP4 nhưng không xác nhận tệp hiện còn nguyên. Kiểm tra MP4 độc lập và xem/nghe thử trước khi quyết định có dựng lại hay không.")
        return report
    stop();path=guard.verify();stop()
    try:project=load_edit_project(path)
    except MissingProjectMedia as error:
        stop();guard.verify()
        report=Report("Chưa đủ nguồn cho bản dự án phục hồi")
        report.add("error","recovery_missing_media",str(error))
        return next_step(report,"Bước tiếp theo: Mở dự án để chọn thư mục chứa nguồn đã di chuyển, xác nhận đường dẫn thay thế và lưu bản mới. Không tự tìm hoặc thay nguồn.")
    except (OSError,ValueError,TypeError) as error:
        stop();guard.verify()
        report=Report("Không đọc được dự án phục hồi")
        report.add("error","recovery_project",str(error))
        return next_step(report,"Bước tiếp theo: xem lỗi và chọn dự án hợp lệ; không tự sửa hoặc xuất phim.")
    stop();guard.verify()
    evidence=movie_recovery_source_evidence(guard)
    try:
        manifest=command_input_manifest(project)
        full_manifest=command_input_manifest(project,full=True,cancelled=cancel)
    except (OSError,ValueError) as error:
        stop();guard.verify()
        report=Report("Chưa xác minh được nguồn dự án phục hồi")
        report.add("error","recovery_source",str(error))
        return next_step(report,"Bước tiếp theo: kiểm tra nguồn/mô hình cục bộ rồi kiểm tra lại; không tự sửa hoặc xuất phim.")
    def verify_current():
        stop();guard.verify()
        try:fresh=load_edit_project(path)
        except (OSError,ValueError,TypeError) as error:
            raise ValueError("Đường dẫn nguồn đã thay đổi; kiểm tra lại: "+str(error)) from error
        if fresh!=project:raise ValueError("Đường dẫn nguồn đã đổi trong lúc kiểm tra; không dùng kết quả.")
        verify_command_inputs(project,manifest)
        verify_command_inputs(project,full_manifest,cancel)
        if movie_recovery_source_evidence(guard)!=evidence:raise ValueError("Dấu nguồn đã đổi; kiểm tra lại.")
        guard.verify();stop()
    verify_current()
    report=audit_command_plan(project,cancel)
    # Do not publish even an error report if the inspected input set changed.
    verify_current()
    report.recovery_phase="source"
    recommended=recovery_transition_recommendation(report)
    if recommended is not None and recommended<project.transition_ms:
        report.recovery_transition=MovieRecoveryTransition(guard,tuple(manifest.items()),project.transition_ms,recommended,
            RecoveryTechnicalSnapshot.capture(report,len(project.clips)))
    state,notice=compare_saved_source_evidence(evidence[0],full_manifest)
    report.add("warning" if state=="changed" else "info","recovery_sources",notice)
    report.add("info","recovery_scope","Dự án khớp SHA-256 của nhật ký; kiểm tra toàn bộ nội dung nguồn hiện tại, đối chiếu dấu cũ nếu có; dấu lấy mẫu chỉ dùng cho hồ sơ sửa cũ. Không nghiệm thu MP4.")
    if report.counts()["error"]:
        return next_step(report,"Bước tiếp theo: Mở dự án để sửa lỗi nếu cần dựng lại, lưu bản mới và kiểm tra lại trước khi dựng.")
    return next_step(report,"Bước tiếp theo: Mở dự án nếu cần chỉnh sửa, rà soát cảnh báo và xem/nghe thử; kiểm tra lại trước khi xuất bằng tên mới. Không tự dựng.")

def movie_run_output_route(state):
    """Select the safe next action from a fresh lightweight output identity check."""
    import os
    if load_movie_run(state["path"])!=state:raise ValueError("Chuỗi mốc đã thay đổi; mở lại nhật ký.")
    path=state["output"]
    if not os.path.lexists(path):
        return {"status":"missing","action":"open-project","identity":None,
                "detail":"Chưa tìm thấy MP4 tại đích đã lưu. Không tự dựng lại. Kiểm tra dự án và nguồn trước khi quyết định xuất."}
    actual=_movie_run_identity(path)
    if load_movie_run(state["path"])!=state:
        raise ValueError("Chuỗi mốc đã thay đổi khi đối chiếu MP4; mở lại nhật ký.")
    if state["movieIdentity"] is None:
        status="unrecorded";detail="Có MP4 tại đích nhưng chưa có mốc xuất để đối chiếu; chỉ kiểm tra độc lập."
    elif actual!=state["movieIdentity"]:
        status="changed";detail="MP4 đã đổi hoặc không khớp mốc xuất; chỉ kiểm tra độc lập."
    else:
        status="matching";detail="MP4 khớp dấu vân tay lấy mẫu của mốc xuất. Cần kiểm tra chất lượng và xem thử; chưa nghiệm thu."
    return {"status":status,"action":"audit-output","identity":actual,"detail":detail}


def verify_movie_run_resume(state,expected=None):
    """Validate the displayed journal, exact project and missing original output."""
    from creative_studio_lite import load_edit_project,checked_project,absolute_command_project
    guard=make_movie_recovery_project_guard(state)
    project=load_edit_project(guard.verify())
    if movie_run_output_route(state)["action"]!="open-project":
        raise ValueError("MP4 cũ đã xuất hiện; chỉ kiểm tra độc lập, không dựng lại.")
    if expected is not None and checked_project(absolute_command_project(expected))!=project:
        raise ValueError("Thiết lập dựng không khớp dự án trong nhật ký.")
    guard.verify()
    return project


def audit_movie_run_resume(state,project,cancelled=None):
    from creative_studio_lite import audit_guarded_command,compare_saved_source_evidence
    verify_movie_run_resume(state,project)
    report,guard=audit_guarded_command(project,cancelled)
    verify_movie_run_resume(state,project)
    if guard is None or report.counts()["error"]:return report,None,None
    comparison=compare_saved_source_evidence(movie_run_source_evidence(state),guard)
    report.add("info" if comparison[0]=="match" else "warning","resume_sources",comparison[1])
    return report,guard,comparison


def verify_movie_run_output(state):
    """Compatibility: a lightweight identity check, never render or decode."""
    return movie_run_output_route(state)["detail"]


def audit_movie_run_output(state,approved,cancelled=None):
    """Explicit independent technical recheck of exactly the confirmed MP4.

    Historical markers are never promoted to a successful original render or
    rewritten, and no project settings or source media are opened.
    """
    from postflight import audit_export
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra phim.")
    stop()
    try:current=movie_run_output_route(state)
    except (OSError,ValueError,TypeError) as error:
        raise ValueError("MP4 hoặc nhật ký đã thay đổi sau xác nhận; đối chiếu lại: "+str(error)) from error
    if current!=approved or current["action"]!="audit-output":
        raise ValueError("MP4 hoặc trạng thái đã thay đổi sau xác nhận; đối chiếu lại.")
    report=audit_export(state["output"],expected_signature=tuple(current["identity"][:2]),cancelled=cancel)
    stop()
    try:checked=movie_run_output_route(state)
    except (OSError,ValueError,TypeError) as error:
        raise ValueError("MP4 hoặc nhật ký thay đổi trong lúc kiểm tra; không dùng kết quả này: "+str(error)) from error
    if checked!=current or any(code in ("changed","changed_during") for _,code,_ in report.issues):
        raise ValueError("MP4 hoặc chuỗi mốc thay đổi trong lúc kiểm tra; không dùng kết quả này.")
    report.recovery_phase="output"
    if current["status"]=="matching":
        report.add("info","run_identity","MP4 khớp dấu vân tay lấy mẫu ở mốc xuất; kiểm tra độc lập, không đối chiếu cấu hình dự án cũ.")
    else:
        report.add("warning","run_candidate",current["detail"]+" Không xác nhận được phim thuộc lần dựng này.")
    counts=report.counts()
    if counts["error"]:
        report.add("info","run_next","Bước tiếp theo: xử lý lỗi kỹ thuật; mở dự án đã lưu nếu phù hợp hoặc chọn nguồn khác. Không tự dựng lại.")
    elif counts["warning"]:
        report.add("info","run_next","Bước tiếp theo: xem và nghe thử MP4, rà soát cảnh báo và nguồn nếu cần; chưa nghiệm thu.")
    else:
        report.add("info","run_next","Bước tiếp theo: xem và nghe thử toàn phim trước khi quyết định sử dụng; chưa nghiệm thu.")
    return report


def generate_batch(plan,workflow,outdir,confirmed,cancelled=None,progress=print,request=json_request,download=download_output,wait_seconds=2,timeout=1800,*,scene_numbers=None,on_batch=None,before_scene=None):
    """Submit selected scenes with original numbering; never resubmit or overwrite."""
    if confirmed is not True:raise ValueError("Cần xác nhận workflow cục bộ tin cậy.")
    cancelled=cancelled or threading.Event()
    graph,prompt_id,save_id=validate_workflow(workflow)
    shots=plan.get("shots") if isinstance(plan,dict) else None
    if not isinstance(shots,list) or not 1<=len(shots)<=30:raise ValueError("Danh sách cảnh không hợp lệ.")
    if scene_numbers is None:selected=set(range(1,len(shots)+1))
    else:
        if (not isinstance(scene_numbers,(list,tuple)) or not scene_numbers or
                any(type(n) is not int or not 1<=n<=len(shots) for n in scene_numbers) or
                len(set(scene_numbers))!=len(scene_numbers)):
            raise ValueError("Chọn số cảnh khác nhau, nằm trong danh sách.")
        selected=set(scene_numbers)
    prompts=[]
    for i,shot in enumerate(shots,1):
        if not isinstance(shot,dict) or shot.get("shot")!=i:raise ValueError("Số thứ tự cảnh không khớp.")
        text=shot.get("prompt");motion=shot.get("motionPrompt","")
        if not isinstance(text,str) or not text.strip() or len(text)>12000 or not isinstance(motion,str) or len(motion)>6000:
            raise ValueError(f"Prompt cảnh {i} không hợp lệ.")
        if i in selected:prompts.append((i,text+"\nMotion: "+motion+"\nNo generated soundtrack, music, dialogue or subtitles."))
    outdir=Path(outdir).expanduser().resolve(strict=True)
    if not outdir.is_dir():raise ValueError("Chọn thư mục có sẵn.")
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    preflight(graph,request)
    batch=uuid.uuid4().hex;folder="CreativeStudioLite/"+batch
    dest=outdir/("CreativeStudio-"+batch[:10]);dest.mkdir()
    clips=[]
    from scene_progress import begin_scene_batch,record_scene_intent,record_scene_ack
    try:
        begin_scene_batch(dest,plan,sorted(selected),batch_id=batch,save_node=save_id)
        if on_batch is not None:on_batch(dest)  # persist the exact folder before the first prompt
        for index,(i,prompt) in enumerate(prompts,1):
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            stem=f"shot-{i:03}"
            g=copy.deepcopy(graph)
            g[prompt_id]["inputs"]["text"]=prompt
            g[save_id]["inputs"]["filename_prefix"]=folder+"/"+stem
            if before_scene is not None:before_scene(i)
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            progress(f"ComfyUI: đang gửi cảnh {i} ({index}/{len(prompts)})…")
            record_scene_intent(dest,plan,i)
            response=request("/prompt",{"prompt":g,"client_id":batch})
            pid=response.get("prompt_id") if isinstance(response,dict) else None
            if not isinstance(pid,str) or not ID.fullmatch(pid) or response.get("node_errors"):
                raise RuntimeError("ComfyUI từ chối tác vụ; kiểm tra workflow hoặc mô hình.")
            record_scene_ack(dest,plan,i,pid)
            progress(f"ComfyUI: đang chờ cảnh {i} ({index}/{len(prompts)})…")
            deadline=time.monotonic()+timeout
            while True:
                if cancelled.is_set():raise RuntimeError("Đã dừng; cảnh đang chạy có thể vẫn tiếp tục trong ComfyUI.")
                if time.monotonic()>deadline:raise RuntimeError("Hết thời gian chờ; không tự gửi lại tác vụ.")
                history=request("/history/"+quote(pid,safe=""))
                record=history.get(pid) if isinstance(history,dict) else None
                if isinstance(record,dict) and (record.get("status",{}).get("completed") or record.get("status",{}).get("status_str")=="error"):
                    name,sub=extract_output(record,save_id,folder,stem);break
                cancelled.wait(wait_seconds)
            path=_publish_scene_output(dest,plan,i,name,sub,cancelled,download);clips.append(path)
            progress(f"Đã lưu và ghi nhật ký cảnh {i} ({index}/{len(prompts)}): {path.name}")
    except Exception as error:
        raise BatchInterrupted(error,dest,[int(path.stem.split("-")[1]) for path in clips],sorted(selected)) from error
    return clips


def parse_movie_dialogue(text,count,profiles):
    """One explicit, reviewed line per scene: scene | saved voice name | text."""
    if not isinstance(text,str) or len(text)>12000 or type(count) is not int or not 1<=count<=30:
        raise ValueError("Danh sách lời thoại hoặc số cảnh không hợp lệ.")
    result={}
    for number,line in enumerate(text.splitlines(),1):
        if not line.strip():continue
        parts=[x.strip() for x in line.split("|",2)]
        if len(parts)!=3 or not re.fullmatch(r"[0-9]{1,2}",parts[0]):
            raise ValueError(f"Dòng {number}: dùng dạng Cảnh | Tên giọng | Lời thoại.")
        scene=int(parts[0]);voice_name=parts[1];words=parts[2]
        if not 1<=scene<=count or scene in result:
            raise ValueError(f"Cảnh {scene} bị trùng hoặc ngoài danh sách.")
        if voice_name not in profiles:raise ValueError(f"Cảnh {scene}: chưa có giọng '{voice_name}' trong thư viện.")
        if not words or len(words)>160 or any(ord(c)<32 for c in words):
            raise ValueError(f"Cảnh {scene}: lời thoại cần 1–160 ký tự.")
        result[scene]=(profiles[voice_name],words)
    return result



def read_movie_dialogue_text(path,count,profiles):
    """Read the same bounded UTF-8 manifest used by the command editor."""
    from creative_studio_lite import project_path
    source=project_path(Path(path).expanduser().absolute())
    if not source.is_file() or source.suffix.lower()!=".txt":
        raise ValueError("Chọn một tệp danh sách cảnh TXT.")
    with source.open("rb") as handle:raw=handle.read(48004)
    if len(raw)>48003:raise ValueError("Danh sách cảnh quá lớn.")
    try:text=raw.decode("utf-8-sig")
    except UnicodeError as error:raise ValueError("Danh sách cảnh cần mã hóa UTF-8.") from error
    return text,parse_movie_dialogue(text,count,profiles)


def numbered_movie_recordings(folder,count,existing):
    """Match shot numbers independently of clip names/order; never replace assigned scenes."""
    from creative_studio_lite import AUDIO_EXTENSIONS,project_path
    if type(count) is not int or not 1<=count<=30 or not isinstance(existing,dict) or any(
            type(n) is not int or not 1<=n<=count for n in existing):
        raise ValueError("Số cảnh lời thoại không hợp lệ.")
    source=project_path(Path(folder).expanduser().absolute())
    if not source.is_dir():raise ValueError("Chọn thư mục bản thu và TXT theo số cảnh.")
    groups={}
    for i,path in enumerate(source.iterdir(),1):
        if i>5000:raise ValueError("Thư mục quá nhiều mục; chọn thư mục riêng.")
        kind="text" if path.suffix.lower()==".txt" else "audio" if path.suffix.lower() in AUDIO_EXTENSIONS else None
        match=re.fullmatch(r"shot[-_]([0-9]{1,4})",path.stem,re.IGNORECASE)
        if not kind or not match:continue
        number=int(match[1])
        if not 1<=number<=count:raise ValueError(f"Tệp {path.name} có số cảnh ngoài kế hoạch.")
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Tệp cảnh cần là tệp cục bộ thường: {path.name}")
        if number in existing:continue
        groups.setdefault(number,{}).setdefault(kind,[]).append(project_path(path.name,source))
    added={}
    for number,group in sorted(groups.items()):
        audio=group.get("audio",[]);texts=group.get("text",[])
        if len(audio)!=1 or len(texts)!=1:
            raise ValueError(f"Cảnh {number}: cần đúng một bản thu và một TXT, không trùng hoặc thiếu.")
        if not audio[0].stat().st_size:raise ValueError(f"Bản thu rỗng: {audio[0].name}")
        with texts[0].open("rb") as handle:raw=handle.read(4097)
        if len(raw)>4096:raise ValueError(f"Tệp lời thoại quá lớn: {texts[0].name}")
        try:line=raw.decode("utf-8-sig").strip()
        except UnicodeError as error:raise ValueError(f"TXT phải dùng UTF-8: {texts[0].name}") from error
        if not line or len(line)>160 or any(ord(c)<32 for c in line):
            raise ValueError(f"Cảnh {number}: lời thoại cần một dòng, tối đa 160 ký tự.")
        added[number]=(audio[0],line)
    return added


def checked_numbered_movie_dialogue(dialogue,count):
    """Normalize Piper and saved local audio entries, without running any engine."""
    from creative_studio_lite import LocalVoice,checked_voice,project_path,AUDIO_EXTENSIONS
    if dialogue is None:return {}
    if not isinstance(dialogue,dict) or len(dialogue)>count:
        raise ValueError("Danh sách lời thoại không hợp lệ.")
    lines={}
    for scene,entry in dialogue.items():
        if type(scene) is not int or not 1<=scene<=count or not isinstance(entry,(tuple,list)) or len(entry)!=2:
            raise ValueError("Số cảnh lời thoại không hợp lệ.")
        voice,text=entry
        from scene_dialogue import SceneDialogue
        if not isinstance(text,SceneDialogue) and (not isinstance(text,str) or not text.strip() or len(text.strip())>160 or any(ord(c)<32 for c in text)):
            raise ValueError(f"Lời thoại cảnh {scene} cần nội dung một dòng, tối đa 160 ký tự.")
        if isinstance(voice,LocalVoice):
            source=checked_voice(LocalVoice(project_path(voice.model),voice.speaker))
        elif isinstance(voice,(str,Path)) and voice:
            source=project_path(Path(voice).expanduser().absolute())
            if not source.is_file() or source.suffix.lower() not in AUDIO_EXTENSIONS or not source.stat().st_size:
                raise ValueError(f"Cảnh {scene}: bản thu không hợp lệ.")
        else:raise ValueError(f"Cảnh {scene}: chọn Piper cục bộ hoặc bản thu đã lưu.")
        if isinstance(text,SceneDialogue):
            if isinstance(source,LocalVoice):raise ValueError("Hội thoại nhiều vai cần bản thu.")
            text.verify_audio(source)
        lines[scene]=(source,text if isinstance(text,SceneDialogue) else text.strip())
    return lines

def revise_movie_scene_dialogue(dialogue,piper_text,count,scene,*,take=None,caption=None,music=None):
    """Prepare a copy with exactly one scene replaced or removed, without contacting any provider.

    Preserve the editor manifest for every other Piper scene; refuse a stale or
    inconsistent manifest instead of silently removing its lines.
    """
    from creative_studio_lite import LocalVoice,project_path
    from vietnamese_voice_bridge import checked_movie_take,checked_scene_text
    if (type(count) is not int or not 1<=count<=30 or type(scene) is not int or not 1<=scene<=count
            or not isinstance(dialogue,dict) or not isinstance(piper_text,str) or len(piper_text)>12000):
        raise ValueError("Số cảnh hoặc danh sách lời thoại không hợp lệ.")
    if any(type(n) is not int or not 1<=n<=count or not isinstance(entry,(tuple,list)) or len(entry)!=2
           for n,entry in dialogue.items()):
        raise ValueError("Danh sách lời thoại không hợp lệ.")
    piper={n:entry[1] for n,entry in dialogue.items() if isinstance(entry[0],LocalVoice)}
    seen=set();kept=[]
    for raw in piper_text.splitlines(keepends=True):
        if not raw.strip():kept.append(raw);continue
        parts=[x.strip() for x in raw.split("|",2)]
        if (len(parts)!=3 or not re.fullmatch(r"[0-9]{1,2}",parts[0]) or not parts[1]):
            raise ValueError("Danh sách Piper không khớp; mở lại lời thoại Piper.")
        number=int(parts[0])
        if number in seen or number not in piper or piper[number]!=parts[2]:
            raise ValueError("Danh sách Piper không khớp; mở lại lời thoại Piper.")
        seen.add(number)
        if number!=scene:kept.append(raw)
    if seen!=set(piper):raise ValueError("Danh sách Piper không khớp; mở lại lời thoại Piper.")
    updated=dict(dialogue)
    if take is None:
        if caption is not None:raise ValueError("Cần chọn bản thu cho lời thoại.")
        updated.pop(scene,None)
    else:
        from scene_dialogue import SceneDialogue
        if not isinstance(take,(str,Path)) or not take or not isinstance(caption,(str,SceneDialogue)):
            raise ValueError("Chọn bản thu và nội dung lời thoại.")
        source=project_path(Path(take).expanduser().absolute())
        source=checked_movie_take(source,music)
        updated[scene]=(source,caption.verify_audio(source) if isinstance(caption,SceneDialogue) else checked_scene_text(caption))
    return updated,"".join(kept)


@dataclass(frozen=True)
class MovieSceneVoiceTiming:
    scene: int
    count: int
    transition_ms: int
    clip: Path | None
    take: Path
    clip_seconds: float | None
    take_seconds: float | None
    available_seconds: float | None
    exact: bool
    status: str
    clip_signature: tuple | None
    take_signature: tuple

    @property
    def blocked(self):
        return self.status in ("too_long","transition_short")


def numbered_scene_clip(folder,count,scene):
    from production_planner import scan_scene_clips,scene_file_status
    from creative_studio_lite import project_path
    if type(count) is not int or not 1<=count<=30 or type(scene) is not int or not 1<=scene<=count:
        raise ValueError("Số cảnh không hợp lệ.")
    if folder is None:return None
    root=project_path(Path(folder).expanduser().absolute())
    inventory=scan_scene_clips(root,count)
    row=inventory["rows"][scene]
    if scene_file_status(row)!="present":
        raise ValueError(f"Cảnh {scene} thiếu, trùng hoặc có tệp không hợp lệ; không tự chọn clip khác.")
    return project_path(row["files"][0])


def _scene_timing_signature(path):
    from creative_studio_lite import input_stat_signature,sample_input_digest
    st=path.stat();signature=input_stat_signature(st)
    if not path.is_file() or st.st_size<=0:raise ValueError(f"Nguồn không hợp lệ: {path.name}")
    digest=sample_input_digest(path,st.st_size)
    if input_stat_signature(path.stat())!=signature:
        raise ValueError(f"Nguồn thay đổi trong lúc kiểm tra: {path.name}")
    return (*signature,digest)


def inspect_movie_scene_voice(folder,count,scene,take,transition_ms,*,inspect=None,cancelled=None):
    """Read-only FFprobe snapshot of exactly one numbered scene and an existing take."""
    from creative_studio_lite import AUDIO_EXTENSIONS,TRANSITIONS,project_path
    from quality_check import duration,local_probe
    if (type(count) is not int or not 1<=count<=30 or type(transition_ms) is not int
            or transition_ms not in TRANSITIONS.values() or (transition_ms and count<2)):
        raise ValueError("Mờ chồng hoặc số cảnh không hợp lệ.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra thời lượng.")
    stop()
    clip=numbered_scene_clip(folder,count,scene)
    if not isinstance(take,(str,Path)) or not take:raise ValueError("Chọn bản thu cục bộ.")
    voice=project_path(Path(take).expanduser().absolute())
    if voice.suffix.lower() not in AUDIO_EXTENSIONS:raise ValueError("Chọn bản thu cục bộ.")
    take_signature=_scene_timing_signature(voice)
    clip_signature=_scene_timing_signature(clip) if clip else None
    if inspect is None:
        binary=executable("ffprobe")
        inspect=lambda path:local_probe(path,binary)
    def measured(path,kind):
        stop();data=inspect(path);stop()
        stream=next((x for x in data["streams"] if x.get("codec_type")==kind
            and (kind!="video" or not x.get("disposition",{}).get("attached_pic"))),None)
        if stream is None:raise ValueError(f"Tệp {path.name} không có luồng {kind}.")
        seconds=duration(stream,{})
        return (seconds if seconds is not None else duration(stream,data)),seconds is not None
    take_seconds,take_exact=measured(voice,"audio")
    clip_seconds,clip_exact=measured(clip,"video") if clip else (None,False)
    stop()
    fade=transition_ms/1000
    available=None if clip_seconds is None else clip_seconds-fade*((scene>1)+(scene<count))
    exact=take_exact and clip_exact
    if clip is None:status="no_clip"
    elif clip_exact and fade and clip_seconds<=2*fade+1/30:status="transition_short"
    elif available is None or take_seconds is None:status="unknown"
    elif not exact:status="estimate"
    elif take_seconds>available+2/30:status="too_long"
    elif available-take_seconds<=2/30:status="near_limit"
    else:status="fits"
    result=MovieSceneVoiceTiming(scene,count,transition_ms,clip,voice,clip_seconds,take_seconds,available,exact,status,clip_signature,take_signature)
    verify_movie_scene_voice(result,folder,count,scene,take,transition_ms)
    return result


def verify_movie_scene_voice(result,folder,count,scene,take,transition_ms):
    """Recheck numbered mapping, local paths and bounded input fingerprints, without probing."""
    from creative_studio_lite import project_path
    if not isinstance(result,MovieSceneVoiceTiming) or (result.count,result.scene,result.transition_ms)!=(count,scene,transition_ms):
        raise ValueError("Cảnh hoặc chuyển cảnh đã đổi. Kiểm tra lại thời lượng.")
    clip=numbered_scene_clip(folder,count,scene)
    voice=project_path(Path(take).expanduser().absolute())
    if (clip!=result.clip or voice!=result.take or _scene_timing_signature(voice)!=result.take_signature
            or (clip is not None and _scene_timing_signature(clip)!=result.clip_signature)):
        raise ValueError("Clip hoặc bản thu đã đổi sau kiểm tra. Kiểm tra lại thời lượng.")


def scene_voice_timing_text(result):
    from quality_check import voice_timing_note
    def sec(value):
        return "chưa xác định" if value is None else f"{value:.2f}s"
    prefix=f"Cảnh {result.scene} · bản thu {sec(result.take_seconds)}"
    if result.clip is None:return prefix+"\nChưa có clip; chưa thể đối chiếu thời lượng. Kiểm tra sau khi tạo clip."
    prefix+=f" · clip {sec(result.clip_seconds)} · khoảng không chồng {sec(result.available_seconds)}"
    if result.status=="transition_short":
        return prefix+"\nClip quá ngắn cho mức mờ chồng. Giảm chuyển cảnh rồi kiểm tra lại."
    if result.status=="too_long":
        note="Rút ngắn câu thoại/bản thu hoặc dùng clip dài hơn."
        if result.transition_ms and result.take_seconds<=result.clip_seconds+2/30:
            note="Có thể giảm mờ chồng rồi kiểm tra toàn phim, hoặc rút ngắn bản thu."
        return prefix+f"\nVượt khoảng {result.take_seconds-result.available_seconds:.2f}s. "+note
    if result.status=="unknown":
        return prefix+"\nChưa đủ metadata thời lượng. Kiểm tra kỹ thuật lại trước khi dựng."
    if result.status=="estimate":
        return prefix+"\nMetadata container chỉ là ước tính. "+voice_timing_note(result.take_seconds,result.available_seconds)+" Cần kiểm tra khi dựng."
    if result.status=="near_limit":
        return prefix+"\nSát giới hạn khung lời thoại; cần nghe lại sau khi chuẩn hóa FPS."
    return prefix+"\n"+voice_timing_note(result.take_seconds,result.available_seconds)+" Chưa kiểm tra khẩu hình."


def scene_voice_lip_sync_window(result):
    """Match the renderer's per-scene incoming/outgoing overlap reservation."""
    from lip_sync_bridge import checked_lip_sync_window
    return checked_lip_sync_window(result.transition_ms if result.scene>1 else 0,
                                   result.transition_ms if result.scene<result.count else 0)


def scene_voice_lip_sync_reason(result):
    """Return a limitation or empty string; engine still verifies actual media on launch."""
    from lip_sync_bridge import MAX_CLIP_SECONDS
    if result.clip is None or result.clip_seconds is None or result.take_seconds is None:
        return "Cần clip và bản thu có thời lượng đo được."
    if result.clip_seconds>MAX_CLIP_SECONDS:
        return "Bản thử CPU chỉ nhận clip tối đa 8 giây."
    if result.take_seconds>result.clip_seconds+.02:
        return "Bản thu dài hơn clip. Rút ngắn lời thoại trước khi thử khẩu hình."
    delay,tail=scene_voice_lip_sync_window(result)
    if result.blocked or result.take_seconds+(delay+tail)/1000>result.clip_seconds+.02:
        return "Bản thu không vừa phần cảnh không mờ chồng. Giảm chuyển cảnh hoặc rút ngắn lời thoại."
    return ""


def generate_movie(plan,workflow,output,confirmed,cancelled=None,progress=print,*,audio=None,subtitles=None,transition_ms=0,dialogue=None,asr_model=None,music=None,music_volume=25,voice_volume=100,keep_original=False,ambient_volume=0,on_export=None,on_batch=None):
    """Create clips with ComfyUI, then assemble a recoverable local movie."""
    return _movie_pipeline(plan,workflow,output,confirmed,cancelled,progress,audio=audio,subtitles=subtitles,
        transition_ms=transition_ms,dialogue=dialogue,asr_model=asr_model,music=music,music_volume=music_volume,voice_volume=voice_volume,keep_original=keep_original,ambient_volume=ambient_volume,on_export=on_export,on_batch=on_batch)



def import_movie_scene_lip_sync(timing,sealed,folder,*,plan=None,review_guard=None,cancelled=None):
    """Explicit reviewed-result import. A successful publish is reported even if re-review fails."""
    from lip_sync_bridge import verify_lip_sync_result,lip_sync_voice_digest,lip_sync_alignment_note
    from scene_progress import prepare_clip_import,import_scene_clip,review_existing_assembly,set_redo
    from quality_check import local_probe,local_scene_sample,duration
    cancel=cancelled or threading.Event()
    if timing.clip is None or scene_voice_lip_sync_reason(timing):
        raise ValueError("Chỉ nhập trực tiếp khi lời thoại vừa phần cảnh không mờ chồng.")
    def guard():
        if cancel.is_set():raise RuntimeError("Đã dừng nhập khẩu hình.")
        verify_movie_scene_voice(timing,folder,timing.count,timing.scene,timing.take,timing.transition_ms)
        verify_lip_sync_result(sealed,cancel)
        if not sealed.result.assessment.can_import:
            raise ValueError("Khung hình không đổi tại phần có tín hiệu âm thanh; không nhập tự động.")
        if sealed.result.video_sha256!=lip_sync_voice_digest(timing.clip,cancel):
            raise ValueError("Kết quả khẩu hình không khớp clip gốc của cảnh.")
        if (sealed.result.speech_delay_ms,sealed.result.speech_tail_ms)!=scene_voice_lip_sync_window(timing):
            raise ValueError("Kết quả khẩu hình không khớp mờ chồng của cảnh. Chạy lại đúng thiết lập.")
        if sealed.result.voice_sha256!=lip_sync_voice_digest(timing.take,cancel):
            raise ValueError("Kết quả khẩu hình không khớp bản thu của cảnh. Chạy lại đúng bản thu.")
    guard()
    state=None;previous=None
    if review_guard is not None:
        before,previous=review_guard
        if plan is None or review_existing_assembly(plan,before,folder,cancel)!=previous:
            raise ValueError("Bộ cảnh đã đổi từ lúc xác nhận. Kiểm tra lại trước khi nhập.")
        state=set_redo(plan,before,[timing.scene])
    prepared=prepare_clip_import(folder,timing.count,timing.scene,sealed.result.editor,source_digest=sealed.editor_sha256)
    if prepared.old!=timing.clip:raise ValueError("Clip đích đã đổi.")
    ffprobe=executable("ffprobe");ffmpeg=executable("ffmpeg")
    def verify(staged):
        data=local_probe(staged,ffprobe)
        stream=next((x for x in data["streams"] if x.get("codec_type")=="video" and not x.get("disposition",{}).get("attached_pic")),None)
        seconds=duration(stream,data) if stream else None
        if seconds is None or abs(seconds-timing.clip_seconds)>.16:
            raise ValueError("Bản dựng sai hoặc thiếu thời lượng video.")
        fade=timing.transition_ms/1000
        available=seconds-fade*((timing.scene>1)+(timing.scene<timing.count))
        if timing.take_seconds>available+.02 or (fade and seconds<=2*fade+1/30):
            raise ValueError("Bản dựng không còn đủ thời lượng lời thoại cho chuyển cảnh.")
        alignment=lip_sync_alignment_note(data,timing.take,*scene_voice_lip_sync_window(timing),cancelled=cancel)
        if alignment is None or alignment[0]!="info":raise ValueError("Bản dựng thiếu hoặc sai dấu thiết lập khẩu hình.")
        local_scene_sample(staged,ffmpeg)
        guard()
    target,backup=import_scene_clip(prepared,cancelled=cancel,verify=verify)
    # Publication is complete: no cancellation or rescan failure may hide a successful import.
    checked=None;warning=None
    if state is not None:
        try:
            checked=review_existing_assembly(plan,state,folder)
            expected=dict(previous["hashes"]);expected[timing.scene]=sealed.editor_sha256
            if dict(checked["hashes"])!=expected:raise ValueError("Có clip thay đổi ngoài kết quả đã xác nhận.")
        except Exception as error:
            checked=None;warning=str(error)
    return target,backup,state,checked,warning

def assemble_existing_movie(plan,folder,output,confirmed,cancelled=None,progress=print,*,audio=None,subtitles=None,transition_ms=0,dialogue=None,asr_model=None,music=None,music_volume=25,voice_volume=100,review_guard=None,keep_original=False,ambient_volume=0,on_export=None):
    """No AI video server needed: assemble numbered local clips from any source."""
    if folder is None:raise ValueError("Chọn thư mục clip có sẵn.")
    return _movie_pipeline(plan,None,output,confirmed,cancelled,progress,audio=audio,subtitles=subtitles,
        transition_ms=transition_ms,dialogue=dialogue,asr_model=asr_model,music=music,music_volume=music_volume,voice_volume=voice_volume,existing_folder=folder,review_guard=review_guard,keep_original=keep_original,ambient_volume=ambient_volume,on_export=on_export)


def movie_edit_project(clips,ratio,*,audio,subtitles,transition_ms,dialogue,asr_model,music,
                       music_volume,voice_volume,keep_original,ambient_volume):
    """The same numbered-clip mapping for a draft and an automatic render."""
    from creative_studio_lite import EditProject
    return EditProject(tuple(clips),ratio=ratio,mute=bool(audio or dialogue) or not keep_original,
        transition_ms=transition_ms,audio=audio,subtitles=subtitles,asr_model=asr_model,
        dialogue={clips[i-1]:entry for i,entry in dialogue.items()},music=music,
        music_volume=music_volume,voice_volume=voice_volume,ambient_volume=ambient_volume)


def save_existing_movie_draft(plan,folder,output,confirmed,cancelled=None,*,audio=None,subtitles=None,
        transition_ms=0,dialogue=None,asr_model=None,music=None,music_volume=25,voice_volume=100,
        keep_original=False,ambient_volume=0,review_guard=None,with_digest=False):
    """Save an editable local project, optionally returning its exact published payload hash."""
    from creative_studio_lite import (RATIOS,TRANSITIONS,VOLUME_LEVELS,
        checked_project,project_path,save_edit_project,record_recent_project)
    from production_planner import find_scene_clips
    from scene_progress import review_existing_assembly
    cancel=cancelled or threading.Event()
    if confirmed is not True:raise ValueError("Cần xác nhận lưu bản nháp cục bộ.")
    if not isinstance(plan,dict) or not isinstance(plan.get("shots"),list) or not 1<=len(plan["shots"])<=30 or plan.get("ratio") not in RATIOS:
        raise ValueError("Danh sách cảnh hoặc tỷ lệ không hợp lệ.")
    count=len(plan["shots"])
    if (type(transition_ms) is not int or transition_ms not in TRANSITIONS.values() or (transition_ms and count<2)
        or type(keep_original) is not bool or any(type(v) is not int or v not in VOLUME_LEVELS for v in (music_volume,voice_volume,ambient_volume))):
        raise ValueError("Thiết lập hậu kỳ không hợp lệ.")
    if cancel.is_set():raise RuntimeError("Đã dừng lưu bản nháp.")
    if (dialogue and (audio or subtitles or asr_model)) or (asr_model and (not audio or subtitles)):
        raise ValueError("Chọn một kiểu âm thanh/phụ đề tương thích.")
    def asset(value):
        return project_path(Path(value).expanduser().absolute()) if value else None
    sound,background=asset(audio),asset(music)
    if sound is not None and sound==background:raise ValueError("Âm thanh chính và nhạc nền phải là hai tệp khác nhau.")
    source=project_path(Path(folder).expanduser().absolute())
    clips=find_scene_clips(source,count)
    lines=checked_numbered_movie_dialogue(dialogue,count)
    project=checked_project(movie_edit_project(clips,plan["ratio"],audio=sound,subtitles=asset(subtitles),
        transition_ms=transition_ms,dialogue=lines,asr_model=asset(asr_model),music=background,
        music_volume=music_volume,voice_volume=voice_volume,keep_original=keep_original,ambient_volume=ambient_volume))
    if review_guard is not None:
        state,expected=review_guard
        actual=review_existing_assembly(plan,state,source,cancel)
        if actual!=expected or tuple(project.clips)!=tuple(p for p,_ in actual["files"]):
            raise ValueError("Bộ cảnh đã thay đổi sau xác nhận. Mở lại bước tạo phim để kiểm tra.")
    elif tuple(find_scene_clips(source,count))!=tuple(project.clips):
        raise ValueError("Bộ cảnh đã thay đổi. Hãy kiểm tra lại.")
    dest=Path(output).expanduser().absolute()
    dest=project_path(dest.parent)/dest.name
    if cancel.is_set():raise RuntimeError("Đã dừng lưu bản nháp.")
    if with_digest:
        saved,digest=save_edit_project(dest,project,with_digest=True)
        return saved,record_recent_project(saved),digest
    saved=save_edit_project(dest,project)
    return saved,record_recent_project(saved)


def save_movie_quality_report(folder,stage,report):
    """Publish technical evidence beside the saved project without replacing files."""
    names={"before":"quality-before.txt","after":"quality-after.txt"}
    if stage not in names:raise ValueError("Giai đoạn kiểm tra không hợp lệ.")
    folder=Path(folder)
    dest=folder/names[stage]
    with tempfile.TemporaryDirectory(prefix=".quality-",dir=folder) as temp:
        draft=Path(temp)/"report.txt"
        draft.write_text(report.text()+"\n",encoding="utf-8")
        publish_exclusive(draft,dest)
    return dest


def _movie_pipeline(plan,workflow,output,confirmed,cancelled,progress,*,audio,subtitles,transition_ms,dialogue,asr_model,music,music_volume,voice_volume,existing_folder=None,review_guard=None,keep_original=False,ambient_volume=0,on_export=None,on_batch=None):
    """Common validation, project persistence and render for both source modes."""
    from creative_studio_lite import (RATIOS,TRANSITIONS,AUDIO_EXTENSIONS,
        project_path,save_edit_project,render_edit_project,LocalVoice,piper_command,checked_asr_model,asr_worker_command,
        VOLUME_LEVELS,record_recent_project,verify_h264_engine)
    from assembly_workflow import read_subtitles
    if confirmed is not True:raise ValueError("Cần xác nhận nguồn clip/workflow cục bộ tin cậy.")
    cancelled=cancelled or threading.Event()
    shots=plan.get("shots") if isinstance(plan,dict) else None
    ratio=plan.get("ratio") if isinstance(plan,dict) else None
    if not isinstance(shots,list) or not 1<=len(shots)<=30 or ratio not in tuple(RATIOS):
        raise ValueError("Danh sách cảnh hoặc tỷ lệ không hợp lệ.")
    if type(transition_ms) is not int or transition_ms not in TRANSITIONS.values() or (transition_ms and len(shots)<2):
        raise ValueError("Chuyển cảnh cần giá trị hợp lệ và ít nhất hai cảnh.")
    if type(keep_original) is not bool:
        raise ValueError("Chọn bật/tắt tiếng gốc hợp lệ.")
    if any(type(value) is not int or value not in VOLUME_LEVELS for value in (music_volume,voice_volume,ambient_volume)):
        raise ValueError("Âm lượng lời thoại, nền gốc và nhạc nền cần số nguyên từ 0 đến 100%.")
    out=Path(output).expanduser().absolute()
    parent=project_path(out.parent)
    dest=parent/out.name
    if not parent.is_dir() or dest.suffix.lower()!=".mp4" or dest.exists() or dest.is_symlink():
        raise ValueError("Chọn tên MP4 mới trong thư mục có sẵn; không ghi đè.")
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    ffmpeg=executable("ffmpeg");ffprobe=executable("ffprobe")
    def checked_audio(value,label):
        if not value:return None
        path=project_path(Path(value).expanduser().absolute())
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS or not any(s.get("codec_type")=="audio" for s in probe(path,ffprobe)["streams"]):
            raise ValueError(f"Tệp {label} không hợp lệ.")
        return path
    sound=checked_audio(audio,"âm thanh chính")
    background=checked_audio(music,"nhạc nền")
    if sound is not None and sound==background:
        raise ValueError("Âm thanh chính và nhạc nền phải là hai tệp khác nhau.")
    captions=None
    if subtitles:
        captions=project_path(Path(subtitles).expanduser().absolute())
        read_subtitles(captions)
    if dialogue and (sound or captions or asr_model):
        raise ValueError("Lồng tiếng theo cảnh không dùng cùng âm thanh mới, SRT hoặc Whisper.")
    lines=checked_numbered_movie_dialogue(dialogue,len(shots))
    for scene,(voice,_) in lines.items():
        if not isinstance(voice,LocalVoice):
            checked_audio(voice,f"bản thu cảnh {scene}")
    if any(isinstance(voice,LocalVoice) for voice,_ in lines.values()):
        piper_command()
    asr=None
    if asr_model:
        if not sound or captions or lines:
            raise ValueError("Whisper cần âm thanh mới và không dùng cùng SRT/lời thoại theo cảnh.")
        asr=checked_asr_model(project_path(Path(asr_model).expanduser().absolute()))
        asr_worker_command()
    # Check the encoder before any potentially expensive AI generation.
    if cancelled.is_set():raise RuntimeError("Đã dừng.")
    verify_h264_engine(ffmpeg)
    verify_reviewed_source=None
    if existing_folder is None:
        validate_workflow(workflow)
        progress("Bước 1/4: tạo clip cục bộ bằng ComfyUI.")
        clips=generate_batch(plan,workflow,parent,True,cancelled,progress,**({"on_batch":on_batch} if on_batch is not None else {}))
        # generate_batch returns only once all verified output clips are published.
        if len(clips)!=len(shots):raise RuntimeError("Chưa đủ clip; không dựng phim.")
        source_folder=clips[0].parent
        project_folder=source_folder
    else:
        from production_planner import find_scene_clips
        source_folder=project_path(Path(existing_folder).expanduser().absolute())
        progress("Bước 1/4: kiểm tra clip có sẵn (không gọi ComfyUI).")
        clips=find_scene_clips(source_folder,len(shots))
        # Verify media before creating the project or rendering.
        for clip in clips:
            if cancelled.is_set():raise RuntimeError("Đã dừng.")
            info=probe(clip,ffprobe)
            if not any(s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic") for s in info["streams"]):
                raise ValueError(f"Tệp không có video: {clip.name}")
        if cancelled.is_set():raise RuntimeError("Đã dừng.")
        if review_guard is not None:
            from scene_progress import review_existing_assembly
            state,expected=review_guard
            def check_reviewed_source(project=None):
                progress("Kiểm tra lại SHA-256 toàn bộ bộ cảnh đã xác nhận.")
                actual=review_existing_assembly(plan,state,source_folder,cancelled)
                if (actual!=expected or tuple(clips)!=tuple(path for path,_ in actual["files"]) or
                        (project is not None and (tuple(project.clips)!=tuple(clips) or project.ratio!=ratio))):
                    raise ValueError("Bộ cảnh hoặc dấu duyệt đã thay đổi sau xác nhận. Mở lại bước tạo phim để kiểm tra.")
            check_reviewed_source()
            verify_reviewed_source=check_reviewed_source
        # Do not place new files in the user's source folder.
        project_folder=parent/("CreativeStudio-"+uuid.uuid4().hex[:10])
    project=project_folder/"film.cstudio.json"
    saved_project=None;written_movie=None;stage="save-project";checks=[];saved_digest=None;digest_notice="";run_path=None
    try:
        if cancelled.is_set():raise RuntimeError("Đã dừng trước khi dựng.")
        progress("Bước 2/4: lưu dự án dựng phim.")
        if existing_folder is not None:project_folder.mkdir()
        # Main editor uses mute for original-only mode; speech replacement
        # deliberately mutes the original, then mixes the selected ambience.
        saved_project=save_edit_project(project,movie_edit_project(clips,ratio,audio=sound,subtitles=captions,
            transition_ms=transition_ms,dialogue=lines,asr_model=asr,music=background,
            music_volume=music_volume,voice_volume=voice_volume,keep_original=keep_original,ambient_volume=ambient_volume))
        stage="before"
        try:saved_digest=movie_project_digest(saved_project)
        except (OSError,ValueError) as error:digest_notice=str(error)
        # Register the saved draft before publishing a run marker, so a crash
        # between those steps does not hide an already-written marker from the
        # recent-project discovery path. A history failure remains advisory.
        history_notice=record_recent_project(saved_project)
        if history_notice:progress(history_notice.strip())
        try:
            if saved_digest is None:raise ValueError(digest_notice or "Chưa có dấu vân tay dự án.")
            run_path=begin_movie_run(saved_project,dest,saved_digest)
        except (OSError,ValueError,TypeError) as error:progress("Chưa lưu được mốc bắt đầu dựng: "+str(error))
        def record_run(stage,**fields):
            nonlocal run_path
            if run_path is None:return
            try:record_movie_run_stage(run_path,stage,**fields)
            except (OSError,ValueError,TypeError) as error:
                progress("Không lưu được mốc dựng phim: "+str(error));run_path=None
        if cancelled.is_set():raise RuntimeError("Đã dừng trước khi dựng.")
        def store_report(phase,report):
            nonlocal stage
            from quality_check import MovieCheckEvidence
            from dataclasses import replace
            # Keep findings even if writing the report fails, but never invent a saved path.
            checks.append(MovieCheckEvidence.capture(phase,report))
            report_path=save_movie_quality_report(project_folder,phase,report)
            checks[-1]=replace(checks[-1],path=report_path)
            counts=report.counts()
            if phase=="before" and not counts["error"]:stage="render"
            label="Trước dựng" if phase=="before" else "Bước 4/4: kiểm tra sau xuất"
            progress(f"{label}: {counts['error']} lỗi · {counts['warning']} cảnh báo. Báo cáo: {report_path.name}")
        progress("Bước 3/4: kiểm tra, dựng và xuất MP4.")
        def movie_written(path):
            nonlocal written_movie,stage
            written_movie=path;stage="after";record_run("encoded",movie=path)
        movie=render_edit_project(project,dest,progress=progress,cancelled=cancelled,verify=True,on_report=store_report,on_export=on_export,on_written=movie_written,
            on_prepared_sources=lambda p,g:record_run("prepared",source_guard=g,cancelled=cancelled),
            **({"verify_reviewed_source":verify_reviewed_source} if verify_reviewed_source is not None else {}))
        if not cancelled.is_set() and checks and checks[-1].phase=="after" and not any(level=="error" for level,_,_ in checks[-1].issues):
            record_run("reviewed",movie=movie,warnings=sum(level=="warning" for level,_,_ in checks[-1].issues))
        return movie,project
    except Exception as error:
        failure=MovieInterrupted(error,source_folder,saved_project,written_movie,stage,checks=checks,cancelled=cancelled.is_set())
        if saved_project is not None:
            failure.project_digest=saved_digest
            try:
                if saved_digest is None:raise ValueError(digest_notice or "Chưa ghi nhận dấu vân tay dự án.")
                failure.recovery_path=save_movie_recovery(failure,saved_digest)
            except (OSError,ValueError,TypeError) as journal_error:
                failure.recovery_notice=str(journal_error)
        raise failure from error
