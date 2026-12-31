import json
import unittest
from dialogue_assistant import DialogueBrief,dialogue_prompt,estimate_seconds,review_candidates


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

    def test_no_nonfinite_pace(self):
        for pace in (True,float("inf"),1):
            with self.assertRaises(ValueError):estimate_seconds("Em vui",pace)


if __name__=="__main__":unittest.main()
