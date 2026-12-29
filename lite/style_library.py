"""Local library of small, explicitly saved style recipes and aggregate evidence."""
from __future__ import annotations

import json
from collections import Counter
import re
import statistics
import tempfile
import uuid
from pathlib import Path
from reference_video import validate_profile
from style_profiles import DEFAULTS, OPTIONS, suggest_style, validate_style

MAX_REFERENCES=12
MAX_ENTRIES=100
MAX_BYTES=32768
ENTRY_NAME=re.compile(r"[0-9a-f]{32}\.json")


def library_folder():
    from creative_studio_lite import voice_library_path
    return voice_library_path().parent/"styles"


def normalize_references(values):
    if not isinstance(values,(list,tuple)) or len(values)>MAX_REFERENCES:
        raise ValueError(f"Tối đa {MAX_REFERENCES} hồ sơ mẫu.")
    result=[]
    for value in values:
        item=validate_profile(value)
        if item not in result:result.append(item)
    return result


def suggest_from_references(skill_id,references,name=None):
    """Equal weight per distinct aggregate profile; never invent a composite timeline."""
    result=suggest_style(skill_id)
    useful=[p for p in normalize_references(references) if p["analyzedSeconds"]>=2]
    intervals=[p["medianSegmentSeconds"] for p in useful if p["changeCount"]>0]
    if intervals:
        segment=statistics.median(intervals)
        result["pace"]="energetic" if segment<=2 else "calm" if segment>=5 else "balanced"
    visual=[p["visual"] for p in useful if p["schemaVersion"]==2]
    if visual:
        bright,contrast,chroma,rb=(statistics.median(v[k] for v in visual) for k in ("brightness","contrast","chroma","redBlueBalance"))
        result.update(light="low" if bright<.32 else "bright" if bright>.68 else "balanced",
            contrast="soft" if contrast<.12 else "strong" if contrast>.26 else "medium",
            color="muted" if chroma<.12 else "vivid" if chroma>.42 else "natural",
            palette="warm" if rb>.05 else "cool" if rb<-.05 else "neutral")
    if name is not None:result["name"]=name
    return validate_style(result)


REFERENCE_FIELDS=("pace","light","contrast","palette","color")


def reference_agreement(skill_id,references,current=None,name=None):
    """Explain agreement across distinct, sufficiently sampled reference profiles.

    With multiple useful profiles, only a strict majority of at least two
    measured votes may replace a draft choice. A lone useful reference is
    explicitly labeled as single-sample guidance, not learned consensus.
    """
    base=suggest_style(skill_id)
    draft=validate_style(current) if current is not None else base
    result=dict(draft)
    if name is not None:result["name"]=name
    useful=[p for p in normalize_references(references) if p["analyzedSeconds"]>=2]
    votes={key:Counter() for key in REFERENCE_FIELDS}
    for p in useful:
        measured=suggest_style(skill_id,p)
        if p["changeCount"]>0:votes["pace"][measured["pace"]]+=1
        if p["schemaVersion"]==2:
            for key in REFERENCE_FIELDS[1:]:votes[key][measured[key]]+=1
    evidence={}
    for key in REFERENCE_FIELDS:
        counts=votes[key];total=sum(counts.values())
        reason="none" if not total else "insufficient" if total==1 else "mixed"
        chosen=None
        if total:
            winner,count=counts.most_common(1)[0]
            if len(useful)==1:
                chosen=winner;reason="single"
            elif count>=2 and count*2>total:
                chosen=winner;reason="majority"
        if chosen is not None:result[key]=chosen
        evidence[key]={"votes":dict(counts),"total":total,"selected":chosen,"reason":reason}
    return {"style":validate_style(result),"useful":len(useful),"fields":evidence}


def validate_entry(value):
    keys={"schemaVersion","skillId","style","references"}
    if (not isinstance(value,dict) or set(value)!=keys or type(value["schemaVersion"]) is not int
            or value["schemaVersion"]!=1 or not isinstance(value["skillId"],str) or value["skillId"] not in DEFAULTS
            or not isinstance(value["references"],list)):
        raise ValueError("Mẫu thư viện không đúng định dạng.")
    return {"schemaVersion":1,"skillId":value["skillId"],"style":validate_style(value["style"]),
            "references":normalize_references(value["references"])}


def learned_reference_style(entries,target_skill,reference=None,current=None):
    """Offer measured agreement from distinct saved profiles of this exact Skill.

    Keep at most MAX_REFERENCES profiles, prioritizing the current reference
    and then longer historical samples. Never pool source media or other Skills.
    """
    if not isinstance(target_skill,str) or target_skill not in DEFAULTS:
        raise ValueError("Skill đích không hợp lệ.")
    base=suggest_style(target_skill,reference)
    draft=validate_style(current) if current is not None else base
    if not isinstance(entries,dict) or len(entries)>MAX_ENTRIES:
        raise ValueError("Thư viện không hợp lệ.")

    def useful(p):
        return p["analyzedSeconds"]>=2 and (p["schemaVersion"]==2 or p["changeCount"]>0)

    def identity(p):
        # Numeric equality also deduplicates equivalent JSON integer/float values.
        return (p["schemaVersion"],p["analyzedSeconds"],p["changeCount"],p["medianSegmentSeconds"],
                tuple(sorted(p.get("visual",{}).items())))

    historical={}
    for raw in entries.values():
        entry=validate_entry(raw)
        if entry["skillId"]==target_skill:
            for p in entry["references"]:
                if useful(p):historical.setdefault(identity(p),p)
    if not historical:return None
    active=validate_profile(reference) if reference is not None else None
    selected=[]
    pooled=dict(historical)
    if active is not None and useful(active):
        selected.append(active)
        pooled[identity(active)]=active
    current_included=bool(selected)
    others=sorted((p for key,p in pooled.items() if not selected or key!=identity(selected[0])),
                  key=lambda p:(-p["analyzedSeconds"],repr(identity(p))))
    selected.extend(others[:MAX_REFERENCES-len(selected)])
    if len(selected)<2:return None
    result=reference_agreement(target_skill,selected,current=draft,name="Học từ video "+target_skill)
    if not any(field["reason"]=="majority" for field in result["fields"].values()):return None
    return {"style":result["style"],"references":selected,"total":len(pooled),"used":len(selected),
            "historical":len(historical),"fields":result["fields"],"current_included":current_included}


def planning_style_proposal(entries,skill_id,reference=None,current=None,current_origin=None):
    """Project-only, measured proposal; never change the library or source selection.

    A compatible approved style is the baseline. Only measured fields may
    change; if the history cannot establish a majority, use the active sample
    alone, explicitly labeled as single-sample guidance. Do not select a lone
    historical file or use evidence belonging to a different Skill.
    """
    base=current if current is not None and current_origin in (None,"general",skill_id) else None
    baseline=validate_style(base) if base is not None else suggest_style(skill_id)
    active=validate_profile(reference) if reference is not None else None
    learned=learned_reference_style(entries,skill_id,active,baseline)
    if learned is not None:
        measured={key:field for key,field in learned["fields"].items() if field["reason"]=="majority"}
        return {"style":learned["style"],"references":learned["references"],"skill":skill_id,
                "mode":"majority","fields":measured,"used":learned["used"],"total":learned["total"],
                "current_included":learned["current_included"],"keeps_baseline":base is not None}
    if active is not None:
        single=reference_agreement(skill_id,[active],baseline,name="Video tham khảo "+skill_id)
        measured={key:field for key,field in single["fields"].items() if field["reason"]=="single"}
        if measured:
            return {"style":single["style"],"references":[active],"skill":skill_id,
                    "mode":"single","fields":measured,"used":1,"total":1,
                    "current_included":True,"keeps_baseline":base is not None}
    raise ValueError("Cần video tham khảo đủ mẫu hoặc ít nhất hai hồ sơ cùng Skill có đặc điểm đồng thuận.")


def planning_style_preview(proposal):
    """Explain final options and distinguish measured guidance from defaults."""
    labels=dict(zip(OPTIONS,("Nhịp dựng","Ánh sáng","Tương phản","Tông màu","Độ rực","Máy quay","Bố cục")))
    if proposal["mode"]=="majority":
        source=f"{proposal['used']}/{proposal['total']} hồ sơ khác biệt cùng Skill"
        if proposal["current_included"]:source+=" (có mẫu hiện tại)"
    else:source="Một video hiện tại; chưa có đồng thuận nhiều mẫu"
    profile=proposal["style"]
    lines=[source]
    for key,options in OPTIONS.items():
        field=proposal["fields"].get(key)
        evidence=(f"{field['votes'][field['selected']]}/{field['total']} đồng thuận" if proposal["mode"]=="majority" else "một mẫu") if field else (
            "giữ thiết lập đã duyệt" if proposal["keeps_baseline"] else "gợi ý Skill")
        lines.append(f"{labels[key]}: {options[profile[key]][0]} ({evidence})")
    return "\n".join(lines)


def rank_styles(entries,target_skill,reference=None):
    """Rank existing approved recipes, not source videos; no mutation or AI calls.

    Exact Skill takes priority, then general, then other Skills for manual browsing.
    Only sampled pacing/color categories may be credited as reference matches.
    """
    if not isinstance(target_skill,str) or target_skill not in DEFAULTS:
        raise ValueError("Skill đích không hợp lệ.")
    if not isinstance(entries,dict) or len(entries)>MAX_ENTRIES:
        raise ValueError("Thư viện không hợp lệ.")
    baseline=suggest_style(target_skill)
    measured=[]
    if reference is not None:
        p=validate_profile(reference)
        if p["analyzedSeconds"]>=2:
            if p["changeCount"]>0:measured.append("pace")
            if p["schemaVersion"]==2:measured.extend(("light","contrast","palette","color"))
    desired=suggest_style(target_skill,reference)
    ranked=[]
    for entry_id,raw in entries.items():
        entry=validate_entry(raw);style=entry["style"];origin=entry["skillId"]
        tier=0 if origin==target_skill else 1 if origin=="general" else 2
        matched=sum(style[k]==desired[k] for k in measured)
        defaults=sum(style[k]==baseline[k] for k in OPTIONS)
        reason=("Cùng Skill" if tier==0 else "Mẫu tổng quát" if tier==1 else "Skill khác")
        if measured:
            reason+=f" · {matched}/{len(measured)} đặc điểm nhịp/màu hợp mẫu hiện tại"
        else:
            reason+=f" · {defaults}/{len(OPTIONS)} lựa chọn hợp gợi ý Skill"
        reason+=f" · {len(entry['references'])} hồ sơ đã lưu"
        ranked.append(((tier,-matched,-defaults,style["name"].casefold(),entry_id),
                       {"id":entry_id,"recommended":tier<2,"reason":reason}))
    return [item for _,item in sorted(ranked,key=lambda pair:pair[0])]


def consensus_style(entries,target_skill,reference=None):
    """Summarize distinct saved recipes of the same Skill, not film outcomes.

    Renaming or repeatedly saving an identical direction does not add a vote.
    Only fields supported by a strict majority of at least two distinct recipes
    override the current Skill/reference suggestion. No source evidence is
    attached to the synthesized recipe.
    """
    if not isinstance(target_skill,str) or target_skill not in DEFAULTS:
        raise ValueError("Skill đích không hợp lệ.")
    if not isinstance(entries,dict) or len(entries)>MAX_ENTRIES:
        raise ValueError("Thư viện không hợp lệ.")
    result=suggest_style(target_skill,reference)
    recipes=set()
    for raw in entries.values():
        entry=validate_entry(raw)
        if entry["skillId"]==target_skill:
            recipes.add(tuple(entry["style"][k] for k in OPTIONS))
    total=len(recipes)
    if total<2:return None
    agreed={}
    for i,key in enumerate(OPTIONS):
        counts=Counter(recipe[i] for recipe in recipes)
        choice,votes=counts.most_common(1)[0]
        if votes>=2 and votes*2>total:
            result[key]=choice;agreed[key]=votes
    if not agreed:return None
    result["name"]="Tổng hợp phong cách "+target_skill
    return {"style":validate_style(result),"distinct":total,"agreed":agreed}


def load_entry(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:
        raise ValueError("Mẫu thư viện không hợp lệ.")
    with path.open("rb") as file:raw=file.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Mẫu thư viện quá lớn.")
    try:return validate_entry(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeError,json.JSONDecodeError):raise ValueError("Mẫu thư viện bị lỗi.") from None


def entry_paths(folder):
    folder=Path(folder)
    if not folder.exists():return []
    if not folder.is_dir():raise ValueError("Thư mục phong cách không hợp lệ.")
    found=[]
    for path in folder.iterdir():
        if ENTRY_NAME.fullmatch(path.name):
            found.append(path)
            if len(found)>MAX_ENTRIES:raise ValueError("Thư viện vượt giới hạn 100 mẫu; giữ nguyên dữ liệu.")
    return sorted(found)


def list_entries(folder):
    result={};invalid=0
    for path in entry_paths(folder):
        try:result[path.stem]=load_entry(path)
        except (ValueError,OSError):invalid+=1
    return result,invalid


def save_entry(folder,skill_id,style,references):
    from creative_studio_lite import publish_exclusive
    value=validate_entry({"schemaVersion":1,"skillId":skill_id,"style":style,"references":list(references)})
    folder=Path(folder)
    if len(entry_paths(folder))>=MAX_ENTRIES:raise ValueError("Thư viện đã đủ 100 mẫu.")
    folder.mkdir(parents=True,exist_ok=True)
    dest=folder/(uuid.uuid4().hex+".json")
    with tempfile.TemporaryDirectory(prefix=".style-",dir=folder) as temp:
        draft=Path(temp)/"entry.json"
        draft.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        publish_exclusive(draft,dest)
    return dest.stem


def delete_entry(folder,entry_id,expected):
    """Delete only the specifically selected, unchanged library file."""
    if not isinstance(entry_id,str) or not ENTRY_NAME.fullmatch(entry_id+".json"):
        raise ValueError("Mã mẫu không hợp lệ.")
    path=Path(folder)/(entry_id+".json")
    if load_entry(path)!=validate_entry(expected):raise ValueError("Mẫu đã thay đổi. Hãy mở lại thư viện.")
    path.unlink()
