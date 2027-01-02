import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import sys
from landmark_local_check import run_diagnostic,check_setup,validate_report
from mouth_landmarks import MouthGeometry,summarize_motion


def sample_report():
    rows=[MouthGeometry(.1,.75),None,MouthGeometry(.2,.75)]
    return {**summarize_motion(rows),"geometry":[{"aperture":.1,"width":.75},None,{"aperture":.2,"width":.75}],
            "status":["geometry","no unique frontal face","geometry"]}


class LocalCheckTests(unittest.TestCase):
    def test_strict_report_and_missing(self):
        r=sample_report()
        self.assertEqual(validate_report(r)["valid"],2)
        r["unknown"]=0
        with self.assertRaises(ValueError):validate_report(r)
        r=sample_report();r["status"][1]="geometry"
        with self.assertRaises(ValueError):validate_report(r)

    def test_real_child_mock_report_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"2dfan4.onnx";model.write_bytes(b"synthetic model")
            video=base/"scene.mp4";video.write_bytes(b"synthetic video")
            worker=base/"worker.py"
            payload=json.dumps(sample_report())
            worker.write_text("import sys\nif '--check-model' in sys.argv: print('{\"check\":\"ready\",\"provider\":\"CPUExecutionProvider\"}')\nelse: print("+repr(payload)+")\n",encoding="utf-8")
            output=base/"result.json"
            with patch("landmark_local_check.WORKER",worker):
                self.assertEqual(check_setup(sys.executable,model)["check"],"ready")
                out=run_diagnostic(sys.executable,model,video,output)
                self.assertEqual(out,json.loads(output.read_text()))
                self.assertTrue(out["review_only"]);self.assertEqual(out["report"]["valid"],2)
                with self.assertRaises(ValueError):run_diagnostic(sys.executable,model,video,output)
            self.assertEqual(video.read_bytes(),b"synthetic video")
            self.assertEqual(model.read_bytes(),b"synthetic model")

    def test_changed_source_rejected_and_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"2dfan4.onnx";model.write_bytes(b"model")
            video=base/"scene.mp4";video.write_bytes(b"video")
            output=base/"result.json"
            def changed(*args):
                video.write_bytes(b"new")
                return sample_report()
            with patch("landmark_local_check._run",side_effect=changed):
                with self.assertRaisesRegex(ValueError,"thay đổi"):run_diagnostic(sys.executable,model,video,output)
            self.assertFalse(output.exists())
            event=threading.Event();event.set()
            with self.assertRaisesRegex(RuntimeError,"dừng"):run_diagnostic(sys.executable,model,video,output,cancel=event)
            self.assertFalse(output.exists())


if __name__=="__main__":unittest.main()
