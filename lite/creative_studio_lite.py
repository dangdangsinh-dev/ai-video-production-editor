"""Creative Studio Lite: independent, local-only MP4 assembly."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
from typing import Callable

RATIOS = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".mkv"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def natural_key(path: Path):
    tokens = re.split(r"(\d+)", path.name.casefold())
    return tuple((1, int(token)) if token.isdigit() else (0, token) for token in tokens), path.name


def ordered_inputs(files, reverse=False) -> list[Path]:
    paths = [Path(p).expanduser().resolve(strict=True) for p in files]
    if not 1 <= len(paths) <= 30:
        raise ValueError("Chọn từ 1 đến 30 video.")
    names = set()
    for path in paths:
        if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
            raise ValueError(f"Tệp video không được hỗ trợ: {path.name}")
        if path.name.casefold() in names:
            raise ValueError(f"Tên tệp bị trùng: {path.name}")
        names.add(path.name.casefold())
    return sorted(paths, key=natural_key, reverse=reverse)


def executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"Chưa tìm thấy {name}. Cần cài FFmpeg và FFprobe vào PATH.")
    return path


def probe(path: Path, ffprobe: str) -> dict:
    process = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False,
    )
    if process.returncode:
        raise ValueError(f"Không đọc được tệp {path.name}: {process.stderr[-400:]}")
    data = json.loads(process.stdout)
    if not isinstance(data.get("streams"), list):
        raise ValueError(f"Không có thông tin media: {path.name}")
    return data


def run_ffmpeg(ffmpeg, args, cancelled: threading.Event):
    if cancelled.is_set():
        raise RuntimeError("Đã dừng.")
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                              stdout=logs, stderr=logs, shell=False) as process:
            while process.poll() is None:
                if cancelled.wait(0.15):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    raise RuntimeError("Đã dừng.")
            if process.returncode:
                logs.seek(0, os.SEEK_END)
                logs.seek(max(0, logs.tell() - 1500))
                raise RuntimeError("FFmpeg lỗi: " + logs.read().decode("utf-8", "replace"))


def publish_exclusive(source: Path, dest: Path):
    """Do not overwrite a user's existing movie, even if a race occurs."""
    try:
        os.link(source, dest)
    except FileExistsError:
        raise
    except OSError:
        with dest.open("xb") as out:
            try:
                with source.open("rb") as inp:
                    shutil.copyfileobj(inp, out, length=1024 * 1024)
            except BaseException:
                out.close()
                dest.unlink(missing_ok=True)
                raise


def assemble(files, output, ratio="9:16", mute=False, audio=None, reverse=False,
             progress: Callable[[str], None] = print, cancelled: threading.Event | None = None) -> Path:
    cancelled = cancelled or threading.Event()
    clips = ordered_inputs(files, reverse)
    if ratio not in RATIOS:
        raise ValueError("Tỷ lệ không hợp lệ.")
    width, height = RATIOS[ratio]
    dest = Path(output).expanduser().resolve()
    if dest.suffix.lower() != ".mp4" or not dest.parent.is_dir():
        raise ValueError("Chọn thư mục có sẵn và tên kết thúc bằng .mp4.")
    if dest.exists() or dest in clips:
        raise FileExistsError("Tệp xuất đã tồn tại; chọn tên mới để bảo toàn dữ liệu.")
    ffmpeg, ffprobe = executable("ffmpeg"), executable("ffprobe")
    sound = Path(audio).expanduser().resolve(strict=True) if audio else None
    if sound:
        if not sound.is_file() or sound.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError("Chỉ nhận tệp âm thanh đã có trên máy.")
        if not any(s.get("codec_type") == "audio" for s in probe(sound, ffprobe)["streams"]):
            raise ValueError("Tệp không có luồng âm thanh.")
    keep_original = not mute and not sound
    with tempfile.TemporaryDirectory(prefix=".creative-studio-", dir=dest.parent) as temp:
        work = Path(temp)
        for i, clip in enumerate(clips, 1):
            if cancelled.is_set():
                raise RuntimeError("Đã dừng.")
            data = probe(clip, ffprobe)
            streams = data["streams"]
            if not any(s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic") for s in streams):
                raise ValueError(f"Tệp không có video: {clip.name}")
            progress(f"Đang xử lý {i}/{len(clips)}: {clip.name}")
            args = ["-i", clip]
            has_audio = any(s.get("codec_type") == "audio" for s in streams)
            if keep_original and not has_audio:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            args += ["-map", "0:V:0", "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
            if keep_original:
                args += ["-map", "0:a:0" if has_audio else "1:a:0", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-af", "apad", "-shortest"]
            else:
                args += ["-an"]
            args += [work / f"clip-{i:03}.mp4"]
            run_ffmpeg(ffmpeg, args, cancelled)
        manifest = work / "concat.txt"
        manifest.write_text("".join(f"file 'clip-{i:03}.mp4'\n" for i in range(1, len(clips)+1)), encoding="utf-8")
        joined = work / "joined.mp4"
        progress("Đang nối các cảnh…")
        run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "1", "-i", manifest, "-c", "copy", "-movflags", "+faststart", joined], cancelled)
        final = joined
        if sound:
            progress("Đang ghép âm thanh mới…")
            final = work / "final.mp4"
            run_ffmpeg(ffmpeg, ["-i", joined, "-i", sound, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-af", "apad", "-shortest", "-movflags", "+faststart", final], cancelled)
        if cancelled.is_set():
            raise RuntimeError("Đã dừng.")
        info = probe(final, ffprobe)
        if not any(s.get("codec_name") == "h264" and s.get("width") == width and s.get("height") == height for s in info["streams"]):
            raise RuntimeError("Video xuất không đúng định dạng hoặc kích thước.")
        publish_exclusive(final, dest)
    progress("Hoàn thành: " + str(dest))
    return dest


def gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    root = tk.Tk()
    root.title("Creative Studio Lite")
    root.geometry("650x520")
    root.minsize(540, 440)
    panel = ttk.Frame(root, padding=16)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="Dựng phim từ clip có sẵn", font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 12))
    files = []
    audio = tk.StringVar()
    ratio = tk.StringVar(value="9:16")
    mute = tk.BooleanVar(value=True)
    reverse = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Chọn các clip video để bắt đầu.")
    events = queue.Queue()
    cancel = threading.Event()
    worker = None
    controls = []
    listbox = tk.Listbox(panel, height=8)
    listbox.pack(fill="both", expand=True, pady=8)
    def refresh():
        listbox.delete(0, tk.END)
        for p in ordered_inputs(files, reverse.get()) if files else []:
            listbox.insert(tk.END, p.name)
    def choose():
        picked = filedialog.askopenfilenames(filetypes=[("Video", "*.mp4 *.webm *.mov *.mkv")])
        if picked:
            try:
                files[:] = ordered_inputs(picked)
                refresh()
                status.set(f"Đã chọn {len(files)} clip.")
            except (OSError, ValueError) as e:
                messagebox.showerror("Không thể nhập", str(e))
    add = ttk.Button(panel, text="Chọn toàn bộ clip", command=choose)
    add.pack(anchor="w")
    controls.append(add)
    opts = ttk.Frame(panel)
    opts.pack(fill="x", pady=8)
    ttk.Label(opts, text="Tỷ lệ:").pack(side="left")
    sizes = ttk.Combobox(opts, textvariable=ratio, values=list(RATIOS), state="readonly", width=8)
    sizes.pack(side="left", padx=6)
    controls.append(sizes)
    rev = ttk.Checkbutton(opts, text="Thứ tự đảo ngược", variable=reverse, command=refresh)
    rev.pack(side="left", padx=8)
    controls.append(rev)
    mic = ttk.Checkbutton(panel, text="Tắt âm thanh gốc", variable=mute)
    mic.pack(anchor="w")
    controls.append(mic)
    def pick_audio():
        picked = filedialog.askopenfilename(filetypes=[("Âm thanh", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg")])
        if picked:
            audio.set(picked)
    row = ttk.Frame(panel)
    row.pack(fill="x", pady=8)
    sound_button = ttk.Button(row, text="Chọn âm thanh mới", command=pick_audio)
    sound_button.pack(side="left")
    controls.append(sound_button)
    ttk.Label(row, textvariable=audio, width=35).pack(side="left", padx=8)
    clear = ttk.Button(row, text="Bỏ", command=lambda: audio.set(""))
    clear.pack(side="left")
    controls.append(clear)
    ttk.Label(panel, text="Âm thanh mới (nếu chọn) sẽ thay toàn bộ âm thanh gốc.", wraplength=560).pack(anchor="w")
    def start():
        nonlocal worker
        if not files:
            messagebox.showwarning("Chưa có clip", "Hãy chọn clip trước.")
            return
        dest = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4", "*.mp4")], initialfile="Creative-Studio.mp4")
        if not dest:
            return
        if Path(dest).exists():
            messagebox.showwarning("Chọn tên mới", "Không ghi đè video đã có.")
            return
        values = (list(files), dest, ratio.get(), mute.get(), audio.get() or None, reverse.get())
        cancel.clear()
        for item in controls:
            item.configure(state="disabled")
        start_button.configure(state="disabled")
        stop_button.configure(state="normal")
        def task():
            try:
                assembled = assemble(*values, progress=lambda s: events.put(("status", s)), cancelled=cancel)
                events.put(("done", str(assembled)))
            except Exception as e:
                events.put(("error", str(e)))
        worker = threading.Thread(target=task, daemon=True)
        worker.start()
    buttons = ttk.Frame(panel)
    buttons.pack(fill="x", pady=10)
    start_button = ttk.Button(buttons, text="Dựng và xuất MP4", command=start)
    start_button.pack(side="left")
    stop_button = ttk.Button(buttons, text="Dừng", command=cancel.set, state="disabled")
    stop_button.pack(side="left", padx=8)
    ttk.Label(panel, textvariable=status, wraplength=580).pack(anchor="w")
    def poll():
        try:
            while True:
                kind, value = events.get_nowait()
                status.set(value)
                if kind in {"done", "error"}:
                    for item in controls:
                        item.configure(state="readonly" if item is sizes else "normal")
                    start_button.configure(state="normal")
                    stop_button.configure(state="disabled")
                    if kind == "done":
                        messagebox.showinfo("Hoàn thành", value)
                    else:
                        messagebox.showerror("Dừng / lỗi", value)
        except queue.Empty:
            pass
        root.after(100, poll)
    def close():
        if worker and worker.is_alive():
            if not messagebox.askyesno("Đang dựng", "Dừng dựng phim trước khi đóng?"):
                return
            cancel.set()
            status.set("Đang dừng…")
            root.after(200, close_when_stopped)
        else:
            root.destroy()
    def close_when_stopped():
        if worker and worker.is_alive():
            root.after(200, close_when_stopped)
        else:
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, poll)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Creative Studio Lite: dựng MP4 cục bộ")
    parser.add_argument("clips", nargs="*")
    parser.add_argument("--out")
    parser.add_argument("--ratio", choices=RATIOS, default="9:16")
    parser.add_argument("--mute", action="store_true")
    parser.add_argument("--audio")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if args.clips:
        if not args.out:
            parser.error("Cần --out.")
        assemble(args.clips, args.out, args.ratio, args.mute, args.audio, args.reverse)
    else:
        gui()
