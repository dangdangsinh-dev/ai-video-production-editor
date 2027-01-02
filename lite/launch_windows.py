"""Small launcher. No auto-downloads, installation, or elevated permissions."""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

# Every shipped application module (including lazily loaded dialogs) is checked.
# The separate optional FaceFusion install script is not needed to launch Studio.
RUNTIME_FILES=("creative_studio_lite.py","assembly_workflow.py","production_planner.py",
               "planning_workspace.py","scene_progress.py","scene_progress_gui.py",
               "ai_providers.py","character_memory.py","memory_gui.py","production_assistant.py",
               "assistant_gui.py","dialogue_assistant.py","dialogue_gui.py","mouth_blend_preview.py","reference_video.py","reference_gui.py","style_profiles.py",
               "style_gui.py","style_library.py","style_library_gui.py","quality_check.py",
               "quality_gui.py","quality_lessons.py","quality_lessons_gui.py","postflight.py",
               "production_memory.py","production_memory_gui.py","planner_gui.py","comfy_bridge.py",
               "vietnamese_voice_bridge.py","voice_bridge_gui.py","voice_video_bridge.py","local_voice_source.py","local_voice_gui.py","local_dialogue_source.py","local_dialogue_gui.py","speech_clock.py","quick_voice.py","quick_voice_gui.py","quick_timeline_gui.py","quick_analysis.py","quick_asr.py","scene_dialogue.py","lip_sync_bridge.py",
               "lip_sync_gui.py","video_skills.json")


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
    if missing or version[:2]<(3,10):
        # A partial ZIP or old Python must not import the application at all.
        # Report PATH hints without attempting to run external executables.
        for name in ("ffmpeg","ffprobe"):
            if not which(name):issues.append("Chưa tìm thấy "+name+" trong PATH.")
        return issues
    try:
        from creative_studio_lite import resolve_tool, verify_h264_engine
    except (ImportError,SyntaxError,OSError) as error:
        issues.append("Không nạp được mã ứng dụng: "+str(error)+". Hãy giải nén lại cả gói ZIP.")
        return issues
    paths={}
    for name in ("ffmpeg","ffprobe"):
        try:path=resolve_tool(name,folder=folder,which=which)
        except RuntimeError as error:
            if str(error) not in issues:issues.append(str(error))
            continue
        if not path:
            issues.append("Chưa tìm thấy "+name+" trong PATH.")
            continue
        try:
            result=run([path,"-version"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       timeout=10,check=False)
            if result.returncode:
                issues.append(name+" không chạy được.")
            else:paths[name]=path
        except (OSError,subprocess.TimeoutExpired):
            issues.append(name+" không chạy được.")
    if "ffmpeg" in paths and "ffprobe" in paths:
        try:verify_h264_engine(paths["ffmpeg"],run=run)
        except RuntimeError as error:issues.append(str(error))
    return issues


def self_test():
    """Short real render using synthetic fixtures in a temporary directory only."""
    from creative_studio_lite import assemble,executable,probe
    ffmpeg=executable("ffmpeg");ffprobe=executable("ffprobe")
    with tempfile.TemporaryDirectory(prefix="Creative-Studio-test-") as directory:
        root=Path(directory);clips=[]
        def fixture(args):
            proc=subprocess.run([ffmpeg,"-nostdin","-v","error",*map(str,args)],
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=30,check=False)
            if proc.returncode:
                raise RuntimeError("Không tạo được clip kiểm thử: "+proc.stderr.decode("utf-8","replace")[-500:])
        for i,color in enumerate(("red","blue"),1):
            clip=root/f"shot-{i:03}.mp4"
            fixture(["-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",clip])
            clips.append(clip)
        voice=root/"signal.wav"
        fixture(["-f","lavfi","-i","sine=frequency=450:duration=1",voice])
        captions=root/"test.srt"
        captions.write_text("1\n00:00:00,000 --> 00:00:00,500\nKiểm tra tiếng Việt\n",encoding="utf-8")
        movie=assemble(clips,root/"test.mp4",ratio="9:16",mute=True,audio=voice,subtitles=captions)
        data=probe(movie,ffprobe)
        if not any(s.get("codec_name")=="h264" and s.get("width")==720 and s.get("height")==1280 for s in data["streams"]):
            raise RuntimeError("MP4 kiểm thử không đúng kích thước/codec.")
        if not any(s.get("codec_type")=="audio" for s in data["streams"]):
            raise RuntimeError("MP4 kiểm thử thiếu âm thanh.")
        if abs(float(data["format"]["duration"])-1)>0.15:
            raise RuntimeError("MP4 kiểm thử sai thời lượng.")
    print("KIỂM THỬ MP4 THÀNH CÔNG: 2 clip, 720x1280, H.264, âm thanh và phụ đề.")
    print("Đã dọn tệp kiểm thử tạm; không dùng AI hoặc tệp cá nhân.")


def main():
    parser=argparse.ArgumentParser(description="Khởi động Creative Studio Lite")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--check",action="store_true",help="Chỉ kiểm tra điều kiện chạy")
    mode.add_argument("--self-test",action="store_true",help="Dựng MP4 kiểm thử bằng tệp tạm")
    mode.add_argument("--ui-smoke",action="store_true",help=argparse.SUPPRESS)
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
    from creative_studio_lite import executable
    print("Sẵn sàng: Python, Tkinter, FFmpeg (đã thử H.264) và FFprobe.")
    print("FFmpeg: "+executable("ffmpeg"))
    print("FFprobe: "+executable("ffprobe"))
    print("Chế độ dựng clip có sẵn không cần Ollama, ComfyUI, Piper hoặc Whisper.")
    if args.check:return 0
    try:
        if args.self_test:
            self_test()
        else:
            from creative_studio_lite import gui
            gui(smoke=args.ui_smoke)
    except Exception as error:
        print("Không hoàn thành tác vụ Creative Studio Lite: "+str(error),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())


