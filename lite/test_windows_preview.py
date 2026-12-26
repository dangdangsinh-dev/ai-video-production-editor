import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from build_windows_preview import build_preview, FILES
from launch_windows import check_requirements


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

    def test_missing_source_does_not_create_package(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"package"
            with self.assertRaisesRegex(ValueError,"Missing or linked file"):build_preview(base,dest,"local")
            self.assertFalse(dest.exists())


if __name__=="__main__":unittest.main()
