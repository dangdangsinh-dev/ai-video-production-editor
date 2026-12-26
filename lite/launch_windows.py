"""Small launcher. No auto-downloads, installation, or elevated permissions."""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

RUNTIME_FILES=("creative_studio_lite.py","assembly_workflow.py","production_planner.py",
               "planner_gui.py","comfy_bridge.py","video_skills.json")


def check_requirements(folder,version=None,find_spec=importlib.util.find_spec,which=shutil.which,run=subprocess.run):
    """Report only prerequisites for local editing; all AI engines are optional."""
    version=tuple(sys.version_info[:3]) if version is None else version
    issues=[]
    if version[:2]<(3,10):
        issues.append("Cần Python 3.10 trở lên (khuyến nghị 3.12).")
    if find_spec("tkinter") is None or find_spec("_tkinter") is None:
        issues.append("Thiếu Tkinter. Cài Python có Tcl/Tk.")
    missing=[name for name in RUNTIME_FILES if not (folder/name).is_file()]
    if missing:
        issues.append("Thiếu tệp: "+", ".join(missing)+". Hãy giải nén lại cả gói ZIP.")
    for name in ("ffmpeg","ffprobe"):
        path=which(name)
        if not path:
            issues.append("Chưa tìm thấy "+name+" trong PATH.")
            continue
        try:
            result=run([path,"-version"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       timeout=10,check=False)
            if result.returncode:
                issues.append(name+" không chạy được.")
        except (OSError,subprocess.TimeoutExpired):
            issues.append(name+" không chạy được.")
    return issues


def main():
    parser=argparse.ArgumentParser(description="Khởi động Creative Studio Lite")
    parser.add_argument("--check",action="store_true",help="Chỉ kiểm tra điều kiện chạy")
    parser.add_argument("--ui-smoke",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    folder=Path(__file__).resolve().parent
    issues=check_requirements(folder)
    if issues:
        print("Chưa sẵn sàng:")
        for issue in issues:print(" - "+issue)
        print("Xem BAT-DAU.txt. Không tự tải hay cài thành phần nào.")
        return 1
    print("Sẵn sàng: Python, Tkinter, FFmpeg và FFprobe.")
    print("Chế độ dựng clip có sẵn không cần Ollama, ComfyUI, Piper hoặc Whisper.")
    if args.check:return 0
    try:
        from creative_studio_lite import gui
        gui(smoke=args.ui_smoke)
    except Exception as error:
        print("Không mở được Creative Studio Lite: "+str(error),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
