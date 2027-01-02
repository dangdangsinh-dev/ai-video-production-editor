"""Read-only local landmark diagnostic runner, separate from the editor.

Execute the packaged worker in a user-selected, trusted FaceFusion Python;
never install or download a model, never import results into a project.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from mouth_landmarks import MAX_FRAMES, _local_model_path, _roi_pixels, MouthGeometry, summarize_motion

WORKER=Path(__file__).with_name("mouth_landmarks.py").resolve()
MAX_REPORT=1_000_000


def stable_digest(path,cancel):
    path=Path(path).resolve(strict=True)
    before=path.stat()
    if not path.is_file() or not 0<before.st_size<=1024**3:
        raise ValueError("Tệp nguồn phải có dữ liệu và nhỏ hơn 1 GB.")
    def signature(stat):return stat.st_size,stat.st_mtime_ns,stat.st_ino,stat.st_dev
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        if signature(os.fstat(stream.fileno()))!=signature(before):
            raise ValueError("Tệp nguồn đã thay đổi.")
        while True:
            if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra.")
            data=stream.read(1024*1024)
            if not data:break
            digest.update(data)
        if signature(os.fstat(stream.fileno()))!=signature(before):
            raise ValueError("Tệp nguồn đã thay đổi.")
    if signature(path.stat())!=signature(before):raise ValueError("Tệp nguồn đã thay đổi.")
    return digest.hexdigest()


def _run(python,arguments,cancel,timeout):
    python=Path(os.path.abspath(os.path.expanduser(os.fspath(python))))
    if not python.is_file() or not python.name.lower().startswith("python"):
        raise ValueError("Chọn Python đã cài của FaceFusion.")
    if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    env=dict(os.environ)
    for k in ("PYTHONHOME","PYTHONPATH","CUDA_VISIBLE_DEVICES"):
        env.pop(k,None)
    for k in ("CONDA_PREFIX","CONDA_DEFAULT_ENV","CONDA_READY"):
        env.pop(k,None)
    folder=python.parent
    prefix=folder.parent if folder.name.lower() in ("bin","scripts") else folder
    paths=[str(folder)]
    if (prefix/"conda-meta").is_dir():
        env["CONDA_PREFIX"]=str(prefix)
        paths += [str(prefix/"Library"/"bin"),str(prefix/"Scripts"),str(prefix/"bin")]
    env["PATH"]=os.pathsep.join(paths+[env.get("PATH","")])
    env.update({"PYTHONUTF8":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1",
                "OPENBLAS_NUM_THREADS":"1","CUDA_VISIBLE_DEVICES":"-1"})
    with tempfile.TemporaryFile() as logs,tempfile.TemporaryFile() as errors:
        args=[str(python),"-I",str(WORKER),*map(str,arguments)]
        process=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=logs,stderr=errors,env=env,
                                 shell=False,cwd=WORKER.parent)
        try:
            until=time.monotonic()+timeout
            while process.poll() is None:
                if cancel.wait(.15):raise RuntimeError("Đã dừng kiểm tra.")
                if time.monotonic()>=until:raise RuntimeError("Quá thời gian kiểm tra.")
            if process.returncode:
                errors.seek(0,os.SEEK_END);errors.seek(max(0,errors.tell()-2000))
                raise RuntimeError("FaceFusion Python báo lỗi: "+errors.read().decode("utf-8","replace"))
            logs.seek(0);data=logs.read(MAX_REPORT+1)
            if len(data)>MAX_REPORT:raise ValueError("Báo cáo quá lớn.")
            try:return json.loads(data.decode("utf-8"))
            except (UnicodeError,json.JSONDecodeError) as ex:raise ValueError("Worker không trả JSON hợp lệ.") from ex
        finally:
            if process.poll() is None:
                process.kill();process.wait()


def check_setup(python,model,*,cancel=None):
    cancel=cancel or threading.Event();model=_local_model_path(model)
    before=stable_digest(model,cancel)
    report=_run(python,["--check-model",model],cancel,90)
    if stable_digest(model,cancel)!=before:raise ValueError("Mô hình đã thay đổi.")
    if not isinstance(report,dict) or report.get("check")!="ready" or report.get("provider")!="CPUExecutionProvider":
        raise ValueError("Không xác minh được môi trường CPU.")
    return report


def validate_report(report):
    if not isinstance(report,dict):raise ValueError("Báo cáo không hợp lệ.")
    n=report.get("frames")
    if type(n) is not int or not 1<=n<=MAX_FRAMES:raise ValueError("Số khung không hợp lệ.")
    raw=report.get("geometry");status=report.get("status")
    if not isinstance(raw,list) or len(raw)!=n or not isinstance(status,list) or len(status)!=n:
        raise ValueError("Thiếu dữ liệu từng khung.")
    rows=[]
    for item,label in zip(raw,status):
        if not isinstance(label,str) or len(label)>100:raise ValueError("Trạng thái khung không hợp lệ.")
        if item is None:
            if label=="geometry":raise ValueError("Trạng thái hình học mâu thuẫn.")
            rows.append(None)
        else:
            if not isinstance(item,dict) or set(item)!={"aperture","width"} or label!="geometry":
                raise ValueError("Hình học khung không hợp lệ.")
            if any(type(x) not in (int,float) or not math.isfinite(x) for x in item.values()):
                raise ValueError("Hình học khung không hợp lệ.")
            rows.append(MouthGeometry(item["aperture"],item["width"]))
    expected=summarize_motion(rows)
    for k in ("frames","valid","unknown","motion_windows","deltas"):
        if report.get(k)!=expected[k]:
            raise ValueError("Báo cáo chuyển động không khớp hình học.")
    return {**expected,"geometry":raw,"status":status}


def run_diagnostic(python,model,video,output,roi=(0,0,1,1),*,cancel=None):
    cancel=cancel or threading.Event();model=_local_model_path(model)
    video=Path(video).expanduser().resolve(strict=True)
    if video.suffix.lower() not in {".mp4",".mov",".avi",".mkv",".webm"}:raise ValueError("Chọn clip video.")
    output=Path(output).absolute()
    if output.suffix.lower()!=".json" or output.exists() or output.is_symlink():
        raise ValueError("Chọn tên JSON mới, không ghi đè.")
    _roi_pixels(roi,100,100)
    video_hash=stable_digest(video,cancel);model_hash=stable_digest(model,cancel)
    report=validate_report(_run(python,[video,model,"--roi",*roi],cancel,15*60))
    if stable_digest(video,cancel)!=video_hash or stable_digest(model,cancel)!=model_hash:
        raise ValueError("Nguồn video hoặc mô hình đã thay đổi; không lưu kết quả.")
    if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    document={"schemaVersion":1,"video_sha256":video_hash,"model_sha256":model_hash,
              "roi":list(roi),"fps":25,"report":report,
              "review_only":True,"note":"No identity or speech validation. Never auto-import."}
    with tempfile.TemporaryDirectory(prefix=".landmark-check-",dir=output.parent) as tmp:
        staged=Path(tmp)/"report.json"
        staged.write_text(json.dumps(document,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra.")
        os.link(staged,output)
    return document
