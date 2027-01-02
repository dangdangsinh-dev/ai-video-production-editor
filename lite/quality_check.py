"""Read-only, deterministic preflight. Timing is estimated before frame normalization."""
from dataclasses import dataclass, field, replace
import json
import math
from pathlib import Path
import subprocess
import threading


@dataclass(frozen=True)
class TimelineEntry:
    clip: Path
    start: float
    end: float
    speech_start: float
    speech_end: float
    voice_note: str = ""
    subtitle_count: int | None = None


def estimate_timeline(clips, durations, transition_ms):
    """Estimate the render order and speech-safe windows from existing probe results.

    Never produce a partial/misleading timeline when a duration is unknown or
    the overlap would consume a scene. Actual rendering uses normalized frames.
    """
    clips=tuple(clips)
    if not clips or transition_ms not in (0,200,300,500) or (transition_ms and len(clips)<2):
        return ()
    fade=transition_ms/1000
    elapsed=0.0
    entries=[]
    for i,clip in enumerate(clips):
        length=durations.get(clip)
        if length is None or not math.isfinite(length) or length<=0:
            return ()
        # The renderer requires room for two fades even on first/last scenes.
        if fade and length<=2*fade+1/30:
            return ()
        end=elapsed+length
        if not math.isfinite(end*100):return ()
        entries.append(TimelineEntry(clip,elapsed,end,
            elapsed+(fade if i else 0),end-(fade if i<len(clips)-1 else 0)))
        elapsed=end-fade
    return tuple(entries)


def timeline_text(entries, notes=()):
    lines=["Timeline ước tính · thứ tự dựng thực tế"]
    if not entries:
        return "\n".join(lines+["Chưa đủ thời lượng hợp lệ để lập Timeline.",*notes])
    def clock(seconds):
        centiseconds=round(seconds*100)
        minutes,rest=divmod(centiseconds,6000)
        return f"{minutes:02d}:{rest//100:02d}.{rest%100:02d}"
    for i,entry in enumerate(entries,1):
        lines.append(f"Cảnh {i} · {entry.clip.name}")
        lines.append(f"  {clock(entry.start)} – {clock(entry.end)}  ({entry.end-entry.start:.2f}s)")
        lines.append(f"  Khoảng không chồng: {clock(entry.speech_start)} – {clock(entry.speech_end)}"
                     f"  ({entry.speech_end-entry.speech_start:.2f}s)")
        if entry.voice_note:lines.append("  "+entry.voice_note)
        if entry.subtitle_count is not None:lines.append(f"  SRT xuất hiện: {entry.subtitle_count} mục")
    lines.append(f"Tổng phim ước tính: {clock(entries[-1].end)}")
    lines.extend(notes)
    lines.append("Mốc tính từ metadata nguồn, có thể lệch khi chuẩn hóa 30 FPS. Khoảng không chồng là cửa sổ đặt lời thoại theo cảnh; chưa đo giọng Piper hoặc đồng bộ khẩu hình.")
    return "\n".join(lines)


def voice_timing_note(length, available, label="Lời thoại"):
    """Read-only estimate. Do not prescribe cutting or time stretching."""
    if length is None:return f"{label}: chưa xác định thời lượng."
    gap=available-length
    if abs(gap)<.005:return f"{label}: {length:.2f}s · vừa khung ước tính."
    if gap>0:return f"{label}: {length:.2f}s · còn dư khoảng {gap:.2f}s."
    return f"{label}: {length:.2f}s · vượt khoảng {-gap:.2f}s; cần xem lại."


def count_subtitles_in_scene(entry, intervals):
    """Count positive intersections; exact touching edges are not overlaps."""
    return sum(start<entry.end-1e-8 and end>entry.start+1e-8 for start,end in intervals)


def subtitle_boundary_notes(entries, intervals):
    """Locate cues that cross cuts or overlap fades using existing estimated times.

    Cue numbers are normalized file positions, never the text or original SRT IDs.
    Touching a boundary without positive overlap does not count.
    """
    if not entries or not intervals:return ()
    epsilon=1e-8
    numbered=tuple(enumerate(intervals,1))
    def describe(ids):
        shown=", ".join(str(i) for i in ids[:8])
        return f"{len(ids)} mục ({shown}"+(f", +{len(ids)-8} mục khác" if len(ids)>8 else "")+")"
    notes=[]
    for i,(left,right) in enumerate(zip(entries,entries[1:]),1):
        start,end=right.start,left.end
        if end>start+epsilon:
            ids=[n for n,(a,b) in numbered if a<end-epsilon and b>start+epsilon]
            label=f"mờ chồng {start:.3f}–{end:.3f}s"
        else:
            ids=[n for n,(a,b) in numbered if a<start-epsilon and b>start+epsilon]
            label=f"điểm cắt {start:.3f}s"
        if ids:notes.append(f"  Cảnh {i} → {i+1}, {label}: {describe(ids)}")
    end=entries[-1].end
    outside=[n for n,(a,b) in numbered if b>end+epsilon]
    if outside:notes.append(f"  Vượt cuối phim ({end:.3f}s): {describe(outside)}")
    if not notes:return ("SRT: không có mục giao điểm cắt/mờ chồng hoặc vượt cuối phim theo Timeline ước tính.",)
    return ("SRT · vị trí cần xem thử (số mục theo thứ tự trong tệp, không phải lỗi tự động):",*notes,
            "Không tự đổi mốc SRT. Hãy xem thử tại các vị trí này; mốc hình còn phụ thuộc chuẩn hóa 30 FPS.")


TIMING_REPAIR_ERRORS=frozenset(("dialogue_timing","srt_end","short_transition"))


def timing_repair_plan(clips, durations, transition_ms, scene_lengths, full_lengths, *, incomplete=False):
    """Offer the largest supported smaller overlap that fits all measured sources.

    Estimates only: never change the project, stretch speech, or retime SRT.
    """
    clips=tuple(clips)
    current=estimate_timeline(clips,durations,transition_ms)
    baseline=estimate_timeline(clips,durations,0)
    if not baseline or transition_ms not in (0,200,300,500) or (transition_ms and len(clips)<2):return (),None
    def deficits(entries):
        result=[]
        for i,entry in enumerate(entries,1):
            if entry.clip in scene_lengths:
                missing=scene_lengths[entry.clip]-(entry.speech_end-entry.speech_start)
                result.append((f"Lời thoại cảnh {i}",missing))
        for label,length in full_lengths.items():
            result.append((label,length-entries[-1].end))
        return result
    if current and not any(missing>1/30 for _,missing in deficits(current)):return (),None
    notes=["Gợi ý xử lý thời lượng (không tự áp dụng):"]
    if not current:notes.append("Mức mờ chồng hiện tại không đủ chỗ cho cảnh ngắn; thử mức thấp hơn từ thời lượng đã đo.")
    recommended=None
    for candidate in (500,300,200,0):
        if candidate>=transition_ms:continue
        proposed=estimate_timeline(clips,durations,candidate)
        if proposed and all(missing<=1e-8 for _,missing in deficits(proposed)):
            choice=f"mờ chồng {candidate/1000:g} giây" if candidate else "không mờ chồng"
            notes.append(f"Thử chọn {choice} (phim khoảng {proposed[-1].end:.2f}s). Các nguồn đã đo vừa khung theo ước tính.")
            recommended=candidate
            break
    else:
        if baseline:
            notes.append("Ngay cả khi không mờ chồng, các nguồn sau vẫn cần chỉnh:")
            for label,missing in deficits(baseline):
                if missing>1e-8:
                    extra=math.ceil((missing-1e-8)*100)/100 if math.isfinite(missing*100) else missing
                    action="điều chỉnh mốc phụ đề" if label=="Phụ đề SRT" else "dùng bản thu ngắn hơn"
                    notes.append(f"  {label}: cần thêm khoảng {extra:.2f}s hình phù hợp hoặc {action}.")
    if incomplete:notes.append("Một số nguồn chưa có thời lượng; chưa thể xác nhận toàn bộ phim vừa khung.")
    notes.append("Nếu đổi chuyển cảnh, mốc hình thay đổi; kiểm tra lại lời thoại, SRT và xem thử trước khi xuất.")
    return tuple(notes),None if incomplete else recommended


def timing_repair_suggestions(clips,durations,transition_ms,scene_lengths,full_lengths,*,incomplete=False):
    return timing_repair_plan(clips,durations,transition_ms,scene_lengths,full_lengths,incomplete=incomplete)[0]



@dataclass(frozen=True)
class RecoveryTechnicalSnapshot:
    """Immutable observed preflight findings, never copied from a journal."""
    findings: tuple
    duration: float | None
    encoder: str

    @classmethod
    def capture(cls,report,clip_count):
        findings=tuple(tuple(issue) for issue in report.issues if issue[0] in ("error","warning"))
        entries=report.timeline
        duration=None
        if entries and len(entries)==clip_count and math.isfinite(entries[-1].end) and entries[-1].end>0:
            duration=entries[-1].end
        if any(level=="error" and code=="ffmpeg" for level,code,_ in report.issues):encoder="Không đạt"
        elif any(level=="info" and code=="ffmpeg" for level,code,_ in report.issues):encoder="Đã chạy thử đạt"
        else:encoder="Chưa ghi nhận chạy thử"
        return cls(findings,duration,encoder)

    def counts(self,code=None):
        return tuple(sum(level==severity and (code is None or current==code)
                         for level,current,_ in self.findings) for severity in ("error","warning"))


@dataclass(frozen=True)
class RecoveryRepairComparison:
    before_ms: int
    after_ms: int
    before: RecoveryTechnicalSnapshot
    after: RecoveryTechnicalSnapshot
    state: str

    def text(self):
        lines=["SO SÁNH TRƯỚC / SAU · Kiểm tra kỹ thuật",
               f"Chuyển cảnh: {self.before_ms/1000:g}s → {self.after_ms/1000:g}s"]
        if self.state=="unverified":
            return "\n".join(lines+["Bản mới đã ghi nhưng dữ liệu thay đổi hoặc chưa xác minh được sau lưu. Không dùng số liệu so sánh cũ; kiểm tra lại."])
        if self.state not in ("saved","blocked"):raise ValueError("Trạng thái so sánh không hợp lệ.")
        lines.append("Đã lưu và đọc lại bản sửa riêng; chưa xuất phim." if self.state=="saved" else
                     "Lần kiểm tra bản sửa còn lỗi; chưa lưu bản sửa.")
        a,b=self.before,self.after
        def count_text(counts):return f"{counts[0]} lỗi, {counts[1]} cảnh báo"
        def seconds(value):return f"{value:.2f}s (ước tính)" if value is not None else "Chưa đủ dữ liệu"
        lines.extend(("",f"Trước: {count_text(a.counts())}",f"Sau: {count_text(b.counts())}",
            f"Thời lượng: {seconds(a.duration)} → {seconds(b.duration)}",
            f"FFmpeg/H.264: {a.encoder} → {b.encoder}"))
        if a.duration is not None and b.duration is not None:
            lines.append(f"Chênh thời lượng ước tính: {b.duration-a.duration:+.2f}s")
        lines.extend(("","ĐỐI CHIẾU THEO MÃ KIỂM TRA"))
        codes=sorted({code for _,code,_ in a.findings+b.findings})
        if not codes:lines.append("Hai báo cáo không ghi nhận lỗi/cảnh báo.")
        for code in codes:
            before,after=a.counts(code),b.counts(code)
            if not any(after):label="Không còn ghi nhận trong lần sau"
            elif not any(before):label="Mới ghi nhận trong lần sau"
            elif before==after:label="Giữ số lượng theo mức độ"
            else:label="Thay đổi số lượng hoặc mức độ"
            lines.append(f"• {code}: {count_text(before)} → {count_text(after)} · {label}.")
            for title,snapshot in (("Trước",a),("Sau",b)):
                for severity,current,message in snapshot.findings:
                    if current==code:lines.append(f"  {title} ({'Lỗi' if severity=='error' else 'Cảnh báo'}): {message}")
        lines.extend(("","So sánh hai lần kiểm tra kỹ thuật trên nguồn đã đối chiếu; số lượng theo mã, không ghép từng lỗi hay kết luận nguyên nhân.",
            "Phép kiểm tra có thể chưa chạy khi bị lỗi chặn. Không còn ghi nhận không chứng minh đã sửa toàn bộ.",
            "Thời lượng tính từ metadata, chưa phải thời lượng MP4 thực. Cần xem/nghe thử, kiểm tra nội dung và khẩu hình.",
            "Không tự xuất phim hoặc thay đổi bản gốc."))
        return "\n".join(lines)


@dataclass
class Report:
    summary: str
    issues: list = field(default_factory=list)
    timeline: tuple | None = None
    timeline_notes: tuple = ()
    suggested_transition_ms: int | None = None
    recovery_phase: str | None = None
    recovery_transition: object | None = field(default=None,repr=False,compare=False)
    recovery_copy_path: Path | None = None
    recovery_comparison: RecoveryRepairComparison | None = None
    recovery_receipt_path: Path | None = None
    recovery_historical: bool = False
    def add(self, level, code, message):
        self.issues.append((level, code, message))
    def counts(self):
        return {level:sum(item[0]==level for item in self.issues) for level in ("error","warning","info")}
    def text(self,level=None):
        names={"error":"Lỗi","warning":"Cảnh báo","info":"Thông tin"}
        if level=="timeline":return timeline_text(self.timeline,self.timeline_notes)
        if level=="repair":return recovery_guidance_text(self)
        if level=="compare":
            if self.recovery_comparison is None:raise ValueError("Chưa có hai lần kiểm tra phục hồi.")
            comparison=self.recovery_comparison.text()
            if self.recovery_historical:
                comparison="KẾT QUẢ LỊCH SỬ · không phải lần kiểm tra kỹ thuật mới.\n"+comparison
                comparison+="\n\n"+ "\n".join(message for _,_,message in self.issues)
            if self.recovery_copy_path is not None:
                comparison+=f"\n\nTệp dự án mới: {self.recovery_copy_path}"
                if self.recovery_comparison.state=="saved":comparison+="\nMở dự án riêng khi cần; kiểm tra lại trước khi dựng."
            if self.recovery_receipt_path is not None:comparison+=f"\n\nHồ sơ bản sửa: {self.recovery_receipt_path}"
            elif any(code=="repair_receipt_not_saved" for _,code,_ in self.issues):
                comparison+="\n\n"+next(message for _,code,message in self.issues if code=="repair_receipt_not_saved")
            return comparison
        if level is not None and level not in names:raise ValueError("Bộ lọc báo cáo không hợp lệ.")
        counts=self.counts()
        lines=[self.summary, f"{counts['error']} lỗi · {counts['warning']} cảnh báo · {counts['info']} thông tin", ""]
        if not self.issues:
            lines.append("Không phát hiện vấn đề trong phạm vi kiểm tra.")
        elif level is not None and not counts[level]:
            lines.append("Không có mục thuộc loại đã chọn.")
        for kind in (names if level is None else (level,)):
            lines.extend(f"[{names[kind]}] {message}" for current,_,message in self.issues if current==kind)
        if level is None and self.recovery_comparison is not None:lines.extend(("",self.text("compare")))
        if level is None and self.timeline is not None:lines.extend(("",timeline_text(self.timeline,self.timeline_notes)))
        if level is None and self.recovery_phase is not None:lines.extend(("",recovery_guidance_text(self)))
        boundary="Đã lưu bản dự án mới; không ghi đè bản gốc." if self.recovery_copy_path is not None else "Không thay đổi dữ liệu."
        return "\n".join(lines)+"\n\n"+boundary+" Kiểm tra kỹ thuật không thay thế việc xem thử phim."



@dataclass(frozen=True)
class MovieCheckEvidence:
    """Snapshot of an actual completed check, not an inference from an exception."""
    phase: str
    summary: str
    issues: tuple
    path: Path | None = None
    suggested_transition_ms: int | None = None

    @classmethod
    def capture(cls,phase,report):
        return cls(phase,report.summary,tuple(tuple(issue) for issue in report.issues),
                   suggested_transition_ms=report.suggested_transition_ms)


_RECOVERY_STAGE = {
    "save-project": ("Lưu dự án", "Kiểm tra thư mục đích còn chỗ trống và có quyền ghi. Dùng tên dự án mới; không ghi đè."),
    "before": ("Kiểm tra trước khi dựng", "Mở dự án đã lưu, kiểm tra nguồn và chạy Kiểm tra trước khi dựng. Sửa các lỗi được báo trước khi xuất."),
    "render": ("Dựng hoặc mã hóa MP4", "Kiểm tra thông báo lỗi, dung lượng ổ đĩa, bộ mã hóa FFmpeg và tệp nguồn. Xuất thử bằng tên MP4 mới."),
    "after": ("Kiểm tra sau khi xuất", "MP4 đã được ghi nhưng chưa nghiệm thu. Kiểm tra MP4, xem và nghe thử; chỉ xuất lại khi cần."),
}

_RECOVERY_ADVICE = {
    "clips": "Kiểm tra danh sách và đường dẫn clip. Nếu clip đã di chuyển, dùng phục hồi nguồn khi mở dự án.",
    "ffprobe": "Kiểm tra FFmpeg/FFprobe cục bộ rồi chạy lại kiểm tra kỹ thuật.",
    "media": "Kiểm tra đúng tệp/luồng hình hoặc tiếng được nêu trong lỗi. Dùng nguồn hợp lệ thay thế nếu cần.",
    "transition": "Chọn một mức chuyển cảnh hợp lệ; nếu chỉ có một clip thì chọn Không.",
    "short_transition": "Giảm hoặc bỏ mờ chồng, hoặc dùng clip dài hơn.",
    "ratio": "Chọn lại tỷ lệ xuất hợp lệ.",
    "same_audio": "Chọn hai tệp khác nhau cho âm thanh chính và nhạc nền.",
    "srt": "Kiểm tra định dạng và đường dẫn của SRT; sửa bản sao phụ đề.",
    "srt_end": "Rút ngắn mốc kết thúc SRT cho khớp phim, hoặc tăng thời lượng phim/giảm chuyển cảnh nếu phù hợp.",
    "dialogue_timing": "Rút ngắn lời thoại hoặc điều chỉnh độ dài cảnh/chuyển cảnh; kiểm tra lại mốc thời gian.",
    "dialogue_conflict": "Chọn một cách lồng tiếng: lời thoại từng cảnh hoặc âm thanh/SRT chung; kiểm tra nền gốc riêng.",
    "dialogue": "Kiểm tra lại nguồn lời thoại và ánh xạ đúng cảnh.",
    "piper": "Kiểm tra Piper và giọng đã cài; có thể nhập tệp giọng đọc có sẵn.",
    "asr": "Kiểm tra mô hình Whisper cục bộ và công cụ nhận dạng.",
    "asr_conflict": "Chọn phụ đề tự động hoặc SRT/lồng tiếng theo cảnh tương thích; tránh dùng đồng thời các chế độ xung đột.",
    "resolution": "Kiểm tra tỷ lệ và kích thước xuất; xuất bản MP4 mới nếu không khớp.",
    "missing_audio": "Kiểm tra nguồn tiếng và chế độ phối âm; nghe thử trước khi xuất lại.",
}


# Specific actions for a fresh independent review, not historical failure
# evidence. Conclusions and remedies are intentionally separate.
_SOURCE_REPAIR = {
    **_RECOVERY_ADVICE,
    "recovery_missing_media": "Chọn Mở dự án, chỉ rõ thư mục nguồn đã di chuyển, đối chiếu từng tệp thay thế; lưu bản dự án mới.",
    "recovery_project": "Chọn bản dự án hợp lệ hoặc bản sao lưu; không chỉnh trực tiếp JSON gốc hay bỏ qua xác minh nhật ký.",
    "recovery_source": "Kiểm tra quyền đọc, đường dẫn và mô hình được báo; nếu cần thay nguồn, thực hiện trong bản dự án mới.",
    "ffmpeg": "Kiểm tra FFmpeg hỗ trợ H.264 trên máy, chạy lại kiểm tra nguồn sau khi xử lý. Không tự cài đặt hay đổi bộ mã hóa.",
    "aspect": "Xem thử bố cục cảnh theo tỷ lệ đích; viền đen có thể có chủ ý. Không tự cắt khung.",
    "duration": "Xác minh thời lượng tệp bằng trình phát hoặc bản nguồn khác; chưa đủ mốc để kết luận thời lượng phim.",
    "voice_trim": "Nghe và đối chiếu phần cuối lời thoại; điều chỉnh thời lượng hình hoặc dùng bản thu phù hợp trên bản sao.",
    "muted_voice": "Kiểm tra mức âm lượng giọng đọc và nghe thử; chỉ tăng nếu không phải tắt tiếng có chủ ý.",
    "silent_clips": "Xem lại các cảnh không có tiếng gốc nếu cần nền âm thanh; không tự chèn âm.",
    "silent_movie": "Xác nhận phim không tiếng là chủ ý, nếu không thì chọn nguồn tiếng và mức âm lượng.",
    "piper_timing": "Chưa đo giọng Piper; sau khi tạo lời thoại theo xác nhận riêng, kiểm tra lại thời lượng trước khi dựng.",
}
_OUTPUT_REPAIR = {
    "media": "Thử mở MP4 trong trình phát và kiểm tra quyền đọc, FFmpeg/FFprobe. Nếu cần xuất lại, kiểm tra nguồn và dùng tên MP4 mới.",
    "resolution": _RECOVERY_ADVICE["resolution"],
    "missing_audio": _RECOVERY_ADVICE["missing_audio"],
    "codec": "Thử phát trên thiết bị đích; nếu không tương thích, xuất H.264 thành tệp mới.",
    "fps": "Xem thử chuyển động và đối chiếu FPS mong muốn; nếu cần dựng lại, dùng bản MP4 mới.",
    "unexpected_audio": "Nghe và xác nhận luồng tiếng có chủ ý trước khi chỉnh phối âm.",
    "duration_change": "Đối chiếu đoạn kết, SRT và thời lượng với bản dựng; không tự kéo giãn.",
    "av_duration": "Xem và nghe các đoạn đầu, giữa, cuối; chênh thời lượng không chứng minh lệch khẩu hình.",
    "duration_unknown": "Kiểm tra khả năng phát và thời lượng MP4; chưa có mẫu đủ để đánh giá.",
    "sample_video": "Xem thử các khoảng thời gian được báo; nếu lỗi đọc lặp lại, kiểm tra đầu ra và nguồn tương ứng trước khi xuất mới.",
    "sample_audio": "Nghe các khoảng thời gian được báo; nếu lỗi đọc lặp lại, kiểm tra đường tiếng và nguồn trước khi xuất mới.",
    "dark_sample": "Xem các đoạn gần đen; phân biệt chuyển cảnh có chủ ý với cảnh lỗi trước khi thay clip.",
    "near_peak": "Nghe thử đoạn to và kiểm tra mức phối âm; đỉnh mẫu cao chưa chứng minh méo tiếng.",
    "quiet_sample": "Nghe các đoạn gần im lặng và xác nhận có chủ ý; không tự tăng âm lượng.",
    "still_sample": "Xem các đoạn gần tĩnh; cảnh tĩnh có thể đúng ý đồ. Không tự tạo lại.",
    "no_audio": "Xác nhận MP4 không tiếng là chủ ý; lần kiểm tra độc lập không biết cấu hình xuất cũ.",
    "run_candidate": "Đối chiếu MP4 với tệp người dùng định sử dụng; chưa xác nhận thuộc lần dựng này.",
}
_OPTIONAL_REPAIR_INFO = frozenset(("silent_clips","silent_movie","piper_timing","quiet_sample","still_sample","no_audio"))


def recovery_transition_recommendation(report):
    """Only measured timing findings with no unrelated blockers qualify."""
    if report.recovery_phase!="source" or any(code in ("changed","changed_during") for _,code,_ in report.issues):
        return None
    errors={code for level,code,_ in report.issues if level=="error"}
    timing=any(level in ("error","warning") and code in TIMING_REPAIR_ERRORS|{"voice_trim"} for level,code,_ in report.issues)
    ms=report.suggested_transition_ms
    return ms if timing and not errors-TIMING_REPAIR_ERRORS and type(ms) is int and ms in (0,200,300,500) else None


def recovery_guidance_text(report):
    """Prioritized read-only action list based only on the current report.

    No inference from free-form error messages, no execution, and no new
    technical findings. Preserve evidence counts including repeated scenes.
    """
    if report.recovery_phase not in ("source","output"):
        raise ValueError("Chưa có báo cáo phục hồi độc lập.")
    source=report.recovery_phase=="source"
    lines=["HƯỚNG XỬ LÝ · "+("Nguồn dự án" if source else "MP4 hiện tại"),
           "Dựa trên kết quả kiểm tra mới tại thời điểm đọc tệp; không phải kết quả nghiệm thu."]
    if report.recovery_copy_path is not None:lines.append(f"Bản dự án mới đã lưu: {report.recovery_copy_path}")
    elif any(code=="repair_not_saved" for _,code,_ in report.issues):lines.append("Chưa lưu bản sửa vì lần kiểm tra mới còn lỗi.")
    if any(code in ("changed","changed_during","repair_copy_unverified") for _,code,_ in report.issues):
        return "\n".join(lines+["Dữ liệu đã đổi hoặc chưa xác minh được. Không dùng gợi ý cũ; kiểm tra lại trước khi xử lý."])
    rules=_SOURCE_REPAIR if source else _OUTPUT_REPAIR
    groups={}
    for level,code,message in report.issues:
        if level not in ("error","warning") and not (level=="info" and code in _OPTIONAL_REPAIR_INFO and code in rules):
            continue
        action=rules.get(code)
        if action is None:
            action="Chưa có hướng xử lý cụ thể cho mã này. Xem thông báo gốc và kiểm tra thủ công; không suy đoán nguyên nhân."
        key=(level,action,code if code not in rules else None)
        groups.setdefault(key,[]).append(message)
    titles={"error":"Ưu tiên 1 · Lỗi cần xử lý trước khi sử dụng kết quả",
            "warning":"Ưu tiên 2 · Cảnh báo cần đối chiếu",
            "info":"Ưu tiên 3 · Xác nhận theo ý đồ"}
    for level,title in titles.items():
        subset=[(key,messages) for key,messages in groups.items() if key[0]==level]
        if not subset:continue
        lines.extend(("",title))
        for (_,action,unknown),messages in subset:
            label=f" ({unknown})" if unknown else ""
            lines.append(f"• {len(messages)} mục{label}: {action}")
            lines.extend("  - "+message for message in messages[:3])
            if len(messages)>3:lines.append(f"  - Còn {len(messages)-3} mục; xem báo cáo đầy đủ.")
    if not groups:lines.extend(("","Không có lỗi/cảnh báo cần hướng xử lý trong phạm vi kiểm tra này."))
    ms=recovery_transition_recommendation(report)
    if ms is not None:
        choice=f"mờ chồng {ms/1000:g}s" if ms else "bỏ mờ chồng"
        lines.extend(("",f"Gợi ý thời lượng đã tính: thử {choice} trong bản dự án mới. Chỉ là ước tính; kiểm tra lại lời thoại/SRT."))
        if report.recovery_transition is not None:lines.append("Có thể chọn Tạo bản sửa để kiểm tra lại rồi lưu bản dự án riêng. Bản gốc vẫn giữ nguyên.")
    lines.extend(("", "THỰC HIỆN AN TOÀN",
        "Nếu cần sửa: mở dự án bằng chức năng có xác minh, lưu bản mới, chỉnh theo từng mục rồi chạy lại Kiểm tra trước khi dựng." if source else
        "Nếu cần sửa: kiểm tra nguồn dự án độc lập trước, lưu bản dự án mới và kiểm tra lại trước khi xuất MP4 tên mới.",
        "Giữ nguyên dự án, nguồn, MP4 và nhật ký gốc. Hướng dẫn không tự áp dụng, không ghi biên nhận, không gửi AI.",
        "Xem và nghe toàn bộ phim; kiểm tra kỹ thuật không xác nhận nội dung, nhân vật hoặc khớp khẩu hình."))
    return "\n".join(lines)


def movie_recovery_text(failure):
    """Explain only the known stage and real quality findings; never perform a repair."""
    title,default=_RECOVERY_STAGE.get(failure.stage,("Chưa xác định","Đối chiếu thông báo lỗi và các tệp còn lưu trước khi tiếp tục."))
    lines=["Giai đoạn: "+title]
    if failure.cancelled:
        lines.append("Có yêu cầu dừng. Không tự gửi lại tác vụ AI hay chạy lại quá trình dựng.")
    lines.extend(["","TỆP ĐÃ GHI NHẬN KHI DỪNG",
                  "Thư mục clip: "+str(failure.source_folder),
                  "Dự án: "+(str(failure.project) if failure.project is not None else "Chưa lưu được"),
                  "MP4: "+(str(failure.movie)+" (chưa nghiệm thu)" if failure.movie is not None else "Chưa xác nhận đã ghi"),
                  "Các đường dẫn trên cần được kiểm tra lại khi mở."])
    if getattr(failure,"recovery_path",None) is not None:
        lines.extend(["Nhật ký phục hồi: "+str(failure.recovery_path),
                      "Bằng chứng lịch sử tại lúc dừng; không xác nhận tệp/MP4 hiện còn nguyên. Giữ nhật ký riêng trên máy."])
    elif getattr(failure,"recovery_notice",""):
        lines.append("Chưa lưu được nhật ký phục hồi: "+failure.recovery_notice)
    lines.extend(["","VIỆC NÊN LÀM",default])
    phase={"before":"before","after":"after"}.get(failure.stage)
    check=next((x for x in reversed(failure.checks) if x.phase==phase),None)
    advised=[]
    if check is not None:
        for level,code,_ in check.issues:
            if level=="error" and code in _RECOVERY_ADVICE and _RECOVERY_ADVICE[code] not in advised:
                advised.append(_RECOVERY_ADVICE[code])
        lines.extend("• "+item for item in advised)
        if check.suggested_transition_ms is not None and check.phase=="before":
            lines.append(f"• Kiểm tra trước dựng đề xuất chuyển cảnh {check.suggested_transition_ms/1000:g}s; chỉ áp dụng sau khi xác nhận và kiểm tra lại.")
    if not advised and (check is None or any(level=="error" for level,_,_ in check.issues)):
        lines.append("Chưa có gợi ý sửa cụ thể từ mã lỗi kỹ thuật; xem thông báo và báo cáo bên dưới, không suy đoán nguyên nhân.")
    if failure.project is None:
        lines.append("Nếu không có dự án đã lưu, chọn lại bộ clip từ thư mục nguồn; kiểm tra lại các thiết lập âm thanh/phụ đề.")
    elif not getattr(failure,"project_digest",None):
        lines.append("Chưa ghi nhận SHA-256 dự án. Mở riêng bằng Mở dự án nếu cần; không xác nhận đây là bản của lần dựng này.")
    else:
        lines.append("Có thể kiểm tra nguồn độc lập hoặc mở dự án trong trình dựng chính; không tự tạo lại clip hay xuất MP4.")
    lines.extend(["","THÔNG BÁO GỐC",failure.cause])
    for evidence in failure.checks:
        name="Trước dựng" if evidence.phase=="before" else "Sau xuất"
        errors=sum(level=="error" for level,_,_ in evidence.issues)
        warnings=sum(level=="warning" for level,_,_ in evidence.issues)
        lines.extend(["",f"{name}: {errors} lỗi · {warnings} cảnh báo",evidence.summary,
                      "Báo cáo: "+(str(evidence.path) if evidence.path else "Chưa xác nhận đã lưu tệp báo cáo")])
        lines.extend(f"[{'Lỗi' if level=='error' else 'Cảnh báo'}] {message}"
                     for level,_,message in evidence.issues if level in ("error","warning"))
    lines.extend(["","Không thay đổi clip, âm thanh hoặc cài đặt. Gợi ý này không thay thế việc xem thử phim."])
    return "\n".join(lines)

def audit_storyboard(plan, selected_count, selected_ratio):
    from character_memory import continuity_base
    shots=plan["shots"]
    report=Report(f"Danh sách {len(shots)} cảnh · {plan['ratio']}")
    if selected_count!=len(shots) or selected_ratio!=plan["ratio"]:
        report.add("warning","settings","Số cảnh/tỷ lệ đang chọn khác danh sách đã tạo hoặc mở.")
    def norm(s):return " ".join(s.casefold().split())
    seen={"description":{},"prompt":{}}
    for shot in shots:
        n=shot["shot"]
        for key,label in (("description","Mô tả"),("prompt","Prompt")):
            value=shot[key]
            if key=="prompt":
                try:value=continuity_base(value)
                except ValueError as error:report.add("warning","continuity_format",f"Cảnh {n}: {error}")
                value=value.split("\nApproved visual direction (where appropriate): ",1)[0]
            keyvalue=norm(value)
            if keyvalue and keyvalue in seen[key]:
                report.add("warning","duplicate",f"Cảnh {n}: {label} trùng nguyên văn cảnh {seen[key][keyvalue]} (sau chuẩn hóa khoảng trắng/chữ hoa). Có thể là chủ ý.")
            elif keyvalue:seen[key][keyvalue]=n
        for key,label in (("motionPrompt","chuyển động"),("environment","bối cảnh")):
            if not shot[key].strip():report.add("warning","empty_field",f"Cảnh {n}: chưa có mô tả {label}.")
        chars=[norm(c) for c in shot["characters"]]
        if len(set(chars))<len(chars):report.add("warning","duplicate_character",f"Cảnh {n}: tên nhân vật lặp trong danh sách.")
    return report


def audit_planning(workspace,*,model_selected=False,local_confirmed=False,source_path=None,cancelled=None):
    """Check a planning snapshot and optionally a local source, without AI or rendering.

    Source checks only verify numbered file presence or supported workflow structure.
    They do not prove that media decodes, models are installed, or a server is ready.
    """
    from planning_workspace import SOURCES,validate_workspace,plan_settings_mismatch
    from production_planner import load_skills,suggest_skill,find_scene_clips
    from production_memory import experience_context
    cancelled=cancelled or threading.Event()
    def stop():
        if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    stop()
    skills=load_skills()
    try:state=validate_workspace(workspace,skills)
    except (ValueError,TypeError) as error:
        report=Report("Kiểm tra kế hoạch phim")
        report.add("error","planning_invalid",str(error));return report
    plan=state["plan"];count=state["count"];ratio=state["ratio"]
    source=state["source"];has_idea=bool(state["idea"].strip())
    target_skill=state["skillId"] or (suggest_skill(state["idea"],skills) if has_idea else plan["skillId"] if plan else "general")
    title=next(s["title"] for s in skills if s["id"]==target_skill)
    actual_count=len(plan["shots"]) if plan else count
    actual_ratio=plan["ratio"] if plan else ratio
    report=Report(f"Kế hoạch {count} cảnh · {ratio} · {title}\nNguồn: {source}")
    add=report.add
    if has_idea:add("info","idea_ready","Đã có ý tưởng/kịch bản.")
    elif plan:add("info","idea_optional","Đã có danh sách cảnh; ý tưởng gốc chưa được lưu, không bắt buộc.")
    else:add("info","idea_missing","Chưa nhập ý tưởng. Cần nếu muốn lập cảnh mới, không bắt buộc khi ghép clip có sẵn.")
    if plan:
        add("info","plan_ready",f"Danh sách cảnh đã lưu: {actual_count} cảnh · {actual_ratio}. Chưa xác nhận nội dung khớp ý tưởng hiện tại.")
        if plan_settings_mismatch(plan,count,ratio,state["skillId"]):
            add("warning","planning_mismatch","Thiết lập hiện tại khác danh sách cảnh. Nếu dùng danh sách cũ, số cảnh và tỷ lệ của danh sách sẽ được dùng khi tạo/nhập clip.")
        elif state["skillId"] is None and has_idea and plan["skillId"]!=target_skill:
            add("warning","auto_skill_changed","Skill tự gợi ý theo ý tưởng hiện tại khác Skill của danh sách đã lưu; rà soát trước khi dùng.")
        report.issues.extend(i for i in audit_storyboard(plan,count,ratio).issues if i[1]!="settings")
    elif source==SOURCES[1]:
        add("error","plan_required","ComfyUI cần danh sách cảnh. Dùng AI tạo cảnh hoặc nhập JSON đã kiểm tra.")
    else:add("info","plan_optional","Có thể dựng trực tiếp clip đánh số theo số cảnh đã chọn, không cần AI lập cảnh.")
    if not plan:
        if model_selected and local_confirmed and has_idea:
            add("info","ai_selected","Đã chọn mô hình và xác nhận cục bộ; chưa kiểm tra kết nối hoặc khả năng chạy.")
        else:add("info","ai_optional","AI cục bộ chưa đủ bước chọn/xác nhận hoặc chưa có ý tưởng; có thể dùng Trợ lý sản xuất, nhập JSON hoặc ghép clip có sẵn.")
    if state.get("sceneProgress") and state["sceneProgress"]["redo"]:
        add("warning","scene_redo","Cảnh đánh dấu làm lại: "+", ".join(map(str,state["sceneProgress"]["redo"]))+". Xem Tiến độ từng cảnh.")
    if state.get("sceneProgress") and state["sceneProgress"].get("approved"):
        add("info","scene_approval_records",f"Hồ sơ lưu {len(state['sceneProgress']['approved'])} dấu duyệt; mở Tiến độ từng cảnh và quét thư mục để xác minh nội dung tệp.")
    if state["memory"]["characters"] or state["memory"]["notes"]:
        add("info","memory_ready",f"Đã lưu bộ nhớ nhân vật ({len(state['memory']['characters'])} nhân vật).")
        if plan:
            from character_memory import character_key,CONTINUITY_BEGIN
            from production_planner import apply_continuity
            try:
                revised=apply_continuity(plan,state["memory"])
                changes=[str(a["shot"]) for a,b in zip(plan["shots"],revised["shots"]) if a!=b]
                if changes:
                    add("warning","continuity_stale","Ràng buộc bộ nhớ chưa khớp prompt cảnh "+", ".join(changes)+
                        ". Mở Bộ nhớ nhân vật → Gắn vào cảnh hiện có nếu muốn cập nhật.")
                elif any(CONTINUITY_BEGIN in shot["prompt"] for shot in plan["shots"]):
                    add("info","continuity_current","Khối ràng buộc văn bản phù hợp bộ nhớ; không xác nhận hình ảnh hoặc khuôn mặt thực tế.")
            except ValueError as error:add("warning","continuity_invalid",str(error))
            names={character_key(p["name"]) for p in state["memory"]["characters"]}
            if names:
                cast={character_key(c) for shot in plan["shots"] for c in shot["characters"]}
                if not cast & names:
                    add("warning","continuity_no_match","Không có tên nhân vật nào khớp hồ sơ; kiểm tra trường Nhân vật trong Sửa cảnh.")
                unmatched=sorted({c for shot in plan["shots"] for c in shot["characters"] if character_key(c) not in names},key=str.casefold)
                if unmatched:add("info","continuity_unmatched","Tên chưa có hồ sơ khớp chính xác (có thể là nhân vật phụ): "+", ".join(unmatched)[:300])

    else:
        add("info","memory_optional","Bộ nhớ nhân vật chưa chọn; chỉ cần khi muốn giữ nhất quán nhân vật/bối cảnh.")
        from character_memory import CONTINUITY_BEGIN
        if plan and any(CONTINUITY_BEGIN in shot["prompt"] for shot in plan["shots"]):
            add("info","continuity_embedded","Prompt đã chứa ràng buộc cũ. Không tự xóa khi mở JSON; kiểm tra trước khi chia sẻ.")
    if state["reference"] is not None:
        add("info","reference_ready","Đã có hồ sơ thống kê video mẫu; không cần video gốc để dùng hồ sơ.")
    if state["style"] is not None:
        add("info","style_ready","Đã duyệt phong cách; không tự sửa danh sách cảnh đã lưu.")
        if state["styleSkill"] not in (None,target_skill,"general"):
            add("warning","style_skill","Phong cách có nguồn Skill khác; xem lại trước khi tạo cảnh mới.")
    from style_profiles import STYLE_PREFIX,revise_style_in_plan
    if plan and (state["style"] is not None or any(STYLE_PREFIX.rstrip() in shot["prompt"] for shot in plan["shots"])):
        try:
            revised=revise_style_in_plan(plan,state["style"])
            changed=[str(a["shot"]) for a,b in zip(plan["shots"],revised["shots"]) if a!=b]
            if changed:
                add("warning","style_stale","Prompt phong cách chưa khớp lựa chọn ở cảnh "+", ".join(changed)+
                    ". Dùng Kiểm tra phim → Cập nhật phong cách vào cảnh nếu muốn thay đổi.")
            elif state["style"] is not None:
                add("info","style_current","Dòng phong cách trong prompt đã khớp hồ sơ; không xác nhận clip thực tế.")
        except ValueError as error:
            add("warning","style_invalid",str(error))
    if state["experience"] is not None:
        try:experience_context(state["experience"],count,ratio)
        except ValueError as error:add("warning","experience_mismatch",str(error))
        else:add("info","experience_ready","Đã duyệt kinh nghiệm hậu kỳ phù hợp số cảnh/tỷ lệ; chưa áp dụng vào clip.")
    stop()
    if source_path is None:
        add("info","source_unchecked","Chưa chọn nguồn để kiểm tra. Dùng Kiểm tra phim → Kiểm tra nguồn video…")
    else:
        try:
            if source==SOURCES[0]:
                clips=find_scene_clips(source_path,actual_count)
                add("info","source_files_ok",f"Đủ {len(clips)} tệp đánh số cho {actual_count} cảnh · {actual_ratio}; chưa xác minh nội dung, thời lượng hoặc luồng video.")
            else:
                from comfy_bridge import load_workflow
                graph,_,_=load_workflow(source_path)
                add("info","source_workflow_ok",f"Workflow JSON có {len(graph)} node đúng cấu trúc được hỗ trợ; chưa kiểm tra máy chủ, mô hình hay khả năng chạy.")
        except (ValueError,OSError,RecursionError) as error:
            add("error","source_invalid","Nguồn video: "+str(error))
    stop()
    add("info","next_check","Sau khi có clip, dùng Kiểm tra trước khi dựng ở màn hình chính để kiểm tra thời lượng, phụ đề và âm thanh. Chưa kết luận phim sẵn sàng xuất.")
    return report


PROGRESS_ACTIONS={
    "idea":"Nhập ý tưởng", "assistant":"Mở Trợ lý sản xuất", "local-plan":"AI lập danh sách cảnh", "plan-review":"Kiểm tra kế hoạch",
    "scan":"Chọn thư mục clip", "scene-review":"Mở tiến độ từng cảnh", "comfy":"Chuẩn bị tạo clip ComfyUI",
    "source":"Xem lựa chọn nguồn video", "movie":"Chuẩn bị dựng phim",
    "comfy-pending":"Tạo cảnh thiếu/làm lại", "movie-existing":"Dựng clip đã có",
    "batch-recover":"Nhập cảnh đã tải", "job-recover":"Khôi phục tác vụ ComfyUI",
    "approval-review":"Duyệt cảnh còn lại", "draft-resume":"Tiếp tục hậu kỳ đã lưu", "draft-export":"Xuất nháp hậu kỳ đã lưu", "draft-export-unavailable":"Chưa có nháp khớp",
}
PROGRESS_STATUS={
    "available":"Đã có dữ liệu", "optional":"Tùy chọn", "attention":"Cần xử lý",
    "unknown":"Chưa kiểm tra", "pending":"Chưa có", "checked":"Đủ tệp theo tên",
}


def production_progress(workspace,*,folder=None,receipt=None,model_selected=False,local_confirmed=False,cancelled=None,draft_hint=None):
    """Read-only snapshot. Verify saved approval bytes, never approve content or run engines."""
    from planning_workspace import SOURCES,validate_workspace,plan_settings_mismatch,matching_draft_hint
    from production_planner import load_skills,suggest_skill,scan_scene_clips,scene_file_status
    from scene_progress import sync_progress,approval_map,discover_scene_recovery,inspect_scene_batch,scene_batch_summary,empty_scene_recovery,verify_approvals
    from production_memory import experience_context,verify_movie_receipt
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra tiến độ.")
    if type(model_selected) is not bool or type(local_confirmed) is not bool:
        raise ValueError("Trạng thái bộ não AI không hợp lệ.")
    stop()
    skills=load_skills();state=validate_workspace(workspace,skills)
    plan=state["plan"];source=state["source"];has_idea=bool(state["idea"].strip())
    target=state["skillId"] or (suggest_skill(state["idea"],skills) if has_idea else plan["skillId"] if plan else "general")
    title=next(s["title"] for s in skills if s["id"]==target)
    count=len(plan["shots"]) if plan is not None else state["count"]
    ratio=plan["ratio"] if plan is not None else state["ratio"]
    mismatch=plan_settings_mismatch(plan,state["count"],state["ratio"],target)
    rows=[]
    def add(stage,status,detail):rows.append({"stage":stage,"status":status,"detail":detail})
    add("Ý tưởng và Skill","available" if has_idea else "optional" if plan is not None or source==SOURCES[0] else "pending",
        title+(" · đã có kịch bản/ý tưởng." if has_idea else " · chưa nhập ý tưởng. Có thể bỏ qua khi dùng danh sách/clip có sẵn."))
    if plan is None:
        add("Danh sách cảnh","optional" if source==SOURCES[0] else "pending","Đã có thể ghép clip đánh số không cần AI lập cảnh." if source==SOURCES[0] else "ComfyUI cần danh sách cảnh hợp lệ.")
    else:
        add("Danh sách cảnh","attention" if mismatch else "available",
            f"{count} cảnh · {ratio}. "+("Khác thiết lập hiện tại; cần rà soát." if mismatch else "Có danh sách, chưa xác nhận nội dung đúng ý tưởng."))
    progress=sync_progress(state.get("sceneProgress"),plan)
    redo=list(progress["redo"]) if progress else []
    approvals=approval_map(progress) if progress else {}
    saved=len(approvals)
    visual=[]
    if state["memory"]["characters"] or state["memory"]["notes"]:visual.append("bộ nhớ nhân vật")
    if state["reference"] is not None:visual.append("hồ sơ video mẫu")
    if state["style"] is not None:visual.append("phong cách")
    style_mismatch=state["style"] is not None and state["styleSkill"] not in (None,"general",target)
    add("Bộ nhớ và phong cách","attention" if style_mismatch else "available" if visual else "optional",
        ("Đã có "+", ".join(visual)+"." if visual else "Có thể bổ sung nhân vật/phong cách/video mẫu khi cần.")+
        (" Phong cách thuộc Skill khác; cần xem lại." if style_mismatch else " Không xác nhận clip thực tế khớp hồ sơ."))
    stop()
    counts=None;scan_error=False
    if folder is not None:
        try:inventory=scan_scene_clips(folder,count)
        except (OSError,ValueError):scan_error=True
        else:
            status={n:scene_file_status(row) for n,row in inventory["rows"].items()}
            counts={key:sorted(n for n,v in status.items() if v==key) for key in ("present","missing","invalid","duplicate")}
            counts["extra"]=len(inventory["extra"])
    stop()
    if counts is None:
        add("Bộ clip","attention" if scan_error else "unknown","Không quét được thư mục; chọn lại." if scan_error else "Chưa quét thư mục clip đánh số.")
    else:
        problems=bool(counts["missing"] or counts["invalid"] or counts["duplicate"] or counts["extra"])
        lines=[f"{len(counts['present'])}/{count} cảnh có một tệp theo tên; chưa kiểm tra nội dung/giải mã."]
        for key,label in (("missing","Thiếu"),("invalid","Tệp lỗi"),("duplicate","Trùng")):
            if counts[key]:lines.append(label+": "+", ".join(map(str,counts[key]))+".")
        if counts["extra"]:lines.append(f"{counts['extra']} tệp ngoài danh sách; cần xử lý trước khi dựng.")
        add("Bộ clip","attention" if problems else "checked"," ".join(lines))
    recovery=None
    if plan is not None and counts is not None and not mismatch:
        try:
            batch=inspect_scene_batch(inventory["folder"],plan,cancel)
            if batch is not None:add("Nhật ký batch đang dùng","attention" if batch["pending"] or batch["stale"] or batch["unrecorded"] else "available",scene_batch_summary(batch))
            recovery=discover_scene_recovery(plan,progress,inventory["folder"],cancel,root_batch=batch)
            if batch is not None and (batch["stale"] or batch["unrecorded"]):
                recovery["uncertain"]=True;recovery["batch_hint"]=recovery["job_hint"]=None
            lines=[]
            if recovery["recoverable"]:lines.append("Có bản đã tải chưa nhập cho cảnh: "+", ".join(map(str,recovery["recoverable"]))+".")
            if recovery["already"]:lines.append("Clip trùng SHA-256 đã ở bộ cảnh; xem/duyệt cảnh: "+", ".join(map(str,recovery["already"]))+".")
            if recovery["awaiting"]:lines.append("Batch chưa ghi nhận tải cảnh: "+", ".join(map(str,recovery["awaiting"]))+". Chưa biết tác vụ trên máy chủ đã dừng hay chưa.")
            if recovery["unsubmitted"]:lines.append("Chưa có mốc gửi ở batch v2 cho cảnh: "+", ".join(map(str,recovery["unsubmitted"]))+". Không xác nhận các thư mục khác.")
            if recovery["failed"]:lines.append("Máy chủ từng xác nhận lỗi kết thúc, cảnh: "+", ".join(map(str,recovery["failed"]))+". Phải kiểm tra mới lịch sử và hàng đợi trước khi thử lại.")
            if recovery["job_numbers"]:lines.append("Có mã tác vụ đã lưu cho cảnh: "+", ".join(map(str,recovery["job_numbers"]))+". Chỉ kiểm tra máy chủ khi xác nhận.")
            if recovery["job_count"]>1:lines.append("Nhiều batch chưa hoàn tất; chọn batch thủ công.")
            if recovery["batch_count"]>1:lines.append("Nhiều thư mục kết quả; chọn thủ công, không tự đoán.")
            if recovery["uncertain"]:lines.append("Có nhật ký thiếu/lỗi, tệp đổi hoặc quá nhiều batch; kiểm tra thủ công trước khi tạo lại.")
            if lines:add("Phục hồi cảnh đã tải","attention"," ".join(lines))
        except (OSError,ValueError):
            recovery=empty_scene_recovery();recovery["uncertain"]=True
            add("Phục hồi cảnh đã tải","attention","Không xác minh được nhật ký; kiểm tra thủ công trước khi tạo lại.")
    approval_check=None
    if plan is None:add("Duyệt cảnh","optional","Không có danh sách cảnh để lưu dấu duyệt; vẫn cần xem thử clip.")
    else:
        status="attention" if redo else "unknown"
        text=f"{saved}/{count} dấu duyệt đã lưu, chưa xác minh nội dung tệp."
        if counts is not None and not mismatch:
            present=set(counts["present"])
            checked={n:d for n,d in approvals.items() if n in present}
            stop()
            verified=verify_approvals(inventory["folder"],count,checked,cancel) if checked else set()
            stop()
            unmatched=sorted(set(checked)-verified)
            unavailable=sorted(set(approvals)-present)
            review_needed=sorted(present-verified)
            approval_check={"verified":sorted(verified),"unmatched":unmatched,
                            "unavailable":unavailable,"review_needed":review_needed}
            text=f"{len(verified)}/{count} cảnh có dấu duyệt khớp SHA-256 tại lần quét ({saved} dấu đã lưu)."
            if unmatched:text+=" Dấu duyệt không khớp/chưa xác minh được: "+", ".join(map(str,unmatched))+"."
            if unavailable:text+=" Chưa có đúng một tệp để đối chiếu cảnh: "+", ".join(map(str,unavailable))+"."
            if review_needed:text+=" Có clip cần xem/duyệt: "+", ".join(map(str,review_needed))+"."
            text+=" Không xác nhận chất lượng nội dung; các bước sau vẫn kiểm tra lại."
            status="available" if len(verified)==count else "attention"
        if redo:text+=" Cần làm lại: "+", ".join(map(str,redo))+"."
        add("Duyệt cảnh",status,text)
    experience=state["experience"]
    if experience is not None:
        try:experience_context(experience,state["count"],state["ratio"])
        except ValueError:add("Hậu kỳ","attention","Kinh nghiệm không phù hợp thiết lập hiện tại; duyệt lại.")
        else:add("Hậu kỳ","available","Có kinh nghiệm đã duyệt; chưa chọn hoặc kiểm tra âm thanh/phụ đề cho lần dựng này.")
    else:add("Hậu kỳ","unknown","Chọn âm thanh, phụ đề, chuyển cảnh khi chuẩn bị dựng; kiểm tra trước xuất.")
    # Only associate the draft with this exact validated workspace and scanned
    # canonical folder. A matching hint is not proof the draft file exists.
    linked=matching_draft_hint(draft_hint,state,inventory["folder"] if counts is not None else None,skills)
    if linked is not None:
        add("Nháp hậu kỳ","unknown","Có liên kết khớp hồ sơ và thư mục clip; chưa đọc hoặc xác minh tệp nháp. Cần xác nhận khi mở.")
    stop()
    if receipt is not None:
        try:verify_movie_receipt(receipt)
        except (ValueError,OSError):detail="Bản xuất gần nhất trong phiên đã thay đổi hoặc không còn tệp."
        else:detail="Có bản MP4 đã xuất gần nhất trong phiên. Chưa xác nhận thuộc kế hoạch hiện tại."
    else:detail="Chưa có bằng chứng bản xuất trong phiên hiện tại."
    add("Xuất MP4","unknown",detail+" Kiểm tra kỹ thuật và xem thử là bước riêng.")
    # Prioritize blockers, then use existing work before proposing new generation.
    # A name scan never approves content; the selected workflow must recheck.
    pending=sorted(set(redo)|set(counts["missing"] if counts else ()))
    conflicts=bool(counts and (counts["invalid"] or counts["duplicate"] or counts["extra"]))
    next_detail=""
    if mismatch:next_action="plan-review"
    elif plan is None and source==SOURCES[1]:
        next_action=("local-plan" if model_selected and local_confirmed else "assistant") if has_idea else "idea"
        if next_action=="local-plan":
            next_detail="Đã có mô hình được chọn và xác nhận cục bộ; mở bước lập cảnh hiện có. Chưa xác minh máy chủ chạy được."
    elif scan_error:next_action="scan"
    elif conflicts:
        next_action="scene-review" if plan is not None else "scan"
        next_detail="Xử lý tệp trùng, lỗi hoặc ngoài danh sách trước khi tạo hay dựng phim."
    elif recovery is not None and (recovery["uncertain"] or recovery["batch_count"]>1):
        next_action="scene-review"
        next_detail="Kiểm tra các batch và chọn bản clip phù hợp trước khi tạo/dựng; không chọn tự động."
    elif recovery is not None and recovery["batch_hint"] is not None:
        next_action="batch-recover"
        next_detail="Ưu tiên nhập cảnh đã tải: "+", ".join(map(str,recovery["recoverable"]))+". Xác minh lại và xác nhận trước khi nhập, không gọi AI."
    elif recovery is not None and recovery["already"]:
        next_action="scene-review"
        next_detail="Cảnh đã có đúng clip tải về; xem/duyệt thay vì nhập hoặc tạo lại."
    elif recovery is not None and recovery["job_hint"] is not None:
        next_action="job-recover"
        next_detail="Kiểm tra batch "+recovery["job_hint"].name+" cho cảnh "+", ".join(map(str,recovery["job_numbers"]))+". Xác nhận trước khi đọc lịch sử/hàng đợi và tải MP4; không gửi lại prompt."
    elif recovery is not None and recovery["awaiting"]:
        next_action="scene-review"
        next_detail="Có batch chưa ghi nhận tải; mở Tiến độ từng cảnh → Khôi phục ComfyUI để kiểm tra batch trước khi quyết định tạo lại."
    elif source==SOURCES[1] and plan is not None and counts is not None and pending:
        next_action="comfy-pending"
        next_detail="Chỉ đề xuất tạo cảnh số "+", ".join(map(str,pending))+". Quét lại và xác nhận trước khi gửi; không thay clip đang có."
        if recovery is not None and recovery["failed"]:
            next_detail+=" Cảnh đã ghi lỗi: "+", ".join(map(str,recovery["failed"]))+". Kiểm tra mới máy chủ trước khi thử lại; không tự lặp."
    elif redo:next_action="scene-review"
    elif counts is None:
        next_action="scan"
        if source==SOURCES[1]:next_detail="Chọn bộ cảnh đang làm hoặc một thư mục trống trước khi đề xuất tạo cảnh. Không tự đề xuất tạo lại toàn bộ khi chưa quét."
    elif counts["missing"]:
        next_action="scene-review" if plan is not None else "scan"
    elif plan is not None and (approval_check is None or approval_check["review_needed"]):
        next_action="approval-review"
        next_detail="Mở Tiến độ từng cảnh với bộ lọc Cần xem/duyệt. Giữ cảnh đã khớp SHA-256, không tự tạo lại hoặc duyệt clip."
        if approval_check is not None:next_detail+=" Cảnh cần xem/duyệt: "+", ".join(map(str,approval_check["review_needed"]))+"."
    elif linked is not None:
        next_action="draft-resume"
        next_detail="Tiếp tục thiết lập hậu kỳ đã lưu thay vì nhập lại. Xác nhận trước khi đọc và đối chiếu SHA-256 tệp nháp; vẫn phải kiểm tra nguồn, không tự xuất hoặc gọi AI."
    elif source==SOURCES[1]:
        next_action="movie-existing"
        next_detail="Sử dụng bộ clip đã chọn, không gọi lại ComfyUI và không đổi nguồn video đã lưu. Vẫn phải xác minh dấu duyệt và kiểm tra kỹ thuật."
    else:
        next_action="movie"
        next_detail="Dựng bộ clip hiện có sau khi xác nhận và kiểm tra kỹ thuật."
    stop()
    return {"title":f"{title} · {count} cảnh · {ratio}","source":source,"steps":rows,
            "next_action":next_action,"next_detail":next_detail,"inventory":counts,
            "saved_approvals":saved,"approval_check":approval_check,"redo":redo,"pending":pending,"recovery":recovery,
            "draft_hint":linked if next_action=="draft-resume" else None,
            "draft_link_present":draft_hint is not None}



def progress_next_action(report,*,export_linked_draft=False,finish_movie=False):
    """Preserve blocker precedence; guided completion may export an eligible draft.

    A supplied link must not silently fall back to a new assembly on a different
    folder. Without any link, guided completion can prepare the existing clips.
    """
    action=report["next_action"]
    if export_linked_draft or finish_movie:
        if action=="draft-resume" and report.get("draft_hint") is not None:return "draft-export"
        if action=="draft-resume" or (action in ("movie","movie-existing") and
                (export_linked_draft or report.get("draft_link_present"))):return "draft-export-unavailable"
    return action


def verify_linked_draft_export(workspace,folder,hint,project,cancelled=None):
    """Recheck the exact link, planning blockers, scene approvals and opened clip order.

    Called only after explicit opening; no generation, rendering or automatic approval.
    """
    from planning_workspace import validate_workspace,matching_draft_hint,make_draft_project_guard
    from production_planner import find_scene_clips
    from creative_studio_lite import EditProject,ordered_inputs
    cancel=cancelled or threading.Event()
    if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra nháp.")
    state=validate_workspace(workspace)
    folder=Path(folder).resolve(strict=True)
    if matching_draft_hint(hint,state,folder)!=hint or hint is None:
        raise ValueError("Liên kết nháp không khớp hồ sơ và thư mục clip.")
    guard=make_draft_project_guard(hint);guard.verify()
    report=production_progress(state,folder=folder,draft_hint=hint,cancelled=cancel)
    if report["next_action"]!="draft-resume" or report["draft_hint"]!=hint:
        raise ValueError("Tiến độ không còn đủ điều kiện xuất nháp: "+PROGRESS_ACTIONS[report["next_action"]]+". Quay lại hồ sơ phim để kiểm tra.")
    count=len(state["plan"]["shots"]) if state["plan"] is not None else state["count"]
    ratio=state["plan"]["ratio"] if state["plan"] is not None else state["ratio"]
    expected=tuple(find_scene_clips(folder,count))
    if (not isinstance(project,EditProject) or project.ratio!=ratio or
            tuple(ordered_inputs(project.clips,project.reverse,preserve_order=project.manual_order))!=expected):
        raise ValueError("Bộ clip, thứ tự hoặc tỷ lệ dự án đang mở không còn khớp hồ sơ phim đã chọn.")
    guard.verify()
    if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra nháp.")
    return True


def production_progress_text(report,*,export_linked_draft=False,finish_movie=False):
    lines=[report["title"],report["source"],""]
    if finish_movie:
        lines.extend(("Mục tiêu: hoàn thiện phim đến xuất MP4. Chỉ mở bước được xác nhận; các bước được hỗ trợ quay về bảng tiến độ quét mới khi đóng. Đóng bảng này để tạm dừng.",""))
    for row in report["steps"]:
        lines.extend((row["stage"]+" — "+PROGRESS_STATUS[row["status"]],row["detail"],""))
    action=progress_next_action(report,export_linked_draft=export_linked_draft,finish_movie=finish_movie)
    detail=report.get("next_detail","")
    if finish_movie and action in ("movie","movie-existing"):
        detail+=" Chưa có nháp liên kết; mở chuẩn bị dựng mới với thiết lập và đích xuất do bạn chọn."
    if action=="draft-export":detail+=" Sau khi xác nhận mở nháp, chuyển sang kiểm tra xuất bắt buộc; không tự xuất."
    if action=="draft-export-unavailable":detail="Chưa có nháp liên kết với đúng hồ sơ và thư mục đã quét. Chọn lại thư mục hoặc lưu nháp mới; không chuyển sang dựng nguồn khác."
    return "\n".join(lines)+"Bước tiếp theo đề xuất: "+PROGRESS_ACTIONS[action]+"."+("\n"+detail if detail else "")


def local_probe(path, ffprobe):
    """No render, no remote protocol, no playlist demuxer."""
    p=subprocess.run([ffprobe,"-v","error","-protocol_whitelist","file,pipe",
        "-format_whitelist","mov,matroska,webm,mp3,wav,aac,flac,ogg",
        "-show_streams","-show_format","-of","json",str(path)],
        capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=15)
    if p.returncode:raise ValueError(f"Không đọc được media: {path.name}")
    return json.loads(p.stdout)


def duration(stream, data):
    for value in (stream.get("duration"),data.get("format",{}).get("duration")):
        try:
            n=float(value)
            if math.isfinite(n) and n>0:return n
        except (ValueError,TypeError):pass
    return None


def display_ratio(stream):
    try:
        w,h=int(stream["width"]),int(stream["height"])
        sar=stream.get("sample_aspect_ratio","1:1")
        if sar not in ("N/A",None,"0:1"):
            a,b=map(int,sar.split(":"));w=w*a/b
        rotation=next((x["rotation"] for x in stream.get("side_data_list",[]) if "rotation" in x),stream.get("tags",{}).get("rotate",0))
        angle=float(rotation)%360
        if abs(angle-90)<1 or abs(angle-270)<1:w,h=h,w
        elif min(angle,360-angle,abs(angle-180))>=1:return None
        return w/h if w>0 and h>0 else None
    except (ValueError,KeyError,TypeError,ZeroDivisionError):return None


def local_scene_sample(path,ffmpeg):
    """Decode just one small frame to memory; no output file or network protocol."""
    p=subprocess.run([ffmpeg,"-nostdin","-v","error","-xerror","-threads","1",
        "-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm",
        "-i",str(path),"-map","0:V:0","-frames:v","1","-vf",
        "scale=160:160:force_original_aspect_ratio=decrease","-an","-sn","-dn",
        "-c:v","png","-threads","1","-f","image2pipe","-"],
        capture_output=True,timeout=15,check=False)
    if p.returncode or not p.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Không giải mã được khung hình đầu tiên.")


def local_boundary_sample(path,ffmpeg,position):
    """Read one bounded-size PNG at a requested position; no files are written."""
    p=subprocess.run([ffmpeg,"-nostdin","-v","error","-xerror","-threads","1",
        "-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm",
        "-ss",f"{position:.6f}","-i",str(path),"-map","0:V:0","-frames:v","1","-vf",
        "scale=280:240:force_original_aspect_ratio=decrease,setsar=1","-an","-sn","-dn",
        "-c:v","png","-threads","1","-f","image2pipe","-"],
        capture_output=True,timeout=15,check=False)
    if p.returncode or not p.stdout.startswith(b"\x89PNG\r\n\x1a\n") or len(p.stdout)>1_000_000:
        raise ValueError("Không đọc được ảnh tại vị trí yêu cầu.")
    return p.stdout


def boundary_frames(folder,count,left,*,inspect=None,sample=None,cancelled=None):
    """Return two independent, read-only samples: near end of left and start of right."""
    from scene_progress import scene_review_clip
    if type(count) is not int or type(left) is not int or not 1<=left<count:
        raise ValueError("Chọn hai cảnh liền nhau trong danh sách.")
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng so sánh cảnh.")
    stop()
    if inspect is None or sample is None:
        from creative_studio_lite import executable
        if inspect is None:
            ffprobe=executable("ffprobe")
            inspect=lambda path:local_probe(path,ffprobe)
        if sample is None:
            ffmpeg=executable("ffmpeg")
            sample=lambda path,pos:local_boundary_sample(path,ffmpeg,pos)
    result=[]
    for number,is_end in ((left,True),(left+1,False)):
        stop()
        try:
            path,signature=scene_review_clip(folder,count,number)
            data=inspect(path)
            stream=next((v for v in data["streams"] if v.get("codec_type")=="video" and not v.get("disposition",{}).get("attached_pic")),None)
            if stream is None:raise ValueError("Không có luồng hình ảnh video.")
            length=duration(stream,data)
            if is_end and length is None:raise ValueError("Chưa xác định thời lượng để lấy khung gần cuối.")
            # Leave a small margin to avoid seeking after the last frame. This is
            # a requested timestamp, not a claim about the exact decoded PTS.
            position=max(0.0,length-min(0.5,length*0.25)) if is_end else 0.0
            stop()
            png=sample(path,position)
            stop()
            if scene_review_clip(folder,count,number)!=(path,signature):
                raise ValueError("Clip đã thay đổi trong lúc đọc. Hãy thử lại.")
            result.append({"shot":number,"png":png,"position":position,"error":None})
        except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.TimeoutExpired) as error:
            result.append({"shot":number,"png":None,"position":None,"error":str(error)})
    stop()
    return result


def audit_scene_inventory(plan,folder,*,inspect=None,sample=None,cancelled=None):
    """Optional preflight for an incomplete numbered set, independent of export.

    Inspect container metadata and one video frame per available unique clip.
    Never change files or mark scenes approved; later frames are not checked.
    """
    from production_planner import scan_scene_clips,scene_file_status,RATIOS
    from fractions import Fraction
    cancel=cancelled or threading.Event()
    def stop():
        if cancel.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    count=len(plan["shots"]);ratio=plan["ratio"]
    report=Report(f"Kiểm tra kỹ thuật {count} cảnh · {ratio}")
    stop()
    if ratio not in RATIOS:
        report.add("error","ratio","Tỷ lệ cảnh không hợp lệ.");return report
    try:inventory=scan_scene_clips(folder,count)
    except (OSError,ValueError) as error:
        report.add("error","source_invalid",str(error));return report
    if inspect is None or sample is None:
        try:
            from creative_studio_lite import executable
            if inspect is None:
                binary=executable("ffprobe")
                inspect=lambda path:local_probe(path,binary)
            if sample is None:
                decoder=executable("ffmpeg")
                sample=lambda path:local_scene_sample(path,decoder)
        except (OSError,ValueError,RuntimeError) as error:
            report.add("error","ffprobe",str(error));return report
    want=float(Fraction(ratio.replace(":","/")))
    opened=0;good_durations=[]
    for number,row in inventory["rows"].items():
        stop()
        status=scene_file_status(row);role=f"Cảnh {number:03}"
        if status!="present":
            label={"missing":"Thiếu clip.","invalid":"Tệp trống, lỗi hoặc liên kết.","duplicate":"Có nhiều clip cùng số cảnh."}[status]
            report.add("error","scene_"+status,f"{role}: {label}");continue
        path=row["files"][0];role+=f" ({path.name})"
        try:
            if path.is_symlink() or not path.is_file():raise ValueError("Clip không còn hợp lệ.")
            before=path.stat()
            data=inspect(path)
            stream=next((v for v in data["streams"] if v.get("codec_type")=="video" and not v.get("disposition",{}).get("attached_pic")),None)
            if stream is None:raise ValueError("Không có luồng hình ảnh video.")
            width,height=int(stream["width"]),int(stream["height"])
            if width<=0 or height<=0:raise ValueError("Kích thước video không hợp lệ.")
            length=duration(stream,data)
            stop()
            sample(path)
            after=path.stat()
            if path.is_symlink() or (before.st_size,before.st_mtime_ns,before.st_ino,before.st_dev)!=(after.st_size,after.st_mtime_ns,after.st_ino,after.st_dev):
                raise ValueError("Tệp thay đổi trong lúc kiểm tra; hãy kiểm tra lại.")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.TimeoutExpired) as error:
            report.add("error","media",f"{role}: {error}");continue
        stop()
        opened+=1
        actual=display_ratio(stream)
        if actual is None:report.add("warning","aspect_unknown",f"{role}: chưa xác định tỷ lệ hiển thị.")
        elif abs(actual/want-1)>.05:report.add("warning","aspect",f"{role}: khác tỷ lệ {ratio}, có thể có viền đen.")
        if length is None:report.add("warning","duration",f"{role}: chưa xác định thời lượng.")
        else:
            good_durations.append(length)
            if length<4.95 or length>8.15:
                report.add("warning","scene_duration",f"{role}: {length:.2f}s ngoài khoảng gợi ý 5–8s; có thể là chủ ý.")
        try:
            fps=float(Fraction(str(stream.get("avg_frame_rate","0/0"))))
            rate=f"{fps:.2f} FPS" if math.isfinite(fps) and fps>0 else "FPS chưa rõ"
        except (ValueError,ZeroDivisionError,OverflowError):rate="FPS chưa rõ"
        time=f"{length:.2f}s" if length is not None else "thời lượng chưa rõ"
        audio="có luồng tiếng" if any(v.get("codec_type")=="audio" for v in data["streams"]) else "không có luồng tiếng"
        report.add("info","scene_readable",f"{role}: {width}×{height} · {time} · {rate} · {audio}; đã đọc khung đầu.")
    stop()
    if inventory["extra"]:
        report.add("warning","scene_extra","Clip ngoài danh sách: "+", ".join(p.name for p in inventory["extra"][:10]))
    report.summary=f"{opened}/{count} cảnh đọc được khung đầu · {ratio}"
    if len(good_durations)==count:report.summary+=f" · tổng {sum(good_durations):.2f}s trước chuyển cảnh"
    report.add("info","scene_limit","Chỉ kiểm tra dữ liệu kỹ thuật và một khung đầu của mỗi clip; chưa xác nhận các khung khác, lời thoại, nhận dạng nhân vật hoặc nội dung.")
    return report


def audit_project(project, *, engine=None, inspect=None, cancelled=None):
    if engine is None:
        import creative_studio_lite as engine
    cancelled=cancelled or threading.Event()
    report=Report("Kiểm tra kỹ thuật trước khi dựng")
    def add(level,code,msg):report.add(level,code,msg)
    def check_cancel():
        if cancelled.is_set():raise RuntimeError("Đã dừng kiểm tra.")
    try:
        clips=engine.ordered_inputs([engine.project_path(x) for x in project.clips],project.reverse,preserve_order=project.manual_order)
    except (OSError,ValueError) as err:
        add("error","clips",str(err));return report
    if inspect is None:
        try:
            binary=engine.executable("ffprobe")
        except Exception as err:
            add("error","ffprobe",str(err));return report
        inspect=lambda p:local_probe(p,binary)
    fade=project.transition_ms/1000
    if project.transition_ms not in engine.TRANSITIONS.values() or (fade and len(clips)<2):
        add("error","transition","Chuyển cảnh cần ít nhất hai clip và mức mờ chồng hợp lệ.")
    target=engine.RATIOS.get(project.ratio)
    if target is None:add("error","ratio","Tỷ lệ xuất không hợp lệ.")
    cache={}
    def read(path,kind,role,allowed):
        check_cancel()
        try:
            p=engine.project_path(path)
            if not p.is_file() or p.suffix.lower() not in allowed:raise ValueError("Định dạng/tệp không hợp lệ.")
            if p not in cache:cache[p]=inspect(p)
            data=cache[p]
            stream=next((s for s in data["streams"] if s.get("codec_type")==kind and not s.get("disposition",{}).get("attached_pic")),None)
            if stream is None:raise ValueError("Không có luồng "+("video" if kind=="video" else "âm thanh")+".")
            d=duration(stream,data)
            if d is None:add("warning","duration",f"{role}: chưa xác định được thời lượng.")
            return p,data,stream,d
        except Exception as err:
            add("error","media",f"{role}: {err}");return None
    durations={}
    exact_durations={}
    missing_ambient=0
    for i,clip in enumerate(clips,1):
        role=f"Cảnh {i} ({clip.name})"
        result=read(clip,"video",role,engine.VIDEO_EXTENSIONS)
        if result is None:continue
        _,data,stream,d=result
        durations[clip]=d
        exact_durations[clip]=duration(stream,{})
        actual=display_ratio(stream)
        if actual and target and abs(actual/(target[0]/target[1])-1)>.05:
            add("warning","aspect",f"{role}: khác tỷ lệ xuất; có thể xuất hiện viền đen.")
        if fade and d is not None and d<=2*fade+1/30:
            exact=exact_durations[clip]
            level="error" if exact is not None and exact+2/30<=2*fade else "warning"
            add(level,"short_transition",f"{role}: {d:.2f}s quá sát hoặc ngắn hơn mức cần thiết cho chuyển cảnh; giảm mờ chồng.")
        if not any(s.get("codec_type")=="audio" for s in data["streams"]):missing_ambient+=1
    total=None
    if len(durations)==len(clips) and all(v is not None for v in durations.values()):
        total=sum(durations.values())-(len(clips)-1)*fade
    report.timeline=estimate_timeline(clips,durations,project.transition_ms)
    report.summary=f"{len(clips)} clip · {project.ratio}"+(f" · khoảng {total:.2f} giây sau chuyển cảnh" if report.timeline and total is not None and total>0 else " · chưa xác định thời lượng")
    audio=read(project.audio,"audio","Âm thanh chính",engine.AUDIO_EXTENSIONS) if project.audio else None
    voice_notes={}
    measured_scene_lengths={}
    measured_full_lengths={}
    subtitle_intervals=None
    timeline_notes=[]
    if audio:
        if audio[3] is not None:measured_full_lengths["Âm thanh chính"]=audio[3]
        if report.timeline:timeline_notes.append(voice_timing_note(audio[3],report.timeline[-1].end,"Âm thanh chính"))
    if audio and audio[3] is not None and total is not None and audio[3]>total+.15:
        add("warning","voice_trim",f"Âm thanh chính dài {audio[3]:.2f}s, phim khoảng {total:.2f}s; phần cuối có thể bị cắt.")
    if project.music:
        music=read(project.music,"audio","Nhạc nền",engine.AUDIO_EXTENSIONS)
        if audio and music and audio[0]==music[0]:add("error","same_audio","Âm thanh chính và nhạc nền phải là hai tệp khác nhau.")
    if project.subtitles:
        try:
            _,end,subtitle_intervals=engine.read_subtitles(engine.project_path(project.subtitles),include_intervals=True)
            measured_full_lengths["Phụ đề SRT"]=end
            if report.timeline:
                outside=sum(cue_end>report.timeline[-1].end+1e-8 for _,cue_end in subtitle_intervals)
                timeline_notes.append(f"SRT: {len(subtitle_intervals)} mục · {outside} mục kết thúc ngoài phim ước tính. Mục qua vùng chuyển cảnh có thể được đếm ở hai cảnh.")
                timeline_notes.extend(subtitle_boundary_notes(report.timeline,subtitle_intervals))

            if total is not None and end>total+.15:
                exact_total=sum(exact_durations.values())-(len(clips)-1)*fade if len(exact_durations)==len(clips) and all(v is not None for v in exact_durations.values()) else None
                level="error" if exact_total is not None and end>exact_total+.15+len(clips)*2/30 else "warning"
                add(level,"srt_end",f"SRT kết thúc {end:.2f}s, vượt thời lượng phim ước tính {total:.2f}s.")
        except Exception as err:add("error","srt",str(err))
    dialogue=project.dialogue or {}
    if dialogue and (project.audio or project.subtitles or not project.mute):
        add("error","dialogue_conflict","Lồng tiếng theo cảnh cần tắt tiếng gốc và bỏ MP3/SRT chung; vẫn có thể trộn nền gốc.")
    if project.asr_model:
        try:
            engine.checked_asr_model(engine.project_path(project.asr_model));engine.asr_worker_command()
        except Exception as err:add("error","asr",str(err))
        if project.subtitles or dialogue or (project.mute and not project.audio):
            add("error","asr_conflict","Phụ đề tự động cần âm thanh chính và không dùng cùng SRT/lồng tiếng theo cảnh.")
    try:dialogue=engine.validate_dialogue(clips,dialogue)
    except Exception as err:add("error","dialogue",str(err));dialogue={}
    from lip_sync_bridge import lip_sync_alignment_note
    for i,clip in enumerate(clips):
        # Optional provenance travels with the editor clip even when a draft
        # is reopened or the scene order changes. Missing metadata is unknown.
        note=lip_sync_alignment_note(cache.get(clip,{}),dialogue.get(clip,(None,))[0],
            project.transition_ms if i else 0,project.transition_ms if i<len(clips)-1 else 0,cancelled)
        if note is not None:add(note[0],"lip_sync_alignment",f"Cảnh {i+1}: {note[1]}")
    from scene_dialogue import SceneDialogue
    scene_cue_counts={}
    for i,clip in enumerate(clips):
        if clip not in dialogue:continue
        source,scene_text=dialogue[clip]
        if isinstance(scene_text,SceneDialogue):scene_cue_counts[clip]=len(scene_text.cues)
        if isinstance(source,engine.LocalVoice):
            try:engine.piper_command()
            except Exception as err:add("error","piper",str(err))
            add("info","piper_timing",f"Cảnh {i+1}: chưa biết thời lượng giọng Piper trước khi tạo.")
            voice_notes[clip]="Lời thoại Piper: chưa tạo âm thanh, chưa biết độ dài."
            continue
        take=read(source,"audio",f"Lời thoại cảnh {i+1}",engine.AUDIO_EXTENSIONS)
        d=durations.get(clip)
        if d is not None:
            voice_notes[clip]=voice_timing_note(take[3] if take else None,d-fade*((i>0)+(i<len(clips)-1)))
        if isinstance(scene_text,SceneDialogue) and take and take[3] is not None:
            try:scene_text.check_duration(round(take[3]*1000))
            except ValueError as err:add("error","dialogue_timing",f"Cảnh {i+1}: {err}")
        if take and take[3] is not None and d is not None:
            measured_scene_lengths[clip]=take[3]
            available=d-fade*((i>0)+(i<len(clips)-1))
            if take[3]>available+1/30:
                source_duration=duration(take[2],{})
                clip_duration=exact_durations.get(clip)
                exact_available=None if clip_duration is None else clip_duration-fade*((i>0)+(i<len(clips)-1))
                level="error" if source_duration is not None and exact_available is not None and source_duration>exact_available+2/30 else "warning"
                add(level,"dialogue_timing",f"Cảnh {i+1}: lời thoại {take[3]:.2f}s vượt phần cảnh không chuyển tiếp khoảng {available:.2f}s.")
    if report.timeline:
        if project.asr_model:
            timeline_notes.append("Phụ đề Whisper: chưa nhận dạng, chưa thể xác định các mốc.")
        report.timeline=tuple(replace(entry,voice_note=voice_notes.get(entry.clip,""),
            subtitle_count=count_subtitles_in_scene(entry,subtitle_intervals) if subtitle_intervals is not None else scene_cue_counts.get(entry.clip))
            for entry in report.timeline)
    if not any(level=="error" and code not in TIMING_REPAIR_ERRORS for level,code,_ in report.issues):
        incomplete=(len(measured_scene_lengths)!=len(project.dialogue or {}) or
                    (bool(project.audio) and "Âm thanh chính" not in measured_full_lengths) or
                    (bool(project.subtitles) and "Phụ đề SRT" not in measured_full_lengths) or
                    bool(project.asr_model))
        notes,recommended=timing_repair_plan(clips,durations,project.transition_ms,
            measured_scene_lengths,measured_full_lengths,incomplete=incomplete)
        timeline_notes.extend(notes)
        report.suggested_transition_ms=recommended
    report.timeline_notes=tuple(timeline_notes)
    if missing_ambient and ((not project.mute and not project.audio) or (project.ambient_volume and (project.audio or dialogue))):
        add("info","silent_clips",f"{missing_ambient} clip không có âm thanh gốc để giữ/trộn.")
    if (project.audio or dialogue) and not project.voice_volume:add("warning","muted_voice","Âm lượng lời thoại đang ở 0%.")
    if project.mute and not project.audio and not dialogue and not (project.music and project.music_volume):
        add("info","silent_movie","Thiết lập hiện tại tạo phim không tiếng.")
    check_cancel()
    return report
