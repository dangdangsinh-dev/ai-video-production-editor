import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from landmark_review import parse_labels, compare_report, review_file
from mouth_landmarks import MouthGeometry, summarize_motion


def sample():
    rows = [MouthGeometry(x,.75) if x is not None else None for x in [.1,.2,.3,.4,.4,.4,None,.2,.2]]
    return {**summarize_motion(rows), 'geometry':[None if x is None else {'aperture':x.aperture,'width':x.width} for x in rows],
            'status':['missing' if x is None else 'geometry' for x in rows]}


class ReviewTests(unittest.TestCase):
    def test_confusion_and_unknown(self):
        r = compare_report(sample(), '1-2:move;3:still;4:move;5:still;6-7:still;8:unknown')
        self.assertEqual((r['tp'],r['fp'],r['fn'],r['tn']), (2,1,1,1))
        self.assertEqual((r['model_unknown'],r['manual_unknown'],r['compared']), (2,1,5))
        self.assertEqual(r['coverage'], .7143)
        self.assertEqual(r['recall'], .6667)
        self.assertTrue(r['review_only'])

    def test_zero_denominator_and_unlabeled(self):
        r = compare_report(sample(), '6-7:move')
        self.assertIsNone(r['precision']);self.assertIsNone(r['recall'])
        self.assertIsNone(r['agreement']); self.assertEqual(r['coverage'],0)
        self.assertEqual(r['unlabeled'],6)

    def test_invalid_manual_labels(self):
        for text in ('0:move','1-3:move;3:still','9:still','2-1:move','1:talk','1:move;',''):
            with self.subTest(text=text), self.assertRaises(ValueError): parse_labels(text,9)

    def test_tampering_and_source_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            video=Path(d)/'clip.mp4';video.write_bytes(b'clip')
            report=Path(d)/'report.json'
            document={'schemaVersion':1,'fps':25,'review_only':True,'roi':[0,0,1,1],
                      'video_sha256':hashlib.sha256(b'clip').hexdigest(),'model_sha256':'a'*64,'report':sample()}
            report.write_text(json.dumps(document))
            self.assertEqual(review_file(report,video,'1:move')['compared'],1)
            document['report']['motion_windows']=[];report.write_text(json.dumps(document))
            with self.assertRaises(ValueError): review_file(report,video,'1:move')
            document['report']=sample();report.write_text(json.dumps(document));video.write_bytes(b'other')
            with self.assertRaisesRegex(ValueError,'SHA-256'): review_file(report,video,'1:move')


if __name__=='__main__': unittest.main()
