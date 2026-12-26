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
from assembly_workflow import parse_command, read_subtitles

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


def run_ffmpeg(ffmpeg, args, cancelled: threading.Event, cwd=None):
    if cancelled.is_set():
        raise RuntimeError("Đã dừng.")
    with tempfile.TemporaryFile() as logs:
        with subprocess.Popen([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                              stdout=logs, stderr=logs, shell=False, cwd=cwd) as process:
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
             progress: Callable[[str], None] = print, cancelled: threading.Event | None = None, subtitles=None) -> Path:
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
    caption_data=read_subtitles(subtitles) if subtitles else None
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
        if caption_data:
            caption_text,caption_end=caption_data
            video_info=probe(final,ffprobe)
            video=next(s for s in video_info["streams"] if s.get("codec_type")=="video")
            duration=float(video.get("duration") or video_info["format"]["duration"])
            if caption_end>duration+0.15:
                raise ValueError("Phụ đề dài hơn video. Hãy chỉnh mốc thời gian SRT trước khi xuất.")
            (work/"captions.srt").write_text(caption_text,encoding="utf-8")
            rendered=work/"captioned.mp4"
            progress("Đang chèn phụ đề SRT…")
            # Controlled relative filename avoids FFmpeg filter escaping and Windows drive-letter issues.
            filter_="subtitles=captions.srt:force_style='FontName=Arial,FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=28,MarginL=20,MarginR=20,WrapStyle=0'"
            run_ffmpeg(ffmpeg,["-i",final,"-map","0:v:0","-map","0:a:0?","-vf",filter_,"-c:v","libx264","-preset","veryfast","-crf","20","-c:a","copy","-movflags","+faststart",rendered],cancelled,cwd=work)
            final=rendered
        if cancelled.is_set():
            raise RuntimeError("Đã dừng.")
        info = probe(final, ffprobe)
        if not any(s.get("codec_name") == "h264" and s.get("width") == width and s.get("height") == height for s in info["streams"]):
            raise RuntimeError("Video xuất không đúng định dạng hoặc kích thước.")
        publish_exclusive(final, dest)
    progress("Hoàn thành: " + str(dest))
    return dest


# Shared, high-contrast palette. Text and status labels never rely on colour alone.
UI_COLORS = {
    "bg": "#0B1220", "panel": "#142235", "field": "#0D1726", "text": "#F4F7FC",
    "muted": "#B9C9DD", "border": "#74869D", "primary": "#67E8F9",
    "primary_hover": "#A5F3FC", "primary_text": "#071B24",
    "secondary": "#293B52", "secondary_hover": "#3A506D",
    "selection": "#155E75", "success": "#86EFAC", "warning": "#FDE68A",
    "error": "#FCA5A5", "stop_text": "#2B0D12", "disabled": "#29364A",
    "disabled_text": "#BBC9DC",
}


def contrast_ratio(first: str, second: str) -> float:
    def luminance(color):
        channels = [int(color[i:i+2], 16)/255 for i in (1, 3, 5)]
        channels = [x/12.92 if x <= 0.04045 else ((x+0.055)/1.055)**2.4 for x in channels]
        return sum(a*b for a,b in zip(channels, (0.2126, 0.7152, 0.0722)))
    a,b=sorted((luminance(first), luminance(second)))
    return (b+0.05)/(a+0.05)


def configure_dark_theme(root, ttk):
    c=UI_COLORS
    root.configure(background=c["bg"])
    root.option_add("*Font", ("Segoe UI", 11))
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 11), background=c["bg"], foreground=c["text"])
    style.configure("TFrame", background=c["bg"])
    style.configure("Panel.TFrame", background=c["panel"])
    style.configure("TLabel", background=c["bg"], foreground=c["text"])
    style.configure("Muted.TLabel", foreground=c["muted"])
    style.configure("Heading.TLabel", font=("Segoe UI", 18, "bold"))
    style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"))
    style.configure("TButton", background=c["secondary"], foreground=c["text"], bordercolor=c["border"],
                    lightcolor=c["secondary"], darkcolor=c["secondary"], padding=(12, 8), relief="flat")
    style.map("TButton", background=[("disabled",c["disabled"]),("active",c["secondary_hover"])],
              foreground=[("disabled",c["disabled_text"])], bordercolor=[("focus",c["primary"])])
    style.configure("Primary.TButton", background=c["primary"], foreground=c["primary_text"],
                    lightcolor=c["primary"], darkcolor=c["primary"], bordercolor=c["primary"], font=("Segoe UI",12,"bold"))
    style.map("Primary.TButton", background=[("disabled",c["disabled"]),("active",c["primary_hover"])],
              foreground=[("disabled",c["disabled_text"]),("!disabled",c["primary_text"])],
              bordercolor=[("focus",c["text"])])
    style.configure("Stop.TButton", background=c["error"], foreground=c["stop_text"],
                    lightcolor=c["error"], darkcolor=c["error"], bordercolor=c["error"])
    style.map("Stop.TButton", background=[("disabled",c["disabled"]),("active","#FECACA")],
              foreground=[("disabled",c["disabled_text"]),("!disabled",c["stop_text"])],
              bordercolor=[("focus",c["text"])])
    style.configure("TCheckbutton", background=c["bg"], foreground=c["text"], indicatorcolor=c["field"],
                    bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"], padding=4)
    style.map("TCheckbutton", background=[("active",c["panel"])],
              foreground=[("disabled",c["disabled_text"])],
              indicatorcolor=[("selected",c["selection"]),("!selected",c["field"])])
    style.configure("TCombobox", fieldbackground=c["field"], background=c["secondary"],
                    foreground=c["text"], arrowcolor=c["text"], bordercolor=c["border"], padding=6)
    style.map("TCombobox", fieldbackground=[("readonly",c["field"]),("disabled",c["disabled"])],
              foreground=[("readonly",c["text"]),("disabled",c["disabled_text"])],
              selectbackground=[("readonly",c["selection"])], selectforeground=[("readonly",c["text"])])
    root.option_add("*TCombobox*Listbox.background",c["field"])
    root.option_add("*TCombobox*Listbox.foreground",c["text"])
    root.option_add("*TCombobox*Listbox.selectBackground",c["selection"])
    root.option_add("*TCombobox*Listbox.selectForeground",c["text"])
    style.configure("TScrollbar", background=c["secondary"], troughcolor=c["field"], bordercolor=c["border"],
                    arrowcolor=c["text"], lightcolor=c["secondary"], darkcolor=c["secondary"])
    style.configure("Status.TLabel", background=c["panel"], foreground=c["text"], padding=10, anchor="w")
    for key in ("success","warning","error"):
        style.configure(key.capitalize()+".Status.TLabel", background=c["panel"], foreground=c[key], padding=10, anchor="w")
    return style


def gui(smoke=False):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    root = tk.Tk()
    root.title("Creative Studio Lite")
    root.geometry("800x710")
    root.minsize(650, 625)
    configure_dark_theme(root, ttk)
    panel = ttk.Frame(root, padding=16)
    panel.pack(fill="both", expand=True)
    header=ttk.Frame(panel)
    header.pack(fill="x",pady=(0,12))
    ttk.Label(header,text="Dựng phim từ clip có sẵn",style="Heading.TLabel").pack(side="left")
    def planner():
        try:
            from planner_gui import open_planner
            open_planner(root,UI_COLORS,ratio.get())
        except Exception as error:
            messagebox.showerror("Không mở được AI lập cảnh",str(error),parent=root)
    planner_button=ttk.Button(header,text="AI lập cảnh",command=planner)
    planner_button.pack(side="right")
    files = []
    audio = tk.StringVar()
    subtitle_path=tk.StringVar()
    ratio = tk.StringVar(value="9:16")
    mute = tk.BooleanVar(value=True)
    reverse = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Chọn các clip video để bắt đầu.")
    events = queue.Queue()
    cancel = threading.Event()
    worker = None
    controls = [planner_button]
    list_heading = tk.StringVar(value="Video (0)")
    ttk.Label(panel,textvariable=list_heading,style="Section.TLabel").pack(anchor="w")
    list_frame = ttk.Frame(panel)
    list_frame.pack(fill="both",expand=True,pady=(8,10))
    c=UI_COLORS
    listbox=tk.Listbox(list_frame,height=8,bg=c["field"],fg=c["text"],selectbackground=c["selection"],
                      selectforeground=c["text"],highlightbackground=c["border"],highlightcolor=c["primary"],
                      highlightthickness=1,borderwidth=0,activestyle="dotbox",font=("Segoe UI",11))
    scrollbar=ttk.Scrollbar(list_frame,orient="vertical",command=listbox.yview)
    listbox.configure(yscrollcommand=scrollbar.set)
    listbox.pack(side="left",fill="both",expand=True)
    scrollbar.pack(side="right",fill="y")
    def refresh():
        listbox.delete(0, tk.END)
        for p in ordered_inputs(files, reverse.get()) if files else []:
            listbox.insert(tk.END, p.name)
        list_heading.set(f"Video ({len(files)})")
    def choose():
        picked = filedialog.askopenfilenames(filetypes=[("Video", "*.mp4 *.webm *.mov *.mkv")])
        if picked:
            try:
                files[:] = ordered_inputs(picked)
                refresh()
                set_status(f"Đã chọn {len(files)} clip.", "success")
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
    ttk.Label(panel, text="Âm thanh mới (nếu chọn) sẽ thay toàn bộ âm thanh gốc.", style="Muted.TLabel", wraplength=560).pack(anchor="w")
    subtitle_row=ttk.Frame(panel);subtitle_row.pack(fill="x",pady=(8,0))
    def pick_subtitles():
        picked=filedialog.askopenfilename(filetypes=[("Phụ đề SRT","*.srt")])
        if picked:
            try:read_subtitles(picked);subtitle_path.set(picked)
            except Exception as error:messagebox.showerror("Phụ đề không hợp lệ",str(error))
    sub_button=ttk.Button(subtitle_row,text="Chọn phụ đề SRT",command=pick_subtitles);sub_button.pack(side="left")
    ttk.Label(subtitle_row,textvariable=subtitle_path,width=35).pack(side="left",padx=8)
    sub_clear=ttk.Button(subtitle_row,text="Bỏ",command=lambda:subtitle_path.set(""));sub_clear.pack(side="left")
    controls.extend([sub_button,sub_clear])
    def start(plan=None):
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
        values=(list(files),dest,plan.ratio if plan else ratio.get(),plan.mute if plan else mute.get(),
                (audio.get() or None) if not plan or plan.use_audio else None,plan.reverse if plan else reverse.get())
        captions=(subtitle_path.get() or None) if not plan or plan.use_subtitles else None
        cancel.clear()
        for item in controls:
            item.configure(state="disabled")
        start_button.configure(state="disabled")
        stop_button.configure(state="normal")
        def task():
            try:
                assembled = assemble(*values, progress=lambda s: events.put(("status", s)), cancelled=cancel,subtitles=captions)
                events.put(("done", str(assembled)))
            except Exception as e:
                events.put(("error", str(e)))
        worker = threading.Thread(target=task, daemon=True)
        worker.start()
    buttons = ttk.Frame(panel)
    buttons.pack(fill="x", pady=10)
    start_button = ttk.Button(buttons, text="Dựng và xuất MP4", command=start, style="Primary.TButton")
    start_button.pack(side="left")
    def command_dialog():
        from tkinter import simpledialog
        if not files:
            messagebox.showwarning("Chưa có clip","Chọn clip trước.");return
        command=simpledialog.askstring("Dựng theo lệnh","Dựng/ghép N clip theo tên; tắt/giữ âm thanh gốc; tỷ lệ 9:16; chèn phụ đề; xuất MP4.\nChỉ hỗ trợ các thao tác dựng cục bộ đã nêu.",
            initialvalue=f"Dựng {len(files)} clip theo tên; tắt âm thanh gốc; tỷ lệ {ratio.get()}; xuất MP4",parent=root)
        if command is None:return
        try:
            plan=parse_command(command,len(files),ratio.get(),mute.get(),reverse.get(),bool(audio.get()),bool(subtitle_path.get()))
            names="\n".join(p.name for p in ordered_inputs(files,plan.reverse))
            description=f"{plan.count} clip · {plan.ratio}\nÂm thanh: "+("Thay bằng tệp mới" if plan.use_audio else "Tắt" if plan.mute else "Giữ gốc")+"\nPhụ đề: "+("SRT đã chọn" if plan.use_subtitles else "Không")+"\n\n"+names
            if messagebox.askyesno("Xác nhận kế hoạch dựng",description,parent=root):start(plan)
        except Exception as error:messagebox.showerror("Không thực hiện lệnh",str(error),parent=root)
    command_button=ttk.Button(buttons,text="Dựng theo lệnh",command=command_dialog)
    command_button.pack(side="left",padx=8);controls.append(command_button)
    stop_button = ttk.Button(buttons, text="Dừng", command=cancel.set, state="disabled", style="Stop.TButton")
    stop_button.pack(side="left", padx=8)
    status_label=ttk.Label(panel,textvariable=status,style="Status.TLabel",wraplength=560)
    status_label.pack(fill="x")
    def set_status(value, kind="normal"):
        status.set(value)
        status_label.configure(style="Status.TLabel" if kind=="normal" else kind.capitalize()+".Status.TLabel")
    panel.bind("<Configure>",lambda e:status_label.configure(wraplength=max(200,e.width-28)))
    def poll():
        try:
            while True:
                kind, value = events.get_nowait()
                set_status(("Hoàn thành: " if kind=="done" else "Lỗi / dừng: " if kind=="error" else "")+value, "success" if kind=="done" else "error" if kind=="error" else "warning")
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
            set_status("Đang dừng…", "warning")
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
    if smoke:
        from planner_gui import open_planner
        open_planner(root,UI_COLORS,ratio.get(),smoke=True)
        root.update_idletasks()
        root.update()
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Creative Studio Lite: dựng MP4 cục bộ")
    parser.add_argument("clips", nargs="*")
    parser.add_argument("--out")
    parser.add_argument("--ratio", choices=RATIOS, default="9:16")
    parser.add_argument("--mute", action="store_true")
    parser.add_argument("--audio")
    parser.add_argument("--subtitles")
    parser.add_argument("--command")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--ui-smoke", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.clips:
        if not args.out:
            parser.error("Cần --out.")
        if args.command:
            plan=parse_command(args.command,len(args.clips),args.ratio,args.mute,args.reverse,bool(args.audio),bool(args.subtitles))
            assemble(args.clips,args.out,plan.ratio,plan.mute,args.audio if plan.use_audio else None,plan.reverse,subtitles=args.subtitles if plan.use_subtitles else None)
        else:
            assemble(args.clips, args.out, args.ratio, args.mute, args.audio, args.reverse,subtitles=args.subtitles)
    else:
        gui(smoke=args.ui_smoke)
