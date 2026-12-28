import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from build_windows_preview import build_preview, FILES
from launch_windows import check_requirements, RUNTIME_FILES
from creative_studio_lite import resolve_tool, winget_ffmpeg_pair


SOURCE=Path(__file__).resolve().parent


class WindowsPreviewTests(unittest.TestCase):
    def test_manifest_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"Creative Studio tiếng Việt"
            build_preview(SOURCE,target,"a"*40)
            expected=set(FILES)|{"BUILD-INFO.txt","SHA256SUMS.txt"}
            self.assertEqual({x.name for x in target.iterdir()},expected)
            manifest=(target/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
            self.assertEqual(len(manifest),len(expected)-1)
            for record in manifest:
                sha,name=record.split("  ",1)
                self.assertEqual(hashlib.sha256((target/name).read_bytes()).hexdigest(),sha)
            self.assertIn("a"*40,(target/"BUILD-INFO.txt").read_text(encoding="utf-8"))
            before=(target/"SHA256SUMS.txt").read_bytes()
            with self.assertRaises(FileExistsError):build_preview(SOURCE,target,"b"*40)
            self.assertEqual((target/"SHA256SUMS.txt").read_bytes(),before)
            result=subprocess.run([sys.executable,str(target/"launch_windows.py"),"--check"],cwd=target,capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr.decode("utf-8","replace")+result.stdout.decode("utf-8","replace"))

    def test_build_cli_unicode_with_ansi_console(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"Creative Studio Việt"
            env={**os.environ,"PYTHONIOENCODING":"cp1252"}
            proc=subprocess.run([sys.executable,str(SOURCE/"build_windows_preview.py"),"--out",str(target),"--commit","a"*40],
                capture_output=True,timeout=30,env=env)
            self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8","replace"))
            self.assertIn("Việt",proc.stdout.decode("utf-8"))
            self.assertTrue((target/"SHA256SUMS.txt").is_file())

    def test_packaged_self_test_real_mp4_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);target=base/"Creative Studio Việt";temp=base/"temp";temp.mkdir()
            build_preview(SOURCE,target,"local")
            before={x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in target.iterdir()}
            env={**os.environ,"PYTHONIOENCODING":"cp1252","PYTHONDONTWRITEBYTECODE":"1",
                 "TMPDIR":str(temp),"TEMP":str(temp),"TMP":str(temp)}
            proc=subprocess.run([sys.executable,str(target/"launch_windows.py"),"--self-test"],
                cwd=target,capture_output=True,timeout=120,env=env)
            self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8","replace")+proc.stdout.decode("utf-8","replace"))
            self.assertIn("KIỂM THỬ MP4 THÀNH CÔNG",proc.stdout.decode("utf-8"))
            self.assertEqual({x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in target.iterdir()},before)
            self.assertEqual(list(temp.iterdir()),[])

    def test_reports_missing_prerequisites(self):
        with tempfile.TemporaryDirectory() as d:
            run=Mock()
            issues=check_requirements(Path(d),version=(3,8,2),find_spec=lambda _:None,which=lambda _:None,run=run)
            self.assertTrue(any("Python" in x for x in issues))
            self.assertTrue(any("Tkinter" in x for x in issues))
            self.assertTrue(any("ffmpeg" in x for x in issues))
            self.assertTrue(any("ffprobe" in x for x in issues))
            self.assertTrue(any("creative_studio_lite.py" in x for x in issues))
            run.assert_not_called()

    def test_failed_or_timed_out_ffmpeg_reports_error(self):
        runner=Mock(side_effect=[SimpleNamespace(returncode=1),subprocess.TimeoutExpired("ffprobe",10)])
        issues=check_requirements(SOURCE,version=(3,12,0),find_spec=lambda _:object(),which=lambda x:x,run=runner)
        self.assertEqual(len(issues),2)
        self.assertTrue(all("không chạy được" in x for x in issues))
        self.assertEqual(runner.call_count,2)

    def test_old_ffmpeg_version_succeeds_but_encoder_rejects_preset(self):
        runner=Mock(side_effect=[SimpleNamespace(returncode=0),SimpleNamespace(returncode=0),
            SimpleNamespace(returncode=1,stderr="Unrecognized option 'preset'.",stdout="")])
        issues=check_requirements(SOURCE,version=(3,12,0),find_spec=lambda _:object(),which=lambda x:x,run=runner)
        self.assertEqual(len(issues),1)
        self.assertIn("libx264",issues[0])
        self.assertIn("Unrecognized option",issues[0])
        self.assertIn("Đang dùng: ffmpeg",issues[0])

    def test_portable_pair_takes_priority_and_partial_pair_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bin_dir=root/"ffmpeg"/"bin";bin_dir.mkdir(parents=True)
            suffix=".exe" if os.name=="nt" else ""
            first=bin_dir/("ffmpeg"+suffix);first.touch()
            with self.assertRaisesRegex(RuntimeError,"thiếu"):
                resolve_tool("ffmpeg",root,lambda name:"system-"+name)
            second=bin_dir/("ffprobe"+suffix);second.touch()
            self.assertEqual(resolve_tool("ffmpeg",root,lambda name:"system-"+name),str(first.resolve()))
            self.assertEqual(resolve_tool("ffprobe",root,lambda name:"system-"+name),str(second.resolve()))

    def test_winget_full_pair_wins_over_playwright_path(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);app=root/"studio";app.mkdir()
            packages=root/"Microsoft"/"WinGet"/"Packages"/"Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
            for version in ("7.1.1","9.0.2","10.0.0"):
                bin_dir=packages/f"ffmpeg-{version}-full_build"/"bin";bin_dir.mkdir(parents=True)
                (bin_dir/"ffmpeg.exe").touch()
                if version!="10.0.0":(bin_dir/"ffprobe.exe").touch()
            expected=packages/"ffmpeg-9.0.2-full_build"/"bin"
            wrong=lambda name: "npm/playwright/"+name
            self.assertEqual(resolve_tool("ffmpeg",app,wrong,root),str((expected/"ffmpeg.exe").resolve()))
            self.assertEqual(resolve_tool("ffprobe",app,wrong,root),str((expected/"ffprobe.exe").resolve()))
            self.assertIsNone(winget_ffmpeg_pair(root/"missing"))
            self.assertEqual(resolve_tool("ffmpeg",app,wrong,root/"missing"),wrong("ffmpeg"))

    def test_runtime_manifest_covers_all_application_modules(self):
        expected={name for name in FILES if name.endswith(".py") or name=="video_skills.json"}
        expected-={"launch_windows.py","setup_facefusion_cpu.py"}
        self.assertEqual(set(RUNTIME_FILES),expected)

    def test_partial_extraction_reports_missing_without_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"partial";target.mkdir()
            (target/"launch_windows.py").write_bytes((SOURCE/"launch_windows.py").read_bytes())
            env={**os.environ,"PYTHONPATH":"","PYTHONIOENCODING":"cp1252"}
            proc=subprocess.run([sys.executable,str(target/"launch_windows.py"),"--check"],
                cwd=target,capture_output=True,timeout=30,env=env)
            output=proc.stdout.decode("utf-8","replace")+proc.stderr.decode("utf-8","replace")
            self.assertEqual(proc.returncode,1)
            self.assertIn("Thiếu tệp",output)
            self.assertIn("creative_studio_lite.py",output)
            self.assertIn("voice_bridge_gui.py",output)
            self.assertIn("Hãy giải nén lại cả gói ZIP",output)
            self.assertNotIn("Traceback",output)

    def test_missing_lazy_dialog_is_detected_before_external_checks(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"package";build_preview(SOURCE,target,"local")
            (target/"lip_sync_gui.py").unlink()
            runner=Mock()
            issues=check_requirements(target,version=(3,12,0),find_spec=lambda _:object(),
                                      which=lambda name:name,run=runner)
            self.assertEqual(len(issues),1)
            self.assertIn("lip_sync_gui.py",issues[0])
            runner.assert_not_called()

    def test_missing_source_does_not_create_package(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"package"
            with self.assertRaisesRegex(ValueError,"Missing or linked file"):build_preview(base,dest,"local")
            self.assertFalse(dest.exists())


if __name__=="__main__":unittest.main()
