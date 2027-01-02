import unittest
from pathlib import Path
import tempfile
import shutil
import subprocess
from assembly_workflow import parse_command,read_subtitles
from creative_studio_lite import assemble,probe

class WorkflowTests(unittest.TestCase):
    def test_quick_command_routes_only_explicit_local_intents(self):
        from creative_studio_lite import route_quick_local_command
        cases=(
            ("",("render",None)),
            ("  Dựng tất cả clip; xuất MP4  ",("render","Dựng tất cả clip; xuất MP4")),
            ("Dựng chuỗi Timeline: Đưa vị trí 3 về 1; xuất MP4",("render","Dựng chuỗi Timeline: Đưa vị trí 3 về 1; xuất MP4")),
            ("Chỉ chỉnh Timeline: đặt giọng đọc 84%",("timeline","đặt giọng đọc 84%")),
            (" CHI CHINH TIMELINE : Chuỗi Timeline: đảo thứ tự hiện tại ",("timeline","Chuỗi Timeline: đảo thứ tự hiện tại")),
            ("Hoàn tác lệnh Timeline!",("undo",None)),
            ("hoan tac timeline",("undo",None)),
            ("Hoàn tác Timeline; xuất MP4",("render","Hoàn tác Timeline; xuất MP4")),
            ("Mở lập cảnh",("planner",None)),
            ("mo ai lap canh!",("planner",None)),
            ("Tiếp tục hồ sơ phim",("planning_resume",None)),
            ("khoi phuc ban tu luu!",("planning_resume",None)),
            ("Tiếp tục hồ sơ phim: Tiếp tục phim",("planning_resume","Tiếp tục phim")),
            (" KHOI PHUC BAN TU LUU : Bước: Lập cảnh\nÝ tưởng: nhớ nhau ",("planning_resume","Bước: Lập cảnh\nÝ tưởng: nhớ nhau")),
            ("Tiếp tục hồ sơ phim; xuất MP4",("render","Tiếp tục hồ sơ phim; xuất MP4")),
            ("Mở dự án",("open_project",None)),
            ("Kiểm tra kỹ thuật dự án",("source_check",None)),
            ("Kiểm tra MP4",("movie_check",None)),
            ("Mở nhật ký hậu kỳ",("journal",None)),
            ("Tiếp tục bản dựng đã lưu",("resume",None)),
            ("Xuất dự án đang mở",("checked_export",None)),
            ("Hoàn thiện phim đã lưu",("planning_resume","Hoàn thiện phim")),
            ("HOAN THIEN PHIM DA LUU!",("planning_resume","Hoàn thiện phim")),
            ("Tiếp tục hồ sơ phim: Hoàn thiện phim",("planning_resume","Hoàn thiện phim")),
            ("Lệnh sản xuất: Hoàn thiện phim",("planning","Hoàn thiện phim")),
            ("Hoàn thiện phim đã lưu; bỏ kiểm tra",("render","Hoàn thiện phim đã lưu; bỏ kiểm tra")),
            ("Xuất nháp hậu kỳ đã lưu",("planning_resume","Xuất nháp hậu kỳ đã lưu")),
            ("XUAT NHAP HAU KY DA LUU!",("planning_resume","Xuất nháp hậu kỳ đã lưu")),
            ("Tiếp tục hồ sơ phim: Xuất nháp hậu kỳ đã lưu",("planning_resume","Xuất nháp hậu kỳ đã lưu")),
            ("Xuất nháp hậu kỳ đã lưu; bỏ kiểm tra",("render","Xuất nháp hậu kỳ đã lưu; bỏ kiểm tra")),
            ("KIEM TRA VA XUAT DU AN DANG MO!",("checked_export",None)),
            ("Xuất dự án đang mở; bỏ kiểm tra",("render","Xuất dự án đang mở; bỏ kiểm tra")),
            ("Lệnh sản xuất: Tạo phim tình cảm 8 cảnh 9:16 bằng Flow",("planning","Tạo phim tình cảm 8 cảnh 9:16 bằng Flow")),
            ("LENH SAN XUAT : Bước: Lập cảnh\nÝ tưởng: nhớ nhau",("planning","Bước: Lập cảnh\nÝ tưởng: nhớ nhau")),
            ("Mở dự án; xuất MP4",("render","Mở dự án; xuất MP4")),
            ("Kiểm tra MP4 rồi dựng",("render","Kiểm tra MP4 rồi dựng")),
        )
        for draft,expected in cases:
            with self.subTest(draft=draft):self.assertEqual(route_quick_local_command(draft),expected)
        for draft in (None,"x"*501,"Chỉ chỉnh Timeline","Chỉ chỉnh Timeline:  ","Lệnh sản xuất","Lệnh sản xuất:  ","Tiếp tục hồ sơ phim:","Khôi phục bản tự lưu:  "):
            with self.subTest(draft=draft),self.assertRaises(ValueError):route_quick_local_command(draft)

    def test_linked_export_handoff_requires_successful_open_and_close(self):
        from unittest.mock import Mock,call
        from creative_studio_lite import handoff_checked_draft_export,EditProject,ProjectVerificationError
        source=EditProject((Path("clip.mp4"),),dialogue={})
        for result in (False,None,1,"success"):
            with self.subTest(result=result):
                flow=Mock();flow.open.return_value=result
                self.assertFalse(handoff_checked_draft_export(flow.open,flow.snapshot,flow.close,flow.review))
                self.assertEqual(flow.mock_calls,[call.open()])
                flow.reset_mock();flow.open.return_value=True;flow.snapshot.return_value=source;flow.close.return_value=result
                self.assertFalse(handoff_checked_draft_export(flow.open,flow.snapshot,flow.close,flow.review))
                self.assertEqual(flow.mock_calls,[call.open(),call.snapshot(),call.close()])
        flow=Mock();flow.open.return_value=flow.close.return_value=True;flow.snapshot.return_value=source
        self.assertTrue(handoff_checked_draft_export(flow.open,flow.snapshot,flow.close,flow.review))
        self.assertEqual(flow.mock_calls,[call.open(),call.snapshot(),call.close(),call.snapshot(),call.review(source)])
        flow.reset_mock();flow.snapshot.side_effect=[source,EditProject((Path("other.mp4"),))]
        with self.assertRaises(ProjectVerificationError):handoff_checked_draft_export(flow.open,flow.snapshot,flow.close,flow.review)
        flow.review.assert_not_called()

    def test_checked_export_preserves_editor_settings_without_discovery(self):
        from dataclasses import replace
        from unittest.mock import patch
        from creative_studio_lite import EditProject,LocalVoice,prepare_checked_project_export
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();a,b=(base/"shot-10.mp4",base/"shot-2.mp4")
            voice=base/"voice.wav";music=base/"music.wav";srt=base/"subtitles.srt";model=base/"model.onnx"
            first=EditProject((a,b),ratio="16:9",mute=False,reverse=True,manual_order=True,
                transition_ms=300,audio=voice,subtitles=srt,music=music,music_volume=18,dialogue={},
                voice_volume=74,ambient_volume=33)
            sources=(first,replace(first,manual_order=False,subtitles=None,asr_model=base/"whisper"),
                replace(first,mute=True,audio=None,subtitles=None,dialogue={a:(LocalVoice(model,3),"Xin chào"),b:(voice,"Tạm biệt")}),
                replace(first,mute=True,audio=None,subtitles=None,music=None,manual_order=False,dialogue=None))
            # Paths do not exist. Preparing a preset cannot scan or read media,
            # choose any new files, run AI, or write a project.
            with patch("creative_studio_lite.ordered_inputs",side_effect=AssertionError("No media scan")), \
                 patch("creative_studio_lite.audit_guarded_command",side_effect=AssertionError("No preflight before review")), \
                 patch("subprocess.Popen",side_effect=AssertionError("No render")), \
                 patch("creative_studio_lite.save_edit_project",side_effect=AssertionError("No write")):
                for source in sources:
                    with self.subTest(source=source):
                        plan,project=prepare_checked_project_export(source)
                        self.assertEqual(project,replace(source,dialogue=dict(source.dialogue or {})))
                        self.assertIsNot(project.dialogue,source.dialogue)
                        self.assertEqual((plan.reverse,plan.preserve_order), (source.reverse,source.manual_order))
                        self.assertTrue(plan.check_before and plan.save_plan and plan.audit_after)
                        self.assertFalse(plan.check_only or plan.preview_only or plan.auto_output or plan.auto_dialogue or
                                         plan.find_audio or plan.find_subtitles or plan.find_music)
                for invalid in (None,EditProject(())):
                    with self.assertRaises(ValueError):prepare_checked_project_export(invalid)
            self.assertEqual(list(base.iterdir()),[])

    def test_checked_export_preflight_guard_detects_changed_sources(self):
        from unittest.mock import patch
        from creative_studio_lite import (EditProject,prepare_checked_project_export,audit_guarded_command,
            verify_command_inputs,ProjectVerificationError)
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-001.mp4";voice=base/"voice.wav"
            clip.write_bytes(b"fixture");voice.write_bytes(b"dialogue")
            source=EditProject((clip,),audio=voice,dialogue={},voice_volume=74,ambient_volume=33)
            plan,project=prepare_checked_project_export(source)
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("Fixture")):
                report,guard=audit_guarded_command(project)
            self.assertEqual(report.counts()["error"],0)
            self.assertIsNotNone(guard);verify_command_inputs(project,guard)
            before=voice.stat()
            voice.write_bytes(b"changed!")
            import os
            os.utime(voice,ns=(before.st_atime_ns,before.st_mtime_ns))
            with self.assertRaises(ProjectVerificationError):verify_command_inputs(project,guard)
            self.assertEqual(set(base.iterdir()),{clip,voice})
            self.assertEqual(project,source)

    def test_movie_settings_commands_reuse_parser_without_changing_media(self):
        from assembly_workflow import parse_movie_settings_command,movie_settings_command_text
        context={"audio":True,"music":True,"subtitles":True,"keep_original":False,
                 "transition_ms":0,"ambient_volume":25,"voice_volume":100,"music_volume":25}
        command="Dựng tất cả 3 cảnh; tỷ lệ 9:16; chuyển cảnh 0,5 giây; tiếng nền gốc 40%; lời thoại 80%; nhạc nền 20%; xuất MP4; kiểm tra sau xuất"
        self.assertEqual(parse_movie_settings_command(command,3,"9:16",**context),
            {"keep_original":False,"transition_ms":500,"ambient_volume":40,"voice_volume":80,"music_volume":20})
        text=movie_settings_command_text(3,"9:16",**{k:v for k,v in context.items() if k!="subtitles"})
        self.assertEqual(parse_movie_settings_command(text,3,"9:16",**context),
            {"keep_original":False,"transition_ms":0,"ambient_volume":25,"voice_volume":100,"music_volume":25})
        self.assertEqual(parse_movie_settings_command("Dựng tất cả cảnh; giữ tiếng gốc; xuất MP4",1,"9:16")["keep_original"],True)
        self.assertEqual(parse_movie_settings_command("Dựng tất cả cảnh; tắt tiếng gốc; xuất MP4",1,"9:16",keep_original=True)["keep_original"],False)
        self.assertEqual(parse_movie_settings_command("Dựng tất cả cảnh; tiếng nền gốc 35%; lời thoại 90%",2,"9:16",dialogue=True)["ambient_volume"],35)

    def test_movie_settings_commands_reject_partial_or_unsupported_changes(self):
        from assembly_workflow import parse_movie_settings_command
        context={"audio":True,"music":True,"subtitles":True}
        for suffix in ("tỷ lệ 16:9","theo tên giảm dần","theo tên tăng dần","tự tìm nhạc nền","không ghép âm thanh mới",
                       "không chèn phụ đề","không ghép nhạc nền","lưu phim tự động","xem thử phim","chỉ kiểm tra",
                       "tạo giọng Piper theo kịch bản","nhạc nền 101%","giữ tiếng gốc","lệnh không hỗ trợ"):
            with self.subTest(suffix=suffix),self.assertRaises(ValueError):
                parse_movie_settings_command("Dựng tất cả cảnh; "+suffix,2,"9:16",**context)
        with self.assertRaises(ValueError):parse_movie_settings_command("Dựng 3 cảnh; xuất MP4",2,"9:16",**context)
        with self.assertRaises(ValueError):parse_movie_settings_command("Dựng tất cả cảnh; chuyển cảnh 500ms",1,"9:16")
        with self.assertRaises(ValueError):parse_movie_settings_command("Dựng tất cả cảnh; giữ tiếng gốc",2,"9:16",dialogue=True)

    def test_unsaved_project_guard_and_save_failure(self):
        from dataclasses import replace
        from unittest.mock import Mock
        from creative_studio_lite import EditProject,project_has_unsaved_changes,allow_project_replacement
        initial=EditProject(())
        saved=EditProject((Path("clip.mp4"),),dialogue={})
        changed=replace(saved,voice_volume=75)
        ask=Mock(return_value=None);save=Mock(return_value=False)
        self.assertFalse(project_has_unsaved_changes(initial,None))
        self.assertTrue(project_has_unsaved_changes(saved,None))
        self.assertFalse(project_has_unsaved_changes(saved,saved))
        self.assertTrue(project_has_unsaved_changes(changed,saved))
        self.assertTrue(allow_project_replacement(saved,saved,ask,save))
        ask.assert_not_called();save.assert_not_called()
        self.assertFalse(allow_project_replacement(changed,saved,ask,save))
        save.assert_not_called()
        ask.return_value=False
        self.assertTrue(allow_project_replacement(changed,saved,ask,save))
        save.assert_not_called()
        ask.return_value=True
        self.assertFalse(allow_project_replacement(changed,saved,ask,save))
        save.assert_called_once()
        save.return_value=True
        self.assertTrue(allow_project_replacement(changed,saved,ask,save))

    def test_folder_command_source_is_independent_and_plans_without_writes(self):
        from creative_studio_lite import (EditProject,folder_command_source,parse_project_command,
            resolve_command_media,resolve_command_output,command_project_snapshot,describe_assembly_plan)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();folder=root/"Cảnh mới";folder.mkdir()
            a,b=folder/"scene-2.mp4",folder/"scene-10.mp4"
            for path in (a,b):path.write_bytes(b"clip")
            existing=EditProject((root/"old.mp4",),ratio="16:9",mute=False,reverse=True,
                audio=root/"old.wav",music=root/"old-music.wav",subtitles=root/"old.srt",voice_volume=61,manual_order=True)
            old_plan=parse_project_command("Dựng tất cả clip; xuất MP4",existing)
            self.assertTrue(old_plan.use_audio and old_plan.use_music and old_plan.use_subtitles and old_plan.preserve_order)
            source=folder_command_source(folder)
            self.assertEqual(source,EditProject((a,b)))
            plan=parse_project_command("Dựng tất cả clip theo tên; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; lưu kế hoạch tự động; kiểm tra sau xuất",source)
            self.assertTrue(plan.check_before and plan.auto_output and plan.save_plan and plan.audit_after)
            self.assertEqual((plan.ratio,plan.mute,plan.reverse,plan.voice_volume),("9:16",True,False,100))
            media=resolve_command_media(plan,source.clips)
            self.assertEqual(media,{"audio":None,"subtitles":None,"music":None})
            snapshot=command_project_snapshot(plan,source.clips,**media)
            self.assertEqual(snapshot.clips,(a,b))
            self.assertEqual(resolve_command_output(plan,source.clips),folder/"exports"/"Creative-Studio.mp4")
            _,description=describe_assembly_plan(plan,source.clips,**media)
            self.assertLess(description.index(a.name),description.index(b.name))
            self.assertNotIn("old",description)
            self.assertFalse((folder/"exports").exists())
            self.assertEqual(existing.ratio,"16:9")
            self.assertEqual(existing.audio,root/"old.wav")
            self.assertEqual(a.read_bytes(),b"clip")
            self.assertEqual(b.read_bytes(),b"clip")

    def test_folder_import_natural_order_and_direct_video_only(self):
        from creative_studio_lite import clips_from_folder,update_clip_selection
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            folder=root/"Cảnh tiếng Việt";folder.mkdir()
            a=folder/"shot-2.MP4";b=folder/"shot-10.mov"
            for p in (a,b,folder/"music.wav",folder/".hidden.mp4",folder/"notes.txt"):p.write_bytes(b"fixture")
            nested=folder/"sub";nested.mkdir();(nested/"shot-1.mp4").write_bytes(b"nested")
            (folder/"directory.mkv").mkdir()
            try:(folder/"linked.mp4").symlink_to(a)
            except (OSError,NotImplementedError):pass
            self.assertEqual(clips_from_folder(folder),[a,b])
            self.assertEqual(clips_from_folder(folder,reverse=True),[b,a])
            selected,kept,lost=update_clip_selection([a],clips_from_folder(folder),{a:("voice","Xin chào")},"replace")
            self.assertEqual(selected,[a,b]);self.assertEqual(kept,{a:("voice","Xin chào")});self.assertEqual(lost,0)
            self.assertEqual(a.read_bytes(),b"fixture")

    def test_folder_import_rejects_empty_invalid_and_oversized_selection(self):
        from creative_studio_lite import clips_from_folder
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            with self.assertRaises(ValueError):clips_from_folder(root)
            a=root/"empty.mp4";a.touch()
            with self.assertRaises(ValueError):clips_from_folder(root)
            a.unlink()
            for i in range(31):(root/f"shot-{i}.mp4").write_bytes(b"fixture")
            with self.assertRaises(ValueError):clips_from_folder(root)
            self.assertEqual(len(list(root.iterdir())),31)
            with self.assertRaises(ValueError):clips_from_folder(root/"shot-0.mp4")

    def test_batch_dialogue_exact_stem_preserves_existing_and_reports_missing(self):
        from creative_studio_lite import match_dialogue_folder
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();folder=root/"Bản thu";folder.mkdir()
            a=root/"shot-2.mp4";b=root/"shot-10.mp4";c=root/"shot-3.mp4"
            for p in (a,b,c):p.write_bytes(b"fixture")
            voice=folder/"SHOT-2.WAV";voice.write_bytes(b"audio")
            (folder/"shot-2.txt").write_text("Xin chào!\n",encoding="utf-8-sig")
            saved=root/"existing.wav";saved.write_bytes(b"audio")
            (folder/"shot-10.wav").write_bytes(b"other")
            (folder/"shot-10.txt").write_text("Không thay.",encoding="utf-8")
            (folder/"shot-3.wav").write_bytes(b"audio")
            (folder/"song.mp3").write_bytes(b"unrelated")
            existing={b:(saved,"Đã lưu")}
            added,missing=match_dialogue_folder([b,c,a],folder,existing)
            self.assertEqual(added,{a:(voice,"Xin chào!")})
            self.assertEqual(missing,[c])
            self.assertEqual(existing,{b:(saved,"Đã lưu")})
            self.assertEqual(voice.read_bytes(),b"audio")

    def test_batch_dialogue_refuses_ambiguous_invalid_or_empty_pairs(self):
        from creative_studio_lite import match_dialogue_folder
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-1.mp4";b=root/"shot-1.mov"
            a.write_bytes(b"fixture");b.write_bytes(b"fixture")
            audio=root/"shot-1.wav";audio.write_bytes(b"audio")
            txt=root/"shot-1.txt";txt.write_text("Chào bạn",encoding="utf-8")
            duplicate=root/"shot-1.mp3";duplicate.write_bytes(b"audio")
            with self.assertRaisesRegex(ValueError,"Trùng"):match_dialogue_folder([a],root,{})
            duplicate.unlink()
            with self.assertRaisesRegex(ValueError,"cùng tên"):match_dialogue_folder([a,b],root,{})
            for bad in (b"\xff",b"",b"x"*161,b"a\nb",b"x"*4097):
                txt.write_bytes(bad)
                with self.subTest(bad=bad[:20]),self.assertRaises(ValueError):match_dialogue_folder([a],root,{})
            txt.write_text("Chào bạn",encoding="utf-8");audio.write_bytes(b"")
            with self.assertRaisesRegex(ValueError,"rỗng"):match_dialogue_folder([a],root,{})
            self.assertEqual(a.read_bytes(),b"fixture")

    def test_append_remove_clips_preserves_remaining_dialogue(self):
        from creative_studio_lite import update_clip_selection
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-001.mp4";b=root/"shot-002.mp4";c=root/"shot-003.mp4"
            for p in (a,b,c):p.write_bytes(b"fixture")
            dialogue={a:("voice-a","Chào em"),b:("voice-b","Chào anh")}
            selected,kept,lost=update_clip_selection([a,b],[c,b],dialogue,"add")
            self.assertEqual(selected,[a,b,c]);self.assertEqual(kept,dialogue);self.assertEqual(lost,0)
            selected,kept,lost=update_clip_selection(selected,[b],kept,"remove")
            self.assertEqual(selected,[a,c]);self.assertEqual(kept,{a:dialogue[a]});self.assertEqual(lost,1)
            selected,kept,lost=update_clip_selection(selected,[c,a],kept,"replace")
            self.assertEqual(selected,[a,c]);self.assertEqual(kept,{a:dialogue[a]});self.assertEqual(lost,0)
            selected,kept,lost=update_clip_selection(selected,[a,c],kept,"remove")
            self.assertEqual((selected,kept,lost),([],{},1))
            self.assertTrue(all(p.read_bytes()==b"fixture" for p in (a,b,c)))
            alias=root/"alias";alias.mkdir()
            aliased=alias/".."/a.name
            selected,kept,lost=update_clip_selection([aliased],[a],{aliased:dialogue[a]},"add")
            self.assertEqual((selected,kept,lost),([a],{a:dialogue[a]},0))
            other=root/"other";other.mkdir();duplicate=other/a.name;duplicate.write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                update_clip_selection([a],[duplicate],dialogue,"add")

    def test_manual_clip_order_moves_and_selection(self):
        from creative_studio_lite import ordered_inputs,move_clip_order,update_clip_selection
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/"shot-1.mp4";b=root/"shot-2.mp4";c=root/"shot-3.mp4"
            for p in (a,b,c):p.write_bytes(b"fixture")
            self.assertEqual(move_clip_order([a,b],0,-1),[a,b])
            self.assertEqual(move_clip_order([a,b],0,1),[b,a])
            self.assertEqual(move_clip_order([a,b],1,1),[a,b])
            self.assertEqual(ordered_inputs([b,a],True,preserve_order=True),[a.resolve(),b.resolve()])
            dialogue={a.resolve():("voice","Chào em")}
            clips,kept,lost=update_clip_selection([b.resolve(),a.resolve()],[c],dialogue,"add",preserve_order=True)
            self.assertEqual(clips,[b.resolve(),a.resolve(),c.resolve()])
            self.assertEqual((kept,lost),(dialogue,0))
            clips,kept,lost=update_clip_selection(clips,[b],kept,"remove",preserve_order=True)
            self.assertEqual(clips,[a.resolve(),c.resolve()])
            self.assertEqual((kept,lost),(dialogue,0))

    def test_timeline_position_commands_are_atomic_and_preserve_sources(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,plan_timeline_settings,save_edit_project,load_edit_project
        from assembly_workflow import parse_timeline_settings_command
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b,c=(root/name for name in ("shot-2.mp4","shot-10.mp4","shot-30.mp4"))
            voice=root/"voice.wav";music=root/"music.wav"
            for path in (a,b,c,voice,music):path.write_bytes(b"fixture")
            source=EditProject((a,c,b),reverse=True,dialogue={b:(voice,"Xin chào")},music=music,transition_ms=300)
            before={p:p.read_bytes() for p in (a,b,c,voice,music)}
            planned,updates,order=plan_timeline_settings("Đưa vị trí 3 về vị trí 1 và đặt giọng đọc 90%; bỏ mờ chồng",source)
            self.assertEqual(order,(c,b,a));self.assertEqual(updates["order"],(2,0,1))
            self.assertEqual(planned,replace(source,clips=(a,c,b),manual_order=True,reverse=False,voice_volume=90,transition_ms=0))
            self.assertEqual(planned.dialogue,source.dialogue);self.assertEqual(source.voice_volume,100)
            self.assertEqual(plan_timeline_settings("Đổi chỗ vị trí 1 với vị trí 2",planned)[0].clips,(c,a,b))
            self.assertEqual(plan_timeline_settings("Đảo thứ tự hiện tại",source)[0].clips,(a,b,c))
            self.assertEqual(parse_timeline_settings_command("Di chuyển clip ở vị trí 03 đến vị trí 02",3)["order"],(0,2,1))
            for invalid in ("Đưa vị trí 4 về vị trí 1","Đưa vị trí 1 về vị trí 1","Đưa cảnh 3 về cảnh 1",
                            "Đưa vị trí 3 về vị trí 1; đảo thứ tự hiện tại","Đưa vị trí 3 về vị trí 1; xuất MP4",
                            "Đổi chỗ vị trí 1 với vị trí 2; nhạc nền 200%","Đảo thứ tự hiện tại; giọng đọc 80%; giọng đọc 70%"):
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):plan_timeline_settings(invalid,source)
            self.assertEqual({p:p.read_bytes() for p in before},before)
            self.assertEqual(set(root.iterdir()),set(before))
            saved=save_edit_project(root/"film.cstudio.json",planned)
            self.assertEqual(load_edit_project(saved),planned)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_timeline_position_command_renders_reordered_real_video(self):
        from creative_studio_lite import EditProject,plan_timeline_settings,save_edit_project,render_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b=root/"shot-1.mp4",root/"shot-2.mp4"
            for path,color in ((a,"blue"),(b,"red")):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={color}:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            source=EditProject((a,b),transition_ms=300)
            before={p:p.read_bytes() for p in (a,b)}
            planned,_,_=plan_timeline_settings("Đưa vị trí 2 về vị trí 1; giảm chuyển cảnh xuống 0,2 giây",source)
            self.assertEqual(planned.clips,(b,a));self.assertEqual(source.clips,(a,b))
            saved=save_edit_project(root/"film.cstudio.json",planned)
            movie=render_edit_project(saved,root/"film.mp4",progress=lambda _:None,verify=True)
            frame=subprocess.check_output(["ffmpeg","-v","error","-i",str(movie),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
            self.assertGreater(frame[0],frame[2]) # red clip moved first
            self.assertAlmostEqual(float(probe(movie,shutil.which("ffprobe"))["format"]["duration"]),1.8,delta=.1)
            from creative_studio_lite import timeline_undo_receipt,prepare_timeline_undo
            saved_bytes=saved.read_bytes();movie_bytes=movie.read_bytes()
            restored=prepare_timeline_undo(timeline_undo_receipt(source,planned),planned)
            self.assertEqual(restored,source)
            restored_plan=save_edit_project(root/"undo.cstudio.json",restored)
            restored_movie=render_edit_project(restored_plan,root/"undo.mp4",progress=lambda _:None,verify=True)
            frame=subprocess.check_output(["ffmpeg","-v","error","-i",str(restored_movie),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
            self.assertGreater(frame[2],frame[0]) # blue clip restored first
            self.assertAlmostEqual(float(probe(restored_movie,shutil.which("ffprobe"))["format"]["duration"]),1.7,delta=.1)
            self.assertEqual(saved.read_bytes(),saved_bytes);self.assertEqual(movie.read_bytes(),movie_bytes)
            self.assertEqual({p:p.read_bytes() for p in before},before)

    def test_explicit_timeline_sequence_composes_positions_and_undoes_atomically(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,plan_timeline_settings,timeline_undo_receipt,prepare_timeline_undo
        from assembly_workflow import parse_timeline_settings_command
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b,c=(root/name for name in ("shot-2.mp4","shot-10.mp4","shot-30.mp4"))
            voice=root/"voice.wav"
            for path in (a,b,c,voice):path.write_bytes(b"fixture")
            source=EditProject((a,c,b),dialogue={b:(voice,"Xin chào")},transition_ms=500)
            before={p:p.read_bytes() for p in (a,b,c,voice)}
            command="Chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; giảm chuyển cảnh xuống 0,2 giây; đặt giọng đọc 90%"
            planned,updates,order=plan_timeline_settings(command,source)
            self.assertEqual(order,(a,b,c))
            self.assertEqual(updates["order_steps"],((2,0,1),(2,1,0)))
            self.assertEqual(planned,replace(source,clips=(c,b,a),manual_order=True,transition_ms=200,voice_volume=90))
            self.assertEqual(prepare_timeline_undo(timeline_undo_receipt(source,planned),planned),source)
            for invalid in ("Chuỗi Timeline: đưa vị trí 3 về vị trí 1", "Chuỗi Timeline: đảo thứ tự hiện tại; đảo thứ tự hiện tại",
                            "Chuỗi Timeline: đưa vị trí 3 về vị trí 1; đưa vị trí 4 về vị trí 2",
                            "Chuỗi Timeline: đưa vị trí 3 về vị trí 1; đổi chỗ vị trí 1 với vị trí 2; xuất MP4",
                            "Chuỗi Timeline: đưa vị trí 3 về vị trí 1; đổi chỗ vị trí 1 với vị trí 2; giọng đọc 70%; giọng đọc 90%",
                            "Chuỗi Timeline: "+"; ".join(["đảo thứ tự hiện tại"]*7)):
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):plan_timeline_settings(invalid,source)
            with self.assertRaises(ValueError):parse_timeline_settings_command("Đưa vị trí 3 về vị trí 1; đổi chỗ vị trí 1 với vị trí 2",3)
            self.assertEqual({p:p.read_bytes() for p in before},before)
            self.assertEqual(set(root.iterdir()),set(before))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_explicit_timeline_sequence_real_video_order(self):
        from creative_studio_lite import EditProject,plan_timeline_settings,save_edit_project,render_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clips=tuple(root/f"shot-{i}.mp4" for i in range(1,4))
            for path,color in zip(clips,("blue","green","red")):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={color}:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            original={p:p.read_bytes() for p in clips}
            project=EditProject(clips,transition_ms=300)
            plan,steps,_=plan_timeline_settings("Chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; chuyển cảnh 200ms",project)
            self.assertEqual(plan.clips,clips[::-1]);self.assertEqual(len(steps["order_steps"]),2)
            saved=save_edit_project(root/"film.cstudio.json",plan)
            movie=render_edit_project(saved,root/"film.mp4",progress=lambda _:None,verify=True)
            for time,channel in (("0.1",0),("1.1",1),("2.3",2)):
                frame=subprocess.check_output(["ffmpeg","-v","error","-ss",time,"-i",str(movie),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
                self.assertEqual(max(range(3),key=lambda j:frame[j]),channel)
            self.assertAlmostEqual(float(probe(movie,shutil.which("ffprobe"))["format"]["duration"]),2.6,delta=.1)
            self.assertEqual({p:p.read_bytes() for p in clips},original)

    def test_timeline_render_command_is_atomic_and_requires_guarded_export(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,prepare_timeline_render_command,command_project_snapshot,resolve_command_dialogue,verify_command_inputs,command_input_manifest,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b,c=(root/f"shot-{i}.mp4" for i in range(1,4))
            voice=root/"voice.wav"
            for p in (a,b,c,voice):p.write_bytes(b"fixture")
            source=EditProject((a,c,b),dialogue={b:(voice,"Xin chào")},transition_ms=500)
            before={p:p.read_bytes() for p in root.iterdir()}
            cmd="Dựng chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; chuyển cảnh 200ms; giọng đọc 90%; xuất MP4"
            plan,draft,details=prepare_timeline_render_command(cmd,source)
            self.assertEqual(draft,replace(source,clips=(c,b,a),manual_order=True,transition_ms=200,voice_volume=90))
            self.assertTrue(plan.check_before and plan.save_plan and plan.audit_after and plan.preserve_order)
            self.assertFalse(plan.preview_only or plan.auto_output or plan.reverse)
            self.assertIn("Bước 1: shot-3.mp4 → shot-1.mp4 → shot-2.mp4",details)
            self.assertIn("Bước 2: shot-3.mp4 → shot-2.mp4 → shot-1.mp4",details)
            snapshot=command_project_snapshot(plan,draft.clips,dialogue=resolve_command_dialogue(plan,draft.clips,draft.dialogue))
            self.assertEqual(snapshot,draft)
            for invalid in (cmd.replace("; xuất MP4",""),cmd+"; xuất MP4",cmd+"; xem thử phim",cmd.replace("chuyển cảnh 200ms","tự tìm nhạc nền"),cmd.replace("vị trí 3 về","vị trí 4 về"),cmd.replace("Dựng chuỗi Timeline","Chuỗi Timeline")):
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):prepare_timeline_render_command(invalid,source)
            self.assertEqual({p:p.read_bytes() for p in root.iterdir()},before)
            manifest=command_input_manifest(snapshot)
            voice.write_bytes(b"new")
            with self.assertRaises(ProjectVerificationError):verify_command_inputs(snapshot,manifest)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_timeline_render_command_real_preflight_recovery_and_export(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,prepare_timeline_render_command,command_project_snapshot,audit_guarded_command,verify_command_inputs,save_command_recovery,render_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clips=tuple(root/f"shot-{i}.mp4" for i in range(1,4))
            for path,color in zip(clips,("blue","green","red")):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={color}:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            original={p:p.read_bytes() for p in clips}
            project=EditProject(clips)
            plan,draft,_=prepare_timeline_render_command("Dựng chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; chuyển cảnh 200ms; xuất MP4",project)
            snapshot=command_project_snapshot(plan,draft.clips)
            report,guard=audit_guarded_command(snapshot)
            self.assertEqual(report.counts()["error"],0,report.text());self.assertIsNotNone(guard)
            verify_command_inputs(snapshot,guard)
            target=root/"film.mp4"
            with patch("creative_studio_lite.record_recent_project",return_value=""):
                saved,_=save_command_recovery(target,snapshot)
            self.assertFalse(target.exists());self.assertEqual(load_edit_project(saved),snapshot)
            verify_command_inputs(snapshot,guard)
            movie=render_edit_project(saved,target,progress=lambda _:None,verify=True)
            for time,channel in (("0.1",0),("1.1",1),("2.3",2)):
                frame=subprocess.check_output(["ffmpeg","-v","error","-ss",time,"-i",str(movie),"-frames:v","1","-vf","crop=2:2:360:640","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
                self.assertEqual(max(range(3),key=lambda j:frame[j]),channel)
            self.assertAlmostEqual(float(probe(movie,shutil.which("ffprobe"))["format"]["duration"]),2.6,delta=.1)
            with self.assertRaises(FileExistsError):save_command_recovery(target,snapshot)
            self.assertEqual({p:p.read_bytes() for p in clips},original)

    def test_timeline_undo_receipt_restore_exact_snapshot_and_refuse_stale(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,plan_timeline_settings,timeline_undo_receipt,prepare_timeline_undo,save_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b=(root/"shot-1.mp4",root/"shot-2.mp4");voice=root/"voice.wav"
            for path in (a,b,voice):path.write_bytes(b"fixture")
            before=EditProject((a,b),transition_ms=300,dialogue={a:(voice,"Xin chào")},reverse=True)
            after,_,_=plan_timeline_settings("Đưa vị trí 2 về vị trí 1; giảm chuyển cảnh xuống 0,2 giây; đặt giọng đọc 80%",before)
            receipt=timeline_undo_receipt(before,after)
            self.assertEqual(prepare_timeline_undo(receipt,after),before)
            self.assertIsNone(timeline_undo_receipt(before,before))
            saved=save_edit_project(root/"film.cstudio.json",after);contents=saved.read_bytes()
            for stale in (replace(after,voice_volume=81),replace(after,ratio="16:9"),replace(after,dialogue={}),replace(after,clips=(a,))):
                with self.subTest(stale=stale),self.assertRaises(ValueError):prepare_timeline_undo(receipt,stale)
            with self.assertRaises(ValueError):prepare_timeline_undo(None,after)
            with self.assertRaises(ValueError):timeline_undo_receipt(before,replace(after,audio=voice))
            with self.assertRaises(ValueError):timeline_undo_receipt(before,replace(after,clips=(a,root/"other.mp4")))
            self.assertEqual(saved.read_bytes(),contents)
            self.assertEqual(voice.read_bytes(),b"fixture")
            b.unlink()
            with self.assertRaises(OSError):prepare_timeline_undo(receipt,after)

    def test_recent_projects_persist_deduplicate_and_never_delete_sources(self):
        from creative_studio_lite import load_recent_projects,remember_recent_project,forget_recent_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();history=base/"recent.json"
            paths=[base/f"Phim {i}.cstudio.json" for i in range(16)]
            for p in paths:p.write_bytes(b"fixture")
            self.assertEqual(load_recent_projects(history),[])
            for p in paths:remember_recent_project(history,p)
            self.assertEqual(load_recent_projects(history),list(reversed(paths[1:])))
            remember_recent_project(history,paths[3])
            self.assertEqual(load_recent_projects(history)[0],paths[3])
            self.assertEqual(len(load_recent_projects(history)),15)
            forget_recent_project(history,paths[3])
            self.assertNotIn(paths[3],load_recent_projects(history))
            self.assertEqual(paths[3].read_bytes(),b"fixture")
            # A missing entry is retained for user review, not opened automatically.
            paths[-1].unlink()
            self.assertIn(paths[-1],load_recent_projects(history))
            before=history.read_bytes()
            for value in ("https://example.invalid/project.cstudio.json","relative.cstudio.json","//server/share/test.cstudio.json"):
                with self.assertRaises((ValueError,OSError)):forget_recent_project(history,value)
                self.assertEqual(history.read_bytes(),before)
            history.write_bytes(b"{broken")
            with self.assertRaises(ValueError):remember_recent_project(history,paths[0])
            self.assertEqual(history.read_bytes(),b"{broken")

    def test_ambiguous_or_deep_history_never_blocks_saved_plan(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,save_command_recovery,load_recent_projects,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"source")
            history=root/"recent.json";project=EditProject((clip,))
            malformed=(b'{"version":1,"version":1,"projects":[]}',b'['*2000+b'0'+b']'*2000)
            with patch("creative_studio_lite.recent_projects_path",return_value=history):
                for i,payload in enumerate(malformed):
                    with self.subTest(i=i):
                        history.write_bytes(payload)
                        with self.assertRaises(ValueError):load_recent_projects(history)
                        saved,warning=save_command_recovery(root/f"film-{i}.mp4",project)
                        self.assertIn("Không cập nhật lịch sử",warning)
                        self.assertEqual(history.read_bytes(),payload)
                        self.assertEqual(load_edit_project(saved).clips,(clip,))
                        self.assertEqual(clip.read_bytes(),b"source")

    def test_ambiguous_or_deep_project_is_rejected_without_writes(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"source")
            saved=save_edit_project(root/"film.cstudio.json",EditProject((clip,)))
            payload=saved.read_bytes()
            self.assertEqual(load_edit_project(saved).clips,(clip,))
            malformed=(payload.replace(b'"ratio":',b'"ratio":"16:9","ratio":',1),b'['*2000+b'0'+b']'*2000)
            for i,raw in enumerate(malformed):
                with self.subTest(i=i):
                    bad=root/f"bad-{i}.cstudio.json";bad.write_bytes(raw)
                    with self.assertRaises(ValueError):load_edit_project(bad)
                    self.assertEqual(bad.read_bytes(),raw)
                    self.assertEqual(saved.read_bytes(),payload)
                    self.assertEqual(clip.read_bytes(),b"source")

    def test_project_round_trip_and_movable_folder(self):
        import json
        from creative_studio_lite import EditProject,LocalVoice,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/"Dự án";base.mkdir()
            a=base/"shot-001.mp4";b=base/"shot-002.mp4";voice=base/"đinh.wav";model=base/"ninh.onnx";music=base/"music.mp3"
            for p in (a,b,voice,model,music):p.write_bytes(b"fixture")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            path=base/"Năm mới.cstudio.json"
            project=EditProject((b,a),ratio="9:16",mute=True,reverse=True,transition_ms=300,music=music,music_volume=63,
                dialogue={a:(voice,"Chúc mừng năm mới!"),b:(LocalVoice(model,1),"Em chúc anh hạnh phúc.")},ambient_volume=37,voice_volume=82)
            save_edit_project(path,project)
            doc=json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(doc["clips"],[a.name,b.name])
            self.assertEqual(doc["dialogue"][1]["voice"]["speaker"],1)
            restored=load_edit_project(path)
            self.assertTrue(restored.reverse)
            self.assertEqual(restored.transition_ms,300)
            self.assertEqual(restored.music_volume,63)
            self.assertEqual(restored.ambient_volume,37)
            self.assertEqual(restored.voice_volume,82)
            self.assertEqual(restored.dialogue[b.resolve()][0].speaker,1)
            moved=base.rename(Path(d)/"Đã chuyển")
            reopened=load_edit_project(moved/path.name)
            self.assertEqual(reopened.clips,tuple((moved/p.name).resolve() for p in (a,b)))
            self.assertEqual(reopened.dialogue[(moved/a.name).resolve()][1],"Chúc mừng năm mới!")
            self.assertEqual(reopened.music,(moved/music.name).resolve())

    def test_project_recovers_missing_media_without_modifying_original(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,MissingProjectMedia
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"Nguồn cũ";old.mkdir()
            a=old/"shot-001.mp4";b=old/"shot-002.mp4";voice=old/"đinh.wav";music=root/"music.mp3"
            for p in (a,b,voice,music):p.write_bytes(b"fixture")
            path=root/"film.cstudio.json"
            save_edit_project(path,EditProject((b,a),manual_order=True,dialogue={a:(voice,"Xin chào!")},music=music))
            original=path.read_bytes();moved=old.rename(root/"Nguồn mới")
            with self.assertRaises(MissingProjectMedia):load_edit_project(path)
            recovered={}
            with self.assertRaises(MissingProjectMedia):load_edit_project(path,recovery_folder=root,recovered=recovered)
            self.assertEqual(recovered,{})
            project=load_edit_project(path,recovery_folder=moved,recovered=recovered)
            self.assertEqual(project.clips,(moved/b.name,moved/a.name))
            self.assertEqual(project.dialogue,{moved/a.name:(moved/voice.name,"Xin chào!")})
            self.assertEqual(project.music,music);self.assertEqual(len(recovered),3)
            self.assertEqual(path.read_bytes(),original)
            saved=save_edit_project(root/"recovered.cstudio.json",project)
            self.assertEqual(load_edit_project(saved),project)
            self.assertEqual(path.read_bytes(),original)

    def test_project_recovery_rejects_collisions_and_invalid_paths(self):
        import json
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-001.mp4";a.write_bytes(b"fixture")
            old1=root/"old1";old2=root/"old2";new=root/"new"
            for folder in (old1,old2,new):folder.mkdir()
            audio=old1/"same.wav";music=old2/"same.wav"
            for p in (audio,music,new/"same.wav"):p.write_bytes(b"fixture")
            path=root/"film.cstudio.json"
            save_edit_project(path,EditProject((a,),audio=audio,music=music))
            audio.unlink();music.unlink();recovered={}
            with self.assertRaises(ValueError):load_edit_project(path,recovery_folder=new,recovered=recovered)
            self.assertEqual(recovered,{})
            data=json.loads(path.read_text(encoding="utf-8"));data["clips"]=["../shot-001.mp4"]
            (new/a.name).write_bytes(b"fixture")
            invalid=root/"invalid.cstudio.json";invalid.write_text(json.dumps(data),encoding="utf-8")
            with self.assertRaises(ValueError):load_edit_project(invalid,recovery_folder=new,recovered=recovered)
            self.assertEqual(recovered,{})
            self.assertEqual(a.read_bytes(),b"fixture")

    def test_project_recovers_sources_from_multiple_selected_folders(self):
        from creative_studio_lite import EditProject,LocalVoice,save_edit_project,load_edit_project,MissingProjectMedia
        import json
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"old";old.mkdir()
            vids=old/"video";voices=old/"voice";models=old/"models"
            for folder in (vids,voices,models):folder.mkdir()
            a,b=vids/"shot-1.mp4",vids/"shot-2.mp4"
            take=voices/"take.wav";model=models/"voice.onnx"
            unchanged=root/"music.mp3"
            for file in (a,b,take,model,unchanged):file.write_bytes(b"fixture")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":1}),encoding="utf-8")
            path=root/"film.cstudio.json"
            save_edit_project(path,EditProject((b,a),manual_order=True,transition_ms=300,music=unchanged,
                              dialogue={a:(take,"Xin chào"),b:(LocalVoice(model),"Chào anh")}))
            before=path.read_bytes()
            new_video=vids.rename(root/"video-new")
            new_voice=voices.rename(root/"voice-new")
            new_models=models.rename(root/"models-new")
            recovered={}
            with self.assertRaises(MissingProjectMedia):
                load_edit_project(path,recovery_folders=[new_video,new_voice],recovered=recovered)
            self.assertEqual(recovered,{})
            project=load_edit_project(path,recovery_folders=[new_video,new_voice,new_models,new_video],recovered=recovered)
            self.assertEqual(project.clips,(new_video/b.name,new_video/a.name))
            self.assertEqual(project.dialogue[new_video/a.name],(new_voice/take.name,"Xin chào"))
            self.assertEqual(project.dialogue[new_video/b.name],(LocalVoice(new_models/model.name),"Chào anh"))
            self.assertEqual(project.music,unchanged)
            self.assertEqual(len(recovered),4)
            self.assertEqual(path.read_bytes(),before)
            result=save_edit_project(root/"recovered.cstudio.json",project)
            self.assertEqual(load_edit_project(result),project)
            self.assertEqual(path.read_bytes(),before)

    def test_project_multi_folder_recovery_rejects_ambiguity_and_does_not_scan_subfolders(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,MissingProjectMedia,MAX_RECOVERY_FOLDERS
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"old";old.mkdir()
            original=old/"shot-1.mp4";original.write_bytes(b"original")
            project=root/"film.cstudio.json";save_edit_project(project,EditProject((original,)))
            before=project.read_bytes()
            first=root/"first";second=root/"second";nested=second/"nested"
            first.mkdir();second.mkdir();nested.mkdir()
            (first/original.name).write_bytes(b"first")
            (nested/original.name).write_bytes(b"nested")
            # Existing valid references win; do not silently relink them.
            self.assertEqual(load_edit_project(project,recovery_folders=[first,second]).clips,(original,))
            original.unlink()
            recovered={}
            with self.assertRaises(MissingProjectMedia):
                load_edit_project(project,recovery_folders=[second],recovered=recovered)
            self.assertEqual(recovered,{})
            self.assertEqual(load_edit_project(project,recovery_folders=[first,second]).clips,(first/original.name,))
            (second/original.name).write_bytes(b"second")
            with self.assertRaisesRegex(ValueError,"nhiều tệp cùng tên"):
                load_edit_project(project,recovery_folders=[first,second],recovered=recovered)
            self.assertEqual(recovered,{})
            with self.assertRaises(ValueError):load_edit_project(project,recovery_folders=[first]*(MAX_RECOVERY_FOLDERS+1))
            with self.assertRaises(ValueError):load_edit_project(project,recovery_folder=first,recovery_folders=[second])
            self.assertEqual(project.read_bytes(),before)
            self.assertEqual((first/original.name).read_bytes(),b"first")
            self.assertEqual((second/original.name).read_bytes(),b"second")

    def test_project_recovers_subtitle_and_whisper_folder_separately(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-1.mp4";a.write_bytes(b"fixture")
            old_sub=root/"captions";old_sub.mkdir()
            srt=old_sub/"text.srt";srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nXin chào\n",encoding="utf-8")
            old_models=root/"old-models";old_models.mkdir()
            whisper=old_models/"whisper";whisper.mkdir()
            for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(whisper/name).write_bytes(b"fixture")
            path=root/"draft.cstudio.json"
            save_edit_project(path,EditProject((a,),subtitles=srt,asr_model=whisper))
            new_sub=old_sub.rename(root/"new-captions")
            new_models=old_models.rename(root/"new-models")
            recovered={}
            project=load_edit_project(path,recovery_folders=[new_sub,new_models],recovered=recovered)
            self.assertEqual(project.subtitles,new_sub/srt.name)
            self.assertEqual(project.asr_model,new_models/whisper.name)
            self.assertEqual(project.clips,(a,))
            self.assertEqual(len(recovered),2)

    def test_recovery_review_rejects_changed_source_or_mapping(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,command_input_manifest,verify_recovered_project,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"old";old.mkdir()
            clip=old/"shot-1.mp4";clip.write_bytes(b"fixture")
            saved=root/"film.cstudio.json";save_edit_project(saved,EditProject((clip,)))
            moved=old.rename(root/"new")
            found={};p=load_edit_project(saved,recovery_folders=[moved],recovered=found)
            guard=command_input_manifest(p)
            verify_recovered_project(saved,[moved],p,found,guard)
            with self.assertRaises(ProjectVerificationError):verify_recovered_project(saved,[moved],p,found,None)
            (moved/clip.name).write_bytes(b"changed")
            with self.assertRaises(ProjectVerificationError):verify_recovered_project(saved,[moved],p,found,guard)
            (moved/clip.name).write_bytes(b"fixture")
            guard=command_input_manifest(p)
            # Original source returns: reviewed replacement is no longer the effective source.
            old.mkdir();clip.write_bytes(b"fixture")
            with self.assertRaisesRegex(ProjectVerificationError,"đường dẫn phục hồi"):
                verify_recovered_project(saved,[moved],p,found,guard)

    def test_recovery_review_rejects_changed_project_settings(self):
        import json
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,command_input_manifest,verify_recovered_project,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"old";old.mkdir()
            clip=old/"shot-1.mp4";clip.write_bytes(b"fixture")
            saved=root/"film.cstudio.json";save_edit_project(saved,EditProject((clip,)))
            moved=old.rename(root/"new");found={}
            p=load_edit_project(saved,recovery_folders=[moved],recovered=found)
            guard=command_input_manifest(p)
            data=json.loads(saved.read_text(encoding="utf-8"));data["ratio"]="16:9"
            saved.write_text(json.dumps(data),encoding="utf-8")
            with self.assertRaisesRegex(ProjectVerificationError,"Dự án hoặc đường dẫn"):
                verify_recovered_project(saved,[moved],p,found,guard)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_recovery_technical_review_reads_relinked_video_without_rendering(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project,command_input_manifest,audit_recovered_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();old=root/"old";old.mkdir()
            clip=old/"shot-1.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=90x160:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            saved=root/"film.cstudio.json";save_edit_project(saved,EditProject((clip,)))
            moved=old.rename(root/"new")
            found={};p=load_edit_project(saved,recovery_folders=[moved],recovered=found)
            guard=command_input_manifest(p);before=saved.read_bytes()
            report=audit_recovered_project(saved,[moved],p,found,guard)
            self.assertEqual(report.counts()["error"],0,report.text())
            self.assertIn("recovery_decode_ok",[code for _,code,_ in report.issues])
            self.assertIn("recovery_limit",[code for _,code,_ in report.issues])
            self.assertEqual(saved.read_bytes(),before)
            self.assertEqual(command_input_manifest(p),guard)
            self.assertEqual(list(moved.iterdir()),[moved/clip.name])
            # Broken same-name replacement is technically rejected, not called valid.
            (moved/clip.name).write_bytes(b"not video")
            p=load_edit_project(saved,recovery_folders=[moved],recovered={})
            report=audit_recovered_project(saved,[moved],p,found,command_input_manifest(p))
            self.assertGreater(report.counts()["error"],0)
            self.assertIn("recovery_decode",[code for _,code,_ in report.issues])

    def test_project_other_assets_and_external_reference(self):
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        import json
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);folder=base/"project";folder.mkdir()
            a=base/"shot-001.mp4";a.write_bytes(b"mock")
            voice=folder/"audio.wav";voice.write_bytes(b"x")
            srt=folder/"captions.srt";srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nXin chào!\n",encoding="utf-8")
            asr=folder/"whisper";asr.mkdir()
            for n in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(asr/n).write_bytes(b"mock")
            path=folder/"draft.cstudio.json"
            # Saving an unfinished draft preserves settings; render rejects conflicts.
            save_edit_project(path,EditProject((a,),audio=voice,subtitles=srt,asr_model=asr))
            data=json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(Path(data["clips"][0]),a.resolve())
            self.assertEqual(data["audio"],"audio.wav")
            p=load_edit_project(path)
            self.assertEqual((p.audio,p.subtitles,p.asr_model),(voice.resolve(),srt.resolve(),asr.resolve()))

    def test_project_rejects_bad_schema_missing_paths_and_overwrite(self):
        import copy,json
        from creative_studio_lite import EditProject,save_edit_project,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);a=base/"shot-001.mp4";a.write_bytes(b"x")
            path=base/"draft.cstudio.json";p=EditProject((a,))
            save_edit_project(path,p);old=path.read_bytes();data=json.loads(old)
            with self.assertRaises(FileExistsError):save_edit_project(path,p)
            self.assertEqual(path.read_bytes(),old)
            self.assertEqual(load_edit_project(path).ambient_volume,0)
            self.assertEqual(load_edit_project(path).voice_volume,100)
            self.assertNotIn("voiceVolume",data)
            cases=[{"schemaVersion":2},{"manualOrder":True},{"schemaVersion":2,"manualOrder":False},{"schemaVersion":True},{"ratio":[]},{"mute":1},{"musicVolume":True},{"ambientVolume":True},{"ambientVolume":101},{"voiceVolume":True},{"voiceVolume":-1},{"voiceVolume":101},{"clips":["../shot-001.mp4"]},
                   {"clips":["//server/share/test.mp4"]},{"clips":["https://invalid.test/test.mp4"]},
                   {"clips":["shot-001.mp4","shot-001.mp4"]},{"clips":["missing.mp4"]},{"dialogue":[{"clip":"shot-001.mp4"}]},{"extra":"x"}]
            for bad in cases:
                candidate=base/"invalid.cstudio.json";candidate.write_text(json.dumps({**data,**bad}),encoding="utf-8")
                with self.subTest(bad=bad),self.assertRaises((ValueError,OSError)):load_edit_project(candidate)
            self.assertEqual(path.read_bytes(),old)
            self.assertEqual(a.read_bytes(),b"x")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_project_cli_real_mp4(self):
        import sys,os
        from creative_studio_lite import EditProject,save_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);a=base/"shot-001.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=0.4","-c:v","libx264","-pix_fmt","yuv420p",str(a)],check=True)
            path=base/"demo.cstudio.json"
            save_edit_project(path,EditProject((a,),ratio="9:16",mute=True))
            result=base/"done.mp4"
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),"render-project",str(path),"--out",str(result)]
            env={**os.environ,"PYTHONIOENCODING":"cp1252"}
            proc=subprocess.run(cmd,capture_output=True,timeout=60,env=env)
            self.assertEqual(proc.returncode,0,proc.stderr.decode("utf-8",errors="replace")+"\n"+proc.stdout.decode("utf-8",errors="replace"))
            video=next(x for x in probe(result,shutil.which("ffprobe"))["streams"] if x["codec_type"]=="video")
            self.assertEqual((video["width"],video["height"]),(720,1280))
            before=result.read_bytes()
            self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=60).returncode,0)
            self.assertEqual(result.read_bytes(),before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_verified_project_cli_success_and_preflight_failure(self):
        import sys
        from creative_studio_lite import EditProject,save_edit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-001.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            plan=base/"saved.cstudio.json";output=base/"verified.mp4"
            save_edit_project(plan,EditProject((clip,),ratio="9:16",mute=True))
            before=plan.read_bytes();source_before=clip.read_bytes()
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),"render-project",str(plan),"--out",str(output),"--verify"]
            result=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8")
            self.assertEqual(result.returncode,0,result.stderr+result.stdout)
            self.assertIn("Kiểm tra kỹ thuật sau khi xuất",result.stdout)
            self.assertIn("0 lỗi",result.stdout)
            video=next(x for x in probe(output,shutil.which("ffprobe"))["streams"] if x["codec_type"]=="video")
            self.assertEqual((video["width"],video["height"]),(720,1280))
            movie_before=output.read_bytes()
            duplicate=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8")
            self.assertNotEqual(duplicate.returncode,0)
            self.assertEqual(output.read_bytes(),movie_before)
            self.assertEqual(plan.read_bytes(),before)
            self.assertEqual(clip.read_bytes(),source_before)
            bad=base/"broken.mp4";bad.write_bytes(b"not video")
            bad_plan=base/"bad.cstudio.json";bad_output=base/"bad-output.mp4"
            save_edit_project(bad_plan,EditProject((bad,),mute=True))
            bad_before=bad_plan.read_bytes()
            cmd[3]=str(bad_plan);cmd[5]=str(bad_output)
            result=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8")
            self.assertEqual(result.returncode,2,result.stderr+result.stdout)
            self.assertIn("chưa xuất MP4",result.stderr)
            self.assertFalse(bad_output.exists())
            self.assertEqual(bad_plan.read_bytes(),bad_before)
            self.assertEqual(bad.read_bytes(),b"not video")

    def test_verified_project_review_failure_preserves_completed_output(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,save_edit_project,render_edit_project,ProjectVerificationError
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"source")
            project=root/"saved.cstudio.json";output=root/"finished.mp4"
            save_edit_project(project,EditProject((clip,),mute=True))
            before=project.read_bytes()
            def publish(*args,**kwargs):
                kwargs["review_info"]["joinedDuration"]=1
                output.write_bytes(b"completed movie")
                return output
            failed=Report("Kiểm tra sau xuất");failed.add("error","test","Lỗi kiểm thử")
            for failure in (failed,RuntimeError("đã dừng kiểm tra")):
                with self.subTest(failure=failure),patch("creative_studio_lite.audit_command_plan",return_value=Report("Kiểm tra trước")),patch("creative_studio_lite.assemble",side_effect=publish),patch("creative_studio_lite.command_output_review") as review:
                    if isinstance(failure,Exception):review.side_effect=failure
                    else:review.return_value=failure
                    with self.assertRaisesRegex(ProjectVerificationError,"MP4 đã lưu"):
                        render_edit_project(project,output,progress=lambda _:None,verify=True)
                    self.assertEqual(review.call_args.args[2]["joinedDuration"],1)
                    self.assertEqual(output.read_bytes(),b"completed movie")
                    self.assertEqual(project.read_bytes(),before)
                    self.assertEqual(clip.read_bytes(),b"source")
                    output.unlink()

    def test_command_guard_tracks_all_effective_local_media(self):
        from creative_studio_lite import EditProject,LocalVoice,command_input_manifest,verify_command_inputs,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            def source(name):
                p=root/name;p.write_bytes(b"source");return p
            first=source("shot-1.mp4");second=source("shot-2.mp4")
            voice=source("voice.wav");audio=source("main.wav")
            srt=source("subs.srt");music=source("music.wav")
            piper=source("voice.onnx");config=source("voice.onnx.json")
            model=root/"whisper";model.mkdir()
            models=[source("whisper/"+name) for name in ("model.bin","config.json","tokenizer.json","vocabulary.txt")]
            project=EditProject((first,second),audio=audio,subtitles=srt,music=music,asr_model=model,
                                dialogue={first:(voice,""),second:(LocalVoice(piper), "Xin chào!")})
            before=command_input_manifest(project)
            self.assertEqual(set(before),{first,second,voice,audio,srt,music,piper,config,*models})
            source("unrelated.txt")
            verify_command_inputs(project,before)
            for path in (first,audio,srt,music,voice,config,models[0]):
                with self.subTest(path=path):
                    guard=command_input_manifest(project)
                    path.write_bytes(b"changed content")
                    with self.assertRaisesRegex(ProjectVerificationError,path.name):
                        verify_command_inputs(project,guard)
            guard=command_input_manifest(project)
            first.unlink()
            with self.assertRaises(ProjectVerificationError):verify_command_inputs(project,guard)

    def test_command_guard_detects_same_size_edit_with_identical_metadata(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,command_input_manifest,verify_command_inputs,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d).resolve()/"shot-1.mp4";clip.write_bytes(b"fixture")
            project=EditProject((clip,))
            # Windows may expose identical timestamps for a very rapid rewrite.
            with patch("creative_studio_lite.input_stat_signature",return_value=(7,1,1,1,1)):
                guard=command_input_manifest(project)
                verify_command_inputs(project,guard)
                clip.write_bytes(b"changed")
                self.assertEqual(len(b"fixture"),len(b"changed"))
                with self.assertRaises(ProjectVerificationError):verify_command_inputs(project,guard)

    def test_large_source_guard_samples_head_middle_and_tail(self):
        from creative_studio_lite import sample_input_digest,INPUT_SAMPLE_BYTES
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d).resolve()/"shot-1.mp4"
            size=INPUT_SAMPLE_BYTES*8
            original=b"a"*size
            for offset in (0,(size-INPUT_SAMPLE_BYTES)//2,size-1):
                clip.write_bytes(original)
                before=sample_input_digest(clip,size)
                with clip.open("r+b") as f:f.seek(offset);f.write(b"b")
                self.assertNotEqual(sample_input_digest(clip,size),before)
            self.assertEqual(clip.stat().st_size,size)

    def test_render_guard_hashes_unsampled_bytes_and_can_cancel(self):
        from unittest.mock import patch
        import threading
        from creative_studio_lite import EditProject,command_input_manifest,verify_command_inputs,ProjectVerificationError,INPUT_SAMPLE_BYTES
        from quality_check import Report
        from creative_studio_lite import audit_guarded_command
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d).resolve()/"shot-1.mp4";size=INPUT_SAMPLE_BYTES*8
            clip.write_bytes(b"a"*size);project=EditProject((clip,))
            # Simulate coarse metadata: a same-sized edit outside every legacy sample.
            with patch("creative_studio_lite.input_stat_signature",return_value=(size,1,1,1,1)):
                legacy=command_input_manifest(project)
                with patch("creative_studio_lite.audit_command_plan",return_value=Report("Before")):
                    report,full=audit_guarded_command(project)
                self.assertEqual(report.counts()["error"],0)
                self.assertTrue(full[clip][-1].startswith("sha256:"))
                with clip.open("r+b") as f:f.seek(2*INPUT_SAMPLE_BYTES);f.write(b"b")
                verify_command_inputs(project,legacy)  # Keep compatibility with existing recovery receipts.
                with self.assertRaisesRegex(ProjectVerificationError,"Nguồn đã thay đổi"):
                    verify_command_inputs(project,full)
                cancel=threading.Event();cancel.set()
                with self.assertRaisesRegex(RuntimeError,"Đã dừng"):
                    command_input_manifest(project,full=True,cancelled=cancel)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_verified_render_rechecks_after_preflight_before_publish_and_before_receipt(self):
        from unittest.mock import Mock
        from creative_studio_lite import EditProject,save_edit_project,render_edit_project,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=0.5",
                "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            original=clip.read_bytes();project=root/"film.cstudio.json"
            save_edit_project(project,EditProject((clip,),mute=True))
            before=project.read_bytes()
            for stage in ("trước khi mã hóa","trước khi công bố video","after"):
                with self.subTest(stage=stage):
                    clip.write_bytes(original);output=root/"finished.mp4";written=Mock();receipt=Mock()
                    def progress(message):
                        if "Đối chiếu SHA-256 nguồn "+stage in message:clip.write_bytes(original+b"changed")
                    def on_report(phase,report):
                        if phase==stage=="after":clip.write_bytes(original+b"changed")
                    with self.assertRaisesRegex(ProjectVerificationError,"MP4 đã lưu" if stage=="after" else "Nguồn đã thay đổi"):
                        render_edit_project(project,output,progress=progress,verify=True,on_report=on_report,on_written=written,on_export=receipt)
                    self.assertEqual(output.exists(),stage=="after")
                    if stage=="after":written.assert_called_once_with(output);output.unlink()
                    else:written.assert_not_called()
                    receipt.assert_not_called()
                    self.assertEqual(project.read_bytes(),before)
                    self.assertEqual(list(root.glob(".creative-studio-*")),[])
            clip.write_bytes(original)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_command_cli_without_explicit_preflight_still_checks_sources(self):
        import os,sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";movie=root/"film.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=blue:s=160x90:r=30:d=0.5",
                "-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True)
            source=clip.read_bytes()
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),str(clip),"--out",str(movie),"--command","Dựng 1 clip; tắt tiếng gốc; xuất MP4"]
            result=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8",env={**os.environ,"PYTHONIOENCODING":"utf-8"})
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn("Đối chiếu SHA-256 nguồn trước khi mã hóa",result.stdout)
            self.assertIn("Đối chiếu SHA-256 nguồn trước khi công bố video",result.stdout)
            self.assertTrue(movie.is_file());self.assertEqual(clip.read_bytes(),source)
            self.assertFalse((root/"film.cstudio.json").exists())

    def test_command_guard_rejects_changes_during_preflight(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,audit_guarded_command,verify_command_inputs
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d).resolve()/"shot-1.mp4";clip.write_bytes(b"source")
            project=EditProject((clip,))
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("Before")):
                report,guard=audit_guarded_command(project)
                self.assertEqual(report.counts()["error"],0)
                verify_command_inputs(project,guard)
            def audit(*args):
                clip.write_bytes(b"changed during audit")
                return Report("Before")
            with patch("creative_studio_lite.audit_command_plan",side_effect=audit):
                report,guard=audit_guarded_command(project)
                self.assertEqual(report.counts()["error"],1)
                self.assertIsNone(guard)
            bad=Report("Before");bad.add("error","test","test failure")
            with patch("creative_studio_lite.audit_command_plan",return_value=bad):
                self.assertIsNone(audit_guarded_command(project)[1])

    def test_verified_project_refuses_source_changed_after_report(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,save_edit_project,render_edit_project,ProjectVerificationError
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"source")
            project=root/"saved.cstudio.json";output=root/"finished.mp4"
            save_edit_project(project,EditProject((clip,)))
            before=project.read_bytes()
            def on_report(stage,report):
                self.assertEqual(stage,"before")
                clip.write_bytes(b"changed after report")
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("Before")),patch("creative_studio_lite.assemble") as assemble_mock:
                with self.assertRaisesRegex(ProjectVerificationError,"Nguồn đã thay đổi"):
                    render_edit_project(project,output,progress=lambda _:None,verify=True,on_report=on_report)
                assemble_mock.assert_not_called()
            self.assertFalse(output.exists())
            self.assertEqual(project.read_bytes(),before)

    def test_command_repair_guard_is_not_a_permission_to_render(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,audit_command_with_repair_guard,revised_command_transition,command_project_snapshot,ProjectVerificationError
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();a=base/"shot-1.mp4";b=base/"shot-2.mp4"
            for p in (a,b):p.write_bytes(b"fixture")
            plan=parse_command("Dựng 2 clip; chuyển cảnh 500ms; xuất MP4",2)
            snapshot=command_project_snapshot(plan,(a,b))
            bad=Report("Before",suggested_transition_ms=200)
            bad.add("error","dialogue_timing","Lời thoại vượt cảnh")
            with patch("creative_studio_lite.audit_command_plan",return_value=bad):
                report,render_guard,repair_guard=audit_command_with_repair_guard(snapshot)
            self.assertIsNone(render_guard)
            self.assertIsNotNone(repair_guard)
            revised,new_snapshot=revised_command_transition(plan,snapshot,repair_guard,200)
            self.assertEqual(revised.transition_ms,200)
            self.assertTrue(revised.check_before)
            self.assertEqual(new_snapshot.transition_ms,200)
            self.assertEqual(new_snapshot.clips,snapshot.clips)
            self.assertEqual(plan.transition_ms,500)
            self.assertFalse(plan.check_before)
            self.assertEqual(snapshot.transition_ms,500)
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("After")):
                _,fresh_guard,no_repair=audit_command_with_repair_guard(new_snapshot)
            self.assertIsNotNone(fresh_guard)
            self.assertIsNone(no_repair)
            a.write_bytes(b"changed")
            with self.assertRaises(ProjectVerificationError):revised_command_transition(plan,snapshot,repair_guard,200)

    def test_command_repair_guard_rejects_stale_or_unrelated_errors(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,audit_command_with_repair_guard
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            clip=Path(d).resolve()/"shot-1.mp4";clip.write_bytes(b"fixture")
            project=EditProject((clip,))
            def changed(*args):
                report=Report("Before",suggested_transition_ms=0)
                report.add("error","dialogue_timing","Lời thoại vượt cảnh")
                clip.write_bytes(b"changed")
                return report
            with patch("creative_studio_lite.audit_command_plan",side_effect=changed):
                report,guard,repair=audit_command_with_repair_guard(project)
            self.assertIsNone(guard);self.assertIsNone(repair)
            self.assertIsNone(report.suggested_transition_ms)
            self.assertIn("command_inputs",[code for _,code,_ in report.issues])
            bad=Report("Before",suggested_transition_ms=0)
            bad.add("error","ffmpeg","Không mã hóa được")
            with patch("creative_studio_lite.audit_command_plan",return_value=bad):
                report,guard,repair=audit_command_with_repair_guard(project)
            self.assertIsNone(guard);self.assertIsNone(repair);self.assertIsNone(report.suggested_transition_ms)

    def test_saved_render_resume_routes_missing_or_existing_and_rejects_changes(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,save_edit_project,inspect_saved_render,verify_saved_render_resume,saved_render_resume_plan,review_saved_render_movie,ProjectVerificationError
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b=(root/f"shot-{i}.mp4" for i in range(1,3))
            for clip in (a,b):clip.write_bytes(b"fixture")
            path=save_edit_project(root/"film.cstudio.json",EditProject((b,a),manual_order=True,transition_ms=200,reverse=True))
            original=path.read_bytes()
            receipt=inspect_saved_render(path)
            self.assertIsNone(receipt.movie_identity)
            plan,draft=saved_render_resume_plan(receipt)
            self.assertTrue(plan.check_before and plan.save_plan and plan.audit_after and plan.reverse and plan.preserve_order)
            self.assertEqual(draft.clips,(b,a));self.assertEqual(draft.transition_ms,200)
            self.assertEqual(verify_saved_render_resume(receipt),receipt)
            movie=root/"film.mp4";movie.write_bytes(b"film")
            with self.assertRaises(ProjectVerificationError):verify_saved_render_resume(receipt)
            present=inspect_saved_render(path)
            self.assertIsNone(present.project)
            with self.assertRaises(ValueError):saved_render_resume_plan(present)
            a.unlink() # output checking does not depend on original clips
            with patch("postflight.audit_export",return_value=Report("Movie")) as audit:
                report=review_saved_render_movie(present)
                self.assertIn("resume_candidate",[code for _,code,_ in report.issues])
                self.assertEqual(audit.call_args.args[0],movie)
                self.assertNotIn("settings",audit.call_args.kwargs)
            movie.write_bytes(b"new!")
            with self.assertRaises(ProjectVerificationError):review_saved_render_movie(present)
            present=inspect_saved_render(path)
            path.write_bytes(original+b"\n")
            with self.assertRaises(ProjectVerificationError):verify_saved_render_resume(present)
            self.assertEqual(movie.read_bytes(),b"new!")
            uppercase=movie.with_suffix(".MP4")
            movie.rename(uppercase)
            existing=inspect_saved_render(path)
            self.assertIsNotNone(existing.movie_identity)
            self.assertEqual(existing.movie_path.resolve(),uppercase.resolve())
            uppercase.unlink()
            with self.assertRaises(FileNotFoundError):inspect_saved_render(path)
            movie.mkdir()
            with self.assertRaises(ValueError):inspect_saved_render(path)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_saved_render_resume_real_output_review_without_rerendering(self):
        from creative_studio_lite import EditProject,save_edit_project,inspect_saved_render,saved_render_resume_plan,audit_guarded_command,verify_command_inputs,render_edit_project,review_saved_render_movie
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
            source=clip.read_bytes();saved=save_edit_project(root/"film.cstudio.json",EditProject((clip,)))
            before=saved.read_bytes()
            receipt=inspect_saved_render(saved)
            plan,draft=saved_render_resume_plan(receipt)
            report,guard=audit_guarded_command(draft)
            self.assertEqual(report.counts()["error"],0,report.text());self.assertIsNotNone(guard)
            verify_command_inputs(draft,guard)
            movie=render_edit_project(saved,receipt.movie_path,progress=lambda _:None,verify=True)
            data=movie.read_bytes()
            self.assertEqual(review_saved_render_movie(inspect_saved_render(saved)).counts()["error"],0)
            self.assertEqual(movie.read_bytes(),data)
            self.assertEqual(saved.read_bytes(),before);self.assertEqual(clip.read_bytes(),source)

    def test_saved_render_journal_tracks_stages_without_overwrite(self):
        from unittest.mock import patch
        from creative_studio_lite import (EditProject,save_edit_project,inspect_saved_render,begin_render_journal,
            record_render_encoded,record_render_review,render_journal_status,render_journal_folder,review_saved_render_movie)
        from production_memory import snapshot
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"fixture")
            saved=save_edit_project(root/"film.cstudio.json",EditProject((clip,)))
            before=saved.read_bytes()
            with self.assertRaisesRegex(ValueError,"không khớp"):
                begin_render_journal(saved,True,expected_project=EditProject((clip,),ratio="16:9"))
            prepared=begin_render_journal(saved,True,expected_project=EditProject((clip,)))
            folder=render_journal_folder(prepared)
            self.assertIn("chưa ghi nhận xuất",render_journal_status(prepared)[0])
            self.assertEqual(set(x.name for x in folder.iterdir()),{"prepared.json"})
            with self.assertRaises(FileExistsError):begin_render_journal(saved,True)
            movie=prepared.movie_path;movie.write_bytes(b"movie")
            self.assertIsNone(render_journal_status(inspect_saved_render(saved))[1])
            settings=snapshot("9:16",0,True,None,{},None,0,100,25)
            receipt=record_render_encoded(prepared,movie,settings,{"joinedDuration":1.0})
            status,baseline=render_journal_status(receipt)
            self.assertIn("chưa ghi nhận kiểm tra",status)
            self.assertEqual(baseline["settings"],settings)
            self.assertEqual(baseline["joinedDuration"],1.0)
            with self.assertRaises(FileExistsError):record_render_encoded(prepared,movie,settings,{})
            report=Report("Test");report.add("warning","sample","Mẫu")
            # Interrupted postflight can be completed using the stored settings.
            clip.unlink()
            with patch("postflight.audit_export",return_value=report) as audit:
                reviewed=review_saved_render_movie(receipt)
                self.assertEqual(audit.call_args.kwargs["settings"],settings)
                self.assertIn("resume_journal",[code for _,code,_ in reviewed.issues])
            self.assertIn("0 lỗi · 1 cảnh báo",render_journal_status(receipt)[0])
            with self.assertRaises(FileExistsError):record_render_review(receipt,report)
            recorded={x.name:x.read_bytes() for x in folder.iterdir()}
            movie.write_bytes(b"other")
            changed=inspect_saved_render(saved)
            self.assertIsNone(render_journal_status(changed)[1])
            with patch("postflight.audit_export",return_value=Report("Independent")) as audit:
                review_saved_render_movie(changed)
                self.assertNotIn("settings",audit.call_args.kwargs)
            self.assertEqual({x.name:x.read_bytes() for x in folder.iterdir()},recorded)
            self.assertEqual(saved.read_bytes(),before)
            (folder/"encoded.json").write_text("broken",encoding="utf-8")
            self.assertIn("không còn khớp",render_journal_status(changed)[0])
            self.assertEqual(movie.read_bytes(),b"other")

    def test_persisted_source_proof_matches_content_and_detects_replacements(self):
        import json,os
        from unittest.mock import patch,Mock
        from creative_studio_lite import (EditProject,save_edit_project,inspect_saved_render,begin_render_journal,render_journal_folder,
            command_input_manifest,command_source_proof,read_saved_source_evidence,verify_saved_source_evidence,
            audit_saved_render_resume,compare_saved_source_evidence,confirm_saved_source_use,ProjectVerificationError)
        from quality_check import Report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"private-shot.mp4";voice=root/"private-voice.wav"
            clip.write_bytes(b"a"*262144);voice.write_bytes(b"voice")
            draft=EditProject((clip,),dialogue={clip:(voice,"Lời thoại riêng tư")})
            saved=save_edit_project(root/"film.cstudio.json",draft)
            guard=command_input_manifest(draft,full=True)
            self.assertEqual(command_source_proof(guard)["fileCount"],2)
            with self.assertRaisesRegex(ValueError,"lấy mẫu"):
                begin_render_journal(saved,True,source_guard=command_input_manifest(draft))
            self.assertFalse(render_journal_folder(inspect_saved_render(saved)).exists())
            prepared=begin_render_journal(saved,True,expected_project=draft,source_guard=guard)
            marker=render_journal_folder(prepared)/"prepared.json";raw=marker.read_bytes();data=json.loads(raw)
            self.assertEqual(data["version"],2);self.assertEqual(data["sourceProof"],command_source_proof(guard))
            for secret in (clip.name,voice.name,"Lời thoại riêng tư",str(root)):
                self.assertNotIn(secret,raw.decode("utf-8"))
            with patch("creative_studio_lite.command_input_manifest",side_effect=AssertionError("Must not read media")):
                evidence=read_saved_source_evidence(prepared)
            self.assertEqual(evidence.state,"recorded")
            # Metadata-only edits do not change the aggregate content proof.
            st=clip.stat();os.utime(clip,ns=(st.st_atime_ns,st.st_mtime_ns+2_000_000_000))
            with patch("creative_studio_lite.audit_command_plan",return_value=Report("Before")):
                reopened=inspect_saved_render(saved)
                report,new_guard,comparison=audit_saved_render_resume(reopened,reopened.project,evidence)
                self.assertEqual(comparison[0],"match");self.assertNotEqual(new_guard,guard)
                ask=Mock(return_value=False);self.assertTrue(confirm_saved_source_use(comparison,ask));ask.assert_not_called()
                with clip.open("r+b") as f:f.seek(65536);f.write(b"b")
                report,new_guard,comparison=audit_saved_render_resume(reopened,reopened.project,evidence)
                self.assertEqual(comparison[0],"changed");self.assertTrue(any(level=="warning" and code=="resume_sources" for level,code,_ in report.issues))
                self.assertFalse(confirm_saved_source_use(comparison,ask));ask.assert_called_once()
                ask.return_value=True;self.assertTrue(confirm_saved_source_use(comparison,ask))
            self.assertEqual(marker.read_bytes(),raw);self.assertFalse(prepared.movie_path.exists())
            stale_path=save_edit_project(root/"stale.cstudio.json",draft)
            with self.assertRaisesRegex(ProjectVerificationError,"Nguồn đã thay đổi"):
                begin_render_journal(stale_path,True,expected_project=draft,source_guard=guard)
            self.assertFalse(render_journal_folder(inspect_saved_render(stale_path)).exists())
            data["sourceProof"]["sha256"]="0"*64;marker.write_text(json.dumps(data),encoding="utf-8")
            with self.assertRaisesRegex(ProjectVerificationError,"đã đổi"):verify_saved_source_evidence(prepared,evidence)
            marker.write_text("broken",encoding="utf-8")
            invalid=read_saved_source_evidence(prepared)
            self.assertEqual(invalid.state,"invalid");self.assertEqual(compare_saved_source_evidence(invalid,new_guard)[0],"unverified")
            legacy_path=save_edit_project(root/"legacy.cstudio.json",draft)
            legacy=begin_render_journal(legacy_path,True)
            legacy_evidence=read_saved_source_evidence(legacy)
            self.assertEqual(legacy_evidence.state,"legacy");self.assertEqual(compare_saved_source_evidence(legacy_evidence,new_guard)[0],"unverified")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_cli_check_resume_is_read_only_and_refuses_changed_sources(self):
        import os,sys
        from creative_studio_lite import EditProject,save_edit_project,begin_render_journal,command_input_manifest,render_journal_folder
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=blue:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
            draft=EditProject((clip,));saved=save_edit_project(root/"film.cstudio.json",draft)
            receipt=begin_render_journal(saved,True,expected_project=draft,source_guard=command_input_manifest(draft,full=True))
            marker=render_journal_folder(receipt)/"prepared.json";before=(saved.read_bytes(),marker.read_bytes())
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),"check-resume",str(saved)]
            env={**os.environ,"PYTHONIOENCODING":"utf-8"}
            match=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8",env=env)
            self.assertEqual(match.returncode,0,match.stdout+match.stderr);self.assertIn("khớp dấu lần chuẩn bị trước",match.stdout)
            clip.write_bytes(clip.read_bytes()+b"changed")
            changed=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8",env=env)
            self.assertEqual(changed.returncode,2,changed.stdout+changed.stderr);self.assertIn("không khớp dấu SHA-256",changed.stdout)
            self.assertFalse(receipt.movie_path.exists());self.assertEqual((saved.read_bytes(),marker.read_bytes()),before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_saved_render_journal_cli_real_pipeline(self):
        import os,sys
        from creative_studio_lite import inspect_saved_render,render_journal_status,render_journal_folder,read_saved_source_evidence
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(clip)],check=True,timeout=30)
            source=clip.read_bytes();home=root/"profile";home.mkdir()
            env={**os.environ,"HOME":str(home),"USERPROFILE":str(home),"LOCALAPPDATA":str(home)}
            movie=root/"film.mp4"
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),str(clip),"--out",str(movie),"--command",
                 "Dựng 1 clip; tắt tiếng gốc; kiểm tra trước khi dựng; xuất MP4; lưu kế hoạch tự động; kiểm tra sau xuất"]
            result=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8",env=env)
            self.assertEqual(result.returncode,0,result.stdout+"\n"+result.stderr)
            receipt=inspect_saved_render(root/"film.cstudio.json")
            status,encoded=render_journal_status(receipt)
            self.assertIn("đã xuất và kiểm tra MP4, 0 lỗi",status)
            self.assertEqual(encoded["settings"]["ratio"],"9:16")
            self.assertEqual(set(p.name for p in render_journal_folder(receipt).iterdir()),{"prepared.json","encoded.json","reviewed.json"})
            self.assertEqual(read_saved_source_evidence(receipt).state,"recorded")
            self.assertEqual(clip.read_bytes(),source)
            self.assertTrue(movie.is_file())

    def test_command_recovery_history_failure_is_nonfatal(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,save_command_recovery,load_recent_projects,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"source")
            history=root/"recent.json";project=EditProject((clip,),mute=True)
            with patch("creative_studio_lite.recent_projects_path",return_value=history):
                saved,warning=save_command_recovery(root/"film.mp4",project)
                self.assertEqual(warning,"")
                self.assertEqual(load_recent_projects(history),[saved])
                self.assertEqual(load_edit_project(saved).clips,(clip,))
                with self.assertRaises(FileExistsError):save_command_recovery(root/"film.mp4",project)
                self.assertEqual(load_recent_projects(history),[saved])
                history.write_bytes(b"broken history")
                second,warning=save_command_recovery(root/"film2.mp4",project)
                self.assertIn("Không cập nhật lịch sử",warning)
                self.assertEqual(history.read_bytes(),b"broken history")
                self.assertEqual(load_edit_project(second).clips,(clip,))
                self.assertFalse((root/"film2.mp4").exists())
                self.assertEqual(clip.read_bytes(),b"source")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_command_failed_render_keeps_recoverable_plan_in_history(self):
        import os,sys
        from creative_studio_lite import load_recent_projects,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();source=root/"shot-1.mp4";source.write_bytes(b"invalid video")
            home=root/"profile";home.mkdir()
            env={**os.environ,"HOME":str(home),"USERPROFILE":str(home),"LOCALAPPDATA":str(home)}
            history=(home/"CreativeStudioLite" if os.name=="nt" else home/".creative-studio-lite"/"data")/"recent-projects.json"
            output=root/"film.mp4"
            cmd=[sys.executable,str(Path(__file__).with_name("creative_studio_lite.py").resolve()),str(source),"--out",str(output),"--command","Dựng 1 clip; tắt âm thanh gốc; xuất MP4; lưu kế hoạch tự động"]
            result=subprocess.run(cmd,capture_output=True,timeout=60,encoding="utf-8",env=env)
            self.assertNotEqual(result.returncode,0)
            saved=root/"film.cstudio.json"
            self.assertIn("Kế hoạch đã lưu",result.stdout)
            self.assertEqual(load_recent_projects(history),[saved])
            self.assertEqual(load_edit_project(saved).clips,(source,))
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(),b"invalid video")

    def test_command(self):
        plan=parse_command("Dựng 5 clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16; chèn phụ đề; xuất MP4",5,audio=True,subtitles=True)
        self.assertEqual((plan.count,plan.mute,plan.ratio,plan.use_subtitles,plan.use_audio),(5,True,"9:16",True,True))
        for bad in ["Dựng 4 clip","Dựng 5 clip; tạo giọng nữ","Dựng 5 clip; chèn phụ đề","Dựng 5 clip; 9:16; 1:1","Dựng 5 clip; dùng AI trả phí"]:
            with self.assertRaises(ValueError):parse_command(bad,5)
        with self.assertRaises(ValueError):parse_command("Dựng 5 clip; giữ âm thanh gốc",5,audio=True)
    def test_natural_vietnamese_command_matches_structured_plan(self):
        structured="Dựng 7 clip theo tên; tắt tiếng gốc; tạo giọng Piper từ danh sách cảnh; chuyển cảnh 300ms; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất"
        natural=("Hãy ghép nối tất cả 7 clip theo số thứ tự tăng dần, bỏ tiếng gốc, "
                 "lồng tiếng bằng Piper từ danh sách cảnh và tạo phụ đề từ lời thoại. "
                 "Chuyển cảnh mờ chồng 0,3 giây rồi xuất video MP4 dọc 9:16 và kiểm tra phim sau khi xuất nhé.")
        self.assertEqual(parse_command(natural,7),parse_command(structured,7))
        for phrase,ms in (("chuyển cảnh 0,2 giây",200),("chuyển cảnh 0.3 giây",300),("chuyển cảnh mờ chồng 500 ms",500)):
            p=parse_command("Dựng 2 clip, "+phrase+" rồi xuất file MP4 ngang",2)
            self.assertEqual((p.transition_ms,p.ratio),(ms,"16:9"))
        self.assertEqual(parse_command("Nối tất cả clip. Video vuông rồi xuất tệp MP4",2).ratio,"1:1")
        self.assertTrue(parse_command("Dựng tất cả clip theo số thứ tự giảm dần rồi xuất MP4",2).reverse)
        self.assertTrue(parse_command("Dựng 2 clip, tạo phụ đề từ lời thoại",2,dialogue=True).mute)

    def test_natural_vietnamese_command_does_not_guess_invalid_requests(self):
        for phrase in ("xuất MP4 dọc 16:9","phim ngang 9:16","video dọc rồi xuất MP4 1:1",
                       "chuyển cảnh 0,4 giây","chuyển cảnh 0.35 giây",
                       "chuyển cảnh 0,3 giây rồi chuyển cảnh 200ms",
                       "xuất MP4 rồi gửi lên mạng","tạo phụ đề từ lời thoại",
                       "tạo giọng Piper từ danh sách cảnh và chèn phụ đề SRT",
                       "tạo giọng Piper từ danh sách cảnh và tạo phụ đề từ lời thoại và không chèn phụ đề"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                parse_command("Dựng 2 clip, "+phrase,2,subtitles=True)
        with self.assertRaises(ValueError):parse_command("Ghép nối tất cả 3 clip rồi xuất MP4",2)

    def test_command_auto_media_roles_are_explicit_and_unambiguous(self):
        from creative_studio_lite import resolve_command_media,command_project_snapshot,describe_assembly_plan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();other=root/"other";other.mkdir()
            a=root/"shot-1.mp4";b=root/"shot-2.mp4";c=other/"shot-2.mp4"
            audio=root/"am-thanh-moi.wav";music=root/"nhac-nen.MP3";subs=root/"phu-de.srt"
            for p in (a,b,c,audio,music,subs):p.write_bytes(b"fixture")
            plan=parse_command("Dựng 2 clip; tự tìm âm thanh mới; tự tìm phụ đề SRT; tự tìm nhạc nền; nhạc nền 20%",2)
            result=resolve_command_media(plan,[a,b])
            self.assertEqual(result,{"audio":audio,"subtitles":subs,"music":music})
            self.assertIn("nhac-nen.MP3",describe_assembly_plan(plan,[a,b],**result)[1])
            snapshot=command_project_snapshot(plan,[a,b],**result)
            self.assertEqual((snapshot.audio,snapshot.subtitles,snapshot.music),(audio,subs,music))
            self.assertEqual(resolve_command_media(parse_command("Dựng 2 clip",2),[a,b]),dict.fromkeys(result))
            duplicate=root/"am-thanh-moi.mp3";duplicate.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError,"Nhiều tệp"):resolve_command_media(plan,[a,b])
            self.assertEqual(resolve_command_media(plan,[a,b],audio=duplicate)["audio"],duplicate)
            duplicate.unlink();subs.unlink()
            with self.assertRaisesRegex(ValueError,"Không tìm thấy phu-de"):resolve_command_media(plan,[a,b])
            with self.assertRaisesRegex(ValueError,"nhiều thư mục"):resolve_command_media(plan,[a,c])
            for bad in ("tự tìm âm thanh mới và giữ âm thanh gốc","tự tìm âm thanh mới và tạo giọng Piper từ danh sách cảnh","tự tìm phụ đề SRT và tạo phụ đề tự động","tự tìm nhạc nền và không chèn nhạc nền"):
                with self.subTest(bad=bad),self.assertRaises(ValueError):parse_command("Dựng 2 clip; "+bad,2,asr=True)

    def test_command_output_plan_is_read_only_until_confirmed(self):
        from creative_studio_lite import resolve_command_output,prepare_command_output
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();other=root/"other";other.mkdir()
            a=root/"shot-1.mp4";b=root/"shot-2.mp4";c=other/"shot-2.mp4"
            for p in (a,b,c):p.write_bytes(b"fixture")
            plan=parse_command("Dựng 2 clip; xuất MP4; lưu phim tự động",2)
            self.assertTrue(plan.auto_output)
            dest=resolve_command_output(plan,[a,b])
            self.assertEqual(dest,root/"exports"/"Creative-Studio.mp4")
            self.assertFalse(dest.parent.exists())
            self.assertIsNone(resolve_command_output(parse_command("Dựng 2 clip; xuất MP4",2),[a,b]))
            self.assertEqual(resolve_command_output(plan,[a,c],root/"custom.mp4"),root/"custom.mp4")
            with self.assertRaisesRegex(ValueError,"cùng thư mục"):resolve_command_output(plan,[a,c])
            with self.assertRaises(ValueError):parse_command("Dựng 2 clip; xem thử; lưu phim tự động",2)
            with self.assertRaises(ValueError):parse_command("Dựng 2 clip; lưu phim tự động; lưu kết quả tự động",2)
            self.assertEqual(prepare_command_output([a,b],dest),dest)
            self.assertTrue(dest.parent.is_dir());self.assertFalse(dest.exists())
            dest.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):prepare_command_output([a,b],dest)
            next_path=resolve_command_output(plan,[a,b])
            self.assertEqual(next_path.name,"Creative-Studio-002.mp4")
            self.assertEqual(dest.read_bytes(),b"existing")
            with self.assertRaises(ValueError):prepare_command_output([a,b],root/"wrong.mp4")
            dest.unlink();dest.parent.rmdir();dest.parent.write_bytes(b"not a folder")
            with self.assertRaises(ValueError):resolve_command_output(plan,[a,b])

    def test_command_paired_plan_names_and_conflicts(self):
        from creative_studio_lite import resolve_command_output,prepare_command_output,paired_command_project,save_paired_command_project,command_project_snapshot,load_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clip=root/"shot-1.mp4";clip.write_bytes(b"fixture")
            plan=parse_command("Dựng 1 clip; xuất MP4; lưu phim tự động; lưu kế hoạch tự động",1)
            self.assertTrue(plan.save_plan)
            dest=resolve_command_output(plan,[clip])
            self.assertFalse(dest.parent.exists())
            prepare_command_output([clip],dest,save_plan=True)
            sidecar=save_paired_command_project(dest,command_project_snapshot(plan,[clip]))
            self.assertEqual(sidecar,paired_command_project(dest))
            self.assertEqual(load_edit_project(sidecar).clips,(clip,))
            before=sidecar.read_bytes()
            self.assertEqual(resolve_command_output(plan,[clip]).name,"Creative-Studio-002.mp4")
            with self.assertRaises(FileExistsError):prepare_command_output([clip],dest,save_plan=True)
            with self.assertRaises(FileExistsError):save_paired_command_project(dest,command_project_snapshot(plan,[clip]))
            self.assertEqual(sidecar.read_bytes(),before)
            self.assertFalse(dest.exists())
            other=root/"occupied.mp4";other.write_bytes(b"original")
            with self.assertRaises(FileExistsError):save_paired_command_project(other,command_project_snapshot(plan,[clip]))
            self.assertFalse(paired_command_project(other).exists())
        for part in ("chỉ kiểm tra; lưu kế hoạch tự động","xem thử; lưu kế hoạch tự động","lưu kế hoạch tự động; lưu dự án tự động"):
            with self.subTest(part=part),self.assertRaises(ValueError):parse_command("Dựng 1 clip; "+part,1)

    def test_command_preflight_modes_and_conflicts(self):
        plan=parse_command("Dựng 2 clip; chỉ kiểm tra dự án",2)
        self.assertTrue(plan.check_only);self.assertFalse(plan.check_before)
        plan=parse_command("Dựng 2 clip; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; kiểm tra sau xuất",2)
        self.assertTrue(plan.check_before and plan.auto_output and plan.audit_after)
        for command in ("chỉ kiểm tra; xuất MP4","chỉ kiểm tra; xem thử","chỉ kiểm tra; lưu phim tự động","chỉ kiểm tra; kiểm tra sau xuất","chỉ kiểm tra; kiểm tra trước khi dựng","kiểm tra trước khi dựng; kiểm tra trước khi dựng"):
            with self.subTest(command=command),self.assertRaises(ValueError):parse_command("Dựng 2 clip; "+command,2)

    def test_polite_suffix_preserves_transition_nhe(self):
        self.assertEqual(parse_command("Dựng 2 clip; chuyển cảnh nhẹ",2).transition_ms,300)
        self.assertEqual(parse_command("Dựng 2 clip rồi chuyển cảnh nhẹ nhé.",2).transition_ms,300)
        self.assertEqual(parse_command("Dựng 2 clip; chuyển cảnh nhẹ rồi xuất MP4 nhé.",2).transition_ms,300)

    def test_command_auto_dialogue_and_postflight_reject_conflicts(self):
        plan=parse_command("Dựng 2 clip; nhập lời thoại tự động; lời thoại 90%; xuất MP4; kiểm tra phim sau xuất",2,mute=False,audio=True,subtitles=True,asr=True,music=True)
        self.assertTrue(plan.auto_dialogue and plan.audit_after and plan.mute)
        self.assertFalse(plan.use_audio or plan.use_subtitles or plan.use_asr)
        self.assertTrue(plan.use_music);self.assertEqual(plan.voice_volume,90)
        for command in ("giữ âm thanh gốc","chèn âm thanh mới","chèn phụ đề SRT","không chèn phụ đề","tạo phụ đề tự động","nhập lời thoại tự động"):
            with self.subTest(command=command),self.assertRaises(ValueError):
                parse_command("Dựng 2 clip; nhập lời thoại tự động; "+command,2,audio=True,subtitles=True,asr=True)
        with self.assertRaises(ValueError):parse_command("Dựng 2 clip; xem thử phim; kiểm tra phim sau xuất",2)

    def test_command_resolves_complete_dialogue_and_keeps_project_unchanged(self):
        from creative_studio_lite import resolve_command_dialogue,describe_assembly_plan,command_project_snapshot
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-1.mp4";b=root/"shot-2.mp4"
            voice=root/"shot-2.wav";saved=root/"saved.wav"
            for p in (a,b,voice,saved):p.write_bytes(b"fixture")
            existing={a:(saved,"Đã lưu")}
            plan=parse_command("Dựng 2 clip theo thứ tự hiện tại; nhập lời thoại tự động; xuất MP4; kiểm tra phim sau xuất",2)
            with self.assertRaisesRegex(ValueError,"Thiếu"):resolve_command_dialogue(plan,[b,a],existing)
            (root/"shot-2.txt").write_text("Xin chào",encoding="utf-8")
            effective=resolve_command_dialogue(plan,[b,a],existing)
            self.assertEqual(effective,{**existing,b:(voice,"Xin chào")})
            self.assertEqual(existing,{a:(saved,"Đã lưu")})
            separate=parse_command("Dựng 2 clip; nhập lời thoại từ thư mục",2)
            self.assertTrue(separate.choose_dialogue_folder)
            with self.assertRaises(ValueError):resolve_command_dialogue(separate,[b,a],existing)
            self.assertEqual(resolve_command_dialogue(separate,[b,a],existing,root),effective)
            _,description=describe_assembly_plan(plan,[b,a],dialogue=effective)
            self.assertIn("shot-2.mp4 → shot-2.wav: Xin chào",description)
            self.assertIn("Sau xuất: tự kiểm tra",description)
            self.assertEqual(command_project_snapshot(plan,[b,a],dialogue=effective).dialogue,effective)
            other=root/"other";other.mkdir();c=other/"shot-3.mp4";c.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError,"nhiều thư mục"):resolve_command_dialogue(plan,[b,c],{})
            with self.assertRaises(ValueError):resolve_command_dialogue(parse_command("Dựng 2 clip",2),[b,a],folder=root)

    def test_command_piper_scripts_resolve_profiles_and_reject_missing_or_invalid(self):
        import json
        from creative_studio_lite import LocalVoice,resolve_command_dialogue,describe_assembly_plan
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-1.mp4";b=root/"shot-2.mp4"
            model=root/"vi.onnx"
            for p in (a,b,model):p.write_bytes(b"fixture")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            profiles={"Đinh":LocalVoice(model,0),"Ninh":LocalVoice(model,1)}
            plan=parse_command("Dựng 2 clip; tạo giọng Piper theo kịch bản; xuất MP4; kiểm tra phim sau xuất",2,audio=True)
            self.assertTrue(plan.piper_script and plan.auto_dialogue and plan.mute and plan.audit_after)
            self.assertFalse(plan.use_audio)
            for conflict in ("nhập lời thoại tự động","giữ tiếng gốc","chèn phụ đề SRT"):
                with self.assertRaises(ValueError):parse_command("Dựng 2 clip; tạo giọng Piper theo kịch bản; "+conflict,2,subtitles=True)
            script=root/"shot-2.txt";script.write_text("NINH\nChào anh!\n",encoding="utf-8-sig")
            existing={a:(profiles["Đinh"],"Chào em!")}
            effective=resolve_command_dialogue(plan,[b,a],existing,voice_profiles=profiles)
            self.assertEqual(effective,{**existing,b:(profiles["Ninh"],"Chào anh!")})
            self.assertEqual(existing,{a:(profiles["Đinh"],"Chào em!")})
            _,description=describe_assembly_plan(plan,[b,a],dialogue=effective)
            self.assertIn("vi.onnx (mã giọng 1): Chào anh!",description)
            self.assertIn("Tạo giọng Piper cục bộ",description)
            for invalid in ("Giọng lạ\nChào anh","Ninh","Ninh\nA\nB","Ninh\n"+"x"*161):
                script.write_text(invalid,encoding="utf-8")
                with self.subTest(invalid=invalid[:15]),self.assertRaises(ValueError):
                    resolve_command_dialogue(plan,[b,a],existing,voice_profiles=profiles)
            script.unlink()
            with self.assertRaisesRegex(ValueError,"Thiếu kịch bản"):resolve_command_dialogue(plan,[b,a],existing,voice_profiles=profiles)
            self.assertEqual(model.read_bytes(),b"fixture")

    def test_command_piper_manifest_matches_scene_numbers_not_order(self):
        import json
        from creative_studio_lite import LocalVoice,resolve_command_dialogue
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a=root/"shot-002.mp4";b=root/"shot_10_closeup.mp4"
            model=root/"vi.onnx"
            for p in (a,b,model):p.write_bytes(b"fixture")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            profiles={"Đinh":LocalVoice(model,0),"Ninh":LocalVoice(model,1)}
            plan=parse_command("Dựng 2 clip theo thứ tự hiện tại; tạo giọng Piper từ danh sách cảnh; xuất MP4",2)
            self.assertTrue(plan.piper_script and plan.piper_manifest and plan.mute)
            script=root/"dialogue.txt"
            script.write_text("10 | Ninh | Chào anh!\n2 | Đinh | Chào em!",encoding="utf-8-sig")
            kwargs={"voice_profiles":profiles,"script":script}
            expected={a:(profiles["Đinh"],"Chào em!"),b:(profiles["Ninh"],"Chào anh!")}
            self.assertEqual(resolve_command_dialogue(plan,[b,a],**kwargs),expected)
            self.assertEqual(resolve_command_dialogue(plan,[a,b],**kwargs),expected)
            existing={a:(profiles["Đinh"],"Lời cũ")}
            self.assertEqual(resolve_command_dialogue(plan,[b,a],existing,**kwargs),{**expected,**existing})
            with self.assertRaises(ValueError):resolve_command_dialogue(plan,[b,a],folder=root,**kwargs)
            with self.assertRaises(ValueError):resolve_command_dialogue(plan,[b,a],voice_profiles=profiles)
            for invalid in ("2 | Đinh | Chào em!", "2 | Đinh | A\n2 | Ninh | B",
                            "2 | Đinh | A\n10 | Giọng lạ | B","2 | Đinh | A\n10 | Ninh | B\n3 | Đinh | C"):
                script.write_text(invalid,encoding="utf-8")
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                    resolve_command_dialogue(plan,[b,a],**kwargs)
            duplicate=root/"shot_2_other.mp4";duplicate.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError,"không trùng"):resolve_command_dialogue(plan,[a,duplicate],**kwargs)

    def test_piper_manifest_auto_detects_only_standard_local_filename(self):
        import json
        from creative_studio_lite import LocalVoice,resolve_command_dialogue,default_piper_manifest
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();other=root/"other";other.mkdir()
            a=root/"shot-1.mp4";b=root/"shot-2.mp4";c=other/"shot-2.mp4";model=root/"vi.onnx"
            for p in (a,b,c,model):p.write_bytes(b"fixture")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":1}),encoding="utf-8")
            profiles={"Đinh":LocalVoice(model)}
            plan=parse_command("Dựng 2 clip; tạo giọng Piper từ danh sách cảnh",2)
            self.assertIsNone(default_piper_manifest([a,b]))
            manifest=root/"loi-thoai.txt"
            manifest.write_text("1 | Đinh | Chào em\n2 | Đinh | Chào anh",encoding="utf-8")
            self.assertEqual(default_piper_manifest([b,a]),manifest)
            self.assertIsNone(default_piper_manifest([a,c]))
            self.assertEqual(resolve_command_dialogue(plan,[b,a],voice_profiles=profiles)[a][1],"Chào em")
            explicit=parse_command("Dựng 2 clip; tạo giọng Piper từ tệp danh sách cảnh",2)
            self.assertTrue(explicit.choose_dialogue_script)
            with self.assertRaises(ValueError):resolve_command_dialogue(explicit,[a,b],voice_profiles=profiles)
            alternate=root/"other.txt";alternate.write_text("1 | Đinh | Khác\n2 | Đinh | Chào anh",encoding="utf-8")
            self.assertEqual(resolve_command_dialogue(explicit,[a,b],voice_profiles=profiles,script=alternate)[a][1],"Khác")
            self.assertEqual(resolve_command_dialogue(plan,[a,b],voice_profiles=profiles,script=alternate)[a][1],"Khác")

    def test_command_preserves_current_order_or_explicitly_sorts(self):
        for command,manual,reverse,expect in [
            ("Dựng 2 clip",True,False,(True,False)),
            ("Dựng 2 clip",True,True,(True,True)),
            ("Dựng 2 clip theo thứ tự hiện tại",False,True,(True,True)),
            ("Dựng 2 clip; đảo thứ tự hiện tại",True,True,(True,False)),
            ("Dựng 2 clip theo tên",True,True,(False,False)),
            ("Dựng 2 clip theo tên giảm dần",True,False,(False,True)),
            ("Dựng 2 clip theo thứ tự",True,True,(False,False)),
            ("Dựng 2 clip",False,False,(False,False)),
        ]:
            with self.subTest(command=command,manual=manual,reverse=reverse):
                p=parse_command(command,2,reverse=reverse,preserve_order=manual)
                self.assertEqual((p.preserve_order,p.reverse),expect)
        with self.assertRaises(ValueError):
            parse_command("Dựng 2 clip theo tên; giữ thứ tự hiện tại",2,preserve_order=True)

    def test_transition_command(self):
        plan=parse_command("Dựng 3 clip; chuyển cảnh 300ms; xuất MP4",3)
        self.assertEqual(plan.transition_ms,300)
        self.assertEqual(parse_command("Dựng 3 clip; không chuyển cảnh",3,transition_ms=500).transition_ms,0)
        for command,count in [("Dựng 1 clip; chuyển cảnh nhẹ",1),("Dựng 3 clip; chuyển cảnh 100ms",3),("Dựng 3 clip; chuyển cảnh nhẹ; không chuyển cảnh",3)]:
            with self.assertRaises(ValueError):parse_command(command,count)

    def test_asr_plan_and_segments(self):
        from types import SimpleNamespace
        from creative_studio_lite import segments_to_srt
        plan=parse_command("Dựng 2 clip; giữ âm thanh gốc; tạo phụ đề tự động",2,asr=True)
        self.assertTrue(plan.use_asr)
        self.assertFalse(parse_command("Dựng 2 clip; không tạo phụ đề tự động",2,asr=True).use_asr)
        for command,available in [("Dựng 2 clip; tạo phụ đề tự động",False),("Dựng 2 clip; tắt âm thanh gốc; tạo phụ đề tự động",True),("Dựng 2 clip; tạo phụ đề tự động; không tạo phụ đề tự động",True)]:
            with self.assertRaises(ValueError):parse_command(command,2,asr=available)
        result=segments_to_srt([SimpleNamespace(start=.1,end=.6,text=" Xin chào! "),SimpleNamespace(start=.5,end=1.1,text=" Chúc mừng năm mới! ")],1)
        self.assertIn("00:00:00,100 --> 00:00:00,600",result)
        self.assertIn("00:00:00,600 --> 00:00:01,000",result)
        self.assertIn("Chúc mừng năm mới!",result)
        with self.assertRaises(ValueError):segments_to_srt([],1)
        with self.assertRaises(ValueError):segments_to_srt([SimpleNamespace(start=float("nan"),end=.5,text="Sai")],1)

    def test_asr_worker_local_options(self):
        import sys,types,os
        from unittest.mock import patch,MagicMock
        from creative_studio_lite import asr_worker,checked_asr_model
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"model";model.mkdir()
            for n in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/n).write_bytes(b"mock")
            mock=MagicMock()
            mock.model.is_multilingual=True
            mock.transcribe.return_value=([types.SimpleNamespace(start=.1,end=.8,text="Xin chào!")],None)
            factory=MagicMock(return_value=mock)
            with patch.dict(sys.modules,{"faster_whisper":types.SimpleNamespace(WhisperModel=factory)}),patch.dict(os.environ,{},clear=False):
                asr_worker(model,base/"voice.wav",base/"result.srt",1)
                self.assertEqual(os.environ["HF_HUB_OFFLINE"],"1")
            factory.assert_called_once_with(str(model.resolve()),device="cpu",compute_type="int8",local_files_only=True)
            self.assertEqual(mock.transcribe.call_args.kwargs["language"],"vi")
            self.assertEqual(mock.transcribe.call_args.kwargs["task"],"transcribe")
            self.assertIn("Xin chào!",(base/"result.srt").read_text(encoding="utf-8"))
            (model/"tokenizer.json").unlink()
            with self.assertRaises(ValueError):checked_asr_model(model)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_asr_pipeline_mock_engine(self):
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);video=base/"shot-1.mp4";model=base/"whisper model";model.mkdir()
            for n in ("model.bin","config.json","tokenizer.json","vocabulary.txt"):(model/n).write_bytes(b"mock")
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-f","lavfi","-i","sine=frequency=600:duration=1","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(video)],check=True)
            script=base/"mock_asr.py"
            script.write_text("""import sys,os,wave,pathlib
model,audio,out,duration=sys.argv[1:]
assert os.environ['HF_HUB_OFFLINE']=='1'
assert pathlib.Path(model,'tokenizer.json').is_file()
with wave.open(audio,'rb') as w:
    assert w.getframerate()==16000 and w.getnchannels()==1 and w.getnframes()>10000
pathlib.Path(out).write_text('1\n00:00:00,100 --> 00:00:00,800\nXin chào Việt Nam!\n',encoding='utf-8')
""".replace("1\n00:00:00,100 --> 00:00:00,800\nXin chào Việt Nam!\n","1\\n00:00:00,100 --> 00:00:00,800\\nXin chào Việt Nam!\\n"),encoding="utf-8")
            with patch("creative_studio_lite.asr_worker_command",return_value=[sys.executable,str(script)]):
                out=assemble([video],base/"recognized.mp4",mute=False,asr_model=model,progress=lambda _:None)
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","0.4","-i",str(out),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            self.assertGreater(max(frame),100)
            self.assertTrue(any(x["codec_type"]=="audio" for x in probe(out,shutil.which("ffprobe"))["streams"]))
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):assemble([video],target,mute=True,asr_model=model,progress=lambda _:None)
            self.assertFalse(target.exists())

    def test_voice_library_persistence_and_corruption(self):
        import json
        from creative_studio_lite import LocalVoice,save_voice_profile,load_voice_library,remove_voice_profile,checked_voice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"giọng Việt.onnx";model.write_bytes(b"mock")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            path=base/"profiles"/"voices.json"
            save_voice_profile(path,"Đinh – Nam Bắc",LocalVoice(model,0))
            save_voice_profile(path,"Ninh – Nữ Bắc",LocalVoice(model,1))
            profiles=load_voice_library(path)
            self.assertEqual(profiles["Đinh – Nam Bắc"].speaker,0)
            self.assertEqual(profiles["Ninh – Nữ Bắc"].speaker,1)
            old=path.read_bytes()
            with self.assertRaises(ValueError):save_voice_profile(path,"đinh – nam bắc",LocalVoice(model,1))
            self.assertEqual(path.read_bytes(),old)
            save_voice_profile(path,"Đinh – Nam Bắc",LocalVoice(model,1),replace=True)
            self.assertEqual(load_voice_library(path)["Đinh – Nam Bắc"].speaker,1)
            remove_voice_profile(path,"Đinh – Nam Bắc")
            self.assertTrue(model.exists());self.assertNotIn("Đinh – Nam Bắc",load_voice_library(path))
            model.unlink()
            self.assertIn("Ninh – Nữ Bắc",load_voice_library(path))
            with self.assertRaises(OSError):checked_voice(load_voice_library(path)["Ninh – Nữ Bắc"])
            model.write_bytes(b"mock")
            path.write_text("invalid json",encoding="utf-8")
            with self.assertRaises(ValueError):save_voice_profile(path,"Giọng mới",LocalVoice(model,0))
            self.assertEqual(path.read_text(encoding="utf-8"),"invalid json")

    def test_preview_exclusive_and_cancel(self):
        import wave,threading
        from unittest.mock import patch
        from creative_studio_lite import LocalVoice,preview_voice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);dest=base/"đọc thử.wav";cancel=threading.Event()
            def fake(choice,text,out,event):
                self.assertEqual(text,"Xin chào!")
                with wave.open(str(out),"wb") as w:
                    w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(b"\x00\x00"*1200)
                return out
            with patch("creative_studio_lite.synthesize_piper",side_effect=fake):
                self.assertTrue(preview_voice(LocalVoice(base/"fake.onnx"),"Xin chào!",dest,cancel).samefile(dest))
                with wave.open(str(dest),"rb") as w:self.assertEqual(w.getnframes(),1200)
                original=dest.read_bytes()
                with self.assertRaises(FileExistsError):preview_voice(LocalVoice(base/"fake.onnx"),"Xin chào!",dest,cancel)
                self.assertEqual(dest.read_bytes(),original)
                cancel.set()
                target=base/"cancelled.wav"
                with self.assertRaises(RuntimeError):preview_voice(LocalVoice(base/"fake.onnx"),"Xin chào!",target,cancel)
                self.assertFalse(target.exists())

    def test_local_voice_validation(self):
        import json
        from creative_studio_lite import LocalVoice,checked_voice
        with tempfile.TemporaryDirectory() as d:
            model=Path(d)/"giọng Việt.onnx";model.write_bytes(b"test model")
            config=Path(str(model)+".json")
            config.write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            self.assertEqual(checked_voice(LocalVoice(model,1)).speaker,1)
            with self.assertRaises(ValueError):checked_voice(LocalVoice(model,2))
            config.write_text(json.dumps({"espeak":{"voice":"en-us"},"num_speakers":2}),encoding="utf-8")
            with self.assertRaises(ValueError):checked_voice(LocalVoice(model,0))
            config.unlink()
            with self.assertRaises(ValueError):checked_voice(LocalVoice(model,0))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_piper_pipeline_with_mock_engine(self):
        import json,sys,array,math
        from unittest.mock import patch
        from creative_studio_lite import LocalVoice
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);model=base/"giọng Việt.onnx";model.write_bytes(b"mock")
            Path(str(model)+".json").write_text(json.dumps({"espeak":{"voice":"vi"},"num_speakers":2}),encoding="utf-8")
            script=base/"mock_piper.py"
            script.write_text("""import argparse, pathlib, wave, struct, math
p=argparse.ArgumentParser()
for flag in ('-m','-c','-s','--input-file','-f'):p.add_argument(flag,required=True)
a=p.parse_args()
text=pathlib.Path(a.input_file).read_text(encoding='utf-8').strip()
assert text==('Chúc mừng năm mới!' if a.s=='0' else 'Em chúc anh hạnh phúc!')
assert pathlib.Path(a.m).is_file() and pathlib.Path(a.c).is_file()
with wave.open(a.f,'wb') as out:
    out.setparams((1,2,24000,0,'NONE','not compressed'))
    out.writeframes(b''.join(struct.pack('<h', int(5000*math.sin(2*math.pi*(400+200*int(a.s))*i/24000))) for i in range(12000)))
""",encoding="utf-8")
            clips=[]
            for i in range(2):
                video=base/f"shot-{i+1}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
                clips.append(video)
            from creative_studio_lite import resolve_command_dialogue,command_project_snapshot,save_edit_project,load_edit_project,render_edit_project,save_voice_profile,load_voice_library
            library=base/"voices.json"
            save_voice_profile(library,"Đinh",LocalVoice(model,0))
            save_voice_profile(library,"Ninh",LocalVoice(model,1))
            manifest=base/"loi-thoai.txt"
            manifest.write_text("2 | Ninh | Em chúc anh hạnh phúc!\n1 | Đinh | Chúc mừng năm mới!",encoding="utf-8")
            plan=parse_command("Dựng 2 clip; tạo giọng Piper từ danh sách cảnh; xuất MP4",2)
            effective=resolve_command_dialogue(plan,clips,voice_profiles=load_voice_library(library),script=manifest)
            path=save_edit_project(base/"Piper.cstudio.json",command_project_snapshot(plan,clips,dialogue=effective))
            self.assertEqual(load_edit_project(path).dialogue,effective)
            with patch("creative_studio_lite.piper_command",return_value=[sys.executable,str(script)]):
                out=render_edit_project(path,base/"tts.mp4",progress=lambda _:None)
            self.assertAlmostEqual(float(probe(out,shutil.which("ffprobe"))["format"]["duration"]),2,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-map","0:a","-ar","48000","-ac","1","-f","s16le","-"])
            samples=array.array("h",raw)
            def magnitude(freq,start):
                a=samples[round(start*48000):round((start+.2)*48000)]
                re=sum(x*math.cos(2*math.pi*freq*i/48000) for i,x in enumerate(a))
                im=sum(x*math.sin(2*math.pi*freq*i/48000) for i,x in enumerate(a))
                return math.hypot(re,im)*2/len(a)
            self.assertGreater(magnitude(400,.1),1000)
            self.assertGreater(magnitude(600,1.1),1000)
            self.assertLess(magnitude(600,.1),100)
            self.assertLess(magnitude(400,1.1),100)
            target=base/"no-engine.mp4"
            with patch("creative_studio_lite.piper_command",side_effect=RuntimeError("Chưa cài Piper")):
                with self.assertRaisesRegex(RuntimeError,"Chưa cài Piper"):
                    assemble(clips,target,mute=True,dialogue={clips[0]:(LocalVoice(model,0),"Chúc mừng năm mới!")},progress=lambda _:None)
            self.assertFalse(target.exists())

    def test_command_plan_description_is_complete_and_matches_render(self):
        from creative_studio_lite import describe_assembly_plan
        clips=[Path(f"shot-{i:03d}.mp4") for i in range(30,0,-1)]
        plan=parse_command("Dựng 30 clip theo thứ tự hiện tại; chuyển cảnh nhẹ; nhạc nền 23%; lời thoại 90%; xem thử phim",
                           30,audio=True,subtitles=True,music=True)
        mode,desc=describe_assembly_plan(plan,clips,audio="voice.wav",subtitles="captions.srt",music="music.mp3")
        self.assertEqual(mode,"Xem thử phim")
        for value in ("360 × 640","voice.wav","captions.srt","music.mp3 · 23%","Lời thoại: 90%","8.7 giây","01. shot-030.mp4","30. shot-001.mp4"):
            self.assertIn(value,desc)
        self.assertLess(desc.index("01. shot-030.mp4"),desc.index("30. shot-001.mp4"))
        with self.assertRaises(ValueError):describe_assembly_plan(plan,clips)
        with self.assertRaises(ValueError):describe_assembly_plan(plan,clips[:-1],audio="voice.wav",subtitles="captions.srt",music="music.mp3")
        p=parse_command("Dựng 2 clip; lời thoại 90%; xuất MP4",2,dialogue=True)
        mode,desc=describe_assembly_plan(p,clips[:2],dialogue={clips[0]:("voice.wav","Chào em")})
        self.assertEqual(mode,"Xuất MP4");self.assertIn("720 × 1280",desc);self.assertIn("Tạo từ lời thoại theo cảnh",desc)
        bad=parse_command("Dựng 2 clip; giữ tiếng gốc",2,dialogue=True)
        with self.assertRaises(ValueError):describe_assembly_plan(bad,clips[:2],dialogue={clips[0]:("voice.wav","Chào em")})

    def test_command_audit_snapshot_uses_effective_command_settings(self):
        from creative_studio_lite import command_project_snapshot
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();a=base/"shot-001.mp4";b=base/"shot-002.mp4"
            audio=base/"voice.wav";music=base/"music.wav";srt=base/"captions.srt"
            for p in (a,b,audio,music):p.write_bytes(b"fixture")
            srt.write_text("1\n00:00:00,000 --> 00:00:10,000\nXin chào\n",encoding="utf-8")
            plan=parse_command("Dựng 2 clip theo thứ tự hiện tại; không chèn nhạc nền; lời thoại 0%; chuyển cảnh nhẹ",
                               2,audio=True,subtitles=True,music=True)
            snapshot=command_project_snapshot(plan,[b,a],audio=audio,subtitles=srt,music=music)
            self.assertEqual(snapshot.clips,(b,a));self.assertTrue(snapshot.manual_order)
            self.assertIsNone(snapshot.music);self.assertEqual(snapshot.voice_volume,0)
            visited=[]
            def inspect(path):
                visited.append(path)
                if path==audio:return {"streams":[{"codec_type":"audio","duration":"12"}]}
                return {"streams":[{"codec_type":"video","duration":"4","width":720,"height":1280}]}
            report=audit_project(snapshot,inspect=inspect)
            self.assertEqual(visited,[b,a,audio])
            self.assertIn("7.70",report.summary)
            codes=[r[1] for r in report.issues]
            self.assertIn("muted_voice",codes);self.assertIn("srt_end",codes)
            self.assertIn("voice_trim",codes)

    def test_command_templates_persist_and_do_not_overwrite(self):
        from assembly_workflow import BUILTIN_COMMANDS,load_command_templates,save_command_template,remove_command_template
        for command in BUILTIN_COMMANDS.values():
            self.assertEqual(parse_command(command,7).count,7)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"commands.json"
            self.assertEqual(load_command_templates(path),{})
            command="Dựng tất cả clip; chuyển cảnh nhẹ; xem thử phim"
            self.assertEqual(save_command_template(path,"Phim Tết",command),{"Phim Tết":command})
            self.assertEqual(load_command_templates(path),{"Phim Tết":command})
            before=path.read_bytes()
            for name,text in (("phim tết","Dựng tất cả clip"),("","Dựng clip"),("Mới","x"*501)):
                with self.assertRaises(ValueError):save_command_template(path,name,text)
                self.assertEqual(path.read_bytes(),before)
            self.assertEqual(remove_command_template(path,"Phim Tết"),{})
            broken=b"{oops";path.write_bytes(broken)
            with self.assertRaises(ValueError):save_command_template(path,"Mới",command)
            self.assertEqual(path.read_bytes(),broken)
            self.assertEqual(list(path.parent.iterdir()),[path])

    def test_command_preview_is_exclusive_with_export(self):
        for phrase in ("xem thử","xem thử phim","dựng bản xem thử","chỉ xem thử"):
            self.assertTrue(parse_command("Dựng 2 clip; "+phrase,2).preview_only)
        self.assertFalse(parse_command("Dựng 2 clip",2).preview_only)
        self.assertFalse(parse_command("Dựng 2 clip; xuất MP4",2).preview_only)
        for command in ("xem thử phim; xuất MP4","xuất MP4; xem thử","xem thử; chỉ xem thử"):
            with self.assertRaises(ValueError):parse_command("Dựng 2 clip; "+command,2)

    def test_command_audio_levels(self):
        plan=parse_command("Dựng 2 clip; nhạc nền 23%; lời thoại 90%; tiếng nền gốc 10%",2,music=True,audio=True)
        self.assertEqual((plan.music_volume,plan.voice_volume,plan.ambient_volume),(23,90,10))
        plan=parse_command("Dựng 2 clip; giọng đọc 0%",2,dialogue=True,music_volume=73,ambient_volume=17)
        self.assertEqual((plan.music_volume,plan.voice_volume,plan.ambient_volume),(73,0,17))
        plan=parse_command("Dựng 2 clip",2,music_volume=31,ambient_volume=12,voice_volume=78)
        self.assertEqual((plan.music_volume,plan.voice_volume,plan.ambient_volume),(31,78,12))
        for command in ("nhạc nền 101%","nhạc nền -10%","nhạc nền 20%; nhạc nền 25%",
                        "lời thoại 20%; giọng đọc 25%","nhạc nền 20%; không chèn nhạc nền"):
            with self.subTest(command=command),self.assertRaises(ValueError):
                parse_command("Dựng 2 clip; "+command,2,music=True,audio=True)
        for command in ("nhạc nền 20%","lời thoại 80%","tiếng nền gốc 10%"):
            with self.assertRaises(ValueError):parse_command("Dựng 2 clip; "+command,2)
        with self.assertRaises(ValueError):parse_command("Dựng 2 clip",2,voice_volume=True)

    def test_natural_mixing_absolute_targets_and_unicode(self):
        import unicodedata
        from assembly_workflow import parse_mix_command
        natural="Hãy giảm nhạc nền xuống còn 20%, giữ tiếng môi trường ở mức 35% và đặt giọng đọc 90 phần trăm nhé."
        expected={"music_volume":20,"ambient_volume":35,"voice_volume":90}
        for command in (natural,unicodedata.normalize("NFD",natural)):
            self.assertEqual(parse_mix_command(command,has_voice=True,has_music=True),expected)
            plan=parse_command("Dựng 2 clip; "+unicodedata.normalize("NFC",command).removesuffix(" nhé.")+"; xem thử phim",2,audio=True,music=True)
            self.assertEqual({key:getattr(plan,key) for key in expected},expected)
            self.assertTrue(plan.preview_only and plan.use_audio and plan.use_music)
        self.assertEqual(parse_mix_command("Tắt nhạc nền; tăng âm lượng lời thoại lên 100%",has_voice=True,has_music=True),{"music_volume":0,"voice_volume":100})
        self.assertEqual(parse_mix_command("Chỉnh nền gốc về mức 18%",has_voice=True),{"ambient_volume":18})
        self.assertTrue(parse_command("Dựng 2 clip; tắt nhạc nền",2,music=True).use_music)
        self.assertEqual(parse_command("Dựng 2 clip; tắt nhạc nền",2,music=True).music_volume,0)

    def test_mixing_rejects_relative_ambiguous_or_inactive_sources(self):
        from assembly_workflow import parse_mix_command
        for bad in ("giảm nhạc nền 20%","tăng lời thoại thêm 10%","giữ tiếng mưa 30%",
                    "nhạc nền 101%","nhạc nền -10%","nhạc nền 10,5%","nhạc nền 20%; nhạc nền 30%",
                    "giọng đọc 65%; lời thoại 40%","giọng đọc 70%; xuất MP4","giọng đọc 70%; xóa nguồn",
                    "tắt tiếng gốc","tỷ lệ 9:16"," ; ", "nhạc nền 20%;"+"x"*500):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                parse_mix_command(bad,has_voice=True,has_music=True)
        for command,context in (("tắt nhạc nền",{"has_voice":True}),
                                ("lời thoại 90%",{"has_music":True}),
                                ("tiếng nền gốc 30%",{})):
            with self.subTest(command=command),self.assertRaises(ValueError):
                parse_mix_command(command,**context)
        with self.assertRaises(ValueError):
            parse_command("Dựng 2 clip; giảm nhạc nền xuống 20%; không chèn nhạc nền",2,music=True)

    def test_natural_transition_settings_and_mixer_without_render(self):
        from assembly_workflow import parse_edit_settings_command,parse_movie_settings_command
        for phrase,expected in (("Giảm chuyển cảnh xuống 0,2 giây",200),("Tăng thời lượng mờ chồng lên 500 ms",500),
                                ("Đặt chuyển cảnh về mức 300ms",300),("Bỏ mờ chồng",0),("chuyen canh nhe",300)):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_edit_settings_command(phrase,2),{"transition_ms":expected})
                self.assertEqual(parse_command("Dựng 2 clip; "+phrase+"; xuất MP4",2).transition_ms,expected)
        phrase="Giảm chuyển cảnh xuống 0,2 giây và đặt giọng đọc 90%; tắt nhạc nền"
        updates=parse_edit_settings_command(phrase,2,has_voice=True,has_music=True)
        self.assertEqual(updates,{"transition_ms":200,"voice_volume":90,"music_volume":0})
        actual=parse_movie_settings_command(phrase,2,"9:16",audio=True,music=True,transition_ms=500,ambient_volume=37)
        self.assertEqual(actual,{"keep_original":False,"transition_ms":200,"voice_volume":90,"music_volume":0,"ambient_volume":37})
        self.assertEqual(parse_edit_settings_command("Bỏ chuyển cảnh",1),{"transition_ms":0})

    def test_natural_transition_settings_reject_entire_ambiguous_request(self):
        from assembly_workflow import parse_edit_settings_command
        for phrase in ("giảm chuyển cảnh 0,2 giây","tăng chuyển cảnh lên 0,4 giây","chuyển cảnh 100ms",
                       "bỏ mờ chồng; chuyển cảnh 200ms","chỉnh giọng đọc 90%; xuất MP4",
                       "bỏ mờ chồng; tự tìm nhạc nền","đặt chuyển cảnh về 200ms; đặt giọng đọc 20%; giọng đọc 30%"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                parse_edit_settings_command(phrase,2,has_voice=True,has_music=True)
        for count,phrase in ((1,"chuyển cảnh 300ms"),(0,"bỏ mờ chồng"),(2,"nhạc nền 20%; bỏ mờ chồng")):
            with self.subTest(count=count,phrase=phrase),self.assertRaises(ValueError):parse_edit_settings_command(phrase,count)
        with self.assertRaises(ValueError):parse_command("Dựng 2 clip; giảm chuyển cảnh xuống 200ms; bỏ mờ chồng",2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_natural_transition_settings_real_mp4(self):
        from dataclasses import replace
        from assembly_workflow import parse_edit_settings_command
        from creative_studio_lite import EditProject,save_edit_project,render_edit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clips=(root/"shot-1.mp4",root/"shot-2.mp4")
            for path in clips:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=72x128:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            srt=root/"film.srt";srt.write_text("1\n00:00:01,300 --> 00:00:01,700\nKiểm thử\n",encoding="utf-8")
            source=EditProject(clips,transition_ms=500,subtitles=srt)
            before={p:p.read_bytes() for p in (*clips,srt)}
            updates=parse_edit_settings_command("Giảm chuyển cảnh xuống 0,2 giây",2)
            revised=replace(source,**updates)
            self.assertEqual(source.transition_ms,500);self.assertEqual(revised.transition_ms,200)
            self.assertEqual(set(root.iterdir()),set(before))
            saved=save_edit_project(root/"film.cstudio.json",revised)
            movie=render_edit_project(saved,root/"film.mp4",progress=lambda _:None,verify=True)
            self.assertAlmostEqual(float(probe(movie,shutil.which("ffprobe"))["format"]["duration"]),1.8,delta=.1)
            self.assertEqual({p:p.read_bytes() for p in before},before)

    def test_mix_only_movie_command_preserves_controls(self):
        from assembly_workflow import parse_movie_settings_command
        current=dict(audio=True,music=True,subtitles=True,transition_ms=300,ambient_volume=27,voice_volume=83,music_volume=45)
        result=parse_movie_settings_command("Giảm nhạc nền xuống 17% và tắt giọng đọc",3,"9:16",**current)
        self.assertEqual(result,{"keep_original":False,"transition_ms":300,"ambient_volume":27,"voice_volume":0,"music_volume":17})
        with self.assertRaises(ValueError):parse_movie_settings_command("Tắt nhạc nền; xuất MP4",3,"9:16",**current)
        with self.assertRaises(ValueError):parse_movie_settings_command("Tắt nhạc nền",3,"9:16")
        self.assertEqual(parse_movie_settings_command("Giữ tiếng nền gốc ở 35%",2,"9:16",dialogue=True)["ambient_volume"],35)

    def test_music_command(self):
        self.assertTrue(parse_command("Dựng 2 clip; chèn nhạc nền",2,music=True).use_music)
        self.assertFalse(parse_command("Dựng 2 clip; không chèn nhạc nền",2,music=True).use_music)
        with self.assertRaises(ValueError):
            parse_command("Dựng 2 clip; chèn nhạc nền",2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_background_ducking_and_loop(self):
        import array,math
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); clips=[]
            for i in range(1,3):
                video=base/f"shot-{i}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=2","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
                clips.append(video)
            for name,freq,duration in [("voice",600,1),("background",400,.5)]:
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"sine=frequency={freq}:duration={duration}","-ar","48000","-c:a","pcm_s16le",str(base/f"{name}.wav")],check=True)
            out=assemble(clips,base/"mixed.mp4",mute=True,dialogue={clips[1]:(base/"voice.wav","Đinh: Chúc mừng năm mới!")},music=base/"background.wav",music_volume=37,progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),4,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-map","0:a","-ar","48000","-ac","1","-f","s16le","-"])
            samples=array.array("h",raw)
            def magnitude(freq, start, end):
                a=samples[round(start*48000):round(end*48000)]
                re=sum(x*math.cos(2*math.pi*freq*i/48000) for i,x in enumerate(a))
                im=sum(x*math.sin(2*math.pi*freq*i/48000) for i,x in enumerate(a))
                return math.hypot(re,im)*2/len(a)
            normal=magnitude(400,1,1.3)
            ducked=magnitude(400,2.4,2.7)
            self.assertGreater(normal,300)
            self.assertLess(ducked,normal*.65)
            self.assertGreater(magnitude(600,2.4,2.7),1500)
            self.assertGreater(magnitude(400,3.4,3.6),normal*.7)
            self.assertLess(magnitude(400,3.93,3.99),normal*.3)
            music_only=assemble([clips[0]],base/"music_only.mp4",mute=True,music=base/"background.wav",progress=lambda _:None)
            self.assertAlmostEqual(float(probe(music_only,shutil.which("ffprobe"))["format"]["duration"]),2,delta=.1)
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):
                assemble([clips[0]],target,mute=True,music=base/"background.wav",music_volume=101,progress=lambda _:None)
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_dialogue_alignment(self):
        import array
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); clips=[]
            for i in range(1,3):
                video=base/f"shot-{i}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
                clips.append(video)
            voice=base/"voice.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=frequency=600:duration=0.4","-c:a","pcm_s16le",str(voice)],check=True)
            out=assemble(clips,base/"dub.mp4",mute=True,transition_ms=200,dialogue={clips[1]:(voice,"Ninh: Chúc mừng năm mới!")},progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),1.8,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-map","0:a","-ar","48000","-ac","1","-f","s16le","-"])
            samples=array.array("h",raw)
            self.assertLess(max(abs(v) for v in samples[4800:24000]),50)
            self.assertGreater(max(abs(v) for v in samples[52800:62400]),500)
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","1.2","-i",str(out),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            self.assertGreater(max(frame),100)
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):
                assemble(clips,target,mute=False,dialogue={clips[1]:(voice,"Lời thoại")},progress=lambda _:None)
            self.assertFalse(target.exists())
            long_voice=base/"long.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","sine=frequency=600:duration=0.9","-c:a","pcm_s16le",str(long_voice)],check=True)
            with self.assertRaisesRegex(ValueError,"Lời thoại cảnh 2 dài hơn"):
                assemble(clips,target,mute=True,transition_ms=300,dialogue={clips[1]:(long_voice,"Lời thoại")},progress=lambda _:None)
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_crossfade(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); clips=[]
            for i,color in enumerate(("red","blue","green"),1):
                video=base/f"shot-{i}.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",f"color={color}:s=160x90:r=30:d=1","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","1","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(video)],check=True)
                clips.append(video)
            out=assemble(clips,base/"fade.mp4",ratio="16:9",transition_ms=300,progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),2.4,delta=.1)
            self.assertTrue(any(x["codec_type"]=="audio" for x in data["streams"]))
            raw=subprocess.check_output(["ffmpeg","-v","error","-ss","0.85","-i",str(out),"-frames:v","1","-vf","scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(raw[0],60);self.assertGreater(raw[2],60)
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):assemble([clips[0]],target,transition_ms=300,progress=lambda _:None)
            self.assertFalse(target.exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_subtitles(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            video=base/"shot-1.mp4"
            srt=base/"Chúc mừng.srt"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True)
            srt.write_text("1\n00:00:00,100 --> 00:00:00,800\nChúc mừng năm mới\n",encoding="utf-8")
            self.assertEqual(read_subtitles(srt)[1],.8)
            out=assemble([video],base/"withsubs.mp4",ratio="9:16",mute=True,subtitles=srt,progress=lambda _:None)
            data=probe(out,shutil.which("ffprobe"))
            self.assertAlmostEqual(float(data["format"]["duration"]),1,delta=.1)
            raw=subprocess.check_output(["ffmpeg","-v","error","-ss","0.4","-i",str(out),"-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"])
            self.assertGreater(max(raw),100) # bright text actually burned into black frame
            srt.write_text("1\n00:00:00,100 --> 00:00:02,800\nToo long\n",encoding="utf-8")
            target=base/"invalid.mp4"
            with self.assertRaises(ValueError):assemble([video],target,mute=True,subtitles=srt,progress=lambda _:None)
            self.assertFalse(target.exists())



class QualityTests(unittest.TestCase):
    def test_scene_inventory_audit_partial_conflicts_and_warnings(self):
        from quality_check import audit_scene_inventory
        import threading
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            names={"shot-001.mp4":b"one","shot-003.mp4":b"", "shot-004.mp4":b"a",
                   "shot-004.mov":b"b","shot-005.mp4":b"five","shot-008.mp4":b"extra"}
            for name,data in names.items():(base/name).write_bytes(data)
            def inspect(path):
                return {"streams":[{"codec_type":"video","duration":"8" if path.name.startswith("shot-001") else "3",
                                    "width":720 if path.name.startswith("shot-001") else 1280,
                                    "height":1280 if path.name.startswith("shot-001") else 720,"avg_frame_rate":"24/1"}]}
            sampled=[]
            report=audit_scene_inventory({"shots":[{}]*5,"ratio":"9:16"},base,inspect=inspect,sample=sampled.append)
            codes=[code for _,code,_ in report.issues]
            self.assertEqual([p.name for p in sampled],["shot-001.mp4","shot-005.mp4"])
            for code in ("scene_missing","scene_invalid","scene_duplicate","scene_extra","aspect","scene_duration"):
                self.assertIn(code,codes)
            self.assertEqual(codes.count("scene_readable"),2)
            self.assertIn("2/5",report.summary);self.assertNotIn("tổng",report.summary)
            self.assertIn("24.00 FPS",report.text())
            self.assertEqual({p.name:p.read_bytes() for p in base.iterdir()},names)
            event=threading.Event();event.set()
            with self.assertRaises(RuntimeError):audit_scene_inventory({"shots":[{}],"ratio":"9:16"},base,inspect=inspect,sample=self.fail,cancelled=event)

    def test_scene_audit_sample_failure_or_replacement_not_readable(self):
        from quality_check import audit_scene_inventory
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);one=base/"shot-001.mp4";two=base/"shot-002.mp4"
            one.write_bytes(b"fixture");two.write_bytes(b"fixture")
            def inspect(_):
                return {"streams":[{"codec_type":"video","duration":"8","width":720,"height":1280}]}
            def sample(path):
                if path.name==one.name:raise ValueError("decode failed")
                path.write_bytes(b"replacement")
            report=audit_scene_inventory({"shots":[{},{}],"ratio":"9:16"},base,inspect=inspect,sample=sample)
            self.assertIn("0/2",report.summary)
            self.assertEqual([code for _,code,_ in report.issues].count("media"),2)
            self.assertNotIn("scene_readable",[code for _,code,_ in report.issues])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_scene_audit_real_frame_and_invalid_container(self):
        from quality_check import audit_scene_inventory
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);good=folder/"shot-001.mp4";bad=folder/"shot-002.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=90x160:r=24:d=1",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(good)],check=True)
            bad.write_bytes(b"not video")
            original=good.read_bytes()
            report=audit_scene_inventory({"shots":[{},{}],"ratio":"9:16"},folder)
            self.assertIn("1/2",report.summary)
            self.assertIn("90×160",report.text())
            self.assertIn("media",[code for _,code,_ in report.issues])
            self.assertEqual(good.read_bytes(),original);self.assertEqual(bad.read_bytes(),b"not video")
            self.assertEqual(sorted(p.name for p in folder.iterdir()),["shot-001.mp4","shot-002.mp4"])

    def test_boundary_missing_duplicate_changed_and_cancellation(self):
        import threading
        from quality_check import boundary_frames
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);one=base/"shot-001.mp4";two=base/"shot-002.mp4"
            one.write_bytes(b"fixture")
            def inspect(path):return {"streams":[{"codec_type":"video","duration":"8"}]}
            calls=[]
            def sample(path,pos):calls.append((path.name,pos));return b"png"
            result=boundary_frames(base,3,1,inspect=inspect,sample=sample)
            self.assertEqual(calls,[(one.name,7.5)])
            self.assertEqual(result[0]["png"],b"png");self.assertIsNotNone(result[1]["error"])
            two.write_bytes(b"fixture");(base/"shot-002.mov").write_bytes(b"duplicate")
            result=boundary_frames(base,3,1,inspect=inspect,sample=sample)
            self.assertIsNone(result[1]["png"])
            (base/"shot-002.mov").unlink()
            def replace(path,pos):path.write_bytes(b"changed content");return b"png"
            self.assertTrue(all(r["error"] for r in boundary_frames(base,3,1,inspect=inspect,sample=replace)))
            cancel=threading.Event();cancel.set()
            with self.assertRaises(RuntimeError):boundary_frames(base,3,1,inspect=inspect,sample=self.fail,cancelled=cancel)
            with self.assertRaises(ValueError):boundary_frames(base,3,3,inspect=inspect,sample=self.fail)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_boundary_real_samples_near_end_and_start(self):
        from quality_check import boundary_frames,local_boundary_sample
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);a=folder/"shot-001.mp4";b=folder/"shot-002.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=90x160:r=24:d=1",
                "-f","lavfi","-i","color=blue:s=90x160:r=24:d=1","-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0",
                "-c:v","libx264","-pix_fmt","yuv420p",str(a)],check=True)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=90x160:r=24:d=1",
                "-c:v","libx264","-pix_fmt","yuv420p",str(b)],check=True)
            before={p.name:p.read_bytes() for p in (a,b)}
            frames=boundary_frames(folder,2,1)
            self.assertTrue(all(f["error"] is None for f in frames),frames)
            self.assertAlmostEqual(frames[0]["position"],1.5,places=2)
            self.assertEqual(frames[1]["position"],0)
            self.assertNotEqual(frames[0]["png"],local_boundary_sample(a,"ffmpeg",0))
            self.assertEqual(frames[1]["png"],local_boundary_sample(b,"ffmpeg",0))
            self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()},before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_import_real_video_validates_before_replacing(self):
        from scene_progress import prepare_clip_import,import_scene_clip
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();folder=base/"clips";folder.mkdir()
            source=base/"flow download.mp4";bad=base/"broken.mp4";bad.write_bytes(b"not video")
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=90x160:r=24:d=1",
                "-c:v","libx264","-pix_fmt","yuv420p",str(source)],check=True)
            target,_=import_scene_clip(prepare_clip_import(folder,1,1,source))
            self.assertEqual(target.read_bytes(),source.read_bytes())
            with self.assertRaises(ValueError):import_scene_clip(prepare_clip_import(folder,1,1,bad))
            self.assertEqual(target.read_bytes(),source.read_bytes())
            self.assertEqual(list(folder.iterdir()),[target])

    def test_storyboard_review(self):
        from quality_check import audit_storyboard
        from copy import deepcopy
        shot={"shot":1,"description":"Mưa rơi","prompt":"Rain in city","motionPrompt":"","characters":["Đinh","đinh"],"environment":""}
        second={**shot,"shot":2,"prompt":"RAIN IN CITY\nApproved visual direction (where appropriate): soft light"}
        plan={"shots":[shot,second],"ratio":"9:16"}
        original=deepcopy(plan)
        result=audit_storyboard(plan,3,"16:9")
        codes=[x[1] for x in result.issues]
        self.assertEqual(codes.count("duplicate"),2)
        self.assertIn("duplicate_character",codes)
        self.assertIn("empty_field",codes)
        self.assertIn("settings",codes)
        self.assertEqual(plan,original)

    def test_quality_report_filters_keep_full_counts(self):
        from quality_check import Report
        report=Report("Dự án thử")
        report.add("warning","timing","Cảnh báo âm thanh")
        report.add("error","media","Tệp không đọc được")
        report.add("info","silent","Không tiếng")
        self.assertEqual(report.counts(),{"error":1,"warning":1,"info":1})
        full=report.text()
        self.assertLess(full.index("Tệp không đọc được"),full.index("Cảnh báo âm thanh"))
        for level,expected,excluded in (("error","Tệp không đọc được","Cảnh báo âm thanh"),
                                        ("warning","Cảnh báo âm thanh","Tệp không đọc được"),
                                        ("info","Không tiếng","Tệp không đọc được")):
            with self.subTest(level=level):
                filtered=report.text(level);self.assertIn(expected,filtered);self.assertNotIn(excluded,filtered)
                self.assertIn("1 lỗi · 1 cảnh báo · 1 thông tin",filtered)
        self.assertEqual(report.text(),full)
        with self.assertRaises(ValueError):report.text("unknown")
        report=Report("Chỉ cảnh báo");report.add("warning","timing","Cảnh báo")
        self.assertIn("Không có mục thuộc loại đã chọn",report.text("error"))

    def test_timeline_respects_actual_render_order_and_overlap(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            a,b,c=(base/name for name in ("shot-1.mp4","shot-2.mp4","shot-10.mp4"))
            durations={a:8,b:5,c:6}
            for p in durations:p.write_bytes(b"fixture")
            calls=[]
            def inspect(path):
                calls.append(path)
                return {"streams":[{"codec_type":"video","duration":str(durations[path]),"width":720,"height":1280}]}
            for manual,reverse,order in ((False,False,(a,b,c)),(False,True,(c,b,a)),
                                         (True,False,(c,a,b)),(True,True,(b,a,c))):
                with self.subTest(manual=manual,reverse=reverse):
                    calls.clear()
                    report=audit_project(EditProject((c,a,b),reverse=reverse,manual_order=manual,transition_ms=300),inspect=inspect)
                    self.assertEqual(tuple(e.clip for e in report.timeline),order)
                    self.assertEqual(calls,list(order))  # No extra media probes.
                    self.assertAlmostEqual(report.timeline[0].start,0)
                    self.assertAlmostEqual(report.timeline[-1].end,18.4)
                    for i,e in enumerate(report.timeline):
                        self.assertAlmostEqual(e.speech_start,e.start+(.3 if i else 0))
                        self.assertAlmostEqual(e.speech_end,e.end-(.3 if i<2 else 0))
                        if i:self.assertAlmostEqual(report.timeline[i-1].end-e.start,.3)
                    self.assertIn("00:18.40",report.text("timeline"))
                    self.assertIn("Timeline ước tính",report.text())
                    self.assertNotIn("Timeline ước tính",report.text("error"))
            for p in durations:self.assertEqual(p.read_bytes(),b"fixture")

    def test_timeline_refuses_partial_or_invalid_estimates(self):
        from quality_check import estimate_timeline,Report
        a,b=Path("shot-1.mp4"),Path("shot-2.mp4")
        for durations,fade in (({a:5},0),({a:5,b:None},0),({a:5,b:float("nan")},0),
                               ({a:5,b:float("inf")},0),({a:5,b:0},0),({a:5,b:.5},300),
                               ({a:5,b:5},123),({a:5,b:1e308},0)):
            with self.subTest(durations=durations,fade=fade):
                self.assertEqual(estimate_timeline((a,b),durations,fade),())
        timeline=estimate_timeline((a,b),{a:5,b:8},0)
        self.assertEqual((timeline[1].start,timeline[1].end,timeline[1].speech_start,timeline[1].speech_end),(5,13,5,13))
        self.assertEqual(estimate_timeline((a,),{a:5},300),())
        self.assertIn("Chưa đủ thời lượng",Report("Kiểm tra",timeline=()).text())
        self.assertNotIn("Timeline",Report("Báo cáo khác").text())

    def test_timeline_shows_srt_coverage_and_main_audio_length(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            a,b,voice=(base/name for name in ("shot-1.mp4","shot-2.mp4","voice.wav"))
            for p in (a,b,voice):p.write_bytes(b"fixture")
            srt=base/"sub.srt"
            times=[("00:00:00,000","00:00:01,000"),("00:00:07,000","00:00:07,700"),
                   ("00:00:07,800","00:00:08,100"),("00:00:08,000","00:00:09,000"),
                   ("00:00:15,700","00:00:16,000")]
            srt.write_text("\n\n".join(f"{i}\n{start} --> {end}\nNội dung thử" for i,(start,end) in enumerate(times,1)),encoding="utf-8")
            before=srt.read_bytes()
            normalized,end,cues=read_subtitles(srt,include_intervals=True)
            self.assertEqual(read_subtitles(srt),(normalized,end))
            self.assertEqual(cues[2],(7.8,8.1))
            self.assertEqual(len(cues),5)
            probes=[]
            def inspect(path):
                probes.append(path)
                if path==voice:return {"streams":[{"codec_type":"audio","duration":"14"}]}
                return {"streams":[{"codec_type":"video","duration":"8","width":720,"height":1280}]}
            report=audit_project(EditProject((a,b),transition_ms=300,audio=voice,subtitles=srt),inspect=inspect)
            self.assertEqual([e.subtitle_count for e in report.timeline],[3,2])
            self.assertEqual(probes,[a,b,voice])
            timeline=report.text("timeline")
            self.assertIn("Âm thanh chính: 14.00s · còn dư khoảng 1.70s",timeline)
            self.assertIn("SRT: 5 mục · 1 mục kết thúc ngoài phim",timeline)
            self.assertNotIn("Nội dung thử",timeline)
            self.assertEqual(srt.read_bytes(),before)
            self.assertIn("srt_end",[code for _,code,_ in report.issues])

    def test_subtitle_boundaries_distinguish_edges_fades_cuts_and_overruns(self):
        from quality_check import estimate_timeline,subtitle_boundary_notes
        a,b=Path("a.mp4"),Path("b.mp4")
        fade=estimate_timeline((a,b),{a:8,b:8},300)
        cues=((0,7.7),(7.7,7.8),(7.9,8),(8,9),(15.6,15.7),(15.7,16))
        notes="\n".join(subtitle_boundary_notes(fade,cues))
        self.assertIn("mờ chồng 7.700–8.000s: 2 mục (2, 3)",notes)
        self.assertIn("Vượt cuối phim (15.700s): 1 mục (6)",notes)
        cut=estimate_timeline((a,b),{a:8,b:8},0)
        notes="\n".join(subtitle_boundary_notes(cut,((1,8),(7.9,8.1),(8,9))))
        self.assertIn("điểm cắt 8.000s: 1 mục (2)",notes)
        self.assertNotIn("Vượt cuối phim",notes)
        self.assertIn("không có mục giao",subtitle_boundary_notes(cut,((1,8),(8,9)))[0])
        self.assertEqual(subtitle_boundary_notes((),cues),())
        crowded="\n".join(subtitle_boundary_notes(fade,((7.8,7.9),)*12))
        self.assertIn("12 mục (1, 2, 3, 4, 5, 6, 7, 8, +4 mục khác)",crowded)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_subtitle_boundary_report_with_real_video_metadata(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clips=(root/"shot-2.mp4",root/"shot-1.mp4")
            for path in clips:
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=72x128:r=30:d=2","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            srt=root/"film.srt"
            srt.write_text("9\n00:00:01,600 --> 00:00:01,800\nNội dung gốc\n\n99\n00:00:03,600 --> 00:00:03,900\nDòng thứ hai\n",encoding="utf-8")
            before={p:p.read_bytes() for p in (*clips,srt)}
            project=EditProject(clips,transition_ms=300,subtitles=srt,manual_order=True)
            report=audit_project(project)
            self.assertEqual(tuple(e.clip for e in report.timeline),clips)
            result=report.text("timeline")
            self.assertIn("Cảnh 1 → 2, mờ chồng 1.700–2.000s: 1 mục (1)",result)
            self.assertIn("Vượt cuối phim (3.700s): 1 mục (2)",result)
            self.assertNotIn("Nội dung gốc",result)
            self.assertEqual({p:p.read_bytes() for p in before},before)
            self.assertEqual(set(root.iterdir()),set(before))

    def test_timeline_records_dialogue_fit_without_generating_audio(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            a,b,short,long=(base/name for name in ("shot-1.mp4","shot-2.mp4","short.wav","long.wav"))
            for p in (a,b,short,long):p.write_bytes(b"fixture")
            def inspect(path):
                if path in (short,long):return {"streams":[{"codec_type":"audio","duration":"6" if path==short else "9.5"}]}
                return {"streams":[{"codec_type":"video","duration":"8","width":720,"height":1280}]}
            report=audit_project(EditProject((a,b),transition_ms=300,dialogue={a:(short,"Chào em"),b:(long,"Chào anh")}),inspect=inspect)
            self.assertIn("còn dư khoảng 1.70s",report.timeline[0].voice_note)
            self.assertIn("vượt khoảng 1.80s",report.timeline[1].voice_note)
            self.assertEqual([code for _,code,_ in report.issues].count("dialogue_timing"),1)
            self.assertIn("Lời thoại: 9.50s",report.text("timeline"))
            self.assertNotIn("Chào anh",report.text("timeline"))
            self.assertIsNone(report.timeline[0].subtitle_count)

    def test_timeline_does_not_invent_uncreated_voice_or_subtitles(self):
        from unittest.mock import patch
        from creative_studio_lite import EditProject,LocalVoice
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();clip=base/"shot-1.mp4";clip.write_bytes(b"fixture")
            voice=LocalVoice(base/"model.onnx")
            inspect=lambda _:{"streams":[{"codec_type":"video","duration":"8","width":720,"height":1280}]}
            with patch("creative_studio_lite.checked_voice",return_value=voice),patch("creative_studio_lite.piper_command",return_value=["piper"]),patch("creative_studio_lite.synthesize_piper") as synth:
                report=audit_project(EditProject((clip,),dialogue={clip:(voice,"Chào em")}),inspect=inspect)
                synth.assert_not_called()
            self.assertIn("Piper: chưa tạo âm thanh",report.text("timeline"))
            self.assertIsNone(report.timeline[0].subtitle_count)
            model=base/"whisper";model.mkdir()
            with patch("creative_studio_lite.checked_asr_model",return_value=model),patch("creative_studio_lite.asr_worker_command",return_value=["python"]),patch("creative_studio_lite.recognize_captions") as recognize:
                report=audit_project(EditProject((clip,),mute=False,asr_model=model),inspect=inspect)
                recognize.assert_not_called()
            self.assertIn("Whisper: chưa nhận dạng",report.text("timeline"))
            srt=base/"bad.srt";srt.write_text("invalid",encoding="utf-8")
            report=audit_project(EditProject((clip,),subtitles=srt),inspect=inspect)
            self.assertIn("srt",[code for _,code,_ in report.issues])
            self.assertIsNone(report.timeline[0].subtitle_count)
            self.assertNotIn("SRT xuất hiện",report.text("timeline"))

    def test_timing_repair_when_current_overlap_is_too_long(self):
        from quality_check import timing_repair_plan,estimate_timeline,Report
        a,b=Path("a.mp4"),Path("b.mp4");clips=(a,b);durations={a:.8,b:2}
        self.assertEqual(estimate_timeline(clips,durations,500),())
        notes,choice=timing_repair_plan(clips,durations,500,{}, {})
        self.assertEqual(choice,300)
        report=Report("Kiểm tra",timeline=(),timeline_notes=notes)
        self.assertIn("Chưa đủ thời lượng hợp lệ",report.text("timeline"))
        self.assertIn("Thử chọn mờ chồng 0.3 giây",report.text("timeline"))
        self.assertEqual(timing_repair_plan(clips,durations,500,{}, {"Phụ đề SRT":2.55})[1],200)
        self.assertEqual(timing_repair_plan(clips,durations,500,{a:.75},{})[1],0)
        notes,choice=timing_repair_plan(clips,durations,500,{}, {"Phụ đề SRT":3})
        self.assertIsNone(choice);self.assertIn("cần thêm khoảng 0.20s"," ".join(notes))
        self.assertIsNone(timing_repair_plan(clips,durations,500,{a:.75},{},incomplete=True)[1])
        self.assertEqual(timing_repair_plan(clips,{a:.8},500,{},{}),((),None))
        self.assertEqual(timing_repair_plan(clips,durations,100,{},{}),((),None))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_short_transition_guard_recheck_and_real_mp4(self):
        from dataclasses import replace
        from creative_studio_lite import (EditProject,audit_command_with_repair_guard,
            approved_transition_update,save_edit_project,render_edit_project)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();a,b=(root/"shot-1.mp4",root/"shot-2.mp4")
            for path,length in ((a,.8),(b,2)):
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color=black:s=72x128:r=30:d={length}","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            srt=root/"film.srt";srt.write_text("1\n00:00:02,350 --> 00:00:02,550\nKiểm thử\n",encoding="utf-8")
            project=EditProject((a,b),transition_ms=500,subtitles=srt)
            before={p:p.read_bytes() for p in (a,b,srt)}
            report,render_guard,repair_guard=audit_command_with_repair_guard(project)
            self.assertIn("short_transition",[code for _,code,_ in report.issues])
            self.assertTrue(report.counts()["error"]);self.assertIsNone(render_guard)
            self.assertIsNotNone(repair_guard);self.assertEqual(report.suggested_transition_ms,200)
            self.assertIn("Thử chọn mờ chồng 0.2 giây",report.text("timeline"))
            self.assertEqual(set(root.iterdir()),set(before))
            new=replace(project,transition_ms=approved_transition_update(project,project,repair_guard,200))
            fresh,guard,repair=audit_command_with_repair_guard(new)
            self.assertEqual(fresh.counts()["error"],0);self.assertIsNotNone(guard);self.assertIsNone(repair)
            saved=save_edit_project(root/"film.cstudio.json",new)
            movie=render_edit_project(saved,root/"film.mp4",progress=lambda _:None,verify=True)
            self.assertAlmostEqual(float(probe(movie,shutil.which("ffprobe"))["format"]["duration"]),2.6,delta=.12)
            self.assertEqual({p:p.read_bytes() for p in before},before)
            self.assertEqual(project.transition_ms,500)
            # Missing or invalid SRT must not produce an actionable repair.
            srt.write_text("invalid",encoding="utf-8")
            bad,guard,repair=audit_command_with_repair_guard(project)
            self.assertIn("srt",[code for _,code,_ in bad.issues]);self.assertIsNone(bad.suggested_transition_ms)
            self.assertIsNone(guard);self.assertIsNone(repair)

    def test_timing_repair_selects_largest_feasible_overlap(self):
        from quality_check import timing_repair_suggestions
        a,b,c=map(Path,("shot-1.mp4","shot-2.mp4","shot-3.mp4"))
        durations={a:8,b:8,c:8}
        def suggest(scene,full=None,fade=500,**kwargs):
            return "\n".join(timing_repair_suggestions((a,b,c),durations,fade,scene,full or {},**kwargs))
        self.assertIn("mờ chồng 0.3 giây",suggest({b:7.3}))
        self.assertIn("mờ chồng 0.2 giây",suggest({b:7.5}))
        self.assertIn("không mờ chồng",suggest({b:7.9}))
        # A good first-scene fit isn't sufficient if the middle scene uses two fades.
        self.assertIn("mờ chồng 0.2 giây",suggest({a:7.6,b:7.5}))
        self.assertIn("không mờ chồng",suggest({},{"Âm thanh chính":23.7,"Phụ đề SRT":23.9}))
        self.assertEqual(suggest({a:6}),"")
        self.assertIn("chưa có thời lượng",suggest({b:7.5},incomplete=True))
        self.assertEqual(durations,{a:8,b:8,c:8})

    def test_timing_repair_explains_when_reducing_overlap_is_insufficient(self):
        from quality_check import timing_repair_suggestions
        a,b=map(Path,("shot-1.mp4","shot-2.mp4"))
        durations={a:8,b:8}
        text="\n".join(timing_repair_suggestions((a,b),durations,300,{b:9.5},{"Phụ đề SRT":17.255}))
        self.assertIn("Ngay cả khi không mờ chồng",text)
        self.assertIn("Lời thoại cảnh 2: cần thêm khoảng 1.50s",text)
        self.assertIn("Phụ đề SRT: cần thêm khoảng 1.26s",text)
        self.assertIn("dùng bản thu ngắn hơn",text)
        self.assertIn("điều chỉnh mốc phụ đề",text)
        self.assertNotIn("Thử chọn",text)
        self.assertEqual(timing_repair_suggestions((a,b),{a:8},300,{a:9},{}),())

    def test_timing_repair_is_included_in_audit_without_changing_project(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            a,b,c,voice=(base/name for name in ("shot-1.mp4","shot-2.mp4","shot-3.mp4","voice.wav"))
            for p in (a,b,c,voice):p.write_bytes(b"fixture")
            project=EditProject((a,b,c),transition_ms=500,dialogue={b:(voice,"Chào em")})
            probes=[]
            def inspect(path):
                probes.append(path)
                if path==voice:return {"streams":[{"codec_type":"audio","duration":"7.5"}]}
                return {"streams":[{"codec_type":"video","duration":"8","width":720,"height":1280}]}
            report=audit_project(project,inspect=inspect)
            self.assertIn("Thử chọn mờ chồng 0.2 giây",report.text("timeline"))
            self.assertIn("Gợi ý xử lý thời lượng",report.text())
            self.assertEqual(report.suggested_transition_ms,200)
            self.assertIn("dialogue_timing",[code for _,code,_ in report.issues])
            self.assertEqual(project.transition_ms,500)
            self.assertEqual(probes,[a,b,c,voice])
            for p in (a,b,c,voice):self.assertEqual(p.read_bytes(),b"fixture")

    def test_transition_recommendation_is_structured_and_refuses_incomplete_sources(self):
        from quality_check import timing_repair_plan
        a,b,c=map(Path,("shot-1.mp4","shot-2.mp4","shot-3.mp4"))
        durations={a:8,b:8,c:8}
        notes,choice=timing_repair_plan((a,b,c),durations,500,{b:7.5},{})
        self.assertEqual(choice,200)
        self.assertIn("0.2 giây"," ".join(notes))
        self.assertEqual(timing_repair_plan((a,b,c),durations,500,{b:7.9},{})[1],0)
        self.assertIsNone(timing_repair_plan((a,b,c),durations,500,{b:7.5},{},incomplete=True)[1])
        self.assertIsNone(timing_repair_plan((a,b,c),durations,500,{b:9.5},{})[1])
        self.assertIsNone(timing_repair_plan((a,b,c),durations,500,{b:6},{})[1])

    def test_approved_transition_update_revalidates_exact_snapshot(self):
        from dataclasses import replace
        from creative_studio_lite import EditProject,command_input_manifest,approved_transition_update,ProjectVerificationError
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();a=base/"shot-1.mp4";b=base/"shot-2.mp4"
            for p in (a,b):p.write_bytes(b"fixture")
            project=EditProject((a,b),transition_ms=500)
            guard=command_input_manifest(project)
            self.assertEqual(approved_transition_update(project,project,guard,200),200)
            self.assertEqual(approved_transition_update(project,project,guard,0),0)
            for invalid in (None,False,500,700,100):
                with self.subTest(invalid=invalid):
                    with self.assertRaises(ProjectVerificationError):approved_transition_update(project,project,guard,invalid)
            with self.assertRaises(ProjectVerificationError):approved_transition_update(project,replace(project,reverse=True),guard,200)
            with self.assertRaises(ProjectVerificationError):approved_transition_update(project,project,None,200)
            a.write_bytes(b"changed")
            with self.assertRaises(ProjectVerificationError):approved_transition_update(project,project,guard,200)
            self.assertEqual(project.transition_ms,500)

    def test_project_review(self):
        from creative_studio_lite import EditProject
        from quality_check import audit_project
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);a=base/"shot-001.mp4";b=base/"shot-002.mp4";voice=base/"voice.wav";srt=base/"long.srt"
            for p in (a,b,voice):p.write_bytes(b"fixture")
            srt.write_text("1\n00:00:00,000 --> 00:00:10,000\nXin chào\n",encoding="utf-8")
            def inspect(path):
                if path==voice.resolve():return {"streams":[{"codec_type":"audio","duration":"12"}]}
                return {"streams":[{"codec_type":"video","duration":"4","width":1280,"height":720}]}
            p=EditProject((a,b),transition_ms=300,audio=voice,subtitles=srt,ambient_volume=25,voice_volume=0)
            report=audit_project(p,inspect=inspect)
            codes=[x[1] for x in report.issues]
            for code in ("aspect","voice_trim","srt_end","silent_clips","muted_voice"):self.assertIn(code,codes)
            self.assertIn("7.70",report.summary)
            self.assertEqual(a.read_bytes(),b"fixture")
            report=audit_project(EditProject((a,b),transition_ms=300,dialogue={a:(voice,"Chào em")}),inspect=inspect)
            self.assertIn("dialogue_timing",[x[1] for x in report.issues])

    def test_rotation_and_cancel(self):
        from quality_check import display_ratio,audit_project
        from creative_studio_lite import EditProject
        import threading
        self.assertAlmostEqual(display_ratio({"width":1280,"height":720,"side_data_list":[{"rotation":-90}]}),9/16)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"shot-001.mp4";path.touch()
            event=threading.Event();event.set()
            with self.assertRaises(RuntimeError):audit_project(EditProject((path,)),inspect=lambda _:self.fail("Unexpected probe"),cancelled=event)
            self.assertIn("clips",[x[1] for x in audit_project(EditProject(())).issues])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_local_probe_real_media(self):
        from quality_check import audit_project
        from creative_studio_lite import EditProject
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"shot-001.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=90x160:r=30:d=1","-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True)
            before=path.read_bytes()
            voice=Path(d)/"voice.wav"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=450:duration=2",str(voice)],check=True)
            r=audit_project(EditProject((path,),mute=True,audio=voice))
            self.assertFalse(any(x[0]=="error" for x in r.issues),r.text())
            self.assertIn("voice_trim",[x[1] for x in r.issues])
            self.assertIn("1.00",r.summary)
            self.assertEqual(path.read_bytes(),before)

class ProductionMemoryTests(unittest.TestCase):
    def test_snapshot_and_safe_application(self):
        from production_memory import snapshot,applicable_settings,export_snapshot
        p=snapshot("9:16",300,True,"private.wav",{},None,37,82,63)
        self.assertEqual(p,{"ratio":"9:16","transitionMs":300,"audioMode":"replacement","hasMusic":False,
            "ambientVolume":37,"voiceVolume":82,"musicVolume":None})
        updates,skipped=applicable_settings(p,1)
        self.assertTrue(skipped)
        self.assertEqual(updates,{"ratio":"9:16","ambientVolume":37,"voiceVolume":82})
        updates,skipped=applicable_settings(p,2)
        self.assertFalse(skipped);self.assertEqual(updates["transitionMs"],300)
        original=snapshot("16:9",0,False,None,{}, "song.mp3",25,100,45)
        self.assertEqual(original["audioMode"],"original")
        self.assertIsNone(original["ambientVolume"]);self.assertEqual(original["musicVolume"],45)
        self.assertNotEqual(export_snapshot(p)["id"],export_snapshot(p)["id"])

    def test_explicit_approval_and_single_vote(self):
        from production_memory import snapshot,export_snapshot,approve_export,list_records,revoke_record
        p=snapshot("9:16",200,True,None,{},None,25,100,25)
        export=export_snapshot(p)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/"Kinh nghiệm"
            self.assertEqual(list_records(folder),({},0))
            self.assertFalse(folder.exists())
            with self.assertRaises(ValueError):approve_export(folder,None,"Chưa xuất")
            rec=approve_export(folder,export,"Phim Tết")
            path=folder/(rec["id"]+".json");before=path.read_bytes()
            with self.assertRaises(FileExistsError):approve_export(folder,export,"Trùng")
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(list_records(folder)[0][rec["id"]],rec)
            bad=folder/("0"*32+".json");bad.write_text("invalid",encoding="utf-8")
            self.assertEqual(list_records(folder)[1],1)
            with self.assertRaises(ValueError):revoke_record(folder,{**rec,"name":"Khác"})
            revoke_record(folder,rec)
            self.assertFalse(path.exists());self.assertTrue(bad.exists())

    def test_recommend_only_majority_and_same_context(self):
        from production_memory import snapshot,export_snapshot,recommendation,audio_context
        p=snapshot("9:16",0,True,"local.wav",{},None,37,82,25)
        q={**p,"voiceVolume":65}
        def approval(s):return {"schemaVersion":1,"name":"Mẫu",**export_snapshot(s)}
        a,b,c=approval(p),approval(p),approval(q)
        ctx=audio_context(True,"audio.wav",{},None)
        self.assertIsNone(recommendation([a,a],ctx))
        self.assertIsNone(recommendation([a,c],ctx))
        self.assertEqual(recommendation([a,b,c],ctx),(p,2,3))
        self.assertIsNone(recommendation([a,b,c,approval(q)],ctx))
        self.assertIsNone(recommendation([a,b],audio_context(False,None,{},None)))
        self.assertIsNone(recommendation([a,b],audio_context(True,"audio.wav",{},"music.wav")))

    def test_reject_invalid_settings_and_private_fields(self):
        from production_memory import snapshot,checked_settings
        p=snapshot("9:16",0,True,None,{},None,0,100,25)
        for bad in ({"source":"private.mp4"},{"transitionMs":True},{"ambientVolume":10},{"hasMusic":1},{"ratio":"unknown"}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):checked_settings({**p,**bad})

class PostflightTests(unittest.TestCase):
    def test_bounded_samples(self):
        from postflight import sample_windows,video_sample,audio_sample,FRAME
        import struct
        for seconds in (.1,1,3,6,8,90,3600):
            windows=sample_windows(seconds)
            self.assertLessEqual(len(windows),3)
            self.assertLessEqual(sum(length for _,length in windows),6.00001)
            self.assertTrue(all(start>=0 and start+length<=seconds+1e-8 for start,length in windows))
        self.assertEqual(sample_windows(float("nan")),[])
        self.assertTrue(video_sample(bytes(FRAME*4))["dark"])
        self.assertTrue(video_sample(bytes([120])*(FRAME*4))["still"])
        self.assertFalse(video_sample(bytes([120])*FRAME+bytes([180])*(FRAME*3))["still"])
        self.assertIsNone(video_sample(b"bad"))
        sample=audio_sample(struct.pack("<4f",0,.5,-1,0))
        self.assertEqual(sample["peak"],1)
        self.assertAlmostEqual(sample["rms"],(1.25/4)**.5)
        self.assertIsNone(audio_sample(struct.pack("<f",float("nan"))))

    def test_expected_vs_actual_and_cancel(self):
        from postflight import audit_export,signature
        from production_memory import snapshot
        import threading
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"film.mp4";path.write_bytes(b"fixture")
            s=snapshot("9:16",0,True,"sound.wav",{},None,25,100,25)
            data={"streams":[{"codec_type":"video","codec_name":"h264","pix_fmt":"yuv420p","width":1280,"height":720,
                "avg_frame_rate":"24/1","duration":"8"}],"format":{"duration":"8"}}
            def decode(p,start,length,kind):return {"frames":5,"dark":False,"still":False}
            report=audit_export(path,settings=s,joined_duration=10,expected_signature=signature(path),inspect=lambda _:data,decode=decode)
            codes=[x[1] for x in report.issues]
            for code in ("resolution","fps","missing_audio","duration_change","sample_scope"):self.assertIn(code,codes)
            changed=audit_export(path,settings=s,expected_signature=(0,0),inspect=lambda _:data,decode=decode)
            self.assertIn("changed",[x[1] for x in changed.issues])
            self.assertNotIn("resolution",[x[1] for x in changed.issues])
            self.assertEqual(path.read_bytes(),b"fixture")
            event=threading.Event();event.set()
            with self.assertRaises(RuntimeError):audit_export(path,cancelled=event,inspect=lambda _:self.fail("Unexpected probe"))

    def test_audio_flags_and_duration_mismatch(self):
        from postflight import audit_export
        from production_memory import snapshot
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"film.mp4";path.touch()
            data={"streams":[{"codec_type":"video","codec_name":"h264","pix_fmt":"yuv420p","width":720,"height":1280,
                "avg_frame_rate":"30/1","duration":"8"},
                {"codec_type":"audio","codec_name":"aac","duration":"6"}],"format":{}}
            s=snapshot("9:16",0,True,"sound.wav",{},None,25,100,25)
            def decode(p,start,length,kind):
                return {"frames":5,"dark":True,"still":True} if kind=="video" else {"peak":1.01,"rms":.0005,"samples":12}
            report=audit_export(path,settings=s,inspect=lambda _:data,decode=decode)
            codes=[x[1] for x in report.issues]
            for code in ("av_duration","dark_sample","near_peak","quiet_sample"):self.assertIn(code,codes)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_postflight_from_export(self):
        from postflight import audit_export,signature
        from production_memory import snapshot
        from creative_studio_lite import assemble
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d);source=folder/"shot-001.mp4";voice=folder/"silent.wav";output=folder/"film.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=90x160:r=30:d=1.5",
                "-c:v","libx264","-pix_fmt","yuv420p",str(source)],check=True,timeout=30)
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","1.5",str(voice)],check=True,timeout=30)
            baseline={}
            assemble([source],output,ratio="9:16",mute=True,audio=voice,review_info=baseline,progress=lambda _:None)
            self.assertAlmostEqual(baseline["joinedDuration"],1.5,delta=.1)
            before=output.read_bytes()
            r=audit_export(output,settings=snapshot("9:16",0,True,voice,{},None,0,100,25),
                joined_duration=baseline["joinedDuration"],expected_signature=signature(output))
            self.assertFalse(any(x[0]=="error" for x in r.issues),r.text())
            codes=[x[1] for x in r.issues]
            self.assertIn("dark_sample",codes,r.text());self.assertIn("quiet_sample",codes,r.text())
            self.assertNotIn("sample_video",codes,r.text());self.assertNotIn("sample_audio",codes,r.text())
            self.assertNotIn("duration_change",codes,r.text())
            self.assertEqual(output.read_bytes(),before)

class QualityLessonTests(unittest.TestCase):
    def test_only_known_issue_codes_can_be_candidates(self):
        from quality_check import Report
        from quality_lessons import report_candidates,append_reminders
        report=Report("Private film.mp4")
        report.add("warning","near_peak","private audio at 13.2s")
        report.add("warning","quiet_sample","other private detail")
        report.add("warning","dark_sample","private scene")
        report.add("info","sample_scope","sample context")
        report.add("error","media","private path")
        report.add("info","quality_reminder","previous learned text")
        selected=report_candidates(report)
        self.assertEqual(selected,("audio_mix","dark_frames"))
        append_reminders(report,selected,False)
        reminders=[x for x in report.issues if x[1]=="quality_reminder"]
        self.assertEqual(len(reminders),2)
        self.assertEqual(reminders[-1][0],"info")
        self.assertNotIn("private",reminders[-1][2])
        self.assertEqual(report_candidates(report),selected)
        report.add("warning","changed_during","changed")
        self.assertEqual(report_candidates(report),())

    def test_local_store_explicit_and_preserves_invalid_file(self):
        from quality_lessons import load_lessons,save_lessons
        import json
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/"Dữ liệu";path=folder/"quality-lessons.json"
            self.assertEqual(load_lessons(path),())
            self.assertFalse(folder.exists())
            self.assertEqual(save_lessons(path,[],[]),())
            self.assertFalse(folder.exists())
            self.assertEqual(save_lessons(path,["dark_frames","audio_mix","audio_mix"],[]),("audio_mix","dark_frames"))
            data=json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(data),{"schemaVersion","lessons"})
            self.assertEqual(data["lessons"],["audio_mix","dark_frames"])
            before=path.read_bytes()
            with self.assertRaises(ValueError):save_lessons(path,["framing"],[])
            self.assertEqual(path.read_bytes(),before)
            with self.assertRaises(ValueError):save_lessons(path,["private.mp4"],data["lessons"])
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(save_lessons(path,["dark_frames"],data["lessons"]),("dark_frames",))
            self.assertEqual(load_lessons(path),("dark_frames",))
            path.write_text("invalid",encoding="utf-8")
            with self.assertRaises(ValueError):save_lessons(path,["framing"],[])
            self.assertEqual(path.read_text(encoding="utf-8"),"invalid")

    def test_filter_and_prompt_consent(self):
        from quality_lessons import applicable_lessons
        from production_assistant import prepare_brief,import_manual_reply
        from production_planner import load_skills
        import json
        values=["dark_frames","audio_mix","audio_timing","audio_presence"]
        self.assertEqual(applicable_lessons(values,False),("audio_presence","dark_frames"))
        chosen=applicable_lessons(values,True)
        skill=next(x for x in load_skills() if x["id"]=="romance")
        args=("Ý tưởng",1,"9:16",skill,"Clip có sẵn (Flow/Muse)")
        base=prepare_brief(*args)
        local=prepare_brief(*args,lessons=chosen)
        self.assertEqual(local.prompt,base.prompt)
        self.assertEqual(sum("Nhắc việc đã lưu" in x for x in local.steps),4)
        shared=prepare_brief(*args,lessons=chosen,include_lessons=True)
        self.assertIn("Nhắc việc chất lượng người dùng đã chọn",shared.prompt)
        self.assertIn("không khẳng định phim mới có lỗi",shared.prompt)
        raw=json.dumps({"shots":[{"description":"Mưa","prompt":"Rain","motionPrompt":"","characters":[],"environment":""}]})
        self.assertEqual(import_manual_reply(raw,shared),import_manual_reply(raw,base))
        with self.assertRaises(ValueError):prepare_brief(*args,lessons=["secret.txt"],include_lessons=True)

if __name__=="__main__":unittest.main()
