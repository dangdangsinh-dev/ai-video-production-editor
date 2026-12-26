import unittest
from unittest.mock import patch,MagicMock
from production_planner import load_skills,suggest_skill,list_models,create_plan,prompt_pack,local_request

LOCAL={"name":"qwen:7b","size":1000,"details":{"format":"gguf"}}
SHOT={"description":"Cảnh thật","prompt":"Original scene","motionPrompt":"Steady camera","characters":["Đinh","Ninh"],"environment":"Cafe"}
class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.skills=load_skills()
        self.skill=next(x for x in self.skills if x["id"]=="romance")
    def test_skills(self):
        self.assertEqual(len(self.skills),13)
        self.assertEqual(suggest_skill("Chúc mừng năm mới",self.skills),"celebration")
        self.assertEqual(suggest_skill("MV ca nhạc",self.skills),"music-video")
    def test_ollama_local_only_and_schema(self):
        calls=[]
        def req(path,payload=None):
            calls.append(path)
            if path=="/api/tags":
                return {"models":[LOCAL,{"name":"x:cloud","size":100,"details":{"format":"gguf"}},{**LOCAL,"name":"alias","remote_host":"remote"}]}
            self.assertEqual(payload["model"],LOCAL["name"])
            self.assertFalse(payload["stream"])
            self.assertIn(self.skill["planning"],payload["messages"][1]["content"])
            self.assertEqual(payload["format"]["properties"]["shots"]["minItems"],1)
            import json
            return {"done":True,"message":{"content":json.dumps({"shots":[SHOT]})}}
        plan=create_plan("Đinh và Ninh",1,"9:16",self.skill,LOCAL["name"],True,req)
        self.assertEqual(calls,["/api/tags","/api/chat"])
        self.assertEqual(plan["shots"][0]["shot"],1)
        self.assertIn("shot-001.mp4",prompt_pack(plan,self.skill))
        self.assertIn("No spoken dialogue",prompt_pack(plan,self.skill))
    def test_refusal_no_partial_or_cloud(self):
        def fail(*args):self.fail("Must not contact server")
        for model,confirmed in [(LOCAL["name"],False),("x:cloud",True)]:
            with self.assertRaises(ValueError):create_plan("x",1,"9:16",self.skill,model,confirmed,fail)
        def wrong(path,payload=None):
            if path=="/api/tags":return {"models":[LOCAL]}
            return {"done":True,"message":{"content":'{"shots":[]}'}}
        with self.assertRaises(ValueError):create_plan("x",1,"9:16",self.skill,LOCAL["name"],True,wrong)
    def test_fixed_endpoint_and_redirect_rejected(self):
        with patch("production_planner.http.client.HTTPConnection") as factory:
            conn=factory.return_value
            conn.getresponse.return_value=MagicMock(status=302)
            with self.assertRaises(RuntimeError):local_request("/api/tags")
            factory.assert_called_once_with("127.0.0.1",11434,timeout=8)
            conn.close.assert_called_once()
            self.assertRaises(ValueError,local_request,"https://other.invalid")

if __name__=="__main__":unittest.main()
