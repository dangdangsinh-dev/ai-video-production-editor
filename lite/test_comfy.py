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
PLAN={"ratio":"9:16","shots":[{"shot":1,"prompt":"Original scene one","motionPrompt":"Slow camera"},
               {"shot":2,"prompt":"Original scene two","motionPrompt":"Pan"}]}

class ComfyTests(unittest.TestCase):
    def setUp(self):
        # Never put temporary test projects into a user's real recent-project list.
        profile=tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.history=Path(profile.name)/"recent.json"
        history_patch=patch("creative_studio_lite.recent_projects_path",return_value=self.history)
        history_patch.start();self.addCleanup(history_patch.stop)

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

    def test_selected_batch_preserves_scene_names_and_original_files(self):
        plan={"ratio":"9:16","shots":[{"shot":i,"prompt":f"Scene {i}","motionPrompt":"Steady"} for i in range(1,5)]}
        calls=[];records={}
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                cls=path.rsplit("/",1)[1];return {cls:{"python_module":"nodes"}}
            if path=="/prompt":
                graph=payload["prompt"];calls.append(graph)
                folder,stem=graph["3"]["inputs"]["filename_prefix"].rsplit("/",1)
                pid=f"job-{len(calls)}"
                records[pid]={"status":{"completed":True},"outputs":{"3":{"videos":[
                    {"filename":stem+"_0001.mp4","subfolder":folder,"type":"output"}]}}}
                return {"prompt_id":pid}
            pid=path.rsplit("/",1)[1];return {pid:records[pid]}
        def download(name,folder,target,cancelled):target.write_bytes(b"fixture")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);existing=base/"shot-002.mp4";existing.write_bytes(b"original")
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                clips=cb.generate_batch(plan,GRAPH,base,True,request=request,download=download,
                    progress=lambda _:None,scene_numbers=[4,2])
            self.assertEqual([x.name for x in clips],["shot-002.mp4","shot-004.mp4"])
            self.assertEqual(existing.read_bytes(),b"original")
            self.assertTrue(all(x.parent!=base for x in clips))
            self.assertEqual(len(calls),2)
            self.assertTrue(calls[0]["1"]["inputs"]["text"].startswith("Scene 2\n"))
            self.assertTrue(calls[1]["1"]["inputs"]["text"].startswith("Scene 4\n"))
            self.assertEqual(GRAPH["1"]["inputs"]["text"],"{{PROMPT}}")

    def test_batch_checkpoint_failure_stops_before_prompt(self):
        from scene_progress import inspect_scene_batch
        submitted=[];folders=[]
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                cls=path.rsplit("/",1)[1];return {cls:{"python_module":"nodes"}}
            submitted.append(path);raise AssertionError("Must not submit")
        def checkpoint(folder):
            folders.append(folder)
            self.assertEqual(inspect_scene_batch(folder,PLAN)["pending"],[1,2])
            raise OSError("checkpoint unavailable")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(cb.BatchInterrupted,"checkpoint unavailable"):
                cb.generate_batch(PLAN,GRAPH,d,True,request=request,on_batch=checkpoint,progress=lambda _:None)
            self.assertEqual(submitted,[])
            self.assertEqual(len(folders),1)
            self.assertTrue(folders[0].is_dir())

    def test_interrupted_batch_reports_exact_completed_files_and_missing_only(self):
        from production_planner import validate_plan
        from scene_progress import new_progress,generation_selection,inspect_scene_batch,SCENE_BATCH_FOLDER
        shot={"description":"Cảnh thử","prompt":"Original scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
        plan=validate_plan({"shots":[shot,shot,shot]},3,"9:16","general")
        submitted=[];record={}
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                cls=path.rsplit("/",1)[1];return {cls:{"python_module":"nodes"}}
            if path=="/prompt":
                submitted.append(payload)
                if len(submitted)==2:raise RuntimeError("Server interrupted")
                prefix=payload["prompt"]["3"]["inputs"]["filename_prefix"]
                folder,stem=prefix.rsplit("/",1)
                record["job-1"]={"status":{"completed":True},"outputs":{"3":{"videos":[
                    {"filename":stem+"_0001.mp4","subfolder":folder,"type":"output"}]}}}
                return {"prompt_id":"job-1"}
            return record
        def download(name,folder,target,cancelled):target.write_bytes(b"first complete")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);old=base/"shot-001.mp4";old.write_bytes(b"old")
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                with self.assertRaises(cb.BatchInterrupted) as raised:
                    cb.generate_batch(plan,GRAPH,base,True,request=request,download=download,progress=lambda _:None)
            error=raised.exception
            self.assertEqual(error.completed,(1,));self.assertEqual(error.selected,(1,2,3))
            self.assertEqual(len(submitted),2)
            self.assertEqual(sorted(x.name for x in error.folder.iterdir()),[SCENE_BATCH_FOLDER,"shot-001.mp4"])
            status=inspect_scene_batch(error.folder,plan)
            self.assertEqual(list(status["verified"]),[1]);self.assertEqual(status["pending"],[2,3])
            self.assertFalse(status["stale"] or status["unrecorded"])
            self.assertEqual(set(x.name for x in (error.folder/SCENE_BATCH_FOLDER).iterdir()),{"batch.json","shot-001.json","submit-001.json","ack-001.json","submit-002.json"})
            self.assertEqual((error.folder/"shot-001.mp4").read_bytes(),b"first complete")
            self.assertEqual(old.read_bytes(),b"old")
            next_batch=generation_selection(plan,new_progress(plan),error.folder)
            self.assertEqual(next_batch["selected"],[2,3])
            self.assertNotIn("shot-001",repr(next_batch["selected"]))

    def test_recovery_reports_known_jobs_and_never_resubmits(self):
        from scene_progress import begin_scene_batch,record_scene_intent,record_scene_ack,inspect_scene_batch,SCENE_BATCH_FOLDER
        plan={"ratio":"9:16","shots":[{"shot":i,"prompt":"Scene "+str(i)} for i in range(1,9)]}
        bid="a"*32;namespace="CreativeStudioLite/"+bid
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/("CreativeStudio-"+bid[:10]);folder.mkdir()
            begin_scene_batch(folder,plan,list(range(1,9)),batch_id=bid,save_node="3")
            for n in range(1,8):record_scene_intent(folder,plan,n)
            for n in (1,2,3,4,5,7):record_scene_ack(folder,plan,n,"job-"+str(n))
            (folder/"shot-007.mp4").write_bytes(b"existing")
            def row(n,sub):
                return {"status":{"completed":True},"outputs":{"3":{"videos":[{"filename":f"shot-{n:03}_001.mp4","subfolder":sub,"type":"output"}]}}}
            def graph(n):
                return {"3":{"class_type":"SaveVideo","inputs":{"filename_prefix":namespace+f"/shot-{n:03}"}}}
            requests=[];downloads=[]
            def request(path,payload=None):
                self.assertIsNone(payload);requests.append(path)
                if path=="/history/job-1":return {"job-1":row(1,namespace)}
                if path=="/history/job-2":return {}
                if path=="/history/job-3":return {}
                if path=="/history/job-4":return {"job-4":{"status":{"status_str":"error"}}}
                if path=="/history/job-5":return {"job-5":row(5,"foreign")}
                if path=="/history/job-7":return {}
                if path=="/queue":return {"queue_running":[[0,"job-2",graph(2)]],"queue_pending":[[1,"job-3",graph(3)]]}
                self.fail("unexpected request "+path)
            def download(name,sub,target,cancel):
                downloads.append((name,sub));target.write_bytes(b"recovered")
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                self.assertEqual(cb.recover_scene_jobs(plan,folder,True,request=request,download=download),
                    {1:"downloaded",2:"running",3:"queued",4:"failed",5:"conflict",6:"uncertain",7:"conflict",8:"not-submitted"})
                self.assertEqual(cb.recover_scene_jobs(plan,folder,True,request=request,download=download)[1],"verified")
            self.assertEqual(downloads,[("shot-001_001.mp4",namespace)])
            self.assertEqual(requests.count("/queue"),2)
            self.assertEqual((folder/"shot-007.mp4").read_bytes(),b"existing")
            self.assertEqual(list(inspect_scene_batch(folder,plan)["verified"]),[1])
            broken=folder/SCENE_BATCH_FOLDER/"ack-002.json"
            value=json.loads(broken.read_text());value["promptId"]="job-1";broken.write_text(json.dumps(value))
            with self.assertRaises(ValueError):cb.recover_scene_jobs(plan,folder,True,request=self.fail)
            revised=copy.deepcopy(plan);revised["shots"][0]["prompt"]="changed"
            with self.assertRaises(ValueError):cb.recover_scene_jobs(revised,folder,True,request=self.fail)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_recovery_reconciles_publish_without_marker_only_on_identical_bytes(self):
        from scene_progress import (begin_scene_batch, record_scene_intent, record_scene_ack, record_scene_download,
                                    inspect_scene_batch, SCENE_BATCH_FOLDER)
        plan={"ratio":"9:16","shots":[{"shot":i,"prompt":"Scene "+str(i)} for i in range(1,4)]}
        bid="c"*32; namespace="CreativeStudioLite/"+bid
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);fixture=base/"sample.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=2",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(fixture)],check=True)
            data=fixture.read_bytes()
            for case in ("match","different","offline","changed"):
                with self.subTest(case=case):
                    parent=base/case;parent.mkdir()
                    folder=parent/("CreativeStudio-"+bid[:10]);folder.mkdir()
                    begin_scene_batch(folder,plan,[1,2,3],batch_id=bid,save_node="3")
                    for n in (1,2):
                        record_scene_intent(folder,plan,n);record_scene_ack(folder,plan,n,"job-"+str(n))
                    (folder/"shot-001.mp4").write_bytes(data)
                    record_scene_download(folder,plan,1)
                    def download(name,sub,target,cancel):
                        self.assertEqual((name,sub),("shot-002_001.mp4",namespace))
                        target.write_bytes(data)
                    with patch("scene_progress.record_scene_download",side_effect=KeyboardInterrupt):
                        with self.assertRaises(KeyboardInterrupt):
                            cb._publish_scene_output(folder,plan,2,"shot-002_001.mp4",namespace,threading.Event(),download)
                    marker=folder/SCENE_BATCH_FOLDER/"shot-002.json"
                    clip=folder/"shot-002.mp4"
                    self.assertEqual(clip.read_bytes(),data)
                    self.assertFalse(marker.exists())
                    before={p:p.read_bytes() for p in (folder/SCENE_BATCH_FOLDER).iterdir()}
                    calls=[];transfer=[]
                    def request(path,payload=None):
                        self.assertIsNone(payload);self.assertEqual(path,"/history/job-2");calls.append(path)
                        if case=="offline":raise ConnectionRefusedError()
                        return {"job-2":{"status":{"completed":True},"outputs":{"3":{"videos":[
                            {"filename":"shot-002_001.mp4","subfolder":namespace,"type":"output"}]}}}}
                    def recovery_download(name,sub,target,cancel):
                        transfer.append((name,sub));download(name,sub,target,cancel)
                        if case=="different":target.write_bytes(data+b"changed server bytes")
                        if case=="changed":clip.write_bytes(data+b"changed local bytes")
                    with patch.object(cb,"publish_exclusive",side_effect=AssertionError("must not publish MP4")):
                        self.assertEqual(cb.recover_scene_jobs(plan,folder,True,request=request,download=recovery_download),
                                         {1:"verified",2:"verified" if case=="match" else "conflict",3:"not-submitted"})
                    self.assertEqual(len(calls),1)
                    self.assertEqual(len(transfer),0 if case=="offline" else 1)
                    self.assertEqual(clip.read_bytes(),data+(b"changed local bytes" if case=="changed" else b""))
                    self.assertEqual((folder/"shot-001.mp4").read_bytes(),data)
                    self.assertFalse((folder/"shot-003.mp4").exists())
                    self.assertEqual(set(folder.iterdir()),{folder/SCENE_BATCH_FOLDER,folder/"shot-001.mp4",clip})
                    actual={p:p.read_bytes() for p in (folder/SCENE_BATCH_FOLDER).iterdir()}
                    self.assertEqual(set(actual)-set(before),{marker} if case=="match" else set())
                    self.assertTrue(all(actual[p]==v for p,v in before.items()))
                    self.assertEqual(set(inspect_scene_batch(folder,plan)["verified"]),{1,2} if case=="match" else {1})

    def test_retry_hook_stops_before_new_intent_or_prompt(self):
        from scene_progress import read_scene_jobs,inspect_scene_batch
        posts=[];records={};checked=[]
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                cls=path.rsplit("/",1)[1];return {cls:{"python_module":"nodes"}}
            if path=="/prompt":
                posts.append(payload);prefix=payload["prompt"]["3"]["inputs"]["filename_prefix"]
                folder,stem=prefix.rsplit("/",1)
                records["job-1"]={"status":{"completed":True},"outputs":{"3":{"videos":[
                    {"filename":stem+"_001.mp4","subfolder":folder,"type":"output"}]}}}
                return {"prompt_id":"job-1"}
            return records
        def before_scene(number):
            checked.append(number)
            if number==2:raise ValueError("Tác vụ lại xuất hiện trong hàng đợi")
        with tempfile.TemporaryDirectory() as d:
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                with self.assertRaises(cb.BatchInterrupted) as interruption:
                    cb.generate_batch(PLAN,GRAPH,d,True,request=request,download=lambda _n,_s,p,_c:p.write_bytes(b"fixture"),
                                      progress=lambda _:None,before_scene=before_scene)
            folder=interruption.exception.folder
            self.assertEqual(checked,[1,2])
            self.assertEqual(len(posts),1)
            self.assertEqual(read_scene_jobs(folder,PLAN)[1][2],("not-submitted",None))
            self.assertEqual(list(inspect_scene_batch(folder,PLAN)["verified"]),[1])
            self.assertFalse((folder/"shot-002.mp4").exists())

    def test_pending_scene_guard_stops_before_prompt_when_main_clip_arrives(self):
        from scene_progress import new_progress,generation_selection,guard_pending_scene,read_scene_jobs,inspect_scene_batch
        posts=[];records={}
        def request(path,payload=None):
            if path.startswith("/object_info/"):
                cls=path.rsplit("/",1)[1];return {cls:{"python_module":"nodes"}}
            if path=="/prompt":
                posts.append(payload);prefix=payload["prompt"]["3"]["inputs"]["filename_prefix"]
                folder,stem=prefix.rsplit("/",1)
                records["job-1"]={"status":{"completed":True},"outputs":{"3":{"videos":[
                    {"filename":stem+"_001.mp4","subfolder":folder,"type":"output"}]}}}
                return {"prompt_id":"job-1"}
            return records
        with tempfile.TemporaryDirectory() as d:
            target=Path(d).resolve();state=new_progress(PLAN);selection=generation_selection(PLAN,state,target)
            def download(_n,_s,path,_cancel):
                path.write_bytes(b"fixture")
                # A user or another worker imported the next missing scene while waiting.
                (target/"shot-002.mp4").write_bytes(b"arrived")
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                with self.assertRaises(cb.BatchInterrupted) as interruption:
                    cb.generate_batch(PLAN,GRAPH,target,True,request=request,download=download,
                                      progress=lambda _:None,scene_numbers=selection["selected"],
                                      before_scene=lambda n:guard_pending_scene(PLAN,state,selection,n))
            self.assertIn("Bộ cảnh đã thay đổi",str(interruption.exception))
            batch=interruption.exception.folder
            self.assertEqual(len(posts),1)
            self.assertEqual(interruption.exception.completed,(1,))
            self.assertEqual(read_scene_jobs(batch,PLAN)[1][2],("not-submitted",None))
            self.assertEqual(list(inspect_scene_batch(batch,PLAN)["verified"]),[1])
            self.assertEqual((target/"shot-002.mp4").read_bytes(),b"arrived")
            self.assertFalse((batch/"shot-002.mp4").exists())

    def test_confirmed_terminal_failure_is_recorded_and_rechecked_before_retry(self):
        from scene_progress import begin_scene_batch,record_scene_intent,record_scene_ack,read_scene_jobs,SCENE_BATCH_FOLDER
        bid="d"*32;namespace="CreativeStudioLite/"+bid
        graph=copy.deepcopy(GRAPH);graph["3"]["inputs"]["filename_prefix"]=namespace+"/shot-001"
        terminal={"status":{"status_str":"error","completed":False},"prompt":[0,"job-1",graph,{}],"outputs":{}}
        empty={"queue_running":[],"queue_pending":[]}
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/("CreativeStudio-"+bid[:10]);folder.mkdir()
            begin_scene_batch(folder,PLAN,[1,2],batch_id=bid,save_node="3")
            record_scene_intent(folder,PLAN,1);record_scene_ack(folder,PLAN,1,"job-1")
            marker=folder/SCENE_BATCH_FOLDER/"failed-001.json"
            calls=[]
            def run(record=terminal,queue=empty):
                def request(path,payload=None):
                    self.assertIsNone(payload);calls.append(path)
                    if path=="/history/job-1":return {"job-1":record}
                    if path=="/queue":return queue
                    self.fail("unexpected request "+path)
                return request
            active={"queue_running":[[0,"job-1",graph]],"queue_pending":[]}
            foreign=copy.deepcopy(terminal);foreign["prompt"][2]["3"]["inputs"]["filename_prefix"]="foreign"
            partial={**terminal,"outputs":{"3":{"videos":[{"filename":"partial.mp4"}]}}}
            for record,queue in [(foreign,empty),(partial,empty),(terminal,active),(terminal,{"queue_running":[]})]:
                self.assertEqual(cb.recover_scene_jobs(PLAN,folder,True,request=run(record,queue),download=self.fail)[1],"failed")
                self.assertFalse(marker.exists())
            calls.clear()
            self.assertEqual(cb.recover_scene_jobs(PLAN,folder,True,request=run(),download=self.fail),{1:"failed-confirmed",2:"not-submitted"})
            self.assertEqual(calls,["/history/job-1","/queue"])
            self.assertEqual(read_scene_jobs(folder,PLAN)[1][1],("failed","job-1"))
            data=marker.read_bytes();self.assertNotIn(b"Original scene",data)
            refs=[(folder,1,"job-1")]
            calls.clear()
            self.assertTrue(cb.verify_failed_scene_jobs(PLAN,refs,True,request=run()))
            self.assertEqual(calls,["/history/job-1","/queue"])
            self.assertEqual(cb.recover_scene_jobs(PLAN,folder,True,request=run(),download=self.fail)[1],"failed-confirmed")
            self.assertEqual(marker.read_bytes(),data)
            for record,queue in [(foreign,empty),(terminal,active),({},empty),(partial,empty)]:
                with self.assertRaises(ValueError):cb.verify_failed_scene_jobs(PLAN,refs,True,request=run(record,queue))
            with self.assertRaises(ValueError):cb.verify_failed_scene_jobs(PLAN,refs,False,request=self.fail)
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):cb.verify_failed_scene_jobs(PLAN,refs,True,cancel,request=self.fail)
            changed=json.loads(data);changed["promptId"]="other";marker.write_text(json.dumps(changed))
            with self.assertRaises(ValueError):cb.verify_failed_scene_jobs(PLAN,refs,True,request=self.fail)
            self.assertFalse(list(folder.glob("*.mp4")))

    def test_recovery_rechecks_job_markers_after_download(self):
        from scene_progress import begin_scene_batch,record_scene_intent,record_scene_ack,SCENE_BATCH_FOLDER
        bid="b"*32;namespace="CreativeStudioLite/"+bid
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/("CreativeStudio-"+bid[:10]);folder.mkdir()
            begin_scene_batch(folder,PLAN,[1],batch_id=bid,save_node="3")
            record_scene_intent(folder,PLAN,1);record_scene_ack(folder,PLAN,1,"job-1")
            def request(path):
                self.assertEqual(path,"/history/job-1")
                return {"job-1":{"status":{"completed":True},"outputs":{"3":{"videos":[
                    {"filename":"shot-001_001.mp4","subfolder":namespace,"type":"output"}]}}}}
            def download(name,sub,target,cancel):
                target.write_bytes(b"fixture")
                ack=folder/SCENE_BATCH_FOLDER/"ack-001.json"
                value=json.loads(ack.read_text());value["promptId"]="job-other";ack.write_text(json.dumps(value))
            with patch.object(cb,"probe",return_value={"format":{"format_name":"mp4","duration":"1"},"streams":[{"codec_type":"video"}]}),patch.object(cb,"executable",return_value="ffprobe"):
                with self.assertRaisesRegex(ValueError,"Nhật ký thay đổi"):
                    cb.recover_scene_jobs(PLAN,folder,True,request=request,download=download)
            self.assertFalse((folder/"shot-001.mp4").exists())
            self.assertFalse((folder/SCENE_BATCH_FOLDER/"shot-001.json").exists())

    def test_recovery_legacy_unconfirmed_and_queue_mismatch(self):
        from scene_progress import begin_scene_batch
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            begin_scene_batch(folder,PLAN,[1,2])
            self.assertEqual(cb.recover_scene_jobs(PLAN,folder,True,request=self.fail),{1:"legacy",2:"legacy"})
            with self.assertRaises(ValueError):cb.recover_scene_jobs(PLAN,folder,False,request=self.fail)
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):cb.recover_scene_jobs(PLAN,folder,True,cancel,request=self.fail)
        graph={"3":{"class_type":"SaveVideo","inputs":{"filename_prefix":"unrelated"}}}
        self.assertEqual(cb._observed_queue({"queue_running":[[0,"job-1",graph]],"queue_pending":[]},"job-1","3","expected"),"unknown")

    def test_invalid_selection_never_contacts_provider(self):
        with tempfile.TemporaryDirectory() as d:
            for selection in ([],[1,1],[0],[3],[True],["1"],"1"):
                with self.subTest(selection=selection),self.assertRaises(ValueError):
                    cb.generate_batch(PLAN,GRAPH,d,True,scene_numbers=selection,
                                      request=lambda *_:self.fail("provider must not be contacted"))
            self.assertEqual(list(Path(d).iterdir()),[])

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
                from scene_progress import inspect_scene_batch
                self.assertEqual(list(inspect_scene_batch(clips[0].parent,PLAN)["verified"]),[1,2])
                self.assertEqual(len(downloads),2)
                self.assertIn("Original scene one",submitted[0]["1"]["inputs"]["text"])
                self.assertIn("Original scene two",submitted[1]["1"]["inputs"]["text"])
                self.assertEqual(GRAPH["1"]["inputs"]["text"],"{{PROMPT}}")
                self.assertTrue(all(x["type"]==["output"] for x in downloads))
                # Full pipeline: real loopback transport, mock AI frames, real MP4/SRT/audio render.
                voice=base/"voice.wav";music=base/"background.wav";captions=base/"caption.srt";output=base/"movie.mp4"
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=450:duration=1",str(voice)],check=True)
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=210:duration=1",str(music)],check=True)
                captions.write_text("1\n00:00:00,000 --> 00:00:00,600\nXin chào!\n",encoding="utf-8")
                checkpoints=[]
                def on_batch(folder):
                    self.assertEqual(len(submitted),2)
                    self.assertEqual(inspect_scene_batch(folder,PLAN)["pending"],[1,2])
                    checkpoints.append(folder)
                with patch.object(cb,"PORT",server.server_port):
                    movie,project=cb.generate_movie(PLAN,GRAPH,output,True,progress=lambda _:None,audio=voice,subtitles=captions,transition_ms=200,music=music,music_volume=30,voice_volume=85,on_batch=on_batch)
                self.assertEqual(checkpoints,[project.parent])
                self.assertEqual(movie,output.resolve())
                self.assertTrue(project.is_file())
                from creative_studio_lite import load_edit_project,load_recent_projects
                saved=load_edit_project(project)
                self.assertEqual((saved.ratio,saved.mute,saved.transition_ms),("9:16",True,200))
                self.assertEqual(saved.audio,voice.resolve());self.assertEqual(saved.subtitles,captions.resolve())
                self.assertEqual((saved.music,saved.music_volume,saved.voice_volume),(music.resolve(),30,85))
                self.assertEqual(load_recent_projects(self.history),[project.resolve()])
                self.assertIn("0 lỗi",(project.parent/"quality-before.txt").read_text(encoding="utf-8"))
                self.assertIn("0 lỗi",(project.parent/"quality-after.txt").read_text(encoding="utf-8"))
                self.assertEqual([x.name for x in saved.clips],["shot-001.mp4","shot-002.mp4"])
                info=cb.probe(movie,cb.executable("ffprobe"))
                video=next(x for x in info["streams"] if x["codec_type"]=="video")
                self.assertEqual((video["width"],video["height"]),(720,1280))
                self.assertTrue(any(x["codec_type"]=="audio" for x in info["streams"]))
                self.assertAlmostEqual(float(info["format"]["duration"]),.8,delta=.12)
                self.assertEqual(len(submitted),4)
                self.assertEqual(len(downloads),4)
                def interrupted_download(*args):raise RuntimeError("local download interrupted")
                with patch.object(cb,"PORT",server.server_port):
                    with self.assertRaises(cb.BatchInterrupted) as interruption:
                        cb.generate_batch(PLAN,GRAPH,base,True,progress=lambda _:None,download=interrupted_download)
                    recovery=cb.recover_scene_jobs(PLAN,interruption.exception.folder,True)
                    self.assertEqual(recovery,{1:"downloaded",2:"not-submitted"})
                    self.assertEqual(cb.recover_scene_jobs(PLAN,interruption.exception.folder,True),{1:"verified",2:"not-submitted"})
                self.assertEqual(len(submitted),5)
                self.assertEqual(len(downloads),5)
            finally:server.shutdown();server.server_close();thread.join(timeout=3)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_existing_movie_does_not_contact_comfyui(self):
        from creative_studio_lite import load_edit_project,load_recent_projects
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
            clips=[source/"shot-001.mp4.mp4",source/"shot-002.mp4"]
            for x,color in zip(clips,("red","blue")):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(x)],check=True)
            original={x.name:x.read_bytes() for x in clips}
            dest=outdir/"movie.mp4"
            # No storyboard text, Ollama or ComfyUI server needed.
            plan={"ratio":"9:16","shots":[{"shot":1},{"shot":2}]}
            with patch.object(cb,"generate_batch",side_effect=AssertionError("must not generate")),patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("must not connect")):
                movie,project=cb.assemble_existing_movie(plan,source,dest,True,progress=lambda _:None)
            self.assertEqual(movie,dest.resolve())
            self.assertEqual(project.parent.parent,outdir.resolve())
            p=load_edit_project(project)
            self.assertEqual(p.clips,tuple(x.resolve() for x in clips))
            self.assertEqual(load_recent_projects(self.history),[project.resolve()])
            self.assertTrue((project.parent/"quality-before.txt").is_file())
            self.assertTrue((project.parent/"quality-after.txt").is_file())
            run=cb.load_movie_run(project.parent/cb.MOVIE_RUN_NAME)
            self.assertEqual(run["stage"],"reviewed")
            self.assertIn("khớp dấu vân tay",cb.verify_movie_run_output(run))
            decision=cb.movie_run_output_route(run)
            self.assertEqual(decision["status"],"matching")
            before_movie=movie.read_bytes()
            audit=cb.audit_movie_run_output(run,decision)
            self.assertFalse(audit.counts()["error"])
            self.assertTrue(any(code=="run_next" for _,code,_ in audit.issues))
            self.assertEqual(movie.read_bytes(),before_movie);self.assertEqual(cb.load_movie_run(run["path"]),run)
            self.assertEqual(cb.verify_movie_run_project(run),project)
            evidence_files={x.name:x.read_bytes() for x in project.parent.iterdir() if x.is_file()}
            with patch.object(cb,"generate_batch",side_effect=AssertionError("must not generate")),patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("must not connect")),patch("creative_studio_lite.assemble",side_effect=AssertionError("must not render")):
                new_check=cb.audit_movie_recovery_project(cb.make_movie_recovery_project_guard(run))
            self.assertFalse(new_check.counts()["error"])
            self.assertTrue(any(code=="recovery_next" for _,code,_ in new_check.issues))
            self.assertTrue(any(code=="recovery_output_hint" for _,code,_ in new_check.issues))
            self.assertEqual({x.name:x.read_bytes() for x in project.parent.iterdir() if x.is_file()},evidence_files)
            self.assertEqual(movie.read_bytes(),before_movie)
            self.assertEqual({x.name:x.read_bytes() for x in source.iterdir()},original)
            info=cb.probe(movie,cb.executable("ffprobe"))
            self.assertAlmostEqual(float(info["format"]["duration"]),1,delta=.1)
            video=next(x for x in info["streams"] if x["codec_type"]=="video")
            self.assertEqual((video["width"],video["height"]),(720,1280))
            self.assertFalse(any(x["codec_type"]=="audio" for x in info["streams"]))
            # A real FFmpeg run with a partially approved storyboard exercises all
            # five post-confirmation content checks and the export receipt,
            # including the new pre-encode and pre-publication gates.
            from production_planner import validate_plan
            from scene_progress import progress_value,review_existing_assembly
            from production_memory import verify_movie_receipt
            import hashlib
            shot={"description":"Cảnh thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
            storyboard=validate_plan({"shots":[shot,dict(shot,prompt="Other scene")]},2,"9:16","romance")
            state=progress_value(storyboard,[],{1:hashlib.sha256(clips[0].read_bytes()).hexdigest()})
            reviewed=review_existing_assembly(storyboard,state,source)
            self.assertEqual(reviewed["approved"],(1,));self.assertEqual(reviewed["unreviewed"],(2,))
            receipt=[];messages=[];guarded_dest=outdir/"reviewed.mp4"
            with patch.object(cb,"generate_batch",side_effect=AssertionError("must not generate")),patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("must not connect")):
                guarded_movie,guarded_project=cb.assemble_existing_movie(storyboard,source,guarded_dest,True,
                    progress=messages.append,review_guard=(state,reviewed),on_export=receipt.append)
            self.assertEqual(guarded_movie,guarded_dest.resolve());self.assertTrue(guarded_project.is_file())
            self.assertEqual(len(receipt),1);self.assertEqual(verify_movie_receipt(receipt[0]),guarded_movie)
            self.assertEqual(cb.load_movie_run(guarded_project.parent/cb.MOVIE_RUN_NAME)["stage"],"reviewed")
            checks=[i for i,msg in enumerate(messages) if "SHA-256 toàn bộ" in msg]
            self.assertEqual(len(checks),5)
            self.assertEqual(messages[checks[2]-1],"Đối chiếu SHA-256 nguồn trước khi mã hóa…")
            self.assertEqual(messages[checks[3]-1],"Đối chiếu SHA-256 nguồn trước khi công bố video…")
            self.assertEqual({x.name:x.read_bytes() for x in source.iterdir()},original)

    def test_save_existing_movie_draft_roundtrip_and_no_processing(self):
        from creative_studio_lite import LocalVoice,load_edit_project,load_recent_projects
        from production_planner import validate_plan
        from scene_progress import new_progress,review_existing_assembly
        import os,hashlib
        shot={"description":"Cảnh thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
        plan=validate_plan({"shots":[shot,dict(shot,prompt="Other scene")]},2,"9:16","romance")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();source=base/"source";source.mkdir()
            clips=[source/"shot-001.mp4",source/"shot-002.mp4"]
            for clip in clips:clip.write_bytes(b"fixture")
            audio=base/"voice.wav";audio.write_bytes(b"audio")
            music=base/"music.wav";music.write_bytes(b"music")
            srt=base/"voice.srt";srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nXin chào\n",encoding="utf-8")
            model=base/"voice.onnx";model.write_bytes(b"model")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            state=new_progress(plan);reviewed=review_existing_assembly(plan,state,source)
            dest=base/"draft.cstudio.json";piper=base/"piper.cstudio.json"
            with patch.object(cb,"generate_batch",side_effect=AssertionError("no AI")),patch.object(cb,"executable",side_effect=AssertionError("no FFmpeg")), \
                 patch.object(cb,"probe",side_effect=AssertionError("no probe")),patch("creative_studio_lite.render_edit_project",side_effect=AssertionError("no render")), \
                 patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("no network")),patch("creative_studio_lite.piper_command",side_effect=AssertionError("no synthesis")):
                options=dict(audio=audio,subtitles=srt,music=music,transition_ms=300,voice_volume=74,music_volume=18,ambient_volume=33,review_guard=(state,reviewed))
                with self.assertRaises(ValueError):cb.save_existing_movie_draft(plan,source,dest,False,**options)
                self.assertFalse(dest.exists())
                saved,notice,digest=cb.save_existing_movie_draft(plan,source,dest,True,with_digest=True,**options)
                self.assertEqual(saved,dest);self.assertEqual(notice,"");self.assertEqual(digest,hashlib.sha256(saved.read_bytes()).hexdigest())
                checked=load_edit_project(saved)
                self.assertEqual(checked.clips,tuple(clips));self.assertEqual(checked.audio,audio);self.assertEqual(checked.subtitles,srt)
                self.assertEqual((checked.transition_ms,checked.music,checked.voice_volume,checked.music_volume,checked.ambient_volume),(300,music,74,18,33))
                self.assertTrue(checked.mute)
                original=saved.read_bytes()
                with self.assertRaises(FileExistsError):cb.save_existing_movie_draft(plan,source,dest,True,**options)
                self.assertEqual(saved.read_bytes(),original)
                saved,_=cb.save_existing_movie_draft(plan,source,piper,True,dialogue={2:(LocalVoice(model,1),"Xin chào")},
                    music=music,review_guard=(state,reviewed))
                reopened=load_edit_project(saved)
                self.assertEqual(reopened.dialogue,{clips[1]:(LocalVoice(model,1),"Xin chào")})
                self.assertEqual(load_recent_projects(self.history),[piper,dest]);self.assertEqual(state,new_progress(plan))
                cancel=threading.Event();cancel.set()
                with self.assertRaises(RuntimeError):cb.save_existing_movie_draft(plan,source,base/"cancelled.cstudio.json",True,cancel,**options)
                with self.assertRaises(ValueError):cb.save_existing_movie_draft(plan,source,base/"conflict.cstudio.json",True,audio=audio,dialogue={1:(LocalVoice(model,0),"Xin chào")})
                st=clips[1].stat();clips[1].write_bytes(b"changed");os.utime(clips[1],ns=(st.st_atime_ns,st.st_mtime_ns))
                with self.assertRaisesRegex(ValueError,"đã thay đổi sau xác nhận"):
                    cb.save_existing_movie_draft(plan,source,base/"stale.cstudio.json",True,**options)
                self.assertEqual(set(base.glob("*.cstudio.json")),{dest,piper})
                self.assertEqual(list(base.glob("*.mp4")),[])

    def test_review_guard_rejects_changed_approved_clip_before_project_creation(self):
        import hashlib,os
        from production_planner import validate_plan
        from scene_progress import progress_value,review_existing_assembly
        shot={"description":"Cảnh thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
        plan=validate_plan({"shots":[shot]},1,"9:16","romance")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
            clip=source/"shot-001.mp4";clip.write_bytes(b"approved")
            state=progress_value(plan,[],{1:hashlib.sha256(b"approved").hexdigest()})
            reviewed=review_existing_assembly(plan,state,source)
            stat=clip.stat();clip.write_bytes(b"changed!")
            os.utime(clip,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                    patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.render_edit_project") as render:
                with self.assertRaisesRegex(ValueError,"đã thay đổi sau xác nhận"):
                    cb.assemble_existing_movie(plan,source,outdir/"film.mp4",True,
                        progress=lambda _:None,review_guard=(state,reviewed))
                render.assert_not_called()
            self.assertEqual(list(outdir.iterdir()),[])
            clip.write_bytes(b"approved")
            reviewed=review_existing_assembly(plan,state,source)
            dest=outdir/"film.mp4"
            with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                    patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.render_edit_project",return_value=dest) as render:
                movie,project=cb.assemble_existing_movie(plan,source,dest,True,
                    progress=lambda _:None,review_guard=(state,reviewed))
                render.assert_called_once()
            self.assertEqual(movie,dest)
            self.assertTrue(project.is_file())

    def test_review_guard_checks_unreviewed_bytes_before_and_after_encoding(self):
        import os
        from production_planner import validate_plan
        from scene_progress import new_progress,review_existing_assembly
        from quality_check import Report
        from unittest.mock import Mock
        shot={"description":"Cảnh thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
        plan=validate_plan({"shots":[shot]},1,"9:16","romance")
        for change_at in ("before-save","before-render","after-render",None):
            with self.subTest(change_at=change_at),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
                clip=source/"shot-001.mp4";clip.write_bytes(b"original")
                dest=outdir/"film.mp4";state=new_progress(plan)
                reviewed=review_existing_assembly(plan,state,source)
                self.assertEqual(reviewed["approved"],());self.assertEqual(reviewed["unreviewed"],(1,))
                def change():
                    st=clip.stat();clip.write_bytes(b"modified")
                    os.utime(clip,ns=(st.st_atime_ns,st.st_mtime_ns))
                if change_at=="before-save":change()
                def audit(*args,**kwargs):
                    if change_at=="before-render":change()
                    from creative_studio_lite import command_input_manifest
                    return Report("Before"),command_input_manifest(args[0],full=True)
                def encode(*args,**kwargs):
                    dest.write_bytes(b"completed movie")
                    if change_at=="after-render":change()
                    return dest
                receipt=Mock()
                with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                     patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.audit_guarded_command",side_effect=audit), \
                     patch("creative_studio_lite.verify_command_inputs"),patch("creative_studio_lite.assemble",side_effect=encode) as render, \
                     patch("creative_studio_lite.command_output_review",return_value=Report("After")), \
                     patch("production_memory.make_movie_receipt",return_value="receipt"):
                    args=(plan,source,dest,True)
                    kwargs={"progress":lambda _:None,"review_guard":(state,reviewed),"on_export":receipt}
                    if change_at=="before-save":
                        with self.assertRaisesRegex(ValueError,"đã thay đổi sau xác nhận"):
                            cb.assemble_existing_movie(*args,**kwargs)
                        self.assertEqual(list(outdir.iterdir()),[]);render.assert_not_called();receipt.assert_not_called()
                    elif change_at:
                        with self.assertRaises(cb.MovieInterrupted) as failure:
                            cb.assemble_existing_movie(*args,**kwargs)
                        self.assertIn("đã thay đổi sau xác nhận",failure.exception.cause)
                        self.assertTrue(failure.exception.project.is_file());receipt.assert_not_called()
                        if change_at=="before-render":
                            self.assertIsNone(failure.exception.movie);self.assertFalse(dest.exists());render.assert_not_called()
                        else:
                            self.assertEqual(failure.exception.movie,dest);self.assertEqual(failure.exception.stage,"after")
                            self.assertEqual(dest.read_bytes(),b"completed movie");render.assert_called_once()
                    else:
                        movie,project=cb.assemble_existing_movie(*args,**kwargs)
                        self.assertEqual(movie,dest);self.assertTrue(project.is_file());receipt.assert_called_once_with("receipt")
                self.assertEqual(list(source.iterdir()),[clip])
                self.assertEqual(state,new_progress(plan))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_automatic_movie_mixes_original_voice_and_music(self):
        import array,math
        from creative_studio_lite import load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/"source";source.mkdir()
            clip=source/"shot-001.mp4";voice=base/"voice.wav";music=base/"music.wav"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1",
                "-f","lavfi","-i","sine=frequency=330:sample_rate=48000:duration=1",
                "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(clip)],check=True)
            for path,freq in ((voice,660),(music,990)):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"sine=frequency={freq}:sample_rate=48000:duration=1",str(path)],check=True)
            original=clip.read_bytes();plan={"ratio":"9:16","shots":[{"shot":1}]}
            receipts=[]
            with patch.object(cb,"generate_batch",side_effect=AssertionError("No generation for existing clips")):
                movie,project=cb.assemble_existing_movie(plan,source,base/"film.mp4",True,progress=lambda _:None,
                    audio=voice,music=music,ambient_volume=40,voice_volume=80,music_volume=25,keep_original=True,on_export=receipts.append)
            self.assertEqual(len(receipts),1)
            from production_memory import snapshot,verify_movie_receipt
            self.assertEqual(verify_movie_receipt(receipts[0]),movie)
            self.assertEqual(receipts[0].export["settings"],snapshot("9:16",0,True,voice,{},music,40,80,25))

            saved=load_edit_project(project)
            self.assertEqual((saved.mute,saved.ambient_volume,saved.voice_volume,saved.music_volume),(True,40,80,25))
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(movie),"-map","0:a:0","-ac","1","-ar","48000","-f","s16le","-"])
            samples=array.array("h");samples.frombytes(raw)
            # Ignore AAC boundary padding, measure the middle of the mix.
            window=samples[4800:24000]
            def amplitude(freq):
                a=sum(x*math.cos(2*math.pi*freq*i/48000) for i,x in enumerate(window))
                b=sum(x*math.sin(2*math.pi*freq*i/48000) for i,x in enumerate(window))
                return 2*math.hypot(a,b)/len(window)
            values=[amplitude(f) for f in (330,660,990)]
            self.assertTrue(all(v>100 for v in values),values)
            self.assertGreater(values[1],values[0])
            self.assertGreater(values[0],values[2])
            self.assertEqual(clip.read_bytes(),original)

    def test_automatic_movie_keep_original_and_invalid_levels(self):
        from creative_studio_lite import load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/"source";source.mkdir()
            (source/"shot-001.mp4").write_bytes(b"fixture")
            plan={"ratio":"9:16","shots":[{"shot":1}]}
            with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                    patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.render_edit_project",return_value=base/"movie.mp4"):
                _,project=cb.assemble_existing_movie(plan,source,base/"movie.mp4",True,keep_original=True,ambient_volume=25,progress=lambda _:None)
            saved=load_edit_project(project)
            self.assertFalse(saved.mute);self.assertEqual(saved.ambient_volume,25)
            with patch.object(cb,"generate_batch") as batch:
                for options in ({"ambient_volume":-1},{"ambient_volume":101},{"ambient_volume":True},{"keep_original":1}):
                    with self.subTest(options=options),self.assertRaises(ValueError):
                        cb.generate_movie(PLAN,GRAPH,base/"invalid.mp4",True,**options)
                batch.assert_not_called()

    def test_existing_movie_invalid_sources_no_project(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);source=base/"source";source.mkdir()
            outdir=base/"exports";outdir.mkdir()
            (source/"shot-001.mp4").write_bytes(b"fixture")
            with patch.object(cb,"generate_batch") as batch:
                with self.assertRaisesRegex(ValueError,"Thiếu cảnh"):
                    cb.assemble_existing_movie(PLAN,source,outdir/"movie.mp4",True,progress=lambda _:None)
                (source/"shot-002.mp4").write_bytes(b"not video")
                with self.assertRaises(ValueError):
                    cb.assemble_existing_movie(PLAN,source,outdir/"movie.mp4",True,progress=lambda _:None)
                batch.assert_not_called()
            self.assertFalse(list(outdir.iterdir()))

    def test_movie_dialogue_parse_and_free_policy(self):
        from creative_studio_lite import LocalVoice
        voices={"Đinh":LocalVoice(Path("male.onnx"),0),"Ninh":LocalVoice(Path("female.onnx"),1)}
        lines=cb.parse_movie_dialogue("2 | Ninh | Em chúc anh hạnh phúc!\n1 | Đinh | Chúc mừng năm mới!",2,voices)
        self.assertEqual(lines[1],(voices["Đinh"],"Chúc mừng năm mới!"))
        self.assertEqual(lines[2],(voices["Ninh"],"Em chúc anh hạnh phúc!"))
        for bad in ("1 | Đinh | x\n1 | Ninh | y","3 | Ninh | x","1 | unknown | x","1 | Đinh |","1 | Đinh | "+"a"*161,"x"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):cb.parse_movie_dialogue(bad,2,voices)

    def test_scene_voice_timing_uses_numbered_clip_and_non_overlap_window(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);take=base/"voice.wav";take.write_bytes(b"fixture")
            clips=[base/f"shot-{n:03}.mp4" for n in (1,2,3)]
            for clip in clips:clip.write_bytes(b"clip"+clip.name.encode())
            calls=[];voice_length=[5.0];clip_length=[6.0]
            def inspect(path):
                calls.append(path)
                kind,seconds=("audio",voice_length[0]) if path==take.resolve() else ("video",clip_length[0])
                return {"streams":[{"codec_type":kind,"duration":str(seconds)}],"format":{"duration":"99"}}
            fit=cb.inspect_movie_scene_voice(base,3,1,take,500,inspect=inspect)
            self.assertEqual((fit.clip,fit.take_seconds,fit.clip_seconds,fit.available_seconds,fit.status),
                             (clips[0].resolve(),5.0,6.0,5.5,"fits"))
            self.assertEqual(calls,[take.resolve(),clips[0].resolve()])
            voice_length[0]=5.4
            long=cb.inspect_movie_scene_voice(base,3,2,take,500,inspect=inspect)
            self.assertEqual((long.available_seconds,long.status,long.blocked),(5.0,"too_long",True))
            self.assertIn("giảm mờ chồng",cb.scene_voice_timing_text(long))
            self.assertIn("mờ chồng",cb.scene_voice_lip_sync_reason(long))
            self.assertEqual(cb.scene_voice_lip_sync_window(fit),(0,500))
            self.assertEqual(cb.scene_voice_lip_sync_window(long),(500,500))
            voice_length[0]=5.02
            edge=cb.inspect_movie_scene_voice(base,3,2,take,500,inspect=inspect)
            self.assertEqual(edge.status,"near_limit")
            clip_length[0]=1.01
            short=cb.inspect_movie_scene_voice(base,3,2,take,500,inspect=inspect)
            self.assertEqual(short.status,"transition_short")
            unknown=cb.inspect_movie_scene_voice(None,3,2,take,500,inspect=inspect)
            self.assertEqual(unknown.status,"no_clip")
            self.assertIsNone(unknown.clip)
            self.assertTrue(cb.scene_voice_lip_sync_reason(unknown))
            # Media with a container estimate is not falsely classified as exact.
            def approximate(path):
                return {"streams":[{"codec_type":"audio" if path==take.resolve() else "video","duration":"N/A"}],"format":{"duration":"6"}}
            estimate=cb.inspect_movie_scene_voice(base,3,2,take,500,inspect=approximate)
            self.assertEqual((estimate.status,estimate.exact),("estimate",False))
            self.assertFalse(estimate.blocked)
            duplicate=base/"shot-2.mov";duplicate.write_bytes(b"duplicate")
            with self.assertRaisesRegex(ValueError,"trùng"):cb.inspect_movie_scene_voice(base,3,2,take,500,inspect=inspect)
            duplicate.unlink()
            with self.assertRaises(ValueError):cb.inspect_movie_scene_voice(base,3,4,take,0,inspect=inspect)
            with self.assertRaises(ValueError):cb.inspect_movie_scene_voice(base,3,2,take,123,inspect=inspect)

    def test_scene_voice_timing_rejects_source_changes_invalid_stream_and_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);take=base/"voice.wav";take.write_bytes(b"fixture")
            clip=base/"shot-001.mp4";clip.write_bytes(b"video")
            def inspect(path):
                return {"streams":[{"codec_type":"audio" if path==take.resolve() else "video","duration":"1"}]}
            result=cb.inspect_movie_scene_voice(base,1,1,take,0,inspect=inspect)
            cb.verify_movie_scene_voice(result,base,1,1,take,0)
            take.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"đã đổi"):cb.verify_movie_scene_voice(result,base,1,1,take,0)
            result=cb.inspect_movie_scene_voice(base,1,1,take,0,inspect=inspect)
            clip.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError,"đã đổi"):cb.verify_movie_scene_voice(result,base,1,1,take,0)
            with self.assertRaisesRegex(ValueError,"không có luồng audio"):
                cb.inspect_movie_scene_voice(base,1,1,take,0,inspect=lambda _:{"streams":[]})
            stop=threading.Event();stop.set()
            with patch.object(cb,"executable",side_effect=AssertionError("Must not probe after cancellation")):
                with self.assertRaisesRegex(RuntimeError,"dừng"):cb.inspect_movie_scene_voice(base,1,1,take,0,cancelled=stop)
            def mutate(path):
                result=inspect(path)
                if path==clip.resolve():clip.write_bytes(b"new")
                return result
            with self.assertRaisesRegex(ValueError,"đã đổi"):cb.inspect_movie_scene_voice(base,1,1,take,0,inspect=mutate)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_scene_voice_timing_real_local_ffprobe_without_writing_sources(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);clip=base/"shot-001.mp4";take=base/"voice.wav"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1.5",
                "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=340:duration=1",str(take)],check=True)
            hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (clip,take)}
            result=cb.inspect_movie_scene_voice(base,1,1,take,0)
            self.assertTrue(result.exact);self.assertEqual(result.status,"fits")
            self.assertAlmostEqual(result.clip_seconds,1.5,delta=.03);self.assertAlmostEqual(result.take_seconds,1,delta=.03)
            self.assertEqual(cb.scene_voice_lip_sync_reason(result),"")
            cb.verify_movie_scene_voice(result,base,1,1,take,0)
            self.assertEqual(set(base.iterdir()),{clip,take})
            self.assertTrue(all(hashlib.sha256(p.read_bytes()).hexdigest()==sha for p,sha in hashes.items()))

    def test_scene_voice_revision_preserves_other_piper_rows_and_recorded_scenes(self):
        import wave
        from creative_studio_lite import LocalVoice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);take=base/"selected.wav"
            with wave.open(str(take),"wb") as w:
                w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(b"\0\0"*1600)
            piper=LocalVoice(base/"voice.onnx",0);other=base/"other.wav"
            dialogue={1:(piper,"Xin chào"),2:(piper,"Chào anh"),3:(other,"Bản thu khác")}
            text="2 | Ninh | Chào anh\r\n\r\n 1 | Ninh | Xin chào\n"
            with patch("vietnamese_voice_bridge._request",side_effect=AssertionError("Must not call AI")),patch("creative_studio_lite.piper_command",side_effect=AssertionError("Must not synthesize")):
                revised,manifest=cb.revise_movie_scene_dialogue(dialogue,text,3,2,take=take,caption=" Lời mới ")
                self.assertEqual(revised,{**dialogue,2:(take.resolve(),"Lời mới")})
                self.assertEqual(manifest,"\r\n 1 | Ninh | Xin chào\n")
                # Removing the selected recording does not change the remaining Piper manifest.
                removed,untouched=cb.revise_movie_scene_dialogue(revised,manifest,3,2)
                self.assertEqual(removed,{1:dialogue[1],3:dialogue[3]})
                self.assertEqual(untouched,manifest)
                # Replacing a recorded scene preserves every Piper row, including exact formatting.
                changed,same=cb.revise_movie_scene_dialogue(dialogue,text,3,3,take=take,caption="Chào em")
                self.assertEqual(changed[3],(take.resolve(),"Chào em"));self.assertEqual(same,text)
                added,unchanged=cb.revise_movie_scene_dialogue({}, "",3,1,take=take,caption="Chào em")
                self.assertEqual((added,unchanged),({1:(take.resolve(),"Chào em")},""))
            self.assertEqual(dialogue[2],(piper,"Chào anh"))

    def test_scene_voice_revision_rejects_stale_manifest_and_invalid_take(self):
        import wave
        from creative_studio_lite import LocalVoice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);take=base/"selected.wav"
            with wave.open(str(take),"wb") as w:
                w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(b"\0\0"*1600)
            dialogue={1:(LocalVoice(base/"voice.onnx",0),"Chào em")}
            good="1 | Ninh | Chào em"
            for bad in ("","1 | Ninh | Khác","2 | Ninh | Chào em",good+"\n"+good):
                with self.assertRaisesRegex(ValueError,"Piper không khớp"):cb.revise_movie_scene_dialogue(dialogue,bad,2,1,take=take,caption="Mới")
            for caption in ("","a\nb","a"*161,None):
                with self.assertRaises(ValueError):cb.revise_movie_scene_dialogue(dialogue,good,2,1,take=take,caption=caption)
            for number in (True,0,3):
                with self.assertRaises(ValueError):cb.revise_movie_scene_dialogue(dialogue,good,2,number,take=take,caption="Mới")
            with self.assertRaises(ValueError):cb.revise_movie_scene_dialogue(dialogue,good,2,1,take=take,caption="Mới",music=take)
            bad=base/"bad.wav";bad.write_bytes(b"not audio")
            with self.assertRaises(ValueError):cb.revise_movie_scene_dialogue(dialogue,good,2,1,take=bad,caption="Mới")
            with self.assertRaises(FileNotFoundError):cb.revise_movie_scene_dialogue(dialogue,good,2,1,take=base/"missing.mp3",caption="Mới")
            self.assertEqual(dialogue[1][1],"Chào em")

    def test_movie_manifest_reader_matches_command_format_and_bounds(self):
        from creative_studio_lite import LocalVoice
        profiles={"Ninh":LocalVoice(Path("voice.onnx"),0)}
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);txt=base/"loi-thoai.txt"
            line="2 | Ninh | Chào anh!"
            txt.write_text(line,encoding="utf-8-sig")
            self.assertEqual(cb.read_movie_dialogue_text(txt,2,profiles),
                (line,{2:(profiles["Ninh"],"Chào anh!")}))
            for raw in (b"\xff",b"x"*48004,b"3 | Ninh | Invalid",b"1 | unknown | Missing"):
                txt.write_bytes(raw)
                with self.assertRaises(ValueError):cb.read_movie_dialogue_text(txt,2,profiles)
            wrong=base/"dialogue.csv";wrong.write_text(line,encoding="utf-8")
            with self.assertRaises(ValueError):cb.read_movie_dialogue_text(wrong,2,profiles)

    def test_numbered_movie_recordings_match_missing_scenes_atomically(self):
        from creative_studio_lite import LocalVoice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            audio=base/"SHOT_0002.WAV";audio.write_bytes(b"fixture")
            txt=base/"shot-02.txt";txt.write_text("Chào anh!",encoding="utf-8-sig")
            existing={1:(LocalVoice(Path("voice.onnx"),0),"Đinh")}
            (base/"shot-001.wav").write_bytes(b"ignored")
            (base/"loi-thoai.txt").write_text("unrelated",encoding="utf-8")
            self.assertEqual(cb.numbered_movie_recordings(base,3,existing),{2:(audio.resolve(),"Chào anh!")})
            self.assertEqual(set(existing),{1})
            duplicate=base/"shot-002.mp3";duplicate.write_bytes(b"duplicate")
            with self.assertRaisesRegex(ValueError,"Cảnh 2"):cb.numbered_movie_recordings(base,3,existing)
            duplicate.unlink()
            outside=base/"shot-004.txt";outside.write_text("outside",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"ngoài kế hoạch"):cb.numbered_movie_recordings(base,3,existing)
            outside.unlink()
            for value in (b"\xff",b"",b"two\nlines",b"x"*161,b"x"*4097):
                txt.write_bytes(value)
                with self.assertRaises(ValueError):cb.numbered_movie_recordings(base,3,existing)
            txt.unlink()
            with self.assertRaisesRegex(ValueError,"Cảnh 2"):cb.numbered_movie_recordings(base,3,existing)
            txt.write_text("Chào anh!",encoding="utf-8");audio.write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"rỗng"):cb.numbered_movie_recordings(base,3,existing)
            for count,rows in ((0,{}),(3,{4:("x","y")}),(3,{True:("x","y")})):
                with self.assertRaises(ValueError):cb.numbered_movie_recordings(base,count,rows)
            self.assertEqual(set(existing),{1})

    def test_mixed_movie_scene_dialogue_draft_validates_without_engines(self):
        from creative_studio_lite import LocalVoice,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);clips=base/"clips";clips.mkdir()
            for i in (1,2):(clips/f"shot-{i:03}.mp4").write_bytes(b"fixture")
            model=base/"voice.onnx";model.write_bytes(b"mock")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            take=base/"shot-002.wav";take.write_bytes(b"mock")
            (base/"shot-002.txt").write_text("Chào anh!",encoding="utf-8")
            lines={1:(LocalVoice(model.resolve(),0),"Xin chào!")}
            lines.update(cb.numbered_movie_recordings(base,2,lines))
            with patch.object(cb,"generate_batch",side_effect=AssertionError("No generation")),patch.object(cb,"probe",side_effect=AssertionError("No probe")),patch("creative_studio_lite.piper_command",side_effect=AssertionError("No synthesis")):
                dest,_=cb.save_existing_movie_draft(PLAN,clips,base/"film.cstudio.json",True,dialogue=lines,voice_volume=74,ambient_volume=37)
                project=load_edit_project(dest)
                self.assertEqual(project.dialogue,{(clips/f"shot-{n:03}.mp4").resolve():entry for n,entry in lines.items()})
                self.assertEqual((project.ambient_volume,project.voice_volume),(37,74))
                with self.assertRaises(ValueError):cb.save_existing_movie_draft(PLAN,clips,base/"bad.cstudio.json",True,dialogue=lines,audio=take)
                with self.assertRaises(ValueError):cb.save_existing_movie_draft(PLAN,clips,base/"bad.cstudio.json",True,dialogue={3:lines[1]})
                self.assertFalse((base/"bad.cstudio.json").exists())
            with patch.object(cb,"generate_batch") as batch,patch.object(cb,"probe",return_value={"streams":[]}):
                with self.assertRaisesRegex(ValueError,"bản thu cảnh 2"):
                    cb.generate_movie(PLAN,GRAPH,base/"invalid.mp4",True,dialogue={2:lines[2]})
                batch.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_numbered_recording_movie_real_offline_export_and_preserves_original_audio(self):
        import hashlib,math,struct
        from creative_studio_lite import load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);clips=base/"clips";clips.mkdir()
            inputs=[clips/f"shot-{i:03}.mp4" for i in (1,2)]
            for clip in inputs:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1",
                    "-f","lavfi","-i","sine=frequency=340:duration=1","-c:v","libx264","-pix_fmt","yuv420p",
                    "-c:a","aac","-shortest",str(clip)],check=True)
            take=base/"shot-002.wav"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=840:duration=1",str(take)],check=True)
            (base/"shot-002.txt").write_text("Chào anh!",encoding="utf-8")
            hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in [*inputs,take]}
            plan={**PLAN,"ratio":"16:9"}
            dialogue=cb.numbered_movie_recordings(base,2,{})
            with patch.object(cb,"generate_batch",side_effect=AssertionError("No AI")),patch("creative_studio_lite.piper_command",side_effect=AssertionError("No Piper")),patch("vietnamese_voice_bridge._request",side_effect=AssertionError("No bridge request")):
                movie,project=cb.assemble_existing_movie(plan,clips,base/"movie.mp4",True,dialogue=dialogue,
                    ambient_volume=37,voice_volume=74,progress=lambda _:None)
            reopened=load_edit_project(project)
            self.assertEqual(reopened.dialogue,{inputs[1].resolve():(take.resolve(),"Chào anh!")})
            self.assertEqual((reopened.ambient_volume,reopened.voice_volume),(37,74))
            self.assertTrue(all(hashlib.sha256(p.read_bytes()).hexdigest()==sha for p,sha in hashes.items()))
            # Analyze both independent diagnostic tones over the second scene, away from edges.
            data=subprocess.run(["ffmpeg","-v","error","-i",str(movie),"-vn","-ac","1","-ar","16000","-f","s16le","-"],check=True,capture_output=True).stdout
            samples=struct.unpack("<"+"h"*(len(data)//2),data)[18400:28000]
            self.assertGreater(len(samples),9000)
            for freq in (340,840):
                amp=2*abs(sum(s*complex(math.cos(2*math.pi*freq*i/16000),math.sin(2*math.pi*freq*i/16000)) for i,s in enumerate(samples)))/len(samples)
                self.assertGreater(amp,100,(freq,amp))

    def test_movie_voice_or_asr_validation_before_generation(self):
        from creative_studio_lite import LocalVoice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"voice.onnx";model.write_bytes(b"mock")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            lines={1:(LocalVoice(model,0),"Xin chào!")}
            with patch.object(cb,"generate_batch") as batch:
                with patch("creative_studio_lite.piper_command",side_effect=RuntimeError("Piper chưa sẵn sàng")):
                    with self.assertRaisesRegex(RuntimeError,"Piper chưa sẵn sàng"):
                        cb.generate_movie(PLAN,GRAPH,base/"out.mp4",True,dialogue=lines)
                with self.assertRaises(ValueError):cb.generate_movie(PLAN,GRAPH,base/"out.mp4",True,dialogue={3:lines[1]})
                with self.assertRaisesRegex(ValueError,"Whisper cần âm thanh"):
                    cb.generate_movie(PLAN,GRAPH,base/"out.mp4",True,asr_model=base/"missing")
                batch.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_movie_piper_and_generated_captions(self):
        import sys
        from creative_studio_lite import LocalVoice,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(x)],check=True)
            model=base/"voice.onnx";model.write_bytes(b"mock")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            script=base/"fake_piper.py"
            script.write_text("""import argparse,pathlib,wave,struct
p=argparse.ArgumentParser()
for flag in ('-m','-c','-s','--input-file','-f'):p.add_argument(flag,required=True)
a=p.parse_args()
assert pathlib.Path(a.input_file).read_text(encoding='utf-8').strip()==('Chúc mừng năm mới!' if a.s=='0' else 'Em chúc anh hạnh phúc!')
with wave.open(a.f,'wb') as w:
    w.setparams((1,2,24000,0,'NONE','not compressed'))
    w.writeframes(struct.pack('<h',4000)*6000)
""",encoding="utf-8")
            lines={1:(LocalVoice(model,0),"Chúc mừng năm mới!"),2:(LocalVoice(model,1),"Em chúc anh hạnh phúc!")}
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.piper_command",return_value=[sys.executable,str(script)]):
                movie,project=cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,dialogue=lines,progress=lambda _:None)
            p=load_edit_project(project)
            self.assertEqual(p.dialogue[clips[0].resolve()][0].speaker,0)
            self.assertEqual(p.dialogue[clips[1].resolve()][0].speaker,1)
            self.assertEqual(p.dialogue[clips[1].resolve()][1],"Em chúc anh hạnh phúc!")
            info=cb.probe(movie,cb.executable("ffprobe"))
            self.assertTrue(any(x["codec_type"]=="audio" for x in info["streams"]))
            self.assertAlmostEqual(float(info["format"]["duration"]),2,delta=.1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_movie_whisper_from_supplied_audio(self):
        import sys
        from creative_studio_lite import load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(x)],check=True)
            sound=base/"voice.wav";subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=400:duration=1",str(sound)],check=True)
            model=base/"whisper";model.mkdir()
            for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/name).write_bytes(b"mock")
            script=base/"fake_asr.py"
            script.write_text("import sys,pathlib,os\nassert os.environ['HF_HUB_OFFLINE']=='1'\nassert pathlib.Path(sys.argv[2]).is_file()\npathlib.Path(sys.argv[3]).write_text('1\\n00:00:00,000 --> 00:00:00,600\\nXin chào!\\n',encoding='utf-8')\n",encoding="utf-8")
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.asr_worker_command",return_value=[sys.executable,str(script)]):
                movie,project=cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,audio=sound,asr_model=model,progress=lambda _:None)
            p=load_edit_project(project)
            self.assertEqual(p.asr_model,model.resolve())
            self.assertEqual(p.audio,sound.resolve())
            self.assertTrue(movie.is_file())

    def test_movie_invalid_setup_never_submits(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);existing=base/"exists.mp4";existing.write_bytes(b"keep")
            bad=base/"bad.srt";bad.write_text("invalid",encoding="utf-8")
            with patch.object(cb,"generate_batch") as batch:
                for output,confirmed,opts in (
                    (existing,True,{}),(base/"new.mp4",False,{}),(base/"new.mov",True,{}),
                    (base/"new.mp4",True,{"transition_ms":100}),(base/"new.mp4",True,{"subtitles":bad})):
                    with self.subTest(opts=opts,output=output),self.assertRaises(ValueError):
                        cb.generate_movie(PLAN,GRAPH,output,confirmed,progress=lambda _:None,**opts)
                batch.assert_not_called()
            self.assertEqual(existing.read_bytes(),b"keep")
            self.assertFalse((base/"new.mp4").exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_existing_movie_music_only_and_corrupt_history(self):
        from creative_studio_lite import load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();source=root/"source";source.mkdir()
            clip=source/"shot-001.mp4";music=root/"music.wav";output=root/"film.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=210:duration=1",str(music)],check=True)
            before=(clip.read_bytes(),music.read_bytes())
            self.history.write_bytes(b"corrupt history")
            notices=[]
            with patch.object(cb,"generate_batch",side_effect=AssertionError("must not generate")),patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("must not connect")):
                movie,project=cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=notices.append,music=music,music_volume=34)
            saved=load_edit_project(project)
            self.assertEqual((saved.music,saved.music_volume,saved.audio),(music,34,None))
            self.assertTrue(any(x["codec_type"]=="audio" for x in cb.probe(movie,cb.executable("ffprobe"))["streams"]))
            self.assertIn("0 lỗi",(project.parent/"quality-after.txt").read_text(encoding="utf-8"))
            self.assertTrue(any("Không cập nhật lịch sử" in n for n in notices))
            self.assertEqual(self.history.read_bytes(),b"corrupt history")
            self.assertEqual((clip.read_bytes(),music.read_bytes()),before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_movie_preflight_error_preserves_project_and_report(self):
        from creative_studio_lite import load_recent_projects,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();source=root/"source";source.mkdir()
            clip=source/"shot-001.mp4";srt=root/"captions.srt";output=root/"film.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            srt.write_text("1\n00:00:00,000 --> 00:00:10,000\nXin chào!\n",encoding="utf-8")
            before=clip.read_bytes()
            with self.assertRaisesRegex(cb.MovieInterrupted,"Kiểm tra trước khi dựng có lỗi") as failure:
                cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=lambda _:None,subtitles=srt)
            [project]=load_recent_projects(self.history)
            self.assertEqual((failure.exception.project,failure.exception.movie,failure.exception.stage),(project,None,"before"))
            self.assertEqual(failure.exception.source_folder,source)
            from quality_check import movie_recovery_text
            [evidence]=failure.exception.checks
            self.assertEqual((evidence.phase,evidence.path),("before",project.parent/"quality-before.txt"))
            self.assertTrue(any(level=="error" and code=="srt_end" for level,code,_ in evidence.issues))
            diagnosis=movie_recovery_text(failure.exception)
            self.assertIn("Rút ngắn mốc kết thúc SRT",diagnosis)
            self.assertIn("Chưa xác nhận đã ghi",diagnosis)
            journal=failure.exception.recovery_path
            self.assertEqual(journal,project.parent/cb.MOVIE_RECOVERY_NAME)
            restored=cb.load_movie_recovery(journal)
            self.assertEqual(restored.checks,failure.exception.checks)
            self.assertEqual(restored.stage,"before")
            self.assertEqual(cb.load_movie_run(project.parent/cb.MOVIE_RUN_NAME)["stage"],"saved")
            self.assertEqual(cb.verify_movie_recovery_project(restored),project)
            self.assertIn("Rút ngắn mốc kết thúc SRT",movie_recovery_text(restored))
            self.assertEqual(load_edit_project(project).subtitles,srt)
            self.assertIn("SRT kết thúc",(project.parent/"quality-before.txt").read_text(encoding="utf-8"))
            self.assertFalse((project.parent/"quality-after.txt").exists())
            self.assertFalse(output.exists())
            self.assertEqual(clip.read_bytes(),before)
            # Correct the saved project and render without any AI or new source clips.
            from dataclasses import replace
            from creative_studio_lite import save_edit_project,render_edit_project
            original_project=project.read_bytes()
            corrected=save_edit_project(root/"corrected.cstudio.json",replace(load_edit_project(project),subtitles=None))
            with patch.object(cb,"generate_batch",side_effect=AssertionError("Recovery must not generate clips")):
                self.assertEqual(render_edit_project(corrected,output,progress=lambda _:None,verify=True),output)
            self.assertTrue(output.is_file())
            self.assertEqual(project.read_bytes(),original_project)
            self.assertEqual(clip.read_bytes(),before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_movie_postflight_error_preserves_mp4_and_report(self):
        from creative_studio_lite import load_recent_projects
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();source=root/"source";source.mkdir()
            clip=source/"shot-001.mp4";output=root/"film.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x90:r=30:d=0.5","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            report=Report("Kiểm tra sau xuất");report.add("error","missing_audio","Lỗi mô phỏng")
            receipts=[]
            with patch("creative_studio_lite.command_output_review",return_value=report):
                with self.assertRaisesRegex(cb.MovieInterrupted,"MP4 đã lưu tại") as failure:
                    cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=lambda _:None,on_export=receipts.append)
            self.assertEqual(receipts,[])

            [project]=load_recent_projects(self.history)
            self.assertEqual((failure.exception.project,failure.exception.movie,failure.exception.stage),(project,output,"after"))
            from quality_check import movie_recovery_text
            self.assertEqual([x.phase for x in failure.exception.checks],["before","after"])
            self.assertEqual(failure.exception.checks[-1].path,project.parent/"quality-after.txt")
            diagnosis=movie_recovery_text(failure.exception)
            self.assertIn("Kiểm tra nguồn tiếng và chế độ phối âm",diagnosis)
            self.assertIn("chưa nghiệm thu",diagnosis)
            journal=failure.exception.recovery_path;restored=cb.load_movie_recovery(journal)
            self.assertEqual((restored.stage,restored.movie,restored.checks),("after",output,failure.exception.checks))
            self.assertEqual(cb.load_movie_run(project.parent/cb.MOVIE_RUN_NAME)["stage"],"encoded")
            self.assertIn("chưa nghiệm thu",movie_recovery_text(restored))
            self.assertTrue(output.is_file())
            self.assertTrue(project.is_file())
            after=project.parent/"quality-after.txt";before=after.read_bytes()
            self.assertIn("Lỗi mô phỏng",before.decode("utf-8"))
            with self.assertRaises(FileExistsError):cb.save_movie_quality_report(project.parent,"after",report)
            self.assertEqual(after.read_bytes(),before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_movie_audio_and_encoder_validation_before_ai(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();sound=root/"sound.wav";bad=root/"bad.wav";bad.write_bytes(b"not audio")
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=210:duration=1",str(sound)],check=True)
            with patch.object(cb,"generate_batch") as batch:
                for options in ({"music_volume":101},{"voice_volume":True},{"music":bad},{"audio":sound,"music":sound}):
                    with self.subTest(options=options),self.assertRaises((ValueError,RuntimeError)):
                        cb.generate_movie(PLAN,GRAPH,root/"movie.mp4",True,progress=lambda _:None,**options)
                with patch("creative_studio_lite.verify_h264_engine",side_effect=RuntimeError("Mã hóa chưa sẵn sàng")):
                    with self.assertRaisesRegex(RuntimeError,"Mã hóa chưa sẵn sàng"):
                        cb.generate_movie(PLAN,GRAPH,root/"movie.mp4",True,progress=lambda _:None)
                batch.assert_not_called()
            self.assertFalse((root/"movie.mp4").exists())

    def test_movie_cancel_after_generation_keeps_clips(self):
        cancel=threading.Event()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:x.write_bytes(b"fixture")
            def fake(*args,**kwargs):
                cancel.set();return clips
            with patch.object(cb,"generate_batch",side_effect=fake):
                with self.assertRaisesRegex(RuntimeError,"Các clip đã tạo vẫn ở"):
                    cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,cancelled=cancel,progress=lambda _:None)
            self.assertTrue(all(x.exists() for x in clips))
            self.assertFalse((base/"movie.mp4").exists())

    def test_movie_render_failure_keeps_project(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:x.write_bytes(b"fixture")
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.render_edit_project",side_effect=RuntimeError("render failed")):
                with self.assertRaisesRegex(cb.MovieInterrupted,"Mở lại dự án") as failure:
                    cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,progress=lambda _:None)
            self.assertTrue((folder/"film.cstudio.json").is_file())
            self.assertEqual(failure.exception.project.resolve(),(folder/"film.cstudio.json").resolve())
            self.assertIsNone(failure.exception.movie)
            from creative_studio_lite import load_recent_projects
            self.assertEqual(load_recent_projects(self.history),[(folder/"film.cstudio.json").resolve()])
            self.assertTrue(all(x.exists() for x in clips))
            self.assertFalse((base/"movie.mp4").exists())

    def test_movie_no_recovery_project_if_save_failed(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:x.write_bytes(b"fixture")
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.save_edit_project",side_effect=OSError("save failed")):
                with self.assertRaisesRegex(cb.MovieInterrupted,"chưa lưu dự án") as failure:
                    cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,progress=lambda _:None)
            self.assertEqual((failure.exception.project,failure.exception.movie,failure.exception.stage),(None,None,"save-project"))
            self.assertEqual(failure.exception.source_folder,folder)
            self.assertTrue(all(x.read_bytes()==b"fixture" for x in clips))
            self.assertFalse((folder/"film.cstudio.json").exists())
            self.assertFalse((base/"movie.mp4").exists())

    def test_movie_recovery_guidance_unknown_error_or_cancel(self):
        from quality_check import MovieCheckEvidence,Report,movie_recovery_text
        report=Report("Before");report.add("error","unrecognized","Chi tiết lỗi gốc")
        evidence=MovieCheckEvidence.capture("before",report)
        report.add("warning","srt_end","Later mutation")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            failure=cb.MovieInterrupted(RuntimeError("Lỗi ghi báo cáo"),base,base/"film.cstudio.json",
                                        None,"before",checks=(evidence,),cancelled=True)
            result=movie_recovery_text(failure)
            self.assertIn("Có yêu cầu dừng",result)
            self.assertIn("Chi tiết lỗi gốc",result)
            self.assertIn("Chưa có gợi ý sửa cụ thể",result)
            self.assertIn("Chưa xác nhận đã lưu tệp báo cáo",result)
            self.assertNotIn("Later mutation",result)
            self.assertNotIn("Rút ngắn mốc kết thúc SRT",result)
            self.assertEqual(list(base.iterdir()),[])

    def test_movie_report_write_failure_retains_findings_without_report_path(self):
        from quality_check import Report,movie_recovery_text
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:x.write_bytes(b"fixture")
            report=Report("Before");report.add("error","dialogue_timing","Cảnh 1 dài quá")
            def simulated_render(*args,**kwargs):
                kwargs["on_report"]("before",report)
                self.fail("Failed report write should stop render")
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.render_edit_project",side_effect=simulated_render),patch.object(cb,"save_movie_quality_report",side_effect=OSError("cannot write report")):
                with self.assertRaises(cb.MovieInterrupted) as failure:
                    cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,progress=lambda _:None)
            error=failure.exception
            self.assertEqual(error.stage,"before")
            self.assertIsNotNone(error.project);self.assertIsNone(error.movie)
            [evidence]=error.checks
            self.assertIsNone(evidence.path)
            self.assertIn("Rút ngắn lời thoại",movie_recovery_text(error))
            self.assertFalse((folder/"quality-before.txt").exists())
            restored=cb.load_movie_recovery(error.recovery_path)
            self.assertIsNone(restored.checks[0].path)
            self.assertIn("Rút ngắn lời thoại",movie_recovery_text(restored))
            self.assertTrue(all(x.read_bytes()==b"fixture" for x in clips))
            self.assertFalse((base/"movie.mp4").exists())

    def test_movie_recovery_local_snapshot_is_strict_and_does_not_open_media(self):
        from quality_check import Report,MovieCheckEvidence,movie_recovery_text
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();project=base/"film.cstudio.json";project.write_bytes(b"saved project")
            source=base/"missing source";movie=base/"missing movie.mp4"
            report=Report("After");report.add("error","missing_audio","Thiếu tiếng")
            before=MovieCheckEvidence.capture("before",Report("Before"))
            after=MovieCheckEvidence.capture("after",report)
            failure=cb.MovieInterrupted(RuntimeError("postflight failed"),source,project,movie,"after",checks=(before,after),cancelled=True)
            digest=cb.movie_project_digest(project);journal=cb.save_movie_recovery(failure,digest)
            original=journal.read_bytes()
            with self.assertRaises(FileExistsError):cb.save_movie_recovery(failure,digest)
            self.assertEqual(journal.read_bytes(),original)
            project.unlink()
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("must not read project")), \
                 patch.object(cb,"probe",side_effect=AssertionError("must not read media")), \
                 patch.object(cb.http.client,"HTTPConnection",side_effect=AssertionError("no network")):
                restored=cb.load_movie_recovery(journal)
            self.assertEqual((restored.project,restored.movie,restored.source_folder),(project,movie,source))
            self.assertTrue(restored.cancelled);self.assertEqual(restored.checks,(before,after))
            self.assertIn("Bằng chứng lịch sử",movie_recovery_text(restored))
            with self.assertRaises(ValueError):cb.verify_movie_recovery_project(restored)
            project.write_bytes(b"saved project")
            self.assertEqual(cb.verify_movie_recovery_project(restored),project)
            project.write_bytes(b"other project")
            with self.assertRaisesRegex(ValueError,"đã thay đổi"):cb.verify_movie_recovery_project(restored)
            data=json.loads(original)
            for changed in (dict(data,sourceFolder="https://invalid"),dict(data,movie=None),dict(data,stage="render"),
                            dict(data,projectSha256="bad"),dict(data,checks=[data["checks"][1]]),
                            dict(data,schemaVersion=True),dict(data,project="other.cstudio.json")):
                with self.subTest(changed=changed):
                    journal.write_text(json.dumps(changed),encoding="utf-8")
                    with self.assertRaises(ValueError):cb.load_movie_recovery(journal)
            journal.write_bytes(b'{"kind":"a","kind":"b"}')
            with self.assertRaises(ValueError):cb.load_movie_recovery(journal)
            journal.write_bytes(b"x"*(cb.MOVIE_RECOVERY_LIMIT+1))
            with self.assertRaises(ValueError):cb.load_movie_recovery(journal)

    def test_movie_recovery_write_failure_keeps_original_diagnosis(self):
        from quality_check import movie_recovery_text
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"batch";folder.mkdir()
            clips=[folder/"shot-001.mp4",folder/"shot-002.mp4"]
            for x in clips:x.write_bytes(b"fixture")
            with patch.object(cb,"generate_batch",return_value=clips),patch("creative_studio_lite.render_edit_project",side_effect=RuntimeError("original render error")), \
                 patch.object(cb,"save_movie_recovery",side_effect=OSError("disk journal error")):
                with self.assertRaises(cb.MovieInterrupted) as failure:
                    cb.generate_movie(PLAN,GRAPH,base/"movie.mp4",True,progress=lambda _:None)
            error=failure.exception
            self.assertEqual(error.cause,"original render error");self.assertIsNone(error.recovery_path)
            self.assertIn("disk journal error",movie_recovery_text(error))
            self.assertTrue(error.project.is_file());self.assertFalse((folder/cb.MOVIE_RECOVERY_NAME).exists())

    def test_movie_run_markers_are_conservative_and_immutable(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();project=base/"film.cstudio.json";project.write_bytes(b"saved project")
            output=base/"different-name.mp4";path=cb.begin_movie_run(project,output,cb.movie_project_digest(project))
            state=cb.load_movie_run(path)
            self.assertEqual(state["stage"],"saved");self.assertEqual(state["output"],output)
            self.assertIn("Chưa tìm thấy",cb.verify_movie_run_output(state))
            with self.assertRaises(ValueError):cb.record_movie_run_stage(path,"encoded",movie=output)
            output.write_bytes(b"candidate")
            self.assertIn("chưa có mốc xuất",cb.verify_movie_run_output(state))
            with self.assertRaises(ValueError):cb.record_movie_run_stage(path,"prepared")
            output.unlink()
            cb.record_movie_run_stage(path,"prepared")
            prepared=cb.load_movie_run(path)
            self.assertEqual(prepared["stage"],"prepared")
            with self.assertRaises(ValueError):cb.verify_movie_run_project(state)
            output.write_bytes(b"completed movie")
            cb.record_movie_run_stage(path,"encoded",movie=output)
            encoded=cb.load_movie_run(path)
            self.assertEqual(encoded["stage"],"encoded");self.assertIn("khớp dấu vân tay",cb.verify_movie_run_output(encoded))
            with self.assertRaises(ValueError):cb.record_movie_run_stage(path,"encoded",movie=output)
            cb.record_movie_run_stage(path,"reviewed",movie=output,warnings=2)
            reviewed=cb.load_movie_run(path);self.assertEqual(reviewed["warnings"],2)
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("no project read")),patch.object(cb,"_movie_run_identity",side_effect=AssertionError("no media read")):
                self.assertEqual(cb.load_movie_run(path),reviewed)
            output.write_bytes(b"changed movie")
            self.assertIn("không khớp",cb.verify_movie_run_output(reviewed))
            project.write_bytes(b"changed project")
            with self.assertRaises(ValueError):cb.verify_movie_run_project(reviewed)
            (base/"movie-prepared.crecovery.json").unlink()
            with self.assertRaises(ValueError):cb.load_movie_run(path)

    def test_movie_run_records_abrupt_stop_before_and_after_publication(self):
        from quality_check import Report
        for stop_at in ("encode","postflight"):
            with self.subTest(stop_at=stop_at),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
                clip=source/"shot-001.mp4";clip.write_bytes(b"fixture");output=outdir/"movie.mp4"
                def assemble(*args,**kwargs):
                    if stop_at=="encode":raise KeyboardInterrupt("simulate abrupt stop")
                    output.write_bytes(b"completed movie")
                    return output
                with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                     patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.audit_guarded_command",side_effect=lambda p,*_: (Report("Before"),__import__("creative_studio_lite").command_input_manifest(p,full=True))), \
                     patch("creative_studio_lite.verify_command_inputs"),patch("creative_studio_lite.assemble",side_effect=assemble), \
                     patch("creative_studio_lite.command_output_review",side_effect=KeyboardInterrupt("simulate abrupt stop")):
                    with self.assertRaises(KeyboardInterrupt):
                        cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=lambda _:None)
                [journal]=outdir.rglob(cb.MOVIE_RUN_NAME)
                self.assertFalse((journal.parent/cb.MOVIE_RECOVERY_NAME).exists())
                state=cb.load_movie_run(journal)
                self.assertEqual(state["stage"],"prepared" if stop_at=="encode" else "encoded")
                self.assertEqual(state["sourceProof"][0],1)
                self.assertEqual(output.exists(),stop_at=="postflight")
                self.assertTrue(cb.verify_movie_run_project(state).is_file())

    def test_movie_run_marker_failure_keeps_output_without_false_stage(self):
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
            (source/"shot-001.mp4").write_bytes(b"fixture");output=outdir/"movie.mp4"
            notices=[];write=cb._write_run_marker
            def marker(path,value):
                if value["stage"]=="prepared":raise OSError("test marker write error")
                return write(path,value)
            def assemble(*args,**kwargs):
                output.write_bytes(b"completed movie");return output
            with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                 patch("creative_studio_lite.verify_h264_engine"),patch("creative_studio_lite.audit_guarded_command",side_effect=lambda p,*_: (Report("Before"),__import__("creative_studio_lite").command_input_manifest(p,full=True))), \
                 patch("creative_studio_lite.verify_command_inputs"),patch("creative_studio_lite.assemble",side_effect=assemble), \
                 patch("creative_studio_lite.command_output_review",return_value=Report("After")),patch.object(cb,"_write_run_marker",side_effect=marker):
                movie,project=cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=notices.append)
            self.assertEqual(movie,output);self.assertTrue(project.is_file());self.assertEqual(output.read_bytes(),b"completed movie")
            state=cb.load_movie_run(project.parent/cb.MOVIE_RUN_NAME)
            self.assertEqual(state["stage"],"saved")
            self.assertIn("chưa có mốc xuất",cb.verify_movie_run_output(state))
            self.assertTrue(any("test marker write error" in n for n in notices))

    def test_movie_run_full_source_proof_and_new_run_gate(self):
        from creative_studio_lite import EditProject,save_edit_project,command_input_manifest,load_edit_project,confirm_saved_source_use
        from quality_check import Report
        import os
        for prepared in ("v2","v1","saved"):
            with self.subTest(prepared=prepared),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
                project=save_edit_project(base/"film.cstudio.json",EditProject((clip,)))
                draft=load_edit_project(project);output=base/"film.mp4"
                path=cb.begin_movie_run(project,output,cb.movie_project_digest(project))
                if prepared=="v2":
                    cb.record_movie_run_stage(path,"prepared",source_guard=command_input_manifest(draft,full=True))
                    marker=cb._run_marker_path(base,"prepared")
                    row=json.loads(marker.read_text(encoding="utf-8"))
                    self.assertEqual(row["version"],2)
                    self.assertEqual(set(row["sourceProof"]),{"algorithm","fileCount","sha256"})
                    self.assertNotIn(str(clip),marker.read_text(encoding="utf-8"))
                elif prepared=="v1":cb.record_movie_run_stage(path,"prepared")
                state=cb.load_movie_run(path)
                journal=cb.make_movie_recovery_project_guard(state)
                originals={p.name:p.read_bytes() for p in base.iterdir()}
                with patch("creative_studio_lite.audit_command_plan",side_effect=lambda *_:Report("Fresh")):
                    report,guard,comparison=cb.audit_movie_run_resume(state,draft)
                    self.assertIsNotNone(guard)
                    self.assertEqual(comparison[0],"match" if prepared=="v2" else "unverified")
                    self.assertTrue(any(code=="resume_sources" for _,code,_ in report.issues))
                    self.assertEqual({p.name:p.read_bytes() for p in base.iterdir()},originals)
                    stat=clip.stat();clip.write_bytes(b"changed")
                    os.utime(clip,ns=(stat.st_atime_ns,stat.st_mtime_ns))
                    report,guard,comparison=cb.audit_movie_run_resume(state,draft)
                    self.assertEqual(comparison[0],"changed" if prepared=="v2" else "unverified")
                    self.assertFalse(confirm_saved_source_use(comparison,lambda _:False))
                    review=cb.audit_movie_recovery_project(journal)
                    self.assertTrue(any(code=="recovery_sources" and level==("warning" if prepared=="v2" else "info") for level,code,_ in review.issues))
                    output.write_bytes(b"old output appeared")
                    with self.assertRaises(ValueError):cb.audit_movie_run_resume(state,draft)
                    self.assertEqual(output.read_bytes(),b"old output appeared")
                if prepared=="v2":
                    row["sourceProof"]["sha256"]="0"*64
                    marker.write_text(json.dumps(row),encoding="utf-8")
                    with self.assertRaises(ValueError):journal.verify()
                    row["sourceProof"]["fileCount"]=True
                    marker.write_text(json.dumps(row),encoding="utf-8")
                    with self.assertRaises(ValueError):cb.load_movie_run(path)

    def test_movie_run_routes_and_independent_audit_require_fresh_confirmation(self):
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();project=base/"film.cstudio.json";project.write_bytes(b"saved project")
            output=base/"film.mp4";path=cb.begin_movie_run(project,output,cb.movie_project_digest(project));state=cb.load_movie_run(path)
            missing=cb.movie_run_output_route(state);self.assertEqual(missing["action"],"open-project")
            with patch("postflight.audit_export",side_effect=AssertionError("No MP4")):
                with self.assertRaises(ValueError):cb.audit_movie_run_output(state,missing)
            output.write_bytes(b"candidate")
            decision=cb.movie_run_output_route(state);self.assertEqual((decision["status"],decision["action"]),("unrecorded","audit-output"))
            original=path.read_bytes()
            # Independent checking must not read the project, even while the project is missing.
            project.unlink()
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("No project read")),patch("postflight.audit_export",return_value=Report("Independent")) as audit:
                report=cb.audit_movie_run_output(state,decision)
                self.assertEqual(audit.call_args.args,(output,))
                self.assertNotIn("settings",audit.call_args.kwargs)
                self.assertTrue(any(level=="warning" and code=="run_candidate" for level,code,_ in report.issues))
                self.assertIn("chưa nghiệm thu",report.text())
                self.assertEqual(report.recovery_phase,"output")
                self.assertIn("chưa xác nhận thuộc lần dựng này",report.text("repair"))
            self.assertEqual(path.read_bytes(),original);self.assertFalse((base/"movie-reviewed.crecovery.json").exists())
            output.write_bytes(b"replacement")
            with patch("postflight.audit_export",side_effect=AssertionError("Stale confirmation cannot decode")):
                with self.assertRaisesRegex(ValueError,"thay đổi sau xác nhận"):cb.audit_movie_run_output(state,decision)
            decision=cb.movie_run_output_route(state)
            def mutate(*args,**kwargs):
                output.write_bytes(b"changed in audit");return Report("Stale")
            with patch("postflight.audit_export",side_effect=mutate):
                with self.assertRaisesRegex(ValueError,"thay đổi trong lúc kiểm tra"):cb.audit_movie_run_output(state,decision)
            cancel=threading.Event();cancel.set()
            with patch("postflight.audit_export",side_effect=AssertionError("Cancelled audit")):
                with self.assertRaises(RuntimeError):cb.audit_movie_run_output(state,cb.movie_run_output_route(state),cancel)
            self.assertEqual(path.read_bytes(),original)

    def test_independent_audit_discards_changed_run_chain_and_keeps_old_markers(self):
        from quality_check import Report
        for change_at in ("before","during","identity-check",None):
            with self.subTest(change_at=change_at),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();project=base/"film.cstudio.json";project.write_bytes(b"saved project")
                output=base/"film.mp4";path=cb.begin_movie_run(project,output,cb.movie_project_digest(project))
                cb.record_movie_run_stage(path,"prepared");output.write_bytes(b"completed movie")
                cb.record_movie_run_stage(path,"encoded",movie=output)
                state=cb.load_movie_run(path)
                output.write_bytes(b"replacement movie")
                decision=cb.movie_run_output_route(state)
                self.assertEqual(decision["status"],"changed")
                originals={p:p.read_bytes() for p in base.glob("*.crecovery.json")}
                def invalidate():
                    # Simulate another process removing a required marker.
                    (base/"movie-prepared.crecovery.json").unlink()
                def audit(*args,**kwargs):
                    if change_at=="during":invalidate()
                    return Report("Independent")
                if change_at=="before":invalidate()
                if change_at=="identity-check":
                    original_identity=cb._movie_run_identity
                    def identity(p):
                        result=original_identity(p);invalidate();return result
                    with patch.object(cb,"_movie_run_identity",side_effect=identity),patch("postflight.audit_export",side_effect=AssertionError("Must not decode")):
                        with self.assertRaisesRegex(ValueError,"thay đổi sau xác nhận"):
                            cb.audit_movie_run_output(state,decision)
                else:
                    with patch("postflight.audit_export",side_effect=audit) as check:
                        if change_at:
                            with self.assertRaisesRegex(ValueError,"sau xác nhận" if change_at=="before" else "trong lúc kiểm tra"):
                                cb.audit_movie_run_output(state,decision)
                            self.assertEqual(check.call_count,0 if change_at=="before" else 1)
                        else:
                            report=cb.audit_movie_run_output(state,decision)
                            self.assertTrue(any(level=="warning" and code=="run_candidate" for level,code,_ in report.issues))
                            self.assertEqual(cb.load_movie_run(path),state)
                self.assertEqual(output.read_bytes(),b"replacement movie")
                self.assertEqual({p:p.read_bytes() for p in base.glob("*.crecovery.json")},{
                    p:v for p,v in originals.items() if not change_at or p.name!="movie-prepared.crecovery.json"})
                self.assertFalse((base/"movie-reviewed.crecovery.json").exists())

    def test_recent_movie_recovery_discovery_is_bounded_read_only_and_ordered(self):
        from creative_studio_lite import write_recent_projects
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            def make(name):
                folder=base/name;folder.mkdir()
                project=folder/"film.cstudio.json";project.write_bytes(b"saved project")
                run=cb.begin_movie_run(project,folder/"film.mp4",cb.movie_project_digest(project))
                return project,run
            older,older_run=make("older");latest,latest_run=make("latest")
            failure=cb.MovieInterrupted(RuntimeError("private diagnostic"),latest.parent,latest,None,"before")
            latest_error=cb.save_movie_recovery(failure,cb.movie_project_digest(latest))
            # Discovery reports historical evidence even if the draft has moved.
            latest.unlink()
            broken,broken_run=make("broken");broken_run.write_text("{",encoding="utf-8")
            unrelated,unrelated_run=make("unrelated")
            untracked,untracked_run=make("untracked")
            missing=base/"missing"/"film.cstudio.json"
            write_recent_projects(self.history,[latest,broken,older,missing,unrelated.with_name("other.cstudio.json")])
            before=self.history.read_bytes()
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("Must not read project")), \
                 patch.object(cb,"_movie_run_identity",side_effect=AssertionError("Must not read MP4")), \
                 patch("creative_studio_lite.load_edit_project",side_effect=AssertionError("Must not open project")), \
                 patch.object(Path,"iterdir",side_effect=AssertionError("Must not scan directory")):
                entries,invalid,unavailable=cb.recent_movie_recoveries(self.history)
                self.assertEqual([x.path for x in entries],[latest_error,latest_run,older_run])
                self.assertEqual([(x.kind,x.stage) for x in entries],[("interrupted","before"),("run","saved"),("run","saved")])
                self.assertEqual((invalid,unavailable),(1,1))
                self.assertIn("Dừng trước dựng",cb.movie_recovery_candidate_label(entries[0]))
                self.assertEqual(cb.reopen_recent_movie_recovery(entries[0]).project,latest)
                self.assertEqual(cb.reopen_recent_movie_recovery(entries[1])["output"],latest.parent/"film.mp4")
            self.assertEqual(self.history.read_bytes(),before)
            self.assertFalse(latest.exists())
            self.assertNotIn(unrelated_run,[x.path for x in entries])
            self.assertNotIn(untracked_run,[x.path for x in entries])

    def test_recent_movie_recovery_rechecks_selected_evidence_and_never_promotes_it(self):
        from creative_studio_lite import write_recent_projects
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve();project=folder/"film.cstudio.json";project.write_bytes(b"saved project")
            output=folder/"film.mp4";digest=cb.movie_project_digest(project)
            run=cb.begin_movie_run(project,output,digest)
            error=cb.save_movie_recovery(cb.MovieInterrupted(RuntimeError("first error"),folder,project,None,"before"),digest)
            write_recent_projects(self.history,[project])
            (old_error,old_run),_,_=cb.recent_movie_recoveries(self.history)
            cb.record_movie_run_stage(run,"prepared")
            with self.assertRaisesRegex(ValueError,"thay đổi"):
                cb.reopen_recent_movie_recovery(old_run)
            content=json.loads(error.read_text(encoding="utf-8"));content["cause"]="other error"
            error.write_text(json.dumps(content),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"thay đổi"):
                cb.reopen_recent_movie_recovery(old_error)
            (new_error,new_run),_,_=cb.recent_movie_recoveries(self.history)
            self.assertEqual(cb.reopen_recent_movie_recovery(new_run)["stage"],"prepared")
            self.assertEqual(cb.reopen_recent_movie_recovery(new_error).cause,"other error")
            error.unlink()
            with self.assertRaisesRegex(ValueError,"không còn đọc được"):
                cb.reopen_recent_movie_recovery(new_error)
            self.assertFalse(output.exists())
            self.assertFalse((folder/"movie-reviewed.crecovery.json").exists())

    def test_recent_movie_recovery_handles_cancellation_corrupt_history_and_links(self):
        from creative_studio_lite import write_recent_projects
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve();project=folder/"film.cstudio.json";project.write_bytes(b"saved project")
            run=cb.begin_movie_run(project,folder/"film.mp4",cb.movie_project_digest(project))
            write_recent_projects(self.history,[project]);before=self.history.read_bytes()
            cancel=threading.Event();cancel.set()
            with patch("creative_studio_lite.load_recent_projects",side_effect=AssertionError("Cancelled scan read history")):
                with self.assertRaisesRegex(RuntimeError,"Đã dừng"):
                    cb.recent_movie_recoveries(self.history,cancel)
            cancel.clear();load=cb.load_movie_run
            def interrupt(path):
                cancel.set();return load(path)
            with patch.object(cb,"load_movie_run",side_effect=interrupt):
                with self.assertRaisesRegex(RuntimeError,"Đã dừng"):
                    cb.recent_movie_recoveries(self.history,cancel)
            self.assertEqual(self.history.read_bytes(),before)
            # If the filesystem supports links, replacing the journal with one
            # must never cause us to parse an unrelated file.
            moved=folder/"other.json";run.rename(moved)
            try:run.symlink_to(moved)
            except (OSError,NotImplementedError):
                moved.rename(run)
            else:
                with patch.object(cb,"load_movie_run",side_effect=AssertionError("Linked journal was loaded")):
                    entries,invalid,unavailable=cb.recent_movie_recoveries(self.history)
                self.assertEqual((entries,invalid,unavailable),((),1,0))
            self.history.write_bytes(b"{broken")
            original=self.history.read_bytes()
            with self.assertRaises(ValueError):cb.recent_movie_recoveries(self.history)
            self.assertEqual(self.history.read_bytes(),original)

    def test_recent_movie_recovery_ui_choice_is_explicit_and_stale_choice_is_blocked(self):
        from creative_studio_lite import write_recent_projects
        from quality_gui import open_recent_movie_recovery
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve();project=folder/"film.cstudio.json";project.write_bytes(b"saved project")
            run=cb.begin_movie_run(project,folder/"film.mp4",cb.movie_project_digest(project))
            write_recent_projects(self.history,[project])
            [entry],_,_=cb.recent_movie_recoveries(self.history)
            parent=Mock();palette={};opener=Mock()
            with patch("quality_gui.choose_recent_movie_recovery",return_value=None), \
                 patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("Cancelled chooser")), \
                 patch("quality_gui.open_movie_run_recovery",side_effect=AssertionError("No selection")):
                self.assertFalse(open_recent_movie_recovery(parent,palette,self.history,opener))
            with patch("quality_gui.choose_recent_movie_recovery",return_value=""), \
                 patch("tkinter.filedialog.askopenfilename",return_value=str(run)) as browse, \
                 patch("quality_gui.open_movie_run_recovery",return_value=False) as review:
                self.assertFalse(open_recent_movie_recovery(parent,palette,self.history,opener))
                browse.assert_called_once();review.assert_called_once_with(parent,palette,cb.load_movie_run(run),opener)
            with patch("quality_gui.choose_recent_movie_recovery",return_value=entry), \
                 patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("Selected list entry")), \
                 patch("quality_gui.open_movie_run_recovery",return_value=False) as review:
                self.assertFalse(open_recent_movie_recovery(parent,palette,self.history,opener))
                review.assert_called_once_with(parent,palette,cb.load_movie_run(run),opener)
            cb.record_movie_run_stage(run,"prepared")
            with patch("quality_gui.choose_recent_movie_recovery",return_value=entry), \
                 patch("quality_gui.open_movie_run_recovery",side_effect=AssertionError("Stale choice")), \
                 patch("tkinter.messagebox.showwarning") as warn:
                self.assertFalse(open_recent_movie_recovery(parent,palette,self.history,opener))
                warn.assert_called_once();self.assertIn("đã thay đổi",warn.call_args.args[1])
            opener.assert_not_called()

    def test_saved_movie_draft_is_in_recent_history_before_first_run_marker(self):
        from creative_studio_lite import load_recent_projects
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();source=base/"source";source.mkdir();outdir=base/"exports";outdir.mkdir()
            (source/"shot-001.mp4").write_bytes(b"fixture");output=outdir/"movie.mp4"
            def interrupted(project,out,digest):
                self.assertEqual(load_recent_projects(self.history),[project])
                raise KeyboardInterrupt("simulate interruption before marker")
            with patch.object(cb,"executable",return_value="ffmpeg"),patch.object(cb,"probe",return_value={"streams":[{"codec_type":"video"}]}), \
                 patch("creative_studio_lite.verify_h264_engine"),patch.object(cb,"begin_movie_run",side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    cb.assemble_existing_movie({"ratio":"9:16","shots":[{"shot":1}]},source,output,True,progress=lambda _:None)
            [project]=load_recent_projects(self.history)
            self.assertTrue(project.is_file());self.assertFalse((project.parent/cb.MOVIE_RUN_NAME).exists())
            self.assertFalse(output.exists())
            self.assertEqual(cb.recent_movie_recoveries(self.history),((),0,0))

    def test_recovery_project_guard_binds_both_journal_types_and_rejects_missing_digest(self):
        from creative_studio_lite import EditProject,save_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
            project=save_edit_project(base/"film.cstudio.json",EditProject((clip,)))
            digest=cb.movie_project_digest(project);output=base/"film.mp4"
            run=cb.begin_movie_run(project,output,digest)
            failure=cb.MovieInterrupted(RuntimeError("first error"),base,project,None,"before")
            with self.assertRaisesRegex(ValueError,"SHA-256"):cb.make_movie_recovery_project_guard(failure)
            failure.project_digest=digest
            session_guard=cb.make_movie_recovery_project_guard(failure)
            self.assertEqual(session_guard.verify(),project)
            journal=cb.save_movie_recovery(failure,digest);failure=cb.load_movie_recovery(journal)
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("Guard construction must not read project")):
                error_guard=cb.make_movie_recovery_project_guard(failure)
                run_guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
            self.assertEqual(error_guard.verify(),project);self.assertEqual(run_guard.verify(),project)
            content=json.loads(journal.read_text(encoding="utf-8"));content["cause"]="new error"
            journal.write_text(json.dumps(content),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"đã thay đổi"):error_guard.verify()
            cb.record_movie_run_stage(run,"prepared")
            with self.assertRaisesRegex(ValueError,"đã thay đổi"):run_guard.verify()
            # A fresh journal does not authorize changed saved-project bytes.
            fresh=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
            project.write_bytes(b"replacement project")
            with self.assertRaisesRegex(ValueError,"đã thay đổi"):fresh.verify()

    def test_recovery_guidance_prioritizes_deduplicates_and_preserves_findings(self):
        from quality_check import Report
        report=Report("Current",recovery_phase="source")
        report.add("warning","aspect","Aspect sample")
        for i in range(5):report.add("error","media",f"Scene {i+1}")
        report.add("error","unrecognized","Unknown fixture")
        report.add("info","silent_movie","Silent fixture")
        before=(list(report.issues),report.counts())
        guide=report.text("repair")
        self.assertLess(guide.index("Ưu tiên 1"),guide.index("Ưu tiên 2"))
        self.assertLess(guide.index("Ưu tiên 2"),guide.index("Ưu tiên 3"))
        self.assertIn("5 mục",guide)
        self.assertIn("Còn 2 mục",guide)
        self.assertNotIn("Scene 5",guide)
        self.assertIn("Scene 5",report.text())
        self.assertIn("unrecognized",guide)
        self.assertIn("không suy đoán nguyên nhân",guide)
        self.assertEqual((report.issues,report.counts()),before)
        self.assertNotIn("HƯỚNG XỬ LÝ",report.text("error"))

    def test_recovery_guidance_timing_only_when_supported_by_current_report(self):
        from quality_check import Report
        for phase,other,ms,expected in (("source",False,200,True),("source",False,0,True),
                ("source",True,200,False),("source",False,999,False),("output",False,200,False)):
            with self.subTest(phase=phase,other=other,ms=ms):
                report=Report("Current",suggested_transition_ms=ms,recovery_phase=phase)
                report.add("error","srt_end","Current timing")
                if other:report.add("error","ffmpeg","Missing encoder")
                self.assertEqual("Gợi ý thời lượng đã tính" in report.text("repair"),expected)
        report=Report("No timing evidence",suggested_transition_ms=200,recovery_phase="source")
        self.assertNotIn("Gợi ý thời lượng đã tính",report.text("repair"))

    def test_recovery_guidance_differs_by_phase_and_never_promotes_warnings(self):
        from quality_check import Report
        source=Report("Source",recovery_phase="source")
        source.add("error","media","Unreadable")
        output=Report("Output",recovery_phase="output")
        output.add("error","media","Unreadable")
        output.add("warning","dark_sample","at 0.00–1.00s")
        output.add("info","no_audio","No audio")
        self.assertIn("luồng hình hoặc tiếng",source.text("repair"))
        self.assertIn("trình phát",output.text("repair"))
        self.assertIn("chuyển cảnh có chủ ý",output.text("repair"))
        self.assertIn("không biết cấu hình xuất cũ",output.text("repair"))
        self.assertNotIn("Ưu tiên 1",Report("No errors",issues=[("warning","dark_sample","dark")],recovery_phase="output").text("repair"))
        self.assertEqual(output.counts(),{"error":1,"warning":1,"info":1})

    def test_recovery_guidance_rejects_stale_or_unrelated_reports(self):
        from quality_check import Report
        for code in ("changed","changed_during"):
            report=Report("Stale",recovery_phase="output")
            report.add("error","media","Old evidence")
            report.add("warning",code,"Changed")
            guide=report.text("repair")
            self.assertIn("Không dùng gợi ý cũ",guide)
            self.assertNotIn("Old evidence",guide)
        ordinary=Report("Not recovery")
        with self.assertRaises(ValueError):ordinary.text("repair")
        self.assertNotIn("HƯỚNG XỬ LÝ",ordinary.text())
        clean=Report("Current",recovery_phase="source")
        self.assertIn("Không có lỗi/cảnh báo",clean.text("repair"))
        self.assertIn("không xác nhận nội dung",clean.text("repair"))

    def _recovery_repair_fixture(self,base):
        from creative_studio_lite import EditProject,save_edit_project
        from quality_check import Report
        a,b=(base/"shot-001.mp4",base/"shot-002.mp4")
        a.write_bytes(b"fixture-a");b.write_bytes(b"fixture-b")
        path=save_edit_project(base/"film.cstudio.json",EditProject((a,b),transition_ms=500))
        run=cb.begin_movie_run(path,base/"film.mp4",cb.movie_project_digest(path))
        guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
        report=Report("Timing",suggested_transition_ms=200)
        report.add("error","short_transition","Current timing")
        with patch("creative_studio_lite.audit_command_plan",return_value=report):
            result=cb.audit_movie_recovery_project(guard)
        self.assertIsInstance(result.recovery_transition,cb.MovieRecoveryTransition)
        return path,run,a,result.recovery_transition

    def test_recovery_comparison_groups_counts_and_keeps_original_evidence(self):
        from quality_check import Report,TimelineEntry,RecoveryTechnicalSnapshot,RecoveryRepairComparison
        a=Report("Original",timeline=(TimelineEntry(Path("a.mp4"),0,2,0,2),))
        a.add("error","short_transition","Original clip")
        a.add("error","short_transition","Second original clip")
        a.add("warning","aspect","Aspect A")
        a.add("info","recovery_scope","Not technical count")
        b=Report("New",timeline=(TimelineEntry(Path("a.mp4"),0,2.5,0,2.5),))
        b.add("warning","short_transition","Remaining warning")
        b.add("warning","near_peak","New warning")
        b.add("info","ffmpeg","Test passed")
        old=RecoveryTechnicalSnapshot.capture(a,1);new=RecoveryTechnicalSnapshot.capture(b,1)
        comparison=RecoveryRepairComparison(500,200,old,new,"saved")
        a.issues.clear();b.issues.clear()
        text=comparison.text()
        self.assertIn("Trước: 2 lỗi, 1 cảnh báo",text)
        self.assertIn("Sau: 0 lỗi, 2 cảnh báo",text)
        self.assertIn("short_transition: 2 lỗi, 0 cảnh báo → 0 lỗi, 1 cảnh báo",text)
        self.assertIn("Aspect A",text)
        self.assertIn("Mới ghi nhận trong lần sau",text)
        self.assertIn("Không còn ghi nhận trong lần sau",text)
        self.assertIn("Chênh thời lượng ước tính: +0.50s",text)
        self.assertIn("Chưa ghi nhận chạy thử → Đã chạy thử đạt",text)
        self.assertNotIn("Not technical count",text)
        self.assertEqual(old.counts(),(2,1))
        b.recovery_comparison=comparison
        self.assertIn(text,b.text())
        self.assertEqual(b.text("compare"),text)
        self.assertNotIn("SO SÁNH",b.text("warning"))

    def test_recovery_comparison_does_not_infer_missing_timing_or_encoder(self):
        from quality_check import Report,TimelineEntry,RecoveryTechnicalSnapshot,RecoveryRepairComparison
        old=RecoveryTechnicalSnapshot.capture(Report("Partial",timeline=(TimelineEntry(Path("a.mp4"),0,1,0,1),)),2)
        failed=Report("Blocked");failed.add("error","ffmpeg","Encoder error")
        new=RecoveryTechnicalSnapshot.capture(failed,2)
        comparison=RecoveryRepairComparison(500,200,old,new,"blocked")
        text=comparison.text()
        self.assertIn("Chưa đủ dữ liệu → Chưa đủ dữ liệu",text)
        self.assertIn("Chưa ghi nhận chạy thử → Không đạt",text)
        self.assertNotIn("Chênh thời lượng",text)
        self.assertIn("chưa lưu bản sửa",text)
        with self.assertRaises(ValueError):Report("No comparison").text("compare")

    def test_recovery_comparison_suppresses_stale_metrics(self):
        from quality_check import Report,RecoveryTechnicalSnapshot,RecoveryRepairComparison
        before=Report("Before");before.add("error","short_transition","Stale evidence")
        a=RecoveryTechnicalSnapshot.capture(before,2)
        b=RecoveryTechnicalSnapshot.capture(Report("After"),2)
        comparison=RecoveryRepairComparison(500,200,a,b,"unverified")
        self.assertIn("Không dùng số liệu so sánh cũ",comparison.text())
        self.assertNotIn("Stale evidence",comparison.text())
        self.assertNotIn("Trước: 1 lỗi",comparison.text())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_recovery_transition_copy_real_preflight_and_original_preserved(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();a,b=(base/"shot-001.mp4",base/"shot-002.mp4")
            for path,length in ((a,.8),(b,2)):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color=black:s=72x128:r=30:d={length}","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            srt=base/"film.srt";srt.write_text("1\n00:00:02,350 --> 00:00:02,550\nKiểm thử\n",encoding="utf-8")
            path=save_edit_project(base/"film.cstudio.json",EditProject((a,b),transition_ms=500,subtitles=srt))
            run=cb.begin_movie_run(path,base/"film.mp4",cb.movie_project_digest(path))
            guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
            before={p:p.read_bytes() for p in base.iterdir()}
            original=load_edit_project(path)
            report=cb.audit_movie_recovery_project(guard)
            proposal=report.recovery_transition
            self.assertEqual((proposal.before_ms,proposal.after_ms),(500,200))
            self.assertEqual({p:p.read_bytes() for p in base.iterdir()},before)
            dest=proposal.new_path()
            with patch("creative_studio_lite.assemble",side_effect=AssertionError("No render")),patch.object(cb,"generate_batch",side_effect=AssertionError("No AI")):
                new=cb.save_movie_recovery_transition_copy(proposal,dest,True)
            self.assertEqual(new.counts()["error"],0)
            self.assertEqual(new.recovery_copy_path,dest)
            self.assertIn("Đã đọc lại bản sửa",new.text())
            self.assertIn("Đã lưu bản dự án mới",new.text())
            self.assertIn(str(dest),new.text("repair"))
            compare=new.text("compare")
            self.assertIn("short_transition",compare)
            self.assertIn("Sau: 0 lỗi",compare)
            self.assertIn("Chưa đủ dữ liệu → 2.60s",compare)
            self.assertIn("Đã chạy thử đạt",compare)
            self.assertEqual(new.recovery_comparison.state,"saved")
            self.assertIn(str(dest),compare)
            self.assertEqual(load_edit_project(dest),replace(original,transition_ms=200))
            receipt=cb.load_movie_repair_receipt(new.recovery_receipt_path)
            self.assertEqual(receipt.repaired,dest)
            self.assertEqual(receipt.comparison,new.recovery_comparison)
            self.assertIn(str(receipt.path),new.text("compare"))
            with patch("creative_studio_lite.audit_command_plan",side_effect=AssertionError("Historical check must not rerun FFmpeg")):
                review=cb.review_movie_repair_receipt(receipt)
            self.assertEqual(review.counts()["error"],0)
            self.assertIn("KẾT QUẢ LỊCH SỬ",review.text("compare"))
            self.assertIn("Chưa chạy lại FFprobe",review.text("compare"))
            self.assertEqual(set(base.iterdir()),set(before)|{dest,receipt.path})
            self.assertEqual({p:p.read_bytes() for p in before},before)

    def _repair_receipt_fixture(self,base):
        from quality_check import Report
        path,run,a,proposal=self._recovery_repair_fixture(base)
        dest=proposal.new_path()
        checked=Report("Second");checked.add("info","ffmpeg","H.264 fixture passed")
        with patch("creative_studio_lite.audit_command_plan",return_value=checked):
            result=cb.save_movie_recovery_transition_copy(proposal,dest,True)
        self.assertIsNotNone(result.recovery_receipt_path)
        return path,a,dest,cb.load_movie_repair_receipt(result.recovery_receipt_path)

    def test_repair_receipt_strict_read_only_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();original,source,dest,receipt=self._repair_receipt_fixture(base)
            raw=receipt.path.read_bytes();data=json.loads(raw)
            self.assertNotIn(str(source),str(data["payload"]["sourceManifestSha256"]))
            with patch("creative_studio_lite.load_edit_project",side_effect=AssertionError("No project read on load")),patch("creative_studio_lite.command_input_manifest",side_effect=AssertionError("No media read on load")):
                self.assertEqual(cb.load_movie_repair_receipt(receipt.path),receipt)
            for change in ("checksum","schema","path","duration","after_error","duplicate","oversize"):
                with self.subTest(change=change):
                    value=json.loads(raw)
                    if change=="checksum":value["payload"]["before"]["findings"][0][2]="Changed"
                    elif change=="schema":value["payload"]["schemaVersion"]=True
                    elif change=="path":value["payload"]["repairName"]="../film.cstudio.json"
                    elif change=="duration":value["payload"]["after"]["duration"]=-1
                    elif change=="after_error":value["payload"]["after"]["findings"]=[["error","ffmpeg","Failed"]]
                    if change not in ("checksum","duplicate","oversize"):value["payloadSha256"]=cb._repair_json_digest(value["payload"])
                    encoded=json.dumps(value).encode()
                    if change=="duplicate":encoded=b'{"payload":{},"payload":{},"payloadSha256":"x"}'
                    elif change=="oversize":encoded=b"x"*(cb.MOVIE_RECOVERY_LIMIT+1)
                    receipt.path.write_bytes(encoded)
                    with self.assertRaises((ValueError,TypeError)):cb.load_movie_repair_receipt(receipt.path)
            receipt.path.write_bytes(raw)

    def test_repair_receipt_stale_sources_or_projects_hide_old_metrics(self):
        for changed in ("original","copy","source","missing","receipt"):
            with self.subTest(changed=changed),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();original,source,dest,receipt=self._repair_receipt_fixture(base)
                if changed=="receipt":
                    value=json.loads(receipt.path.read_bytes());value["payload"]["before"]["findings"][0][2]="Changed"
                    value["payloadSha256"]=cb._repair_json_digest(value["payload"])
                    receipt.path.write_text(json.dumps(value),encoding="utf-8")
                    with self.assertRaisesRegex(ValueError,"đã đổi"):cb.review_movie_repair_receipt(receipt)
                else:
                    if changed=="original":original.write_bytes(b"Changed")
                    elif changed=="copy":dest.write_bytes(b"Changed")
                    elif changed=="source":source.write_bytes(b"Changed")
                    else:source.unlink()
                    result=cb.review_movie_repair_receipt(receipt)
                    self.assertEqual(result.recovery_comparison.state,"unverified")
                    self.assertNotIn("Current timing",result.text("compare"))
                    self.assertIn("Không còn xác minh",result.text("compare"))
                    self.assertTrue(receipt.path.exists())

    def test_repair_receipt_no_overwrite_cancel_and_changed_during_review(self):
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();original,run,source,proposal=self._recovery_repair_fixture(base)
            dest=proposal.new_path()
            checked=Report("Second");checked.add("info","ffmpeg","H.264 fixture passed")
            with patch("creative_studio_lite.audit_command_plan",return_value=checked):
                result=cb.save_movie_recovery_transition_copy(proposal,dest,True)
            receipt=cb.load_movie_repair_receipt(result.recovery_receipt_path)
            before=receipt.path.read_bytes()
            with self.assertRaises(ValueError):cb.save_movie_repair_receipt(proposal,dest,result.recovery_comparison,False)
            with self.assertRaises(FileExistsError):cb.save_movie_repair_receipt(proposal,dest,result.recovery_comparison,True)
            self.assertEqual(receipt.path.read_bytes(),before)
            cancel=threading.Event();cancel.set()
            with patch.object(cb,"_verify_movie_repair_files",side_effect=AssertionError("Cancelled must not read sources")):
                with self.assertRaises(RuntimeError):cb.review_movie_repair_receipt(receipt,cancel)
            original_verify=cb._verify_movie_repair_files
            def change_after_check(value):
                original_verify(value)
                payload=json.loads(before);payload["payload"]["before"]["findings"][0][2]="Changed during review"
                payload["payloadSha256"]=cb._repair_json_digest(payload["payload"])
                receipt.path.write_text(json.dumps(payload),encoding="utf-8")
            with patch.object(cb,"_verify_movie_repair_files",side_effect=change_after_check):
                with self.assertRaisesRegex(ValueError,"đã thay đổi trong lúc"):cb.review_movie_repair_receipt(receipt)

    def test_repair_receipt_failed_write_keeps_saved_copy_and_no_false_evidence(self):
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();original,run,source,proposal=self._recovery_repair_fixture(base)
            dest=proposal.new_path()
            checked=Report("Second");checked.add("info","ffmpeg","H.264 fixture passed")
            with patch("creative_studio_lite.audit_command_plan",return_value=checked),patch.object(cb,"save_movie_repair_receipt",side_effect=OSError("disk full")):
                result=cb.save_movie_recovery_transition_copy(proposal,dest,True)
            self.assertTrue(dest.exists());self.assertIsNone(result.recovery_receipt_path)
            self.assertIn("chưa ghi được hồ sơ",result.text("compare"))
            self.assertFalse(any(base.glob("*.crepair.json")))

    def test_repair_receipt_ui_manual_selection_requires_consent_without_opening_project(self):
        from quality_gui import open_recent_movie_recovery
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();original,source,dest,receipt=self._repair_receipt_fixture(base)
            opener=Mock(side_effect=AssertionError("No project open"))
            with patch("quality_gui.choose_recent_movie_recovery",return_value=""),patch("tkinter.filedialog.askopenfilename",return_value=str(receipt.path)),patch("tkinter.messagebox.askyesno",return_value=False),patch("quality_gui.open_quality",side_effect=AssertionError("No consent")):
                self.assertFalse(open_recent_movie_recovery(Mock(),{},base/"history.json",opener))
            with patch("quality_gui.choose_recent_movie_recovery",return_value=""),patch("tkinter.filedialog.askopenfilename",return_value=str(receipt.path)),patch("tkinter.messagebox.askyesno",return_value=True),patch("quality_gui.open_quality") as opened:
                self.assertFalse(open_recent_movie_recovery(Mock(),{},base/"history.json",opener))
                report=opened.call_args.args[2](threading.Event())
                self.assertTrue(report.recovery_historical)
                self.assertFalse(opened.call_args.kwargs["allow_lessons"])
                self.assertNotIn("on_repair_copy",opened.call_args.kwargs)
            opener.assert_not_called()

    def test_recovery_transition_proposal_not_exposed_without_valid_timing_evidence(self):
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();path,run,a,proposal=self._recovery_repair_fixture(base)
            for ms,issues in ((200,[("error","ffmpeg","blocked"),("error","short_transition","timing")]),
                    (200,[("info","ffmpeg","ok")]),(500,[("error","short_transition","timing")]),
                    (None,[("error","short_transition","timing")])):
                with self.subTest(ms=ms,issues=issues),patch("creative_studio_lite.audit_command_plan",return_value=Report("Current",issues=issues,suggested_transition_ms=ms)):
                    self.assertIsNone(cb.audit_movie_recovery_project(proposal.guard).recovery_transition)

    def test_recovery_transition_copy_refuses_unconfirmed_collision_and_wrong_path(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();path,run,a,proposal=self._recovery_repair_fixture(base)
            dest=proposal.new_path();dest.write_bytes(b"keep")
            with patch("creative_studio_lite.audit_command_plan",side_effect=AssertionError("Do not probe")):
                with self.assertRaises(ValueError):cb.save_movie_recovery_transition_copy(proposal,proposal.new_path(),False)
                with self.assertRaises(ValueError):cb.save_movie_recovery_transition_copy(proposal,path,True)
                with self.assertRaises(FileExistsError):cb.save_movie_recovery_transition_copy(proposal,dest,True)
                cancel=threading.Event();cancel.set()
                with self.assertRaises(RuntimeError):cb.save_movie_recovery_transition_copy(proposal,proposal.new_path(),True,cancel)
            self.assertEqual(dest.read_bytes(),b"keep")

    def test_recovery_transition_copy_rejects_stale_or_failed_second_preflight(self):
        from quality_check import Report
        for change in ("before","project","source","journal","cancel","failed","publish"):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();path,run,a,proposal=self._recovery_repair_fixture(base)
                dest=proposal.new_path();cancel=threading.Event()
                if change=="before":a.write_bytes(b"already changed")
                def review(*args,**kwargs):
                    if change=="project":path.write_bytes(b"changed")
                    elif change=="source":a.write_bytes(b"changed")
                    elif change=="journal":cb.record_movie_run_stage(run,"prepared")
                    elif change=="cancel":cancel.set()
                    result=Report("Second check")
                    if change=="failed":result.add("error","ffmpeg","Still blocked")
                    return result
                from creative_studio_lite import save_edit_project
                def before_save(*args,**kwargs):
                    a.write_bytes(b"changed at publication")
                    return save_edit_project(*args,**kwargs)
                with patch("creative_studio_lite.audit_command_plan",side_effect=review),patch("creative_studio_lite.save_edit_project",side_effect=before_save if change=="publish" else save_edit_project):
                    if change=="failed":
                        result=cb.save_movie_recovery_transition_copy(proposal,dest,True,cancel)
                        self.assertIsNone(result.recovery_copy_path)
                        self.assertIn("chưa lưu tệp nào",result.text())
                        self.assertEqual(result.recovery_comparison.state,"blocked")
                        self.assertIn("ffmpeg",result.text("compare"))
                    else:
                        with self.assertRaises((ValueError,RuntimeError)):
                            cb.save_movie_recovery_transition_copy(proposal,dest,True,cancel)
                self.assertFalse(dest.exists())

    def test_recovery_transition_copy_post_save_change_is_reported_not_deleted(self):
        from quality_check import Report
        from creative_studio_lite import save_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();path,run,a,proposal=self._recovery_repair_fixture(base)
            dest=proposal.new_path()
            def after_save(*args,**kwargs):
                saved=save_edit_project(*args,**kwargs)
                a.write_bytes(b"changed after save")
                return saved
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("Second check")),patch("creative_studio_lite.save_edit_project",side_effect=after_save):
                result=cb.save_movie_recovery_transition_copy(proposal,dest,True)
            self.assertTrue(dest.exists());self.assertEqual(result.recovery_copy_path,dest)
            self.assertTrue(any(code=="repair_copy_unverified" for _,code,_ in result.issues))
            self.assertIn("Không dùng gợi ý cũ",result.text("repair"))
            self.assertEqual(result.recovery_comparison.state,"unverified")
            self.assertNotIn("Current timing",result.text("compare"))
            self.assertIn(str(dest),result.text("compare"))

    def test_recovery_transition_copy_ui_requires_separate_confirm(self):
        from quality_gui import confirm_movie_recovery_transition_copy
        from quality_check import Report
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();path,run,a,proposal=self._recovery_repair_fixture(base)
            with patch("tkinter.messagebox.askyesno",return_value=False),patch("quality_gui.open_quality",side_effect=AssertionError("No consent")):
                self.assertFalse(confirm_movie_recovery_transition_copy(Mock(),{},proposal))
            with patch("tkinter.messagebox.askyesno",return_value=True) as yes,patch("quality_gui.open_quality") as opened,patch.object(cb,"save_movie_recovery_transition_copy",return_value=Report("Done")) as save:
                self.assertTrue(confirm_movie_recovery_transition_copy(Mock(),{},proposal))
                save.assert_not_called();cancel=threading.Event()
                opened.call_args.args[2](cancel)
                args=save.call_args.args
                self.assertEqual(args[0],proposal);self.assertEqual(args[2:],(True,cancel))
                self.assertIn(str(args[1]),yes.call_args.args[1])
                self.assertFalse(args[1].exists())
                self.assertFalse(opened.call_args.kwargs["allow_lessons"])
                self.assertNotIn("on_repair_copy",opened.call_args.kwargs)

    def test_recovery_source_review_is_independent_for_errors_and_valid_drafts(self):
        from creative_studio_lite import EditProject,save_edit_project
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
            project=save_edit_project(base/"film.cstudio.json",EditProject((clip,)))
            digest=cb.movie_project_digest(project)
            failure=cb.MovieInterrupted(RuntimeError("old failure"),base,project,None,"before")
            journal=cb.save_movie_recovery(failure,digest)
            guard=cb.make_movie_recovery_project_guard(cb.load_movie_recovery(journal))
            originals={x.name:x.read_bytes() for x in base.iterdir()}
            for level in ("error","warning","info"):
                with self.subTest(level=level):
                    report=Report("Current check");report.add(level,"example","Current finding")
                    with patch("creative_studio_lite.audit_command_plan",return_value=report) as check, \
                         patch("creative_studio_lite.assemble",side_effect=AssertionError("No render")), \
                         patch.object(cb,"generate_batch",side_effect=AssertionError("No AI")):
                        result=cb.audit_movie_recovery_project(guard)
                    check.assert_called_once()
                    self.assertTrue(any(code=="recovery_scope" for _,code,_ in result.issues))
                    self.assertTrue(any(code=="recovery_next" for _,code,_ in result.issues))
                    self.assertEqual({x.name:x.read_bytes() for x in base.iterdir()},originals)
                    self.assertNotIn("old failure",result.text())
                    self.assertEqual(result.recovery_phase,"source")
                    self.assertIn("Giữ nguyên dự án",result.text("repair"))

    def test_recovery_source_review_discards_stale_journal_project_or_source(self):
        from creative_studio_lite import EditProject,save_edit_project,ProjectVerificationError
        from quality_check import Report
        for change in ("before","project","source","journal","cancel"):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
                base=Path(d).resolve();clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
                project=save_edit_project(base/"film.cstudio.json",EditProject((clip,)))
                run=cb.begin_movie_run(project,base/"film.mp4",cb.movie_project_digest(project))
                guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
                cancel=threading.Event()
                if change=="before":cb.record_movie_run_stage(run,"prepared")
                def review(*args,**kwargs):
                    if change=="project":project.write_bytes(b"new draft")
                    elif change=="source":clip.write_bytes(b"replaced")
                    elif change=="journal":cb.record_movie_run_stage(run,"prepared")
                    elif change=="cancel":cancel.set()
                    result=Report("Stale check");result.add("error","test","Discard even failed checks");return result
                with patch("creative_studio_lite.audit_command_plan",side_effect=review) as check:
                    with self.assertRaises((ValueError,RuntimeError,ProjectVerificationError)):
                        cb.audit_movie_recovery_project(guard,cancel)
                    self.assertEqual(check.call_count,0 if change=="before" else 1)
                self.assertFalse((base/"movie.mp4").exists());self.assertFalse((base/"movie-reviewed.crecovery.json").exists())

    def test_recovery_source_review_missing_input_and_cancel_do_not_search_or_decode(self):
        from creative_studio_lite import EditProject,save_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
            project=save_edit_project(base/"film.cstudio.json",EditProject((clip,)))
            run=cb.begin_movie_run(project,base/"film.mp4",cb.movie_project_digest(project))
            guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
            clip.unlink()
            with patch("creative_studio_lite.audit_command_plan",side_effect=AssertionError("Missing input must not probe")):
                result=cb.audit_movie_recovery_project(guard)
            self.assertTrue(any(level=="error" and code=="recovery_missing_media" for level,code,_ in result.issues))
            self.assertIn("chọn thư mục",result.text())
            self.assertIn("đối chiếu từng tệp thay thế",result.text("repair"))
            cancel=threading.Event();cancel.set()
            with patch.object(cb,"movie_project_digest",side_effect=AssertionError("Cancelled must not read")):
                with self.assertRaisesRegex(RuntimeError,"Đã dừng"):cb.audit_movie_recovery_project(guard,cancel)

    def test_recovery_source_review_ui_requires_confirmation_and_has_no_write_callbacks(self):
        from quality_gui import open_movie_recovery_source_check
        from quality_check import Report
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();project=base/"film.cstudio.json";project.write_bytes(b"saved project")
            run=cb.begin_movie_run(project,base/"film.mp4",cb.movie_project_digest(project))
            guard=cb.make_movie_recovery_project_guard(cb.load_movie_run(run))
            parent=Mock();palette={}
            with patch("tkinter.messagebox.askyesno",return_value=False),patch("quality_gui.open_quality",side_effect=AssertionError("Unconfirmed review")):
                self.assertFalse(open_movie_recovery_source_check(parent,palette,guard))
            result=Report("Independent")
            with patch("tkinter.messagebox.askyesno",return_value=True),patch("quality_gui.open_quality") as opened,patch.object(cb,"audit_movie_recovery_project",return_value=result) as review:
                self.assertTrue(open_movie_recovery_source_check(parent,palette,guard))
                review.assert_not_called();opened.assert_called_once()
                self.assertIs(opened.call_args.kwargs["allow_lessons"],False)
                self.assertNotIn("on_report",opened.call_args.kwargs)
                self.assertNotIn("on_apply_transition",opened.call_args.kwargs)
                self.assertTrue(callable(opened.call_args.kwargs["on_repair_copy"]))
                cancel=threading.Event();self.assertIs(opened.call_args.args[2](cancel),result)
                review.assert_called_once_with(guard,cancel)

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
