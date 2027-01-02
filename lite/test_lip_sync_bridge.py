import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from unittest.mock import patch

from creative_studio_lite import probe
from lip_sync_bridge import facefusion_command, run_lip_sync, _run_engine, check_lip_sync_setup, engine_environment, suggest_python

FFMPEG=shutil.which("ffmpeg")
FFPROBE=shutil.which("ffprobe")
MOCK_CHANGED_IMAGE="subprocess.run(['ffmpeg','-v','error','-i',a[a.index('--target-path')+1],'-vf','drawbox=x=0:y=0:w=24:h=24:color=red:t=fill','-c:v','libx264','-pix_fmt','yuv420p','-threads','1',a[a.index('--output-path')+1]],check=True)\n"


class LipSyncTests(unittest.TestCase):
    @unittest.skipUnless(FFMPEG and FFPROBE,"FFmpeg required")
    def test_middle_scene_crossfade_pcm_review_import_and_reopened_project(self):
        from comfy_bridge import inspect_movie_scene_voice,scene_voice_lip_sync_window,import_movie_scene_lip_sync,save_existing_movie_draft
        from lip_sync_bridge import seal_lip_sync_result,LIP_SYNC_METADATA_KEY
        from scene_progress import review_existing_assembly,progress_value,scene_review_digest
        from creative_studio_lite import load_edit_project,render_edit_project
        from quality_check import audit_project
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"scenes";folder.mkdir()
            clips=[folder/f"shot-{n:03}.mp4" for n in (1,2,3)];voice=base/"voice.wav"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1.6",
                "-f","lavfi","-i","sine=frequency=400:duration=1.6","-c:v","libx264","-pix_fmt","yuv420p",
                "-c:a","aac","-shortest",str(clips[0])],check=True)
            for clip in clips[1:]:shutil.copyfile(clips[0],clip)
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=0.6",str(voice)],check=True)
            originals=[p.read_bytes() for p in clips];voice_bytes=voice.read_bytes()
            plan={"ratio":"16:9","shots":[{"shot":n} for n in (1,2,3)]}
            state=progress_value(plan,set(),{n:scene_review_digest(folder,3,n)[1] for n in (1,2,3)})
            reviewed=review_existing_assembly(plan,state,folder)
            timing=inspect_movie_scene_voice(folder,3,2,voice,300)
            self.assertEqual(scene_voice_lip_sync_window(timing),(300,300))
            self.assertEqual(scene_voice_lip_sync_window(inspect_movie_scene_voice(folder,3,1,voice,300)),(0,300))
            self.assertEqual(scene_voice_lip_sync_window(inspect_movie_scene_voice(folder,3,3,voice,300)),(300,0))
            repo=base/"engine";repo.mkdir()
            # Mock FaceFusion verifies the actual WAV delivered to inference.
            # It alters a synthetic frame only; it cannot attest to real lip motion.
            (repo/"facefusion.py").write_text(
                "import sys,subprocess,wave\na=sys.argv\n"
                "with wave.open(a[a.index('--source-paths')+1],'rb') as w:\n"
                " assert w.getframerate()==16000 and w.getnchannels()==1\n"
                " pcm=w.readframes(w.getnframes())\n"
                " assert not any(pcm[:4800*2]) and any(pcm[4800*2:14400*2]) and not any(pcm[14400*2:])\n"
                +MOCK_CHANGED_IMAGE,encoding="utf-8")
            result=run_lip_sync(clips[1],voice,sys.executable,repo,base,progress=lambda _:None,
                                speech_delay_ms=300,speech_tail_ms=300)
            sealed=seal_lip_sync_result(result)
            self.assertEqual((result.speech_delay_ms,result.speech_tail_ms),(300,300))
            self.assertEqual((result.assessment.compared_frames,result.assessment.changed_frames),(15,15))
            self.assertEqual((result.assessment.active_frames,result.assessment.active_changed_frames),(15,15))
            def tone(path,start,end,hz):
                raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(path),"-vn","-ac","1","-ar","16000","-f","s16le","-"])
                values=struct.unpack("<"+"h"*(len(raw)//2),raw)[int(start*16000):int(end*16000)]
                return 2*abs(sum(v*complex(math.cos(2*math.pi*hz*i/16000),math.sin(2*math.pi*hz*i/16000)) for i,v in enumerate(values)))/len(values)/32768
            self.assertLess(tone(result.review,.08,.23,900),.005)
            self.assertGreater(tone(result.review,.40,.65,900),.02)
            self.assertLess(tone(result.review,1.05,1.25,900),.005)
            self.assertGreater(tone(result.editor,.40,.65,400),.02)
            self.assertLess(tone(result.editor,.40,.65,900),.005)
            wrong=inspect_movie_scene_voice(folder,3,2,voice,200)
            with self.assertRaisesRegex(ValueError,"mờ chồng"):
                import_movie_scene_lip_sync(wrong,sealed,folder,plan=plan,review_guard=(state,reviewed))
            self.assertEqual([p.read_bytes() for p in clips],originals)
            target,backup,updated,checked,warning=import_movie_scene_lip_sync(timing,sealed,folder,plan=plan,review_guard=(state,reviewed))
            self.assertIsNone(warning);self.assertEqual(target,clips[1]);self.assertEqual(backup.read_bytes(),originals[1])
            self.assertEqual(checked["approved"],(1,3));self.assertEqual(updated["redo"],[2])
            with patch("creative_studio_lite.record_recent_project",return_value=""):
                draft,_=save_existing_movie_draft(plan,folder,base/"draft.cstudio.json",True,
                    dialogue={2:(voice,"Xin chào")},transition_ms=300,voice_volume=74,ambient_volume=37,review_guard=(updated,checked))
                reopened=load_edit_project(draft)
                self.assertEqual((reopened.transition_ms,reopened.voice_volume,reopened.ambient_volume),(300,74,37))
                self.assertEqual(reopened.dialogue,{target:(voice,"Xin chào")})
                def alignment(project):return [(level,msg) for level,code,msg in audit_project(project).issues if code=="lip_sync_alignment"]
                self.assertEqual([x[0] for x in alignment(reopened)],["info"])
                self.assertEqual([x[0] for x in alignment(replace(reopened,transition_ms=200))],["warning"])
                self.assertEqual([x[0] for x in alignment(replace(reopened,clips=(target,clips[0],clips[2]),manual_order=True))],["warning"])
                voice.write_bytes(voice_bytes+b"changed")
                self.assertEqual([x[0] for x in alignment(reopened)],["warning"])
                voice.write_bytes(voice_bytes)
                movie=render_edit_project(draft,base/"film.mp4",progress=lambda _:None,verify=True)
            self.assertNotIn(LIP_SYNC_METADATA_KEY,probe(movie,FFPROBE).get("format",{}).get("tags",{}))
            # Scene 2 starts at 1.3s, but its non-overlap speech starts at 1.6s.
            self.assertLess(tone(movie,1.39,1.49,900),.005)
            self.assertGreater(tone(movie,1.75,1.95,900),.01)
            self.assertGreater(tone(movie,1.75,1.95,400),.005)
            self.assertEqual(voice.read_bytes(),voice_bytes)
            self.assertEqual(clips[0].read_bytes(),originals[0]);self.assertEqual(clips[2].read_bytes(),originals[2])

    def test_command_is_cpu_edtalk_only_and_local(self):
        work=Path("test")
        command=facefusion_command("python","facefusion.py",work/"speech.wav",work/"target.mp4",work/"result.mp4",work)
        for flag,value in (("--processors","lip_syncer"),("--lip-syncer-model","edtalk_256"),
                           ("--execution-providers","cpu"),("--execution-thread-count","1"),
                           ("--video-memory-strategy","strict"),("--face-selector-mode","one")):
            self.assertEqual(command[command.index(flag)+1],value)
        self.assertNotIn("face_swapper",command)

    def test_setup_probe_checks_cpu_and_cli_without_inference(self):
        help_text="--source-paths --target-path --output-path --processors --lip-syncer-model --execution-providers --execution-thread-count --video-memory-strategy edtalk_256"
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d);(repo/"facefusion.py").write_text("# mock",encoding="utf-8")
            with patch("lip_sync_bridge.executable",side_effect=lambda n:n), patch("lip_sync_bridge.available_ram_mib",return_value=1700):
                with patch("lip_sync_bridge._run_child",side_effect=["CSTUDIO_CPU_OK",help_text]) as child:
                    report=check_lip_sync_setup(sys.executable,repo)
                    self.assertIn("RAM thấp",report.status)
                    self.assertTrue(child.call_args_list[1].args[0][-2:]==["headless-run","--help"])
                with patch("lip_sync_bridge._run_child",side_effect=["CSTUDIO_CPU_OK","--processors"]):
                    with self.assertRaisesRegex(RuntimeError,"EDTalk"):check_lip_sync_setup(sys.executable,repo)
                with patch("lip_sync_bridge._run_child",return_value="missing"):
                    with self.assertRaisesRegex(RuntimeError,"ONNX"):check_lip_sync_setup(sys.executable,repo)

    def test_environment_suggestion_uses_local_venv(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d);python=repo/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
            python.parent.mkdir(parents=True);python.touch()
            self.assertEqual(suggest_python(repo),Path(os.path.abspath(python)))
            with patch.dict(os.environ,{"PYTHONHOME":"wrong","PYTHONPATH":"wrong","CONDA_PREFIX":"wrong"}):
                env=engine_environment(python,"ffmpeg")
            self.assertNotIn("PYTHONHOME",env)
            self.assertNotIn("PYTHONPATH",env)
            self.assertNotIn("CONDA_PREFIX",env)
            self.assertEqual(env["OMP_NUM_THREADS"],"1")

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
            video=base/"shot-001.mp4";voice=base/"Giọng đọc.wav"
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
            self.assertEqual(set(p.name for p in result.folder.iterdir()),{result.review.name,result.editor.name,result.comparison.name,result.report.name})
            self.assertEqual((result.assessment.compared_frames,result.assessment.changed_frames),(15,0))
            self.assertEqual((result.assessment.active_frames,result.assessment.active_changed_frames),(15,0))
            self.assertFalse(result.assessment.can_import)
            self.assertIn("không chứng minh",result.report.read_text(encoding="utf-8"))
            compared=next(s for s in probe(result.comparison,FFPROBE)["streams"] if s["codec_type"]=="video")
            self.assertEqual((compared["width"],compared["height"]),(320,90))
            from comfy_bridge import inspect_movie_scene_voice,import_movie_scene_lip_sync
            from lip_sync_bridge import seal_lip_sync_result
            timing=inspect_movie_scene_voice(base,1,1,voice,0)
            with self.assertRaisesRegex(ValueError,"không đổi"):
                import_movie_scene_lip_sync(timing,seal_lip_sync_result(result),base)
            self.assertEqual([x.resolve() for x in output.iterdir()],[result.folder.resolve()])
            self.assertEqual((video.read_bytes(),voice.read_bytes()),before)
            def magnitude(path,hz):
                raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(path),"-vn","-ac","1","-ar","16000","-f","s16le","-"])
                values=struct.unpack("<"+"h"*(len(raw)//2),raw)[1600:6400]
                return 2*abs(sum(v*complex(math.cos(2*math.pi*hz*i/16000),math.sin(2*math.pi*hz*i/16000)) for i,v in enumerate(values)))/len(values)/32768
            self.assertGreater(magnitude(result.review,900),.02)
            self.assertLess(magnitude(result.review,400),.005)
            self.assertGreater(magnitude(result.editor,400),.02)
            self.assertLess(magnitude(result.editor,900),.005)
            with self.assertRaisesRegex(ValueError,"mờ chồng"):
                run_lip_sync(video,voice,sys.executable,repo,output,speech_delay_ms=500,speech_tail_ms=500)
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
            self.assertEqual([x.resolve() for x in output.iterdir()],[result.folder.resolve()])
            (repo/"facefusion.py").write_text("raise SystemExit(2)\n",encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError,"FaceFusion"):
                run_lip_sync(video,voice,sys.executable,repo,output,progress=lambda _:None)
            self.assertEqual([x.resolve() for x in output.iterdir()],[result.folder.resolve()])

    def test_activity_pcm_exact_grid_and_cancellation(self):
        from lip_sync_bridge import _active_pcm_frames
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"input.wav"
            with wave.open(str(path),"wb") as w:
                w.setparams((1,2,16000,0,"NONE","not compressed"))
                # Four 40ms frames: silence, too quiet, active, negative active.
                w.writeframes(struct.pack("<2560h",*([0]*640+[1]*640+[300]*640+[-300]*640)))
            cancel=threading.Event()
            self.assertEqual(_active_pcm_frames(path,0,4,cancel),(2,3))
            self.assertEqual(_active_pcm_frames(path,1,3,cancel),(2,))
            cancel.set()
            with self.assertRaisesRegex(RuntimeError,"Đã dừng"):_active_pcm_frames(path,0,4,cancel)

    @unittest.skipUnless(FFMPEG and FFPROBE,"FFmpeg required")
    def test_silent_voice_stops_before_inference_and_silence_only_changes_cannot_import(self):
        from comfy_bridge import inspect_movie_scene_voice,import_movie_scene_lip_sync
        from lip_sync_bridge import seal_lip_sync_result
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"scenes";folder.mkdir();out=base/"results";out.mkdir()
            video=folder/"shot-001.mp4";voice=base/"voice.wav"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=25:d=1.2",
                "-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
            repo=base/"engine";repo.mkdir();(repo/"facefusion.py").write_text("# mock\n",encoding="utf-8")
            def write_voice(samples):
                with wave.open(str(voice),"wb") as w:
                    w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(struct.pack(f"<{len(samples)}h",*samples))
            write_voice([0]*12800)
            with patch("lip_sync_bridge._run_engine") as run:
                with self.assertRaisesRegex(ValueError,"im lặng"):
                    run_lip_sync(video,voice,sys.executable,repo,out,progress=lambda _:None)
                run.assert_not_called()
            self.assertEqual(list(out.iterdir()),[])
            # First 8 frames contain signal, the following 12 are silent. Only
            # change picture after the active region; lossless encoding avoids
            # counting compression noise as a change in this synthetic fixture.
            write_voice([1200,-1200]*2560+[0]*7680)
            (repo/"facefusion.py").write_text(
                "import sys,subprocess\na=sys.argv\n"
                "subprocess.run(['ffmpeg','-v','error','-i',a[a.index('--target-path')+1],'-vf',"
                "\"drawbox=x=0:y=0:w=24:h=24:color=red:t=fill:enable='gte(t,0.32)'\","
                "'-c:v','libx264','-crf','0','-pix_fmt','yuv420p','-threads','1',a[a.index('--output-path')+1]],check=True)\n",encoding="utf-8")
            original=video.read_bytes()
            result=run_lip_sync(video,voice,sys.executable,repo,out,progress=lambda _:None)
            a=result.assessment
            self.assertEqual((a.compared_frames,a.active_frames,a.active_changed_frames),(20,8,0))
            self.assertGreater(a.changed_frames,0);self.assertFalse(a.can_import)
            timing=inspect_movie_scene_voice(folder,1,1,voice,0)
            with self.assertRaisesRegex(ValueError,"không đổi tại phần có tín hiệu"):
                import_movie_scene_lip_sync(timing,seal_lip_sync_result(result),folder)
            self.assertEqual(video.read_bytes(),original)


    def test_result_digest_accepts_stable_handle_ctime_difference_but_not_mutation(self):
        from lip_sync_bridge import _result_digest
        from creative_studio_lite import input_stat_signature
        from types import SimpleNamespace
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            path=Path(d).resolve()/"result.mp4";path.write_bytes(b"video result")
            info=path.stat();signature=input_stat_signature(info)
            def handle(ctime):return SimpleNamespace(st_size=info.st_size,st_mtime_ns=info.st_mtime_ns,
                st_ctime_ns=ctime,st_dev=info.st_dev,st_ino=info.st_ino)
            with patch("lip_sync_bridge.os.fstat",return_value=handle(signature[2]+100)):
                self.assertEqual(_result_digest(path,threading.Event()),hashlib.sha256(b"video result").hexdigest())
            with patch("lip_sync_bridge.os.fstat",side_effect=[handle(signature[2]+100),handle(signature[2]+200)]):
                with self.assertRaises(ValueError):_result_digest(path,threading.Event())

    @unittest.skipUnless(FFMPEG and FFPROBE,"FFmpeg required")
    def test_scene_handoff_preserves_ambient_and_other_approval_rejects_stale_results(self):
        from comfy_bridge import inspect_movie_scene_voice,import_movie_scene_lip_sync
        from lip_sync_bridge import seal_lip_sync_result
        from scene_progress import review_existing_assembly,progress_value,approval_map,scene_review_digest
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"scenes";folder.mkdir()
            video=folder/"shot-001.mp4";other=folder/"shot-002.mp4";voice=base/"voice.wav"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1.5",
                "-f","lavfi","-i","sine=frequency=400:duration=1.5","-c:v","libx264","-pix_fmt","yuv420p",
                "-c:a","aac","-shortest",str(video)],check=True)
            shutil.copyfile(video,other)
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","sine=frequency=900:duration=0.6",str(voice)],check=True)
            original=video.read_bytes();other_bytes=other.read_bytes();voice_bytes=voice.read_bytes()
            plan={"ratio":"16:9","shots":[{"shot":1},{"shot":2}]}
            approvals={n:scene_review_digest(folder,2,n)[1] for n in (1,2)}
            state=progress_value(plan,set(),approvals);checked=review_existing_assembly(plan,state,folder)
            timing=inspect_movie_scene_voice(folder,2,1,voice,0)
            repo=base/"engine";repo.mkdir()
            (repo/"facefusion.py").write_text("import sys,subprocess\na=sys.argv\n"+MOCK_CHANGED_IMAGE,encoding="utf-8")
            result=run_lip_sync(video,voice,sys.executable,repo,base,progress=lambda _:None)
            sealed=seal_lip_sync_result(result)
            # Tampering with the preview, editor result, or original scene cannot publish.
            for path in (result.review,result.editor,result.comparison,result.report,video):
                content=path.read_bytes();path.write_bytes(content+b"changed")
                with self.assertRaises((ValueError,RuntimeError)):
                    import_movie_scene_lip_sync(timing,sealed,folder,plan=plan,review_guard=(state,checked))
                path.write_bytes(content)
                self.assertEqual(list(folder.glob("creative-studio-backup-*")),[])
                timing=inspect_movie_scene_voice(folder,2,1,voice,0)
                checked=review_existing_assembly(plan,state,folder)
            video.write_bytes(original+b"different source")
            wrong_source=inspect_movie_scene_voice(folder,2,1,voice,0)
            with self.assertRaisesRegex(ValueError,"không khớp clip gốc"):
                import_movie_scene_lip_sync(wrong_source,sealed,folder)
            video.write_bytes(original)
            timing=inspect_movie_scene_voice(folder,2,1,voice,0)
            checked=review_existing_assembly(plan,state,folder)
            later=inspect_movie_scene_voice(folder,2,2,voice,300)
            with self.assertRaisesRegex(ValueError,"mờ chồng"):
                import_movie_scene_lip_sync(later,sealed,folder,plan=plan,review_guard=(state,checked))
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):import_movie_scene_lip_sync(timing,sealed,folder,cancelled=cancel)
            self.assertEqual(video.read_bytes(),original)
            target,backup,updated,review,warning=import_movie_scene_lip_sync(timing,sealed,folder,plan=plan,review_guard=(state,checked))
            self.assertIsNone(warning);self.assertEqual(target,video);self.assertEqual(backup.read_bytes(),original)
            self.assertEqual(video.read_bytes(),result.editor.read_bytes());self.assertNotEqual(video.read_bytes(),result.review.read_bytes())
            self.assertEqual(other.read_bytes(),other_bytes);self.assertEqual(voice.read_bytes(),voice_bytes)
            self.assertEqual(updated["redo"],[1]);self.assertEqual(approval_map(updated),{2:approvals[2]})
            self.assertEqual(review["approved"],(2,));self.assertEqual(dict(review["hashes"])[1],sealed.editor_sha256)
            # The imported audio is still the original ambient tone, not the test speech.
            raw=subprocess.check_output([FFMPEG,"-v","error","-i",str(target),"-vn","-ac","1","-ar","16000","-f","s16le","-"])
            values=struct.unpack("<"+"h"*(len(raw)//2),raw)[1600:6400]
            def magnitude(hz):return 2*abs(sum(v*complex(math.cos(2*math.pi*hz*i/16000),math.sin(2*math.pi*hz*i/16000)) for i,v in enumerate(values)))/len(values)/32768
            self.assertGreater(magnitude(400),.02);self.assertLess(magnitude(900),.005)
            with self.assertRaises(ValueError):import_movie_scene_lip_sync(timing,sealed,folder)


class CPUSetupHelperTests(unittest.TestCase):
    def test_setup_cli_handles_legacy_console_encoding(self):
        # The real CLI configures its output; exercise that path without installing.
        with tempfile.TemporaryDirectory() as d:
            result=subprocess.run([sys.executable,str(Path(__file__).with_name("setup_facefusion_cpu.py")),d],
                capture_output=True,timeout=30,env={**os.environ,"PYTHONIOENCODING":"cp1252"})
            self.assertEqual(result.returncode,1)
            self.assertIn("DỪNG:",result.stderr.decode("utf-8"))
            self.assertFalse((Path(d)/".venv").exists())

    def test_installer_variants_and_reject_unknown(self):
        from setup_facefusion_cpu import installer_args
        self.assertEqual(installer_args("usage: install.py --onnxruntime {default,cuda} --skip-conda"),
                         ["--onnxruntime", "default", "--skip-conda"])
        self.assertEqual(installer_args("usage: install.py {default,cuda} --skip-conda"),
                         ["default", "--skip-conda"])
        for bad in ("--onnxruntime {default,cuda}", "--skip-conda {cuda}", "--skip-conda default"):
            with self.assertRaises(RuntimeError):
                installer_args(bad)

    def test_cancel_and_existing_environment_not_touched(self):
        from setup_facefusion_cpu import setup
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            for name in ("facefusion.py", "install.py", "requirements.txt"):
                (repo / name).touch()
            runner = Mock()
            with patch("setup_facefusion_cpu.sys.version_info", (3, 12, 0)), patch("setup_facefusion_cpu.struct.calcsize", return_value=8):
                self.assertIsNone(setup(repo, confirm=lambda _: "NO", run=runner, report=lambda *_:None))
                self.assertFalse((repo / ".venv").exists())
                runner.assert_not_called()
                (repo / ".venv").mkdir()
                with self.assertRaises(FileExistsError):
                    setup(repo, confirm=lambda _: "CAI DAT", run=runner, report=lambda *_:None)
                runner.assert_not_called()

    def test_install_checks_private_pip_and_cpu(self):
        from setup_facefusion_cpu import setup
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d).resolve()
            for name in ("facefusion.py", "install.py", "requirements.txt"):
                (repo / name).touch()
            python = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            pip = python.parent / ("pip.exe" if os.name == "nt" else "pip")
            calls = []
            def runner(args, **kw):
                calls.append((args, kw))
                if "-m" in args and "venv" in args:
                    python.parent.mkdir()
                    python.touch()
                    pip.touch()
                return SimpleNamespace(stdout="usage: install.py {default,cuda} --skip-conda", stderr="")
            with patch("setup_facefusion_cpu.sys.version_info", (3, 12, 0)), patch("setup_facefusion_cpu.struct.calcsize", return_value=8), patch("setup_facefusion_cpu.shutil.which", return_value=str(pip)), patch.dict(os.environ, {"PIP_TARGET":"unsafe","PYTHONPATH":"unsafe"}):
                self.assertEqual(setup(repo, confirm=lambda _: "CAI DAT", run=runner, report=lambda *_:None), python)
            self.assertEqual(calls[2][0][-2:], ["default", "--skip-conda"])
            for args, kw in calls[1:]:
                self.assertEqual(args[0], str(python))
                self.assertNotIn("PIP_TARGET", kw["env"])
                self.assertNotIn("PYTHONPATH", kw["env"])
                self.assertEqual(kw["env"]["PIP_REQUIRE_VIRTUALENV"], "1")
                self.assertEqual(kw["env"]["PATH"].split(os.pathsep)[0], str(python.parent))
            self.assertIn("CPUExecutionProvider", calls[-1][0][-1])


class LipSyncDialogDispatchTests(unittest.TestCase):
    def test_dispatch_preserves_transition_window_and_rejects_invalid_values(self):
        from lip_sync_gui import run_selected_lip_sync
        from unittest.mock import Mock
        cancel=threading.Event();progress=Mock();guard=Mock()
        fields=dict(video="clip.mp4",voice="voice.wav",repo="repo",python="python",output_parent="out")
        with patch("lip_sync_gui.check_lip_sync_setup") as check,patch("lip_sync_gui.run_lip_sync") as run:
            with self.assertRaises(ValueError):
                run_selected_lip_sync(**fields,progress=progress,cancelled=cancel,speech_delay_ms=123)
            check.assert_not_called();run.assert_not_called()
            result=run_selected_lip_sync(**fields,progress=progress,cancelled=cancel,input_guard=guard,
                                         speech_delay_ms=300,speech_tail_ms=500)
            self.assertIs(result,run.return_value)
            self.assertEqual(guard.call_count,2)
            run.assert_called_once_with(**fields,progress=progress,cancelled=cancel,speech_delay_ms=300,speech_tail_ms=500)

    def test_guarded_lip_sync_rechecks_after_setup_and_never_runs_stale_inputs(self):
        from lip_sync_gui import run_selected_lip_sync
        from unittest.mock import Mock,call
        cancel=threading.Event();progress=Mock()
        fields=dict(video="clip.mp4",voice="voice.wav",repo="repo",python="python",output_parent="out")
        with patch("lip_sync_gui.check_lip_sync_setup") as check,patch("lip_sync_gui.run_lip_sync") as run:
            ordered=Mock();guard=Mock(side_effect=[None,ValueError("Nguồn đã đổi")])
            ordered.attach_mock(guard,"guard");ordered.attach_mock(check,"check");ordered.attach_mock(run,"run")
            with self.assertRaisesRegex(ValueError,"đã đổi"):run_selected_lip_sync(**fields,progress=progress,cancelled=cancel,input_guard=guard)
            self.assertEqual(ordered.mock_calls,[call.guard(),call.check(python="python",repo="repo",cancelled=cancel),call.guard()])
            run.assert_not_called()

    def test_dialog_fields_reach_correct_engine_parameters(self):
        from lip_sync_gui import run_selected_lip_sync
        from unittest.mock import Mock, call
        cancel=threading.Event()
        progress=Mock()
        fields=dict(video="clip.mp4",voice="speech.wav",repo="D:/FaceFusion",
                    python="D:/FaceFusion/.venv/Scripts/python.exe",output_parent="D:/Output")
        with patch("lip_sync_gui.check_lip_sync_setup") as check, patch("lip_sync_gui.run_lip_sync") as run:
            ordered=Mock()
            ordered.attach_mock(check,"check")
            ordered.attach_mock(run,"run")
            result=run_selected_lip_sync(**fields,progress=progress,cancelled=cancel)
            self.assertIs(result,run.return_value)
            self.assertEqual(ordered.mock_calls,[
                call.check(python=fields["python"],repo=fields["repo"],cancelled=cancel),
                call.run(**fields,progress=progress,cancelled=cancel)])
            ordered.reset_mock()
            check.side_effect=RuntimeError("CPU không sẵn sàng")
            with self.assertRaisesRegex(RuntimeError,"CPU không"):
                run_selected_lip_sync(**fields,progress=progress,cancelled=cancel)
            run.assert_not_called()
