"""Frame-independent, immutable per-scene captions bound to a local recording.

Store cue content in the edit project (not a mutable external SRT reference).
Only a generated/selected audio file is needed to reopen or render the project.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from assembly_workflow import read_subtitles

MAX_CUES=40
MAX_AUDIO=32*1024*1024


def audio_digest(path):
    path=Path(path)
    before=path.stat()
    if not path.is_file() or not 0<before.st_size<=MAX_AUDIO:
        raise ValueError("Bản thu hội thoại cần tệp hợp lệ, tối đa 32 MB.")
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    after=path.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino,before.st_dev)!=(after.st_size,after.st_mtime_ns,after.st_ino,after.st_dev):
        raise ValueError("Bản thu đổi trong lúc kiểm tra.")
    return h.hexdigest()


@dataclass(frozen=True)
class SceneCue:
    start_ms:int
    end_ms:int
    text:str


@dataclass(frozen=True)
class SceneDialogue:
    audio_sha256:str
    cues:tuple[SceneCue,...]

    def __post_init__(self):
        if not isinstance(self.audio_sha256,str) or not re.fullmatch(r"[a-f0-9]{64}",self.audio_sha256):
            raise ValueError("Thiếu SHA-256 bản thu hội thoại.")
        if not isinstance(self.cues,tuple) or not 1<=len(self.cues)<=MAX_CUES:
            raise ValueError("Hội thoại cần 1–40 mốc phụ đề.")
        previous=0;total=0
        for cue in self.cues:
            if (not isinstance(cue,SceneCue) or type(cue.start_ms) is not int or type(cue.end_ms) is not int
                or not previous<=cue.start_ms<cue.end_ms<=3600000 or not isinstance(cue.text,str)
                or not cue.text.strip() or len(cue.text)>500 or any(ord(c)<32 and c not in "\n\t" for c in cue.text)
                or any(not line.strip() for line in cue.text.splitlines())):
                raise ValueError("Mốc phụ đề cảnh không hợp lệ hoặc chồng lấn.")
            previous=cue.end_ms;total+=len(cue.text)
        if total>6000:raise ValueError("Nội dung phụ đề cảnh quá dài.")

    def __str__(self):
        return "\n".join(c.text for c in self.cues)

    @property
    def end_ms(self):return self.cues[-1].end_ms

    def verify_audio(self,audio):
        if audio_digest(audio)!=self.audio_sha256:
            raise ValueError("Bản thu hội thoại đã đổi; phải tạo/gán lại để giữ phụ đề đúng thời gian.")
        return self

    def check_duration(self,duration_ms,available_ms=None):
        # Cue times originate from rounded PCM boundaries. Allow at most a
        # millisecond of duration rounding, never extend beyond scene capacity.
        if self.end_ms>duration_ms+1 or (available_ms is not None and self.end_ms>available_ms):
            raise ValueError("Phụ đề hội thoại vượt thời lượng bản thu hoặc phần cảnh không chuyển tiếp.")

    def encode(self):
        return {"kind":"scene-dialogue-timed","audioSha256":self.audio_sha256,
                "cues":[{"startMs":x.start_ms,"endMs":x.end_ms,"text":x.text} for x in self.cues]}

    @classmethod
    def decode(cls,value):
        if (not isinstance(value,dict) or set(value)!={"kind","audioSha256","cues"} or value["kind"]!="scene-dialogue-timed"
                or not isinstance(value["cues"],list) or not 1<=len(value["cues"])<=MAX_CUES):
            raise ValueError("Dữ liệu phụ đề hội thoại cảnh không hợp lệ.")
        cues=[]
        for row in value["cues"]:
            if not isinstance(row,dict) or set(row)!={"startMs","endMs","text"}:raise ValueError("Sai cấu trúc mốc phụ đề cảnh.")
            cues.append(SceneCue(row["startMs"],row["endMs"],row["text"]))
        return cls(value["audioSha256"],tuple(cues))


def from_srt(audio,srt):
    from local_voice_source import checked_srt_for_audio
    audio=Path(audio).resolve(strict=True);srt=checked_srt_for_audio(audio,srt)
    normalized,_,intervals=read_subtitles(srt,include_intervals=True)
    blocks=normalized.strip().split("\n\n")
    if len(blocks)!=len(intervals):raise ValueError("Số mốc phụ đề không khớp.")
    return SceneDialogue(audio_digest(audio),tuple(SceneCue(round(start*1000),round(end*1000),"\n".join(block.splitlines()[2:]))
                 for block,(start,end) in zip(blocks,intervals)))
