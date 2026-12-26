"""Local storyboard skills and Ollama adapter; standard library only."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import unicodedata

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

def suggest_skill(idea, skills):
    text=" "+_fold(idea[:50000])+" "
    scores=[(sum(len(_fold(k).split()) for k in s["keywords"] if " "+_fold(k)+" " in text), s["id"]) for s in skills]
    top=max(score for score,_ in scores)
    winners=[id_ for score,id_ in scores if score==top]
    return winners[0] if top and len(winners)==1 else "general"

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

def build_request(idea,count,ratio,skill):
    idea=_text(idea,"Ý tưởng",50000)
    if type(count) is not int or not 1<=count<=30 or ratio not in RATIOS:
        raise ValueError("Số cảnh hoặc tỷ lệ không hợp lệ.")
    return (
        f"Viết đúng {count} cảnh nguyên bản, liên tục, mỗi cảnh khoảng 5–8 giây, tỷ lệ {ratio}. "
        "Mô tả hành động bằng tiếng Việt, prompt hình ảnh và chuyển động bằng tiếng Anh. "
        "Giữ nhất quán tên, ngoại hình, trang phục, bối cảnh. Không tự bịa lời thoại; không tạo tiếng nói, nhạc hoặc phụ đề trong clip. "
        "Chỉ trả về đối tượng JSON có khóa shots là mảng cảnh; mỗi cảnh có description, prompt, motionPrompt, characters, environment.\n"
        f"Kỹ năng: {skill['title']}\n{skill['planning']}\n{skill['visual']}\nÝ tưởng: {idea}"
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

def create_plan(idea,count,ratio,skill,model,cloud_disabled,request=local_request):
    if cloud_disabled is not True:
        raise ValueError("Hãy xác nhận đã tắt Ollama Cloud trước khi gửi ý tưởng.")
    if not _local_name(model):
        raise ValueError("Chỉ nhận mô hình cục bộ.")
    prompt=build_request(idea,count,ratio,skill)
    if model not in list_models(request):
        raise ValueError("Mô hình chưa cài trên máy; không tự tải hoặc chuyển sang cloud.")
    props={key:{"type":"string"} for key in ("description","prompt","motionPrompt","environment")}
    props["characters"]={"type":"array","items":{"type":"string"},"maxItems":20}
    schema={"type":"object","additionalProperties":False,"required":["shots"],"properties":{"shots":{
        "type":"array","minItems":count,"maxItems":count,"items":{"type":"object","additionalProperties":False,
        "required":list(props),"properties":props}}}}
    result=request("/api/chat",{"model":model,"stream":False,"format":schema,"options":{"temperature":0.2,"num_predict":8192},
        "messages":[{"role":"system","content":"You are a storyboard writer. Return only the specified JSON. No tools or external calls."},{"role":"user","content":prompt}]})
    if not isinstance(result,dict) or result.get("done") is not True or result.get("done_reason")=="length" or not isinstance(result.get("message"),dict):
        raise ValueError("Ollama chưa trả đủ danh sách cảnh.")
    content=_text(result["message"].get("content"),"JSON AI",300000)
    try:
        data=json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError("JSON AI không hợp lệ.") from error
    return validate_plan(data,count,ratio,skill["id"])

def prompt_pack(plan,skill):
    blocks=[]
    for shot in plan["shots"]:
        blocks.append(f"=== CẢNH {shot['shot']} | shot-{shot['shot']:03}.mp4 ===\n"
            f"{shot['description']}\n{shot['prompt']}\nMotion: {shot['motionPrompt']}\n"
            f"Characters: {', '.join(shot['characters'])}\nEnvironment: {shot['environment']}\n"
            f"Visual skill: {skill['visual']}\nAspect ratio: {plan['ratio']}. "
            "No spoken dialogue, singing, generated music, text or captions. Maintain supplied character references.")
    return "\n\n".join(blocks)
