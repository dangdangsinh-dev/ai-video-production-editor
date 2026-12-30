"""Opt-in connection to the separately installed Vietnamese voice backend."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
import math
import os
import tempfile
import urllib.parse
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:18024"
MAX_JSON = 1024 * 1024
MAX_AUDIO = 32 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(path, *, body=None, timeout=8, limit=MAX_JSON):
    # No system proxy, redirects or user-provided host. Never expose the local
    # service to the network or attach credentials collected from other apps.
    target = urllib.parse.urlsplit(path)
    if target.scheme or target.netloc or target.fragment:
        raise ValueError("Đường dẫn API cục bộ không hợp lệ.")
    if body is None:
        permitted = target.path in ("/api/health", "/api/voices") or target.path.startswith("/api/audio/")
    else:
        permitted = target.path == "/api/tts/synthesize" and not target.query
    if not permitted or (target.query and target.path != "/api/voices"):
        raise ValueError("Cầu nối không hỗ trợ thao tác API này.")
    if target.path.startswith("/api/audio/"):
        _checked_filename(urllib.parse.unquote(target.path[len("/api/audio/"):]))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    payload = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(BASE + path, data=payload,
        headers={"Content-Type": "application/json"} if payload is not None else {},
        method="POST" if payload is not None else "GET")
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Máy chủ giọng nói: HTTP {error.code}. Kiểm tra cấu hình và giấy phép trong phần mềm gốc.") from error
    except (OSError, urllib.error.URLError) as error:
        raise RuntimeError("Không kết nối được. Hãy mở phần mềm giọng nói AI v4.0 trên máy.") from error
    if len(data) > limit:
        raise ValueError("Dữ liệu trả về quá lớn.")
    return data


def _json(path, **kwargs):
    try:
        return json.loads(_request(path, **kwargs))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Máy chủ trả về JSON không hợp lệ.") from error


def health():
    return _json("/api/health", timeout=4)


def list_voices(mode="v3nano"):
    if mode not in ("v3nano", "v3turbo"):
        raise ValueError("Chế độ không hợp lệ.")
    return _json("/api/voices?" + urllib.parse.urlencode({"mode": mode}))


def list_names(result):
    # The supplied OpenAPI does not specify response schemas. A manually typed
    # voice name remains available if a real response uses another structure.
    if isinstance(result, dict):
        result = result.get("voices", result.get("data"))
    if not isinstance(result, list):
        return []
    names = []
    for item in result:
        name = item if isinstance(item, str) else item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and name.strip() and name not in names:
            names.append(name)
    return names


def voice_request(text, voice="Minh Quân", mode="v3nano", format="wav", speed=1.0):
    text = text.strip()
    voice = voice.strip()
    if not text or not voice:
        raise ValueError("Nhập lời thoại và tên giọng.")
    if mode not in ("v3nano", "v3turbo") or format not in ("wav", "mp3"):
        raise ValueError("Chế độ hoặc định dạng không hợp lệ.")
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Tốc độ không hợp lệ.")
    return {"text": text, "voice": voice, "mode": mode, "format": format,
            "speed": speed, "temperature": 0.8, "pitch": 0.0,
            "effect": "none", "bgm_preset": "none"}



@dataclass(frozen=True)
class VoicePreferences:
    voice: str = "Minh Quân"
    mode: str = "v3nano"
    format: str = "wav"
    speed: float = 1.0


def voice_preferences_path(scene=False):
    base = Path(os.environ["LOCALAPPDATA"]) / "CreativeStudioLite" if os.name == "nt" and os.environ.get("LOCALAPPDATA") else Path.home() / ".creative-studio-lite" / "data"
    return base / ("voice-bridge-scene.json" if scene else "voice-bridge-film.json")


def checked_preferences(voice, mode, format, speed):
    if not isinstance(voice, str) or not 1 <= len(voice.strip()) <= 250 or any(ord(c) < 32 for c in voice):
        raise ValueError("Tên giọng không hợp lệ.")
    if type(speed) not in (int, float):
        raise ValueError("Tốc độ không hợp lệ.")
    choice = voice_request("Kiểm tra", voice, mode, format, speed)
    return VoicePreferences(choice["voice"], choice["mode"], choice["format"], float(choice["speed"]))


def load_voice_preferences(path):
    try:
        path = Path(path)
        if path.stat().st_size > 16384:
            raise ValueError("Tệp thiết lập quá lớn.")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != 1:
            raise ValueError("Phiên bản thiết lập không hợp lệ.")
        return checked_preferences(data["voice"], data["mode"], data["format"], data["speed"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return VoicePreferences()


def save_voice_preferences(path, preferences):
    prefs = checked_preferences(preferences.voice, preferences.mode, preferences.format, preferences.speed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".voice-bridge-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"version": 1, "voice": prefs.voice, "mode": prefs.mode, "format": prefs.format,
                       "speed": prefs.speed}, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

def checked_scene_text(text):
    text = text.strip()
    if not text or len(text) > 160 or any(ord(char) < 32 for char in text):
        raise ValueError("Lời thoại theo cảnh cần một dòng, tối đa 160 ký tự.")
    return text


# Names visible in the supplied AI v4.0 UI; no interpretation is performed
# locally except removing these direction wrappers from scene subtitles.
ACTING_STYLES = ("trầm buồn", "hào hứng", "gấp gáp", "độc thoại", "uy nghiêm", "điện thoại", "loa")


def wrap_acting_style(style, text):
    if style not in ACTING_STYLES or not text.strip():
        raise ValueError("Chọn kiểu đọc và bôi đen đoạn lời thoại.")
    # Keep selected text, including surrounding whitespace, intact.
    first=len(text)-len(text.lstrip())
    last=len(text.rstrip())
    return text[:first]+f"[{style}: "+text[first:last]+"]"+text[last:]


def caption_without_style(text):
    # Strip only matched, nonempty known wrappers. Keep literal/unknown brackets
    # and sound cues such as [cười], including those inside a styled segment.
    stack=[]
    remove=set()
    for i, char in enumerate(text):
        if char=="[":
            stack.append(i)
        elif char=="]" and stack:
            start=stack.pop()
            for style in ACTING_STYLES:
                prefix=f"[{style}:"
                if text.startswith(prefix,start):
                    end=start+len(prefix)
                    # Remove exactly one separator introduced by wrap_acting_style.
                    if end<i and text[end]==" ":
                        end+=1
                    if text[end:i].strip():
                        remove.update(range(start,end))
                        remove.add(i)
                    break
    return "".join(char for i,char in enumerate(text) if i not in remove).strip()


@dataclass(frozen=True)
class VoiceTake:
    path: Path
    text: str

    @property
    def caption(self):
        return caption_without_style(self.text)


def create_voice_take(dest, *, scene=False, **options):
    # Keep the exact text that went to the voice engine with the saved take.
    # Editing the text field after generation must not change its subtitles.
    clean = dict(options)
    clean["text"] = checked_scene_text(options["text"]) if scene else options["text"].strip()
    saved = synthesize_to_file(dest, **clean)
    return VoiceTake(saved, clean["text"])


def checked_movie_take(path, music=None):
    """Select an existing, nonempty bridge output without contacting the engine.

    Full stream/duration and mix verification remains in the movie preflight.
    Reject using the same physical file for both narration and background.
    """
    take = Path(path).expanduser().resolve(strict=True)
    if not take.is_file() or take.suffix.lower() not in (".wav", ".mp3"):
        raise ValueError("Chọn bản thu WAV/MP3 đã lưu trên máy.")
    size = take.stat().st_size
    if not 0 < size <= MAX_AUDIO:
        raise ValueError("Bản thu trống hoặc vượt quá giới hạn cầu nối.")
    with take.open("rb") as handle:
        header = handle.read(12)
    if take.suffix.lower() == ".wav":
        valid = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
    else:
        valid = len(header) >= 3 and (header[:3] == b"ID3" or (header[0] == 255 and header[1] & 224 == 224))
    if not valid:
        raise ValueError("Bản thu không có định dạng âm thanh hợp lệ.")
    if music:
        background = Path(music).expanduser().resolve()
        if background == take or (background.is_file() and background.samefile(take)):
            raise ValueError("Bản thu và nhạc nền phải là hai tệp khác nhau.")
    return take


def _checked_filename(name):
    if (not isinstance(name, str) or not name or len(name) > 250
            or any(c in name for c in "/\\%:#?") or any(ord(c) < 32 for c in name)
            or Path(name).suffix.lower() not in (".wav", ".mp3")):
        raise ValueError("Tên tệp âm thanh không hợp lệ.")
    return name


def output_filename(result):
    """Only accept an explicit filename or a URL for the documented endpoint."""
    if isinstance(result, dict):
        for obj in (result, result.get("data")):
            if not isinstance(obj, dict):
                continue
            for key in ("filename", "file_name"):
                if isinstance(obj.get(key), str):
                    return _checked_filename(obj[key])
            url = obj.get("audio_url")
            if isinstance(url, str):
                parsed = urllib.parse.urlsplit(url)
                if (parsed.scheme or parsed.netloc) and (parsed.scheme != "http" or parsed.netloc != "127.0.0.1:18024"):
                    raise ValueError("Từ chối đường dẫn âm thanh ngoài máy.")
                if parsed.query or parsed.fragment or not parsed.path.startswith("/api/audio/"):
                    raise ValueError("Đường dẫn âm thanh không hợp lệ.")
                return _checked_filename(urllib.parse.unquote(parsed.path[len("/api/audio/"):]))
    raise ValueError("Chưa nhận diện được tên tệp từ phản hồi API. Hãy xuất WAV/MP3 trong phần mềm giọng nói, rồi nhập thủ công.")


def synthesize_to_file(dest, **options):
    dest = Path(dest)
    body = voice_request(**options)
    if dest.suffix.lower() != "." + body["format"]:
        raise ValueError("Phần mở rộng của tệp không khớp định dạng đã chọn.")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Chọn tên mới; không ghi đè bản thu.")
    if not dest.parent.is_dir():
        raise ValueError("Thư mục lưu chưa tồn tại.")
    result = _json("/api/tts/synthesize", body=body, timeout=180)
    filename = output_filename(result)
    if Path(filename).suffix.lower() != dest.suffix.lower():
        raise ValueError("Định dạng âm thanh trả về không khớp yêu cầu.")
    data = _request("/api/audio/" + urllib.parse.quote(filename, safe=""), timeout=60, limit=MAX_AUDIO)
    if dest.suffix.lower() == ".wav":
        valid = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    else:
        valid = len(data) >= 3 and (data[:3] == b"ID3" or (data[0] == 255 and data[1] & 224 == 224))
    if not valid:
        raise ValueError("Máy chủ không trả về dữ liệu âm thanh đúng định dạng.")
    # Exclusive publication even if another process creates the name meanwhile.
    created = False
    try:
        with dest.open("xb") as handle:
            created = True
            handle.write(data)
    except BaseException:
        if created:
            dest.unlink(missing_ok=True)
        raise
    return dest

