import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from creative_studio_lite import assemble, ordered_inputs, probe, UI_COLORS, contrast_ratio, clip_preview

FFMPEG=shutil.which("ffmpeg")
FFPROBE=shutil.which("ffprobe")

@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg needed")
class LiteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.a=self.root/"shot-10.mp4"
        self.b=self.root/"shot-2.mp4"
        for path,color in [(self.a,"red"),(self.b,"blue")]:
            subprocess.run([FFMPEG,"-v","error","-y","-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=0.4","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True)
        self.audio=self.root/"silence.wav"
        subprocess.run([FFMPEG,"-v","error","-y","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","0.2",str(self.audio)],check=True)
    def tearDown(self):
        self.temp.cleanup()
    def test_mp4_and_order(self):
        self.assertEqual(ordered_inputs([self.a,self.b]),[self.b.resolve(),self.a.resolve()])
        out=assemble([self.a,self.b],self.root/"vertical.mp4",mute=True,progress=lambda _:None)
        data=probe(out,FFPROBE)
        video=next(s for s in data["streams"] if s["codec_type"]=="video")
        self.assertEqual((video["width"],video["height"],video["codec_name"]),(720,1280,"h264"))
        self.assertFalse(any(s["codec_type"]=="audio" for s in data["streams"]))
        self.assertAlmostEqual(float(data["format"]["duration"]),0.8,delta=0.1)
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"])
        self.assertGreater(frame[2],frame[0]) # first clip blue, sorted numerically
        original=out.read_bytes()
        with self.assertRaises(FileExistsError):assemble([self.a],out,mute=True,progress=lambda _:None)
        self.assertEqual(out.read_bytes(),original)
    def test_preview_reads_small_png_without_modifying_input(self):
        import struct
        before=self.a.read_bytes()
        png,w,h,duration=clip_preview(self.a,FFMPEG,FFPROBE)
        self.assertEqual((w,h),(160,90))
        self.assertAlmostEqual(duration,0.4,delta=0.1)
        self.assertEqual(png[:8],b"\x89PNG\r\n\x1a\n")
        tw,th=struct.unpack(">II",png[16:24])
        self.assertLessEqual(tw,300);self.assertLessEqual(th,260)
        self.assertEqual(self.a.read_bytes(),before)
        self.assertEqual(len(list(self.root.iterdir())),3)

    def test_audio_replacement(self):
        out=assemble([self.a,self.b],self.root/"with_audio.mp4",ratio="1:1",audio=self.audio,progress=lambda _:None)
        data=probe(out,FFPROBE)
        self.assertTrue(any(s["codec_name"]=="aac" for s in data["streams"]))
        self.assertAlmostEqual(float(data["format"]["duration"]),0.8,delta=0.12)
    def test_keep_audio_when_sources_silent_and_cancel(self):
        out=assemble([self.a,self.b],self.root/"keep.mp4",ratio="16:9",progress=lambda _:None)
        self.assertTrue(any(s["codec_type"]=="audio" for s in probe(out,FFPROBE)["streams"]))
        cancel=threading.Event();cancel.set()
        target=self.root/"cancel.mp4"
        with self.assertRaises(RuntimeError):assemble([self.a],target,cancelled=cancel,progress=lambda _:None)
        self.assertFalse(target.exists())

class PaletteTests(unittest.TestCase):
    def test_text_and_action_contrast(self):
        for foreground,background in [
            ("text","bg"),("text","field"),("text","panel"),("muted","bg"),
            ("primary_text","primary"),("primary_text","primary_hover"),("text","secondary"),
            ("text","secondary_hover"),("text","selection"),("disabled_text","disabled"),
            ("success","panel"),("warning","panel"),("error","panel"),("stop_text","error"),
        ]:
            with self.subTest(foreground=foreground,background=background):
                self.assertGreaterEqual(contrast_ratio(UI_COLORS[foreground],UI_COLORS[background]),4.5)
        self.assertGreaterEqual(contrast_ratio(UI_COLORS["border"],UI_COLORS["field"]),3)

if __name__=="__main__":unittest.main()
