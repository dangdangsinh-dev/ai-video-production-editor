import unittest
import copy
import json
from pathlib import Path
import tempfile
from unittest.mock import patch,MagicMock
from production_planner import load_skills,suggest_skill,list_models,create_plan,prompt_pack,local_request,validate_plan,load_saved_plan,find_scene_clips

LOCAL={"name":"qwen:7b","size":1000,"details":{"format":"gguf"}}
SHOT={"description":"Cảnh thật","prompt":"Original scene","motionPrompt":"Steady camera","characters":["Đinh","Ninh"],"environment":"Cafe"}
class PlannerTests(unittest.TestCase):
    def test_scoped_variable_traces_are_removed_only_with_owning_window(self):
        from planner_gui import scoped_variable_traces
        from types import SimpleNamespace
        from unittest.mock import Mock
        owner=Mock();var=Mock();var.trace_add.return_value="trace-1"
        callback=Mock()
        register=scoped_variable_traces(owner)
        register(var,callback)
        var.trace_add.assert_called_once_with("write",callback)
        cleanup=owner.bind.call_args.args[1]
        cleanup(SimpleNamespace(widget=object()))
        var.trace_remove.assert_not_called()
        cleanup(SimpleNamespace(widget=owner));cleanup(SimpleNamespace(widget=owner))
        var.trace_remove.assert_called_once_with("write","trace-1")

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
    def test_saved_plan_round_trip_offline(self):
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"cảnh.json"
            path.write_text(json.dumps(plan,ensure_ascii=False),encoding="utf-8-sig")
            with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                restored,skill=load_saved_plan(path,self.skills)
            self.assertEqual(restored,plan)
            self.assertEqual(skill,self.skill)
            self.assertEqual(prompt_pack(restored,skill),prompt_pack(plan,self.skill))
    def test_bad_saved_plan_rejected(self):
        original=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        variants=[]
        for key,value in (("schemaVersion",True),("schemaVersion",2),("ratio","4:3"),("skillId","unknown"),("shots",[]),("shots",[{}]*31)):
            variants.append({**original,key:value})
        wrong=copy.deepcopy(original);wrong["shots"][1]["shot"]=1;variants.append(wrong)
        wrong=copy.deepcopy(original);wrong["shots"][0]["shot"]=True;variants.append(wrong)
        wrong=copy.deepcopy(original);wrong["shots"][0]["unexpected"]="x";variants.append(wrong)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"plan.json"
            for variant in variants:
                path.write_text(json.dumps(variant),encoding="utf-8")
                with self.subTest(variant=variant),self.assertRaises(ValueError):load_saved_plan(path)
    def test_numbered_folder_order_and_double_extension(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            names=["shot-010.mp4","SHOT-003.MP4","shot-001.mp4.mp4","shot-002.webm"]+[f"shot-{i:03}.mov" for i in range(4,10)]
            for name in names:(folder/name).write_bytes(b"fixture")
            (folder/"unrelated.mp4").write_bytes(b"unrelated")
            (folder/"notes.txt").write_text("notes",encoding="utf-8")
            self.assertEqual([x.name for x in find_scene_clips(folder,10)],[names[2],names[3],names[1],*names[4:],names[0]])
            self.assertEqual((folder/"shot-001.mp4.mp4").read_bytes(),b"fixture")
    def test_numbered_folder_missing_duplicate_and_extra(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for name in ("shot-001.mp4","shot-1.mov","shot-004.mp4"):(folder/name).write_bytes(b"x")
            with self.assertRaisesRegex(ValueError,"Thiếu cảnh: 2, 3; Trùng cảnh: 1; Cảnh ngoài danh sách: 4"):
                find_scene_clips(folder,3)
            (folder/"shot-1.mov").unlink();(folder/"shot-004.mp4").unlink()
            (folder/"shot-002.mp4").write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"Tệp cảnh không hợp lệ"):find_scene_clips(folder,3)
    def test_fixed_endpoint_and_redirect_rejected(self):
        with patch("production_planner.http.client.HTTPConnection") as factory:
            conn=factory.return_value
            conn.getresponse.return_value=MagicMock(status=302)
            with self.assertRaises(RuntimeError):local_request("/api/tags")
            factory.assert_called_once_with("127.0.0.1",11434,timeout=8)
            conn.close.assert_called_once()
            self.assertRaises(ValueError,local_request,"https://other.invalid")

class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.skill=next(x for x in load_skills() if x["id"]=="romance")

    def test_openwebui_real_loopback_and_shared_validation(self):
        from ai_providers import OpenWebUIProvider
        from production_planner import create_plan_with_provider
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        import threading
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def respond(self,data,status=200):
                self.send_response(status);self.send_header("Content-Type","application/json")
                self.end_headers();self.wfile.write(json.dumps(data,ensure_ascii=False).encode("utf-8"))
            def do_GET(self):
                calls.append((self.path,self.headers.get("Authorization"),None))
                self.respond({"data":[{"id":"qwen:7b","owned_by":"ollama"},
                    {"id":"cloud","owned_by":"openai"},{"id":"not-installed","owned_by":"ollama"},
                    {"id":"alias","owned_by":"ollama","base_model_id":"qwen:7b"},
                    {"id":"workspace","owned_by":"ollama","info":{"meta":{"toolIds":["test"]}}}]})
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path,self.headers.get("Authorization"),payload))
                self.respond({"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"shots":[SHOT]},ensure_ascii=False)}}]})
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                provider=OpenWebUIProvider(server.server_port,"test-key",lambda:["qwen:7b","alias","workspace"])
                self.assertEqual(provider.models(),["qwen:7b"])
                calls.clear()
                with self.assertRaises(ValueError):
                    create_plan_with_provider("Đinh và Ninh",1,"9:16",self.skill,"qwen:7b",False,provider)
                self.assertEqual(calls,[])
                plan=create_plan_with_provider("Đinh và Ninh",1,"9:16",self.skill,"qwen:7b",True,provider)
                self.assertEqual(plan["shots"][0]["characters"],["Đinh","Ninh"])
                self.assertEqual([x[0] for x in calls],["/api/models","/api/chat/completions"])
                self.assertTrue(all(x[1]=="Bearer test-key" for x in calls))
                payload=calls[-1][2]
                self.assertIn("Đinh và Ninh",payload["messages"][1]["content"])
                self.assertFalse(payload["stream"])
                self.assertFalse(set(payload)&{"tools","tool_ids","files","chat_id"})
                calls.clear()
                with self.assertRaises(ValueError):
                    create_plan_with_provider("x",1,"9:16",self.skill,"cloud",True,provider)
                self.assertEqual(calls,[])
                with self.assertRaises(ValueError):
                    create_plan_with_provider("x",1,"9:16",self.skill,"not-installed",True,provider)
                self.assertEqual([x[0] for x in calls],["/api/models"])
            finally:
                server.shutdown();worker.join(timeout=3)

    def test_openwebui_rejects_redirect_token_injection_and_incomplete_results(self):
        from ai_providers import OpenWebUIProvider
        from production_planner import create_plan_with_provider
        for port,key in [(0,"key"),(True,"key"),(8080,"key\r\nOther: bad"),(8080,"")]:
            with self.assertRaises(ValueError):OpenWebUIProvider(port,key,lambda:[])
        provider=OpenWebUIProvider(8080,"test-key",lambda:["qwen:7b"])
        with patch("ai_providers.http.client.HTTPConnection") as factory:
            conn=factory.return_value
            conn.getresponse.return_value=MagicMock(status=302)
            with self.assertRaisesRegex(RuntimeError,"302"):provider.models()
            factory.assert_called_once_with("127.0.0.1",8080,timeout=8)
            conn.close.assert_called_once()
        for choice in [
            {"finish_reason":"length","message":{"content":"{}"}},
            {"finish_reason":"stop","message":{"content":"{}","tool_calls":[{}]}},
            {"finish_reason":"stop","message":{"content":"not JSON"}},
            {"finish_reason":"stop","message":{"content":'{"shots":[]}'}}]:
            with patch.object(provider,"_request",side_effect=[
                {"data":[{"id":"qwen:7b","owned_by":"ollama"}]},
                {"choices":[choice]}]) as req:
                with self.assertRaises(ValueError):
                    create_plan_with_provider("x",1,"9:16",self.skill,"qwen:7b",True,provider)
                self.assertEqual(req.call_count,2)

class CharacterMemoryTests(unittest.TestCase):
    def setUp(self):
        from character_memory import parse_editor
        self.memory=parse_editor("Đinh | Tóc đen ngắn | Quần âu | Điềm tĩnh\nNinh | Tóc nâu dài | Váy xanh | Vui vẻ",
                                 "Giữ cảnh chiều, tông điện ảnh.")
    def test_roundtrip_offline_and_no_overwrite(self):
        from character_memory import save_memory,load_memory,editor_lines,parse_editor
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"Nhân vật.json"
            with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                self.assertEqual(save_memory(path,self.memory),path)
                before=path.read_bytes()
                self.assertEqual(load_memory(path),self.memory)
                self.assertEqual(parse_editor(editor_lines(self.memory),self.memory["notes"]),self.memory)
                with self.assertRaises(FileExistsError):save_memory(path,{**self.memory,"notes":"Khác"})
                self.assertEqual(path.read_bytes(),before)
                self.assertEqual(list(Path(d).iterdir()),[path])

    def test_invalid_profiles_are_rejected(self):
        from character_memory import validate_memory,parse_editor,load_memory
        bad=[{**self.memory,"schemaVersion":2},{**self.memory,"notes":"a"*2001},
             {**self.memory,"characters":self.memory["characters"]+[{"name":"đinh","appearance":"Khác","wardrobe":"","personality":""}]},
             {**self.memory,"characters":[{"name":"Tên","appearance":"a|b","wardrobe":"","personality":""}]},
             {**self.memory,"characters":[{"name":"Tên","appearance":"","wardrobe":"","personality":""}]},
             {**self.memory,"characters":[{"name":"Tên","appearance":"a","wardrobe":"","personality":"","image":"private.png"}]}]
        for data in bad:
            with self.subTest(data=data),self.assertRaises(ValueError):validate_memory(data)
        with self.assertRaises(ValueError):parse_editor("Thiếu cột | a","")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.json";p.write_text("not JSON")
            with self.assertRaises(ValueError):load_memory(p)

    def test_memory_shared_by_providers_and_opt_in(self):
        from production_planner import create_plan_with_provider
        skill=next(x for x in load_skills() if x["id"]=="romance")
        provider=MagicMock()
        provider.models.return_value=["qwen:7b"]
        provider.complete.return_value=json.dumps({"shots":[SHOT]})
        with self.assertRaises(ValueError):
            create_plan_with_provider("Một cảnh",1,"9:16",skill,"qwen:7b",False,provider,memory=self.memory)
        provider.models.assert_not_called()
        invalid={**self.memory,"schemaVersion":99}
        with self.assertRaises(ValueError):
            create_plan_with_provider("Một cảnh",1,"9:16",skill,"qwen:7b",True,provider,memory=invalid)
        provider.models.assert_not_called()
        plan=create_plan_with_provider("Một cảnh",1,"9:16",skill,"qwen:7b",True,provider,memory=self.memory)
        prompt=provider.complete.call_args.args[1][1]["content"]
        self.assertIn("Tóc đen ngắn",prompt)
        self.assertIn("Váy xanh",prompt)
        self.assertIn("Giữ cảnh chiều",prompt)
        self.assertEqual(set(plan),{"schemaVersion","skillId","ratio","shots"})
        create_plan_with_provider("Một cảnh khác",1,"9:16",skill,"qwen:7b",True,provider)
        self.assertNotIn("Tóc đen ngắn",provider.complete.call_args.args[1][1]["content"])

    def test_continuity_only_explicit_cast_and_notes(self):
        from production_planner import apply_continuity
        from character_memory import CONTINUITY_BEGIN,empty_memory
        skill=next(x for x in load_skills() if x["id"]=="romance")
        plan=validate_plan({"shots":[{**SHOT,"characters":["đinh"]},{**SHOT,"characters":["Người khác"]}]},2,"9:16","romance")
        revised=apply_continuity(plan,self.memory)
        first,second=[row["prompt"] for row in revised["shots"]]
        self.assertIn("Tóc đen ngắn",first)
        self.assertNotIn("Váy xanh",first)
        self.assertNotIn("Tóc đen ngắn",second)
        self.assertIn("Giữ cảnh chiều",second)
        self.assertEqual(first.count(CONTINUITY_BEGIN),1)
        self.assertEqual(apply_continuity(revised,self.memory),revised)
        self.assertEqual(apply_continuity(revised,empty_memory()),plan)
        self.assertEqual(apply_continuity(revised,None),revised)
        self.assertNotIn("Váy xanh",prompt_pack(revised,skill))
        self.assertEqual(plan["shots"][0]["prompt"],SHOT["prompt"])

    def test_continuity_revision_preserves_flags_and_validates_whole_plan(self):
        from scene_progress import update_continuity,new_progress,validate_progress
        from character_memory import CONTINUITY_BEGIN,empty_memory
        plan=validate_plan({"shots":[{**SHOT,"characters":["Đinh"]},{**SHOT,"characters":[]},{**SHOT,"characters":["Ninh"]}]},3,"9:16","romance")
        memory={**self.memory,"notes":"","characters":self.memory["characters"][:1]}
        state={**new_progress(plan),"redo":[3]}
        revised,progress,changed=update_continuity(plan,state,memory)
        self.assertEqual(changed,[1]);self.assertEqual(progress["redo"],[1,3])
        self.assertEqual(validate_progress(progress,revised),progress)
        self.assertEqual(revised["shots"][1:],plan["shots"][1:])
        self.assertEqual(update_continuity(revised,progress,memory),(revised,progress,[]))
        corrected={**memory,"characters":[{**memory["characters"][0],"wardrobe":"Polo đen"}]}
        next_plan,new_state,changed=update_continuity(revised,progress,corrected)
        self.assertEqual(changed,[1]);self.assertIn("Polo đen",next_plan["shots"][0]["prompt"])
        self.assertNotIn("Quần âu",next_plan["shots"][0]["prompt"])
        self.assertEqual(new_state["redo"],[1,3])
        broken=copy.deepcopy(plan);broken["shots"][0]["prompt"]+="\n"+CONTINUITY_BEGIN
        with self.assertRaises(ValueError):update_continuity(broken,new_progress(broken),memory)
        long_plan=copy.deepcopy(plan);long_plan["shots"][0]["prompt"]="x"*11999
        with self.assertRaises(ValueError):update_continuity(long_plan,new_progress(long_plan),memory)
        self.assertEqual(state["redo"],[3]);self.assertEqual(plan["shots"][0]["prompt"],SHOT["prompt"])

    def test_manual_and_local_results_carry_memory_without_extra_schema(self):
        from production_assistant import prepare_brief,import_manual_reply
        from production_planner import create_plan_with_provider,validate_saved_plan
        skill=next(x for x in load_skills() if x["id"]=="romance")
        provider=MagicMock();provider.models.return_value=["qwen:7b"]
        provider.complete.return_value=json.dumps({"shots":[SHOT]})
        local=create_plan_with_provider("x",1,"9:16",skill,"qwen:7b",True,provider,memory=self.memory)
        brief=prepare_brief("x",1,"9:16",skill,"Clip có sẵn (Flow/Muse)",memory=self.memory)
        manual=import_manual_reply(json.dumps({"shots":[SHOT]}),brief)
        self.assertEqual(local,manual)
        self.assertIn("Váy xanh",manual["shots"][0]["prompt"])
        self.assertEqual(validate_saved_plan(manual)[0],manual)
        blank=prepare_brief("x",1,"9:16",skill,"Clip có sẵn (Flow/Muse)")
        self.assertEqual(import_manual_reply(json.dumps({"shots":[SHOT]}),blank)["shots"][0]["prompt"],SHOT["prompt"])

    def test_continuity_preflight_detects_stale_and_duplicate_prompts(self):
        from production_planner import apply_continuity
        from quality_check import audit_planning
        plan=validate_plan({"shots":[{**SHOT,"characters":["Đinh"]},{**SHOT,"characters":["Ninh","Khách"]}]},2,"9:16","romance")
        state=PlanningReadinessTests().draft(plan=plan,memory=self.memory)
        codes={code for _,code,_ in audit_planning(state).issues}
        self.assertIn("continuity_stale",codes);self.assertIn("continuity_unmatched",codes)
        state["plan"]=apply_continuity(plan,self.memory)
        codes={code for _,code,_ in audit_planning(state).issues}
        self.assertIn("continuity_current",codes);self.assertNotIn("continuity_stale",codes);self.assertIn("duplicate",codes)
        from character_memory import empty_memory
        self.assertIn("continuity_embedded",{c for _,c,_ in audit_planning({**state,"memory":empty_memory()}).issues})
        unmatched=validate_plan({"shots":[{**SHOT,"characters":[]},{**SHOT,"characters":["Khách"]}]},2,"9:16","romance")
        no_match={**state,"plan":unmatched,"memory":{**self.memory,"notes":""}}
        codes={c for _,c,_ in audit_planning(no_match).issues}
        self.assertIn("continuity_no_match",codes);self.assertNotIn("continuity_current",codes)

class ProductionAssistantTests(unittest.TestCase):
    def test_tool_routes_follow_selected_source_and_audio_mode(self):
        from production_assistant import production_tool_route,production_tool_route_text
        from planning_workspace import SOURCES
        from production_memory import MODES
        for skill in load_skills():
            for source in SOURCES:
                for mode in MODES:
                    with self.subTest(skill=skill["id"],source=source,mode=mode):
                        result=production_tool_route(skill["id"],source,mode,False)
                        video=[x["id"] for x in result[1]["choices"]]
                        self.assertEqual(video[0],"comfyui" if source==SOURCES[1] else "existing-clips")
                        audio=[x["id"] for x in result[3]["choices"]]
                        self.assertEqual(audio[0],{"silent":"silent","original":"original","replacement":"voice-ai","scene-dialogue":"piper"}[mode])
                        tools=[x["id"] for stage in result for x in stage["choices"]]
                        self.assertEqual("whisper" in tools,mode=="replacement")
                        self.assertIn("Chưa kiểm tra FFmpeg/FFprobe",production_tool_route_text(result))

    def test_tool_routes_distinguish_configured_found_and_unchecked(self):
        from production_assistant import production_tool_route,production_tool_route_text
        source="ComfyUI cục bộ";inspection={"ffmpeg":True,"piper":False,"whisper":True,"voice_profiles":0}
        original=copy.deepcopy(inspection)
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")),patch("production_assistant.inspect_tool_installation",side_effect=AssertionError("no implicit inspection")):
            route=production_tool_route("romance",source,"scene-dialogue",True,provider="Open WebUI cục bộ",
                model_selected=True,local_confirmed=True,plan_open=True,inspection=inspection)
        self.assertEqual(route[0]["choices"][0]["id"],"open-webui")
        self.assertEqual(route[0]["choices"][0]["status"],"configured")
        self.assertEqual(route[1]["choices"][0]["status"],"unchecked")
        self.assertEqual([x["id"] for x in route[3]["choices"]],["import-audio","piper","voice-ai","music"])
        self.assertEqual(route[3]["choices"][1]["status"],"missing")
        self.assertEqual(route[-1]["choices"][0]["status"],"found")
        self.assertIn("chưa chứng minh chạy được",production_tool_route_text(route))
        self.assertEqual(inspection,original)
        unchecked=production_tool_route("music-video",source,"replacement",False,provider="Ollama trực tiếp",model_selected=True)
        self.assertEqual(unchecked[0]["choices"][0]["id"],"manual-plan")
        self.assertIn("Chưa xác nhận khả năng khớp lời hát",production_tool_route_text(unchecked))
        with self.assertRaises(ValueError):production_tool_route("romance",source,"replacement",False,provider="Cloud")
        with self.assertRaises(ValueError):production_tool_route("romance",source,"replacement",False,inspection={})

    def test_tool_inspection_checks_metadata_only_without_executing_or_connecting(self):
        from production_assistant import inspect_tool_installation
        with patch("creative_studio_lite.resolve_tool",side_effect=lambda name:None if name=="ffprobe" else "path"), \
             patch("creative_studio_lite.piper_command",return_value=["python","-m","piper"]), \
             patch("creative_studio_lite.asr_worker_command",side_effect=RuntimeError("missing")), \
             patch("creative_studio_lite.voice_library_path",return_value=Path("metadata.json")), \
             patch("creative_studio_lite.load_voice_library",return_value={"private name":object()}), \
             patch("subprocess.Popen",side_effect=AssertionError("no subprocess")), \
             patch("http.client.HTTPConnection",side_effect=AssertionError("no network")):
            result=inspect_tool_installation()
        self.assertEqual(result,{"ffmpeg":False,"piper":True,"whisper":False,"voice_profiles":1})
        self.assertNotIn("private",repr(result))

    def test_planning_command_selects_all_skills_and_preserves_idea_as_data(self):
        from production_assistant import planning_command_text,resolve_planning_command,prepare_brief
        skills=load_skills()
        idea="Đinh và Ninh; cảnh 1: ngoài trời\nSkill: không phải lệnh; Nguồn: khác"
        for skill in skills:
            for requested in (skill["id"],skill["title"]):
                with self.subTest(skill=requested),patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                    command=planning_command_text(idea,requested,8,"9:16","Clip có sẵn (Flow/Muse)")
                    value=resolve_planning_command(command,skills)
                    self.assertEqual((value["skill"],value["count"],value["ratio"],value["idea"]),(skill["id"],8,"9:16",idea))
                    self.assertEqual(value["source"],"Clip có sẵn (Flow/Muse)")
                    self.assertIn(skill["planning"],prepare_brief(value["idea"],value["count"],value["ratio"],skill,value["source"]).prompt)

    def test_planning_command_auto_skill_explains_match_or_ambiguity(self):
        from production_assistant import planning_command_text,resolve_planning_command
        skills=load_skills()
        for idea,expected,reason in (
            ("Chuyện tình Đinh và Ninh","romance","Từ khóa"),
            ("TikTok MV","general","Nhiều Skill"),
            ("Hình trừu tượng","general","Chưa có từ khóa"),
        ):
            value=resolve_planning_command(planning_command_text(idea,"Tự gợi ý",2,"16:9","ComfyUI cục bộ"),skills)
            self.assertEqual(value["skill"],expected)
            self.assertIn(reason,value["reason"])
            self.assertEqual(value["source"],"ComfyUI cục bộ")

    def test_planning_command_style_opt_in_is_explicit_and_backward_compatible(self):
        from production_assistant import planning_command_text,resolve_planning_command
        skills=load_skills()
        command=planning_command_text("Chuyện tình","Tự gợi ý",8,"9:16","Clip có sẵn (Flow/Muse)")
        self.assertEqual(resolve_planning_command(command,skills)["style_mode"],"keep")
        self.assertEqual(resolve_planning_command(command.replace("; Phong cách: Giữ hiện tại",""),skills)["style_mode"],"keep")
        self.assertEqual(resolve_planning_command(command.replace("Giữ hiện tại","Học từ video"),skills)["style_mode"],"learn")
        for value in ("Tự tạo video","Học từ video; Phong cách: Giữ hiện tại"):
            with self.assertRaises(ValueError):
                resolve_planning_command(command.replace("Giữ hiện tại",value),skills)
        self.assertEqual(resolve_planning_command(command+"\nPhong cách: Học từ video",skills)["style_mode"],"keep")

    def test_planning_command_bad_headers_fail_closed(self):
        from production_assistant import planning_command_text,resolve_planning_command
        skills=load_skills()
        base=planning_command_text("Chuyện tình","Tự gợi ý",8,"9:16","Clip có sẵn (Flow/Muse)")
        for bad in ("",None,base.replace("8;","0;"),base.replace("8;","31;"),base.replace("9:16","4:3"),
                    base.replace("Tự gợi ý","Không tồn tại"),base.replace("Clip có sẵn (Flow/Muse)","Tự tải mô hình"),
                    base.replace("Skill:","Skill: general; Skill:"),base.replace("Số cảnh: 8; ",""),
                    base.replace("Ý tưởng:","Lệnh:"),base.replace("Chuyện tình",""),base+"\x00",
                    base.replace("Nguồn:","Chạy: tải mô hình; Nguồn:"),base.replace("Skill:","S"*501+"kill:")):
            with self.subTest(bad=str(bad)[:70]),self.assertRaises(ValueError):
                resolve_planning_command(bad,skills)

    def test_production_command_short_actions_and_explicit_header(self):
        from production_assistant import resolve_production_command,planning_command_text
        from planning_workspace import SOURCES
        skills=load_skills()
        for text,action in (("Tiếp tục phim","continue"),("tiep tuc","continue"),("Hoàn thiện phim","finish"),("Hoàn thiện phim đã lưu","finish"),("Lập cảnh","plan"),
                            ("Kiểm tra phim","review"),("Dựng clip đã có","reuse"),("Tạo cảnh thiếu/làm lại","pending"),
                            ("Duyệt cảnh còn lại","approval-review"),("Xem cảnh chưa duyệt","approval-review"),
                            ("Phục hồi lần dựng","recover"),("Mở nhật ký hậu kỳ","run-recovery"),
                            ("Mở nhật ký hậu kỳ gần đây","run-recovery"),("Tiếp tục hậu kỳ đã lưu","draft-resume"),("Mở nháp hậu kỳ","draft-resume"),("Xuất nháp hậu kỳ đã lưu","draft-export"),
                            ("Mở nhật ký phục hồi dựng phim","run-recovery"),("Mở Trợ lý sản xuất","assistant")):
            with self.subTest(text=text):
                self.assertEqual(resolve_production_command(text,skills),{"action":action,"settings":None})
        import unicodedata
        self.assertEqual(resolve_production_command(unicodedata.normalize("NFD","Tiếp tục phim"),skills)["action"],"continue")
        # The script may include command-like lines; only the header controls the step.
        idea="Đinh nói: tạo lại cảnh thiếu.\nBước: Phục hồi lần dựng"
        text=planning_command_text(idea,"Tự gợi ý",4,"9:16",SOURCES[1],action="plan")
        result=resolve_production_command(text,skills)
        self.assertEqual(result["action"],"plan")
        self.assertEqual(result["settings"]["idea"],idea)
        legacy=text.replace("; Bước: Lập cảnh","")
        self.assertEqual(resolve_production_command(legacy,skills)["action"],"load")
        for bad in ("Lập cảnh; gọi API", "Tiếp tục &&", "Tạo tất cả clip trả phí", "Phục hồi lần dựng\x00",
                    text.replace("Bước: Lập cảnh","Bước: chạy shell"),text.replace("Bước: Lập cảnh","Bước: Lập cảnh; Bước: Dựng clip đã có"),
                    text.replace("Bước: Lập cảnh","Bước: Phục hồi lần dựng"),
                    text.replace("Bước: Lập cảnh","Bước: Mở nhật ký hậu kỳ"),text.replace("Bước: Lập cảnh","Bước: Tiếp tục hậu kỳ đã lưu"),text.replace("Bước: Lập cảnh","Bước: Xuất nháp hậu kỳ đã lưu"),text.replace("Bước: Lập cảnh","Bước: Hoàn thiện phim")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):resolve_production_command(bad,skills)

    def test_natural_planning_uses_explicit_settings_and_inherits_missing_fields(self):
        from production_assistant import resolve_production_command
        from planning_workspace import SOURCES
        import unicodedata
        skills=load_skills()
        defaults={"skill":"Tự gợi ý","count":3,"ratio":"16:9","source":SOURCES[1]}
        before=copy.deepcopy(defaults)
        with patch("production_planner.local_request",side_effect=AssertionError("Natural parse must not call AI")),patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate clips")):
            full=resolve_production_command("Hãy tạo phim tình cảm gồm 8 cảnh tỷ lệ 9:16 bằng Flow về Đinh và Ninh.",skills,defaults=defaults)
            minimal=resolve_production_command("Lập cảnh: Đinh và Ninh đi chơi.",skills,defaults=defaults)
            music=resolve_production_command("Tạo MV ca nhạc 10 cảnh dùng ComfyUI: Đinh hát.",skills,defaults=defaults)
            style=resolve_production_command("Chuẩn bị phim học từ video; Ý tưởng: Đinh và Ninh gặp nhau.",skills,defaults=defaults)
            accented=unicodedata.normalize("NFD","Lập cảnh về Đinh và Ninh")
            self.assertEqual(resolve_production_command(accented,skills,defaults=defaults)["settings"]["idea"],unicodedata.normalize("NFD","Đinh và Ninh"))
        value=full["settings"]
        self.assertEqual((full["action"],value["skill"],value["count"],value["ratio"],value["source"],value["idea"],value["inherited"]),
                         ("plan","romance",8,"9:16",SOURCES[0],"Đinh và Ninh.",[]))
        value=minimal["settings"]
        self.assertEqual((value["count"],value["ratio"],value["source"],value["skill"]),(3,"16:9",SOURCES[1],"romance"))
        self.assertEqual(set(value["inherited"]),{"Skill","số cảnh","tỷ lệ","nguồn video"})
        self.assertEqual((music["settings"]["skill"],music["settings"]["count"],music["settings"]["ratio"]),("music-video",10,"16:9"))
        self.assertEqual((style["action"],style["settings"]["style_mode"]),("load","learn"))
        self.assertEqual(defaults,before)

    def test_natural_planning_rejects_conflicts_unknown_modifiers_and_keeps_script_as_data(self):
        from production_assistant import resolve_production_command
        from planning_workspace import SOURCES
        skills=load_skills()
        defaults={"skill":"Tự gợi ý","count":4,"ratio":"9:16","source":SOURCES[0]}
        script="Đinh nói: tạo lại cảnh thiếu.\nBước: Phục hồi lần dựng\nNguồn: ComfyUI"
        result=resolve_production_command("Lập cảnh 2 cảnh: "+script,skills,defaults=defaults)
        self.assertEqual((result["action"],result["settings"]["idea"],result["settings"]["source"]),("plan",script,SOURCES[0]))
        for bad in ("Tạo phim 8 cảnh 3 cảnh: A","Tạo phim 0 cảnh: A","Tạo phim 31 cảnh: A",
                    "Tạo phim tỷ lệ 4:3: A","Tạo phim 9:16 16:9: A","Tạo phim Flow ComfyUI: A",
                    "Tạo phim tình cảm quảng cáo: A","Tạo phim dùng API trả phí: A",
                    "Tạo phim 60 giây: A","Tạo phim 8 cảnh", "Tạo phim 2 cảnh: ",
                    "Lập cảnh 2 cảnh; chạy shell: A","Tạo phim tự xóa clip: A"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                resolve_production_command(bad,skills,defaults=defaults)
        with self.assertRaises(ValueError):resolve_production_command("Lập cảnh: A",skills)
        self.assertEqual(resolve_production_command("Hãy tiếp tục nhé",skills),{"action":"continue","settings":None})

    def test_guided_return_one_shot_checks_liveness_before_and_after_schedule(self):
        from production_assistant import guided_return_callback,GUIDED_RETURN_ACTIONS
        from unittest.mock import Mock
        scheduled=[];refresh=Mock();live=[True]
        resume=guided_return_callback(scheduled.append,lambda:live[0],refresh)
        self.assertTrue(resume());self.assertFalse(resume())
        self.assertEqual(len(scheduled),1);refresh.assert_not_called()
        scheduled[0]();scheduled[0]()
        refresh.assert_called_once_with()
        refresh.reset_mock();scheduled.clear()
        resume=guided_return_callback(scheduled.append,lambda:live[0],refresh)
        self.assertTrue(resume())
        live[0]=False;scheduled[0]();live[0]=True;scheduled[0]()
        refresh.assert_not_called()
        scheduled.clear();live[0]=False
        resume=guided_return_callback(scheduled.append,lambda:live[0],refresh)
        self.assertFalse(resume());live[0]=True;self.assertFalse(resume())
        self.assertEqual(scheduled,[])
        refresh.assert_not_called()
        self.assertEqual(GUIDED_RETURN_ACTIONS,{"assistant","local-plan","scene-review","approval-review","batch-recover",
                                              "job-recover","comfy-pending","movie","movie-existing","draft-export"})

    def test_production_command_route_uses_only_supported_steps_and_checks_prerequisites(self):
        from production_assistant import production_action_route,COMMAND_ACTIONS
        from planning_workspace import SOURCES
        state={"has_idea":True,"model_selected":True,"local_confirmed":True,"plan_open":True,"source":SOURCES[1],"has_failure":True,"has_draft":True}
        expected={"load":"load","continue":"progress","finish":"finish-progress","plan":"local-plan","assistant":"assistant","review":"review",
                  "pending":"comfy-pending","approval-review":"approval-review","reuse":"movie-existing","recover":"recover","run-recovery":"movie-run-recovery","draft-resume":"draft-resume","draft-export":"draft-export-progress"}
        with patch("production_planner.local_request",side_effect=AssertionError("Must not call AI")),patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate")):
            for action in COMMAND_ACTIONS:
                self.assertEqual(production_action_route(action,**state)[0],expected[action])
            for key in ("model_selected","local_confirmed"):
                self.assertEqual(production_action_route("plan",**{**state,key:False})[0],"assistant")
            self.assertEqual(production_action_route("plan",**{**state,"has_idea":False})[0],"idea")
            self.assertEqual(production_action_route("pending",**{**state,"plan_open":False})[0],"blocked")
            self.assertEqual(production_action_route("approval-review",**{**state,"plan_open":False})[0],"blocked")
            self.assertEqual(production_action_route("approval-review",**{**state,"source":SOURCES[0]})[0],"approval-review")
            self.assertEqual(production_action_route("pending",**{**state,"source":SOURCES[0]})[0],"blocked")
            self.assertEqual(production_action_route("recover",**{**state,"has_failure":False})[0],"blocked")
            self.assertEqual(production_action_route("draft-resume",**{**state,"has_draft":False})[0],"blocked")
            self.assertEqual(production_action_route("draft-export",**{**state,"has_draft":False})[0],"blocked")
            self.assertEqual(production_action_route("finish",**{**state,"has_draft":False,"plan_open":False,"model_selected":False,"local_confirmed":False})[0],"finish-progress")
            self.assertEqual(production_action_route("run-recovery",**{**state,"has_failure":False,"plan_open":False,"has_idea":False})[0],"movie-run-recovery")
            self.assertEqual(production_action_route("reuse",**{**state,"plan_open":False,"source":SOURCES[0]})[0],"movie-existing")
        with self.assertRaises(ValueError):production_action_route("shell",**state)

    def test_all_skills_work_offline_with_existing_schema(self):
        from production_assistant import prepare_brief,import_manual_reply
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
            for skill in load_skills():
                with self.subTest(skill=skill["id"]):
                    brief=prepare_brief("Thử nghiệm",1,"9:16",skill,"Clip có sẵn (Flow/Muse)")
                    self.assertEqual(len(brief.steps),6)
                    self.assertIn("shot-001",brief.steps[3])
                    self.assertIn(skill["planning"],brief.prompt)
                    plan=import_manual_reply(json.dumps({"shots":[SHOT]}),brief)
                    self.assertEqual(plan,validate_plan({"shots":[SHOT]},1,"9:16",skill["id"]))
                    fenced="```json\n"+json.dumps({"shots":[SHOT]})+"\n```"
                    self.assertEqual(import_manual_reply(fenced,brief),plan)

    def test_manual_reply_is_strict_and_keeps_context_optional(self):
        from production_assistant import prepare_brief,import_manual_reply
        from character_memory import parse_editor
        skill=next(x for x in load_skills() if x["id"]=="romance")
        mem=parse_editor("Tên | Tóc đen | Áo xanh | ","Bối cảnh riêng")
        brief=prepare_brief("Phim mới",1,"9:16",skill,"ComfyUI cục bộ")
        self.assertNotIn("Bối cảnh riêng",brief.prompt)
        selected=prepare_brief("Phim mới",1,"9:16",skill,"ComfyUI cục bộ",memory=mem)
        self.assertIn("Bối cảnh riêng",selected.prompt)
        self.assertIn("ComfyUI",selected.steps[2])
        for bad in ("", "Lời mở đầu "+json.dumps({"shots":[SHOT]}),
                    '{"shots":[],"command":"run"}','{"shots":[],"shots":[]}',
                    json.dumps({"shots":[SHOT,SHOT]}),json.dumps({"shots":[{**SHOT,"tools":["run"]}]})):
            with self.subTest(reply=bad),self.assertRaises(ValueError):
                import_manual_reply(bad,brief)

class ReferenceVideoTests(unittest.TestCase):
    def test_rgb_statistics_static_color_contrast_and_change(self):
        from reference_video import FRAME_SIZE,analyze_rgb_samples
        red=bytes([255,0,0])*FRAME_SIZE
        blue=bytes([0,0,255])*FRAME_SIZE
        black=bytes([0,0,0])*FRAME_SIZE
        white=bytes([255,255,255])*FRAME_SIZE
        changes,r=analyze_rgb_samples(red*3)
        self.assertEqual(changes,())
        self.assertAlmostEqual(r.chroma,1)
        self.assertAlmostEqual(r.red_blue,1)
        self.assertEqual(r.within_change,0)
        self.assertAlmostEqual(r.contrast,0)
        _,b=analyze_rgb_samples(blue*2)
        self.assertAlmostEqual(b.red_blue,-1)
        self.assertLess(b.brightness,r.brightness)
        changes,mixed=analyze_rgb_samples(black*5+white*5)
        self.assertEqual(changes,(1.0,))
        self.assertAlmostEqual(mixed.brightness,.5,delta=.01)
        self.assertEqual(mixed.within_change,0)  # Strong transitions excluded.
        half=bytes([0,0,0])*(FRAME_SIZE//2)+bytes([255,255,255])*(FRAME_SIZE//2)
        _,contrast=analyze_rgb_samples(half)
        self.assertAlmostEqual(contrast.contrast,.5,delta=.01)
        self.assertIsNone(contrast.within_change)

    def test_visual_profile_v2_strict_but_v1_compatible(self):
        from reference_video import validate_profile,visual_text,pacing_context,save_profile,load_profile
        v1={"schemaVersion":1,"analyzedSeconds":4,"changeCount":1,"medianSegmentSeconds":2}
        v2={**v1,"schemaVersion":2,"visual":{"brightness":.5,"contrast":.2,"chroma":.3,
                                        "redBlueBalance":-.15,"withinFrameChange":.02}}
        self.assertEqual(validate_profile(v1),v1)
        self.assertEqual(visual_text(v1),"")
        self.assertIn("thiên xanh lam",visual_text(v2))
        self.assertIn("màu/độ sáng",pacing_context(v2))
        for name,value in (("chroma",1.01),("contrast",.51),("brightness",True),
                           ("redBlueBalance",float("inf")),("withinFrameChange",.21)):
            with self.subTest(name=name),self.assertRaises(ValueError):
                validate_profile({**v2,"visual":{**v2["visual"],name:value}})
        with tempfile.TemporaryDirectory() as d:
            old=Path(d)/"old.json";new=Path(d)/"new.json"
            save_profile(old,v1);save_profile(new,v2)
            self.assertEqual(load_profile(old),v1);self.assertEqual(load_profile(new),v2)

    def test_change_detection_and_profile_validation(self):
        from reference_video import FRAME_SIZE,sampled_changes,validate_profile,pacing_context
        raw=bytes(FRAME_SIZE)*5+bytes([255])*FRAME_SIZE*5+bytes(FRAME_SIZE)*5
        self.assertEqual(sampled_changes(raw),(1.0,2.0))
        self.assertEqual(sampled_changes(bytes(FRAME_SIZE)*15),())
        p={"schemaVersion":1,"analyzedSeconds":3.0,"changeCount":2,"medianSegmentSeconds":1.0}
        self.assertEqual(validate_profile(p),p)
        self.assertIn("2 điểm đổi hình mạnh",pacing_context(p))
        for bad in [{**p,"changeCount":True},{**p,"medianSegmentSeconds":float("nan")},
                    {**p,"filename":"private.mp4"},{**p,"analyzedSeconds":100}]:
            with self.assertRaises(ValueError):validate_profile(bad)

    def test_profile_roundtrip_no_overwrite_and_opt_in(self):
        from reference_video import save_profile,load_profile
        from production_assistant import prepare_brief
        p={"schemaVersion":1,"analyzedSeconds":3.0,"changeCount":2,"medianSegmentSeconds":1.0}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"Nhịp dựng.json";save_profile(path,p);before=path.read_bytes()
            self.assertEqual(load_profile(path),p)
            with self.assertRaises(FileExistsError):save_profile(path,p)
            self.assertEqual(path.read_bytes(),before)
        skill=load_skills()[0];source="Clip có sẵn (Flow/Muse)"
        self.assertNotIn("NHỊP DỰNG",prepare_brief("Ý tưởng gốc",1,"9:16",skill,source).prompt)
        brief=prepare_brief("Ý tưởng gốc",1,"9:16",skill,source,reference=p)
        self.assertIn("NHỊP DỰNG",brief.prompt)
        self.assertIn("2 điểm đổi hình mạnh",brief.prompt)

    def test_reference_windows_stay_within_cpu_budget(self):
        from reference_video import sample_windows,MAX_SECONDS
        self.assertEqual(sample_windows(8),((0.,8),))
        self.assertEqual(sample_windows(90),((0.,90),))
        self.assertEqual(sample_windows(120),((0.,30.),(45.,30.),(90.,30.)))
        for length in (90.001,91,120,3600):
            windows=sample_windows(length)
            self.assertEqual(sum(seconds for _,seconds in windows),MAX_SECONDS)
            self.assertEqual(windows[-1][0]+windows[-1][1],length)
            self.assertTrue(all(a+width<=b for (a,width),(b,_) in zip(windows,windows[1:])))
        for invalid in (0,-1,float("inf"),float("nan")):
            with self.assertRaises(ValueError):sample_windows(invalid)

    def test_reference_window_aggregation_weights_observed_samples(self):
        from reference_video import VisualStats,combine_window_stats
        a=VisualStats(.2,.1,.4,.5,.1,2)
        b=VisualStats(.8,.3,.2,-.5,.04,8)
        c=VisualStats(.5,.2,.3,0,None,0)
        combined=combine_window_stats([(3,a),(9,b),(1,c)])
        self.assertAlmostEqual(combined.brightness,(3*.2+9*.8+.5)/13)
        self.assertAlmostEqual(combined.contrast,(3*.1+9*.3+.2)/13)
        self.assertAlmostEqual(combined.red_blue,(3*.5-9*.5)/13)
        self.assertAlmostEqual(combined.within_change,(2*.1+8*.04)/10)
        self.assertEqual(combined.within_samples,10)

    def test_reference_offsets_changes_without_reporting_window_jumps(self):
        from unittest.mock import patch
        from reference_video import analyze_reference,FRAME_SIZE
        import json
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d)/"sample.mp4";clip.write_bytes(b"fixture")
            info={"streams":[{"codec_type":"video","duration":"120","width":96,"height":54,"avg_frame_rate":"5/1"}]}
            black=bytes(FRAME_SIZE*3);white=bytes([255])*FRAME_SIZE*3
            results=iter((json.dumps(info).encode(),black*5,white*5+black*5,white*5))
            calls=[]
            def capture(args,cancel,timeout,max_bytes):
                calls.append(args)
                return next(results)
            with patch("creative_studio_lite.executable",side_effect=lambda name:name),patch("reference_video._capture",side_effect=capture):
                report=analyze_reference(clip)
            self.assertEqual(report.changes,(46.,))
            self.assertEqual(report.sample_ranges,((0.,1.),(45.,2.),(90.,1.)))
            self.assertEqual(report.analyzed,4.)
            self.assertEqual(report.median_segment,1.)
            self.assertEqual(len(calls),4)
            self.assertNotIn("-ss",calls[1])
            self.assertEqual(calls[2][calls[2].index("-ss")+1],"45.000000")
            self.assertEqual(calls[3][calls[3].index("-ss")+1],"90.000000")
            self.assertTrue(all("-an" in args for args in calls[1:]))
            self.assertEqual(sum(int(args[args.index("-frames:v")+1]) for args in calls[1:]),450)

    def test_long_reference_real_video_has_no_false_cuts_between_windows(self):
        import shutil,subprocess
        from reference_video import analyze_reference,report_text,validate_profile
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("FFmpeg required")
        with tempfile.TemporaryDirectory() as d:
            video=Path(d)/"Mẫu dài.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=black:s=96x54:r=5:d=40",
                "-f","lavfi","-i","color=white:s=96x54:r=5:d=40","-f","lavfi","-i","color=black:s=96x54:r=5:d=40",
                "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]","-map","[v]","-c:v","libx264",
                "-pix_fmt","yuv420p",str(video)],check=True,timeout=45)
            before=video.read_bytes()
            report=analyze_reference(video)
            self.assertAlmostEqual(report.duration,120,delta=.21)
            self.assertAlmostEqual(report.analyzed,90,delta=.21)
            self.assertEqual(len(report.sample_ranges),3)
            self.assertEqual(report.changes,())
            self.assertAlmostEqual(report.median_segment,30,delta=.21)
            self.assertAlmostEqual(report.visual.brightness,1/3,delta=.03)
            self.assertIn("45.0–75.0s",report_text(report))
            self.assertIn("Không tính khoảng bị bỏ qua",report_text(report))
            self.assertEqual(report.profile["schemaVersion"],2)
            self.assertEqual(validate_profile(report.profile),report.profile)
            self.assertNotIn("sample_ranges",report.profile)
            self.assertEqual(video.read_bytes(),before)
            self.assertEqual(list(Path(d).iterdir()),[video])

    def test_real_synthetic_video_and_cancel(self):
        import shutil,subprocess,threading
        from reference_video import analyze_reference
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("FFmpeg required")
        with tempfile.TemporaryDirectory() as d:
            video=Path(d)/"Cảnh mẫu.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=black:s=160x90:r=25:d=1",
                "-f","lavfi","-i","color=white:s=160x90:r=25:d=1","-f","lavfi","-i","color=black:s=160x90:r=25:d=1",
                "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]","-map","[v]","-c:v","libx264",
                "-pix_fmt","yuv420p",str(video)],check=True,timeout=30)
            before=video.read_bytes()
            report=analyze_reference(video)
            self.assertEqual((report.width,report.height),(160,90))
            self.assertAlmostEqual(report.analyzed,3.0,delta=.21)
            self.assertEqual(len(report.changes),2)
            for actual,expected in zip(report.changes,(1,2)):
                self.assertAlmostEqual(actual,expected,delta=.21)
            self.assertAlmostEqual(report.median_segment,1,delta=.21)
            self.assertFalse(report.audio)
            self.assertEqual(report.profile["schemaVersion"],2)
            self.assertAlmostEqual(report.visual.brightness,1/3,delta=.04)
            self.assertAlmostEqual(report.visual.chroma,0,delta=.01)
            self.assertEqual(video.read_bytes(),before)
            self.assertEqual(list(Path(d).iterdir()),[video])
            cancel=threading.Event();cancel.set()
            with self.assertRaisesRegex(RuntimeError,"Đã dừng"):analyze_reference(video,cancel)
            colored=Path(d)/"Màu đỏ.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=red:s=90x160:r=25:d=1",
                "-c:v","libx264","-pix_fmt","yuv420p",str(colored)],check=True,timeout=30)
            report=analyze_reference(colored)
            self.assertGreater(report.visual.red_blue,.8)
            self.assertGreater(report.visual.chroma,.8)
            self.assertAlmostEqual(report.visual.within_change,0,delta=.01)


class StyleProfileTests(unittest.TestCase):
    def test_suggest_all_skills_and_reference_limits(self):
        from style_profiles import suggest_style,validate_style
        for skill in load_skills():
            self.assertEqual(validate_style(suggest_style(skill["id"])),suggest_style(skill["id"]))
        original=suggest_style("romance")
        raw={"schemaVersion":2,"analyzedSeconds":8,"changeCount":5,"medianSegmentSeconds":1.5,
             "visual":{"brightness":.2,"contrast":.3,"chroma":.6,"redBlueBalance":-.3,"withinFrameChange":.18}}
        result=suggest_style("romance",raw)
        self.assertEqual((result["pace"],result["light"],result["contrast"],result["color"],result["palette"]),
                         ("energetic","low","strong","vivid","cool"))
        self.assertEqual(result["motion"],original["motion"])
        self.assertEqual(result["framing"],original["framing"])
        short={**raw,"analyzedSeconds":1,"changeCount":1,"medianSegmentSeconds":.5}
        self.assertEqual(suggest_style("romance",short),original)

    def test_portable_style_roundtrip_and_schema(self):
        from style_profiles import suggest_style,save_style,load_style,validate_style
        profile={**suggest_style("romance"),"name":"Điện ảnh tình cảm"}
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"Phong cách.json";save_style(path,profile);before=path.read_bytes()
            self.assertEqual(load_style(path),profile)
            with self.assertRaises(FileExistsError):save_style(path,profile)
            self.assertEqual(path.read_bytes(),before)
        for bad in [{**profile,"schemaVersion":2},{**profile,"motion":"unknown"},
                    {**profile,"name":"X\nY"},{**profile,"source":"private.mp4"}]:
            with self.assertRaises(ValueError):validate_style(bad)

    def test_style_applied_to_manual_and_provider_without_schema_change(self):
        from style_profiles import suggest_style,apply_style_to_plan
        from production_planner import create_plan_with_provider
        from production_assistant import prepare_brief,import_manual_reply
        skill=next(x for x in load_skills() if x["id"]=="romance")
        style=suggest_style("romance")
        original=validate_plan({"shots":[SHOT]},1,"9:16","romance")
        styled=apply_style_to_plan(original,style)
        self.assertNotEqual(styled["shots"][0]["prompt"],original["shots"][0]["prompt"])
        self.assertIn("expressive close-ups",styled["shots"][0]["prompt"])
        self.assertIn(SHOT["prompt"],styled["shots"][0]["prompt"])
        self.assertEqual(styled["shots"][0]["description"],original["shots"][0]["description"])
        self.assertEqual(original["shots"][0]["prompt"],SHOT["prompt"])
        provider=MagicMock()
        provider.models.return_value=["qwen:7b"]
        provider.complete.return_value=json.dumps({"shots":[SHOT]})
        with self.assertRaises(ValueError):
            create_plan_with_provider("Ý tưởng",1,"9:16",skill,"qwen:7b",True,provider,style={**style,"pace":"invalid"})
        provider.models.assert_not_called()
        plan=create_plan_with_provider("Ý tưởng",1,"9:16",skill,"qwen:7b",True,provider,style=style)
        self.assertEqual(plan,styled)
        self.assertIn("expressive close-ups",provider.complete.call_args.args[1][1]["content"])
        brief=prepare_brief("Ý tưởng",1,"9:16",skill,"Clip có sẵn (Flow/Muse)",style=style)
        self.assertEqual(import_manual_reply(json.dumps({"shots":[SHOT]}),brief),styled)
        plain=prepare_brief("Ý tưởng",1,"9:16",skill,"Clip có sẵn (Flow/Muse)")
        self.assertEqual(import_manual_reply(json.dumps({"shots":[SHOT]}),plain),original)
        too_long=validate_plan({"shots":[{**SHOT,"prompt":"a"*12000}]},1,"9:16","romance")
        with self.assertRaises(ValueError):apply_style_to_plan(too_long,style)

    def test_explicit_style_revision_keeps_continuity_and_unaffected_approval(self):
        from style_profiles import suggest_style,apply_style_to_plan,revise_style_in_plan,STYLE_PREFIX
        from production_planner import apply_continuity
        from character_memory import parse_editor
        from scene_progress import update_style,progress_value,approval_map
        base=validate_plan({"shots":[SHOT, {**SHOT,"prompt":"Another scene"}]},2,"9:16","romance")
        memory=parse_editor("Đinh | Tóc đen | Áo đen | ","Chiếc xe đỏ")
        original=apply_continuity(base,memory)
        a=suggest_style("romance")
        b={**a,"palette":"cool"}
        styled=apply_style_to_plan(original,a)
        self.assertEqual(styled,apply_style_to_plan(styled,a))
        self.assertEqual(revise_style_in_plan(styled,None),original)
        mixed={**styled,"shots":[styled["shots"][0],revise_style_in_plan(styled,b)["shots"][1]]}
        state=progress_value(mixed,[],{1:"a"*64,2:"b"*64})
        revised,progress,changed=update_style(mixed,state,b)
        self.assertEqual(changed,[1]);self.assertEqual(progress["redo"],[1])
        self.assertEqual(approval_map(progress),{2:"b"*64})
        self.assertEqual(revised,revise_style_in_plan(original,b))
        self.assertEqual(update_style(revised,progress,b),(revised,progress,[]))
        for shot in revised["shots"]:
            self.assertEqual(shot["prompt"].count(STYLE_PREFIX),1)
            self.assertIn("Chiếc xe đỏ",shot["prompt"])
        self.assertEqual(revise_style_in_plan(revised,None),original)

    def test_explicit_style_revision_fails_atomically_on_edited_or_long_prompt(self):
        from style_profiles import suggest_style,STYLE_PREFIX,revise_style_in_plan
        from scene_progress import new_progress,update_style
        style=suggest_style("romance")
        for prompt in ("Original\n"+STYLE_PREFIX+"hand-edited", "x"*12000):
            plan=validate_plan({"shots":[SHOT,{**SHOT,"prompt":prompt}]},2,"9:16","romance")
            before=copy.deepcopy(plan);state=new_progress(plan)
            with self.assertRaises(ValueError):update_style(plan,state,style)
            self.assertEqual(plan,before);self.assertEqual(state,new_progress(before))
        # Unmanaged prose is not mistaken for a managed instruction.
        plan=validate_plan({"shots":[{**SHOT,"prompt":"Original with a warm palette"}]},1,"9:16","romance")
        self.assertEqual(revise_style_in_plan(plan,None),plan)

    def test_planning_checks_style_mismatch_and_embedded_direction(self):
        from style_profiles import suggest_style,apply_style_to_plan
        from quality_check import audit_planning
        plan=validate_plan({"shots":[SHOT]},1,"9:16","romance")
        style=suggest_style("romance")
        draft=PlanningReadinessTests().draft(plan=plan,style=style,styleSkill="romance")
        def codes(value):return {code for _,code,_ in audit_planning(value).issues}
        self.assertIn("style_stale",codes(draft))
        draft["plan"]=apply_style_to_plan(plan,style)
        self.assertIn("style_current",codes(draft));self.assertNotIn("style_stale",codes(draft))
        self.assertIn("style_stale",codes({**draft,"style":None,"styleSkill":None,"styleReferences":None}))

class StyleLibraryTests(unittest.TestCase):
    def reference(self,bright=.2,segment=1.5,seconds=8,version=2):
        data={"schemaVersion":version,"analyzedSeconds":seconds,"changeCount":1,"medianSegmentSeconds":segment}
        if version==2:data["visual"]={"brightness":bright,"contrast":.3,"chroma":.6,"redBlueBalance":-.3,"withinFrameChange":.18}
        return data

    def test_multi_reference_median_and_duplicate(self):
        from style_library import suggest_from_references
        from style_profiles import suggest_style
        a=self.reference(.1,1);b=self.reference(.5,4);c=self.reference(.9,6)
        short=self.reference(.95,.5,1)
        p=suggest_from_references("romance",[a,a,b,c,short],"Điện ảnh")
        self.assertEqual((p["pace"],p["light"],p["palette"]),("balanced","balanced","cool"))
        self.assertEqual(p["framing"],suggest_style("romance")["framing"])
        self.assertEqual(p["motion"],suggest_style("romance")["motion"])
        self.assertEqual(suggest_from_references("romance",[a]),suggest_style("romance",a))
        old=self.reference(segment=1,version=1)
        self.assertEqual(suggest_from_references("romance",[old])["light"],suggest_style("romance")["light"])
        self.assertEqual(suggest_from_references("romance",[old])["pace"],"energetic")

    def test_reference_agreement_preserves_draft_on_disagreement(self):
        from style_library import reference_agreement
        from style_profiles import suggest_style
        from style_library_gui import agreement_text
        a=self.reference(.1,1);b=self.reference(.9,6)
        draft={**suggest_style("romance"),"light":"bright","pace":"calm","motion":"dynamic","framing":"space"}
        result=reference_agreement("romance",[a,a,b],draft)
        self.assertEqual(result["useful"],2)
        self.assertEqual(result["fields"]["pace"]["reason"],"mixed")
        self.assertEqual(result["fields"]["light"]["votes"],{"low":1,"bright":1})
        self.assertEqual(result["style"]["light"],"bright")
        self.assertEqual(result["style"]["pace"],"calm")
        self.assertEqual(result["style"]["palette"],"cool")
        self.assertEqual(result["style"]["motion"],"dynamic")
        self.assertEqual(result["style"]["framing"],"space")
        self.assertEqual(draft["palette"],"warm")
        summary=agreement_text(result)
        self.assertIn("chưa có đa số",summary)
        self.assertIn("Đồng thuận 2/2",summary)

    def test_reference_agreement_requires_majority_and_labels_lone_sample(self):
        from style_library import reference_agreement
        from style_profiles import suggest_style
        a=self.reference(.1,1);b=self.reference(.15,1.3);c=self.reference(.8,6)
        result=reference_agreement("romance",[a,b,c])
        self.assertEqual(result["fields"]["pace"]["reason"],"majority")
        self.assertEqual(result["fields"]["pace"]["votes"],{"energetic":2,"calm":1})
        self.assertEqual(result["style"]["pace"],"energetic")
        self.assertEqual(result["style"]["light"],"low")
        old=self.reference(segment=1,version=1)
        result=reference_agreement("romance",[a,old])
        self.assertEqual(result["fields"]["light"]["reason"],"insufficient")
        self.assertEqual(result["style"]["light"],suggest_style("romance")["light"])
        self.assertEqual(result["fields"]["pace"]["reason"],"majority")
        tiny=self.reference(.9,.5,1)
        result=reference_agreement("romance",[a,a,tiny])
        self.assertEqual(result["useful"],1)
        self.assertEqual(result["fields"]["light"]["reason"],"single")
        self.assertEqual(result["style"],suggest_style("romance",a))
        result=reference_agreement("romance",[tiny])
        self.assertEqual(result["style"],suggest_style("romance"))

    def test_library_persistence_and_independent_entries(self):
        from style_library import save_entry,list_entries,delete_entry
        from style_profiles import suggest_style
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/"Phong cách"
            a=self.reference()
            p=suggest_style("romance",a)
            id1=save_entry(folder,"romance",p,[a,a])
            id2=save_entry(folder,"romance",{**p,"name":"Khác"},[])
            self.assertNotEqual(id1,id2)
            entries,bad=list_entries(folder)
            self.assertEqual(bad,0);self.assertEqual(entries[id1]["references"],[a])
            self.assertEqual(entries[id1]["style"],p)
            self.assertEqual(set(entries[id1]),{"schemaVersion","skillId","style","references"})
            before=(folder/(id2+".json")).read_bytes()
            with self.assertRaises(ValueError):delete_entry(folder,"../other",entries[id1])
            with self.assertRaises(ValueError):delete_entry(folder,id1,entries[id2])
            delete_entry(folder,id1,entries[id1])
            self.assertEqual((folder/(id2+".json")).read_bytes(),before)
            (folder/("0"*32+".json")).write_text("broken",encoding="utf-8")
            self.assertEqual(list_entries(folder)[1],1)
            self.assertTrue((folder/("0"*32+".json")).exists())

    def test_limits_and_no_media_metadata(self):
        from style_library import normalize_references,validate_entry,save_entry,list_entries
        from style_profiles import suggest_style
        a=self.reference()
        with self.assertRaises(ValueError):normalize_references([a]*13)
        with self.assertRaises(ValueError):normalize_references([{**a,"file":"sample.mp4"}])
        entry={"schemaVersion":1,"skillId":"romance","style":suggest_style("romance"),"references":[a]}
        with self.assertRaises(ValueError):validate_entry({**entry,"source":"video.mp4"})
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            with self.assertRaises(ValueError):save_entry(folder,"unknown",entry["style"],[a])
            self.assertEqual(list_entries(folder),({},0))

class StyleRecommendationTests(unittest.TestCase):
    def entry(self,skill,style=None,references=()):
        from style_profiles import suggest_style
        return {"schemaVersion":1,"skillId":skill,"style":style or suggest_style(skill),
                "references":list(references)}

    def profile(self,version=2,seconds=8,changes=1):
        p={"schemaVersion":version,"analyzedSeconds":seconds,"changeCount":changes,"medianSegmentSeconds":1}
        if version==2:p["visual"]={"brightness":.15,"contrast":.3,"chroma":.6,"redBlueBalance":-.3,"withinFrameChange":.18}
        return p

    def test_skill_priority_and_reference_matching_offline(self):
        from style_library import rank_styles
        from style_profiles import suggest_style
        ref=self.profile()
        entries={"other":self.entry("music-video",suggest_style("music-video",ref)),
                 "general":self.entry("general",suggest_style("general",ref)),
                 "plain":self.entry("romance"),
                 "matching":self.entry("romance",suggest_style("romance",ref),[ref])}
        before=copy.deepcopy(entries)
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
            result=rank_styles(entries,"romance",ref)
        self.assertEqual([x["id"] for x in result],["matching","plain","general","other"])
        self.assertIn("5/5",result[0]["reason"])
        self.assertIn("1 hồ sơ",result[0]["reason"])
        self.assertEqual([x["recommended"] for x in result],[True,True,True,False])
        self.assertEqual(entries,before)

    def test_sparse_and_legacy_evidence_not_overclaimed(self):
        from style_library import rank_styles
        from style_profiles import suggest_style
        for ref,expected in ((None,"gợi ý Skill"),(self.profile(seconds=1),"gợi ý Skill"),
                             (self.profile(version=1),"1/1 đặc điểm"),
                             (self.profile(changes=0),"4/4 đặc điểm")):
            with self.subTest(ref=ref):
                item=self.entry("romance",suggest_style("romance",ref))
                self.assertIn(expected,rank_styles({"a":item},"romance",ref)[0]["reason"])

    def test_general_fallback_other_skill_and_deterministic_tie(self):
        from style_library import rank_styles
        self.assertEqual(rank_styles({},"romance"),[])
        entries={"z":self.entry("general"),"a":self.entry("general"),"other":self.entry("education")}
        result=rank_styles(entries,"romance")
        self.assertEqual([x["id"] for x in result],["a","z","other"])
        self.assertIn("Mẫu tổng quát",result[0]["reason"])
        self.assertFalse(rank_styles({"other":entries["other"]},"romance")[0]["recommended"])
        with self.assertRaises(ValueError):rank_styles(entries,"unknown")
        with self.assertRaises(ValueError):rank_styles({"bad":{}},"romance")

    def test_planning_style_proposal_measured_majority_and_approved_baseline(self):
        from style_library import planning_style_proposal,planning_style_preview
        from style_profiles import suggest_style
        a=self.profile()
        b=self.profile(seconds=9);b["visual"]["brightness"]=.85
        active=self.profile(seconds=3);active["visual"]["brightness"]=.5
        current={**suggest_style("romance"),"light":"bright","motion":"dynamic"}
        entries={"a":self.entry("romance",references=[a,b]),
                 "b":self.entry("education",references=[self.profile(seconds=7)])}
        before=copy.deepcopy((entries,current,active))
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
            value=planning_style_proposal(entries,"romance",active,current,"romance")
        self.assertEqual((value["mode"],value["used"],value["total"]),("majority",3,3))
        self.assertEqual(value["style"]["light"],"bright")
        self.assertEqual(value["style"]["motion"],"dynamic")
        self.assertEqual(value["style"]["palette"],"cool")
        self.assertNotIn("light",value["fields"])
        self.assertNotIn("motion",value["fields"])
        self.assertIn("3/3 đồng thuận",planning_style_preview(value))
        self.assertIn("giữ thiết lập đã duyệt",planning_style_preview(value))
        self.assertEqual((entries,current,active),before)

    def test_planning_style_proposal_single_sample_and_incompatible_style(self):
        from style_library import planning_style_proposal,planning_style_preview
        from style_profiles import suggest_style
        active=self.profile(version=1)
        unrelated={**suggest_style("music-video"),"motion":"dynamic"}
        value=planning_style_proposal({},"romance",active,unrelated,"music-video")
        self.assertEqual(value["mode"],"single")
        self.assertEqual(set(value["fields"]),{"pace"})
        self.assertEqual(value["style"]["motion"],suggest_style("romance")["motion"])
        self.assertEqual(value["references"],[active])
        self.assertFalse(value["keeps_baseline"])
        self.assertIn("Một video",planning_style_preview(value))
        self.assertNotIn("1/1 đồng thuận",planning_style_preview(value))

    def test_planning_style_proposal_rejects_missing_or_duplicated_history(self):
        from style_library import planning_style_proposal
        a=self.profile()
        same=self.entry("romance",references=[a])
        other=self.entry("education",references=[a,self.profile(seconds=9)])
        for entries,ref in (({},None),({"a":same,"b":same},None),({"a":other},None),
                            ({},self.profile(seconds=1)),({},self.profile(version=1,changes=0))):
            with self.subTest(entries=len(entries),ref=ref),self.assertRaises(ValueError):
                planning_style_proposal(entries,"romance",ref)

    def test_learned_reference_same_skill_dedup_and_preserve_draft(self):
        from style_library import learned_reference_style
        from style_profiles import suggest_style
        a=self.profile()
        b=self.profile(seconds=9);b["visual"]["brightness"]=.85
        active=self.profile(seconds=3)
        active["visual"]["brightness"]=.5
        draft={**suggest_style("romance"),"light":"bright","motion":"dynamic"}
        # Equivalent numeric encodings must not produce extra votes.
        duplicate={**a,"analyzedSeconds":8.0}
        entries={"a":self.entry("romance",references=[a,b]),
                 "b":self.entry("romance",references=[duplicate,self.profile(seconds=1)]),
                 "other":self.entry("education",references=[self.profile(seconds=7)]),
                 "general":self.entry("general",references=[self.profile(seconds=6)])}
        before=copy.deepcopy(entries)
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
            result=learned_reference_style(entries,"romance",active,draft)
        self.assertEqual((result["historical"],result["total"],result["used"]),(2,3,3))
        self.assertTrue(result["current_included"])
        self.assertEqual(result["references"][0],active)
        self.assertEqual(result["fields"]["light"]["reason"],"mixed")
        self.assertEqual(result["style"]["light"],draft["light"])
        self.assertEqual(result["style"]["motion"],draft["motion"])
        self.assertEqual(result["style"]["palette"],"cool")
        self.assertEqual(result["fields"]["pace"]["votes"],{"energetic":3})
        self.assertEqual(entries,before)

    def test_learned_reference_bounded_current_first_and_independent_order(self):
        from style_library import learned_reference_style
        profiles=[self.profile(seconds=8+i) for i in range(20)]
        active=self.profile(seconds=3)
        entries={"a":self.entry("romance",references=profiles[:10]),
                 "b":self.entry("romance",references=profiles[10:])}
        result=learned_reference_style(entries,"romance",active)
        self.assertEqual((result["total"],result["used"]),(21,12))
        self.assertEqual(result["references"],[active]+list(reversed(profiles[-11:])))
        self.assertEqual(result,learned_reference_style(dict(reversed(list(entries.items()))),"romance",active))
        duplicate=learned_reference_style(entries,"romance",profiles[0])
        self.assertEqual(duplicate["total"],20)
        self.assertEqual(duplicate["references"][0],profiles[0])

    def test_learned_reference_requires_history_and_majority(self):
        from style_library import learned_reference_style
        a=self.profile(version=1)
        b={**a,"analyzedSeconds":10,"medianSegmentSeconds":6}
        entry=self.entry("romance",references=[a])
        self.assertIsNone(learned_reference_style({"a":entry},"romance"))
        self.assertIsNone(learned_reference_style({"a":entry},"romance",a))
        self.assertIsNone(learned_reference_style({"a":entry},"education",a))
        self.assertIsNone(learned_reference_style({"a":entry},"romance",b))
        self.assertIsNone(learned_reference_style({"a":self.entry("romance",references=[self.profile(version=1,changes=0)])},"romance",a))

class StyleConsensusTests(unittest.TestCase):
    def entry(self,skill="romance",**changes):
        from style_profiles import suggest_style
        return {"schemaVersion":1,"skillId":skill,"style":{**suggest_style(skill),**changes},"references":[]}

    def test_strict_majority_and_current_reference_fallback(self):
        from style_library import consensus_style
        from style_profiles import OPTIONS
        entries={"a":self.entry(pace="calm",palette="cool"),
                 "b":self.entry(pace="energetic",palette="cool"),
                 "c":self.entry(pace="balanced",palette="warm"),
                 "other":self.entry("music-video",palette="warm")}
        before=copy.deepcopy(entries)
        reference={"schemaVersion":1,"analyzedSeconds":8,"changeCount":1,"medianSegmentSeconds":1}
        with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
            value=consensus_style(entries,"romance",reference)
        self.assertEqual(value["distinct"],3)
        self.assertEqual(value["agreed"]["palette"],2)
        self.assertEqual(value["style"]["palette"],"cool")
        self.assertNotIn("pace",value["agreed"])
        self.assertEqual(value["style"]["pace"],"energetic")
        self.assertEqual(set(value["style"]),{"schemaVersion","name",*OPTIONS})
        self.assertEqual(entries,before)

    def test_renamed_copies_do_not_amplify_preference(self):
        from style_library import consensus_style
        a=self.entry(palette="cool")
        b=self.entry(palette="warm")
        copies={str(i):self.entry(name="Copy "+str(i),palette="cool") for i in range(8)}
        self.assertIsNone(consensus_style(copies,"romance"))
        copies["b"]=b
        result=consensus_style(copies,"romance")
        self.assertEqual(result["distinct"],2)
        self.assertNotIn("palette",result["agreed"])
        self.assertEqual(result["style"]["palette"],"warm")
        self.assertIsNone(consensus_style({"a":a,"b":self.entry("general")},"romance"))

    def test_synthesis_does_not_claim_source_evidence(self):
        from style_library import consensus_style
        from production_assistant import prepare_brief,import_manual_reply
        skill=next(x for x in load_skills() if x["id"]=="romance")
        result=consensus_style({"a":self.entry(palette="cool"),"b":self.entry(pace="balanced",palette="cool")},"romance")
        plain=prepare_brief("Ý tưởng",1,"9:16",skill,"Clip có sẵn (Flow/Muse)")
        selected=prepare_brief("Ý tưởng",1,"9:16",skill,"Clip có sẵn (Flow/Muse)",style=result["style"])
        self.assertNotIn("Phong cách đã được người dùng duyệt",plain.prompt)
        self.assertIn("Phong cách đã được người dùng duyệt",selected.prompt)
        self.assertNotIn("Tổng hợp phong cách",selected.prompt)
        self.assertIn("Approved visual direction",import_manual_reply(json.dumps({"shots":[SHOT]}),selected)["shots"][0]["prompt"])
        self.assertNotIn("Approved visual direction",import_manual_reply(json.dumps({"shots":[SHOT]}),plain)["shots"][0]["prompt"])

class ExperienceAdvisorTests(unittest.TestCase):
    def make_settings(self,ratio="9:16",fade=300,voice=80):
        from production_memory import snapshot
        return snapshot(ratio,fade,True,"private-audio.wav",{},None,27,voice,25)

    def test_movie_receipt_one_vote_actual_settings_and_changed_movie(self):
        from production_memory import make_movie_receipt,verify_movie_receipt,approve_movie_receipt,load_record
        settings=self.make_settings()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);movie=base/"private-film.mp4";movie.write_bytes(b"fixture")
            folder=base/"memory"
            receipt=make_movie_receipt(movie,settings)
            self.assertEqual(verify_movie_receipt(receipt),movie.resolve())
            self.assertFalse(folder.exists())
            record=approve_movie_receipt(folder,receipt,"Bản đã xem")
            path=folder/(record["id"]+".json")
            self.assertEqual(load_record(path)["settings"],settings)
            self.assertNotIn("private-film.mp4",path.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):approve_movie_receipt(folder,receipt,"Duplicate")
            another=make_movie_receipt(movie,settings)
            movie.write_bytes(b"changed content")
            with self.assertRaises(ValueError):approve_movie_receipt(folder,another,"Changed")
            self.assertEqual(list(folder.iterdir()),[path])

    def test_planned_ratio_scene_count_and_context(self):
        from production_memory import recommend_for_plan,export_snapshot,audio_context
        p=self.make_settings();q=self.make_settings("16:9")
        def record(s):return {"schemaVersion":1,"name":"Tên phim riêng",**export_snapshot(s)}
        records=[record(p),record(p),record(q),record(q),record(q)]
        context=audio_context(True,"audio.wav",{},None)
        self.assertEqual(recommend_for_plan(records,"9:16",2,context),(p,2,2))
        self.assertIsNone(recommend_for_plan(records,"9:16",1,context))
        self.assertIsNone(recommend_for_plan(records,"1:1",2,context))
        self.assertIsNone(recommend_for_plan(records,"9:16",2,audio_context(True,"a.wav",{},"music.wav")))
        nofade=self.make_settings(fade=0)
        records.extend([record(nofade),record(nofade)])
        self.assertEqual(recommend_for_plan(records,"9:16",1,context),(nofade,2,2))
        self.assertIsNone(recommend_for_plan(records,"9:16",2,context))

    def test_movie_experience_controls_only_active_scalars(self):
        from production_memory import movie_experience_controls,snapshot,audio_context
        context=audio_context(True,"voice.wav",{},"music.wav")
        settings=snapshot("9:16",500,True,"private-voice.wav",{},"private-music.wav",40,80,30)
        self.assertEqual(movie_experience_controls(settings,"9:16",2,context),
                         {"transition_ms":500,"ambient_volume":40,"voice_volume":80,"music_volume":30})
        for ratio,count,actual in (("16:9",2,context),("9:16",1,context),
                ("9:16",2,audio_context(True,"voice.wav",{},None)),
                ("9:16",2,audio_context(False,None,{},"music.wav"))):
            with self.assertRaises(ValueError):movie_experience_controls(settings,ratio,count,actual)
        silent=snapshot("9:16",0,True,None,{},None,25,100,25)
        self.assertEqual(movie_experience_controls(silent,"9:16",1,audio_context(True,None,{},None)),{"transition_ms":0})
        original=snapshot("9:16",200,False,None,{},"music.wav",25,100,35)
        self.assertEqual(movie_experience_controls(original,"9:16",2,audio_context(False,None,{},"music.wav")),
                         {"transition_ms":200,"music_volume":35})

    def test_movie_experience_approved_priority_and_local_majority_fallback(self):
        from production_memory import choose_movie_experience,export_snapshot,audio_context
        context=audio_context(True,"voice.wav",{},None)
        approved=self.make_settings(fade=200,voice=63);historical=self.make_settings(fade=500,voice=81)
        records=[{"schemaVersion":1,"name":"Tên riêng",**export_snapshot(historical)} for _ in range(2)]
        before=copy.deepcopy(records)
        result=choose_movie_experience(approved,records,"9:16",2,context)
        self.assertEqual(result["source"],"approved")
        self.assertEqual(result["controls"],{"transition_ms":200,"ambient_volume":27,"voice_volume":63})
        result=choose_movie_experience({**approved,"ratio":"16:9"},records,"9:16",2,context)
        self.assertEqual((result["source"],result["support"]),("library",(2,2)))
        self.assertEqual(result["controls"]["transition_ms"],500)
        self.assertIsNone(choose_movie_experience(None,records[:1],"9:16",2,context))
        self.assertIsNone(choose_movie_experience(approved,records,"9:16",1,context))
        self.assertIsNone(choose_movie_experience(approved,records,"9:16",2,audio_context(True,None,{},None)))
        self.assertEqual(records,before)

    def test_movie_command_uses_experience_only_on_request_and_explicit_overrides(self):
        from production_memory import resolve_movie_command,export_snapshot
        approved=self.make_settings(fade=200,voice=63)
        previous=self.make_settings(fade=500,voice=81)
        records=[{"schemaVersion":1,"name":"Tên riêng",**export_snapshot(previous)} for _ in range(2)]
        context={"audio":True,"ambient_volume":15,"voice_volume":100,"transition_ms":0}
        before=copy.deepcopy((approved,records,context))
        current,choice=resolve_movie_command("Dựng tất cả cảnh; lời thoại 90%",2,"9:16",approved,records,**context)
        self.assertIsNone(choice)
        self.assertEqual((current["transition_ms"],current["ambient_volume"],current["voice_volume"]),(0,15,90))
        result,choice=resolve_movie_command("Dùng kinh nghiệm; lời thoại 90%",2,"9:16",approved,records,**context)
        self.assertEqual(choice["source"],"approved")
        self.assertEqual((result["transition_ms"],result["ambient_volume"],result["voice_volume"]),(200,27,90))
        result,choice=resolve_movie_command("Dùng kinh nghiệm",2,"9:16",None,records,**context)
        self.assertEqual(choice["support"],(2,2))
        self.assertEqual((result["transition_ms"],result["voice_volume"]),(500,81))
        self.assertEqual((approved,records,context),before)

    def test_movie_command_experience_rejects_incompatible_or_ambiguous_requests(self):
        from production_memory import resolve_movie_command,snapshot
        approved=self.make_settings(fade=200)
        for command,count,ratio,context in (
            ("Dùng kinh nghiệm",1,"9:16",{"audio":True}),
            ("Dùng kinh nghiệm",2,"16:9",{"audio":True}),
            ("Dùng kinh nghiệm",2,"9:16",{"audio":True,"music":True}),
            ("Dùng kinh nghiệm",2,"9:16",{}),
            ("Lời thoại 90%; Dùng kinh nghiệm",2,"9:16",{"audio":True}),
            ("Dùng kinh nghiệm; Dùng kinh nghiệm",2,"9:16",{"audio":True}),
            ("Dùng kinh nghiệm; theo tên tăng dần",2,"9:16",{"audio":True}),
            ("Dùng kinh nghiệm; tự tìm âm thanh mới",2,"9:16",{"audio":True}),
            ("Dùng kinh nghiệm; lời thoại 101%",2,"9:16",{"audio":True}),
        ):
            with self.subTest(command=command,count=count,context=context),self.assertRaises(ValueError):
                resolve_movie_command(command,count,ratio,approved,[],**context)
        silent=snapshot("9:16",0,True,None,{},None,25,100,25)
        with self.assertRaises(ValueError):
            resolve_movie_command("Dùng kinh nghiệm; giữ tiếng gốc",2,"9:16",silent,[])

    def test_manual_prompt_opt_in_and_schema_preserved(self):
        from production_assistant import prepare_brief,import_manual_reply
        skill=next(x for x in load_skills() if x["id"]=="romance")
        source="Clip có sẵn (Flow/Muse)"
        plain=prepare_brief("Ý tưởng gốc",2,"9:16",skill,source)
        self.assertNotIn("Kinh nghiệm hậu kỳ",plain.prompt)
        chosen=prepare_brief("Ý tưởng gốc",2,"9:16",skill,source,experience=self.make_settings())
        self.assertIn("Kinh nghiệm hậu kỳ",chosen.prompt)
        self.assertIn("300ms",chosen.prompt)
        self.assertIn("Lời thoại: 80%",chosen.prompt)
        self.assertNotIn("private-audio.wav",chosen.prompt)
        self.assertTrue(any("Gợi ý hậu kỳ" in step for step in chosen.steps))
        raw=json.dumps({"shots":[SHOT,SHOT]})
        self.assertEqual(import_manual_reply(raw,chosen),import_manual_reply(raw,plain))

    def test_local_provider_explicit_and_invalid_before_call(self):
        from production_planner import create_plan_with_provider
        skill=next(x for x in load_skills() if x["id"]=="romance")
        provider=MagicMock()
        provider.models.return_value=["qwen:7b"]
        provider.complete.return_value=json.dumps({"shots":[SHOT,SHOT]})
        for ratio,count in (("16:9",2),("9:16",1)):
            with self.assertRaises(ValueError):
                create_plan_with_provider("Ý tưởng",count,ratio,skill,"qwen:7b",True,provider,experience=self.make_settings())
        provider.models.assert_not_called();provider.complete.assert_not_called()
        plan=create_plan_with_provider("Ý tưởng",2,"9:16",skill,"qwen:7b",True,provider,experience=self.make_settings())
        self.assertIn("Kinh nghiệm hậu kỳ",provider.complete.call_args.args[1][1]["content"])
        self.assertEqual(len(plan["shots"]),2)
        create_plan_with_provider("Ý tưởng",2,"9:16",skill,"qwen:7b",True,provider)
        self.assertNotIn("Kinh nghiệm hậu kỳ",provider.complete.call_args.args[1][1]["content"])

class PlanningWorkspaceTests(unittest.TestCase):
    def test_startup_recovery_hands_off_only_after_success(self):
        from planning_workspace import dispatch_planner_startup
        from unittest.mock import Mock,call
        command="Tiếp tục phim"
        for outcome in (False,None,1,"success"):
            with self.subTest(outcome=outcome):
                flow=Mock();flow.restore.return_value=outcome
                self.assertFalse(dispatch_planner_startup(command,True,flow.restore,flow.compose))
                self.assertEqual(flow.mock_calls,[call.restore()])
        flow=Mock();flow.restore.return_value=True
        self.assertTrue(dispatch_planner_startup(command,True,flow.restore,flow.compose))
        self.assertEqual(flow.mock_calls,[call.restore(),call.compose(initial_command=command)])
        flow.reset_mock()
        self.assertTrue(dispatch_planner_startup(None,True,flow.restore,flow.compose))
        self.assertEqual(flow.mock_calls,[call.restore()])
        flow.reset_mock()
        self.assertTrue(dispatch_planner_startup(command,False,flow.restore,flow.compose))
        self.assertEqual(flow.mock_calls,[call.compose(initial_command=command)])
        flow.reset_mock()
        self.assertTrue(dispatch_planner_startup(None,False,flow.restore,flow.compose))
        self.assertEqual(flow.mock_calls,[])
        flow.restore.side_effect=ValueError("Invalid checkpoint")
        with self.assertRaises(ValueError):
            dispatch_planner_startup(command,True,flow.restore,flow.compose)
        flow.compose.assert_not_called()

    def draft(self):
        from planning_workspace import KIND,SOURCES
        from character_memory import parse_editor
        from style_profiles import suggest_style
        from production_memory import snapshot
        ref={"schemaVersion":1,"analyzedSeconds":8,"changeCount":1,"medianSegmentSeconds":4}
        return {"schemaVersion":1,"kind":KIND,"idea":"Đinh gặp Ninh.\nCảnh mưa.",
                "skillId":"romance","count":2,"ratio":"9:16","source":SOURCES[1],
                "memory":parse_editor("Đinh | Tóc đen | Quần âu | Điềm tĩnh","Giữ tông chiều"),
                "reference":ref,"style":suggest_style("romance",ref),"styleReferences":[ref],
                "styleSkill":"romance","experience":snapshot("9:16",300,True,"private.wav",{},None,25,100,25),
                "plan":validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")}

    def test_resume_snapshot_preserves_project_and_requires_folder_opt_in(self):
        from planning_workspace import save_resume,load_resume,confirmed_resume_folder,save_workspace
        from scene_progress import progress_value
        draft=self.draft()
        draft={**draft,"schemaVersion":3,"sceneProgress":progress_value(draft["plan"],[2],{1:"a"*64})}
        before=copy.deepcopy(draft)
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"Bộ clip";folder.mkdir()
            (folder/"shot-001.mp4").write_bytes(b"fixture")
            target=base/"Phim.cresume.json"
            self.assertEqual(save_resume(target,draft,folder),target)
            data=target.read_bytes()
            # Loading must not resolve the stored hint, or call any engine.
            with patch("creative_studio_lite.project_path",side_effect=AssertionError("unapproved access")),patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                value=load_resume(target)
            self.assertEqual(value["workspace"],draft)
            self.assertEqual(value["folderHint"],str(folder.resolve()))
            self.assertEqual(confirmed_resume_folder(value["folderHint"]),folder.resolve())
            with self.assertRaises(FileExistsError):save_resume(target,draft,folder)
            self.assertEqual(target.read_bytes(),data)
            self.assertNotIn(b"private.wav",data)
            portable=base/"Phim.cplan.json";save_workspace(portable,draft)
            self.assertNotIn(b"folderHint",portable.read_bytes())
            self.assertEqual((folder/"shot-001.mp4").read_bytes(),b"fixture")
            (folder/"shot-001.mp4").unlink();folder.rmdir()
            self.assertEqual(load_resume(target),value)
            with self.assertRaises((ValueError,OSError)):confirmed_resume_folder(value["folderHint"])
            nohint=base/"No-folder.cresume.json";save_resume(nohint,draft)
            self.assertIsNone(load_resume(nohint)["folderHint"])
        self.assertEqual(draft,before)

    def test_linked_post_draft_is_inert_and_context_bound(self):
        import hashlib,os
        from planning_workspace import (make_draft_hint,matching_draft_hint,make_draft_project_guard,
            make_resume,save_resume,load_resume,validate_resume,AutoResume,list_autosave_records,save_workspace)
        draft=self.draft()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            other=base/"other";other.mkdir()
            project=base/"film.cstudio.json";raw=b"draft exact";project.write_bytes(raw)
            hint=make_draft_hint(draft,folder,project,hashlib.sha256(raw).hexdigest())
            f=base/"film.cresume.json"
            save_resume(f,draft,folder,draft_hint=hint)
            slot=AutoResume(base/"recovery")
            with patch("creative_studio_lite.project_path",side_effect=AssertionError("Unapproved path access")):
                value=load_resume(f)
                self.assertEqual(value["schemaVersion"],2)
                self.assertEqual(value["draftHint"],hint)
                guard=make_draft_project_guard(hint)
                self.assertTrue(slot.write(draft,folder,draft_hint=hint))
                self.assertTrue(list_autosave_records(base/"recovery").records[0].has_draft)
                changed={**draft,"idea":"Changed"}
                self.assertIsNone(matching_draft_hint(hint,changed,folder))
                self.assertIsNone(matching_draft_hint(hint,draft,other))
                self.assertTrue(slot.write(changed,folder,draft_hint=hint))
                self.assertEqual(load_resume(slot.path)["schemaVersion"],1)
                self.assertFalse(list_autosave_records(base/"recovery").records[0].has_draft)
                for bad in ({**value,"workspace":changed},{**value,"folderHint":str(other)},
                    {**value,"draftHint":{**hint,"path":"https://example.com/film.cstudio.json"}},
                    {**value,"draftHint":{**hint,"sha256":"bad"}},{**value,"folderHint":None}):
                    with self.assertRaises(ValueError):validate_resume(bad)
            self.assertEqual(make_resume(draft,None,draft_hint=hint)["schemaVersion"],1)
            self.assertEqual(make_resume(draft,other,draft_hint=hint)["schemaVersion"],1)
            portable=base/"film.cplan.json";save_workspace(portable,draft)
            self.assertNotIn(b"draftHint",portable.read_bytes())
            self.assertEqual(guard.verify(),project)
            st=project.stat();project.write_bytes(b"draft stale");os.utime(project,ns=(st.st_atime_ns,st.st_mtime_ns))
            with self.assertRaises(ValueError):guard.verify()
            project.unlink()
            self.assertEqual(load_resume(f),value)
            with self.assertRaises((OSError,ValueError)):guard.verify()

    def test_autosave_atomic_isolated_and_inert(self):
        from planning_workspace import AutoResume,load_resume
        from scene_progress import progress_value
        draft=self.draft()
        draft={**draft,"schemaVersion":3,"sceneProgress":progress_value(draft["plan"],[2],{1:"a"*64})}
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"missing-clips";store=base/"recovery"
            first=AutoResume(store);second=AutoResume(store)
            self.assertNotEqual(first.path,second.path)
            self.assertFalse(store.exists())
            with patch("creative_studio_lite.project_path",side_effect=AssertionError("Must not resolve hint")),patch("production_planner.local_request",side_effect=AssertionError("No AI")):
                self.assertTrue(first.write(draft,folder))
                original=first.path.read_bytes()
                self.assertFalse(first.write(draft,folder))
                self.assertEqual(load_resume(first.path)["folderHint"],str(folder))
                self.assertNotIn(b"private.wav",original)
                changed={**draft,"idea":"Sửa kịch bản"}
                with patch("planning_workspace.os.replace",side_effect=OSError("interrupted")),self.assertRaises(OSError):
                    first.write(changed,folder)
                self.assertEqual(first.path.read_bytes(),original)
                self.assertTrue(first.write(changed,folder))
                self.assertTrue(second.write(draft,None))
                self.assertEqual(load_resume(first.path)["workspace"],changed)
                self.assertEqual(load_resume(second.path)["workspace"],draft)
                first.path.write_bytes(b"external")
                with self.assertRaises(ValueError):first.write(draft,folder)
                self.assertEqual(first.path.read_bytes(),b"external")
                self.assertFalse(folder.exists())

    def test_resume_rejects_bad_schema_network_paths_and_duplicate_keys(self):
        from planning_workspace import make_resume,validate_resume,load_resume,save_resume
        state=make_resume(self.draft())
        for changes in ({"schemaVersion":True},{"kind":"other"},{"apiKey":"secret"},{"folderHint":"https://service/file"},
                        {"folderHint":"//server/share"},{"folderHint":"relative/folder"},{"folderHint":"/tmp/../other"},
                        {"folderHint":"file:\x00bad"},{"workspace":{}}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):validate_resume({**state,**changes})
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"bad.cresume.json";path.write_text('{"schemaVersion":1,"schemaVersion":1}',encoding="utf-8")
            with self.assertRaises(ValueError):load_resume(path)
            with self.assertRaises(ValueError):save_resume(Path(d)/"wrong.cplan.json",self.draft())

    def test_autosave_catalog_is_bounded_sorted_and_never_touches_hint(self):
        import os
        from planning_workspace import AutoResume,list_autosave_records,load_autosave_record,save_resume
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);store=base/"recovery";missing=base/"missing-clips"
            older,newer=AutoResume(store),AutoResume(store)
            draft=self.draft()
            older.write({**draft,"idea":"Phim cũ"},missing)
            newer.write({**draft,"idea":"Phim mới"},None)
            os.utime(older.path,ns=(1_700_000_000_000_000_000,1_700_000_000_000_000_000))
            os.utime(newer.path,ns=(1_700_000_001_000_000_000,1_700_000_001_000_000_000))
            bad=AutoResume(store).path;bad.write_bytes(b"broken")
            save_resume(store/"manual.cresume.json",draft)
            nested=AutoResume(store).path;nested.mkdir()
            with patch("creative_studio_lite.project_path",side_effect=AssertionError("Must not resolve hints")),patch("production_planner.local_request",side_effect=AssertionError("No AI")):
                listing=list_autosave_records(store)
                self.assertEqual([x.path for x in listing.records],[newer.path,older.path])
                self.assertEqual(listing.invalid,2)
                self.assertFalse(listing.records[0].has_folder)
                self.assertTrue(listing.records[1].has_folder)
                self.assertEqual(listing.records[1].idea,"Phim cũ")
                self.assertEqual(listing.records[1].saved_scenes,2)
                self.assertEqual(load_autosave_record(store,listing.records[1])["folderHint"],str(missing))
                with patch("planning_workspace.AUTOSAVE_LIST_LIMIT",2):
                    limited=list_autosave_records(store)
                    self.assertEqual(len(limited.records),1)
                    self.assertEqual(limited.older,1)
                with patch("planning_workspace.AUTOSAVE_SCAN_LIMIT",2):
                    overflow=list_autosave_records(store)
                    self.assertTrue(overflow.limited);self.assertEqual(overflow.records,())
            self.assertFalse(missing.exists())
            self.assertEqual(list_autosave_records(base/"absent").records,())

    def test_autosave_catalog_rejects_stale_content_even_with_same_mtime(self):
        import os
        from planning_workspace import AutoResume,list_autosave_records,load_autosave_record
        with tempfile.TemporaryDirectory() as d:
            store=Path(d)/"recovery";slot=AutoResume(store)
            slot.write({**self.draft(),"idea":"Old scene"})
            record=list_autosave_records(store).records[0]
            old=slot.path.read_bytes();changed=old.replace(b"Old scene",b"New scene")
            self.assertEqual(len(old),len(changed))
            before=slot.path.stat();slot.path.write_bytes(changed)
            os.utime(slot.path,ns=(before.st_atime_ns,before.st_mtime_ns))
            with self.assertRaises(ValueError):load_autosave_record(store,record)
            fresh=list_autosave_records(store).records[0]
            self.assertEqual(load_autosave_record(store,fresh)["workspace"]["idea"],"New scene")
            slot.path.unlink()
            with self.assertRaises(OSError):load_autosave_record(store,fresh)

    def test_roundtrip_offline_exclusive(self):
        from planning_workspace import save_workspace,load_workspace
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"Phim.cplan.json";draft=self.draft()
            with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                self.assertEqual(save_workspace(p,draft),p)
                self.assertEqual(load_workspace(p),draft)
                before=p.read_bytes()
                self.assertNotIn(b"private.wav",before)
                with self.assertRaises(FileExistsError):save_workspace(p,{**draft,"idea":"Khác"})
                self.assertEqual(p.read_bytes(),before)
                self.assertEqual(list(Path(d).iterdir()),[p])

    def test_draft_only_auto_skill_and_mismatch(self):
        from planning_workspace import validate_workspace,workspace_warnings
        draft=self.draft()
        self.assertEqual(workspace_warnings(draft),[])
        blank={**draft,"idea":"","skillId":None,"plan":None,"reference":None,"style":None,
               "styleReferences":None,"styleSkill":None,"experience":None}
        self.assertEqual(validate_workspace(blank),blank)
        changed={**draft,"count":1,"ratio":"16:9","skillId":"general"}
        self.assertEqual(validate_workspace(changed),changed)
        self.assertEqual(len(workspace_warnings(changed)),2)

    def test_reject_invalid_nested_and_extra_fields(self):
        from planning_workspace import validate_workspace
        draft=self.draft()
        for bad in ({"schemaVersion":True},{"kind":"other"},{"apiKey":"secret"},{"skillId":"unknown"},
                    {"count":False},{"ratio":"4:3"},{"source":"online"},{"idea":"a"*50001},
                    {"memory":{}},{"style":None},{"styleReferences":[{}]},{"styleSkill":"unknown"},
                    {"reference":{}},{"experience":{}},{"plan":{}}):
            with self.subTest(bad=list(bad)),self.assertRaises(ValueError):
                validate_workspace({**draft,**bad})

    def test_file_limits_duplicate_keys_and_old_storyboard(self):
        from planning_workspace import load_workspace,save_workspace,MAX_BYTES
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.cplan.json"
            p.write_text('{"kind":"a","kind":"b"}',encoding="utf-8")
            with self.assertRaises(ValueError):load_workspace(p)
            p.write_bytes(b" "* (MAX_BYTES+1))
            with self.assertRaises(ValueError):load_workspace(p)
            old=Path(d)/"old.json";old.write_text(json.dumps(self.draft()["plan"]),encoding="utf-8")
            self.assertEqual(load_saved_plan(old)[0],self.draft()["plan"])
            with self.assertRaises(ValueError):load_workspace(old)
            with self.assertRaises(ValueError):save_workspace(old,self.draft())

class PlanningReadinessTests(unittest.TestCase):
    def draft(self,**changes):
        from planning_workspace import KIND,SOURCES
        from character_memory import empty_memory
        return {"schemaVersion":1,"kind":KIND,"idea":"","skillId":None,"count":2,"ratio":"9:16",
                "source":SOURCES[0],"memory":empty_memory(),"reference":None,"style":None,"styleReferences":None,
                "styleSkill":None,"experience":None,"plan":None,**changes}

    def codes(self,report):
        return {code:level for level,code,_ in report.issues}

    def test_production_progress_recommends_next_step_without_render(self):
        from quality_check import production_progress,production_progress_text
        from planning_workspace import SOURCES
        blank=self.draft()
        self.assertEqual(production_progress(blank)["next_action"],"scan")
        self.assertEqual(production_progress({**blank,"source":SOURCES[1]})["next_action"],"idea")
        self.assertEqual(production_progress({**blank,"source":SOURCES[1],"idea":"Chuyện tình"})["next_action"],"assistant")
        before=copy.deepcopy(blank)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/"shot-001.mp4").write_bytes(b"fixture")
            with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")),patch("subprocess.Popen",side_effect=AssertionError("no render")):
                missing=production_progress(blank,folder=folder)
                self.assertEqual(missing["inventory"]["missing"],[2])
                self.assertEqual(missing["next_action"],"scan")
                (folder/"shot-002.mp4").write_bytes(b"fixture")
                ready=production_progress(blank,folder=folder)
                self.assertEqual(ready["next_action"],"movie")
                self.assertIn("chưa kiểm tra nội dung/giải mã",production_progress_text(ready))
                self.assertNotIn(str(folder),production_progress_text(ready))
                (folder/"shot-003.mp4").write_bytes(b"fixture")
                extra=production_progress(blank,folder=folder)
                self.assertEqual(extra["inventory"]["extra"],1)
                self.assertEqual(extra["next_action"],"scan")
            self.assertEqual(blank,before)

    def test_progress_prefers_exact_post_draft_only_after_scene_blockers(self):
        from quality_check import production_progress,production_progress_text
        from planning_workspace import SOURCES,make_draft_hint,PlanningDraftGuard
        from scene_progress import progress_value
        import hashlib,os
        digest=hashlib.sha256(b"fixture").hexdigest()
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",schemaVersion=3,
                         sceneProgress=progress_value(plan,[],{1:digest,2:digest}))
        before=copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            other=base/"other";other.mkdir()
            # Deliberately missing: progress must never read or resolve the draft.
            project=base/"not-opened.cstudio.json"
            hint=make_draft_hint(state,folder,project,"a"*64)
            for root in (folder,other):
                for i in (1,2):(root/f"shot-{i:03}.mp4").write_bytes(b"fixture")
            with patch.object(PlanningDraftGuard,"verify",side_effect=AssertionError("Unapproved draft check")), \
                 patch("creative_studio_lite.load_edit_project",side_effect=AssertionError("Unapproved draft read")), \
                 patch("production_planner.local_request",side_effect=AssertionError("No AI")), \
                 patch("subprocess.Popen",side_effect=AssertionError("No render")):
                report=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual((report["next_action"],report["draft_hint"]),("draft-resume",hint))
                self.assertIn("chưa đọc hoặc xác minh",production_progress_text(report))
                self.assertNotIn(str(project),production_progress_text(report))
                self.assertIsNone(production_progress(state,draft_hint=hint)["draft_hint"])
                changed=production_progress({**state,"idea":"Changed"},folder=folder,draft_hint=hint)
                self.assertEqual((changed["next_action"],changed["draft_hint"]),("movie",None))
                switched=production_progress(state,folder=other,draft_hint=hint)
                self.assertEqual((switched["next_action"],switched["draft_hint"]),("movie",None))
                self.assertEqual(production_progress(state,folder=folder)["next_action"],"movie")
                for source in SOURCES:
                    workspace={**state,"source":source}
                    exact=make_draft_hint(workspace,folder,project,"a"*64)
                    self.assertEqual(production_progress(workspace,folder=folder,draft_hint=exact)["next_action"],"draft-resume")
                # Even a context-matching draft cannot skip an unresolved review,
                # pending generation, missing clip, or conflict.
                clip=folder/"shot-002.mp4";st=clip.stat()
                clip.write_bytes(b"changed");os.utime(clip,ns=(st.st_atime_ns,st.st_mtime_ns))
                stale=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual((stale["next_action"],stale["draft_hint"]),("approval-review",None))
                clip.unlink()
                missing=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual((missing["next_action"],missing["draft_hint"]),("scene-review",None))
                comfy={**state,"source":SOURCES[1]}
                pending=production_progress(comfy,folder=folder,draft_hint=make_draft_hint(comfy,folder,project,"a"*64))
                self.assertEqual((pending["next_action"],pending["draft_hint"]),("comfy-pending",None))
                clip.write_bytes(b"fixture");extra=folder/"shot-002.mov";extra.write_bytes(b"duplicate")
                conflict=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual((conflict["next_action"],conflict["draft_hint"]),("scene-review",None))
                extra.unlink()
                mismatch={**state,"count":3}
                review=production_progress(mismatch,folder=folder,draft_hint=make_draft_hint(mismatch,folder,project,"a"*64))
                self.assertEqual((review["next_action"],review["draft_hint"]),("plan-review",None))
                redo={**state,"sceneProgress":progress_value(plan,[2],{1:digest})}
                review=production_progress(redo,folder=folder,draft_hint=make_draft_hint(redo,folder,project,"a"*64))
                self.assertEqual((review["next_action"],review["draft_hint"]),("scene-review",None))
                no_plan=self.draft()
                exact=make_draft_hint(no_plan,folder,project,"a"*64)
                self.assertEqual(production_progress(no_plan,folder=folder,draft_hint=exact)["next_action"],"draft-resume")
            self.assertFalse(project.exists())
            self.assertEqual(state,before)

    def test_guided_completion_preserves_blockers_and_never_switches_a_linked_draft(self):
        from quality_check import production_progress,progress_next_action,production_progress_text,PROGRESS_ACTIONS
        from planning_workspace import SOURCES,make_draft_hint
        from scene_progress import progress_value
        import hashlib
        digest=hashlib.sha256(b"fixture").hexdigest()
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",schemaVersion=3,
                         sceneProgress=progress_value(plan,[],{1:digest,2:digest}))
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir();other=base/"other";other.mkdir()
            hint=make_draft_hint(state,folder,base/"saved.cstudio.json","a"*64)
            def route(report):return progress_next_action(report,finish_movie=True)
            with patch("production_planner.local_request",side_effect=AssertionError("no AI")),patch("subprocess.Popen",side_effect=AssertionError("no render")):
                self.assertEqual(route(production_progress(state)), "scan")
                (folder/"shot-001.mp4").write_bytes(b"fixture")
                self.assertEqual(route(production_progress(state,folder=folder,draft_hint=hint)),"scene-review")
                (folder/"shot-002.mp4").write_bytes(b"changed")
                self.assertEqual(route(production_progress(state,folder=folder,draft_hint=hint)),"approval-review")
                (folder/"shot-002.mp4").write_bytes(b"fixture")
                report=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual(route(report),"draft-export")
                self.assertIn("Mục tiêu: hoàn thiện phim",production_progress_text(report,finish_movie=True))
                self.assertIn("Xuất nháp hậu kỳ đã lưu",production_progress_text(report,finish_movie=True))
                for i in (1,2):(other/f"shot-{i:03}.mp4").write_bytes(b"fixture")
                wrong=production_progress(state,folder=other,draft_hint=hint)
                self.assertEqual(route(wrong),"draft-export-unavailable")
                self.assertIn("không chuyển sang dựng nguồn khác",production_progress_text(wrong,finish_movie=True))
                fresh=production_progress(state,folder=folder)
                self.assertEqual(route(fresh),"movie")
                self.assertIn("chuẩn bị dựng mới",production_progress_text(fresh,finish_movie=True))
                self.assertEqual(progress_next_action(fresh,export_linked_draft=True,finish_movie=True),"draft-export-unavailable")
                comfy=production_progress({**state,"source":SOURCES[1]},folder=folder)
                self.assertEqual(route(comfy),"movie-existing")
                # Every other existing blocker remains the same action, even when a link was supplied.
                for action in set(PROGRESS_ACTIONS)-{"draft-resume","draft-export","draft-export-unavailable","movie","movie-existing"}:
                    self.assertEqual(route({"next_action":action,"draft_link_present":True}),action)
            self.assertFalse((base/"saved.cstudio.json").exists())

    def test_linked_export_rechecks_exact_draft_scene_approvals_and_opened_order(self):
        from dataclasses import replace
        from quality_check import production_progress,progress_next_action,verify_linked_draft_export,production_progress_text
        from planning_workspace import SOURCES,make_draft_hint
        from scene_progress import progress_value
        from creative_studio_lite import EditProject
        import hashlib,os,threading
        digest=hashlib.sha256(b"fixture").hexdigest()
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",schemaVersion=3,
                         sceneProgress=progress_value(plan,[],{1:digest,2:digest}))
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir();other=base/"other";other.mkdir()
            clips=tuple(folder/f"shot-{i:03}.mp4" for i in (1,2))
            others=tuple(other/f"shot-{i:03}.mp4" for i in (1,2))
            for clip in clips+others:clip.write_bytes(b"fixture")
            draft=base/"film.cstudio.json";draft.write_bytes(b"exact draft")
            hint=make_draft_hint(state,folder,draft,hashlib.sha256(draft.read_bytes()).hexdigest())
            project=EditProject(clips)
            with patch("production_planner.local_request",side_effect=AssertionError("No AI")),patch("subprocess.Popen",side_effect=AssertionError("No render")):
                report=production_progress(state,folder=folder,draft_hint=hint)
                self.assertEqual(progress_next_action(report),"draft-resume")
                self.assertEqual(progress_next_action(report,export_linked_draft=True),"draft-export")
                self.assertIn("Xuất nháp hậu kỳ đã lưu",production_progress_text(report,export_linked_draft=True))
                wrong=production_progress(state,folder=other,draft_hint=hint)
                self.assertEqual(progress_next_action(wrong,export_linked_draft=True),"draft-export-unavailable")
                self.assertTrue(verify_linked_draft_export(state,folder,hint,project))
                for wrong_project in (replace(project,clips=others),replace(project,ratio="16:9"),
                                      replace(project,clips=clips[::-1],manual_order=True)):
                    with self.assertRaises(ValueError):verify_linked_draft_export(state,folder,hint,wrong_project)
                with self.assertRaises(ValueError):verify_linked_draft_export(state,other,hint,project)
                before=clips[1].stat();clips[1].write_bytes(b"changed")
                os.utime(clips[1],ns=(before.st_atime_ns,before.st_mtime_ns))
                self.assertEqual(progress_next_action(production_progress(state,folder=folder,draft_hint=hint),export_linked_draft=True),"approval-review")
                with self.assertRaises(ValueError):verify_linked_draft_export(state,folder,hint,project)
                clips[1].write_bytes(b"fixture")
                draft.write_bytes(b"stale draft")
                with self.assertRaises(ValueError):verify_linked_draft_export(state,folder,hint,project)
                draft.write_bytes(b"exact draft")
                self.assertTrue(verify_linked_draft_export(state,folder,hint,project))
                cancel=threading.Event();cancel.set()
                with self.assertRaises(RuntimeError):verify_linked_draft_export(state,folder,hint,project,cancel)
            self.assertEqual(set(base.iterdir()),{folder,other,draft})

    def test_production_progress_preserves_redo_and_saved_approval_distinction(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import progress_value
        from planning_workspace import SOURCES
        import hashlib,os
        digest=hashlib.sha256(b"fixture").hexdigest()
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",schemaVersion=3,
                         sceneProgress=progress_value(plan,[2],{1:digest}))
        before=copy.deepcopy(state)
        self.assertEqual(production_progress(state)["next_action"],"scene-review")
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for i in (1,2):(folder/f"shot-{i:03}.mp4").write_bytes(b"fixture")
            report=production_progress(state,folder=folder)
            self.assertEqual(report["saved_approvals"],1)
            self.assertEqual(report["redo"],[2])
            self.assertEqual(report["next_action"],"scene-review")
            self.assertEqual(report["approval_check"],{"verified":[1],"unmatched":[],"unavailable":[],"review_needed":[2]})
            self.assertIn("1/2 cảnh có dấu duyệt khớp SHA-256",production_progress_text(report))
            all_saved={**state,"sceneProgress":progress_value(plan,[],{1:digest,2:digest})}
            ready=production_progress(all_saved,folder=folder)
            self.assertEqual(ready["next_action"],"movie")
            self.assertEqual(next(r for r in ready["steps"] if r["stage"]=="Duyệt cảnh")["status"],"available")
            self.assertEqual(production_progress({**all_saved,"source":SOURCES[1]},folder=folder)["next_action"],"movie-existing")
            # Same length and mtime, different bytes: keep scene 1 and review only scene 2.
            changed=folder/"shot-002.mp4";st=changed.stat()
            changed.write_bytes(b"changed");os.utime(changed,ns=(st.st_atime_ns,st.st_mtime_ns))
            stale=production_progress(all_saved,folder=folder)
            self.assertEqual(stale["next_action"],"approval-review")
            self.assertEqual(stale["approval_check"],{"verified":[1],"unmatched":[2],"unavailable":[],"review_needed":[2]})
            self.assertEqual(stale["pending"],[])
            self.assertIn("Cảnh cần xem/duyệt: 2",production_progress_text(stale))
            self.assertEqual(production_progress({**all_saved,"source":SOURCES[1]},folder=folder)["next_action"],"approval-review")
            self.assertEqual(all_saved["sceneProgress"]["approved"],[{"shot":1,"sha256":digest},{"shot":2,"sha256":digest}])
            self.assertEqual(production_progress({**state,"count":3},folder=folder)["next_action"],"plan-review")
            (folder/"shot-001.mov").write_bytes(b"duplicate")
            self.assertEqual(production_progress(all_saved,folder=folder)["inventory"]["duplicate"],[1])
            (folder/"shot-002.mp4").write_bytes(b"")
            self.assertEqual(production_progress(all_saved,folder=folder)["inventory"]["invalid"],[2])
        self.assertEqual(state,before)

    def test_production_progress_local_plan_requires_model_and_confirmation(self):
        from quality_check import production_progress,production_progress_text
        from planning_workspace import SOURCES
        state=self.draft(source=SOURCES[1],idea="Chuyện tình")
        for model,confirmed in ((False,False),(False,True),(True,False)):
            self.assertEqual(production_progress(state,model_selected=model,local_confirmed=confirmed)["next_action"],"assistant")
        with patch("production_planner.local_request",side_effect=AssertionError("Suggestion must not contact AI")):
            ready=production_progress(state,model_selected=True,local_confirmed=True)
        self.assertEqual(ready["next_action"],"local-plan")
        self.assertIn("Chưa xác minh máy chủ",production_progress_text(ready))
        self.assertEqual(production_progress({**state,"idea":""},model_selected=True,local_confirmed=True)["next_action"],"idea")
        with self.assertRaises(ValueError):production_progress(state,model_selected="yes")

    def test_production_progress_comfy_reuses_ready_clips_and_only_suggests_pending(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import progress_value
        from planning_workspace import SOURCES
        plan=validate_plan({"shots":[SHOT,SHOT,SHOT]},3,"9:16","romance")
        state=self.draft(count=3,plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=3,
                         sceneProgress=progress_value(plan,[2],{1:"a"*64}))
        before=copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/"shot-001.mp4").write_bytes(b"fixture")
            (folder/"shot-002.mp4").write_bytes(b"fixture")
            with patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate")),patch("subprocess.Popen",side_effect=AssertionError("Must not render")):
                missing=production_progress(state,folder=folder)
                self.assertEqual((missing["next_action"],missing["pending"]),("comfy-pending",[2,3]))
                self.assertIn("cảnh số 2, 3",production_progress_text(missing))
                # Conflicting files should be resolved before suggesting new generation.
                duplicate=folder/"shot-002.mov";duplicate.write_bytes(b"duplicate")
                self.assertEqual(production_progress(state,folder=folder)["next_action"],"scene-review")
                duplicate.unlink()
                extra=folder/"shot-004.mp4";extra.write_bytes(b"extra")
                self.assertEqual(production_progress(state,folder=folder)["next_action"],"scene-review")
                extra.unlink()
                (folder/"shot-003.mp4").write_bytes(b"fixture")
                still_redo=production_progress(state,folder=folder)
                self.assertEqual((still_redo["next_action"],still_redo["pending"]),("comfy-pending",[2]))
                from hashlib import sha256
                digest=sha256(b"fixture").hexdigest()
                all_saved={**state,"sceneProgress":progress_value(plan,[],{i:digest for i in (1,2,3)})}
                ready=production_progress(all_saved,folder=folder)
                self.assertEqual((ready["next_action"],ready["pending"]),("movie-existing",[]))
                self.assertIn("không gọi lại ComfyUI",production_progress_text(ready))
                self.assertEqual(next(row for row in ready["steps"] if row["stage"]=="Duyệt cảnh")["status"],"available")
            self.assertEqual(sorted(p.name for p in folder.iterdir()),["shot-001.mp4","shot-002.mp4","shot-003.mp4"])
        self.assertEqual(state,before)

    def test_production_progress_comfy_requires_scan_before_generation(self):
        from quality_check import production_progress,production_progress_text
        from planning_workspace import SOURCES
        from scene_progress import progress_value
        from hashlib import sha256
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=3,
                         sceneProgress=progress_value(plan,[],{1:sha256(b"finished").hexdigest()}))
        before=copy.deepcopy(state)
        with patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate")),patch("production_planner.local_request",side_effect=AssertionError("Must not call AI")),tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            unknown=production_progress(state)
            self.assertEqual(unknown["next_action"],"scan")
            self.assertIsNone(unknown["approval_check"])
            self.assertIn("chưa quét",production_progress_text(unknown))
            # New empty folder can be used, but only after explicit scan.
            empty=production_progress(state,folder=folder)
            self.assertEqual((empty["next_action"],empty["pending"]),("comfy-pending",[1,2]))
            self.assertEqual(empty["approval_check"]["unavailable"],[1])
            (folder/"shot-001.mp4").write_bytes(b"finished")
            resume=production_progress(state,folder=folder)
            self.assertEqual((resume["next_action"],resume["pending"]),("comfy-pending",[2]))
            self.assertEqual(resume["approval_check"]["verified"],[1])
            (folder/"shot-002.mp4").write_bytes(b"new")
            review=production_progress(state,folder=folder)
            self.assertEqual(review["next_action"],"approval-review")
            self.assertEqual(review["approval_check"]["review_needed"],[2])
            self.assertEqual(review["pending"],[])
            self.assertEqual(sorted(f.name for f in folder.iterdir()),["shot-001.mp4","shot-002.mp4"])
        self.assertEqual(state,before)

    def test_production_progress_recovers_verified_child_batch_before_generation(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import begin_scene_batch,record_scene_download,progress_value,prepare_numbered_import,import_numbered_batch
        from planning_workspace import SOURCES
        plan=validate_plan({"shots":[SHOT,SHOT,SHOT]},3,"9:16","romance")
        state=self.draft(count=3,plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=2,
                         sceneProgress=progress_value(plan,[2],{}))
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve();(folder/"shot-001.mp4").write_bytes(b"first")
            (folder/"shot-002.mp4").write_bytes(b"old")
            batch=folder/"CreativeStudio-abcdef1234";batch.mkdir()
            begin_scene_batch(batch,plan,[2,3])
            (batch/"shot-002.mp4").write_bytes(b"replacement");record_scene_download(batch,plan,2)
            (batch/"shot-003.mp4").write_bytes(b"new");record_scene_download(batch,plan,3)
            with patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate")),patch("subprocess.Popen",side_effect=AssertionError("Must not render")):
                report=production_progress(state,folder=folder)
                self.assertEqual(report["next_action"],"batch-recover")
                self.assertEqual(report["recovery"]["recoverable"],[2,3])
                self.assertEqual(report["recovery"]["batch_hint"],batch)
                self.assertIn("Nhập cảnh đã tải",production_progress_text(report))
                self.assertNotIn(str(folder),production_progress_text(report))
                other=folder/"CreativeStudio-0000000000";other.mkdir()
                begin_scene_batch(other,plan,[2]);(other/"shot-002.mp4").write_bytes(b"alternative");record_scene_download(other,plan,2)
                ambiguous=production_progress(state,folder=folder)
                self.assertEqual(ambiguous["next_action"],"scene-review")
                self.assertIsNone(ambiguous["recovery"]["batch_hint"])
                self.assertEqual(ambiguous["recovery"]["batch_count"],2)
                # Select one explicitly; after import, identical redo clip is review work only.
                jobs=prepare_numbered_import(plan,state["sceneProgress"],folder,batch)["jobs"]
                outcome=import_numbered_batch(jobs,verify=lambda _:None)
                self.assertEqual([x["number"] for x in outcome["completed"]],[2,3])
                review=production_progress(state,folder=folder)
                self.assertEqual(review["next_action"],"scene-review")
                self.assertEqual(review["recovery"]["already"],[2])
                again=prepare_numbered_import(plan,state["sceneProgress"],folder,batch)
                self.assertFalse(again["jobs"]);self.assertIn(2,again["skipped"]["notNeeded"])
                self.assertEqual((folder/"shot-002.mp4").read_bytes(),b"replacement")

    def test_production_progress_stale_batch_is_not_a_generation_instruction(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import begin_scene_batch,record_scene_download,progress_value
        from planning_workspace import SOURCES
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=2,sceneProgress=progress_value(plan,[],{}))
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve()
            batch=folder/"CreativeStudio-1234567890";batch.mkdir()
            begin_scene_batch(batch,plan,[1])
            waiting=production_progress(state,folder=folder)
            self.assertEqual(waiting["next_action"],"scene-review")
            self.assertEqual(waiting["recovery"]["awaiting"],[1])
            self.assertEqual(production_progress(state,folder=batch)["next_action"],"scene-review")
            video=batch/"shot-001.mp4";video.write_bytes(b"good");record_scene_download(batch,plan,1)
            video.write_bytes(b"changed")
            report=production_progress(state,folder=folder)
            self.assertEqual(report["next_action"],"scene-review")
            self.assertTrue(report["recovery"]["uncertain"])
            self.assertIn("kiểm tra thủ công",production_progress_text(report))
            self.assertEqual(production_progress(state,folder=batch)["next_action"],"scene-review")
            # A different valid plan journal is not a candidate for this plan.
            revised=copy.deepcopy(plan);revised["shots"][0]["prompt"]+=" revision"
            different={**state,"plan":revised,"sceneProgress":progress_value(revised,[],{})}
            self.assertEqual(production_progress(different,folder=folder)["next_action"],"comfy-pending")

    def test_production_progress_routes_acknowledged_batch_and_unsubmitted_scenes(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import (begin_scene_batch,record_scene_intent,record_scene_ack,record_scene_download,
                                    progress_value,generation_selection,guard_recommended_generation)
        from planning_workspace import SOURCES
        plan=validate_plan({"shots":[SHOT]*3},3,"9:16","romance")
        state=self.draft(count=3,plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=2,
                         sceneProgress=progress_value(plan,[],{}))
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();bid="a"*32;batch=base/("CreativeStudio-"+bid[:10]);batch.mkdir()
            begin_scene_batch(batch,plan,[1,2],batch_id=bid,save_node="3")
            selection=generation_selection(plan,state["sceneProgress"],base)
            with patch("comfy_bridge.json_request",side_effect=AssertionError("Progress is offline")),patch("comfy_bridge.generate_batch",side_effect=AssertionError("Must not generate")):
                before=production_progress(state,folder=base)
                self.assertEqual(before["next_action"],"comfy-pending")
                self.assertEqual(before["recovery"]["unsubmitted"],[1,2])
                self.assertEqual(guard_recommended_generation(plan,state["sceneProgress"],selection),selection)
                record_scene_intent(batch,plan,1);record_scene_ack(batch,plan,1,"job-1")
                for target in (base,batch):
                    report=production_progress(state,folder=target)
                    self.assertEqual(report["next_action"],"job-recover")
                    self.assertEqual(report["recovery"]["job_numbers"],[1])
                    self.assertEqual(report["recovery"]["job_hint"],batch)
                    self.assertEqual(report["recovery"]["awaiting"],[1])
                    self.assertEqual(report["recovery"]["unsubmitted"],[2])
                    self.assertIn("Khôi phục tác vụ ComfyUI",production_progress_text(report))
                with self.assertRaisesRegex(ValueError,"phục hồi"):
                    guard_recommended_generation(plan,state["sceneProgress"],selection)
                (batch/"shot-001.mp4").write_bytes(b"recovered")
                record_scene_download(batch,plan,1)
                self.assertEqual(production_progress(state,folder=base)["next_action"],"batch-recover")
                root=production_progress(state,folder=batch)
                self.assertEqual(root["next_action"],"comfy-pending")
                self.assertEqual(root["pending"],[2,3])
                # A second batch with an unresolved POST blocks fresh generation.
                second_id="b"*32;second=base/("CreativeStudio-"+second_id[:10]);second.mkdir()
                begin_scene_batch(second,plan,[2],batch_id=second_id,save_node="3")
                record_scene_intent(second,plan,2)
                (base/"shot-001.mp4").write_bytes(b"recovered")
                ambiguous=production_progress(state,folder=base)
                self.assertEqual(ambiguous["next_action"],"scene-review")
                self.assertEqual(ambiguous["recovery"]["awaiting"],[2])
                self.assertIsNone(ambiguous["recovery"]["job_hint"])
                record_scene_ack(second,plan,2,"job-2")
                self.assertEqual(production_progress(state,folder=base)["recovery"]["job_hint"],second)
                third_id="c"*32;third=base/("CreativeStudio-"+third_id[:10]);third.mkdir()
                begin_scene_batch(third,plan,[3],batch_id=third_id,save_node="3")
                record_scene_intent(third,plan,3);record_scene_ack(third,plan,3,"job-3")
                multiple=production_progress(state,folder=base)
                self.assertEqual(multiple["next_action"],"scene-review")
                self.assertEqual(multiple["recovery"]["job_count"],2)
                self.assertIsNone(multiple["recovery"]["job_hint"])
                # Corrupt acknowledgement fails closed, not a new job suggestion.
                from scene_progress import SCENE_BATCH_FOLDER
                (third/SCENE_BATCH_FOLDER/"ack-003.json").write_text("{}",encoding="utf-8")
                self.assertTrue(production_progress(state,folder=base)["recovery"]["uncertain"])

    def test_progress_failed_attempt_needs_fresh_verification_before_retry(self):
        from quality_check import production_progress,production_progress_text
        from scene_progress import (begin_scene_batch,record_scene_intent,record_scene_ack,record_scene_failure,
                                    progress_value,generation_selection,guard_recommended_generation)
        from planning_workspace import SOURCES
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(plan=plan,skillId="romance",source=SOURCES[1],schemaVersion=2,
                         sceneProgress=progress_value(plan,[],{}))
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();bid="f"*32;batch=base/("CreativeStudio-"+bid[:10]);batch.mkdir()
            begin_scene_batch(batch,plan,[1],batch_id=bid,save_node="3")
            record_scene_intent(batch,plan,1);record_scene_ack(batch,plan,1,"job-1")
            record_scene_failure(batch,plan,1,"job-1")
            with patch("comfy_bridge.json_request",side_effect=AssertionError("Progress stays offline")):
                report=production_progress(state,folder=base)
            self.assertEqual(report["next_action"],"comfy-pending")
            self.assertEqual(report["recovery"]["failed"],[1])
            self.assertEqual(report["recovery"]["awaiting"],[])
            self.assertIn("đã ghi lỗi",production_progress_text(report))
            self.assertNotIn("job-1",production_progress_text(report))
            selection=generation_selection(plan,state["sceneProgress"],base)
            with self.assertRaisesRegex(ValueError,"xác minh lại lỗi"):
                guard_recommended_generation(plan,state["sceneProgress"],selection)
            with self.assertRaisesRegex(ValueError,"Chưa xác minh"):
                guard_recommended_generation(plan,state["sceneProgress"],selection,verify_failed=lambda _:False)
            checked=[]
            def verify(refs):checked.extend(refs);return True
            self.assertEqual(guard_recommended_generation(plan,state["sceneProgress"],selection,verify_failed=verify),selection)
            self.assertEqual(checked,[(batch,1,"job-1")])
            # Another unresolved attempt on the same scene takes priority over an old failure.
            second_id="e"*32;other=base/("CreativeStudio-"+second_id[:10])
            def changed(refs):
                other.mkdir();begin_scene_batch(other,plan,[1],batch_id=second_id,save_node="3")
                record_scene_intent(other,plan,1);record_scene_ack(other,plan,1,"job-2");return True
            with self.assertRaisesRegex(ValueError,"thay đổi"):
                guard_recommended_generation(plan,state["sceneProgress"],selection,verify_failed=changed)
            report=production_progress(state,folder=base)
            self.assertEqual(report["next_action"],"job-recover")
            self.assertEqual(report["recovery"]["failed"],[])
            self.assertEqual(report["recovery"]["awaiting"],[1])
            self.assertEqual(report["recovery"]["job_hint"],other)

    def test_recommended_generation_checks_selection_again_after_recovery_scan(self):
        from scene_progress import (generation_selection,guard_recommended_generation,
                                    empty_scene_recovery,new_progress)
        import threading
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=new_progress(plan)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve();selection=generation_selection(plan,state,folder)
            def changed(*args,**kwargs):
                (folder/"shot-001.mp4").write_bytes(b"arrived while scanning")
                return empty_scene_recovery()
            with patch("scene_progress.discover_scene_recovery",side_effect=changed),self.assertRaisesRegex(ValueError,"thay đổi"):
                guard_recommended_generation(plan,state,selection)
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):guard_recommended_generation(plan,state,selection,cancel)

    def test_production_progress_old_export_never_proves_current_project_and_cancel(self):
        from quality_check import production_progress,production_progress_text
        from production_memory import make_movie_receipt,snapshot
        import threading
        state=self.draft()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"old.mp4";path.write_bytes(b"old")
            receipt=make_movie_receipt(path,snapshot("9:16",0,True,None,{},None,25,100,25))
            result=production_progress(state,receipt=receipt)
            step=next(r for r in result["steps"] if r["stage"]=="Xuất MP4")
            self.assertEqual(step["status"],"unknown")
            self.assertIn("Chưa xác nhận thuộc kế hoạch hiện tại",step["detail"])
            path.unlink()
            self.assertIn("không còn tệp",production_progress_text(production_progress(state,receipt=receipt)))
            self.assertEqual(production_progress(state,folder=Path(d)/"missing")["next_action"],"scan")
        cancel=threading.Event();cancel.set()
        with self.assertRaises(RuntimeError):production_progress(state,cancelled=cancel)

    def test_existing_clips_without_idea_or_AI_are_valid_route(self):
        from quality_check import audit_planning
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for i in (1,2):(folder/f"shot-{i:03}.mp4").write_bytes(b"fixture")
            with patch("production_planner.local_request",side_effect=AssertionError("network not allowed")):
                report=audit_planning(self.draft(),source_path=folder)
            self.assertNotIn("error",self.codes(report).values())
            self.assertIn("plan_optional",self.codes(report))
            self.assertIn("source_files_ok",self.codes(report))
            self.assertIn("chưa xác minh",report.text())
            self.assertEqual((folder/"shot-001.mp4").read_bytes(),b"fixture")
            (folder/"shot-002.mp4").unlink()
            self.assertEqual(self.codes(audit_planning(self.draft(),source_path=folder))["source_invalid"],"error")

    def test_saved_plan_is_effective_source_count_and_mismatch_warned(self):
        from quality_check import audit_planning
        from planning_workspace import plan_settings_mismatch
        plan=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
        state=self.draft(count=3,ratio="16:9",skillId="general",plan=plan)
        before=copy.deepcopy(state)
        self.assertTrue(plan_settings_mismatch(plan,3,"16:9","general"))
        self.assertFalse(plan_settings_mismatch(plan,2,"9:16",None))
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for i in (1,2):(folder/f"shot-{i:03}.mp4").write_bytes(b"x")
            report=audit_planning(state,source_path=folder)
            codes=self.codes(report)
            self.assertEqual(codes["planning_mismatch"],"warning")
            self.assertIn("duplicate",codes)
            self.assertIn("source_files_ok",codes)
            self.assertEqual(state,before)

    def test_comfy_requires_plan_and_workflow_is_only_static(self):
        from quality_check import audit_planning
        from planning_workspace import SOURCES
        from test_comfy import GRAPH
        state=self.draft(source=SOURCES[1],idea="Ý tưởng")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"workflow.json";path.write_text(json.dumps(GRAPH),encoding="utf-8")
            with patch("comfy_bridge.json_request",side_effect=AssertionError("network not allowed")):
                report=audit_planning(state,source_path=path,model_selected=True,local_confirmed=True)
                codes=self.codes(report)
                self.assertEqual(codes["plan_required"],"error")
                self.assertIn("source_workflow_ok",codes)
                self.assertIn("ai_selected",codes)
                self.assertIn("chưa kiểm tra máy chủ",report.text())
                state["plan"]=validate_plan({"shots":[SHOT,SHOT]},2,"9:16","romance")
                self.assertNotIn("plan_required",self.codes(audit_planning(state,source_path=path)))
                path.write_text('{"1":{"class_type":"PaidAPINode","inputs":{}}}',encoding="utf-8")
                self.assertEqual(self.codes(audit_planning(state,source_path=path))["source_invalid"],"error")

    def test_optional_context_and_cancel(self):
        import threading
        from quality_check import audit_planning
        from production_memory import snapshot
        from style_profiles import suggest_style
        value=self.draft(skillId="romance",style=suggest_style("general"),styleSkill="music-video",
                         experience=snapshot("16:9",0,True,None,{},None,25,100,25))
        codes=self.codes(audit_planning(value))
        self.assertEqual(codes["style_skill"],"warning")
        self.assertEqual(codes["experience_mismatch"],"warning")
        self.assertIn("source_unchecked",codes)
        self.assertEqual(self.codes(audit_planning({}))["planning_invalid"],"error")
        cancel=threading.Event();cancel.set()
        with self.assertRaises(RuntimeError):audit_planning(value,cancelled=cancel)

class SceneProgressTests(unittest.TestCase):
    def plan(self):
        return validate_plan({"shots":[SHOT,SHOT,SHOT,SHOT,SHOT]},5,"9:16","romance")

    def test_generation_selection_only_missing_or_redo_and_no_conflicts(self):
        from scene_progress import generation_selection,progress_value
        plan=validate_plan({"shots":[SHOT]*6},6,"9:16","romance")
        state=progress_value(plan,[2,3,4],{1:"a"*64})
        before=copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for name in ("shot-001.mp4","shot-002.mp4","shot-003.mp4","shot-003.mov","shot-006.mp4","shot-007.mp4"):
                (folder/name).write_bytes(b"fixture")
            (folder/"shot-004.mp4").touch()
            selected=generation_selection(plan,state,folder)
            self.assertEqual(selected["selected"],[2,5])
            self.assertEqual(selected["conflicts"],[3,4])
            self.assertEqual(selected["extra"],1)
            self.assertEqual(selected["redo"],[2,3,4])
            self.assertEqual(state,before)
            (folder/"shot-005.mp4").write_bytes(b"new")
            self.assertNotEqual(generation_selection(plan,state,folder),selected)
            self.assertEqual(generation_selection(plan,state,folder)["selected"],[2])

    def test_pending_batch_handoff_keeps_exact_child_and_both_actions(self):
        from scene_progress import begin_scene_batch,pending_batch_handoff,record_scene_download,record_scene_intent,record_scene_ack
        plan=self.plan()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"main";folder.mkdir()
            bid="a"*32;batch=folder/("CreativeStudio-"+bid[:10]);batch.mkdir()
            begin_scene_batch(batch,plan,[2,4],batch_id=bid,save_node="3")
            record_scene_intent(batch,plan,2);record_scene_ack(batch,plan,2,"job-2")
            record_scene_intent(batch,plan,4);record_scene_ack(batch,plan,4,"job-4")
            self.assertEqual(pending_batch_handoff(plan,folder,batch,[],selected=[2,4],interrupted=True),
                {"folder":folder,"batch_hint":None,"job_hint":batch})
            (batch/"shot-002.mp4").write_bytes(b"fixture");record_scene_download(batch,plan,2)
            self.assertEqual(pending_batch_handoff(plan,folder,batch,[2],selected=[2,4],interrupted=True),
                {"folder":folder,"batch_hint":batch,"job_hint":batch})
            for invalid in ([2],[3,4],[2,2],[True,4]):
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                    pending_batch_handoff(plan,folder,batch,invalid)
            with self.assertRaises(ValueError):pending_batch_handoff(plan,folder,batch,[2],selected=[1,2],interrupted=True)
            (batch/"shot-004.mp4").write_bytes(b"fixture");record_scene_download(batch,plan,4)
            self.assertEqual(pending_batch_handoff(plan,folder,batch,[2,4]),
                {"folder":folder,"batch_hint":batch,"job_hint":None})
            other=base/"other";other.mkdir()
            with self.assertRaises(ValueError):pending_batch_handoff(plan,other,batch,[2,4])
            with self.assertRaises(ValueError):pending_batch_handoff(plan,batch,batch,[2,4])

    def test_suggested_import_refuses_missing_journal_without_manual_fallback(self):
        from scene_progress import begin_scene_batch,record_scene_download,prepare_numbered_import,new_progress,SCENE_BATCH_FOLDER
        plan=self.plan();state=new_progress(plan)
        with tempfile.TemporaryDirectory() as d:
            target=Path(d).resolve();batch=target/"CreativeStudio-bbbbbbbbbb";batch.mkdir()
            begin_scene_batch(batch,plan,[2])
            clip=batch/"shot-002.mp4";clip.write_bytes(b"new")
            record_scene_download(batch,plan,2)
            self.assertEqual([x.number for x in prepare_numbered_import(plan,state,target,batch,require_batch=True)["jobs"]],[2])
            import shutil
            shutil.rmtree(batch/SCENE_BATCH_FOLDER)
            with self.assertRaisesRegex(ValueError,"Thiếu nhật ký"):
                prepare_numbered_import(plan,state,target,batch,require_batch=True)
            # A deliberately chosen manual input remains possible. Nothing is copied yet.
            self.assertEqual([x.number for x in prepare_numbered_import(plan,state,target,batch)["jobs"]],[2])
            self.assertFalse((target/"shot-002.mp4").exists());self.assertEqual(clip.read_bytes(),b"new")
            with self.assertRaises(ValueError):prepare_numbered_import(plan,state,target,batch,require_batch="yes")
            link=target/"linked"
            try:link.symlink_to(batch,target_is_directory=True)
            except OSError:return  # Windows CI may not permit creating symlinks.
            with self.assertRaises(ValueError):prepare_numbered_import(plan,state,target,link,require_batch=True)

    def test_numbered_batch_import_keeps_approved_and_archives_replaced(self):
        from scene_progress import prepare_numbered_import,import_numbered_batch,progress_value
        plan=self.plan();state=progress_value(plan,[2,4,5],{1:"a"*64})
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"clips";dest.mkdir();source=dest/"new";source.mkdir()
            for name,data in (("shot-001.mp4",b"approved"),("shot-002.mp4",b"old"),("shot-004.mp4",b"a"),("shot-004.mov",b"b")):
                (dest/name).write_bytes(data)
            for name,data in (("shot-001.mp4",b"ignored"),("shot-002.mov",b"replacement"),("shot-003.mp4",b"missing"),("shot-004.mp4",b"conflict"),("shot-006.mp4",b"extra")):
                (source/name).write_bytes(data)
            before={p.name:p.read_bytes() for p in source.iterdir()}
            proposal=prepare_numbered_import(plan,state,dest,source)
            self.assertEqual([x.number for x in proposal["jobs"]],[2,3])
            self.assertEqual(proposal["skipped"],{"conflict":[4],"notNeeded":[1],"noSource":[5],"unavailable":[]})
            self.assertEqual(proposal["extra"],1)
            outcome=import_numbered_batch(proposal["jobs"],verify=lambda _:None)
            self.assertEqual([x["number"] for x in outcome["completed"]],[2,3])
            self.assertFalse(outcome["remaining"]);self.assertIsNone(outcome["failure"])
            self.assertEqual((dest/"shot-001.mp4").read_bytes(),b"approved")
            self.assertEqual((dest/"shot-002.mov").read_bytes(),b"replacement")
            self.assertEqual(outcome["completed"][0]["backup"].read_bytes(),b"old")
            self.assertEqual((dest/"shot-003.mp4").read_bytes(),b"missing")
            self.assertEqual({p.name:p.read_bytes() for p in source.iterdir()},before)
            with self.assertRaises(ValueError):prepare_numbered_import(plan,state,dest,dest)

    def test_scene_batch_import_requires_matching_plan_and_download_bytes(self):
        import os,threading,copy
        from scene_progress import (begin_scene_batch,record_scene_download,inspect_scene_batch,prepare_numbered_import,
                                    import_numbered_batch,new_progress,SCENE_BATCH_FOLDER)
        plan=self.plan();state=new_progress(plan)
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();dest=base/"clips";dest.mkdir();source=base/"new";source.mkdir()
            begin_scene_batch(source,plan,[1,2,3,4])
            with self.assertRaises(FileExistsError):begin_scene_batch(source,plan,[1,2,3,4])
            a=source/"shot-001.mp4";a.write_bytes(b"first")
            b=source/"shot-002.mp4";b.write_bytes(b"second")
            c=source/"shot-003.mp4";c.write_bytes(b"third")
            record_scene_download(source,plan,1);record_scene_download(source,plan,2)
            with self.assertRaises(FileExistsError):record_scene_download(source,plan,1)
            b.write_bytes(b"edited")
            status=inspect_scene_batch(source,plan)
            self.assertEqual(list(status["verified"]),[1]);self.assertEqual(status["stale"],[2])
            self.assertEqual(status["unrecorded"],[3]);self.assertEqual(status["pending"],[4])
            proposed=prepare_numbered_import(plan,state,dest,source)
            self.assertEqual([job.number for job in proposed["jobs"]],[1])
            self.assertEqual(proposed["skipped"]["unavailable"],[2,3])
            before=a.stat();a.write_bytes(b"other");os.utime(a,ns=(before.st_atime_ns,before.st_mtime_ns))
            failed=import_numbered_batch(proposed["jobs"],verify=self.fail)
            self.assertFalse(failed["completed"]);self.assertEqual(failed["remaining"],[1])
            self.assertFalse(list(dest.iterdir()))
            a.write_bytes(b"first")
            proposed=prepare_numbered_import(plan,state,dest,source)
            completed=import_numbered_batch(proposed["jobs"],verify=lambda _:None)
            self.assertEqual([row["number"] for row in completed["completed"]],[1])
            self.assertEqual((dest/a.name).read_bytes(),b"first")
            self.assertEqual(a.read_bytes(),b"first")
            changed=copy.deepcopy(plan);changed["shots"][0]["prompt"]+=" revised"
            with self.assertRaisesRegex(ValueError,"không khớp"):prepare_numbered_import(changed,new_progress(changed),dest,source)
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):inspect_scene_batch(source,plan,cancel)
            (source/SCENE_BATCH_FOLDER/"shot-001.json").write_text("broken",encoding="utf-8")
            self.assertEqual(inspect_scene_batch(source,plan)["stale"],[1,2])

    def test_numbered_batch_partial_failure_and_cancel_preserve_sources(self):
        from scene_progress import prepare_numbered_import,import_numbered_batch,new_progress
        import threading
        plan=self.plan();state=new_progress(plan)
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"clips";dest.mkdir();source=base/"new";source.mkdir()
            for i in range(1,4):(source/f"shot-{i:03}.mp4").write_bytes(str(i).encode())
            jobs=prepare_numbered_import(plan,state,dest,source)["jobs"]
            def fail_second(path):
                if path.name=="shot-002.mp4":raise ValueError("decode failure")
            result=import_numbered_batch(jobs,verify=fail_second)
            self.assertEqual([x["number"] for x in result["completed"]],[1])
            self.assertEqual(result["remaining"],[2,3]);self.assertEqual(result["failure"]["number"],2)
            self.assertEqual([p.name for p in dest.iterdir()],["shot-001.mp4"])
            retry=prepare_numbered_import(plan,state,dest,source)["jobs"]
            cancel=threading.Event()
            def stop(path):cancel.set()
            result=import_numbered_batch(retry,cancelled=cancel,verify=stop)
            self.assertTrue(result["cancelled"]);self.assertEqual(result["completed"],[])
            self.assertEqual(result["remaining"],[2,3]);self.assertFalse((dest/"shot-002.mp4").exists())
            self.assertEqual((source/"shot-002.mp4").read_bytes(),b"2")

    def test_numbered_batch_revalidates_all_before_first_write(self):
        from scene_progress import prepare_numbered_import,import_numbered_batch,new_progress
        plan=self.plan()
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"clips";dest.mkdir();source=base/"new";source.mkdir()
            (source/"shot-001.mp4").write_bytes(b"first")
            b=source/"shot-002.mp4";b.write_bytes(b"second")
            jobs=prepare_numbered_import(plan,new_progress(plan),dest,source)["jobs"]
            b.write_bytes(b"second changed")
            result=import_numbered_batch(jobs,verify=self.fail)
            self.assertEqual(result["completed"],[]);self.assertEqual(result["failure"]["number"],2)
            self.assertEqual(result["remaining"],[1,2]);self.assertEqual(list(dest.iterdir()),[])

    def test_assembly_review_distinguishes_saved_approval_stale_redo_unreviewed(self):
        import hashlib,os
        from scene_progress import review_existing_assembly,assembly_review_summary,progress_value
        plan=self.plan()
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for i in range(1,6):(folder/f"shot-{i:03}.mp4").write_bytes(f"clip{i}".encode())
            state=progress_value(plan,[3],{1:hashlib.sha256(b"clip1").hexdigest(),2:"a"*64})
            before=copy.deepcopy(state)
            review=review_existing_assembly(plan,state,folder)
            self.assertEqual(review["approved"],(1,));self.assertEqual(review["stale"],(2,))
            self.assertEqual(review["redo"],(3,));self.assertEqual(review["unreviewed"],(4,5))
            self.assertEqual(state,before);self.assertEqual(len(review["files"]),5)
            self.assertEqual(review["hashes"],tuple((i,hashlib.sha256(f"clip{i}".encode()).hexdigest()) for i in range(1,6)))
            self.assertIn("Dấu duyệt không còn khớp: 2",assembly_review_summary(review))
            unreviewed=folder/"shot-005.mp4";st=unreviewed.stat()
            unreviewed.write_bytes(b"clipY");os.utime(unreviewed,ns=(st.st_atime_ns,st.st_mtime_ns))
            changed_unreviewed=review_existing_assembly(plan,state,folder)
            self.assertEqual(changed_unreviewed["files"],review["files"])
            self.assertEqual(changed_unreviewed["approved"],review["approved"])
            self.assertEqual(changed_unreviewed["unreviewed"],review["unreviewed"])
            self.assertNotEqual(changed_unreviewed["hashes"],review["hashes"])
            clip=folder/"shot-001.mp4";stat=clip.stat();clip.write_bytes(b"clipX")
            os.utime(clip,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            changed=review_existing_assembly(plan,state,folder)
            self.assertEqual(changed["approved"],());self.assertEqual(changed["stale"],(1,2))
            self.assertNotEqual(review,changed)
            (folder/"shot-004.mp4").unlink()
            with self.assertRaises(ValueError):review_existing_assembly(plan,state,folder)

    def test_assembly_review_cancellation_or_duplicate_never_reports_ready(self):
        import threading
        from scene_progress import review_existing_assembly,new_progress
        plan=self.plan()
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for i in range(1,6):(folder/f"shot-{i:03}.mp4").write_bytes(b"fixture")
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):review_existing_assembly(plan,new_progress(plan),folder,cancel)
            (folder/"shot-002.mov").write_bytes(b"duplicate")
            with self.assertRaises(ValueError):review_existing_assembly(plan,new_progress(plan),folder)

    def test_explicit_redo_targets_only_selected_scene_and_never_restores_approval(self):
        from scene_progress import set_redo,progress_value,approval_map
        plan=self.plan()
        original=progress_value(plan,[5],{1:"a"*64,2:"b"*64,3:"c"*64})
        initial=copy.deepcopy(original)
        marked=set_redo(plan,original,[2])
        self.assertEqual(marked["redo"],[2,5])
        self.assertEqual(approval_map(marked),{1:"a"*64,3:"c"*64})
        self.assertEqual(original,initial)
        # Repeated marks are safe; undo clears only the flag and does not approve.
        self.assertEqual(set_redo(plan,marked,[2]),marked)
        cleared=set_redo(plan,marked,[2],remove=True)
        self.assertEqual(cleared["redo"],[5])
        self.assertEqual(approval_map(cleared),{1:"a"*64,3:"c"*64})
        for invalid in ([True],[0],[6],[2,"3"]):
            with self.assertRaises(ValueError):set_redo(plan,original,invalid)
        self.assertEqual(set_redo(plan,original,[2,3])["redo"],[2,3,5])

    def test_clip_history_restore_is_per_scene_and_keeps_all_versions(self):
        from scene_progress import prepare_clip_import,import_scene_clip,list_scene_backups,prepare_backup_restore
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            first=folder/"shot-002.mp4";first.write_bytes(b"first")
            source=base/"Flow new.mov";source.write_bytes(b"second")
            target,archive=import_scene_clip(prepare_clip_import(folder,3,2,source),verify=lambda _:None)
            versions=list_scene_backups(folder,3,2)
            self.assertEqual(len(versions),1);self.assertEqual(versions[0].path,archive)
            self.assertEqual(list_scene_backups(folder,3,1),[])
            with self.assertRaises(ValueError):prepare_backup_restore(folder,3,1,versions[0])
            restored,second_archive=import_scene_clip(prepare_backup_restore(folder,3,2,versions[0]),verify=lambda _:None)
            self.assertEqual(restored.read_bytes(),b"first");self.assertFalse(target.exists())
            self.assertEqual(archive.read_bytes(),b"first");self.assertEqual(second_archive.read_bytes(),b"second")
            self.assertEqual({x.path for x in list_scene_backups(folder,3,2)},{archive,second_archive})
            self.assertEqual(source.read_bytes(),b"second")

    def test_clip_history_ignores_invalid_conflicting_or_wrong_scene_archives(self):
        from scene_progress import list_scene_backups,validate_scene_backup,prepare_backup_restore
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d).resolve()
            def make(name,files):
                p=folder/name;p.mkdir()
                for filename,content in files.items():(p/filename).write_bytes(content)
                return p
            good=make("creative-studio-backup-001-good",{"shot-001.mp4":b"good"})
            make("creative-studio-backup-001-wrong",{"shot-002.mp4":b"wrong"})
            make("creative-studio-backup-001-conflict",{"shot-001.mp4":b"one","shot-001.mov":b"two"})
            make("creative-studio-backup-001-empty",{"shot-001.mp4":b""})
            make("creative-studio-backup-002-valid",{"shot-002.mp4":b"other"})
            make("not-a-backup",{"shot-001.mp4":b"fake"})
            try:(folder/"creative-studio-backup-001-link").symlink_to(good,target_is_directory=True)
            except OSError:pass # Windows may not grant symlink creation.
            backups=list_scene_backups(folder,2,1)
            self.assertEqual(len(backups),1)
            self.assertEqual(validate_scene_backup(folder,2,1,backups[0]),good/"shot-001.mp4")
            (good/"shot-001.mp4").write_bytes(b"changed")
            with self.assertRaises(ValueError):prepare_backup_restore(folder,2,1,backups[0])
            current=list_scene_backups(folder,2,1)[0]
            self.assertEqual(prepare_backup_restore(folder,2,1,current).source,good/"shot-001.mp4")

    def test_import_missing_and_replace_clip_keeps_backup_and_download(self):
        from scene_progress import prepare_clip_import,import_scene_clip
        from production_planner import scan_scene_clips,scene_file_status
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"Dự án";folder.mkdir()
            source=base/"Flow coffee.mp4";source.write_bytes(b"first")
            target,backup=import_scene_clip(prepare_clip_import(folder,3,2,source),verify=lambda p:self.assertEqual(p.read_bytes(),b"first"))
            self.assertEqual(target,folder/"shot-002.mp4");self.assertIsNone(backup)
            source2=base/"Flow new.mov";source2.write_bytes(b"second")
            target2,backup=import_scene_clip(prepare_clip_import(folder,3,2,source2),verify=lambda p:self.assertEqual(p.read_bytes(),b"second"))
            self.assertEqual(target2,folder/"shot-002.mov")
            self.assertEqual(backup.read_bytes(),b"first");self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(),b"first");self.assertEqual(source2.read_bytes(),b"second")
            self.assertEqual(scan_scene_clips(folder,3)["rows"][2]["files"],[target2])
            self.assertEqual(scene_file_status(scan_scene_clips(folder,3)["rows"][2]),"present")
            with self.assertRaises(ValueError):prepare_clip_import(folder,3,1,target2)

    def test_import_invalid_duplicate_changed_or_cancelled_never_replaces(self):
        import threading
        from scene_progress import prepare_clip_import,import_scene_clip
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            old=folder/"shot-001.mp4";old.write_bytes(b"old")
            source=base/"flow.mp4";source.write_bytes(b"new")
            prepared=prepare_clip_import(folder,2,1,source)
            def invalid(_):raise ValueError("decode failed")
            with self.assertRaises(ValueError):import_scene_clip(prepared,verify=invalid)
            cancel=threading.Event()
            def stop(_):cancel.set()
            with self.assertRaises(RuntimeError):import_scene_clip(prepared,cancelled=cancel,verify=stop)
            self.assertEqual(old.read_bytes(),b"old")
            self.assertEqual(list(folder.iterdir()),[old])
            old.write_bytes(b"changed externally")
            with self.assertRaises(ValueError):import_scene_clip(prepared,verify=self.fail)
            source2=folder/"shot-001.mov";source2.write_bytes(b"duplicate")
            with self.assertRaises(ValueError):prepare_clip_import(folder,2,1,source)
            self.assertEqual(old.read_bytes(),b"changed externally");self.assertEqual(source2.read_bytes(),b"duplicate")

    def test_import_publication_failure_restores_old_and_retains_backup(self):
        from scene_progress import prepare_clip_import,import_scene_clip
        from creative_studio_lite import publish_exclusive
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            old=folder/"shot-001.mp4";old.write_bytes(b"old")
            source=base/"flow.mov";source.write_bytes(b"new")
            prepared=prepare_clip_import(folder,2,1,source)
            def fail_staged(src,dst):
                if src.parent.name.startswith(".creative-studio-import-"):raise OSError("simulated publication failure")
                return publish_exclusive(src,dst)
            with patch("creative_studio_lite.publish_exclusive",side_effect=fail_staged):
                with self.assertRaisesRegex(RuntimeError,"khôi phục clip cũ"):import_scene_clip(prepared,verify=lambda _:None)
            self.assertEqual(old.read_bytes(),b"old");self.assertEqual(source.read_bytes(),b"new")
            self.assertFalse(prepared.target.exists())
            backups=list(folder.glob("creative-studio-backup-001-*/shot-001.mp4"))
            self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),b"old")

    def test_partial_scan_keeps_all_conflicts_and_no_file_changes(self):
        from production_planner import scan_scene_clips,scene_file_status
        from scene_progress import pending_numbers
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            names={"shot-001.mp4.mp4":b"valid","shot-003.mp4":b"a","shot-003.mov":b"b",
                   "shot-004.mp4":b"","shot-005.mp4":b"valid","shot-009.mp4":b"extra","other.mp4":b"ignore"}
            for name,data in names.items():(folder/name).write_bytes(data)
            inv=scan_scene_clips(folder,5)
            self.assertEqual([scene_file_status(r) for r in inv["rows"].values()],["present","missing","duplicate","invalid","present"])
            self.assertEqual([p.name for p in inv["extra"]],["shot-009.mp4"])
            self.assertEqual(pending_numbers(inv,[5]),[2,5])
            self.assertEqual(pending_numbers(None,[5]),[5])
            with self.assertRaises(ValueError):find_scene_clips(folder,5)
            self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()},names)

    def test_scene_filters_keep_scene_numbers_and_redo_independent(self):
        from production_planner import scan_scene_clips
        from scene_progress import visible_scene_numbers
        plan=self.plan();redo=[5]
        self.assertEqual(visible_scene_numbers(plan,None,redo,"all"),[1,2,3,4,5])
        self.assertEqual(visible_scene_numbers(plan,None,redo,"pending"),[5])
        self.assertEqual(visible_scene_numbers(plan,None,redo,"conflicts"),[])
        self.assertEqual(visible_scene_numbers(plan,None,redo,"present"),[])
        self.assertEqual(visible_scene_numbers(plan,None,redo,"review"),[])
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            for name,data in {"shot-001.mp4":b"a","shot-003.mp4":b"a","shot-003.mov":b"b",
                              "shot-004.mp4":b"","shot-005.mp4":b"a"}.items():
                (folder/name).write_bytes(data)
            inv=scan_scene_clips(folder,5)
            for mode,want in (("all",[1,2,3,4,5]),("pending",[2,5]),("conflicts",[3,4]),
                              ("redo",[5]),("present",[1,5])):
                with self.subTest(mode=mode):
                    self.assertEqual(visible_scene_numbers(plan,inv,redo,mode),want)
            self.assertEqual(visible_scene_numbers(plan,inv,redo,"review"),[1,5])
            self.assertEqual(visible_scene_numbers(plan,inv,redo,"review",approved={1,5}),[5])
            self.assertEqual(visible_scene_numbers(plan,inv,redo,"review",approved={1}),[5])
            (folder/"shot-002.mp4").write_bytes(b"new")
            self.assertEqual(visible_scene_numbers(plan,scan_scene_clips(folder,5),redo,"pending"),[5])
            self.assertEqual(visible_scene_numbers(plan,scan_scene_clips(folder,5),redo,"review",approved={1}),[2,5])
            self.assertEqual(redo,[5])
        with self.assertRaises(ValueError):visible_scene_numbers(plan,None,redo,"wrong")

    def test_subset_prompt_preserves_scene_names_and_order(self):
        plan=self.plan();skill=next(s for s in load_skills() if s["id"]=="romance")
        text=prompt_pack(plan,skill,scene_numbers=[5,2,2])
        self.assertIn("shot-002.mp4",text);self.assertIn("shot-005.mp4",text)
        self.assertLess(text.index("shot-002.mp4"),text.index("shot-005.mp4"))
        self.assertNotIn("shot-001.mp4",text)
        self.assertEqual(text.count("=== CẢNH"),2)
        for bad in ([],[True],[6],"2"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):prompt_pack(plan,skill,scene_numbers=bad)

    def test_redo_flags_bind_to_exact_storyboard(self):
        from scene_progress import new_progress,validate_progress,sync_progress
        plan=self.plan();state={**new_progress(plan),"redo":[5,2]}
        self.assertEqual(validate_progress(state,plan)["redo"],[2,5])
        changed=copy.deepcopy(plan);changed["shots"][0]["prompt"]="Different scene"
        self.assertEqual(sync_progress(state,changed)["redo"],[])
        with self.assertRaises(ValueError):validate_progress(state,changed)
        for bad in ([True],[0],[6],[2,2]):
            with self.assertRaises(ValueError):validate_progress({**state,"redo":bad},plan)
        self.assertIsNone(sync_progress(state,None))

    def test_single_scene_edit_preserves_other_scenes_and_flags(self):
        from scene_progress import edit_scene,new_progress,validate_progress
        plan=self.plan();before=copy.deepcopy(plan);state={**new_progress(plan),"redo":[4]}
        fields={k:v for k,v in plan["shots"][1].items() if k!="shot"}
        revised,progress=edit_scene(plan,state,2,{**fields,"prompt":"Outdoor street, no stage","environment":"Street"})
        self.assertEqual(plan,before)
        self.assertEqual(revised["shots"][1]["shot"],2)
        self.assertEqual(revised["shots"][1]["environment"],"Street")
        self.assertEqual([s for i,s in enumerate(revised["shots"]) if i!=1],[s for i,s in enumerate(plan["shots"]) if i!=1])
        self.assertEqual(progress["redo"],[2,4])
        self.assertEqual(validate_progress(progress,revised),progress)
        self.assertEqual(state["redo"],[4])
        skill=next(s for s in load_skills() if s["id"]=="romance")
        self.assertIn("Outdoor street, no stage",prompt_pack(revised,skill,scene_numbers=[2]))
        self.assertNotIn("Outdoor street, no stage",prompt_pack(revised,skill,scene_numbers=[1]))
        self.assertEqual(edit_scene(plan,state,2,fields),(plan,state))

    def test_invalid_scene_edit_is_atomic(self):
        from scene_progress import edit_scene,new_progress
        plan=self.plan();original=copy.deepcopy(plan);state=new_progress(plan)
        fields={k:v for k,v in plan["shots"][0].items() if k!="shot"}
        for n,value in ((0,fields),(True,fields),(6,fields),(1,{**fields,"shot":9}),
                        (1,{**fields,"prompt":"  "}),(1,{**fields,"characters":"Dinh"}),
                        (1,{**fields,"environment":"x"*301})):
            with self.subTest(n=n),self.assertRaises(ValueError):edit_scene(plan,state,n,value)
        self.assertEqual(plan,original);self.assertEqual(state,new_progress(plan))

    def test_double_dot_extension_found_without_renaming(self):
        from production_planner import scan_scene_clips,scene_file_status
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);clip=folder/"shot-001.mp4..mp4";clip.write_bytes(b"fixture")
            self.assertEqual(find_scene_clips(folder,1),[clip.resolve()])
            (folder/"shot-001.mp4").write_bytes(b"other")
            self.assertEqual(scene_file_status(scan_scene_clips(folder,1)["rows"][1]),"duplicate")
            with self.assertRaises(ValueError):find_scene_clips(folder,1)
            self.assertEqual(clip.read_bytes(),b"fixture")

    def test_scene_review_rescans_and_detects_replacement(self):
        from scene_progress import scene_review_clip
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);clip=folder/"shot-001.mp4"
            with self.assertRaises(ValueError):scene_review_clip(folder,2,1)
            clip.write_bytes(b"fixture")
            path,signature=scene_review_clip(folder,2,1)
            self.assertEqual(path,clip.resolve())
            self.assertEqual(scene_review_clip(folder,2,1),(path,signature))
            clip.write_bytes(b"new longer fixture")
            self.assertNotEqual(scene_review_clip(folder,2,1),(path,signature))
            self.assertEqual(clip.read_bytes(),b"new longer fixture")
            (folder/"shot-001.mov").write_bytes(b"duplicate")
            with self.assertRaises(ValueError):scene_review_clip(folder,2,1)
            (folder/"shot-001.mov").unlink()
            clip.write_bytes(b"")
            with self.assertRaises(ValueError):scene_review_clip(folder,2,1)
            with self.assertRaises(ValueError):scene_review_clip(folder,2,True)
            with self.assertRaises(ValueError):scene_review_clip(folder,2,3)

    def test_approval_hash_checks_content_not_path_size_or_timestamp(self):
        import hashlib,os,threading
        from scene_progress import scene_review_digest,verify_approvals
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);first=base/"source";first.mkdir();second=base/"moved";second.mkdir()
            clip=first/"shot-001.mp4";clip.write_bytes(b"fixture")
            path,digest=scene_review_digest(first,2,1)
            self.assertEqual(path,clip.resolve());self.assertEqual(digest,hashlib.sha256(b"fixture").hexdigest())
            records={1:digest,2:digest}
            self.assertEqual(verify_approvals(first,2,records),{1})
            copied=second/"shot-001.mp4";copied.write_bytes(b"fixture")
            self.assertEqual(verify_approvals(second,2,records),{1})
            original=copied.stat();copied.write_bytes(b"changed")
            os.utime(copied,ns=(original.st_atime_ns,original.st_mtime_ns))
            self.assertEqual(verify_approvals(second,2,records),set())
            copied.write_bytes(b"fixture")
            (second/"shot-001.mov").write_bytes(b"duplicate")
            self.assertEqual(verify_approvals(second,2,records),set())
            event=threading.Event();event.set()
            with self.assertRaises(RuntimeError):verify_approvals(first,2,records,event)
            self.assertEqual(clip.read_bytes(),b"fixture")

    def test_approval_progress_revision_and_schema_rejection(self):
        from scene_progress import progress_value,approval_map,validate_progress,edit_scene,update_continuity,sync_progress
        from character_memory import parse_editor
        plan=self.plan();state=progress_value(plan,[5],{1:"a"*64,2:"b"*64})
        self.assertEqual(approval_map(state),{1:"a"*64,2:"b"*64})
        fields={k:v for k,v in plan["shots"][0].items() if k!="shot"}
        revised,progress=edit_scene(plan,state,1,{**fields,"prompt":"Different"})
        self.assertEqual(approval_map(progress),{2:"b"*64});self.assertEqual(progress["redo"],[1,5])
        self.assertEqual(sync_progress(state,revised)["redo"],[])
        self.assertNotIn("approved",sync_progress(state,revised))
        different,new_state,changed=update_continuity(plan,state,parse_editor("Đinh | Tóc đen | Áo đen | ",""))
        self.assertEqual(changed,[1,2,3,4,5]);self.assertEqual(approval_map(new_state),{})
        self.assertEqual(new_state["redo"],changed)
        for rows in ([{"shot":True,"sha256":"a"*64}],[{"shot":5,"sha256":"a"*64}],
                     [{"shot":1,"sha256":"bad"}],[{"shot":1,"sha256":"a"*64,"path":"x"}],
                     [{"shot":1,"sha256":"a"*64}]*2,[],{}):
            with self.subTest(rows=rows),self.assertRaises(ValueError):validate_progress({**state,"approved":rows},plan)

    def test_workspace_v3_approval_roundtrip_no_path(self):
        from planning_workspace import save_workspace,load_workspace,validate_workspace
        from scene_progress import progress_value,scene_review_digest,verify_approvals,approval_map
        from quality_check import audit_planning
        plan=self.plan();v1=PlanningReadinessTests().draft(count=5,plan=plan)
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);clip=base/"shot-001.mp4";clip.write_bytes(b"fixture")
            _,digest=scene_review_digest(base,5,1)
            v3={**v1,"schemaVersion":3,"sceneProgress":progress_value(plan,[3],{1:digest})}
            p=base/"film.cplan.json";save_workspace(p,v3);loaded=load_workspace(p)
            self.assertEqual(loaded,v3);self.assertNotIn(str(base).encode(),p.read_bytes())
            self.assertNotIn(b"shot-001.mp4",p.read_bytes())
            self.assertEqual(verify_approvals(base,5,approval_map(loaded["sceneProgress"])),{1})
            self.assertIn("scene_approval_records",[code for _,code,_ in audit_planning(loaded).issues])
            with self.assertRaises(ValueError):validate_workspace({**v3,"schemaVersion":2})
            with self.assertRaises(ValueError):validate_workspace({**v3,"sceneProgress":progress_value(plan,[3],{})})

    def test_workspace_v2_roundtrip_and_v1_compatibility(self):
        from planning_workspace import save_workspace,load_workspace,validate_workspace
        from scene_progress import new_progress
        from quality_check import audit_planning
        plan=self.plan()
        v1=PlanningReadinessTests().draft(count=5,plan=plan)
        v2={**v1,"schemaVersion":2,"sceneProgress":{**new_progress(plan),"redo":[3]}}
        self.assertEqual(validate_workspace(v1),v1)
        self.assertEqual(validate_workspace(v2),v2)
        self.assertIn("scene_redo",[code for _,code,_ in audit_planning(v2).issues])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"film.cplan.json";save_workspace(p,v2)
            self.assertEqual(load_workspace(p),v2)
            self.assertNotIn(str(d).encode(),p.read_bytes())
        with self.assertRaises(ValueError):validate_workspace({**v2,"sceneProgress":{**v2["sceneProgress"],"folder":"D:/clips"}})

if __name__=="__main__":unittest.main()

