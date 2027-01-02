import json
import math
from pathlib import Path
import shutil
import subprocess
import struct
import tempfile
import unittest

from mouth_blend_preview import blend_frame, preview, region_at, validate_track, intervention_schedule, quiet_ranges


class MouthBlendTests(unittest.TestCase):
    def test_mask_preserves_outside_and_feathers(self):
        w=h=20
        pair=(bytes([10,20,30])*w+bytes([210,220,230])*w)*h
        result=blend_frame(pair,w,h,(10,10,5,4))
        for y in range(h):
            for x in range(w):
                pixel=result[(y*w+x)*3:(y*w+x+1)*3]
                if math.hypot((x-10)/5,(y-10)/4)>=1:
                    self.assertEqual(pixel,bytes([10,20,30]))
        self.assertEqual(result[(10*w+10)*3:(10*w+10)*3+3],bytes([210,220,230]))
        self.assertTrue(10<result[(10*w+14)*3]<210)

    def test_strength_and_protected_original(self):
        w=h=20
        left=bytes([10,20,30])*w
        pair=(left+bytes([210,220,230])*w)*h
        self.assertEqual(blend_frame(pair,w,h,(10,10,5,4),0),left*h)
        center=(10*w+10)*3
        self.assertEqual(blend_frame(pair,w,h,(10,10,5,4),.5)[center:center+3],bytes([110,120,130]))
        for bad in (-1,1.1,float("nan"),True):
            with self.assertRaises(ValueError):blend_frame(pair,w,h,(10,10,5,4),bad)
        weights=intervention_schedule(12,.8,[(4,6)],fade_frames=2)
        self.assertEqual(weights[4:7],[0,0,0])
        self.assertAlmostEqual(weights[0],.8)
        self.assertTrue(0<weights[3]<weights[2]<weights[1])
        self.assertAlmostEqual(weights[7],weights[3])
        with self.assertRaises(ValueError):intervention_schedule(12,1,[(4,12)])

    def test_quiet_detection_ignores_short_dips(self):
        quiet=bytes(1280)
        loud=struct.pack("<640h",*([4000]*640))
        pcm=loud+quiet*2+loud+quiet*4+loud+quiet*4
        self.assertEqual(quiet_ranges(pcm,13),[(4,7),(9,12)])
        with self.assertRaises(ValueError):quiet_ranges(pcm,12)

    def test_track_validation_and_interpolation(self):
        track=[[0,10,10,3,2],[4,14,12,3,2]]
        validate_track(track,30,30,5)
        self.assertEqual(region_at(track,2),(12,11,3,2))
        for bad in (track[:1],[[0,10,10,99,2],[4,14,12,3,2]],[[0,10,10,3,2],[0,14,12,3,2]]):
            with self.assertRaises(ValueError):validate_track(bad,30,30,5)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_ffmpeg_preview_keeps_source_and_audio(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); source=base/"pair.mp4"; output=base/"preview.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=64x64:r=25:d=0.4",
                "-f","lavfi","-i","color=red:s=64x64:r=25:d=0.4","-f","lavfi","-i","sine=frequency=700:duration=0.4",
                "-filter_complex","[0:v][1:v]hstack[v]","-map","[v]","-map","2:a","-c:v","libx264","-c:a","aac",str(source)],check=True)
            original=source.read_bytes()
            track=[[0,32,32,10,8],[9,32,32,10,8]]
            self.assertEqual(preview(source,output,track,strength=.8,protected=[(4,5)],preserve_quiet=True),output)
            self.assertEqual(source.read_bytes(),original)
            info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(output)]))
            self.assertEqual((info["streams"][0]["width"],info["streams"][0]["height"],int(info["streams"][0]["nb_frames"])),(64,64,10))
            self.assertEqual(info["streams"][1]["codec_type"],"audio")
            before=output.read_bytes()
            with self.assertRaises(ValueError):preview(source,output,track)
            self.assertEqual(before,output.read_bytes())


if __name__=="__main__":unittest.main()
