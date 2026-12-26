import unittest
from pathlib import Path
import tempfile
import shutil
import subprocess
from assembly_workflow import parse_command,read_subtitles
from creative_studio_lite import assemble,probe

class WorkflowTests(unittest.TestCase):
    def test_command(self):
        plan=parse_command("Dựng 5 clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16; chèn phụ đề; xuất MP4",5,audio=True,subtitles=True)
        self.assertEqual((plan.count,plan.mute,plan.ratio,plan.use_subtitles,plan.use_audio),(5,True,"9:16",True,True))
        for bad in ["Dựng 4 clip","Dựng 5 clip; tạo giọng nữ","Dựng 5 clip; chèn phụ đề","Dựng 5 clip; 9:16; 1:1","Dựng 5 clip; dùng AI trả phí"]:
            with self.assertRaises(ValueError):parse_command(bad,5)
        with self.assertRaises(ValueError):parse_command("Dựng 5 clip; giữ âm thanh gốc",5,audio=True)
    def test_transition_command(self):
        plan=parse_command("Dựng 3 clip; chuyển cảnh 300ms; xuất MP4",3)
        self.assertEqual(plan.transition_ms,300)
        self.assertEqual(parse_command("Dựng 3 clip; không chuyển cảnh",3,transition_ms=500).transition_ms,0)
        for command,count in [("Dựng 1 clip; chuyển cảnh nhẹ",1),("Dựng 3 clip; chuyển cảnh 100ms",3),("Dựng 3 clip; chuyển cảnh nhẹ; không chuyển cảnh",3)]:
            with self.assertRaises(ValueError):parse_command(command,count)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_dialogue_alignment(self):
        import array
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); clips=[]
            for i in range(1,3):
                video=base/f"shot-{i}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
                clips.append(video)
            voice=base/"voice.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=frequency=600:duration=0.4","-c:a","pcm_s16le",str(voice)],check=True)
            out=assemble(clips,base/"dub.mp4",mute=True,transition_ms=200,dialogue={clips[1]:(voice,"Ninh: Chúc mừng năm mới!")},progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),1.8,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-map","0:a","-ar","48000","-ac","1","-f","s16le","-"])
            samples=array.array("h",raw)
            self.assertLess(max(abs(v) for v in samples[4800:24000]),50)
            self.assertGreater(max(abs(v) for v in samples[52800:62400]),500)
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","1.2","-i",str(out),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            self.assertGreater(max(frame),100)
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):
                assemble(clips,target,mute=False,dialogue={clips[1]:(voice,"Lời thoại")},progress=lambda _:None)
            self.assertFalse(target.exists())
            long_voice=base/"long.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=frequency=600:duration=0.9","-c:a","pcm_s16le",str(long_voice)],check=True)
            with self.assertRaisesRegex(ValueError,"Lời thoại cảnh 2 dài hơn"):
                assemble(clips,target,mute=True,transition_ms=300,dialogue={clips[1]:(long_voice,"Lời thoại")},progress=lambda _:None)
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_crossfade(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); clips=[]
            for i,color in enumerate(("red","blue","green"),1):
                video=base/f"shot-{i}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=1","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","1","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(video)],check=True)
                clips.append(video)
            out=assemble(clips,base/"fade.mp4",ratio="16:9",transition_ms=300,progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),2.4,delta=.1)
            self.assertTrue(any(x["codec_type"]=="audio" for x in data["streams"]))
            raw=subprocess.check_output(["ffmpeg","-v","error","-ss","0.85","-i",str(out),"-frames:v","1","-vf","scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(raw[0],60);self.assertGreater(raw[2],60)
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):assemble([clips[0]],target,transition_ms=300,progress=lambda _:None)
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_subtitles(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            video=base/"shot-1.mp4"
            srt=base/"Chúc mừng.srt"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
            srt.write_text("1\n00:00:00,100 --> 00:00:00,800\nChúc mừng năm mới\n",encoding="utf-8")
            self.assertEqual(read_subtitles(srt)[1],.8)
            out=assemble([video],base/"withsubs.mp4",ratio="9:16",mute=True,subtitles=srt,progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),1,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-ss","0.4","-i",str(out),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            self.assertGreater(max(raw),100) # bright text actually burned into black frame
            srt.write_text("1\n00:00:00,100 --> 00:00:02,800\nToo long\n",encoding="utf-8")
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):assemble([video],target,mute=True,subtitles=srt,progress=lambda _:None)
            self.assertFalse(target.exists())

if __name__=="__main__":unittest.main()
