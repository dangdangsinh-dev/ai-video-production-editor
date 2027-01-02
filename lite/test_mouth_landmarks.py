import math
from pathlib import Path
import tempfile
import unittest
from mouth_landmarks import MouthGeometry,mouth_geometry,summarize_motion,_local_model_path,_roi_pixels


def fake_landmarks(gap=4):
    p=[[0,0] for _ in range(68)]
    for i in range(36,42):p[i]=[20,20]
    for i in range(42,48):p[i]=[60,20]
    p[48]=[25,46];p[54]=[55,46]
    for a,b,x in ((61,67,34),(62,66,40),(63,65,46)):
        p[a]=[x,46-gap/2];p[b]=[x,46+gap/2]
    return p


class LandmarksTests(unittest.TestCase):
    def test_scale_and_translation_invariant(self):
        p=fake_landmarks()
        a=mouth_geometry(p,.9)
        b=mouth_geometry([[2*x+8,2*y-2] for x,y in p],.9)
        self.assertEqual(a,b);self.assertEqual(a,MouthGeometry(.1,.75))

    def test_reject_low_quality_degenerate_or_nan(self):
        self.assertIsNone(mouth_geometry(fake_landmarks(),.3))
        self.assertIsNone(mouth_geometry([[1,1]]*68,.9))
        p=fake_landmarks();p[62]=[math.nan,0]
        self.assertIsNone(mouth_geometry(p,.9))
        self.assertIsNone(mouth_geometry(fake_landmarks()[:67],.9))

    def test_motion_and_unknown_gap(self):
        rows=[MouthGeometry(x,.75) if x is not None else None for x in (0,.05,.1,.15,None,.2,.2,.2)]
        result=summarize_motion(rows)
        self.assertEqual(result["unknown"],1)
        self.assertIsNone(result["deltas"][4]);self.assertIsNone(result["deltas"][5])
        self.assertTrue(result["motion_windows"])
        self.assertEqual(summarize_motion([None]*8)["motion_windows"],[])
        with self.assertRaises(ValueError):summarize_motion([MouthGeometry(math.nan,.5)])

    def test_model_and_roi_validation(self):
        self.assertEqual(_roi_pixels((.5,0,1,1),400,720),(200,0,400,720))
        with self.assertRaises(ValueError):_roi_pixels((.8,0,.2,1),400,720)
        with tempfile.TemporaryDirectory() as d:
            other=Path(d)/"other.onnx";other.touch()
            with self.assertRaises(ValueError):_local_model_path(other)
            named=Path(d)/"2dfan4.onnx";named.touch()
            self.assertEqual(_local_model_path(named),named.resolve())


if __name__=="__main__":unittest.main()
