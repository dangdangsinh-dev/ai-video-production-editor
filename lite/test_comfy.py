import copy
import http.server
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

import comfy_bridge as cb

GRAPH={
    "1":{"class_type":"CLIPTextEncode","inputs":{"text":"{{PROMPT}}"}},
    "2":{"class_type":"CreateVideo","inputs":{}},
    "3":{"class_type":"SaveVideo","inputs":{"format":"mp4","filename_prefix":"ignored","video":["2",0]}}
}
PLAN={"shots":[{"shot":1,"prompt":"Original scene one","motionPrompt":"Slow camera"},
               {"shot":2,"prompt":"Original scene two","motionPrompt":"Pan"}]}

class ComfyTests(unittest.TestCase):
    def test_graph_policy(self):
        cb.validate_workflow(GRAPH)
        for cls in ("UnknownCustom","PaidAPINode","SaveImage"):
            graph=copy.deepcopy(GRAPH);graph["4"]={"class_type":cls,"inputs":{}}
            with self.assertRaises(ValueError):cb.validate_workflow(graph)
        graph=copy.deepcopy(GRAPH);graph["3"]["inputs"]["format"]="webm"
        with self.assertRaises(ValueError):cb.validate_workflow(graph)
        with self.assertRaises(ValueError):cb.preflight(GRAPH,lambda path:{path.split("/")[-1]:{"python_module":"comfy_api_nodes.remote","api_node":True}})
        with self.assertRaises(ValueError):cb.preflight(GRAPH,lambda path:{path.split("/")[-1]:{"python_module":"nodes","api_node":True}})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):cb.generate_batch(PLAN,GRAPH,d,False)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_loopback_batch(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);fixture=base/"sample.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(fixture)],check=True)
            data=fixture.read_bytes();submitted=[];records={};downloads=[]
            class Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self,*_):pass
                def reply(self,obj):
                    raw=json.dumps(obj).encode();self.send_response(200);self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
                def do_POST(self):
                    if self.path!="/prompt":self.send_error(404);return
                    graph=json.loads(self.rfile.read(int(self.headers["Content-Length"])))["prompt"]
                    submitted.append(graph);prefix=graph["3"]["inputs"]["filename_prefix"]
                    folder,stem=prefix.rsplit("/",1);pid="job-"+str(len(submitted))
                    records[pid]={"status":{"completed":True,"status_str":"success"},"outputs":{"3":{"videos":[{"filename":stem+"_00001_.mp4","subfolder":folder,"type":"output"}]}}}
                    self.reply({"prompt_id":pid})
                def do_GET(self):
                    if self.path.startswith("/object_info/"):
                        cls=self.path.rsplit("/",1)[1]
                        self.reply({cls:{"python_module":"nodes" if cls=="CLIPTextEncode" else "comfy_extras.nodes_video","api_node":False}})
                    elif self.path.startswith("/history/"):
                        pid=self.path.rsplit("/",1)[1];self.reply({pid:records[pid]})
                    elif self.path.startswith("/view?"):
                        downloads.append(parse_qs(urlsplit(self.path).query));self.send_response(200);self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
                    else:self.send_error(404)
            server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with patch.object(cb,"PORT",server.server_port):
                    clips=cb.generate_batch(PLAN,GRAPH,base,True,progress=lambda _:None,wait_seconds=0)
                self.assertEqual([x.name for x in clips],["shot-001.mp4","shot-002.mp4"])
                self.assertTrue(all(x.read_bytes()==data for x in clips))
                self.assertEqual(len(downloads),2)
                self.assertIn("Original scene one",submitted[0]["1"]["inputs"]["text"])
                self.assertIn("Original scene two",submitted[1]["1"]["inputs"]["text"])
                self.assertEqual(GRAPH["1"]["inputs"]["text"],"{{PROMPT}}")
                self.assertTrue(all(x["type"]==["output"] for x in downloads))
            finally:server.shutdown();server.server_close();thread.join(timeout=3)

    def test_stop_after_submit_does_not_retry(self):
        cancel=threading.Event();posts=[]
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                return {path.rsplit("/",1)[1]:{"python_module":"nodes"}}
            if path=="/prompt":
                posts.append(payload);cancel.set();return {"prompt_id":"job-1"}
            raise AssertionError("Should not poll after cancellation")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(RuntimeError,"Không tự gửi lại"):
                cb.generate_batch(PLAN,GRAPH,d,True,cancelled=cancel,request=request,progress=lambda _:None)
            self.assertEqual(len(posts),1)
            self.assertEqual(len(list(Path(d).rglob("*.mp4"))),0)

    def test_output_rejects_foreign_or_missing(self):
        rec={"status":{"completed":True},"outputs":{"3":{"videos":[{"filename":"shot-001_00001_.mp4","subfolder":"other","type":"output"}]}}}
        with self.assertRaises(ValueError):cb.extract_output(rec,"3","CreativeStudioLite/run","shot-001")
        rec["status"]["completed"]=False
        with self.assertRaises(RuntimeError):cb.extract_output(rec,"3","other","shot-001")

if __name__=="__main__":unittest.main()
