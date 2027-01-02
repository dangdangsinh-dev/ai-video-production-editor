"""Instant, model-free Vietnamese speech timing estimate (not a render gate).

Vietnamese whitespace-separated syllables are a useful but imperfect proxy.
The estimate excludes control tags, adds explicit pauses and approximate cue
lengths, and accounts for per-turn reading speed. No model or internet needed.
"""
from __future__ import annotations
import math
import re
import unicodedata

SYLLABLES_PER_SECOND = 4.2
TAGS = re.compile(r"\[[^\]\r\n]{1,120}\]|<\|emotion_[0-3]\|>", re.I)
PAUSE = re.compile(r"(?:nghỉ|nghi|pause)\s+(\d+(?:[.,]\d+)?)\s*(?:s|giây)?", re.I)
NATIVE_SECONDS = {"cười": .45, "chuckle": .45, "cuoi": .45, "thở dài": .8,
                  "sigh": .8, "tho dai": .8, "hắng giọng": .45, "clear throat": .45,
                  "hang giong": .45}
EFFECT_SECONDS = {"khóc": 1.1, "cry": 1.1, "khoc": 1.1, "ho": .55, "cough": .55,
                  "hít thở": .8, "breath": .8, "hit tho": .8, "nức nở": 1.3, "sob": 1.3,
                  "ngáp": 1., "yawn": 1., "thở gấp": .9, "gasp": .9}

def estimate_speech(text, speed=1.0, pause=0.0):
    """Estimated seconds; fixed pauses/effects are not divided by speech speed."""
    if not isinstance(text, str) or len(text)>16000:
        raise ValueError("Văn bản quá dài.")
    if (type(speed) not in (int,float) or not math.isfinite(speed) or not .75<=speed<=1.25
            or type(pause) not in (int,float) or not math.isfinite(pause) or not 0<=pause<=10):
        raise ValueError("Kiểm tra tốc độ và khoảng nghỉ.")
    native=fixed=0.
    def strip(match):
        nonlocal native,fixed
        tag=match.group(0)
        if tag.startswith("<|"):return " "
        key=unicodedata.normalize("NFC",tag[1:-1].strip()).casefold()
        timing=PAUSE.fullmatch(key)
        if timing:
            val=float(timing[1].replace(",","."))
            if not .1<=val<=10:raise ValueError("Khoảng nghỉ phải từ 0,1–10 giây.")
            fixed+=val;return " "
        if key in NATIVE_SECONDS:native+=NATIVE_SECONDS[key];return " "
        if key in EFFECT_SECONDS:fixed+=EFFECT_SECONDS[key];return " "
        return tag  # unknown markers may be spoken literally
    spoken=TAGS.sub(strip,unicodedata.normalize("NFC",text))
    words=re.findall(r"[^\W_]+",spoken,re.UNICODE)
    # Numbers/acronyms can expand when spoken; this remains a rough estimate.
    units=sum(min(max(len(w),1),8)*.7 if w.isdecimal() else 1 for w in words)
    pauses=sum(.13 if m.group()[0] in ",;:" else .21
               for m in re.finditer(r"[,;:!?…。\.]+",spoken)) if units else 0
    return (units/SYLLABLES_PER_SECOND+pauses+native)/speed+fixed+(pause if units or native or fixed else 0)

def estimate_dialogue(lines):
    return sum(estimate_speech(line["text"],line["speed"],line["pause"]) for line in lines)

def clock_text(seconds, target=None, *, measured=False):
    if not math.isfinite(seconds) or seconds<0:raise ValueError("Thời lượng không hợp lệ.")
    prefix="Đã đo" if measured else "Ước tính"
    label=f"{prefix}: {'≈ ' if not measured else ''}{seconds:.2f} s"
    if target is None:return label
    if not math.isfinite(target) or target<=0:raise ValueError("Mục tiêu phải lớn hơn 0.")
    if not measured and abs(seconds-target)<=.15:
        delta="gần vừa"
    elif measured and abs(seconds-target)<.000001:
        delta="vừa đúng"
    else:
        diff=abs(seconds-target)
        quantity=f"{max(1,math.ceil(diff*1000-1e-8))} ms" if diff<.01 else f"{diff:.2f} s"
        delta=("vượt " if seconds>target else "còn ")+quantity
    return f"{label} / {target:.2f} s · {delta}"

def optional_target(value):
    """Optional manual target, with decimal comma support."""
    value=value.strip().replace(",",".")
    if not value:return None
    target=float(value)
    if not math.isfinite(target) or not .5<=target<=3600:raise ValueError("Mục tiêu 0,5–3600 giây.")
    return target
