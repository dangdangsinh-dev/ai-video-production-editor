import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest

from creative_studio_lite import probe
from lip_sync_bridge import facefusion_command, run_lip_sync, _run_engine

FFMPEG=shutil.which("ffmpeg")
FFPROBE=shutil.which("ffprobe")


class LipSyncTests(unittest.TestCase):
    def test_command_is_cpu_edtalk_only_and_local(self):
        work=Path("test")
        command=facefusion_command("python","facefusion.py",work/"speech.wav",work/"target.mp4",work/"result.mp4",work)
        for flag,value in (("--processors","lip_syncer"),("--lip-syncer-model","edtalk_256"),
                           ("--execution-providers","cpu"),("--execution-thread-count","1"),
                           ("--video-memory-strategy","strict"),("--face-selector-mode","one")):
            self.assertEqual(command[command.index(flag)+1],value)
        self.assertNotIn("face_swapper",command)

    def test_running_engine_can_be_cancelled(self):
        with tempfile.TemporaryDirectory() as d:
            cancel=threading.Event()
            timer=threading.Timer(.6,cancel.set)
            timer.start()
            try:
                with self.assertRaisesRegex(RuntimeError,"Đã dừng"):
                    _run_engine([sys.executable,"-c","import time; time.sleep(20)"],Path(d),"ffmpeg",cancel)
            finally:
                timer.cancel()
                timer.join()

    @unittest.skipUnless(FFMPEG and FFPROBE,"FFmpeg required")
    def test_local_mock_engine_preserves_original_and_creates_two_audio_versions(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/"Dự án";base.mkdir()
            video=base/"Cảnh mưa.mp4";voice=base/"Giọng đọc.wav"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1.2",
                "-f","lavfi","-i","sine=frequency=400:duration=1.2","-c:v","libx264","-pix_fmt","yuv420p",
                "-c:a","aac","-shortest",str(video)],check=True)
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=0.6",str(voice)],check=True)
            before=(video.read_bytes(),voice.read_bytes())
            repo=base/"FaceFusion mô phỏng";repo.mkdir()
            # This fake engine tests orchestration only. It does NOT generate lip motion.
            (repo/"facefusion.py").write_text(
                "import sys,shutil\nargs=sys.argv\n"
                "assert args[args.index('--execution-providers')+1]=='cpu'\n"
                "assert args[args.index('--lip-syncer-model')+1]=='edtalk_256'\n"
                "shutil.copyfile(args[args.index('--target-path')+1],args[args.index('--output-path')+1])\n",encoding="utf-8")
            output=base/"Kết quả";output.mkdir()
            result=run_lip_sync(video,voice,sys.executable,repo,output,progress=lambda _:None)
            self.assertEqual(set(p.name for p in result.folder.iterdir()),{result.review.name,result.editor.name})
            self.assertEqual(list(output.iterdir()),[result.folder])
            self.assertEqual((video.read_bytes(),voice.read_bytes()),before)
            def magnitude(path,hz):
                raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(path),"-vn","-ac","1","-ar","16000","-f","s16le","-"])
                values=struct.unpack("<"+"h"*(len(raw)//2),raw)[1600:6400]
                return 2*abs(sum(v*complex(math.cos(2*math.pi*hz*i/16000),math.sin(2*math.pi*hz*i/16000)) for i,v in enumerate(values)))/len(values)/32768
            self.assertGreater(magnitude(result.review,900),.02)
            self.assertLess(magnitude(result.review,400),.005)
            self.assertGreater(magnitude(result.editor,400),.02)
            self.assertLess(magnitude(result.editor,900),.005)
            for path in (result.review,result.editor):
                data=probe(path,FFPROBE)
                stream=next(s for s in data["streams"] if s["codec_type"]=="video")
                self.assertEqual((stream["width"],stream["height"]),(160,90))
                self.assertAlmostEqual(float(data["format"]["duration"]),1.2,delta=.13)
            cancelled=threading.Event();cancelled.set()
            with self.assertRaises(RuntimeError):
                run_lip_sync(video,voice,sys.executable,repo,output,cancelled=cancelled)
            long_voice=base/"Long.wav"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=2",str(long_voice)],check=True)
            with self.assertRaisesRegex(ValueError,"dài hơn"):
                run_lip_sync(video,long_voice,sys.executable,repo,output)
            self.assertEqual(list(output.iterdir()),[result.folder])
            (repo/"facefusion.py").write_text("raise SystemExit(2)\n",encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError,"FaceFusion"):
                run_lip_sync(video,voice,sys.executable,repo,output,progress=lambda _:None)
            self.assertEqual(list(output.iterdir()),[result.folder])
