"""Offline production guidance and manual AI exchange using the existing plan schema."""
from dataclasses import dataclass
import json
import re
import unicodedata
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


# Explicit, finite action vocabulary. No arbitrary commands, paths or model-generated execution.
COMMAND_ACTIONS={
    "load":"Chỉ nạp", "continue":"Tiếp tục phim", "plan":"Lập cảnh",
    "assistant":"Mở Trợ lý sản xuất", "review":"Kiểm tra kế hoạch",
    "pending":"Tạo cảnh thiếu/làm lại", "reuse":"Dựng clip đã có",
    "recover":"Phục hồi lần dựng",
}
_ACTION_ALIASES={
    "chi nap":"load","tiep tuc":"continue","tiep tuc phim":"continue",
    "tiep tuc san xuat":"continue","lap canh":"plan","ai lap canh":"plan",
    "tao danh sach canh":"plan","mo tro ly san xuat":"assistant",
    "tro ly san xuat":"assistant","kiem tra ke hoach":"review","kiem tra phim":"review",
    "tao canh thieu lam lai":"pending","tao canh thieu":"pending","tao lai canh thieu":"pending",
    "dung clip da co":"reuse","dung tu clip da co":"reuse","dung phim tu clip da co":"reuse",
    "phuc hoi lan dung":"recover","phuc hoi lan dung vua loi":"recover",
}


def _command_action(value):
    from production_planner import _fold
    if not isinstance(value,str) or len(value)>100:
        raise ValueError("Bước không hợp lệ. Chọn một lệnh tiếng Việt được hỗ trợ.")
    value=unicodedata.normalize("NFC",value.strip())
    if not re.fullmatch(r"[\w /\t]+[.!?]?",value):
        raise ValueError("Bước không hợp lệ. Chọn một lệnh tiếng Việt được hỗ trợ.")
    result=_ACTION_ALIASES.get(_fold(value))
    if result is None:raise ValueError("Chưa hỗ trợ bước này. Chọn Chỉ nạp, Tiếp tục phim, Lập cảnh, Kiểm tra kế hoạch, Tạo cảnh thiếu/làm lại hoặc Dựng clip đã có.")
    return result


def planning_command_text(idea,skill,count,ratio,source,*,action="load"):
    """A local, editable template; the idea is data, never interpreted as an action."""
    if not isinstance(action,str) or action not in COMMAND_ACTIONS or action=="recover":raise ValueError("Bước lập cảnh không hợp lệ.")
    return f"Skill: {skill}; Số cảnh: {count}; Tỷ lệ: {ratio}; Nguồn: {source}; Phong cách: Giữ hiện tại; Bước: {COMMAND_ACTIONS[action]}\nÝ tưởng: {idea}"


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
        raise ValueError("Dòng đầu ghi Skill, số cảnh, tỷ lệ, nguồn (tùy chọn phong cách và bước); dòng sau bắt đầu ‘Ý tưởng:’.")
    idea=m[2].strip()
    if not idea or len(idea)>50000 or any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in idea):
        raise ValueError("Ý tưởng phải có nội dung hợp lệ, tối đa 50.000 ký tự.")
    fields={}
    for part in header.split(";"):
        key,colon,value=part.partition(":")
        key=_fold(key);value=value.strip()
        if not colon or key not in ("skill","so canh","ty le","nguon","phong cach","buoc") or key in fields or not value:
            raise ValueError("Mỗi trường lệnh hợp lệ chỉ có một giá trị.")
        fields[key]=value
    if not {"skill","so canh","ty le","nguon"}<=set(fields):
        raise ValueError("Thiếu trường trong lệnh lập cảnh.")
    action=_command_action(fields.get("buoc","Chỉ nạp"))
    if action=="recover":raise ValueError("Dùng lệnh Phục hồi lần dựng riêng, không nạp thiết lập mới.")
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
            "count":int(n),"ratio":ratio,"source":source,"style_mode":style_mode,"action":action}


def resolve_production_command(command,skills):
    """Short standalone actions preserve the workspace; a structured header can load settings."""
    if not isinstance(command,str) or any((ord(c)<32 and c not in "\r\n\t") or 0xD800<=ord(c)<=0xDFFF for c in command):
        raise ValueError("Lệnh sản xuất không hợp lệ.")
    clean=command.strip()
    if "\n" not in clean and "\r" not in clean:
        action=_command_action(clean)
        if action=="load":raise ValueError("Chỉ nạp cần lệnh lập cảnh đầy đủ.")
        return {"action":action,"settings":None}
    value=resolve_planning_command(command,skills)
    return {"action":value["action"],"settings":value}


def production_action_route(action,*,has_idea,model_selected,local_confirmed,plan_open,source,has_failure=False):
    """Resolve to a supported existing UI step. Pure and rechecked immediately before dispatch."""
    from planning_workspace import SOURCES
    if not isinstance(action,str) or action not in COMMAND_ACTIONS or source not in SOURCES or any(type(x) is not bool for x in
            (has_idea,model_selected,local_confirmed,plan_open,has_failure)):
        raise ValueError("Trạng thái điều phối không hợp lệ.")
    routes={
        "load":("load","Chỉ nạp thiết lập; không chạy AI."),
        "continue":("progress","Mở Tiến độ sản xuất và chọn bước phù hợp với trạng thái phim."),
        "review":("review","Kiểm tra kế hoạch hiện tại, không dựng hoặc tạo clip."),
        "reuse":("movie-existing","Chuẩn bị dựng clip có sẵn; kiểm tra nguồn và xác nhận trước khi xuất. Không gọi ComfyUI."),
    }
    if action in ("plan","assistant"):
        if not has_idea:return "idea","Cần nhập ý tưởng trước khi lập cảnh."
        if action=="plan" and model_selected and local_confirmed:
            return "local-plan","Dùng bộ não AI cục bộ đã chọn; vẫn giữ xác nhận trước khi gửi nội dung."
        return "assistant","Mở Trợ lý sản xuất không cần mô hình. Không tự chuyển nhà cung cấp hoặc gửi dữ liệu."
    if action=="pending":
        if not plan_open:return "blocked","Cần danh sách cảnh hợp lệ trước khi tạo cảnh thiếu/làm lại."
        if source!=SOURCES[1]:return "blocked","Nguồn hiện tại không phải ComfyUI cục bộ. Chọn nguồn có chủ ý hoặc quản lý clip thủ công."
        return "comfy-pending","Quét bộ cảnh đang làm, chọn đúng số cảnh thiếu/làm lại và xác nhận ComfyUI cục bộ."
    if action=="recover":
        if not has_failure:return "blocked","Chưa có lần dựng lỗi được ghi nhận trong phiên này."
        return "recover","Mở chẩn đoán và phục hồi bản dự án đã lưu nếu có."
    return routes[action]


# Stable capability IDs keep recommendations independent of model/cloud providers.
TOOL_NAMES={
    "manual-plan":"Trợ lý sản xuất / nhập JSON", "ollama":"Ollama", "open-webui":"Open WebUI cục bộ",
    "existing-clips":"Nhập clip có sẵn (Flow/Muse hoặc công cụ khác)", "comfyui":"ComfyUI cục bộ",
    "reference":"Phân tích video mẫu", "voice-ai":"Giọng AI v4.0", "piper":"Piper / Thư viện giọng",
    "import-audio":"Nhập MP3/WAV", "original":"Âm thanh gốc", "silent":"Không cần giọng đọc",
    "music":"Nhạc nền đã có", "srt":"Nhập SRT", "whisper":"Whisper cục bộ",
    "facefusion":"FaceFusion CPU thử nghiệm", "ffmpeg":"FFmpeg / FFprobe",
}
TOOL_STATUS={
    "builtin":"Có trong Studio", "configured":"Đã chọn và xác nhận", "found":"Tìm thấy thành phần",
    "missing":"Thiếu thành phần", "unchecked":"Chưa kiểm tra", "manual":"Thao tác thủ công",
    "optional":"Tùy chọn", "skip":"Không cần",
}


def inspect_tool_installation():
    """Only inspect local prerequisites, not run engines, connect, install or read media."""
    from creative_studio_lite import resolve_tool,piper_command,asr_worker_command,voice_library_path,load_voice_library
    try:ffmpeg=bool(resolve_tool("ffmpeg") and resolve_tool("ffprobe"))
    except (RuntimeError,OSError):ffmpeg=False
    try:piper=bool(piper_command())
    except (RuntimeError,ImportError,OSError,ValueError):piper=False
    try:whisper=bool(asr_worker_command())
    except (RuntimeError,ImportError,OSError,ValueError):whisper=False
    try:profiles=len(load_voice_library(voice_library_path()))
    except (ValueError,OSError):profiles=None
    return {"ffmpeg":ffmpeg,"piper":piper,"whisper":whisper,"voice_profiles":profiles}


def production_tool_route(skill_id,source,audio_mode,has_music,*,provider=None,model_selected=False,
                          local_confirmed=False,plan_open=False,inspection=None):
    """Describe a route for the selected context; never dispatch or change it."""
    from planning_workspace import SOURCES
    from production_memory import MODES
    from style_profiles import DEFAULTS
    if skill_id not in DEFAULTS or source not in SOURCES or audio_mode not in MODES:
        raise ValueError("Skill, nguồn hoặc kiểu âm thanh không hợp lệ.")
    if provider not in (None,"Ollama trực tiếp","Open WebUI cục bộ") or any(
            type(x) is not bool for x in (has_music,model_selected,local_confirmed,plan_open)):
        raise ValueError("Thông tin lựa chọn công cụ không hợp lệ.")
    if inspection is not None:
        if (not isinstance(inspection,dict) or set(inspection)!={"ffmpeg","piper","whisper","voice_profiles"}
                or any(type(inspection[k]) is not bool for k in ("ffmpeg","piper","whisper"))
                or inspection["voice_profiles"] is not None and
                (type(inspection["voice_profiles"]) is not int or not 0<=inspection["voice_profiles"]<=100)):
            raise ValueError("Kết quả kiểm tra thành phần không hợp lệ.")
        inspected=dict(inspection)
    else:inspected={}
    def option(id_,state,note):return {"id":id_,"name":TOOL_NAMES[id_],"status":state,"note":note}
    def installed(id_,key,found,missing,unknown):
        return option(id_,"found" if inspected.get(key) else "missing" if key in inspected else "unchecked",
                      found if inspected.get(key) else missing if key in inspected else unknown)
    manual=option("manual-plan","builtin","Dùng prompt và nhập JSON đã kiểm tra; không cần mô hình trên máy. Studio không gửi dữ liệu.")
    planner=[manual]
    if provider is not None:
        local_id="open-webui" if provider=="Open WebUI cục bộ" else "ollama"
        configured=model_selected and local_confirmed
        local=option(local_id,"configured" if configured else "unchecked",
                     ("Đã chọn mô hình và xác nhận cục bộ; chưa chứng minh chạy được." if configured else
                      "Cần tìm mô hình và xác nhận chế độ cục bộ trước khi gửi yêu cầu.")
                     +(" Kiểm tra cấu hình Open WebUI, không tự chuyển sang dịch vụ ngoài." if local_id=="open-webui" else ""))
        planner=[local,manual] if configured else [manual,local]
    if source==SOURCES[0]:
        inventory=option("existing-clips","manual","Ưu tiên clip đã tạo; không cần GPU tạo video. Kiểm tra tệp shot-001… và quyền sử dụng.")
        video=[inventory]
        planning_note="Có thể bỏ qua lập cảnh nếu đã có clip đánh số."
    else:
        video=[option("comfyui","unchecked","Cần workflow API JSON, máy chủ và mô hình đã cài; thử một cảnh trước."), 
               option("existing-clips","manual","Phương án thay thế nhẹ hơn nếu bạn chủ động đổi nguồn.")]
        planning_note="Cần danh sách cảnh hợp lệ trước khi tạo clip ComfyUI."
    if plan_open:planning_note="Có danh sách cảnh đang mở; kiểm tra có phù hợp yêu cầu mới. "+planning_note
    voice=[]
    if audio_mode=="silent":voice.append(option("silent","skip","Không tạo lời thoại; giữ lựa chọn tắt âm thanh gốc."))
    elif audio_mode=="original":voice.append(option("original","builtin","Giữ tiếng môi trường của clip; không cần tạo giọng."))
    else:
        piper=installed("piper","piper","Tìm thấy gói Piper; chưa thử tạo WAV.",
                        "Chưa tìm thấy gói Piper trong Python của Studio.","Kiểm tra gói Piper và thư viện giọng trước.")
        profiles=inspected.get("voice_profiles")
        if inspection is not None:
            piper["note"]+=(" Không đọc được thư viện giọng." if profiles is None else f" Có {profiles} hồ sơ giọng; chưa kiểm tra tệp mô hình.")
            if profiles in (0,None):piper["status"]="missing"
        imported=option("import-audio","manual","Dùng bản thu được phép sử dụng, không phụ thuộc dịch vụ tạo giọng.")
        external=option("voice-ai","unchecked","Mở AI v4.0, kết nối và lấy danh sách giọng; chưa kiểm tra máy chủ 127.0.0.1:18024.")
        if audio_mode=="scene-dialogue":
            voice.extend([piper,imported,external] if piper["status"]!="missing" else [imported,piper,external])
            imported["note"]+=" Gắn bản thu từng cảnh trong trình dựng chính; AI v4.0 không chạy tự động trong lồng tiếng Piper."
            external["note"]+=" Tạo bản thu riêng rồi nhập theo cảnh hoặc dùng âm thanh phim."
        else:voice.extend([external,imported,piper])
    if has_music:voice.append(option("music","manual","Nhập bản nhạc bạn có quyền sử dụng và chỉnh mức âm lượng; không tự tìm hay tạo nhạc."))
    if skill_id=="music-video" and not has_music:
        voice.append(option("music","optional","Nếu làm MV, chọn bản nhạc được phép sử dụng trước khi kiểm tra nhịp và mốc hát."))
    subtitles=[option("srt","optional","Nhập phụ đề SRT đã kiểm tra, nếu cần.")]
    if audio_mode=="replacement":
        subtitles.append(installed("whisper","whisper","Tìm thấy gói faster-whisper; vẫn cần mô hình cục bộ và thử chép lời.",
            "Chưa tìm thấy faster-whisper; dùng SRT có sẵn.","Chưa kiểm tra gói faster-whisper và mô hình cục bộ."))
    elif audio_mode=="scene-dialogue":
        subtitles[0]["note"]="Lồng tiếng theo cảnh có phụ đề từ kịch bản; không dùng đồng thời SRT ngoài/Whisper trong Tạo phim tự động."
    if audio_mode in ("replacement","scene-dialogue") and skill_id!="music-video":
        subtitles.append(option("facefusion","optional","Chỉ thử khi cần khớp khẩu hình một mặt rõ, clip tối đa 8 giây; kiểm tra cài đặt CPU riêng."))
    if skill_id=="music-video":
        subtitles.append(option("facefusion","optional","Chưa xác nhận khả năng khớp lời hát; không tự chọn hay chạy khớp khẩu hình."))
    ffmpeg=installed("ffmpeg","ffmpeg","Tìm thấy cặp công cụ; vẫn cần kiểm tra bộ mã hóa và dự án.",
                     "Chưa tìm thấy đủ FFmpeg/FFprobe; cần bổ sung trước khi dựng.","Chưa kiểm tra FFmpeg/FFprobe.")
    return [
        {"stage":"Lập cảnh","note":planning_note,"choices":planner},
        {"stage":"Video","note":"Giữ nguồn video bạn chọn.","choices":video},
        {"stage":"Học kỹ thuật hình ảnh","note":"Chỉ phân tích thống kê, không sao chép video.","choices":[option("reference","builtin","Phân tích nhịp, màu/độ sáng và dùng phong cách đã duyệt.")]},
        {"stage":"Âm thanh","note":"Giữ kiểu âm thanh dự kiến; không tự đổi nguồn.","choices":voice},
        {"stage":"Phụ đề / khẩu hình","note":"Các bước tùy nhu cầu, không tự chạy.","choices":subtitles},
        {"stage":"Dựng, kiểm tra và xuất","note":"Chỉ xuất sau xác nhận.","choices":[ffmpeg]},
    ]


def production_tool_route_text(route):
    lines=[]
    for index,step in enumerate(route,1):
        lines.extend((f"{index}. {step['stage']}",step["note"]))
        for item in step["choices"]:
            lines.append(f"• {item['name']} — {TOOL_STATUS[item['status']]}\n  {item['note']}")
        lines.append("")
    return "\n".join(lines).strip()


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
