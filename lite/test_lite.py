import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from creative_studio_lite import assemble, ordered_inputs, probe, UI_COLORS, contrast_ratio, clip_preview

FFMPEG=shutil.which("ffmpeg")
FFPROBE=shutil.which("ffprobe")

@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg needed")
class LiteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        # CLI subprocesses also write recovery history. Keep that state inside
        # this case on Windows and POSIX, not in the real user's app directory.
        self.state_temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.state_temp.cleanup)
        self.test_home=Path(self.state_temp.name)
        state_env=patch.dict(os.environ,{"HOME":str(self.test_home),
                                        "USERPROFILE":str(self.test_home),
                                        "LOCALAPPDATA":str(self.test_home)})
        state_env.start()
        self.addCleanup(state_env.stop)
        self.a=self.root/"shot-10.mp4"
        self.b=self.root/"shot-2.mp4"
        for path,color in [(self.a,"red"),(self.b,"blue")]:
            subprocess.run([FFMPEG,"-v","error","-y","-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=0.4","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
        self.audio=self.root/"silence.wav"
        subprocess.run([FFMPEG,"-v","error","-y","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","0.2",str(self.audio)],check=True,timeout=30)
    def test_folder_import_renders_direct_clips_in_natural_order(self):
        from creative_studio_lite import clips_from_folder
        nested=self.root/"subfolder";nested.mkdir()
        shutil.copyfile(self.a,nested/"shot-1.mp4")
        selected=clips_from_folder(self.root)
        self.assertEqual(selected,[self.b.resolve(),self.a.resolve()])
        result=assemble(selected,self.root/"result.mp4",mute=True,progress=lambda _:None)
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(result),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[2],frame[0])
        self.assertAlmostEqual(float(probe(result,FFPROBE)["format"]["duration"]),0.8,delta=0.1)

    def test_batch_dialogue_saved_and_rendered_under_manual_order(self):
        import array,math
        from creative_studio_lite import match_dialogue_folder,EditProject,save_edit_project,load_edit_project,render_edit_project
        folder=self.root/"voices";folder.mkdir()
        for clip,frequency,line in ((self.a,440,"Chào em"),(self.b,880,"Chào anh")):
            voice=folder/(clip.stem+".wav")
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i",f"sine=frequency={frequency}:duration=0.2",str(voice)],check=True,timeout=30)
            (folder/(clip.stem+".txt")).write_text(line,encoding="utf-8")
        new,missing=match_dialogue_folder([self.a,self.b],folder,{})
        self.assertEqual(missing,[]);self.assertEqual(len(new),2)
        path=save_edit_project(self.root/"dialogue.cstudio.json",EditProject((self.a,self.b),mute=True,manual_order=True,dialogue=new))
        self.assertEqual(load_edit_project(path).dialogue,new)
        movie=render_edit_project(path,self.root/"dialogue.mp4",progress=lambda _:None)
        samples=array.array("h",subprocess.check_output([FFMPEG,"-v","error","-i",str(movie),"-map","0:a:0","-ar","48000","-ac","1","-f","s16le","-"],timeout=30))
        def signal(freq,start,end):
            chunk=samples[int(start*48000):int(end*48000)]
            return abs(sum(v*complex(math.cos(i*freq*2*math.pi/48000),math.sin(i*freq*2*math.pi/48000)) for i,v in enumerate(chunk)))
        self.assertGreater(signal(440,.05,.15),3*signal(880,.05,.15))
        self.assertGreater(signal(880,.45,.55),3*signal(440,.45,.55))
        self.assertAlmostEqual(float(probe(movie,FFPROBE)["format"]["duration"]),.8,delta=.1)

    def test_one_command_folder_dialogue_export_and_technical_review(self):
        import sys
        folder=self.root/"voices";folder.mkdir()
        for clip,line in ((self.a,"Chào em"),(self.b,"Chào anh")):
            voice=folder/(clip.stem+".wav")
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=600:duration=0.15",str(voice)],check=True,timeout=30)
            (folder/(clip.stem+".txt")).write_text(line,encoding="utf-8")
        output=self.root/"film.mp4"
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             "--clips-folder",str(self.root),"--dialogue-folder",str(folder),"--out",str(output),
             "--command","Hãy ghép tất cả clip theo số thứ tự, nhập lời thoại tự động và tạo phụ đề từ lời thoại rồi xuất video MP4 dọc và kiểm tra phim sau khi xuất nhé."]
        proc=subprocess.run(cmd,capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace")+proc.stdout.decode("utf-8",errors="replace"))
        self.assertIn("Tổng vùng lấy mẫu",proc.stdout.decode("utf-8"))
        self.assertIn("0 lỗi",proc.stdout.decode("utf-8"))
        data=probe(output,FFPROBE);self.assertTrue(any(x["codec_type"]=="audio" for x in data["streams"]))
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(output),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[2],frame[0])
        before=output.read_bytes();output.unlink()
        (folder/(self.b.stem+".txt")).unlink()
        proc=subprocess.run(cmd,capture_output=True,timeout=30)
        self.assertNotEqual(proc.returncode,0);self.assertFalse(output.exists())
        self.assertIn("Thiếu",proc.stderr.decode("utf-8",errors="replace"))
        self.assertGreater(len(before),0)

    def test_one_command_auto_media_export(self):
        import sys,array
        audio=self.root/"am-thanh-moi.wav";music=self.root/"nhac-nen.wav"
        for path,freq in ((audio,400),(music,600)):
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i",f"sine=frequency={freq}:duration=0.8",str(path)],check=True,timeout=30)
        subs=self.root/"phu-de.srt"
        subs.write_text("1\n00:00:00,000 --> 00:00:00,700\nXin chào\n",encoding="utf-8")
        output=self.root/"auto.mp4"
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             "--clips-folder",str(self.root),"--out",str(output),
             "--command","Ghép tất cả clip theo tên, tự tìm âm thanh mới, tự tìm phụ đề SRT, tự tìm nhạc nền, nhạc nền 20% rồi xuất video MP4 dọc"]
        proc=subprocess.run(cmd,capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace")+proc.stdout.decode("utf-8",errors="replace"))
        self.assertTrue(any(x["codec_type"]=="audio" for x in probe(output,FFPROBE)["streams"]))
        raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(output),"-map","0:a:0","-ar","48000","-ac","1","-f","s16le","-"],timeout=30)
        self.assertGreater(max(abs(i) for i in array.array("h",raw)),100)
        frame=subprocess.check_output([FFMPEG,"-v","error","-ss","0.2","-i",str(output),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"],timeout=30)
        self.assertGreater(max(frame),200)
        output.unlink();subs.unlink()
        proc=subprocess.run(cmd,capture_output=True,timeout=30)
        self.assertNotEqual(proc.returncode,0);self.assertFalse(output.exists())

    def test_one_command_auto_output_survives_repeat_without_overwrite(self):
        import sys
        from creative_studio_lite import clips_from_folder
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             "--clips-folder",str(self.root),
             "--command","Ghép tất cả clip theo tên rồi xuất video MP4 dọc và lưu phim tự động"]
        before={p:p.read_bytes() for p in (self.a,self.b)}
        out=self.root/"exports"
        self.assertFalse(out.exists())
        for name in ("Creative-Studio.mp4","Creative-Studio-002.mp4"):
            proc=subprocess.run(cmd,capture_output=True,timeout=90)
            self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace")+proc.stdout.decode("utf-8",errors="replace"))
            movie=out/name
            self.assertTrue(movie.is_file())
            self.assertIn(name,proc.stdout.decode("utf-8",errors="replace"))
            self.assertAlmostEqual(float(probe(movie,FFPROBE)["format"]["duration"]),.8,delta=.1)
            if name=="Creative-Studio.mp4":first=movie.read_bytes()
        self.assertEqual((out/"Creative-Studio.mp4").read_bytes(),first)
        self.assertEqual(clips_from_folder(self.root),[self.b.resolve(),self.a.resolve()])
        for path,content in before.items():self.assertEqual(path.read_bytes(),content)

    def test_command_saves_reopenable_project_and_preserves_orphan(self):
        import sys
        from creative_studio_lite import load_edit_project,render_edit_project,load_recent_projects,recent_projects_path
        script=str(Path(__file__).with_name("creative_studio_lite.py").resolve())
        srt=self.root/"phu-de.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:00,600\nXin chào\n",encoding="utf-8")
        cmd=[sys.executable,script,self.a.name,self.b.name,"--audio",self.audio.name,
             "--command","Dựng 2 clip theo thứ tự hiện tại; ghép âm thanh mới; tự tìm phụ đề SRT; tỷ lệ 1:1; xuất MP4; lưu phim tự động; lưu kế hoạch tự động"]
        result=subprocess.run(cmd,cwd=self.root,capture_output=True,timeout=90)
        self.assertEqual(result.returncode,0,result.stderr.decode("utf-8",errors="replace"))
        folder=self.root/"exports";movie=folder/"Creative-Studio.mp4"
        plan=folder/"Creative-Studio.cstudio.json"
        project=load_edit_project(plan)
        history=recent_projects_path()
        self.assertTrue(history.is_relative_to(self.test_home))
        self.assertEqual(load_recent_projects(history),[plan.resolve()])
        self.assertEqual(project.clips,(self.a.resolve(),self.b.resolve()))
        self.assertTrue(project.manual_order)
        self.assertEqual((project.ratio,project.audio,project.subtitles),("1:1",self.audio.resolve(),srt.resolve()))
        self.assertTrue(movie.is_file())
        replay=render_edit_project(plan,self.root/"replay.mp4",progress=lambda _:None)
        self.assertEqual(probe(movie,FFPROBE)["streams"][0]["width"],probe(replay,FFPROBE)["streams"][0]["width"])
        movie.unlink();before=plan.read_bytes()
        result=subprocess.run(cmd,cwd=self.root,capture_output=True,timeout=90)
        self.assertEqual(result.returncode,0,result.stderr.decode("utf-8",errors="replace"))
        self.assertFalse(movie.exists());self.assertEqual(plan.read_bytes(),before)
        self.assertTrue((folder/"Creative-Studio-002.mp4").is_file())
        self.assertTrue((folder/"Creative-Studio-002.cstudio.json").is_file())
        self.assertEqual(load_recent_projects(history),[(folder/"Creative-Studio-002.cstudio.json").resolve(),plan.resolve()])

    def test_command_saved_plan_survives_failed_encode(self):
        import sys
        from creative_studio_lite import load_edit_project,load_recent_projects,recent_projects_path
        self.a.write_bytes(b"broken video")
        output=self.root/"failed.mp4"
        result=subprocess.run([sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),str(self.a),"--out",str(output),"--command","Dựng 1 clip; xuất MP4; lưu kế hoạch tự động"],capture_output=True,timeout=60)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(output.exists())
        self.assertEqual(load_edit_project(output.with_suffix(".cstudio.json")).clips,(self.a.resolve(),))
        self.assertEqual(load_recent_projects(recent_projects_path()),[output.with_suffix(".cstudio.json").resolve()])

    def test_command_keeps_corrupt_history_and_still_exports(self):
        import sys
        from creative_studio_lite import load_edit_project,recent_projects_path
        history=recent_projects_path()
        self.assertTrue(history.is_relative_to(self.test_home))
        history.parent.mkdir(parents=True)
        previous=b'{"version":1,"projects":'
        history.write_bytes(previous)
        output=self.root/"corrupt-history.mp4"
        command=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
                 str(self.a),"--out",str(output),"--command","Dựng 1 clip; xuất MP4; lưu kế hoạch tự động"]
        result=subprocess.run(command,capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr.decode("utf-8",errors="replace"))
        self.assertIn("Không cập nhật lịch sử",result.stdout.decode("utf-8",errors="replace"))
        self.assertEqual(history.read_bytes(),previous)
        self.assertEqual(load_edit_project(output.with_suffix(".cstudio.json")).clips,(self.a.resolve(),))
        self.assertEqual(probe(output,FFPROBE)["streams"][0]["codec_name"],"h264")

    def test_command_check_only_and_mandatory_preflight_gate(self):
        import sys
        script=str(Path(__file__).with_name("creative_studio_lite.py").resolve())
        base=[sys.executable,script,"--clips-folder",str(self.root),"--command"]
        folder=self.root/"exports"
        check=subprocess.run(base+["Dựng tất cả clip; chỉ kiểm tra dự án"],capture_output=True,timeout=60)
        self.assertEqual(check.returncode,0,check.stderr.decode("utf-8",errors="replace"))
        self.assertIn("0 lỗi",check.stdout.decode("utf-8",errors="replace"))
        self.assertFalse(folder.exists())
        srt=self.root/"phu-de.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:09,000\nQuá dài\n",encoding="utf-8")
        command="Dựng tất cả clip; tự tìm phụ đề SRT; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động"
        blocked=subprocess.run(base+[command],capture_output=True,timeout=60)
        self.assertEqual(blocked.returncode,2,blocked.stderr.decode("utf-8",errors="replace"))
        self.assertIn("[Lỗi] SRT",blocked.stdout.decode("utf-8",errors="replace"))
        self.assertFalse(folder.exists())
        srt.write_text("1\n00:00:00,000 --> 00:00:00,600\nXin chào\n",encoding="utf-8")
        good=subprocess.run(base+[command],capture_output=True,timeout=90)
        self.assertEqual(good.returncode,0,good.stderr.decode("utf-8",errors="replace")+good.stdout.decode("utf-8",errors="replace"))
        self.assertTrue((folder/"Creative-Studio.mp4").is_file())
        self.assertIn("0 lỗi",good.stdout.decode("utf-8",errors="replace"))

    def test_mp4_and_order(self):
        self.assertEqual(ordered_inputs([self.a,self.b]),[self.b.resolve(),self.a.resolve()])
        out=assemble([self.a,self.b],self.root/"vertical.mp4",mute=True,progress=lambda _:None)
        data=probe(out,FFPROBE)
        video=next(s for s in data["streams"] if s["codec_type"]=="video")
        self.assertEqual((video["width"],video["height"],video["codec_name"]),(720,1280,"h264"))
        self.assertFalse(any(s["codec_type"]=="audio" for s in data["streams"]))
        self.assertAlmostEqual(float(data["format"]["duration"]),0.8,delta=0.1)
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[2],frame[0]) # first clip blue, sorted numerically
        original=out.read_bytes()
        with self.assertRaises(FileExistsError):assemble([self.a],out,mute=True,progress=lambda _:None)
        self.assertEqual(out.read_bytes(),original)
    def test_manual_clip_order_saved_and_rendered(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,render_edit_project
        project=EditProject((self.a,self.b),manual_order=True)
        dest=self.root/"manual.cstudio.json"
        save_edit_project(dest,project)
        restored=load_edit_project(dest)
        self.assertEqual(restored.clips,(self.a.resolve(),self.b.resolve()))
        self.assertTrue(restored.manual_order)
        self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["schemaVersion"],2)
        out=render_edit_project(dest,self.root/"manual.mp4",progress=lambda _:None)
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[0],frame[2]) # manual order: red first

    def test_recovered_project_preserves_actual_render_order(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,render_edit_project
        path=self.root/"original.cstudio.json"
        save_edit_project(path,EditProject((self.a,self.b),manual_order=True,mute=True))
        before=path.read_bytes();moved=self.root/"moved";moved.mkdir()
        for source in (self.a,self.b):source.rename(moved/source.name)
        recovered={};project=load_edit_project(path,recovery_folder=moved,recovered=recovered)
        self.assertEqual(len(recovered),2)
        saved=save_edit_project(self.root/"recovered.cstudio.json",project)
        out=render_edit_project(saved,self.root/"recovered.mp4",progress=lambda _:None)
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[0],frame[2])
        self.assertEqual(path.read_bytes(),before)
        self.assertAlmostEqual(float(probe(out,FFPROBE)["format"]["duration"]),0.8,delta=0.1)

    def test_command_plan_saved_reopened_and_rendered(self):
        from assembly_workflow import parse_command
        from creative_studio_lite import command_project_snapshot,save_edit_project,load_edit_project,render_edit_project
        plan=parse_command("Dựng 2 clip theo thứ tự hiện tại; tắt âm thanh gốc; không chèn âm thanh mới; tỷ lệ 9:16; xem thử phim",
                           2,ratio="16:9",mute=False,audio=True)
        project=command_project_snapshot(plan,[self.a,self.b],audio=self.audio)
        dest=self.root/"saved-plan.cstudio.json";save_edit_project(dest,project)
        reopened=load_edit_project(dest)
        self.assertEqual(reopened.clips,(self.a.resolve(),self.b.resolve()))
        self.assertEqual(reopened.ratio,"9:16");self.assertTrue(reopened.mute);self.assertIsNone(reopened.audio)
        before=dest.read_bytes()
        with self.assertRaises(FileExistsError):save_edit_project(dest,project)
        self.assertEqual(dest.read_bytes(),before)
        out=render_edit_project(dest,self.root/"saved-plan.mp4",progress=lambda _:None)
        data=probe(out,FFPROBE);video=next(s for s in data["streams"] if s["codec_type"]=="video")
        self.assertEqual((video["width"],video["height"]),(720,1280))
        self.assertFalse(any(s["codec_type"]=="audio" for s in data["streams"]))
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[0],frame[2])

    def test_command_cli_respects_explicit_input_order(self):
        import sys
        out=self.root/"command.mp4"
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             str(self.a),str(self.b),"--out",str(out),"--command",
             "Dựng 2 clip theo thứ tự hiện tại; tắt âm thanh gốc; xuất MP4"]
        proc=subprocess.run(cmd,capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace"))
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[0],frame[2])

    def test_command_cli_voice_volume_mutes_real_audio(self):
        import sys,struct
        tone=self.root/"tone.wav"
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=450:duration=1",str(tone)],check=True,timeout=30)
        out=self.root/"quiet.mp4"
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             str(self.a),str(self.b),"--out",str(out),"--audio",str(tone),"--command",
             "Dựng 2 clip; tắt âm thanh gốc; tắt giọng đọc; xuất MP4"]
        proc=subprocess.run(cmd,capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace"))
        raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-vn","-ac","1","-ar","16000","-f","s16le","-"],timeout=30)
        self.assertGreater(len(raw),1000)
        self.assertLessEqual(max(abs(x[0]) for x in struct.iter_unpack("<h",raw)),4)

    def test_command_cli_preview_uses_half_resolution_and_preserves_order(self):
        import sys
        out=self.root/"command-preview.mp4"
        cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),
             str(self.a),str(self.b),"--out",str(out),"--command",
             "Dựng 2 clip theo thứ tự hiện tại; tắt âm thanh gốc; tỷ lệ 9:16; xem thử phim"]
        proc=subprocess.run(cmd,capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace"))
        video=next(s for s in probe(out,FFPROBE)["streams"] if s["codec_type"]=="video")
        self.assertEqual((video["width"],video["height"]),(360,640))
        frame=subprocess.check_output([FFMPEG,"-v","error","-i",str(out),"-frames:v","1","-vf","crop=2:2:180:320","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
        self.assertGreater(frame[0],frame[2])
        original=out.read_bytes()
        self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=60).returncode,0)
        self.assertEqual(out.read_bytes(),original)

    def test_preflight_rejects_bad_inputs_before_render(self):
        from unittest.mock import patch
        bad=self.root/"broken.mp4";bad.write_bytes(b"not media")
        invalid_voice=self.root/"broken.wav";invalid_voice.write_bytes(b"not audio")
        captions=self.root/"long.srt";captions.write_text("1\n00:00:00,000 --> 00:00:05,000\nXin chào\n",encoding="utf-8")
        cases=[
            ([self.a,bad],{},"Không đọc được"),
            ([self.a,self.b],{"transition_ms":300},"quá ngắn"),
            ([self.a,self.b],{"subtitles":captions},"Phụ đề dài hơn"),
            ([self.a,self.b],{"mute":True,"dialogue":{self.b:(invalid_voice,"Chào em")}},"Không đọc được"),
        ]
        for n,(clips,kwargs,message) in enumerate(cases):
            out=self.root/f"failed-{n}.mp4"
            with self.subTest(message=message),patch("creative_studio_lite.run_ffmpeg") as render:
                with self.assertRaisesRegex(ValueError,message):
                    assemble(clips,out,progress=lambda _:None,**kwargs)
                render.assert_not_called()
            self.assertFalse(out.exists())
        self.assertFalse(any(p.name.startswith(".creative-studio-") for p in self.root.iterdir()))

    def test_preflight_warns_number_gaps_and_keeps_selected_clips(self):
        info={};messages=[]
        out=assemble([self.a,self.b],self.root/"gaps.mp4",review_info=info,progress=messages.append)
        self.assertTrue(out.is_file())
        self.assertTrue(any("thiếu số cảnh" in x for x in info["inputWarnings"]))
        self.assertTrue(any("Cảnh báo:" in x for x in messages))
        self.assertAlmostEqual(float(probe(out,FFPROBE)["format"]["duration"]),.8,delta=.1)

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
    def test_replacement_long_audio_is_trimmed_to_video(self):
        voice=self.root/"long.wav"
        subprocess.run([FFMPEG,"-nostdin","-v","error","-f","lavfi","-i",
            "sine=frequency=450:duration=2",str(voice)],check=True,timeout=30)
        out=assemble([self.a,self.b],self.root/"trimmed.mp4",audio=voice,progress=lambda _:None)
        data=probe(out,FFPROBE)
        video=next(x for x in data["streams"] if x["codec_type"]=="video")
        audio=next(x for x in data["streams"] if x["codec_type"]=="audio")
        self.assertAlmostEqual(float(video["duration"]),0.8,delta=0.1)
        self.assertAlmostEqual(float(audio["duration"]),0.8,delta=0.1)
        self.assertEqual(int(video["nb_frames"]),24)

    def test_mix_keeps_original_under_voice_and_after_voice_ends(self):
        import math,struct
        clip=self.root/"rain.mp4";voice=self.root/"speech.wav"
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1.2",
            "-f","lavfi","-i","sine=frequency=400:duration=1.2","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(clip)],check=True,timeout=30)
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=0.5",str(voice)],check=True,timeout=30)
        original=clip.read_bytes();recording=voice.read_bytes()
        mixed=assemble([clip],self.root/"mixed.mp4",ratio="1:1",mute=True,audio=voice,ambient_volume=37,progress=lambda _:None)
        replaced=assemble([clip],self.root/"replace.mp4",ratio="1:1",mute=True,audio=voice,progress=lambda _:None)
        dubbed=assemble([clip],self.root/"dubbed.mp4",ratio="1:1",mute=True,dialogue={clip:(voice,"Xin chào")},ambient_volume=25,progress=lambda _:None)
        preview=assemble([clip],self.root/"preview.mp4",ratio="1:1",mute=True,audio=voice,ambient_volume=37,preview=True,progress=lambda _:None)
        for out,expected_size in ((preview,(360,360)),(mixed,(720,720))):
            video=next(stream for stream in probe(out,FFPROBE)["streams"] if stream["codec_type"]=="video")
            self.assertEqual((video["width"],video["height"]),expected_size)
        def magnitude(path,hz,start,end):
            raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(path),"-vn","-ac","1","-ar","16000","-f","s16le","-"],timeout=30)
            values=struct.unpack("<"+"h"*(len(raw)//2),raw)[int(start*16000):int(end*16000)]
            return 2*abs(sum(v*complex(math.cos(2*math.pi*hz*i/16000),math.sin(2*math.pi*hz*i/16000)) for i,v in enumerate(values)))/len(values)/32768
        for out in (mixed,dubbed,preview):
            self.assertGreater(magnitude(out,400,.15,.35),.005)
            self.assertGreater(magnitude(out,900,.15,.35),.02)
            self.assertGreater(magnitude(out,400,.75,.95),.005)
            self.assertLess(magnitude(out,900,.75,.95),.005)
            self.assertAlmostEqual(float(probe(out,FFPROBE)["format"]["duration"]),1.2,delta=.1)
        bed=self.root/"bed-test.wav"
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=600:duration=1.2",str(bed)],check=True,timeout=30)
        from assembly_workflow import parse_mix_command
        levels=parse_mix_command("Giữ tiếng môi trường ở 37%; giảm giọng đọc xuống 50%; đặt nhạc nền 40%",
                                 has_voice=True,has_music=True)
        reduced=assemble([clip],self.root/"quieter-preview.mp4",ratio="1:1",mute=True,audio=voice,
            music=bed,preview=True,progress=lambda _:None,**levels)
        silenced=assemble([clip],self.root/"silent-dub.mp4",ratio="1:1",mute=True,dialogue={clip:(voice,"Xin chào")},
            ambient_volume=37,voice_volume=0,music=bed,music_volume=40,preview=True,progress=lambda _:None)
        self.assertAlmostEqual(magnitude(reduced,900,.15,.35)/magnitude(mixed,900,.15,.35),.5,delta=.12)
        for out in (reduced,silenced):
            self.assertAlmostEqual(magnitude(out,400,.15,.35)/magnitude(mixed,400,.15,.35),1,delta=.2)
            self.assertGreater(magnitude(out,600,.5,.7),.01)
            self.assertAlmostEqual(float(probe(out,FFPROBE)["format"]["duration"]),1.2,delta=.1)
        self.assertLess(magnitude(silenced,900,.15,.35),.005)
        invalid=self.root/"invalid-volume.mp4"
        with self.assertRaises(ValueError):assemble([clip],invalid,voice_volume=101,progress=lambda _:None)
        self.assertFalse(invalid.exists())
        self.assertLess(magnitude(replaced,400,.15,.35),.005)
        self.assertEqual(clip.read_bytes(),original);self.assertEqual(voice.read_bytes(),recording)
    def test_preview_with_transition_music_and_subtitle(self):
        clips=[]
        for i in range(2):
            clip=self.root/f"scene-{i}.mp4"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1",
                "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
            clips.append(clip)
        signal=self.root/"background-test.wav"
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=600:duration=1",str(signal)],check=True,timeout=30)
        srt=self.root/"caption.srt"
        srt.write_text("1\n00:00:00,100 --> 00:00:01,300\nXin chào\n",encoding="utf-8")
        target=self.root/"preview.mp4"
        assemble(clips,target,ratio="9:16",mute=True,transition_ms=300,music=signal,music_volume=40,
                 subtitles=srt,preview=True,progress=lambda _:None)
        data=probe(target,FFPROBE)
        video=next(stream for stream in data["streams"] if stream["codec_type"]=="video")
        self.assertEqual((video["width"],video["height"]),(360,640))
        self.assertTrue(any(stream["codec_type"]=="audio" for stream in data["streams"]))
        self.assertAlmostEqual(float(data["format"]["duration"]),1.7,delta=.1)
        frame=subprocess.check_output([FFMPEG,"-v","error","-ss","0.9","-i",str(target),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"],timeout=30)
        self.assertGreater(max(frame),100)
        before=target.read_bytes()
        with self.assertRaises(FileExistsError):assemble(clips,target,preview=True,progress=lambda _:None)
        self.assertEqual(target.read_bytes(),before)
        cancel=threading.Event();cancel.set()
        cancelled=self.root/"cancel-preview.mp4"
        with self.assertRaises(RuntimeError):assemble(clips,cancelled,preview=True,cancelled=cancel,progress=lambda _:None)
        self.assertFalse(cancelled.exists())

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
            ("muted","field"),("muted","panel"),("text","secondary_hover"),
            ("text","selection"),("disabled_text","disabled"),("stop_text","error"),
            ("success","panel"),("warning","panel"),("error","panel"),
            ("text","secondary_hover"),("text","selection"),("disabled_text","disabled"),
            ("success","panel"),("warning","panel"),("error","panel"),("stop_text","error"),
        ]:
            with self.subTest(foreground=foreground,background=background):
                self.assertGreaterEqual(contrast_ratio(UI_COLORS[foreground],UI_COLORS[background]),4.5)
        self.assertGreaterEqual(contrast_ratio(UI_COLORS["border"],UI_COLORS["field"]),3)

if __name__=="__main__":unittest.main()

