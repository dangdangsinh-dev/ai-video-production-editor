"""Offline production guidance and manual AI exchange using the existing plan schema."""
from dataclasses import dataclass
import json
import re
from production_planner import build_request,validate_plan,apply_continuity
from character_memory import validate_memory
from style_profiles import validate_style,apply_style_to_plan
from production_memory import settings_text
from quality_lessons import lesson_guidance,lesson_context

MAX_REPLY=300_000
_FENCE=re.compile(r"\A```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```\s*\Z",re.IGNORECASE)


@dataclass(frozen=True)
class ProductionBrief:
    skill_id: str
    skill_title: str
    count: int
    ratio: str
    prompt: str
    steps: tuple[str,...]
    style: dict | None = None
    memory: dict | None = None


def planning_command_text(idea,skill,count,ratio,source):
    """A local, editable template; the idea is data, never interpreted as an action."""
    return f"Skill: {skill}; Số cảnh: {count}; Tỷ lệ: {ratio}; Nguồn: {source}; Phong cách: Giữ hiện tại\nÝ tưởng: {idea}"


def resolve_planning_command(command,skills):
    """Resolve a bounded header and a free-form idea without running tools."""
    from production_planner import RATIOS,skill_suggestion,_fold
    from planning_workspace import SOURCES
    if not isinstance(command,str) or len(command)>50500:
        raise ValueError("Lệnh lập cảnh quá dài hoặc không hợp lệ.")
    header,sep,body=command.partition("\n")
    if len(header)>500 or any(ord(c)<32 and c not in "\r\t" for c in header):
        raise ValueError("Dòng thiết lập tối đa 500 ký tự hợp lệ.")
    m=re.match(r"^([^:\r\n]+):[ \t]*(.*)",body,re.DOTALL) if sep else None
    if m is None or _fold(m[1])!="y tuong":
        raise ValueError("Dòng đầu ghi Skill, số cảnh, tỷ lệ, nguồn (và tùy chọn phong cách); dòng sau bắt đầu ‘Ý tưởng:’.")
    idea=m[2].strip()
    if not idea or len(idea)>50000 or any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in idea):
        raise ValueError("Ý tưởng phải có nội dung hợp lệ, tối đa 50.000 ký tự.")
    fields={}
    for part in header.split(";"):
        key,colon,value=part.partition(":")
        key=_fold(key);value=value.strip()
        if not colon or key not in ("skill","so canh","ty le","nguon","phong cach") or key in fields or not value:
            raise ValueError("Mỗi trường lệnh hợp lệ chỉ có một giá trị.")
        fields[key]=value
    if not {"skill","so canh","ty le","nguon"}<=set(fields):
        raise ValueError("Thiếu trường trong lệnh lập cảnh.")
    style_mode={"giu hien tai":"keep","hoc tu video":"learn"}.get(_fold(fields.get("phong cach","Giữ hiện tại")))
    if style_mode is None:raise ValueError("Phong cách: chọn ‘Giữ hiện tại’ hoặc ‘Học từ video’.")
    n=fields["so canh"];ratio=fields["ty le"]
    if not re.fullmatch(r"[0-9]{1,2}",n) or not 1<=int(n)<=30 or ratio not in RATIOS:
        raise ValueError("Chọn 1–30 cảnh và tỷ lệ 9:16, 16:9 hoặc 1:1.")
    source=next((x for x in SOURCES if _fold(x)==_fold(fields["nguon"])),None)
    if source is None:raise ValueError("Nguồn phải là ‘Clip có sẵn (Flow/Muse)’ hoặc ‘ComfyUI cục bộ’.")
    requested=_fold(fields["skill"])
    if requested=="tu goi y":
        evidence=skill_suggestion(idea,skills)
        chosen=next(x for x in skills if x["id"]==evidence["skill_id"])
        reason=("Từ khóa: "+", ".join(evidence["keywords"]) if evidence["keywords"] else
                "Nhiều Skill cùng điểm; chọn Đa chủ đề" if evidence["ambiguous"] else "Chưa có từ khóa đặc trưng; chọn Đa chủ đề")
    else:
        matches=[x for x in skills if requested in (_fold(x["title"]),_fold(x["id"]))]
        if len(matches)!=1:raise ValueError("Skill không khớp thư viện. Dùng tên, mã Skill hoặc ‘Tự gợi ý’.")
        chosen=matches[0];reason="Skill được chọn rõ trong lệnh"
    return {"idea":idea,"skill":chosen["id"],"skill_title":chosen["title"],"reason":reason,
            "count":int(n),"ratio":ratio,"source":source,"style_mode":style_mode}


def workflow_steps(skill_id,count,ratio,source):
    if source not in ("Clip có sẵn (Flow/Muse)","ComfyUI cục bộ"):
        raise ValueError("Nguồn video không hợp lệ.")
    preparation={
        "romance":"Chốt danh tính, trang phục và mối quan hệ nhân vật; chuẩn bị ảnh tham chiếu và lời thoại đã duyệt.",
        "music-video":"Chuẩn bị bản nhạc được phép sử dụng và mốc intro/lời/điệp khúc/outro. Không suy đoán nhịp hay lời hát.",
        "social":"Chốt thông điệp chính, hành động mở đầu và khoảng trống cho phụ đề.",
        "product":"Chuẩn bị ảnh sản phẩm thật và thông tin công dụng có căn cứ.",
        "education":"Chốt mục tiêu và các bước đúng, chuẩn bị ví dụ có thể kiểm chứng.",
        "documentary":"Kiểm tra nguồn và phân biệt cảnh minh họa, tái hiện với tư liệu thật.",
        "travel":"Chốt hành trình và ảnh tham chiếu; xác minh thông tin địa điểm nếu cần.",
        "food":"Chuẩn bị nguyên liệu, công thức và mốc thao tác đã được xác nhận.",
        "animation":"Chốt thiết kế nhân vật gốc, màu sắc và phong cách hoạt hình.",
        "celebration":"Kiểm tra tên, dịp lễ, năm và lời chúc muốn sử dụng.",
        "news":"Xác minh ngày, nguồn và dữ kiện; ghi rõ nội dung chưa xác minh.",
        "property":"Chuẩn bị ảnh, bản vẽ và thông tin thực tế của không gian.",
        "general":"Chốt ý tưởng, phong cách, bối cảnh và tư liệu được phép dùng.",
    }
    if skill_id not in preparation:raise ValueError("Skill không được hỗ trợ.")
    return (
        preparation[skill_id],
        f"Lập {count} cảnh, tỷ lệ {ratio}. Khi chưa dựng thử, ước tính {count*5}–{count*8} giây (chưa tính chuyển cảnh).",
        ("Xuất prompt từng cảnh; tạo clip bằng Flow/Muse hoặc công cụ bạn chọn."
         if source.startswith("Clip có sẵn") else "Chọn workflow ComfyUI cục bộ đã cài và kiểm tra một cảnh trước khi tạo hàng loạt."),
        f"Lưu clip theo thứ tự shot-001 đến shot-{count:03}. Nhập cả bộ và kiểm tra cảnh thiếu/trùng.",
        ("Nhập bản nhạc của bạn, kiểm tra mốc hình/nhạc và nghe thử. Không tự xác nhận khớp khẩu hình hát."
         if skill_id=="music-video" else "Tạo giọng đọc nếu cần; kiểm tra lời thoại không dài hơn cảnh, giữ tiếng môi trường và thêm phụ đề phù hợp."),
        "Xem thử phim, rà soát nhân vật, âm lượng, phụ đề và thời lượng; chỉ xuất MP4 khi đã duyệt."
    )


def prepare_brief(idea,count,ratio,skill,source,*,memory=None,reference=None,style=None,experience=None,lessons=(),include_lessons=False):
    style=validate_style(style) if style is not None else None
    memory=validate_memory(memory) if memory is not None else None
    prompt=build_request(idea,count,ratio,skill,memory,reference,style,experience=experience)
    steps=workflow_steps(skill["id"],count,ratio,source)
    guidance=lesson_guidance(lessons)
    if type(include_lessons) is not bool:raise ValueError("Chọn chia sẻ nhắc việc không hợp lệ.")
    if guidance:steps=steps[:-1]+tuple("Nhắc việc đã lưu: "+line for line in guidance)+(steps[-1],)
    if include_lessons:prompt+=lesson_context(lessons)
    if experience is not None:
        steps=steps[:-1]+("Gợi ý hậu kỳ từ bộ nhớ đã duyệt: "+settings_text(experience)+". Kiểm tra theo clip mới trước khi áp dụng.",steps[-1])
    example={"shots":[{"description":"Mô tả cảnh bằng tiếng Việt","prompt":"English visual prompt",
                       "motionPrompt":"English camera and action prompt","characters":["Tên nhân vật"],
                       "environment":"Bối cảnh"}]}
    prompt+=("\n\nĐịnh dạng ví dụ (chỉ minh họa cấu trúc một cảnh, không sao chép nội dung):\n"
             +json.dumps(example,ensure_ascii=False)
             +f"\nTrả đúng {count} cảnh trong mảng shots. Không thêm trường, tiêu đề hay giải thích ngoài JSON.")
    return ProductionBrief(skill["id"],skill["title"],count,ratio,prompt,steps,style,memory)


def import_manual_reply(text,brief):
    """Treat external model output purely as data; never execute or contact a service."""
    if not isinstance(text,str) or not text.strip() or len(text)>MAX_REPLY:
        raise ValueError("Dán JSON kết quả AI không rỗng (tối đa 300.000 ký tự).")
    clean=text.strip()
    match=_FENCE.fullmatch(clean)
    if match:clean=match.group(1)
    try:
        # Reject ambiguous/repeated keys instead of silently choosing the last one.
        def unique_pairs(pairs):
            obj={}
            for key,value in pairs:
                if key in obj:raise ValueError("JSON có khóa trùng: "+key[:80])
                obj[key]=value
            return obj
        data=json.loads(clean,object_pairs_hook=unique_pairs)
    except (json.JSONDecodeError,RecursionError) as error:
        raise ValueError("Kết quả phải là một đối tượng JSON, không kèm lời giải thích.") from error
    return apply_continuity(apply_style_to_plan(validate_plan(data,brief.count,brief.ratio,brief.skill_id),brief.style),brief.memory)
