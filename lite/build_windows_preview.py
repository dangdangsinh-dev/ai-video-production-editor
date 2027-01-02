"""Stage a small, auditable Windows source preview, with per-file hashes."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import sys

FILES=("creative_studio_lite.py","assembly_workflow.py","production_planner.py","planning_workspace.py","scene_progress.py","scene_progress_gui.py","ai_providers.py","character_memory.py","memory_gui.py","production_assistant.py","assistant_gui.py","dialogue_assistant.py","dialogue_gui.py","mouth_blend_preview.py","SMART-DIALOGUE.md","MOUTH-BLEND-PREVIEW.md","reference_video.py","reference_gui.py","style_profiles.py","style_gui.py","style_library.py","style_library_gui.py","quality_check.py","quality_gui.py","quality_lessons.py","quality_lessons_gui.py","postflight.py","production_memory.py","production_memory_gui.py",
       "planner_gui.py","comfy_bridge.py","vietnamese_voice_bridge.py","voice_bridge_gui.py","voice_video_bridge.py","local_voice_source.py","local_voice_gui.py","local_dialogue_source.py","local_dialogue_gui.py","speech_clock.py","quick_voice.py","quick_voice_gui.py","quick_timeline_gui.py","quick_analysis.py","quick_asr.py","scene_dialogue.py","lip_sync_bridge.py","lip_sync_gui.py","video_skills.json","README.md",
       "launch_windows.py","START-WINDOWS.cmd","BAT-DAU.txt",
       "setup_facefusion_cpu.py","SETUP-FACEFUSION-CPU.cmd")


def build_preview(source,dest,commit):
    source=Path(source).resolve(strict=True)
    dest=Path(dest).absolute()
    if not re.fullmatch(r"[a-fA-F0-9]{40}|local",commit):
        raise ValueError("Invalid commit identifier")
    if dest.exists() or dest.is_symlink():raise FileExistsError("Choose a new staging folder")
    for name in FILES:
        path=source/name
        if not path.is_file() or path.is_symlink():raise ValueError("Missing or linked file: "+name)
    dest.mkdir()
    try:
        for name in FILES:shutil.copyfile(source/name,dest/name)
        (dest/"BUILD-INFO.txt").write_text("Creative Studio Lite Windows source preview\nCommit: "+commit+"\nNo bundled executable or AI model.\n",encoding="utf-8")
        hashes=[]
        for path in sorted(dest.iterdir()):
            hashes.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
        (dest/"SHA256SUMS.txt").write_text("\n".join(hashes)+"\n",encoding="ascii")
    except BaseException:
        shutil.rmtree(dest)
        raise
    return dest


def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",required=True)
    parser.add_argument("--commit",default="local")
    args=parser.parse_args()
    print(build_preview(Path(__file__).parent,args.out,args.commit))


if __name__=="__main__":main()


