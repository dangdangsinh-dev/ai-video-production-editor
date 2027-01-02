import json
import io
import os
import shutil
import subprocess
import threading
import wave
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import vietnamese_voice_bridge as bridge


@contextmanager
def mock_voice_server(routes):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def handle_request(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            requests.append((self.command, self.path, body, self.headers.get("Content-Type")))
            status, headers, payload = routes.get((self.command, self.path), (404, {}, b"missing"))
            self.send_response(status)
            for key, value in headers.items():self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        do_GET = do_POST = handle_request
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with patch.object(bridge, "BASE", f"http://127.0.0.1:{server.server_port}"):
                yield requests
        finally:
            server.shutdown()
            worker.join(timeout=3)


class VoiceBridgeTests(unittest.TestCase):
    def test_acting_styles_preserve_dialogue_and_clean_captions(self):
        for style in bridge.ACTING_STYLES:
            with self.subTest(style=style):
                marked=bridge.wrap_acting_style(style," Anh nhớ em. [cười] ")
                self.assertEqual(marked,f" [{style}: Anh nhớ em. [cười]] ")
                self.assertEqual(bridge.caption_without_style(marked),"Anh nhớ em. [cười]")
                self.assertEqual(bridge.voice_request(marked)["text"],marked.strip())
        self.assertEqual(bridge.caption_without_style("[trầm buồn: Anh [độc thoại: nhớ em]] [thở dài]"),
                         "Anh nhớ em [thở dài]")
        for literal in ("[khác: giữ nguyên]", "[trầm buồn: chưa đóng", "[trầm buồn: ]", "Lời nói thường"):
            self.assertEqual(bridge.caption_without_style(literal),literal)
        with self.assertRaises(ValueError):
            bridge.wrap_acting_style("ho","Lời thoại")
        with self.assertRaises(ValueError):
            bridge.wrap_acting_style("gấp gáp"," ")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"take.wav"
            text="[trầm buồn: Anh nhớ em.] [thở dài]"
            with patch.object(bridge,"synthesize_to_file",return_value=path) as synth:
                take=bridge.create_voice_take(path,scene=True,text=text)
                synth.assert_called_once_with(path,text=text)
                self.assertEqual(take.text,text)
                self.assertEqual(take.caption,"Anh nhớ em. [thở dài]")

    def test_expression_markers_forwarded_as_text(self):
        from voice_bridge_gui import EXPRESSION_MARKERS, expression_fragment
        markers = dict(EXPRESSION_MARKERS)
        self.assertEqual(expression_fragment(markers["Cười"],"a","b")," [cười] ")
        self.assertEqual(expression_fragment(markers["Thở dài"]),"[thở dài]")
        self.assertEqual(expression_fragment(markers["Hắng giọng"]," "," "),"[hắng giọng]")
        with self.assertRaises(ValueError):
            expression_fragment("[ho]")
        text="Ninh ơi! [thở dài] Anh nhớ em. [cười] [hắng giọng]"
        self.assertEqual(bridge.voice_request(text)["text"],text)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"take.wav"
            with patch.object(bridge,"synthesize_to_file",return_value=path) as synth:
                take=bridge.create_voice_take(path,scene=True,text=text)
                synth.assert_called_once_with(path,text=text)
                self.assertEqual(take.text,text)

    def test_voice_preferences_roundtrip_and_independence(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            p=base/"voice-bridge-film.json"
            scene=base/"voice-bridge-scene.json"
            piper=base/"voices.json"
            piper.write_bytes(b"existing library")
            self.assertEqual(bridge.load_voice_preferences(p),bridge.VoicePreferences())
            prefs=bridge.VoicePreferences("Ái Hân","v3turbo","mp3",0.85)
            bridge.save_voice_preferences(p,prefs)
            self.assertEqual(bridge.load_voice_preferences(p),prefs)
            self.assertEqual(bridge.load_voice_preferences(scene),bridge.VoicePreferences())
            self.assertEqual(piper.read_bytes(),b"existing library")
            data=json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(set(data),{"version","voice","mode","format","speed"})
            self.assertNotEqual(bridge.voice_preferences_path(),bridge.voice_preferences_path(True))
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                bridge.save_voice_preferences(p,bridge.VoicePreferences(speed=float("nan")))
            self.assertEqual(p.read_bytes(),before)
            for bad in ("not json", "[]", '{"version":2}', '{"version":1,"voice":"X","mode":"v3nano","format":"wav","speed":true}'):
                p.write_text(bad,encoding="utf-8")
                self.assertEqual(bridge.load_voice_preferences(p),bridge.VoicePreferences())

    def test_character_voice_names_offer_cast_or_memory_without_guessing(self):
        memory={"characters":[{"name":"Đinh"},{"name":"Ninh"},{"name":"đinh"},{"name":"Bad\nName"}]}
        self.assertEqual(bridge.scene_character_names({"characters":[" Ninh ","ninh","Đinh"]},memory),("Ninh","Đinh"))
        self.assertEqual(bridge.scene_character_names({"characters":[]},memory),("Đinh","Ninh"))
        self.assertEqual(bridge.scene_character_names({"characters":[None,"a|b"]},None),())
        self.assertEqual(bridge.character_voice_key("ĐI\u0302NH"),"đînh")
        self.assertEqual(bridge.character_voice_key(" ĐINH "),"đinh")

    def test_character_preferences_roundtrip_independent_explicit_save_and_stale_guard(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);path=base/"characters.json"
            ding=bridge.VoicePreferences("Minh Quân","v3nano","wav",1.0)
            ninh=bridge.VoicePreferences("Giọng Ninh","v3turbo","mp3",0.9)
            generic=base/"scene.json";bridge.save_voice_preferences(generic,ding)
            original=generic.read_bytes()
            with patch.object(bridge,"_request",side_effect=AssertionError("Must not contact provider")):
                self.assertEqual(bridge.load_character_voice_preferences(path),{})
                self.assertFalse(path.exists())
                bridge.save_character_voice_preferences(path,"Đinh",ding)
                bridge.save_character_voice_preferences(path,"Ninh",ninh)
                self.assertEqual(bridge.load_character_voice_preferences(path),{"đinh":ding,"ninh":ninh})
                changed=bridge.VoicePreferences("Giọng mới","v3nano","wav",0.85)
                with self.assertRaisesRegex(ValueError,"đã đổi"):
                    bridge.save_character_voice_preferences(path,"ĐINH",changed)
                self.assertEqual(bridge.save_character_voice_preferences(path,"ĐINH",changed,expected=ding),changed)
                self.assertEqual(bridge.load_character_voice_preferences(path),{"đinh":changed,"ninh":ninh})
                self.assertEqual(generic.read_bytes(),original)
                self.assertFalse(any(base.glob(".voice-bridge-*.tmp")))
                with self.assertRaisesRegex(ValueError,"đã đổi"):
                    bridge.save_character_voice_preferences(path,"Đinh",ding,expected=ding)

    def test_character_preferences_invalid_library_never_overwritten_and_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"characters.json";prefs=bridge.VoicePreferences()
            for bad in (b"not json",b'{"version":2,"profiles":{}}',
                        b'{"version":true,"profiles":{}}',b'{"version":1,"profiles":{},"profiles":{}}',
                        b'{"version":1,"profiles":{"Ninh":{"voice":"X","mode":"v3nano","format":"wav","speed":1}}}',
                        b'{"version":1,"profiles":{"ninh":{"voice":"X","mode":"bad","format":"wav","speed":1}}}',
                        b'x'*(bridge.MAX_CHARACTER_VOICE_BYTES+1)):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):bridge.load_character_voice_preferences(path)
                with self.assertRaises(ValueError):bridge.save_character_voice_preferences(path,"Ninh",prefs)
                self.assertEqual(path.read_bytes(),bad)
            path.unlink()
            with patch.object(bridge,"MAX_CHARACTER_VOICES",2):
                bridge.save_character_voice_preferences(path,"Đinh",prefs);bridge.save_character_voice_preferences(path,"Ninh",prefs)
                before=path.read_bytes()
                with self.assertRaises(ValueError):bridge.save_character_voice_preferences(path,"Khác",prefs)
                self.assertEqual(path.read_bytes(),before)
            for name in ("","a|b","a\nb","ß"*80):
                with self.assertRaises(ValueError):bridge.save_character_voice_preferences(path,name,prefs)
            with self.assertRaises(ValueError):
                bridge.save_character_voice_preferences(path,"Đinh",bridge.VoicePreferences(speed=float("nan")),expected=prefs)

    def test_request_defaults_and_validation(self):
        body = bridge.voice_request("  Chào em  ")
        self.assertEqual(body["text"], "Chào em")
        self.assertEqual(body["mode"], "v3nano")
        self.assertEqual(body["format"], "wav")
        self.assertEqual(body["bgm_preset"], "none")
        for kwargs in ({"text": ""}, {"text": "a", "speed": float("nan")},
                       {"text": "a", "mode": "bad"}):
            with self.assertRaises(ValueError):
                bridge.voice_request(**kwargs)

    def test_health_and_voice_list_paths(self):
        with patch.object(bridge, "_request", side_effect=[b'{"ok":true}', b'{"voices":["A",{"name":"B"}]}']) as req:
            self.assertEqual(bridge.health(), {"ok": True})
            self.assertEqual(bridge.list_names(bridge.list_voices("v3turbo")), ["A", "B"])
        self.assertEqual(req.call_args_list[0].args, ("/api/health",))
        self.assertEqual(req.call_args_list[1].args, ("/api/voices?mode=v3turbo",))
        self.assertEqual(bridge.list_names({"unexpected": 1}), [])

    def test_explicit_audio_reference(self):
        self.assertEqual(bridge.output_filename({"filename": "Đinh.wav"}), "Đinh.wav")
        self.assertEqual(bridge.output_filename({"data": {"audio_url": "/api/audio/gi%E1%BB%8Dng.mp3"}}), "giọng.mp3")
        for value in ({"filename": "../bad.wav"}, {"filename": "a\\b.mp3"},
                      {"audio_url": "https://example.com/api/audio/x.wav"},
                      {"audio_url": "/api/audio/%2Fbad.wav"}, {"status": "ok"}):
            with self.assertRaises(ValueError):
                bridge.output_filename(value)

    def test_save_audio_and_preserve_existing(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "scene.wav"
            content = b"RIFF0000WAVEdata"
            with patch.object(bridge, "_request", side_effect=[b'{"filename":"out.wav"}', content]) as request:
                self.assertEqual(bridge.synthesize_to_file(dest, text="Xin chào"), dest)
                self.assertEqual(dest.read_bytes(), content)
                self.assertEqual(request.call_args_list[0].args, ("/api/tts/synthesize",))
                self.assertEqual(request.call_args_list[0].kwargs["body"]["text"], "Xin chào")
                self.assertEqual(request.call_args_list[1].args, ("/api/audio/out.wav",))
            with patch.object(bridge, "_request") as request:
                with self.assertRaises(FileExistsError):
                    bridge.synthesize_to_file(dest, text="Khác")
                request.assert_not_called()
            self.assertEqual(dest.read_bytes(), content)

    def test_invalid_audio_response_and_unknown_schema_do_not_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            for responses in ([b'{"filename":"out.wav"}', b'{"error":"not audio"}'],
                              [b'{"unexpected":"data"}']):
                dest = Path(folder) / "scene.wav"
                with patch.object(bridge, "_request", side_effect=responses):
                    with self.assertRaises(ValueError):
                        bridge.synthesize_to_file(dest, text="Chào em")
                self.assertFalse(dest.exists())

    def test_connection_errors_do_not_create_output(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "scene.wav"
            with patch.object(bridge, "_request", side_effect=RuntimeError("Offline")):
                with self.assertRaisesRegex(RuntimeError, "Offline"):
                    bridge.synthesize_to_file(dest, text="Chào")
            self.assertFalse(dest.exists())

    def test_real_loopback_transport_sends_utf8_and_downloads_audio_without_proxy(self):
        sample = io.BytesIO()
        with wave.open(sample, "wb") as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
            wav.writeframes(b"\0\0" * 4000)
        routes = {
            ("GET", "/api/health"): (200, {}, b'{"ready":true}'),
            ("GET", "/api/voices?mode=v3turbo"): (200, {}, json.dumps({"voices": ["Giọng Việt"]}, ensure_ascii=False).encode()),
            ("POST", "/api/tts/synthesize"): (200, {}, json.dumps({"filename": "giọng.wav"}, ensure_ascii=False).encode()),
            ("GET", "/api/audio/gi%E1%BB%8Dng.wav"): (200, {"Content-Type": "audio/wav"}, sample.getvalue()),
        }
        with tempfile.TemporaryDirectory() as folder, mock_voice_server(routes) as requests:
            with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}):
                self.assertEqual(bridge.health(), {"ready": True})
                self.assertEqual(bridge.list_names(bridge.list_voices("v3turbo")), ["Giọng Việt"])
                take = bridge.create_voice_take(Path(folder) / "Đinh.wav", scene=True,
                    text="Chào Ninh!", voice="Giọng Việt", mode="v3turbo")
                self.assertEqual(take.path.read_bytes(), sample.getvalue())
            self.assertEqual([x[:2] for x in requests], list(routes))
            sent = json.loads(requests[2][2].decode("utf-8"))
            self.assertEqual(sent["text"], "Chào Ninh!")
            self.assertEqual(sent["voice"], "Giọng Việt")
            self.assertEqual(requests[2][3], "application/json")

    def test_real_http_rejects_redirects_oversize_and_unapproved_endpoints(self):
        routes = {
            ("GET", "/api/health"): (302, {"Location": "/api/audio/forbidden.wav"}, b""),
            ("GET", "/api/voices?mode=v3nano"): (200, {}, b"0123456789"),
            ("GET", "/api/audio/forbidden.wav"): (200, {}, b"should not be requested"),
        }
        with mock_voice_server(routes) as requests:
            with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
                bridge.health()
            with self.assertRaisesRegex(ValueError, "quá lớn"):
                bridge._request("/api/voices?mode=v3nano", limit=5)
            for path, body in (("/api/history/action/purge-all-outputs", {}), ("/api/license/deactivate", {}),
                               ("//example.com/api/health", None), ("/api/audio/%2Foutside.wav", None)):
                with self.assertRaises(ValueError):
                    bridge._request(path, body=body)
            self.assertEqual([x[:2] for x in requests], [("GET", "/api/health"), ("GET", "/api/voices?mode=v3nano")])

    def test_scene_take_keeps_exact_subtitle_and_validates_before_request(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scene.wav"
            with patch.object(bridge, "synthesize_to_file", return_value=path) as synth:
                take = bridge.create_voice_take(path, scene=True, text="  Đinh chờ Ninh.  ", voice="Minh Quân")
                self.assertEqual(take, bridge.VoiceTake(path, "Đinh chờ Ninh."))
                synth.assert_called_once_with(path, text="Đinh chờ Ninh.", voice="Minh Quân")
                synth.reset_mock()
                for text in ("", "a" * 161, "Lời một\nLời hai"):
                    with self.assertRaises(ValueError):
                        bridge.create_voice_take(path, scene=True, text=text)
                synth.assert_not_called()

    def test_movie_take_selects_only_existing_bridge_audio_and_distinct_background(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            take=base/"voice.wav"
            with wave.open(str(take),"wb") as wav:
                wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
                wav.writeframes(b"\0\0"*1600)
            music=base/"background.wav";music.write_bytes(take.read_bytes())
            with patch.object(bridge,"_request",side_effect=AssertionError("Must not contact provider")):
                self.assertEqual(bridge.checked_movie_take(take,music),take.resolve())
                with self.assertRaises(ValueError):bridge.checked_movie_take(take,take)
                alias=base/"alias.wav"
                try:os.link(take,alias)
                except OSError:pass
                else:
                    with self.assertRaises(ValueError):bridge.checked_movie_take(take,alias)
                for name,data in (("bad.wav",b"not audio"),("empty.mp3",b""),("wrong.txt",b"RIFF1234WAVE")):
                    invalid=base/name;invalid.write_bytes(data)
                    with self.assertRaises(ValueError):bridge.checked_movie_take(invalid)
                with self.assertRaises(FileNotFoundError):bridge.checked_movie_take(base/"missing.wav")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_movie_bridge_take_survives_draft_and_offline_verified_render(self):
        from comfy_bridge import save_existing_movie_draft
        from creative_studio_lite import load_edit_project,render_edit_project,probe
        from production_planner import validate_plan
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            clip=base/"shot-001.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1",
                "-f","lavfi","-i","sine=frequency=340:duration=1","-c:v","libx264","-pix_fmt","yuv420p",
                "-c:a","aac","-shortest",str(clip)],check=True)
            data=io.BytesIO()
            with wave.open(data,"wb") as wav:
                wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b"\0\0"*16000)
            with patch.object(bridge,"_request",side_effect=[b'{"filename":"voice.wav"}',data.getvalue()]):
                take=bridge.create_voice_take(base/"voice.wav",text="Xin chào!")
            digest=hashlib.sha256(clip.read_bytes()).hexdigest()
            plan=validate_plan({"shots":[{"description":"Cảnh thử","prompt":"Original scene","motionPrompt":"Steady camera",
                "characters":[],"environment":"Studio"}]},1,"16:9","romance")
            with patch.object(bridge,"_request",side_effect=AssertionError("Must render offline")) as network,patch("creative_studio_lite.record_recent_project",return_value=True):
                selected=bridge.checked_movie_take(take.path)
                draft,_,draft_hash=save_existing_movie_draft(plan,base,base/"film.cstudio.json",True,
                    audio=selected,ambient_volume=37,voice_volume=74,with_digest=True)
                self.assertEqual(hashlib.sha256(draft.read_bytes()).hexdigest(),draft_hash)
                project=load_edit_project(draft)
                self.assertEqual((project.audio,project.ambient_volume,project.voice_volume),(selected,37,74))
                self.assertTrue(project.mute)
                output=base/"movie.mp4"
                render_edit_project(draft,output,progress=lambda _:None,verify=True)
                network.assert_not_called()
            self.assertTrue(output.exists())
            self.assertTrue(any(x["codec_type"]=="audio" for x in probe(output,shutil.which("ffprobe"))["streams"]))
            self.assertEqual(hashlib.sha256(clip.read_bytes()).hexdigest(),digest)
            self.assertEqual(take.path.read_bytes(),data.getvalue())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_direct_scene_bridge_replacement_survives_draft_and_verified_render(self):
        from comfy_bridge import revise_movie_scene_dialogue,save_existing_movie_draft
        from creative_studio_lite import LocalVoice,load_edit_project,render_edit_project,probe
        from production_planner import validate_plan
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);source=base/"clips";source.mkdir()
            clips=[source/f"shot-{n:03}.mp4" for n in (1,2)]
            for clip in clips:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=1",
                    "-f","lavfi","-i","sine=frequency=340:duration=1","-c:v","libx264","-pix_fmt","yuv420p",
                    "-c:a","aac","-shortest",str(clip)],check=True)
            data=io.BytesIO()
            with wave.open(data,"wb") as wav:
                wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
                wav.writeframes(b"\0\0"*8000)
            with patch.object(bridge,"_request",side_effect=[b'{"filename":"voice.wav"}',data.getvalue()]):
                take=bridge.create_voice_take(base/"new.wav",scene=True,text="[trầm buồn: Chào anh!]")
            self.assertEqual(take.caption,"Chào anh!")
            other=base/"preserved.wav";other.write_bytes(data.getvalue())
            existing={1:(LocalVoice(base/"unused.onnx",0),"Lời cũ"),2:(other.resolve(),"Lời cảnh hai")}
            manifest="1 | Ninh | Lời cũ"
            inputs={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in [*clips,take.path,other]}
            shot={"description":"Cảnh thử","prompt":"Original scene","motionPrompt":"Steady camera",
                "characters":[],"environment":"Studio"}
            plan=validate_plan({"shots":[shot,dict(shot,prompt="Another scene")]},2,"16:9","romance")
            with patch.object(bridge,"_request",side_effect=AssertionError("Must render offline")) as network,patch("creative_studio_lite.piper_command",side_effect=AssertionError("Replaced Piper must not run")),patch("creative_studio_lite.record_recent_project",return_value=""):
                revised,updated_manifest=revise_movie_scene_dialogue(existing,manifest,2,1,take=take.path,caption=take.caption)
                self.assertEqual(updated_manifest,"")
                self.assertEqual(revised,{1:(take.path.resolve(),"Chào anh!"),2:existing[2]})
                draft,_,draft_hash=save_existing_movie_draft(plan,source,base/"film.cstudio.json",True,
                    dialogue=revised,ambient_volume=37,voice_volume=74,with_digest=True)
                self.assertEqual(hashlib.sha256(draft.read_bytes()).hexdigest(),draft_hash)
                project=load_edit_project(draft)
                self.assertEqual(project.dialogue,{clips[0].resolve():revised[1],clips[1].resolve():revised[2]})
                self.assertEqual((project.ambient_volume,project.voice_volume),(37,74))
                self.assertTrue(project.mute)
                output=base/"movie.mp4"
                reports=[]
                render_edit_project(draft,output,progress=lambda _:None,verify=True,on_report=lambda stage,report:reports.append((stage,report.counts())))
                network.assert_not_called()
            self.assertTrue(output.exists())
            self.assertEqual([stage for stage,_ in reports],["before","after"])
            self.assertTrue(all(counts["error"]==0 for _,counts in reports))
            self.assertTrue(any(x["codec_type"]=="audio" for x in probe(output,shutil.which("ffprobe"))["streams"]))
            self.assertTrue(all(hashlib.sha256(p.read_bytes()).hexdigest()==sha for p,sha in inputs.items()))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_saved_bridge_take_is_usable_offline_in_real_scene_export(self):
        from creative_studio_lite import assemble, probe, validate_dialogue
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            clip = base / "scene-1.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
            data = io.BytesIO()
            with wave.open(data, "wb") as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                wav.writeframes(b"\0\0" * 4000)
            with patch.object(bridge, "_request", side_effect=[b'{"filename":"voice.wav"}', data.getvalue()]):
                take = bridge.create_voice_take(base / "line.wav", scene=True, text="Chào em!")
            # The original service is no longer available. Rendering reads the saved local file only.
            with patch.object(bridge, "_request", side_effect=RuntimeError("Offline")) as network:
                dialogue = validate_dialogue([clip.resolve()], {clip: (take.path, take.text)})
                output = assemble([clip], base / "movie.mp4", mute=True, dialogue=dialogue, progress=lambda _: None)
                network.assert_not_called()
            self.assertTrue(output.exists())
            self.assertTrue(any(x["codec_type"] == "audio" for x in probe(output, shutil.which("ffprobe"))["streams"]))
            self.assertEqual(take.path.read_bytes(), data.getvalue())



# Local Voice AI is a separate subprocess protocol. The worker below produces
# deterministic synthetic test PCM, not a human voice or model inference.
LOCAL_WORKER = r"""
import json,sys,wave,hashlib
from pathlib import Path
args=sys.argv[1:]
def get(k):return args[args.index(k)+1]
result=Path(get("--result-file")); command=args[2]
if command=="bridge-info":
    payload={"ok":True,"protocol":"creative-studio.voice.local","protocol_version":1}
elif command=="catalog":
    payload={"ok":True,"voices":[{"key":"preset:v3turbo:1","mode":"v3turbo","name":"Nam","number":1},
           {"key":"preset:v3turbo:2","mode":"v3turbo","name":"Nam","number":1},
           {"key":"profile:"+"a"*32,"mode":"v3turbo","name":"Riêng","number":38}]}
else:
    output=Path(get("--output"))
    text=Path(get("--text-file")).read_text(encoding="utf-8")
    if text=="fail":sys.exit(1)
    with wave.open(str(output),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes((b"\x00\x10\x00\xf0"*80)*100)
    def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    payload={"ok":True,"output":str(output.absolute()),"seconds":1.0,
             "sha256":digest(output),"sample_rate":16000,"channels":1}
    if text=="bad hash":payload["sha256"]="wrong"
    if "--srt" in args:
        srt=output.with_suffix(".srt")
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nChào em!\n",encoding="utf-8")
        payload["srt"]={"output":str(srt.absolute()),"sha256":digest(srt),"cues":1}
result.write_text(json.dumps(payload),encoding="utf-8")
"""


class LocalVoiceIntegrationTests(unittest.TestCase):
    def setUp(self):
        import sys
        from voice_video_bridge import VoiceClient
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.install=self.root/"Voice AI có dấu"
        self.install.mkdir()
        (self.install/"voice_cli.py").write_text(LOCAL_WORKER,encoding="utf-8")
        self.client=VoiceClient(self.install,python_exe=sys.executable,timeout=12)

    def render(self, name="take.wav", **options):
        from local_voice_source import render_take
        return render_take(self.client,self.root/name,**{
            "text":"Chào em!","mode":"v3turbo","key":"preset:v3turbo:1",
            "speed":1.0,"fmt":"wav",**options})

    def test_catalog_distinguishes_duplicate_names_and_stable_ids(self):
        from local_voice_source import label_catalog
        rows=self.client.catalog()
        labels=label_catalog(rows)
        self.assertEqual(len(labels),3)
        self.assertEqual(set(labels.values()),{"preset:v3turbo:1","preset:v3turbo:2","profile:"+"a"*32})
        self.assertNotEqual(list(labels)[0],list(labels)[1])

    def test_local_scene_take_caption_and_verified_srt(self):
        from local_voice_source import checked_srt_for_audio
        take=self.render("Đinh.wav",text="Chào em! [nghỉ 1s] [cười]",scene=True)
        self.assertEqual(take.caption,"Chào em! [cười]")
        self.assertEqual(take.seconds,1.0)
        self.assertEqual(checked_srt_for_audio(take.path,take.srt),take.path.with_suffix(".srt"))
        self.assertEqual(take.verify(),take)
        take.srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nĐã đổi\n",encoding="utf-8")
        with self.assertRaises(ValueError):take.verify()

    def test_consent_limits_and_exclusive_output(self):
        with self.assertRaises(ValueError):self.render(key="profile:"+"a"*32)
        with self.assertRaises(ValueError):self.render(scene=True,text="A"*161)
        with self.assertRaises(ValueError):self.render(scene=True,text="A\nB")
        self.assertFalse((self.root/"take.wav").exists())
        take=self.render(key="profile:"+"a"*32,consent=True)
        before=take.path.read_bytes()
        with self.assertRaises(FileExistsError):self.render(text="Khác")
        self.assertEqual(take.path.read_bytes(),before)
        take.path.write_bytes(before+b"x")
        with self.assertRaises(ValueError):take.verify()

    def test_worker_failure_and_hash_mismatch_never_publish(self):
        for text in ("fail","bad hash"):
            with self.assertRaises((ValueError,RuntimeError)):self.render(text=text)
            self.assertFalse((self.root/"take.wav").exists())
            self.assertFalse((self.root/"take.srt").exists())

    def test_character_preferences_separate_and_guarded(self):
        from local_voice_source import remember_install,remember_character,choice,load_settings
        config=self.root/"voice-ai-local.json"
        old_al=self.root/"voice-bridge-characters.json";old_al.write_text("keep")
        remember_install(config,self.install)
        first=choice("v3turbo","preset:v3turbo:1",1.0,"wav")
        second=choice("v3turbo","profile:"+"a"*32,.95,"mp3")
        remember_character(config,self.install,"Đinh",first,expected=None)
        remember_character(config,self.install,"Ninh",second,expected=None)
        self.assertEqual(load_settings(config)["characters"],{"đinh":first,"ninh":second})
        before=config.read_bytes()
        with self.assertRaises(ValueError):remember_character(config,self.install,"Đinh",second,expected=None)
        new=self.root/"Other";new.mkdir()
        with self.assertRaises(ValueError):remember_install(config,new)
        self.assertEqual(config.read_bytes(),before)
        self.assertEqual(old_al.read_text(),"keep")
        self.assertNotIn("consent",config.read_text(encoding="utf-8"))

    def test_bad_settings_not_overwritten(self):
        from local_voice_source import remember_install
        path=self.root/"voice-ai-local.json";path.write_bytes(b"broken")
        with self.assertRaises(ValueError):remember_install(path,self.install)
        self.assertEqual(path.read_bytes(),b"broken")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_real_movie_and_scene_renders_from_local_worker(self):
        from creative_studio_lite import assemble,probe,validate_dialogue
        clip=self.root/"shot-001.mp4"
        subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=c=blue:s=160x90:r=30:d=1.5",
                       "-f","lavfi","-i","sine=frequency=440:duration=1.5","-c:v","libx264","-pix_fmt","yuv420p",
                       "-c:a","aac","-shortest",str(clip)],check=True,timeout=30)
        take=self.render(scene=True)
        source=take.path.read_bytes()
        with patch.object(bridge,"_request",side_effect=AssertionError("AL HTTP must not run")):
            movie=assemble([clip],self.root/"movie.mp4",mute=True,audio=take.path,subtitles=take.srt,
                            ambient_volume=25,preview=True,progress=lambda _:None)
            dialog=validate_dialogue([clip.resolve()],{clip:(take.path,take.caption)})
            scene=assemble([clip],self.root/"scene.mp4",mute=True,dialogue=dialog,
                            ambient_volume=25,preview=True,progress=lambda _:None)
        for out in (movie,scene):
            info=probe(out,shutil.which("ffprobe"))
            self.assertTrue(any(x["codec_type"]=="audio" for x in info["streams"]))
            self.assertAlmostEqual(float(info["format"]["duration"]),1.5,delta=.1)
        self.assertEqual(take.path.read_bytes(),source)


# The fixture implements the public subprocess contract, using test PCM.
DIALOGUE_WORKER = r"""
import json,sys,wave,hashlib
from pathlib import Path
args=sys.argv[1:]
def get(k):return args[args.index(k)+1]
def stamp(ms):
    h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
result=Path(get("--result-file")); command=args[2]
if command=="bridge-info":
    payload={"ok":True,"protocol":"creative-studio.voice.local","protocol_version":1}
elif command=="catalog":
    payload={"ok":True,"voices":[{"key":"preset:v3turbo:1","mode":"v3turbo","name":"Nam","number":1},
           {"key":"preset:v3turbo:2","mode":"v3turbo","name":"Nữ","number":2},
           {"key":"profile:"+"a"*32,"mode":"v3turbo","name":"Riêng","number":38}]}
else:
    p=json.loads(Path(get("--project")).read_text(encoding="utf-8"))
    assert command=="dialogue"
    assert "--srt" in args
    if any(v.startswith("profile:") for v in p["characters"].values()):assert "--consent" in args
    output=Path(get("--output"));timeline=[];blocks=[];cursor=0
    with wave.open(str(output),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
        for i,line in enumerate(p["lines"],1):
            frames=7200
            if p["lines"][0]["text"]=="Canh vua canh":
                natural=[2.654*.93,1.826,2.640,1.120][i-1]
                frames=round(natural*24000/line["speed"])
            start=round(cursor/24);w.writeframes(b"\x00\x10\x00\xf0"*(frames//2)+b"\x00\x10"*(frames%2));cursor+=frames
            end=round(cursor/24);timeline.append(dict(turn=i,speaker=line["speaker"],text=line["text"],start_ms=start,end_ms=end))
            blocks.append(f'{i}\n{stamp(start)} --> {stamp(end)}\n{line["speaker"]}: {line["text"]}')
            gap=round(line["pause"]*24000);w.writeframes(b"\0\0"*gap);cursor+=gap
    if p["lines"][0]["text"]=="bad timeline":timeline[0]["speaker"]="Wrong"
    if p["lines"][0]["text"]=="bad srt":blocks[0]=blocks[0].replace("bad srt","Wrong")
    if p["lines"][0]["text"]=="bad gap":timeline[-1]["start_ms"]+=30
    srt=output.with_suffix(".srt");srt.write_text("\n\n".join(blocks)+"\n",encoding="utf-8")
    payload={"ok":True,"output":str(output.absolute()),"seconds":cursor/24000,"sha256":digest(output),
             "sample_rate":24000,"channels":1,"timeline":timeline,
             "srt":{"output":str(srt.absolute()),"sha256":digest(srt),"cues":len(timeline)}}
result.write_text(json.dumps(payload),encoding="utf-8")
"""


class SpeechClockAndCaptionTests(unittest.TestCase):
    def test_speeds_pauses_and_live_budget(self):
        from speech_clock import estimate_speech,estimate_dialogue,clock_text,optional_target
        import local_dialogue_source as d
        text="Xin chào, hôm nay trời đẹp."
        normal=estimate_speech(text)
        self.assertAlmostEqual(estimate_speech(text,1.25),normal/1.25)
        self.assertGreater(estimate_speech(text+" Chúng ta đi thôi."),normal)
        self.assertAlmostEqual(estimate_speech(text+" [nghỉ 1,5s]",1.25,.25),normal/1.25+1.75)
        self.assertGreater(estimate_speech(text+" [cười]"),normal)
        self.assertEqual(estimate_speech(""),0)
        self.assertEqual(optional_target("8,5"),8.5)
        self.assertIsNone(optional_target(""))
        for value in ("nan","-1","inf","0","s"):
            with self.assertRaises(ValueError):optional_target(value)
        with self.assertRaises(ValueError):estimate_speech(text,float("nan"))
        with self.assertRaises(ValueError):estimate_speech(text+" [nghỉ 99s]")
        draft=d.parse_script("Đinh: Xin chào!\nNinh: Em khỏe.")
        self.assertAlmostEqual(estimate_dialogue(draft["lines"]),sum(estimate_speech(l["text"],l["speed"],l["pause"]) for l in draft["lines"]))
        self.assertIn("vượt",clock_text(10,8))
        self.assertIn("còn",clock_text(6,8))
        self.assertIn("gần vừa",clock_text(8.05,8))
        self.assertIn("3 ms",clock_text(8.003,8,measured=True))
        self.assertIn("Ước tính",clock_text(7,8))

    def test_compact_captions_keep_original_boundaries_and_plain_words(self):
        from assembly_workflow import compact_caption_style,compact_caption_text,read_subtitles
        text="Đinh: Không sao, chúng ta đi uống cà phê nhé? [cười]"
        long="Ninh: "+" ".join(["một ngày thật đẹp"]*10)
        before=f"1\n00:00:00,000 --> 00:00:02,000\n{text}\n\n2\n00:00:02,100 --> 00:00:07,500\n{long}\n"
        style,columns=compact_caption_style(720,1280)
        self.assertIn("FontSize=11",style)
        out=compact_caption_text(before,columns)
        self.assertNotIn("[cười]",out)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.srt";p.write_text(out,encoding="utf-8")
            normalized,end,intervals=read_subtitles(p,include_intervals=True)
        self.assertEqual((end,intervals[0],intervals[1][0]),(7.5,(0,2),2.1))
        self.assertAlmostEqual(intervals[-1][1],7.5)
        for i in range(1,len(intervals)-1):self.assertEqual(intervals[i][1],intervals[i+1][0])
        blocks=normalized.strip().split("\n\n");words=" ".join(" ".join(b.splitlines()[2:]) for b in blocks)
        self.assertEqual(words,text.replace(" [cười]","")+" "+long)
        self.assertTrue(all(1<=len(b.splitlines()[2:])<=2 for b in blocks))
        self.assertIn("[ho]",compact_caption_text("1\n00:00:00,000 --> 00:00:01,000\n[ho]\n",columns))
        self.assertIn("<i>Chào em</i>",compact_caption_text("1\n00:00:00,000 --> 00:00:01,000\n<i>Chào em</i>\n",columns))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_real_render_compact_caption_lower_region_source_intact(self):
        from creative_studio_lite import assemble,probe
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();clip=root/"clip.mp4";srt=root/"source.srt";output=root/"out.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=black:s=160x90:r=30:d=1",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
            srt.write_text("1\n00:00:00,000 --> 00:00:00,950\nĐinh: Em đến rồi à? Anh đợi em một lúc rồi. [cười]\n",encoding="utf-8")
            old=clip.read_bytes(),srt.read_bytes()
            assemble([clip],output,ratio="9:16",subtitles=srt,progress=lambda _:None,preview=True)
            data=probe(output,shutil.which("ffprobe"));v=next(x for x in data["streams"] if x["codec_type"]=="video")
            w,h=v["width"],v["height"]
            raw=subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-ss","0.4","-i",str(output),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"],timeout=30)
            self.assertEqual(len(raw),w*h)
            rows=[y for y in range(h) if max(raw[y*w:(y+1)*w])>100]
            self.assertTrue(rows)
            self.assertGreater(min(rows),int(h*.70))
            self.assertLess(max(rows)-min(rows),int(h*.15))
            self.assertEqual((clip.read_bytes(),srt.read_bytes()),old)


class LocalDialogueIntegrationTests(unittest.TestCase):
    def setUp(self):
        import sys
        import local_dialogue_source as d
        from voice_video_bridge import VoiceClient
        self.d=d;tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();install=self.root/"Voice AI có dấu";install.mkdir()
        (install/"voice_cli.py").write_text(DIALOGUE_WORKER,encoding="utf-8")
        self.client=VoiceClient(install,python_exe=sys.executable,timeout=12)
        self.keys=[row["key"] for row in self.client.catalog()]
        self.project=d.parse_script("Đinh: Chào em!\nNinh: Chào anh!")
        self.project["characters"]={"Đinh":self.keys[0],"Ninh":self.keys[1]}

    def render(self,project=None,consent=False):
        return self.d.render_dialogue_take(self.client,self.root/"Hội thoại.wav",project or self.project,
                                           catalog=self.keys,consent=consent)

    def test_parse_edit_reorder_and_shared_role(self):
        d=self.d;p=self.project
        self.assertEqual(p["lines"][-1]["pause"],0)
        edited=d.edit_turn(p,None,d.make_line("Đinh","Đi thôi!"),self.keys[1])
        self.assertEqual(edited["characters"]["Đinh"],self.keys[1])
        self.assertEqual(p["characters"]["Đinh"],self.keys[0])
        moved=d.move_turn(edited,2,-1)
        self.assertEqual(moved["lines"][1]["text"],"Đi thôi!")
        self.assertEqual(set(d.remove_turn(moved,2)["characters"]),{"Đinh"})
        for bad in ("Không có tên","Đinh: "+"a"*241,"\n".join(["Đinh: A"]*41),"Đinh: A\nđinh: B"):
            with self.assertRaises(ValueError):d.parse_script(bad)

    def test_sliders_bounds_steps_and_imported_precision(self):
        from local_dialogue_gui import SLIDER_SPECS,slider_value,slider_label
        for name,(_,lo,hi,step,_,_) in SLIDER_SPECS.items():
            with self.subTest(name=name):
                self.assertEqual(slider_value(name,lo-100),lo)
                self.assertEqual(slider_value(name,hi+100),hi)
                self.assertAlmostEqual(slider_value(name,lo+step*1.1),lo+step)
                for bad in (float("nan"),float("inf"),"85SSAAS"):
                    with self.assertRaises(ValueError):slider_value(name,bad)
        self.assertEqual(slider_value("speed",.854),.85)
        self.assertEqual(slider_value("pause",.68),.7)
        self.assertEqual(slider_label("speed",.854),"0.854×")
        self.assertEqual(slider_label("pitch",3.5),"+3.5 bán âm")
        self.assertEqual(slider_label("strength",65),"65%")
        self.assertEqual(slider_label("volume",-2.5),"-2.5 dB")

    def test_fit_scene_nine_seconds_into_eight_preserves_roles_and_effects(self):
        d=self.d
        self.project["lines"]=[
            d.make_line("Đinh","Canh vua canh",speed=.93,pause=.3),
            d.make_line("Ninh","Em xin lỗi nhé.",pause=.3,changer={"preset":"child","pitch":2.5,"strength":65,"volume":-2}),
            d.make_line("Đinh","Mình đi uống cà phê nhé?",pause=.3),
            d.make_line("Ninh","Vâng, đi thôi anh! [cười]",pause=0),
        ]
        original=d.validate_project(self.project)
        take=self.render()
        self.assertAlmostEqual(take.audio.seconds,9.14,places=2)
        plan=d.scene_fit_plan(self.project,take,8)
        self.assertLessEqual(plan.estimated_seconds,7.92+1e-8)
        self.assertEqual(self.project,original)
        before=(take.audio.path.read_bytes(),take.audio.srt.read_bytes())
        out=self.root/"Vừa cảnh.wav"
        result=d.fit_dialogue_take(self.client,out,self.project,take,8,catalog=self.keys)
        self.assertLessEqual(result.take.audio.seconds,8)
        self.assertEqual(result.attempts,1);self.assertEqual(result.project,plan.project)
        self.assertEqual(result.project["characters"],original["characters"])
        for old,new in zip(original["lines"],result.project["lines"]):
            self.assertEqual((old["speaker"],old["text"],old["changer"]),(new["speaker"],new["text"],new["changer"]))
            self.assertLessEqual(new["pause"],old["pause"])
            self.assertGreaterEqual(new["speed"],old["speed"])
            self.assertLessEqual(new["speed"],1.25)
        self.assertEqual(result.project["lines"][-1]["pause"],0)
        self.assertEqual((take.audio.path.read_bytes(),take.audio.srt.read_bytes()),before)
        self.assertIn("Vâng, đi thôi anh! [cười]",out.with_suffix(".srt").read_text(encoding="utf-8"))
        self.assertEqual(result.take.verify(),result.take)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_microfit_three_milliseconds_over_budget_no_voice_regeneration(self):
        from creative_studio_lite import timecode,probe
        from voice_video_bridge import digest
        from local_dialogue_gui import scene_delta_label
        d=self.d
        self.project["lines"]=[
            d.make_line("Đinh","Em đến rồi à?",speed=1.25,pause=0),
            d.make_line("Ninh","Em xin lỗi nhé.",speed=1.20,pause=0),
            d.make_line("Đinh","Đi uống cà phê nhé?",speed=1.25,pause=0),
            d.make_line("Ninh","Vâng, đi thôi anh! [cười]",speed=1.16,pause=0),
        ]
        p=d.validate_project(self.project,draft=False)
        audio=self.root/"Sát giới hạn.wav";srt=audio.with_suffix(".srt")
        subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i",
                        "sine=frequency=440:sample_rate=48000:duration=8.003",str(audio)],check=True,timeout=30)
        bounds=[0,2363,4170,6610,8003]
        turns=tuple(d.TurnTiming(i+1,line["speaker"],line["text"],bounds[i],bounds[i+1])
                    for i,line in enumerate(p["lines"]))
        caption="\n".join(f"{t.speaker}: {t.text}" for t in turns)
        srt.write_text("\n".join(f"{t.number}\n{timecode(t.start_ms)} --> {timecode(t.end_ms)}\n{t.speaker}: {t.text}\n" for t in turns),encoding="utf-8")
        take=d.DialogueTake(d.LocalTake(audio,caption,8.003,digest(audio),srt,digest(srt)),turns).verify()
        before=(audio.read_bytes(),srt.read_bytes())
        self.assertEqual(scene_delta_label(8.003-8),"Vượt 3 ms")
        self.assertIsNone(d.microfit_target(8.14,8,"wav"))
        self.assertIsNone(d.microfit_target(.103,.1,"wav"))
        with patch.object(self.client,"dialogue",side_effect=AssertionError("Must not regenerate for 3ms")):
            for fmt in ("wav","mp3"):
                with self.subTest(fmt=fmt):
                    result=d.fit_dialogue_take(self.client,self.root/("Căn tinh-"+fmt+"."+fmt),p,take,8,catalog=self.keys)
                    self.assertEqual(result.attempts,0)
                    self.assertGreater(result.correction_rate,1)
                    self.assertLessEqual(result.correction_rate,1.02)
                    self.assertLessEqual(result.take.audio.seconds,8)
                    data=probe(result.take.audio.path,shutil.which("ffprobe"))
                    self.assertLessEqual(float(data["format"]["duration"]),8)
                    self.assertLessEqual(result.take.turns[-1].end_ms,8000)
                    d.verify_timeline(result.project,d._fit_timing_receipt(result.take),result.take.audio.srt)
                    d.timeline_revision(result.project,result.take,result.project)
                    self.assertEqual(result.project["characters"],p["characters"])
                    for old,new in zip(p["lines"],result.project["lines"]):
                        for key in ("speaker","text","changer","speed"):self.assertEqual(old[key],new[key])
                        self.assertLessEqual(new["pause"],.001)
                    self.assertEqual((audio.read_bytes(),srt.read_bytes()),before)
                    self.assertEqual(result.take.verify(),result.take)
                    if fmt=="wav":wav_result=result
            out=self.root/"Invalid.wav"
            with self.assertRaises(ValueError):
                d.fit_dialogue_take(self.client,out,p,take,8,catalog=self.keys,measure=lambda _:8.01)
            self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".srt").exists())
        clip=self.root/"Cảnh 8s.mp4"
        subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i",
                        "color=c=blue:s=160x90:r=30:d=8","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
        spec=d.make_scene_preview(clip,0,1,0,"9:16",0,100)
        output=self.root/"Xem thử căn tinh.mp4"
        self.assertEqual(d.render_scene_preview(spec,wav_result.take,output),output.resolve())
        data=probe(output,shutil.which("ffprobe"))
        self.assertTrue(any(x.get("codec_type")=="audio" for x in data["streams"]))
        self.assertEqual((audio.read_bytes(),srt.read_bytes()),before)

    def test_fit_uses_gaps_before_speed_and_rejects_impossible_duration(self):
        d=self.d;take=self.render()
        plan=d.scene_fit_plan(self.project,take,.8)
        self.assertEqual([x["speed"] for x in plan.project["lines"]],[1,1])
        self.assertLess(plan.project["lines"][0]["pause"],.3)
        self.assertEqual(d.scene_fit_plan(self.project,take,1).project,self.project)
        out=self.root/"Impossible.wav"
        with self.assertRaises(ValueError):d.fit_dialogue_take(self.client,out,self.project,take,.25,catalog=self.keys)
        self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".srt").exists())
        take.verify()

    def test_fit_rejects_stale_timing_and_never_overwrites_or_publishes_failed_trials(self):
        d=self.d;take=self.render();before=self.project.copy()
        changed=d.validate_project(self.project);changed["lines"][1]["text"]="Sửa lời thoại"
        with self.assertRaises(ValueError):d.scene_fit_plan(changed,take,.8)
        out=self.root/"Vừa cảnh.wav"
        out.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):d.fit_dialogue_take(self.client,out,self.project,take,.8,catalog=self.keys)
        self.assertEqual(out.read_bytes(),b"keep");out.unlink()
        # This fixture deliberately ignores speed. The measured result must
        # not be published merely because the estimate was within the budget.
        with self.assertRaises(ValueError):d.fit_dialogue_take(self.client,out,self.project,take,.65,catalog=self.keys)
        self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".srt").exists())
        with self.assertRaises(ValueError):d.fit_dialogue_take(self.client,out,self.project,take,.8,catalog=self.keys,measure=lambda _:None)
        self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".srt").exists())
        self.assertEqual(self.project,before);take.verify()

    def test_scene_budget_reserves_transition_and_requires_video_stream_duration(self):
        from creative_studio_lite import TRANSITIONS
        d=self.d;clip=self.root/"clip.mp4";clip.write_bytes(b"fixture")
        fade=next(x for x in TRANSITIONS.values() if 0<x<1000)
        data={"streams":[{"codec_type":"video","duration":"8.0"},{"codec_type":"audio","duration":"10"}],"format":{"duration":"10"}}
        self.assertAlmostEqual(d.scene_dialogue_budget(clip,1,3,fade,inspect=lambda _:data),8-2*fade/1000)
        self.assertAlmostEqual(d.scene_dialogue_budget(clip,0,3,fade,inspect=lambda _:data),8-fade/1000)
        self.assertEqual(d.scene_dialogue_budget(clip,0,1,0,inspect=lambda _:data),8)
        del data["streams"][0]["duration"]
        self.assertIsNone(d.scene_dialogue_budget(clip,0,1,0,inspect=lambda _:data))
        self.assertIsNone(d.scene_dialogue_budget(None,0,1,0))

    def test_timeline_adjustments_are_estimates_until_new_render(self):
        d=self.d;take=self.render()
        before=(take.audio.path.read_bytes(),take.audio.srt.read_bytes())
        draft=d.validate_project(self.project)
        draft["lines"][0]["pause"]=.1;draft["lines"][1]["speed"]=1.2
        revision=d.timeline_revision(self.project,take,draft)
        rows,seconds=d.estimate_timeline(self.project,revision,take.turns)
        self.assertEqual([(t.start_ms,t.end_ms) for t in rows],[(0,300),(400,650)])
        self.assertAlmostEqual(seconds,.65)
        self.assertEqual(take.turns[1].start_ms,600)
        # Fixture ignores speed, so the real new PCM length differs from estimate.
        out=self.root/"Timeline mới.wav"
        actual=d.render_dialogue_take(self.client,out,revision,catalog=self.keys)
        self.assertEqual([(t.start_ms,t.end_ms) for t in actual.turns],[(0,300),(400,700)])
        self.assertEqual((take.audio.path.read_bytes(),take.audio.srt.read_bytes()),before)
        self.assertEqual(self.project["lines"][0]["pause"],.3)
        for key,value in (("text","Changed"),("changer",{"preset":"robot","pitch":0,"strength":100,"volume":0}),("pause",.2)):
            changed=d.validate_project(draft);changed["lines"][-1][key]=value
            with self.assertRaises(ValueError):d.timeline_revision(self.project,take,changed)
        # Changed voice assignment must also be rejected.
        changed=d.validate_project(draft);changed["characters"]["Đinh"]=self.keys[1]
        with self.assertRaises(ValueError):d.timeline_revision(self.project,take,changed)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_scene_preview_real_mp4_reserves_overlap_shifts_cues_and_keeps_source(self):
        import wave
        from creative_studio_lite import assemble,probe
        from assembly_workflow import read_subtitles
        d=self.d;clip=self.root/"Cảnh 2.mp4"
        subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=c=blue:s=160x90:r=30:d=1.8",
                       "-f","lavfi","-i","sine=frequency=440:duration=1.8","-c:v","libx264","-pix_fmt","yuv420p",
                       "-c:a","aac","-shortest",str(clip)],check=True,timeout=30)
        take=self.render();spec=d.make_scene_preview(clip,1,3,200,"9:16",25,83)
        originals=(clip.read_bytes(),take.audio.path.read_bytes(),take.audio.srt.read_bytes())
        def inspect(files,output,**kwargs):
            self.assertEqual(files,[clip.resolve()])
            self.assertEqual((kwargs["ambient_volume"],kwargs["voice_volume"]),(25,83))
            self.assertTrue(kwargs["preview"])
            _,_,intervals=read_subtitles(kwargs["subtitles"],include_intervals=True)
            self.assertEqual(intervals,((.2,.5),(.8,1.1)))
            with wave.open(str(kwargs["audio"]),"rb") as audio:
                rate=audio.getframerate();self.assertEqual(rate,48000)
                self.assertEqual(audio.readframes(rate//5),b"\0"*(rate//5*4))
                self.assertTrue(any(audio.readframes(300)))
            return assemble(files,output,**kwargs)
        output=self.root/"Xem thử.mp4"
        with patch("creative_studio_lite.assemble",side_effect=inspect) as renderer:
            self.assertEqual(d.render_scene_preview(spec,take,output),output.resolve())
            self.assertEqual(renderer.call_count,1)
        data=probe(output,shutil.which("ffprobe"))
        self.assertTrue(any(x.get("codec_name")=="h264" and x.get("width")==360 and x.get("height")==640 for x in data["streams"]))
        self.assertTrue(any(x.get("codec_type")=="audio" for x in data["streams"]))
        self.assertEqual((clip.read_bytes(),take.audio.path.read_bytes(),take.audio.srt.read_bytes()),originals)
        old=output.read_bytes()
        with self.assertRaises(FileExistsError):d.render_scene_preview(spec,take,output)
        self.assertEqual(output.read_bytes(),old)
        clip.write_bytes(originals[0]+b"changed")
        with self.assertRaises(ValueError):d.render_scene_preview(spec,take,self.root/"Stale.mp4")
        self.assertFalse((self.root/"Stale.mp4").exists())

    def test_project_roundtrip_and_exclusive_save(self):
        file=self.root/"project.json"
        self.d.save_project(self.project,file)
        self.assertEqual(self.d.read_project(file),self.project)
        with self.assertRaises(ValueError):self.d.save_project(self.project,file)
        bad=self.root/"bad.json"
        bad.write_text('{"kind":"a","kind":"b"}',encoding="utf-8")
        with self.assertRaises(ValueError):self.d.read_project(bad)

    def test_recall_only_exact_missing_voice_for_mode_and_catalog(self):
        p=self.d.parse_script("Đinh: A\nNinh: B")
        p["characters"]["Ninh"]=self.keys[1]
        saved={"đinh":{"mode":"v3turbo","key":self.keys[0]},"ninh":{"mode":"v3turbo","key":self.keys[0]}}
        loaded,count=self.d.apply_saved_roles(p,saved,self.keys)
        self.assertEqual(count,1);self.assertEqual(loaded["characters"],self.project["characters"])
        self.assertIsNone(p["characters"]["Đinh"])

    def test_exact_timeline_srt_and_final_gap(self):
        self.project["lines"][-1]["pause"]=.125
        take=self.render()
        self.assertEqual([(t.speaker,t.start_ms,t.end_ms) for t in take.turns],[("Đinh",0,300),("Ninh",600,900)])
        self.assertAlmostEqual(take.audio.seconds,1.025)
        self.assertEqual(take.verify(),take)
        self.assertIn("Ninh: Chào anh!",take.audio.srt.read_text(encoding="utf-8"))
        before=take.audio.path.read_bytes()
        with self.assertRaises(FileExistsError):self.render()
        self.assertEqual(take.audio.path.read_bytes(),before)
        take.audio.srt.write_text("changed",encoding="utf-8")
        with self.assertRaises(ValueError):take.verify()

    def test_timeline_gap_and_subtitle_mismatch_never_publish(self):
        for text in ("bad timeline","bad srt","bad gap"):
            self.project["lines"][0]["text"]=text
            with self.assertRaises(ValueError):self.render()
            self.assertFalse((self.root/"Hội thoại.wav").exists())
            self.assertFalse((self.root/"Hội thoại.srt").exists())

    def test_profile_consent_and_missing_voice(self):
        self.project["characters"]["Đinh"]=None
        with self.assertRaises(ValueError):self.render()
        self.project["characters"]["Đinh"]="preset:v3turbo:missing"
        with self.assertRaises(ValueError):self.render()
        self.project["characters"]["Đinh"]=self.keys[2]
        with self.assertRaises(ValueError):self.render()
        self.assertTrue(self.render(consent=True).audio.path.is_file())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_actual_ffmpeg_movie_with_two_turn_subtitles(self):
        from creative_studio_lite import assemble,probe
        clip=self.root/"shot-001.mp4"
        subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=c=blue:s=160x90:r=30:d=1.5",
                       "-f","lavfi","-i","sine=frequency=440:duration=1.5","-c:v","libx264","-pix_fmt","yuv420p",
                       "-c:a","aac","-shortest",str(clip)],check=True,timeout=30)
        take=self.render()
        with patch.object(bridge,"_request",side_effect=AssertionError("AL HTTP must not run")):
            movie=assemble([clip],self.root/"movie.mp4",mute=True,audio=take.audio.path,subtitles=take.audio.srt,
                            ambient_volume=25,preview=True,progress=lambda _:None)
        info=probe(movie,shutil.which("ffprobe"))
        self.assertTrue(any(x["codec_type"]=="audio" for x in info["streams"]))
        self.assertAlmostEqual(float(info["format"]["duration"]),1.5,delta=.1)
        take.verify()

class SceneDialogueTimelineTests(unittest.TestCase):
    def setUp(self):
        import json
        from scene_dialogue import from_srt
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.audio=self.root/"Đinh Ninh.wav"
        with wave.open(str(self.audio),"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
            w.writeframes((b"\x00\x10\x00\xf0"*3600)+b"\x00\x00"*7200+(b"\x00\x10\x00\xf0"*3600))
        self.srt=self.audio.with_suffix(".srt")
        self.srt.write_text("1\n00:00:00,000 --> 00:00:00,300\nĐinh: Chào em!\n\n2\n00:00:00,600 --> 00:00:00,900\nNinh: Chào anh!\n",encoding="utf-8")
        self.timed=from_srt(self.audio,self.srt)
        self.clips=[self.root/f"shot-{n:03}.mp4" for n in (1,2)]
        for p in self.clips:p.write_bytes(b"fixture video")

    def test_project_v3_roundtrip_and_embedded_srt_survives_removal(self):
        import json
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        p=EditProject(tuple(self.clips),dialogue={self.clips[0]:(self.audio,self.timed),self.clips[1]:(self.audio,"Chào!")},manual_order=True)
        path=save_edit_project(self.root/"film.cstudio.json",p)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schemaVersion"],3)
        self.srt.unlink()
        self.assertEqual(load_edit_project(path),p)
        self.audio.write_bytes(self.audio.read_bytes()+b"changed")
        with self.assertRaises(ValueError):load_edit_project(path)

    def test_reject_overlap_wrong_audio_and_invalid_cue_duration(self):
        from scene_dialogue import SceneDialogue,SceneCue,from_srt
        with self.assertRaises(ValueError):
            SceneDialogue(self.timed.audio_sha256,(SceneCue(0,300,"A"),SceneCue(200,350,"B")))
        other=self.root/"different.wav";other.write_bytes(self.audio.read_bytes())
        with self.assertRaises(ValueError):from_srt(other,self.srt)
        with self.assertRaises(ValueError):self.timed.check_duration(899,800)
        with self.assertRaises(ValueError):self.timed.check_duration(890)
        self.assertEqual(SceneDialogue.decode(self.timed.encode()),self.timed)

    def test_numbered_scene_revision_preserves_others_and_legacy_type(self):
        from comfy_bridge import revise_movie_scene_dialogue,checked_numbered_movie_dialogue
        old={2:(self.audio,"Không đổi")}
        rows,text=revise_movie_scene_dialogue(old,"",2,1,take=self.audio,caption=self.timed)
        self.assertEqual(text,"");self.assertEqual(rows[1],(self.audio,self.timed))
        self.assertEqual(rows[2],old[2])
        self.assertEqual(checked_numbered_movie_dialogue(rows,2),rows)
        updated,_=revise_movie_scene_dialogue(rows,"",2,1)
        self.assertEqual(updated,old)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_real_render_two_scenes_with_exact_shifted_cues_and_fade(self):
        import creative_studio_lite as engine
        for clip in self.clips:
            subprocess.run([shutil.which("ffmpeg"),"-y","-v","error","-f","lavfi","-i","color=c=blue:s=160x90:r=30:d=1.5",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
        project=engine.EditProject(tuple(self.clips),ratio="16:9",transition_ms=200,
             dialogue={c:(self.audio,self.timed) for c in self.clips})
        draft=engine.save_edit_project(self.root/"movie.cstudio.json",project)
        rendered=[];original=engine.build_dialogue
        def spy(*args,**kwargs):
            result=original(*args,**kwargs);rendered.append(result[1:]);return result
        with patch.object(engine,"build_dialogue",side_effect=spy),patch.object(bridge,"_request",side_effect=AssertionError("No online provider")):
            out=engine.render_edit_project(draft,self.root/"movie.mp4",progress=lambda _:None,verify=True)
        captions,intervals=rendered[0]
        self.assertIn("00:00:00,000 --> 00:00:00,300",captions[0])
        self.assertIn("00:00:00,600 --> 00:00:00,900",captions[0])
        self.assertIn("00:00:01,500 --> 00:00:01,800",captions[0])
        self.assertIn("00:00:02,100 --> 00:00:02,400",captions[0])
        self.assertEqual(intervals,[(0,.3),(.6,.9),(1.5,1.8),(2.1,2.4)])
        info=engine.probe(out,shutil.which("ffprobe"))
        self.assertAlmostEqual(float(info["format"]["duration"]),2.8,delta=.1)
        self.assertTrue(any(x["codec_type"]=="audio" for x in info["streams"]))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg needed")
    def test_long_cue_is_rejected_before_publication(self):
        from scene_dialogue import SceneDialogue,SceneCue
        from creative_studio_lite import assemble
        clip=self.clips[0]
        subprocess.run([shutil.which("ffmpeg"),"-y","-v","error","-f","lavfi","-i","color=c=blue:s=160x90:r=30:d=1.5",
                        "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
        invalid=SceneDialogue(self.timed.audio_sha256,(SceneCue(0,1200,"Quá dài"),))
        out=self.root/"invalid.mp4"
        with self.assertRaises(ValueError):assemble([clip],out,mute=True,dialogue={clip:(self.audio,invalid)},preview=True,progress=lambda _:None)
        self.assertFalse(out.exists())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
class QuickVoiceTests(unittest.TestCase):
    def setUp(self):
        import quick_voice as q
        self.q=q;self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.video=self.root/"source.mp4"
        self.voice=self.root/"voice.wav";self.bed=self.root/"bed.wav"
        for path,hz in ((self.voice,440),(self.bed,880)):
            self.ff("-f","lavfi","-i",f"sine=frequency={hz}:sample_rate=44100:duration=2","-c:a","pcm_s16le",path)
        self.ff("-f","lavfi","-i","testsrc2=s=160x90:r=25:d=2","-i",self.voice,"-i",self.bed,
                "-filter_complex","[1:a][2:a]amix=inputs=2:normalize=0[a]","-map","0:v","-map","[a]",
                "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",self.video)
        self.info=q.inspect_clip(self.video)
    def ff(self,*args):
        return subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-nostdin","-y",*map(str,args)],timeout=30)
    def md5(self,path):
        return self.ff("-i",path,"-map","0:v:0","-f","md5","-")
    def strength(self,path,frequency,start,end):
        import math,array
        raw=self.ff("-i",path,"-map","0:a:0","-ac","1","-ar","48000","-f","s16le","-")
        pcm=array.array("h");pcm.frombytes(raw)
        import sys
        if sys.byteorder!="little":pcm.byteswap()
        p=pcm[round(start*48000):round(end*48000)]
        a=sum(x*math.sin(2*math.pi*frequency*i/48000) for i,x in enumerate(p))
        b=sum(x*math.cos(2*math.pi*frequency*i/48000) for i,x in enumerate(p))
        return 2*math.hypot(a,b)/len(p)
    def test_extract_and_keep_source(self):
        q=self.q;before=self.video.read_bytes();out=self.root/"extract.wav"
        q.extract_audio(self.info,out)
        self.assertEqual(len(q._pcm(out)),2*48000*4)
        with self.assertRaises(FileExistsError):q.extract_audio(self.info,out)
        self.assertEqual(self.video.read_bytes(),before)
        result=q.render_quick(self.info,[q.Turn(0,2000,"Xin chào","Đinh")],self.root/"keep.mp4")
        self.assertEqual(self.md5(self.video),self.md5(result.movie))
        self.assertIn("00:00:02,000",result.srt.read_text())
    def test_mixed_background_survives_effect_and_original_video(self):
        q=self.q;before=self.video.read_bytes()
        turns=[q.Turn(0,1000,"Xin chào","Đinh"),q.Turn(1000,2000,"Chào anh","Ninh","effect","bright")]
        out=self.root/"new.mp4"
        with self.assertRaisesRegex(ValueError,"tách thoại/nền"):q.render_quick(self.info,turns,out)
        result=q.render_quick(self.info,turns,out,speech=self.voice,background=self.bed)
        self.assertEqual(result.changed,1);self.assertEqual(self.md5(self.video),self.md5(out))
        self.assertEqual(self.video.read_bytes(),before)
        reference=q.extract_audio(self.info,self.root/"normalized.wav")
        for start,end in ((.1,.85),(1.15,1.8)):
            self.assertGreater(self.strength(out,880,start,end),self.strength(reference,880,start,end)*.90)
        self.assertGreater(self.strength(out,440,.1,.85),1000)
        self.assertGreater(self.strength(out,440*2**(4/12),1.15,1.8),600)
        self.assertLess(self.strength(out,440,1.15,1.8),400)
        self.assertEqual(q.inspect_clip(out).frames,self.info.frames)
    def test_replace_reject_overlong_and_validate_srt(self):
        q=self.q;out=self.root/"new.mp4"
        t=q.Turn(0,500,"Khác","Đinh","replace",replacement=self.voice)
        with self.assertRaisesRegex(ValueError,"dài hơn"):q.render_quick(self.info,[t],out,clean_voice=True)
        self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".srt").exists())
        srt=self.root/"dialogue.srt";srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nĐinh: Xin chào\n\n2\n00:00:01,000 --> 00:00:02,000\nNinh: Chào anh\n",encoding="utf-8")
        rows=q.load_turns(srt,self.info);self.assertEqual(rows[1].speaker,"Ninh")
        with self.assertRaises(ValueError):q.checked_turns([rows[0],q.Turn(999,2000,"Chồng")],self.info)
        with self.assertRaises(ValueError):q.checked_turns([q.Turn(0,2001,"Vượt")],self.info)
    def test_automatic_ducking_recovery_and_bypass(self):
        from array import array
        q=self.q;event=threading.Event()
        frames=3*q.RATE;voice=array("h",[0])*(frames*2)
        voice[round(.5*q.RATE)*2:round(1.5*q.RATE)*2]=array("h",[3000])*(q.RATE*2)
        bed=array("h",[1000])*(frames*2)
        v=q._pcm_bytes(voice);b=q._pcm_bytes(bed)
        self.assertEqual(q._scaled_background(v,b,100,0,event),b)
        a=q._pcm_array(q._scaled_background(v,b,100,8,event))
        self.assertEqual(a[100],1000)
        self.assertTrue(390<=a[round(1.0*q.RATE)*2]<=410)
        self.assertGreater(a[round(2.4*q.RATE)*2],985)
        self.assertLess(a[round(1.7*q.RATE)*2],800)
        self.assertEqual(q._pcm_array(q._scaled_background(v,b,50,0,event))[40000],500)
        self.assertEqual(q._adjust_unchanged_mix(v,b,b),v)
        event.set()
        with self.assertRaises(RuntimeError):q._scaled_background(v,b,100,8,event)
    def test_ducking_requires_stems_and_changes_only_bed(self):
        q=self.q
        out=self.root/"ducked.mp4";turns=[q.Turn(0,2000,"Xin chào")]
        with self.assertRaisesRegex(ValueError,"hai stem"):
            q.render_quick(self.info,turns,out,duck_db=8)
        self.assertFalse(out.exists())
        ref=q.extract_audio(self.info,self.root/"normalized.wav")
        q.render_quick(self.info,turns,out,speech=self.voice,background=self.bed,duck_db=8)
        self.assertEqual(self.md5(self.video),self.md5(out))
        ratio=self.strength(out,440,.5,1.5)/self.strength(ref,440,.5,1.5)
        self.assertTrue(.90<ratio<1.10,ratio)
        ratio=self.strength(out,880,.5,1.5)/self.strength(ref,880,.5,1.5)
        self.assertTrue(.30<ratio<.53,ratio)
    def test_group_edit_preserves_other_turn_contents_and_private_recording(self):
        from dataclasses import replace
        q=self.q
        rows=[q.Turn(0,600,"Câu 1","Nhóm B"),q.Turn(600,1200,"Câu 2","Nhóm B","replace",replacement=self.voice),
              q.Turn(1200,1600,"Câu 3","Nhóm B"),q.Turn(1600,2000,"Câu 4","Nhóm A")]
        updated=q.group_edit(rows,0,replace(rows[0],speaker="Ninh",action="effect",pitch=2),self.info)
        self.assertEqual(updated[1].replacement,self.voice);self.assertEqual(updated[1].action,"replace")
        self.assertEqual(updated[2].text,"Câu 3");self.assertEqual(updated[2].pitch,2)
        self.assertEqual(updated[2].speaker,"Ninh");self.assertEqual(updated[3],rows[3])
        self.assertEqual([(t.start_ms,t.end_ms) for t in updated],[(t.start_ms,t.end_ms) for t in rows])
        with self.assertRaises(ValueError):q.group_edit(rows,0,replace(rows[0],action="replace",replacement=self.voice),self.info)
    def test_timeline_drag_clamps_keeps_source_and_restores(self):
        from dataclasses import replace
        q=self.q
        rows=[q.Turn(100,500,"Câu mới","Đinh","replace",replacement=self.voice),
              q.Turn(1400,1800,"Giữ nguyên","Ninh")]
        moved=q.move_turn(rows,0,1200,self.info)
        self.assertEqual((moved[0].start_ms,moved[0].end_ms),(1000,1400))
        self.assertEqual(q.source_span(moved[0]),(100,500))
        again=q.move_turn(moved,0,750,self.info)
        self.assertEqual(q.source_span(again[0]),(100,500))
        self.assertEqual(again[0].start_ms,750)
        self.assertEqual(again[1],rows[1])
        self.assertEqual(q.move_turn(again,0,100,self.info),tuple(rows))
        self.assertEqual(q.move_turn(again,0,-500,self.info)[0].start_ms,0)
        with self.assertRaisesRegex(ValueError,"bản thu mới"):q.move_turn(rows,1,700,self.info)
        with self.assertRaisesRegex(ValueError,"mốc nguồn"):q.checked_turns([replace(again[0],end_ms=1100),again[1]],self.info)
        with self.assertRaisesRegex(ValueError,"chồng"):q.checked_turns([replace(again[0],source_start_ms=1400,source_end_ms=1800),again[1]],self.info)

    def test_shifted_dialogue_removes_old_voice_keeps_ambient_and_srt(self):
        q=self.q;before=self.video.read_bytes();take=self.root/"new-voice.wav"
        self.ff("-f","lavfi","-i","sine=frequency=660:sample_rate=48000:duration=0.4","-c:a","pcm_s16le",take)
        row=q.Turn(100,500,"Lời mới","Đinh","replace",replacement=take)
        moved=q.move_turn([row],0,900,self.info)
        out=q.render_quick(self.info,moved,self.root/"shift.mp4",speech=self.voice,background=self.bed)
        self.assertEqual(self.md5(out.movie),self.md5(self.video));self.assertEqual(self.video.read_bytes(),before)
        self.assertIn("00:00:00,900 --> 00:00:01,300",out.srt.read_text())
        self.assertLess(self.strength(out.movie,440,.17,.43),300)
        self.assertGreater(self.strength(out.movie,660,.96,1.24),1500)
        self.assertLess(self.strength(out.movie,440,.96,1.24),300)
        self.assertGreater(self.strength(out.movie,440,1.5,1.8),1500)
        for start,end in ((.17,.43),(.96,1.24),(1.5,1.8)):
            self.assertGreater(self.strength(out.movie,880,start,end),1500)
        image=q.preview_video_frame(self.info,900,self.root/"frame.png",threading.Event())
        self.assertEqual(image.read_bytes()[:8],b"\x89PNG\r\n\x1a\n")
        self.assertEqual(q.inspect_clip(out.movie).frames,self.info.frames)

    def test_batch_voice_group_plan_saved_ids_and_consent(self):
        q=self.q
        rows=[q.Turn(0,400,"Một","Đinh"),q.Turn(400,800,"Hai","Ninh","effect","bright"),
              q.Turn(800,1200,"Ba","Đinh","replace",replacement=self.voice),
              q.Turn(1200,1600,"","Ninh"),q.Turn(1600,2000,"Năm","")]
        a="preset:v3turbo:1";b="profile:"+"a"*32
        groups=q.batch_roles(rows)
        self.assertEqual(groups,{"Đinh":[0],"Ninh":[1,3]})
        setting={"install":str(self.root),"characters":{"đinh":{"mode":"v3turbo","key":a,"speed":.95,"format":"wav"},
                 "ninh":{"mode":"v3turbo","key":"preset:v3turbo:missing","speed":1.0,"format":"wav"}}}
        self.assertEqual(q.saved_batch_choices(groups,"v3turbo",[a,b],self.root,setting),{"Đinh":q.BatchVoiceChoice(a,.95)})
        self.assertEqual(q.saved_batch_choices(groups,"v3turbo",[a,b],self.root/"another",setting),{})
        indices,plan=q.batch_voice_plan(self.info,rows,"v3turbo",{"Đinh":q.BatchVoiceChoice(a)},[a,b])
        self.assertEqual(indices,(0,));self.assertEqual(plan["lines"][0]["pause"],0)
        with self.assertRaisesRegex(ValueError,"chưa có lời"):
            q.batch_voice_plan(self.info,rows,"v3turbo",{"Ninh":q.BatchVoiceChoice(b)},[a,b],consent=True)
        with self.assertRaisesRegex(ValueError,"quyền"):
            q.batch_voice_plan(self.info,rows,"v3turbo",{"Đinh":q.BatchVoiceChoice(b)},[a,b])
        with self.assertRaisesRegex(ValueError,"danh mục"):
            q.batch_voice_plan(self.info,rows,"v3turbo",{"Đinh":q.BatchVoiceChoice(a)},[b])

    def batch_client(self,worker=DIALOGUE_WORKER):
        import sys
        from voice_video_bridge import VoiceClient
        install=self.root/"voice-install";install.mkdir();(install/"voice_cli.py").write_text(worker,encoding="utf-8")
        return VoiceClient(install,python_exe=sys.executable,timeout=15)

    def test_batch_voice_real_bridge_and_export_same_video(self):
        q=self.q;client=self.batch_client()
        rows=(q.Turn(0,500,"Một","Đinh","effect","deep",pitch=1),q.Turn(500,1000,"Hai","Ninh"),
              q.Turn(1000,1500,"Ba","Đinh"),q.Turn(1500,2000,"Bốn","Đinh","replace",replacement=self.voice))
        # Last existing take is deliberately longer than its slot; batch must
        # preserve it, and export only first three turns for this media check.
        path=self.root/"batch";path.mkdir()
        catalog=[r["key"] for r in client.catalog()]
        result=q.render_batch_voices(self.info,rows,client,path,"v3turbo",
            {"Đinh":q.BatchVoiceChoice(catalog[0]),"Ninh":q.BatchVoiceChoice(catalog[1])},catalog)
        self.assertEqual([x[0] for x in result.generated],[0,1,2])
        self.assertEqual(result.turns[-1],rows[-1]);self.assertEqual(result.turns[0].effect,"deep")
        self.assertEqual(result.turns[0].pitch,1)
        self.assertEqual([(t.start_ms,t.end_ms,t.text,t.speaker) for t in result.turns],
                         [(t.start_ms,t.end_ms,t.text,t.speaker) for t in rows])
        self.assertEqual(len(set(t.replacement for t in result.turns[:3])),3)
        preview=self.root/"preview-batch";preview.mkdir()
        self.assertEqual(len(q._pcm(q.preview_replacement(self.info,result.turns[0],preview,threading.Event()))),500*48*4)
        movie=q.render_quick(self.info,result.turns[:3],self.root/"batch.mp4",speech=self.voice,background=self.bed,duck_db=8)
        self.assertEqual(self.md5(self.video),self.md5(movie.movie))
        self.assertEqual(movie.changed,3);self.assertEqual(q.inspect_clip(movie.movie).frames,self.info.frames)

    def test_batch_voice_retry_measured_speed_then_atomic_failure(self):
        q=self.q
        worker=DIALOGUE_WORKER.replace("frames=7200","frames=round((.59 if line['text']=='Thử' else 1.5 if line['text']=='Dài' else .30)*24000/line['speed'])")
        client=self.batch_client(worker);catalog=[r["key"] for r in client.catalog()]
        settings={"Đinh":q.BatchVoiceChoice(catalog[0])}
        rows=(q.Turn(0,500,"Thử","Đinh"),q.Turn(500,1000,"Ngắn","Đinh"))
        folder=self.root/"retry";folder.mkdir()
        result=q.render_batch_voices(self.info,rows,client,folder,"v3turbo",settings,catalog)
        self.assertGreater(result.generated[0][2],1.0)
        self.assertEqual(result.generated[1][2],1.0)
        self.assertEqual(result.turns[0].start_ms,0);self.assertEqual(result.turns[0].end_ms,500)
        bad=self.root/"bad-batch";bad.mkdir()
        rows=(q.Turn(0,500,"Ngắn","Đinh"),q.Turn(500,1000,"Dài","Đinh"))
        with self.assertRaisesRegex(ValueError,"Đoạn 2"):
            q.render_batch_voices(self.info,rows,client,bad,"v3turbo",settings,catalog)
        self.assertFalse(any(bad.iterdir()));self.assertEqual(rows[0].action,"keep")
        cancelled=threading.Event();cancelled.set();skip=self.root/"cancel-batch";skip.mkdir()
        with self.assertRaisesRegex(RuntimeError,"dừng"):
            q.render_batch_voices(self.info,rows,client,skip,"v3turbo",settings,catalog,cancelled=cancelled)
        self.assertFalse(any(skip.iterdir()))

    def test_recognition_keeps_only_unambiguous_group_label(self):
        q=self.q
        groups=[q.Turn(0,900,"","Nhóm A"),q.Turn(1000,1900,"","Nhóm B")]
        recognized=[q.Turn(0,700,"Một"),q.Turn(750,1250,"Hai"),q.Turn(1300,1800,"Ba")]
        rows=q.label_recognized_turns(recognized,groups,self.info)
        self.assertEqual([r.speaker for r in rows],["Nhóm A","","Nhóm B"])
        self.assertEqual([r.text for r in rows],["Một","Hai","Ba"])
    def test_analyzer_parent_validates_reconstruction_and_preview(self):
        import sys
        q=self.q;folder=self.root/"analysis";folder.mkdir()
        def fake(args,cwd,cancelled,env,deadline,label):
            raw=q._pcm(cwd/"original.wav")
            q._write_pcm(cwd/"speech.wav",raw)
            q._write_pcm(cwd/"background.wav",b"\0"*len(raw))
            (cwd/"analysis.json").write_text(json.dumps({"version":1,"rows":[{"start_ms":0,"end_ms":600,"speaker":"Nhóm A · âm vực thấp","pitch_hz":115}]}),encoding="utf-8")
        with patch.object(q,"_run_local",side_effect=fake):
            r=q.analyze_quick(self.info,sys.executable,folder,threading.Event())
        self.assertEqual(r.turns[0].end_ms,600);self.assertEqual(r.pitches,(115,))
        p=self.root/"preview";p.mkdir()
        clip=q.extract_turn_audio(self.info,r.turns[0],p,threading.Event(),speech=r.speech)
        self.assertEqual(len(q._pcm(clip)),600*48*4)
        bad=self.root/"bad";bad.mkdir()
        def broken(*args):
            fake(*args);q._write_pcm(args[1]/"background.wav",q._pcm(args[1]/"original.wav"))
        with patch.object(q,"_run_local",side_effect=broken),self.assertRaisesRegex(ValueError,"tái hợp"):
            q.analyze_quick(self.info,sys.executable,bad,threading.Event())
    def test_recognize_quick_fills_only_blank_rows_and_preserves_settings(self):
        import sys
        from dataclasses import replace
        q=self.q;model=self.root/"whisper";model.mkdir()
        for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/name).write_bytes(b"fixture")
        rows=[q.Turn(0,600,"","Ninh","effect",pitch=2),q.Turn(600,1200,"Đã sửa","Đinh","replace",replacement=self.voice),
              q.Turn(1200,2000,"","Ninh")]
        folder=self.root/"asr";folder.mkdir()
        def fake(args,cwd,cancelled,env,deadline,label):
            plan=json.loads((cwd/"asr-plan.json").read_text())
            self.assertEqual([x["index"] for x in plan["slots"]],[0,2])
            self.assertEqual(env["HF_HUB_OFFLINE"],"1")
            with wave.open(str(cwd/"asr-input.wav"),"rb") as f:
                self.assertEqual((f.getframerate(),f.getnchannels(),f.getnframes()),(16000,1,32000))
            (cwd/"recognized.json").write_text(json.dumps({"version":1,"rows":[{"index":0,"text":"Xin chào"},{"index":2,"text":""}]}),encoding="utf-8")
        with patch.object(q,"_run_local",side_effect=fake):
            r=q.recognize_quick(self.info,model,sys.executable,folder,threading.Event(),speech=self.voice,turns=rows,fill=True)
        self.assertEqual(r,(replace(rows[0],text="Xin chào"),rows[1],rows[2]))
        bad=self.root/"bad-asr";bad.mkdir()
        def broken(*args):
            fake(*args);(args[1]/"recognized.json").write_text(json.dumps({"version":1,"rows":[{"index":1,"text":"Ghi đè"}]}))
        with patch.object(q,"_run_local",side_effect=broken),self.assertRaisesRegex(ValueError,"khớp kế hoạch"):
            q.recognize_quick(self.info,model,sys.executable,bad,threading.Event(),turns=rows,fill=True)
        self.assertEqual(rows[1].text,"Đã sửa")
    def test_recognize_quick_split_never_invents_speaker_from_colon(self):
        import sys
        q=self.q;model=self.root/"whisper";model.mkdir()
        for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/name).write_bytes(b"fixture")
        folder=self.root/"asr";folder.mkdir()
        def fake(args,cwd,cancelled,env,deadline,label):
            (cwd/"recognized.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nLời nhắn: nhớ em\n",encoding="utf-8")
        with patch.object(q,"_run_local",side_effect=fake):
            rows=q.recognize_quick(self.info,model,sys.executable,folder,threading.Event())
        self.assertEqual(rows[0].speaker,"");self.assertEqual(rows[0].text,"Lời nhắn: nhớ em")
    def test_seed_adapter_contract_and_consent(self):
        import sys
        q=self.q;script=self.root/"inference.py";script.touch()
        cfg=q.SeedConfig(script,Path(sys.executable));event=threading.Event()
        t=q.Turn(0,2000,"Chào","Đinh","seed",reference=self.voice)
        with self.assertRaisesRegex(ValueError,"quyền"):q.checked_turns([t],self.info)
        def fake(args,cwd,cancelled,env,deadline,label):
            self.assertIn("--f0-condition",args);self.assertEqual(env["HF_HUB_OFFLINE"],"1")
            self.assertEqual(cwd,script.parent);self.assertEqual(label,"Seed-VC")
            shutil.copyfile(self.voice,Path(args[args.index("--output")+1])/"voice.wav")
        with patch.object(q,"_run_local",side_effect=fake):
            returned=q.seed_convert(cfg,self.bed,self.voice,self.root/"seed",event)
            self.assertTrue(returned.is_file())
    def test_demucs_adapter_uses_explicit_local_weights(self):
        import sys
        q=self.q;repo=self.root/"weights";repo.mkdir();(repo/"fake.th").touch();folder=self.root/"stems";folder.mkdir()
        def fake(args,cwd,cancelled,env,deadline,label):
            self.assertIn("--two-stems",args);self.assertEqual(args[args.index("--repo")+1],str(repo))
            base=Path(args[args.index("-o")+1])/"htdemucs"/"original";base.mkdir(parents=True)
            shutil.copyfile(self.voice,base/"vocals.wav");shutil.copyfile(self.bed,base/"no_vocals.wav")
        with patch.object(q,"_run_local",side_effect=fake):
            voice,bed=q.separate_stems(self.info,sys.executable,repo,folder,threading.Event())
        self.assertEqual(len(q._pcm(voice)),2*48000*4);self.assertEqual(len(q._pcm(bed)),2*48000*4)

class LightweightAnalysisTests(unittest.TestCase):
    def test_pitched_group_is_only_a_suggestion_and_needs_clear_gap(self):
        import quick_analysis as a
        self.assertEqual(a._groups([(95,115,130,20),(225,255,310,25),None]),
                         [a.LABELS[1],a.LABELS[2],""])
        self.assertEqual(a._groups([(110,150,185,20),(140,180,205,20)]),["",""])

    @unittest.skipUnless(__import__("importlib").util.find_spec("numpy") and __import__("importlib").util.find_spec("scipy"),"Optional NumPy/SciPy")
    def test_synthetic_stereo_foreground_with_pauses_reconstructs(self):
        import quick_analysis as a
        import numpy as np
        rng=np.random.default_rng(42);n=4*a.RATE;t=np.arange(n)/a.RATE
        base=rng.normal(0,.002,(n,2))
        speech=np.zeros(n)
        for start,end,hz in ((.3,1.3,118),(2.2,3.3,260)):
            idx=(t>=start)&(t<end);local=t[idx]-start
            envelope=np.minimum(1,np.minimum(local/.045,(end-start-local)/.045))
            speech[idx]=envelope*(.13*np.sin(2*np.pi*hz*local)+.05*np.sin(4*np.pi*hz*local))
        raw=np.round((base+speech[:,None])*32768).astype("<i2").tobytes()
        voice,bed,rows=a.analyze_pcm(raw)
        x=np.frombuffer(raw,dtype="<i2").astype(np.int32)
        v=np.frombuffer(voice,dtype="<i2").astype(np.int32);b=np.frombuffer(bed,dtype="<i2").astype(np.int32)
        self.assertTrue(np.array_equal(v+b,x))
        self.assertEqual(len(rows),2);self.assertEqual([r["speaker"] for r in rows],list(a.LABELS[1:]))
        self.assertTrue(abs(rows[0]["start_ms"]-300)<180)
        self.assertTrue(abs(rows[1]["end_ms"]-3300)<180)
        self.assertLess(float(np.sqrt(np.mean(b.reshape(-1,2)[20000:50000].astype(float)**2))),250)
        mono=np.repeat(x.reshape(-1,2)[:,:1],2,axis=1).astype("<i2").tobytes()
        with self.assertRaises(ValueError):a.analyze_pcm(mono)
        with self.assertRaises(ValueError):a.analyze_pcm(b"\0"*len(raw))

class QuickASRWorkerTests(unittest.TestCase):
    def test_single_local_model_used_for_multiple_slots(self):
        import quick_asr as a
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);model=root/"model";model.mkdir()
            for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/name).write_bytes(b"fixture")
            audio=root/"input.wav";a._write_mono(audio,b"\0"*(16000*2*2))
            calls=[];transcripts=iter(("Xin chào",""))
            class Fake:
                model=SimpleNamespace(is_multilingual=True)
                def transcribe(self,path,**kwargs):
                    with wave.open(path,"rb") as f:calls.append(("frames",f.getnframes()))
                    assert kwargs["language"]=="vi" and kwargs["vad_filter"]
                    word=next(transcripts)
                    return iter([SimpleNamespace(text=word)] if word else []),None
            def factory(path,**kwargs):
                calls.append(("model",kwargs));return Fake()
            plan={"version":1,"mode":"fill","duration_ms":2000,"slots":[
                {"index":0,"start_ms":0,"end_ms":600},{"index":2,"start_ms":1000,"end_ms":1800}]}
            out=a.run(model,audio,plan,root,engine_factory=factory)
            data=json.loads(out.read_text());self.assertEqual(data["rows"],[{"index":0,"text":"Xin chào"},{"index":2,"text":""}])
            self.assertEqual(sum(name=="model" for name,_ in calls),1)
            self.assertTrue(calls[0][1]["local_files_only"])
            self.assertEqual([n for k,n in calls if k=="frames"],[9600,12800])
            self.assertFalse(any(root.glob("asr-slot-*")))
            with self.assertRaises(FileExistsError):a.run(model,audio,plan,root,engine_factory=factory)
            with self.assertRaises(ValueError):a.validate_plan({**plan,"slots":[plan["slots"][0],{"index":2,"start_ms":500,"end_ms":1800}]})

if __name__ == "__main__":
    unittest.main()

