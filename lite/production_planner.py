"""Local storyboard skills and Ollama adapter; standard library only."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import unicodedata
from ai_providers import StoryboardProvider
from character_memory import prompt_context,scene_continuity
from reference_video import pacing_context
from style_profiles import style_context,apply_style_to_plan
from production_memory import experience_context

MODEL_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*(?::[a-zA-Z0-9._-]+)?")
RATIOS = ("9:16", "16:9", "1:1")

def _text(value, label, limit, required=True):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"{label} không hợp lệ.")
    return value.strip()

def load_skills():
    data = json.loads(Path(__file__).with_name("video_skills.json").read_text(encoding="utf-8"))
    if not isinstance(data,list) or len(data)!=13 or len({s["id"] for s in data})!=13:
        raise ValueError("Thư viện Skill không hợp lệ.")
    return data

def _fold(text):
    text=unicodedata.normalize("NFD",text.casefold()).replace("đ","d")
    return " ".join(re.sub(r"[^a-z0-9]+"," ", "".join(c for c in text if not unicodedata.combining(c))).split())

def skill_suggestion(idea, skills):
    """Explain local keyword matching without claiming model-based classification."""
    text=" "+_fold(idea[:50000])+" "
    matches=[(s["id"],tuple(k for k in s["keywords"] if " "+_fold(k)+" " in text)) for s in skills]
    scores=[(sum(len(_fold(k).split()) for k in keys),id_,keys) for id_,keys in matches]
    top=max(score for score,_,_ in scores)
    winners=[(id_,keys) for score,id_,keys in scores if score==top]
    if top and len(winners)==1:
        return {"skill_id":winners[0][0],"keywords":winners[0][1],"ambiguous":False}
    return {"skill_id":"general","keywords":(),"ambiguous":bool(top)}


def suggest_skill(idea, skills):
    return skill_suggestion(idea,skills)["skill_id"]

def _local_name(name):
    return isinstance(name,str) and len(name)<=160 and MODEL_NAME.fullmatch(name) and not re.search(r"(?:^|[:/._-])cloud(?:$|[:/._-])",name,re.I)

def parse_installed_models(data):
    if not isinstance(data,dict) or not isinstance(data.get("models"),list):
        raise ValueError("Phản hồi Ollama không hợp lệ.")
    return sorted({m["name"] for m in data["models"] if isinstance(m,dict) and _local_name(m.get("name"))
        and type(m.get("size")) is int and m["size"]>0 and isinstance(m.get("details"),dict) and m["details"].get("format")=="gguf"
        and not any(m.get(k) for k in ("remote_host","remote_model","remoteHost","remoteModel"))})

def local_request(path, payload=None):
    """Fixed loopback, direct connection; no proxies, redirects, authorization or provider fallback."""
    if path not in ("/api/tags","/api/chat"):
        raise ValueError("Đường dẫn Ollama không được hỗ trợ.")
    if (path=="/api/tags") != (payload is None):
        raise ValueError("Phương thức không hợp lệ.")
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=8 if payload is None else 180)
    try:
        conn.request("GET" if payload is None else "POST",path,body=None if payload is None else json.dumps(payload,ensure_ascii=False).encode("utf-8"),
                     headers={"Content-Type":"application/json","Accept":"application/json"})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError(f"Ollama trả HTTP {response.status}; không chuyển sang AI khác.")
        raw=response.read(1_000_001)
        if len(raw)>1_000_000:
            raise ValueError("Phản hồi quá lớn.")
        return json.loads(raw)
    except OSError as error:
        raise RuntimeError("Không kết nối được Ollama cục bộ hoặc đã hết thời gian.") from error
    finally:
        conn.close()

def list_models(request=local_request):
    return parse_installed_models(request("/api/tags"))

def build_request(idea,count,ratio,skill,memory=None,reference=None,style=None,*,experience=None):
    idea=_text(idea,"Ý tưởng",50000)
    if type(count) is not int or not 1<=count<=30 or ratio not in RATIOS:
        raise ValueError("Số cảnh hoặc tỷ lệ không hợp lệ.")
    return (
        f"Viết đúng {count} cảnh nguyên bản, liên tục, mỗi cảnh khoảng 5–8 giây, tỷ lệ {ratio}. "
        "Mô tả hành động bằng tiếng Việt, prompt hình ảnh và chuyển động bằng tiếng Anh. "
        "Giữ nhất quán tên, ngoại hình, trang phục, bối cảnh. Không tự bịa lời thoại; không tạo tiếng nói, nhạc hoặc phụ đề trong clip. "
        "Chỉ trả về đối tượng JSON có khóa shots là mảng cảnh; mỗi cảnh có description, prompt, motionPrompt, characters, environment.\n"
        f"Kỹ năng: {skill['title']}\n{skill['planning']}\n{skill['visual']}\nÝ tưởng: {idea}"
        + prompt_context(memory) + pacing_context(reference) + style_context(style) + experience_context(experience,count,ratio)
    )

def validate_plan(data,count,ratio,skill_id):
    if not isinstance(data,dict) or set(data)!={"shots"} or not isinstance(data["shots"],list) or len(data["shots"])!=count:
        raise ValueError("Số cảnh hoặc cấu trúc JSON AI trả về không đúng yêu cầu.")
    shots=[]
    for index,row in enumerate(data["shots"],1):
        if not isinstance(row,dict) or set(row)!={"description","prompt","motionPrompt","characters","environment"}:
            raise ValueError(f"Cảnh {index}: thiếu trường hoặc có trường không được phép.")
        characters=row["characters"]
        if not isinstance(characters,list) or len(characters)>20:
            raise ValueError(f"Cảnh {index}: danh sách nhân vật không hợp lệ.")
        shots.append({"shot":index,"description":_text(row["description"],"Mô tả",4000),"prompt":_text(row["prompt"],"Prompt",12000),
                      "motionPrompt":_text(row["motionPrompt"],"Chuyển động",6000,False),
                      "characters":[_text(name,"Tên nhân vật",120) for name in characters],
                      "environment":_text(row["environment"],"Bối cảnh",300,False)})
    return {"schemaVersion":1,"skillId":skill_id,"ratio":ratio,"shots":shots}

class OllamaProvider:
    """Existing native Ollama adapter; keep the local GGUF and schema policy."""
    def __init__(self,request=local_request):
        self.request=request

    def models(self):
        return list_models(self.request)

    def complete(self,model,messages,schema):
        result=self.request("/api/chat",{"model":model,"stream":False,"format":schema,
            "options":{"temperature":0.2,"num_predict":8192},"messages":messages})
        if not isinstance(result,dict) or result.get("done") is not True or result.get("done_reason")=="length" or not isinstance(result.get("message"),dict):
            raise ValueError("Ollama chưa trả đủ danh sách cảnh.")
        return result["message"].get("content")


def create_plan_with_provider(idea,count,ratio,skill,model,confirmed,provider:StoryboardProvider,*,memory=None,reference=None,style=None,experience=None):
    if confirmed is not True:
        raise ValueError("Hãy xác nhận mô hình và máy chủ chỉ chạy cục bộ trước khi gửi ý tưởng.")
    if not _local_name(model):
        raise ValueError("Chỉ nhận tên mô hình cục bộ hợp lệ.")
    prompt=build_request(idea,count,ratio,skill,memory,reference,style,experience=experience)
    if model not in provider.models():
        raise ValueError("Mô hình chưa được xác nhận cục bộ; không tự tải hoặc chuyển sang cloud.")
    props={key:{"type":"string"} for key in ("description","prompt","motionPrompt","environment")}
    props["characters"]={"type":"array","items":{"type":"string"},"maxItems":20}
    schema={"type":"object","additionalProperties":False,"required":["shots"],"properties":{"shots":{
        "type":"array","minItems":count,"maxItems":count,"items":{"type":"object","additionalProperties":False,
        "required":list(props),"properties":props}}}}
    messages=[{"role":"system","content":"You are a storyboard writer. Return only the specified JSON. No tools or external calls."},{"role":"user","content":prompt}]
    content=_text(provider.complete(model,messages,schema),"JSON AI",300000)
    try:
        data=json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError("JSON AI không hợp lệ.") from error
    return apply_continuity(apply_style_to_plan(validate_plan(data,count,ratio,skill["id"]),style),memory)


def create_plan(idea,count,ratio,skill,model,cloud_disabled,request=local_request):
    """Backward-compatible public function used by existing tests and callers."""
    return create_plan_with_provider(idea,count,ratio,skill,model,cloud_disabled,OllamaProvider(request))

def apply_continuity(plan,memory):
    """Apply or replace the managed block in each scene, preserving v1 schema."""
    if memory is None:return plan
    rows=[]
    for shot in plan["shots"]:
        row={k:v for k,v in shot.items() if k!="shot"}
        row["prompt"]=scene_continuity(row["prompt"],row["characters"],memory)
        rows.append(row)
    return validate_plan({"shots":rows},len(rows),plan["ratio"],plan["skillId"])


def load_saved_plan(path, skills=None):
    """Read our versioned storyboard without contacting an AI service."""
    file=Path(path).expanduser().resolve(strict=True)
    if not file.is_file() or file.suffix.lower()!=".json" or file.stat().st_size>4_000_000:
        raise ValueError("Chọn danh sách cảnh JSON tối đa 4 MB.")
    with file.open("rb") as f:
        raw=f.read(4_000_001)
    if len(raw)>4_000_000:
        raise ValueError("Danh sách cảnh quá lớn.")
    return validate_saved_plan(json.loads(raw.decode("utf-8-sig")),skills)

def validate_saved_plan(data,skills=None):
    """Validate an already decoded storyboard (also used in planning workspaces)."""
    if (not isinstance(data,dict) or set(data)!={"schemaVersion","skillId","ratio","shots"}
        or type(data["schemaVersion"]) is not int or data["schemaVersion"]!=1
        or data["ratio"] not in RATIOS or not isinstance(data["shots"],list)
        or not 1<=len(data["shots"])<=30):
        raise ValueError("Danh sách cảnh không đúng định dạng Creative Studio Lite v1.")
    skill=next((x for x in (load_skills() if skills is None else skills) if x["id"]==data["skillId"]),None)
    if skill is None:
        raise ValueError("Skill trong danh sách cảnh không được hỗ trợ.")
    rows=[]
    for i,shot in enumerate(data["shots"],1):
        if not isinstance(shot,dict) or type(shot.get("shot")) is not int or shot["shot"]!=i:
            raise ValueError(f"Số thứ tự cảnh {i} không hợp lệ.")
        rows.append({k:v for k,v in shot.items() if k!="shot"})
    return validate_plan({"shots":rows},len(rows),data["ratio"],skill["id"]),skill


# A repeated extension is common on Windows when Explorer hides known extensions.
_NUMBERED_VIDEO=re.compile(r"shot-(\d{1,3})(\.mp4|\.mov|\.webm|\.mkv)(?:\.?\2)?",re.I)

def scan_scene_clips(directory,count):
    """Read only numbered filenames. Keep incomplete/conflicting rows for progress."""
    if type(count) is not int or not 1<=count<=30:
        raise ValueError("Số cảnh phải từ 1 đến 30.")
    folder=Path(directory).expanduser().resolve(strict=True)
    if not folder.is_dir():raise ValueError("Chọn thư mục clip.")
    rows={i:{"files":[],"invalid":[]} for i in range(1,count+1)}
    extra=[];invalid_extra=[]
    for path in sorted(folder.iterdir(),key=lambda p:(p.name.casefold(),p.name)):
        match=_NUMBERED_VIDEO.fullmatch(path.name)
        if not match:continue
        number=int(match[1])
        try:valid=not path.is_symlink() and path.is_file() and path.stat().st_size>0
        except OSError:valid=False
        if number not in rows:
            extra.append(path)
            if not valid:invalid_extra.append(path)
        else:rows[number]["files" if valid else "invalid"].append(path)
    return {"folder":folder,"rows":rows,"extra":extra,"invalidExtra":invalid_extra}


def scene_file_status(row):
    if row["invalid"]:return "invalid"
    if len(row["files"])>1:return "duplicate"
    if len(row["files"])==1:return "present"
    return "missing"


def find_scene_clips(directory,count):
    """Match scene numbers exactly; never guess, rename or silently skip a scene."""
    result=scan_scene_clips(directory,count);rows=result["rows"]
    invalid=[p for row in rows.values() for p in row["invalid"]]+result["invalidExtra"]
    if invalid:raise ValueError(f"Tệp cảnh không hợp lệ: {invalid[0].name}")
    missing=[i for i,row in rows.items() if scene_file_status(row)=="missing"]
    duplicates=[i for i,row in rows.items() if scene_file_status(row)=="duplicate"]
    extra={int(_NUMBERED_VIDEO.fullmatch(p.name)[1]) for p in result["extra"]}
    issues=[]
    for label,values in (("Thiếu cảnh",missing),("Trùng cảnh",duplicates),("Cảnh ngoài danh sách",extra)):
        if values:issues.append(label+": "+", ".join(map(str,sorted(values))))
    if issues:raise ValueError("; ".join(issues)+". Không nhập bộ clip chưa khớp.")
    return [rows[i]["files"][0] for i in range(1,count+1)]


def prompt_pack(plan,skill,*,scene_numbers=None):
    if scene_numbers is not None:
        if not isinstance(scene_numbers,(tuple,list,set)) or not scene_numbers or any(type(i) is not int for i in scene_numbers):
            raise ValueError("Chọn ít nhất một số cảnh hợp lệ.")
        selected=set(scene_numbers)
        if not selected.issubset({shot["shot"] for shot in plan["shots"]}):
            raise ValueError("Số cảnh nằm ngoài danh sách.")
    else:selected=None
    blocks=[]
    for shot in plan["shots"]:
        if selected is not None and shot["shot"] not in selected:continue
        blocks.append(f"=== CẢNH {shot['shot']} | shot-{shot['shot']:03}.mp4 ===\n"
            f"{shot['description']}\n{shot['prompt']}\nMotion: {shot['motionPrompt']}\n"
            f"Characters: {', '.join(shot['characters'])}\nEnvironment: {shot['environment']}\n"
            f"Visual skill: {skill['visual']}\nAspect ratio: {plan['ratio']}. "
            "No spoken dialogue, singing, generated music, text or captions. Maintain supplied character references.")
    return "\n\n".join(blocks)

