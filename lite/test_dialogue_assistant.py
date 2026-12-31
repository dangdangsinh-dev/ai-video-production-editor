import json
import shutil
import struct
import tempfile
import wave
from pathlib import Path
import unittest
from dialogue_assistant import DialogueBrief,dialogue_prompt,estimate_seconds,review_candidates,assess_voice_pcm,inspect_voice_file,parse_mouth_windows,align_observed_windows


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.brief=DialogueBrief("Quán cà phê","Cười nhẹ, cúi mắt cuối cảnh","Thấy vui khi ở bên anh",8,0,2)
        self.rows=[{"line":line,"delivery":"Nhẹ nhàng","reason":"Xem thử cảm xúc"} for line in
                   ("Anh biết không… ở bên anh, em thấy vui lắm.","Em vui lắm."," ".join(["em"]*40))]

    def test_estimates_and_tail_reserve(self):
        result=review_candidates(json.dumps({"candidates":self.rows}),self.brief)
        self.assertTrue(result[0].fits_estimate)
        self.assertTrue(result[1].fits_estimate)
        self.assertFalse(result[2].fits_estimate)
        self.assertEqual(self.brief.available,6)
        self.assertGreater(estimate_seconds("Em… vui."),estimate_seconds("Em vui"))

    def test_prompt_grounded_in_user_observation(self):
        text=dialogue_prompt(self.brief)
        self.assertIn("Cười nhẹ",text)
        self.assertIn("available_speech_seconds",text)
        self.assertIn("không khẳng định",text)

    def test_invalid_input(self):
        for values in ((8,0,8),(float("nan"),0,2),(8,-1,2)):
            with self.assertRaises(ValueError):DialogueBrief("a","b","c",*values)
        for reply in ("{}",json.dumps({"candidates":[self.rows[0]]*3}), '{"candidates":[],"candidates":[]}'):
            with self.assertRaises(ValueError):review_candidates(reply,self.brief)

    def test_voice_timing_fit_alignment_and_silence(self):
        def silence(sec):return bytes(int(sec*16000)*2)
        def tone(sec):return struct.pack("<h",2000)*int(sec*16000)
        timing=assess_voice_pcm(silence(.5)+tone(3)+silence(4.5),self.brief)
        self.assertTrue(timing.aligned)
        self.assertEqual((timing.first_signal,timing.last_signal,timing.signal_span),(.5,3.5,3.0))
        late=assess_voice_pcm(silence(4)+tone(3)+silence(1),self.brief)
        self.assertFalse(late.aligned);self.assertTrue(late.fits_after_alignment)
        long=assess_voice_pcm(tone(7),self.brief)
        self.assertFalse(long.fits_after_alignment)
        empty=assess_voice_pcm(silence(8),self.brief)
        self.assertIsNone(empty.first_signal);self.assertFalse(empty.aligned)
        with self.assertRaises(ValueError):assess_voice_pcm(b"x",self.brief)

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_voice_file_real_decode_and_original_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"Giọng đọc.wav"
            with wave.open(str(path),"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
                w.writeframes(bytes(16000)+struct.pack("<h",2000)*48000+bytes(144000))
            source=path.read_bytes()
            result=inspect_voice_file(path,self.brief)
            self.assertTrue(result.aligned)
            self.assertEqual((result.duration,result.first_signal,result.last_signal),(8,.5,3.5))
            self.assertEqual(path.read_bytes(),source)

    def test_manual_windows_shift_and_no_clipping(self):
        def silence(sec):return bytes(int(sec*16000)*2)
        def signal(sec):return struct.pack("<h",2000)*int(sec*16000)
        pcm=silence(1)+signal(1)+silence(6)
        windows=parse_mouth_windows("2-3",self.brief)
        r=align_observed_windows(pcm,self.brief,windows)
        self.assertEqual((r.current_inside,r.proposed_inside,r.active_blocks,r.shift_seconds),(0,50,50,1))
        r=align_observed_windows(pcm,self.brief,[(1,2)])
        self.assertEqual(r.shift_seconds,0)
        long=align_observed_windows(signal(7),self.brief,windows)
        self.assertIsNone(long.shift_seconds)
        self.assertIsNone(align_observed_windows(silence(8),self.brief,windows).shift_seconds)

    def test_manual_windows_validation(self):
        for bad in ("2-1","1-3;2-4","1-7","NaN-2","1-1.001"):
            with self.assertRaises(ValueError):parse_mouth_windows(bad,self.brief)

    def test_no_nonfinite_pace(self):
        for pace in (True,float("inf"),1):
            with self.assertRaises(ValueError):estimate_seconds("Em vui",pace)


if __name__=="__main__":unittest.main()
