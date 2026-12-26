import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import vietnamese_voice_bridge as bridge


class VoiceBridgeTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
