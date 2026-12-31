import random
import unittest
from mouth_motion_probe import track_motion


class MotionProbeTests(unittest.TestCase):
    def setUp(self):
        self.w=self.h=80
        self.seed=(30,42,12,8)
        rng=random.Random(831)
        self.texture=bytes(rng.randrange(30,200) if 14<=i%self.w<=46 and 18<=i//self.w<=52 else 100 for i in range(self.w*self.h))

    def translated(self,dx,dy,mouth_value=None):
        w,h=self.w,self.h
        out=bytearray([100])*(w*h)
        for y in range(h):
            for x in range(w):
                ox,oy=x-dx,y-dy
                if 0<=ox<w and 0<=oy<h:
                    out[y*w+x]=self.texture[oy*w+ox]
        if mouth_value is not None:
            for y in range(40+dy,45+dy):
                for x in range(24+dx,37+dx):
                    out[y*w+x]=mouth_value
        return bytes(out)

    def test_translation_compensated_motion_and_seed(self):
        frames=[self.translated(0,0),self.translated(2,1),self.translated(3,1)]
        rows,windows=track_motion(frames,self.w,self.h,{0:self.seed})
        self.assertEqual([r.center for r in rows],[(30,42),(32,43),(33,43)])
        self.assertEqual([r.motion for r in rows],[None,0,0])
        self.assertEqual(windows,())

    def test_cut_loss_expiry_and_recovery(self):
        frames=[self.texture]*3+[bytes([250])*(self.w*self.h)]+[self.texture]*2
        rows,_=track_motion(frames,self.w,self.h,{0:self.seed,5:self.seed},max_anchor_gap=2)
        self.assertEqual(rows[2].reason,"anchor expired")
        self.assertIsNone(rows[4].center)
        self.assertEqual(rows[5].center,(30,42))
        cut,_=track_motion([self.texture,bytes([250])*(self.w*self.h)],self.w,self.h,{0:self.seed})
        self.assertIsNone(cut[1].center)
        self.assertEqual(cut[1].reason,"possible cut")

    def test_motion_candidate_not_isolated(self):
        frames=[self.translated(0,0,v) for v in (30,240,30,30)]
        rows,windows=track_motion(frames,self.w,self.h,{0:self.seed},motion_threshold=5)
        self.assertEqual(windows,((.04,.12),))
        self.assertIsNone(rows[0].motion)

    def test_reject_invalid_and_low_texture(self):
        with self.assertRaises(ValueError):track_motion([self.texture],self.w,self.h,{1:self.seed})
        rows,_=track_motion([bytes(self.w*self.h)]*2,self.w,self.h,{0:self.seed})
        self.assertIsNone(rows[0].center)
        self.assertIsNone(rows[1].center)


if __name__=="__main__":unittest.main()
