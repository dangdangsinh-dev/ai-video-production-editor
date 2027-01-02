"""Standard-library-only client intended for Creative Studio Video.

The caller selects a trusted local Voice AI install. Each request is an isolated
CLI job with a private result JSON; no HTTP port, shell, license, or cloud call.
This adapter is not yet wired into the Video GUI.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

PROTOCOL="creative-studio.voice.local"
MAX_JSON=1024*1024
MAX_AUDIO=256*1024*1024


def digest(path):
    value=hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk:=stream.read(1024*1024):value.update(chunk)
    return value.hexdigest()


def read_json(path):
    with Path(path).open("rb") as f:raw=f.read(MAX_JSON+1)
    if not raw or len(raw)>MAX_JSON:raise ValueError("JSON phản hồi không hợp lệ hoặc quá lớn.")
    data=json.loads(raw.decode("utf-8"))
    if not isinstance(data,dict) or data.get("ok") is not True:raise ValueError("Voice AI chưa trả về kết quả thành công.")
    return data


def checked_voice(key,mode):
    if mode not in ("v3nano","v3turbo") or not isinstance(key,str):raise ValueError("Mã giọng hoặc mô hình không hợp lệ.")
    prefix="preset:"+mode+":"
    if key.startswith(prefix) and 1<=len(key[len(prefix):])<=160 and not any(ord(c)<32 for c in key):
        return ["--voice",key[len(prefix):]]
    if mode=="v3turbo" and re.fullmatch(r"profile:[a-f0-9]{32}",key):
        return ["--profile",key[8:]]
    raise ValueError("Giọng không thuộc mô hình đã chọn.")


def publish_new(source,destination):
    """Exclusive publication, including FAT/exFAT external disks."""
    try:os.link(source,destination)
    except FileExistsError:raise
    except OSError:
        created=False
        try:
            with Path(destination).open("xb") as dst:
                created=True
                with Path(source).open("rb") as src:shutil.copyfileobj(src,dst)
                dst.flush();os.fsync(dst.fileno())
        except BaseException:
            if created:Path(destination).unlink(missing_ok=True)
            raise


class VoiceClient:
    def __init__(self,install_dir,*,python_exe=None,timeout=1800):
        self.install=Path(install_dir).expanduser().resolve(strict=True)
        self.cli=self.install/"voice_cli.py"
        default=self.install/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        self.python=Path(python_exe) if python_exe is not None else default
        if not self.cli.is_file() or not self.python.is_file():
            raise ValueError("Chọn thư mục Voice AI đã cài đặt (có voice_cli.py và Python .venv).")
        self.python=self.python.absolute()
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 1<=timeout<=3600:raise ValueError("Thời gian chờ không hợp lệ.")
        self.timeout=timeout

    def _invoke(self,work,command,args=()):
        result=work/"result.json"
        log=work/"voice.log"
        with log.open("wb") as stream:
            try:completed=subprocess.run([str(self.python),str(self.cli),"--result-file",str(result),command,*map(str,args)],
                    cwd=self.install,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,
                    timeout=self.timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),shell=False)
            except subprocess.TimeoutExpired as ex:raise RuntimeError("Hết thời gian chờ Voice AI.") from ex
        if completed.returncode or not result.is_file():
            with log.open("rb") as stream:
                stream.seek(max(0,log.stat().st_size-1800));detail=stream.read().decode("utf-8","replace")
            raise RuntimeError("Voice AI chưa hoàn thành: "+detail.strip())
        return read_json(result)

    def handshake(self):
        with tempfile.TemporaryDirectory(prefix="cstudio-voice-check-") as dirname:
            response=self._invoke(Path(dirname),"bridge-info")
        if response.get("protocol")!=PROTOCOL or response.get("protocol_version")!=1:
            raise ValueError("Phiên bản giao tiếp Voice AI chưa tương thích.")
        return response

    def catalog(self,mode="v3turbo"):
        if mode not in ("v3nano","v3turbo"):raise ValueError("Chọn Turbo hoặc Nano.")
        self.handshake()
        with tempfile.TemporaryDirectory(prefix="cstudio-voice-catalog-") as dirname:
            response=self._invoke(Path(dirname),"catalog",["--mode",mode])
        if not isinstance(response.get("voices"),list):raise ValueError("Danh mục giọng không hợp lệ.")
        # Keep stable keys; no voice samples or permission transferred.
        rows=[]
        for row in response["voices"]:
            if not isinstance(row,dict):continue
            if row.get("mode")!=mode:continue
            try:checked_voice(row.get("key"),mode)
            except ValueError:continue
            if isinstance(row.get("name"),str):
                rows.append({k:row[k] for k in ("key","name","number","mode","source","gender","region","style") if k in row})
        return rows

    def _render(self,output, command, make_args, export_srt, validator=None):
        if type(export_srt) is not bool:raise ValueError("Chọn tùy chọn xuất phụ đề hợp lệ.")
        output=Path(output).expanduser().absolute()
        if output.suffix.lower() not in (".wav",".mp3") or not output.parent.is_dir():
            raise ValueError("Chọn WAV/MP3 trong thư mục đã có.")
        subtitle=output.with_suffix(".srt") if export_srt else None
        if any(x.exists() or x.is_symlink() for x in (output,subtitle) if x is not None):
            raise FileExistsError("Chọn tên đầu ra mới; không ghi đè.")
        self.handshake()
        with tempfile.TemporaryDirectory(prefix=".cstudio-voice-job-",dir=output.parent) as dirname:
            work=Path(dirname);audio=work/("take"+output.suffix.lower());srt=audio.with_suffix(".srt")
            args=make_args(work)+["--output",str(audio)]+(["--srt"] if export_srt else [])
            receipt=self._invoke(work,command,args)
            if (not audio.is_file() or audio.is_symlink() or not 0<audio.stat().st_size<=MAX_AUDIO or
                receipt.get("output")!=str(audio.absolute()) or receipt.get("sha256")!=digest(audio)):
                raise ValueError("Tệp âm thanh không khớp kết quả xác minh của Voice AI.")
            seconds=receipt.get("seconds")
            if type(seconds) not in (int,float) or not math.isfinite(seconds) or not 0<seconds<=3600:
                raise ValueError("Thời lượng bản thu không hợp lệ.")
            if output.suffix.lower()==".wav":
                with wave.open(str(audio),"rb") as w:
                    if w.getsampwidth()!=2 or w.getnchannels() not in (1,2) or not 8000<=w.getframerate()<=192000 or abs(w.getnframes()/w.getframerate()-seconds)>.03:
                        raise ValueError("WAV không khớp thời lượng.")
            else:
                with audio.open("rb") as f:header=f.read(3)
                if len(header)<3 or not (header==b"ID3" or (header[0]==255 and header[1]&224==224)):
                    raise ValueError("Không đúng định dạng MP3.")
            srt_receipt=receipt.get("srt")
            if subtitle:
                if (not srt.is_file() or srt.is_symlink() or not 0<srt.stat().st_size<=MAX_JSON or not isinstance(srt_receipt,dict)
                    or srt_receipt.get("output")!=str(srt.absolute()) or srt_receipt.get("sha256")!=digest(srt)):
                    raise ValueError("Phụ đề không khớp kết quả xác minh.")
            if validator is not None:validator(receipt,audio,srt if subtitle else None)
            if subtitle:
                publish_new(srt,subtitle)
                stamp=subtitle.stat()
            try:publish_new(audio,output)
            except BaseException:
                if subtitle:
                    try:
                        actual=subtitle.stat()
                        if (actual.st_dev,actual.st_ino,actual.st_size,actual.st_mtime_ns)==(stamp.st_dev,stamp.st_ino,stamp.st_size,stamp.st_mtime_ns):subtitle.unlink()
                    except OSError:pass
                raise
            take={"schema_version":1,"kind":"creative-studio-voice-take","provider":"creative-studio-voice-ai",
                  "output":str(output),"sha256":receipt["sha256"],"seconds":seconds,
                  "sample_rate":receipt.get("sample_rate"),"channels":receipt.get("channels"),"format":output.suffix.lower()[1:]}
            if subtitle:take["srt"]={**srt_receipt,"output":str(subtitle)}
            if isinstance(receipt.get("timeline"),list):take["timeline"]=receipt["timeline"]
            return take

    def synthesize(self,output,*,text,mode,voice_key,speed=1.0,consent=False,export_srt=True):
        if not isinstance(text,str) or not 1<=len(text.strip())<=3000:raise ValueError("Lời thoại cần 1–3000 ký tự.")
        if type(speed) not in (int,float) or not math.isfinite(speed) or not .75<=speed<=1.25:raise ValueError("Tốc độ không hợp lệ.")
        voice=checked_voice(voice_key,mode)
        if voice[0]=="--profile" and consent is not True:raise ValueError("Cần xác nhận quyền sử dụng mẫu giọng.")
        def make(work):
            txt=work/"text.txt";txt.write_text(text,encoding="utf-8")
            return ["--mode",mode,"--text-file",str(txt),"--speed",str(speed),*voice]+(["--consent"] if voice[0]=="--profile" else [])
        return self._render(output,"synthesize",make,export_srt)

    def dialogue(self,output,*,project,consent=False,export_srt=True,validator=None):
        if not isinstance(project,dict):raise ValueError("Cần dự án hội thoại JSON.")
        text=json.dumps(project,ensure_ascii=False,allow_nan=False)
        if len(text.encode("utf-8"))>128*1024:raise ValueError("Dự án quá lớn.")
        # CLI independently verifies every profile and permission.
        def make(work):
            path=work/"dialogue.json";path.write_text(text,encoding="utf-8")
            return ["--project",str(path)]+(["--consent"] if consent is True else [])
        return self._render(output,"dialogue",make,export_srt,validator=validator)
