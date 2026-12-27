"""User-selected technical reminders. No report text, filenames or media are stored."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

# label, actionable reminder, only relevant when audio is planned
CATALOG={
    "framing":("Tỷ lệ và khung hình","Kiểm tra tỷ lệ, bố cục và viền đen trên bản xem thử; chọn lại clip nếu không phù hợp.",False),
    "compatibility":("Định dạng đầu ra","Kiểm tra độ phân giải, H.264, tốc độ khung hình và khả năng phát MP4 trên thiết bị đăng phim.",False),
    "timing":("Thời lượng và chuyển cảnh","Kiểm tra thời lượng sau mờ chồng, điểm đầu/cuối cảnh và phần cuối phim; không cắt mất nội dung quan trọng.",False),
    "subtitles":("Phụ đề","Rà lại chính tả, vị trí và mốc SRT trên bản xem thử; tránh phụ đề vượt thời lượng.",False),
    "audio_presence":("Có tiếng hay phim im lặng","Đối chiếu nguồn tiếng với chủ ý của phim; nếu muốn im lặng, kiểm tra đã tắt nguồn phù hợp.",False),
    "audio_mix":("Âm lượng và hòa tiếng","Nghe thử giọng đọc, nền gốc và nhạc nền; cân bằng các nguồn, tránh đoạn quá nhỏ hoặc đỉnh tiếng sát mức tối đa.",True),
    "audio_timing":("Thời lượng lời thoại và tiếng","Kiểm tra lời thoại không dài hơn cảnh hoặc phim, mốc hình/tiếng và phần chuyển cảnh; nghe lại để xác minh.",True),
    "audio_setup":("Cấu hình âm thanh/phụ đề","Kiểm tra nguồn tiếng chính, lồng tiếng theo cảnh, nhạc nền và chế độ phụ đề không xung đột.",True),
    "dark_frames":("Cảnh quá tối","Xem lại những đoạn gần đen; giữ cảnh tối có chủ ý, đảm bảo chi tiết cần thấy vẫn rõ.",False),
    "still_frames":("Hình ít chuyển động","Xem lại cảnh gần như đứng yên; giữ ảnh tĩnh có chủ ý, bổ sung chuyển động nếu phù hợp câu chuyện.",False),
    "storyboard":("Danh sách cảnh","Rà soát prompt/mô tả trùng lặp, bối cảnh, chuyển động và sự nhất quán của nhân vật trước khi tạo clip.",False),
}
ISSUES={
    "aspect":"framing","ratio":"framing","resolution":"framing",
    "codec":"compatibility","fps":"compatibility","pixel_format":"compatibility","audio_codec":"compatibility",
    "short_transition":"timing","transition":"timing","duration_change":"timing","duration_unknown":"timing",
    "srt_end":"subtitles","srt":"subtitles",
    "missing_audio":"audio_presence","unexpected_audio":"audio_presence","no_audio":"audio_presence",
    "silent_clips":"audio_presence","silent_movie":"audio_presence",
    "near_peak":"audio_mix","quiet_sample":"audio_mix","muted_voice":"audio_mix",
    "voice_trim":"audio_timing","dialogue_timing":"audio_timing","av_duration":"audio_timing",
    "same_audio":"audio_setup","dialogue_conflict":"audio_setup","asr_conflict":"audio_setup",
    "dark_sample":"dark_frames","still_sample":"still_frames",
    "duplicate":"storyboard","empty_field":"storyboard","duplicate_character":"storyboard","settings":"storyboard",
}
MAX_BYTES=4096


def lesson_path():
    from creative_studio_lite import voice_library_path
    return voice_library_path().parent/"quality-lessons.json"


def checked_lessons(values):
    if not isinstance(values,(list,tuple)) or len(values)>len(CATALOG):
        raise ValueError("Danh sách nhắc chất lượng không hợp lệ.")
    if any(not isinstance(x,str) or x not in CATALOG for x in values):
        raise ValueError("Mã nhắc chất lượng không được hỗ trợ.")
    return tuple(k for k in CATALOG if k in values)


def report_candidates(report):
    """Only fixed recognized issue codes; never copy report messages or identifiers."""
    codes={code for _,code,_ in report.issues}
    if "changed_during" in codes:return ()
    return tuple(k for k in CATALOG if k in {ISSUES[c] for c in codes if c in ISSUES})


def load_lessons(path):
    path=Path(path)
    if path.is_symlink():raise ValueError("Không đọc tệp nhắc chất lượng dạng liên kết.")
    if not path.exists():return ()
    if not path.is_file() or path.stat().st_size>MAX_BYTES:raise ValueError("Tệp nhắc chất lượng không hợp lệ.")
    with path.open("rb") as file:raw=file.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Tệp nhắc chất lượng quá lớn.")
    try:value=json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError,json.JSONDecodeError):raise ValueError("Tệp nhắc chất lượng bị lỗi; giữ nguyên dữ liệu.") from None
    if (not isinstance(value,dict) or set(value)!={"schemaVersion","lessons"}
        or type(value["schemaVersion"]) is not int or value["schemaVersion"]!=1
        or not isinstance(value["lessons"],list)):
        raise ValueError("Phiên bản nhắc chất lượng không hợp lệ.")
    return checked_lessons(value["lessons"])


def save_lessons(path,values,expected):
    """Explicitly replace only the known prior state; malformed files are never overwritten."""
    path=Path(path);values=checked_lessons(values);expected=checked_lessons(expected)
    if load_lessons(path)!=expected:raise ValueError("Bộ nhớ đã thay đổi. Mở lại trước khi lưu.")
    if values==expected:return values
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".quality-",suffix=".tmp",delete=False) as file:
            temp=Path(file.name)
            json.dump({"schemaVersion":1,"lessons":list(values)},file,ensure_ascii=False,indent=2)
            file.write("\n");file.flush();os.fsync(file.fileno())
        if load_lessons(path)!=expected:raise ValueError("Bộ nhớ đã thay đổi. Mở lại trước khi lưu.")
        os.replace(temp,path)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)
    return values


def applicable_lessons(values,has_audio):
    if type(has_audio) is not bool:raise ValueError("Kiểu âm thanh không hợp lệ.")
    return tuple(k for k in checked_lessons(values) if has_audio or not CATALOG[k][2])


def lesson_guidance(values):
    return tuple(CATALOG[k][1] for k in checked_lessons(values))


def lesson_context(values):
    guidance=lesson_guidance(values)
    if not guidance:return ""
    return ("\nNhắc việc chất lượng người dùng đã chọn (chỉ là gợi ý cho phim mới; "
            "không khẳng định phim mới có lỗi, không tự sửa nguồn hoặc đổi cấu trúc JSON): "
            +" ".join(guidance))


def append_reminders(report,values,has_audio):
    for text in lesson_guidance(applicable_lessons(values,has_audio)):
        report.add("info","quality_reminder","Nhắc việc đã lưu: "+text)
    return report
