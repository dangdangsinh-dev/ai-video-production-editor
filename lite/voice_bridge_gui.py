"""Voice Bridge dialog. The existing Piper library and manual import stay independent."""
import queue
import threading
from pathlib import Path

from vietnamese_voice_bridge import health, list_voices, list_names, synthesize_to_file


def open_voice_bridge(parent, on_audio=None, smoke=False):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    window = tk.Toplevel(parent)
    window.title("Giọng nói AI v4.0")
    window.geometry("560x510")
    window.minsize(410, 390)
    window.transient(parent)
    window.grab_set()
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    status = tk.StringVar(value="Chưa kết nối · 127.0.0.1:18024")
    mode = tk.StringVar(value="v3nano")
    voice = tk.StringVar(value="Minh Quân")
    fmt = tk.StringVar(value="wav")
    speed = tk.StringVar(value="1.0")
    results = queue.Queue()
    busy = False

    ttk.Label(body, textvariable=status, wraplength=480).pack(anchor="w", pady=(0, 6))
    row = ttk.Frame(body); row.pack(fill="x")
    ttk.Label(row, text="Chế độ").pack(side="left")
    mode_box = ttk.Combobox(row, textvariable=mode, values=("v3nano", "v3turbo"),
                            state="readonly", width=10)
    mode_box.pack(side="left", padx=6)
    ttk.Label(row, text="Giọng").pack(side="left", padx=(6, 0))
    voice_box = ttk.Combobox(row, textvariable=voice, width=19)
    voice_box.pack(side="left", fill="x", expand=True, padx=6)
    ttk.Label(body, text="Lời thoại").pack(anchor="w", pady=(8, 2))
    speech = tk.Text(body, height=5, wrap="word")
    speech.pack(fill="both", expand=True)
    row = ttk.Frame(body); row.pack(fill="x", pady=6)
    ttk.Label(row, text="Tốc độ").pack(side="left")
    speed_box = ttk.Entry(row, textvariable=speed, width=6); speed_box.pack(side="left", padx=6)
    format_box = ttk.Combobox(row, textvariable=fmt, values=("wav", "mp3"), state="readonly", width=7)
    format_box.pack(side="left", padx=6)

    def set_busy(value):
        nonlocal busy
        busy = value
        for button in buttons:
            button.configure(state="disabled" if value else "normal")
        mode_box.configure(state="disabled" if value else "readonly")
        format_box.configure(state="disabled" if value else "readonly")
        voice_box.configure(state="disabled" if value else "normal")
        speed_box.configure(state="disabled" if value else "normal")
        speech.configure(state="disabled" if value else "normal")

    def launch(kind, operation):
        if busy:
            return
        set_busy(True)
        status.set("Đang xử lý…")
        def task():
            try:
                results.put((kind, True, operation()))
            except Exception as error:
                results.put((kind, False, str(error)))
        threading.Thread(target=task, daemon=True).start()

    def connect():
        selected_mode = mode.get()
        def operation():
            health()
            return list_voices(selected_mode)
        launch("connect", operation)

    def generate():
        try:
            options = {"text": speech.get("1.0", "end-1c"), "voice": voice.get(),
                       "mode": mode.get(), "format": fmt.get(), "speed": float(speed.get())}
            if not options["text"].strip() or not options["voice"].strip():
                raise ValueError("Nhập lời thoại và tên giọng.")
        except ValueError as error:
            messagebox.showwarning("Kiểm tra lời thoại", str(error), parent=window)
            return
        ext = "." + options["format"]
        chosen = filedialog.asksaveasfilename(parent=window, defaultextension=ext,
            initialfile="Loi-thoai" + ext, filetypes=[("Âm thanh", "*" + ext)])
        if chosen:
            launch("generate", lambda: synthesize_to_file(Path(chosen), **options))

    buttons_row = ttk.Frame(body); buttons_row.pack(fill="x", pady=(2, 8))
    check = ttk.Button(buttons_row, text="Kết nối / lấy giọng", command=connect)
    check.pack(side="left")
    generate_button = ttk.Button(buttons_row, text="Tạo và lưu âm thanh", command=generate)
    generate_button.pack(side="left", padx=6)
    buttons = (check, generate_button)
    ttk.Label(body, text="Phần mềm giọng nói cần đang mở. Có thể dùng Piper hoặc nhập MP3/WAV nếu kết nối lỗi.",
              wraplength=470).pack(anchor="w")

    def poll():
        try:
            kind, ok, value = results.get_nowait()
        except queue.Empty:
            pass
        else:
            set_busy(False)
            if not ok:
                status.set("Không thực hiện được.")
                messagebox.showerror("Giọng AI v4.0", value, parent=window)
            elif kind == "connect":
                names = list_names(value)
                voice_box.configure(values=names)
                if names and voice.get() not in names:
                    voice.set(names[0])
                status.set(f"Đã kết nối · {len(names)} tên giọng" if names else
                           "Đã kết nối · chưa nhận diện danh sách; có thể nhập tên giọng.")
            else:
                status.set("Đã lưu: " + value.name)
                if on_audio and messagebox.askyesno("Đã tạo âm thanh",
                        "Sử dụng bản thu này làm âm thanh chính của phim?", parent=window):
                    on_audio(value)
        window.after(100, poll)

    def close():
        if busy:
            messagebox.showinfo("Đang xử lý", "Đợi tác vụ hiện tại kết thúc hoặc hết thời gian chờ.", parent=window)
        else:
            window.destroy()
    if smoke:
        window.update_idletasks()
        window.destroy()
        return
    window.protocol("WM_DELETE_WINDOW", close)
    window.after(100, poll)
