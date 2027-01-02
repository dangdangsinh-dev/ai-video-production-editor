"""Portable, user-approved style recipes based on Skill and aggregate sample statistics."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from reference_video import validate_profile

# Stable IDs; labels and generic instructions are deliberately independent of AI providers.
OPTIONS={
    "pace":{
        "calm":("Chậm, có khoảng thở","Use deliberate editing rhythm with breathing room."),
        "balanced":("Vừa phải","Use balanced pacing suited to the scene and story."),
        "energetic":("Nhanh, năng động","Use energetic pacing with purposeful cuts, not an exact reference timeline.")},
    "light":{
        "low":("Trầm, tối có chủ ý","Favor restrained low-key lighting while keeping important details visible."),
        "balanced":("Ánh sáng cân bằng","Favor balanced, readable lighting appropriate to the scene."),
        "bright":("Sáng rõ","Favor clear, bright lighting without losing important detail.")},
    "contrast":{
        "soft":("Tương phản nhẹ","Use a soft tonal separation where appropriate."),
        "medium":("Tương phản vừa","Use moderate tonal separation."),
        "strong":("Tương phản mạnh","Use strong tonal separation without crushing critical detail.")},
    "palette":{
        "neutral":("Trung tính","Favor a coherent neutral palette."),
        "warm":("Thiên ấm","Favor a warm palette where appropriate."),
        "cool":("Thiên lạnh","Favor a cool palette where appropriate.")},
    "color":{
        "muted":("Màu dịu","Favor restrained color intensity."),
        "natural":("Màu tự nhiên","Favor natural, coherent color intensity."),
        "vivid":("Màu đậm","Favor vivid accents while keeping a coherent palette.")},
    "motion":{
        "stable":("Ổn định, tiết chế","Prefer steady or gently motivated camera movement when appropriate."),
        "balanced":("Chuyển động vừa phải","Use motivated camera movement suited to the story."),
        "dynamic":("Năng động","Use purposeful dynamic framing where appropriate; avoid needless shake.")},
    "framing":{
        "story":("Kể chuyện / đa dạng","Choose clear, story-driven compositions and original shot order."),
        "emotion":("Cận cảm xúc","Favor expressive close-ups and legible eyelines when appropriate."),
        "performance":("Trình diễn / sân khấu","Favor readable performer framing and original visual cutaways."),
        "detail":("Chi tiết / minh họa","Favor clear detail shots and stable explanatory framing."),
        "space":("Không gian / toàn cảnh","Favor establishing views and coherent spatial composition.")}
}
# Defaults are authored recommendations for a genre, not claims about the source video.
DEFAULTS={
    "general":("balanced","balanced","medium","neutral","natural","balanced","story"),
    "romance":("calm","balanced","soft","warm","natural","stable","emotion"),
    "music-video":("energetic","balanced","strong","neutral","vivid","dynamic","performance"),
    "social":("energetic","bright","medium","neutral","vivid","dynamic","story"),
    "product":("balanced","bright","medium","neutral","natural","stable","detail"),
    "education":("balanced","bright","soft","neutral","natural","stable","detail"),
    "documentary":("balanced","balanced","medium","neutral","natural","stable","story"),
    "travel":("balanced","bright","medium","neutral","natural","balanced","space"),
    "food":("balanced","bright","medium","warm","natural","stable","detail"),
    "animation":("balanced","balanced","medium","neutral","vivid","balanced","story"),
    "celebration":("balanced","bright","medium","warm","vivid","balanced","story"),
    "news":("balanced","bright","medium","neutral","natural","stable","detail"),
    "property":("calm","bright","soft","neutral","natural","stable","space"),
}


def validate_style(value):
    keys={"schemaVersion","name",*OPTIONS}
    if not isinstance(value,dict) or set(value)!=keys or type(value["schemaVersion"]) is not int or value["schemaVersion"]!=1:
        raise ValueError("Hồ sơ phong cách không đúng định dạng v1.")
    name=value["name"]
    if not isinstance(name,str) or not name.strip() or len(name)>80 or any(ord(c)<32 for c in name):
        raise ValueError("Tên phong cách không hợp lệ (tối đa 80 ký tự).")
    result={"schemaVersion":1,"name":name.strip()}
    for key,options in OPTIONS.items():
        choice=value[key]
        if not isinstance(choice,str) or choice not in options:
            raise ValueError("Lựa chọn phong cách không hợp lệ: "+key)
        result[key]=choice
    return result


def suggest_style(skill_id,reference=None):
    if skill_id not in DEFAULTS:raise ValueError("Skill không hợp lệ.")
    result={"schemaVersion":1,"name":"Phong cách "+skill_id,**dict(zip(OPTIONS,DEFAULTS[skill_id]))}
    if reference is not None:
        p=validate_profile(reference)
        # Sparse samples do not justify a pacing or color suggestion.
        if p["analyzedSeconds"]>=2:
            if p["changeCount"]>0:
                segment=p["medianSegmentSeconds"]
                result["pace"]="energetic" if segment<=2 else "calm" if segment>=5 else "balanced"
            if p["schemaVersion"]==2:
                v=p["visual"]
                bright=v["brightness"];contrast=v["contrast"];chroma=v["chroma"];rb=v["redBlueBalance"]
                result["light"]="low" if bright<.32 else "bright" if bright>.68 else "balanced"
                result["contrast"]="soft" if contrast<.12 else "strong" if contrast>.26 else "medium"
                result["color"]="muted" if chroma<.12 else "vivid" if chroma>.42 else "natural"
                result["palette"]="warm" if rb>.05 else "cool" if rb<-.05 else "neutral"
                # Framing/motion stay Skill defaults. Pixels do not identify a camera move.
    return validate_style(result)


def style_instructions(profile):
    p=validate_style(profile)
    return " ".join(OPTIONS[key][p[key]][1] for key in OPTIONS)


def style_context(profile):
    if profile is None:return ""
    return ("\nPhong cách đã được người dùng duyệt; áp dụng khi thích hợp với từng cảnh, "
            "không ghi đè chi tiết kịch bản cụ thể hoặc tái tạo video mẫu.\n"+style_instructions(profile))


STYLE_PREFIX="Approved visual direction (where appropriate): "


def _known_direction(text):
    """Recognize only complete combinations of the fixed authored instructions."""
    for options in OPTIONS.values():
        match=next((instruction for _,instruction in options.values()
                    if text==instruction or text.startswith(instruction+" ")),None)
        if match is None:return False
        text=text[len(match):].removeprefix(" ")
    return not text


def revise_scene_style(prompt,profile):
    """Replace/remove exact managed direction lines without touching continuity."""
    from character_memory import continuity_base
    base=continuity_base(prompt);tail=prompt[len(base):]
    lines=base.split("\n");result=[];inserted=False
    direction=STYLE_PREFIX+style_instructions(profile) if profile is not None else None
    for line in lines:
        if line.startswith(STYLE_PREFIX.rstrip()):
            if not line.startswith(STYLE_PREFIX) or not _known_direction(line[len(STYLE_PREFIX):]):
                raise ValueError("Dòng phong cách đã chỉnh khác định dạng. Hãy xem lại prompt cảnh trước khi cập nhật.")
            if direction is not None and not inserted:result.append(direction);inserted=True
        else:result.append(line)
    if not "".join(result).strip():
        raise ValueError("Cảnh không có prompt gốc ngoài dòng phong cách.")
    if direction is not None and not inserted:result.append(direction)
    return "\n".join(result)+tail


def revise_style_in_plan(plan,profile):
    """Explicitly replace or remove managed directions, atomically across a plan."""
    from production_planner import validate_saved_plan,validate_plan
    plan,_=validate_saved_plan(plan)
    profile=validate_style(profile) if profile is not None else None
    rows=[]
    for shot in plan["shots"]:
        row={k:v for k,v in shot.items() if k!="shot"}
        try:row["prompt"]=revise_scene_style(row["prompt"],profile)
        except ValueError as error:raise ValueError(f"Cảnh {shot['shot']}: {error}") from None
        rows.append(row)
    return validate_plan({"shots":rows},len(rows),plan["ratio"],plan["skillId"])


def apply_style_to_plan(plan,profile):
    """Add approved direction; no style selection leaves imported prompts intact."""
    if profile is None:return plan
    return revise_style_in_plan(plan,profile)


def load_style(path):
    path=Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower()!=".json" or path.stat().st_size>8192:
        raise ValueError("Chọn hồ sơ phong cách JSON tối đa 8 KB.")
    with path.open("rb") as file:raw=file.read(8193)
    if len(raw)>8192:raise ValueError("Hồ sơ quá lớn.")
    try:return validate_style(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeError,json.JSONDecodeError):raise ValueError("JSON phong cách không hợp lệ.") from None


def save_style(path,profile):
    from creative_studio_lite import publish_exclusive
    path=Path(path).expanduser().absolute()
    if path.suffix.lower()!=".json":raise ValueError("Chọn tên JSON.")
    if path.exists() or path.is_symlink():raise FileExistsError("Chọn tên mới; không ghi đè.")
    content=json.dumps(validate_style(profile),ensure_ascii=False,indent=2)+"\n"
    with tempfile.TemporaryDirectory(prefix=".style-",dir=path.parent) as temp:
        draft=Path(temp)/"style.json";draft.write_text(content,encoding="utf-8")
        publish_exclusive(draft,path)
    return path
