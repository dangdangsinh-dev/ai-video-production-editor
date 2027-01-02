"""Voice Bridge dialog. The existing Piper library and manual import stay independent."""
import queue
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from vietnamese_voice_bridge import (
    health, list_voices, list_names, voice_request, checked_scene_text, create_voice_take,
    VoicePreferences, voice_preferences_path, load_voice_preferences, save_voice_preferences,
    checked_preferences, checked_character_name, character_voice_key, character_voice_preferences_path,
    load_character_voice_preferences, save_character_voice_preferences,
    ACTING_STYLES, wrap_acting_style,
)


# Inline markers visible in the user's AI v4.0 interface. The API document
# does not specify their interpretation, so leave synthesis to that engine.
EXPRESSION_MARKERS = (("Cười", "[cười]"), ("Thở dài", "[thở dài]"), ("Hắng giọng", "[hắng giọng]"))


def expression_fragment(marker, before="", after=""):
    if marker not in dict(EXPRESSION_MARKERS).values():
        raise ValueError("Chưa xác nhận dấu chèn biểu cảm này.")
    return (" " if before and not before[-1].isspace() else "") + marker + (" " if after and not after[0].isspace() else "")


def open_saved_audio(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in (".wav", ".mp3"):
        raise ValueError("Không tìm thấy bản thu WAV/MP3.")
    if os.name == "nt":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)], shell=False)
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)], shell=False)
    else:
        raise RuntimeError("Không tìm thấy trình phát âm thanh mặc định.")


def open_voice_bridge(parent, on_audio=None, smoke=False, *, initial_text="", scene=False, palette=None, character=None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    if character is not None:
        if not scene:raise ValueError("Chỉ chọn giọng nhân vật khi lồng tiếng cảnh.")
        character=checked_character_name(character)
    previous_grab = parent.grab_current()
    window = tk.Toplevel(parent)
    window.title("Giọng AI v4.0 — lồng tiếng cảnh" if scene else "Giọng nói AI v4.0")
    window.geometry("560x560" if character else "560x510")
    window.minsize(410, 430 if character else 390)
    window.transient(parent)
    window.grab_set()
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    status = tk.StringVar(master=window,value="Chưa kết nối · 127.0.0.1:18024")
    prefs_path = voice_preferences_path(scene)
    prefs = VoicePreferences() if smoke else load_voice_preferences(prefs_path)
    saved_character=None;profile_error=""
    character_status=tk.StringVar(master=window)
    character_path=character_voice_preferences_path() if character else None
    if character:
        try:
            saved_character=(VoicePreferences("Giọng nhân vật thử","v3turbo","mp3",0.9) if smoke else
                             load_character_voice_preferences(character_path).get(character_voice_key(character)))
            if saved_character is not None:prefs=saved_character
            character_status.set(f"{character} · "+("đã nạp giọng đã lưu" if saved_character else "chưa có giọng đã lưu; dùng thiết lập chung"))
        except (OSError,ValueError,TypeError,OverflowError) as error:
            profile_error=str(error);character_status.set(f"{character} · không đọc được thư viện; không ghi đè.")
    mode = tk.StringVar(master=window,value=prefs.mode)
    voice = tk.StringVar(master=window,value=prefs.voice)
    fmt = tk.StringVar(master=window,value=prefs.format)
    speed = tk.StringVar(master=window,value=str(prefs.speed))
    results = queue.Queue()
    busy = False
    last_take = None
    poll_id = None

    ttk.Label(body, textvariable=status, wraplength=480).pack(anchor="w", pady=(0, 6))
    row = ttk.Frame(body); row.pack(fill="x")
    ttk.Label(row, text="Chế độ").pack(side="left")
    mode_box = ttk.Combobox(row, textvariable=mode, values=("v3nano", "v3turbo"),
                            state="readonly", width=10)
    mode_box.pack(side="left", padx=6)
    ttk.Label(row, text="Giọng").pack(side="left", padx=(6, 0))
    voice_box = ttk.Combobox(row, textvariable=voice, width=19)
    voice_box.pack(side="left", fill="x", expand=True, padx=6)
    ttk.Label(body, text="Lời thoại (1 dòng, tối đa 160 ký tự)" if scene else "Lời thoại").pack(anchor="w", pady=(8, 2))
    expression_row = ttk.Frame(body)
    expression_row.pack(fill="x", pady=(0,4))
    expression_buttons=[]
    def insert_expression(marker):
        if busy:
            return
        before=speech.get("insert-1c","insert")
        after=speech.get("insert","insert+1c")
        fragment=expression_fragment(marker,before,after)
        candidate=speech.get("1.0","insert")+fragment+speech.get("insert","end-1c")
        if scene and len(candidate.strip())>160:
            messagebox.showwarning("Lời thoại", "Lời thoại theo cảnh tối đa 160 ký tự.",parent=window)
            return
        speech.insert("insert",fragment)
        speech.focus_set()
        invalidate_take()
    for label,marker in EXPRESSION_MARKERS:
        button=ttk.Button(expression_row,text=label,width=max(6,len(label)+1),command=lambda marker=marker:insert_expression(marker))
        expression_buttons.append(button)
    def apply_style(style):
        if busy:
            return
        selected=speech.tag_ranges("sel")
        if not selected:
            messagebox.showinfo("Kiểu đọc","Bôi đen đoạn lời thoại rồi chọn kiểu đọc.",parent=window)
            return
        start,end=selected
        try:
            fragment=wrap_acting_style(style,speech.get(start,end))
        except ValueError as error:
            messagebox.showwarning("Kiểu đọc",str(error),parent=window)
            return
        candidate=speech.get("1.0",start)+fragment+speech.get(end,"end-1c")
        if scene and len(candidate.strip())>160:
            messagebox.showwarning("Lời thoại","Lời thoại theo cảnh tối đa 160 ký tự.",parent=window)
            return
        speech.delete(start,end)
        speech.insert(start,fragment)
        speech.tag_remove("sel","1.0","end")
        speech.focus_set()
        invalidate_take()

    style_button=ttk.Menubutton(expression_row,text="Kiểu đọc")
    style_menu=tk.Menu(style_button,tearoff=False)
    if palette:
        style_menu.configure(bg=palette["field"],fg=palette["text"],activebackground=palette["selection"],
                             activeforeground=palette["text"])
    for style in ACTING_STYLES:
        style_menu.add_command(label=style.capitalize(),command=lambda style=style:apply_style(style))
    style_button.configure(menu=style_menu)
    expression_buttons.append(style_button)
    acting_columns=None
    def layout_acting(width):
        nonlocal acting_columns
        needed=sum(button.winfo_reqwidth()+4 for button in expression_buttons)
        columns=4 if width>=needed else 2
        if columns==acting_columns:
            return
        acting_columns=columns
        for i,button in enumerate(expression_buttons):
            button.grid(row=i//columns,column=i%columns,padx=(0,4),pady=(0,2),sticky="w")
    layout_acting(0)
    expression_row.bind("<Configure>",lambda event:layout_acting(event.width))

    # The Text widget wraps visually, without modifying characters sent to TTS.
    # Reserve space around the line end for the caret and Vietnamese IME composition.
    # An uncommitted IME candidate itself is drawn by Windows, not by this widget.
    speech_area = ttk.Frame(body)
    speech_area.pack(fill="both", expand=True)
    speech = tk.Text(speech_area, height=5, width=1, wrap="word", exportselection=False,
                     padx=14, pady=6, font=("Segoe UI", 11))
    speech_scroll = ttk.Scrollbar(speech_area, orient="vertical", command=speech.yview)
    speech.configure(yscrollcommand=speech_scroll.set)
    if palette:
        speech.configure(bg=palette["field"], fg=palette["text"], insertbackground=palette["text"])
    speech_scroll.pack(side="right", fill="y")
    speech.pack(side="left", fill="both", expand=True)
    speech.insert("1.0", initial_text)
    speech.edit_modified(False)
    row = ttk.Frame(body); row.pack(fill="x", pady=6)
    ttk.Label(row, text="Tốc độ").pack(side="left")
    speed_box = ttk.Entry(row, textvariable=speed, width=6); speed_box.pack(side="left", padx=6)
    format_box = ttk.Combobox(row, textvariable=fmt, values=("wav", "mp3"), state="readonly", width=7)
    format_box.pack(side="left", padx=6)

    remember_button=None
    def current_preferences():
        return checked_preferences(voice.get(),mode.get(),fmt.get(),float(speed.get()))
    def verify_character_voice(name):
        names=voice_box.cget("values")
        if isinstance(names,str):names=window.tk.splitlist(names)
        if character and names and name.strip() not in names:
            raise ValueError("Giọng nhân vật không có trong danh sách hiện tại. Chọn giọng khác hoặc kiểm tra chế độ.")
    def remember_character():
        nonlocal saved_character
        if not character or profile_error or busy:return
        try:
            choice=current_preferences();verify_character_voice(choice.voice)
            if choice==saved_character:
                character_status.set(f"{character} · giọng đã lưu không thay đổi.")
                return
            note=f"Lưu giọng cho {character}: {choice.voice} · {choice.mode} · {choice.speed:g}× · {choice.format.upper()}?"
            if saved_character is not None:note+="\nThay cấu hình giọng đã lưu của nhân vật này."
            note+="\nChỉ lưu cấu hình cục bộ; không tạo âm thanh hoặc gửi lời thoại."
            if not messagebox.askyesno("Ghi nhớ giọng nhân vật",note,parent=window):return
            if not window.winfo_exists() or busy or current_preferences()!=choice:
                raise ValueError("Thiết lập đã đổi trong lúc xác nhận. Lưu lại.")
            saved_character=save_character_voice_preferences(character_path,character,choice,expected=saved_character)
            character_status.set(f"{character} · đã lưu {saved_character.voice}")
        except (OSError,ValueError,TypeError,OverflowError) as error:
            messagebox.showwarning("Chưa lưu giọng nhân vật",str(error),parent=window)
    if character:
        character_row=ttk.Frame(body);character_row.pack(fill="x",pady=(0,5))
        remember_button=ttk.Button(character_row,text="Lưu giọng nhân vật",command=remember_character,
            state="disabled" if profile_error else "normal")
        remember_button.pack(side="left")
        ttk.Label(character_row,textvariable=character_status,wraplength=205,justify="left").pack(side="left",padx=6,fill="x",expand=True)

    def set_busy(value):
        nonlocal busy
        busy = value
        for button in (*buttons,*expression_buttons):
            button.configure(state="disabled" if value else "normal")
        mode_box.configure(state="disabled" if value else "readonly")
        format_box.configure(state="disabled" if value else "readonly")
        voice_box.configure(state="disabled" if value else "normal")
        speed_box.configure(state="disabled" if value else "normal")
        speech.configure(state="disabled" if value else "normal")
        if remember_button:remember_button.configure(state="disabled" if value or profile_error else "normal")
        listen.configure(state="normal" if last_take and not value else "disabled")
        use.configure(state="normal" if last_take and on_audio and not value else "disabled")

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
            if scene:
                options["text"] = checked_scene_text(options["text"])
            verify_character_voice(options["voice"])
            voice_request(**options)
        except ValueError as error:
            messagebox.showwarning("Kiểm tra lời thoại", str(error), parent=window)
            return
        ext = "." + options["format"]
        chosen = filedialog.asksaveasfilename(parent=window, defaultextension=ext,
            initialfile="Loi-thoai" + ext, filetypes=[("Âm thanh", "*" + ext)])
        if chosen:
            def operation():
                take = create_voice_take(Path(chosen), scene=scene, **options)
                # A character take must not change the generic default or its saved profile implicitly.
                if character:return take,True
                # Settings are optional: an unavailable data directory must not invalidate saved audio.
                try:
                    save_voice_preferences(prefs_path, VoicePreferences(
                        options["voice"], options["mode"], options["format"], options["speed"]))
                except (OSError, ValueError):
                    return take, False
                return take, True
            launch("generate", operation)

    buttons_row = ttk.Frame(body); buttons_row.pack(fill="x", pady=(2, 8))
    check = ttk.Button(buttons_row, text="Kết nối / lấy giọng", command=connect)
    check.pack(side="left")
    generate_button = ttk.Button(buttons_row, text="Tạo và lưu âm thanh", command=generate)
    generate_button.pack(side="left", padx=6)
    buttons = (check, generate_button)
    take_row = ttk.Frame(body); take_row.pack(fill="x", pady=(0, 6))
    def listen_take():
        if last_take:
            try:open_saved_audio(last_take.path)
            except Exception as error:messagebox.showerror("Nghe thử", str(error), parent=window)
    def use_take():
        if not last_take or not on_audio:
            return
        try:
            if on_audio(last_take.path, last_take.caption if scene else last_take.text):
                close()
        except Exception as error:
            messagebox.showerror("Sử dụng bản thu", str(error), parent=window)
    listen = ttk.Button(take_row, text="Nghe thử", state="disabled", command=listen_take)
    listen.pack(side="left")
    use = ttk.Button(take_row, text="Dùng bản thu cho cảnh" if scene else "Dùng làm âm thanh phim",
                     state="disabled", command=use_take)
    if on_audio:use.pack(side="left", padx=6)
    def invalidate_take(*_):
        nonlocal last_take
        if last_take is not None and not busy:
            last_take = None
            listen.configure(state="disabled")
            use.configure(state="disabled")
            status.set("Đã đổi nội dung hoặc giọng · tạo bản thu mới.")

    def changed_text(_event):
        if speech.edit_modified():
            speech.edit_modified(False)
            invalidate_take()

    def changed_mode(*_):
        invalidate_take()
        voice_box.configure(values=())
        status.set("Đã đổi chế độ · bấm Kết nối / lấy giọng.")

    traces=[(variable,variable.trace_add("write",invalidate_take)) for variable in (voice,fmt,speed)]
    traces.append((mode,mode.trace_add("write",changed_mode)))
    speech.bind("<<Modified>>", changed_text)

    ttk.Label(body, text="Phần mềm giọng nói cần đang mở. Có thể dùng Piper hoặc nhập MP3/WAV nếu kết nối lỗi.",
              wraplength=470).pack(anchor="w")

    def poll():
        nonlocal last_take, poll_id
        try:
            kind, ok, value = results.get_nowait()
        except queue.Empty:
            pass
        else:
            if not ok:
                status.set("Không thực hiện được.")
                messagebox.showerror("Giọng AI v4.0", value, parent=window)
            elif kind == "connect":
                names = list_names(value)
                voice_box.configure(values=names)
                if names and voice.get() not in names:
                    last_take = None
                    if not character:voice.set(names[0])
                if character and names and voice.get() not in names:
                    status.set("Đã kết nối · giọng đã chọn không có trong danh sách. Chọn giọng khác; không tự thay.")
                else:
                    status.set(f"Đã kết nối · {len(names)} tên giọng" if names else
                               "Đã kết nối · chưa nhận diện danh sách; có thể nhập tên giọng.")
            else:
                last_take, remembered = value
                status.set("Đã lưu: " + last_take.path.name +
                           ("" if remembered else " · chưa lưu được thiết lập giọng."))
            set_busy(False)
        poll_id = window.after(100, poll)

    def cleanup(event=None):
        nonlocal poll_id
        if event is not None and event.widget is not window:return
        for variable,trace in traces:
            try:variable.trace_remove("write",trace)
            except tk.TclError:pass
        traces.clear()
        if poll_id is not None:
            try:window.after_cancel(poll_id)
            except tk.TclError:pass
            poll_id=None
    window.bind("<Destroy>",cleanup,add="+")
    def close():
        if busy:
            messagebox.showinfo("Đang xử lý", "Đợi tác vụ hiện tại kết thúc hoặc hết thời gian chờ.", parent=window)
        else:
            cleanup()
            window.grab_release()
            window.destroy()
            if previous_grab is not None and previous_grab.winfo_exists():previous_grab.grab_set()
    if smoke:
        if character:
            from unittest.mock import patch
            if current_preferences()!=saved_character or saved_character.voice!="Giọng nhân vật thử":
                raise RuntimeError("Character preferences were not initialized")
            original=saved_character
            voice.set("Giọng mới");choice=current_preferences()
            with patch.object(messagebox,"askyesno",return_value=False),patch(__name__+".save_character_voice_preferences") as save:
                remember_button.invoke()
                if save.called or saved_character!=original:raise RuntimeError("Declined character preference changed library")
            with patch.object(messagebox,"askyesno",return_value=True),patch(__name__+".save_character_voice_preferences",return_value=choice) as save:
                remember_button.invoke()
                save.assert_called_once_with(character_path,character,choice,expected=original)
                if saved_character!=choice:raise RuntimeError("Character preference did not update")
            results.put(("connect",True,["Giọng khác"]))
            poll()
            if voice.get()!=choice.voice or "không có" not in status.get():
                raise RuntimeError("Missing character voice was silently replaced")
            with patch.object(filedialog,"asksaveasfilename") as choose,patch.object(messagebox,"showwarning") as warn:
                generate_button.invoke()
                if choose.called or not warn.called:raise RuntimeError("Unavailable character voice reached render")
            mode.set("v3nano")  # Clear the simulated list for subsequent shared smoke checks.
        # Exercise the actual editor after geometry recalculation at both sizes.
        # Include Vietnamese, punctuation with no following space, and one long word.
        sample = ("Chiều nay mưa thật nhiều,tự nhiên lại thấy buồn. Anh nhớ em. " * 5
                  + "chữ" * 75)
        speech.delete("1.0", "end")
        for character in sample:
            speech.insert("end", character)
        for geometry in (("560x560","410x430") if character else ("560x510","410x390")):
            window.geometry(geometry)
            window.update_idletasks()
            window.update()
            if speech.get("1.0", "end-1c") != sample:
                raise RuntimeError("Visual wrapping must not alter Vietnamese dialogue")
            count = speech.count("1.0", "end-1c", "displaylines")
            if not count or count[0] < 2 or speech.cget("wrap") != "word":
                raise RuntimeError("Long dialogue must wrap inside the editor")
            if tuple(speech.xview()) != (0.0, 1.0) or not speech_scroll.winfo_ismapped():
                raise RuntimeError("Dialogue must stay within the horizontal viewport")
            if int(speech.cget("padx")) < 12:
                raise RuntimeError("Dialogue needs an inner margin for typing")
            if speech.winfo_width() + speech_scroll.winfo_width() > speech_area.winfo_width()+1:
                raise RuntimeError("Dialogue and scrollbar must fit the available width")
        speech.delete("1.0", "end")
        window.geometry("410x430" if character else "410x390")
        window.update_idletasks()
        window.update()
        layout_acting(expression_row.winfo_width())
        window.update_idletasks()
        if any(not button.winfo_ismapped() or button.winfo_width()<button.winfo_reqwidth()-2 or
               button.winfo_rootx()+button.winfo_width()>window.winfo_rootx()+window.winfo_width()
               for button in expression_buttons):
            raise RuntimeError("Acting controls do not fit the compact dialog")
        if ttk.Style(window).lookup("TEntry","fieldbackground") != (palette or {}).get("field",ttk.Style(window).lookup("TEntry","fieldbackground")):
            raise RuntimeError("Voice speed entry does not use dark field")
        last_take=object()
        set_busy(False)
        voice.set("Giọng kiểm thử")
        if last_take is not None or not listen.instate(["disabled"]):
            raise RuntimeError("Changing voice must invalidate the previous take")
        last_take=object()
        set_busy(False)
        speech.insert("end"," thử")
        changed_text(None)
        if last_take is not None or not listen.instate(["disabled"]):
            raise RuntimeError("Changing text must invalidate the previous take")
        speech.delete("1.0","end")
        speech.insert("1.0","Xin chào")
        speech.mark_set("insert","1.0")
        expression_buttons[0].invoke()
        if speech.get("1.0","end-1c")!="[cười] Xin chào":
            raise RuntimeError("Expression marker must be inserted at the caret")
        speech.delete("1.0","end")
        speech.insert("1.0","Anh nhớ em.")
        speech.tag_add("sel","1.0","end-1c")
        style_menu.invoke(0)
        if speech.get("1.0","end-1c")!="[trầm buồn: Anh nhớ em.]":
            raise RuntimeError("Acting style must wrap the selected words")
        set_busy(True)
        if not all(button.instate(["disabled"]) for button in expression_buttons):
            raise RuntimeError("Expression controls must be disabled during synthesis")
        set_busy(False)
        voice_box.configure(values=("Giọng cũ",))
        mode.set("v3turbo")
        if voice_box.cget("values"):
            raise RuntimeError("Changing mode must clear stale voice choices")
        close()
        if traces or any(var.trace_info() for var in (voice,fmt,speed,mode)):
            raise RuntimeError("Voice bridge retained Tcl variable traces")
        return
    window.protocol("WM_DELETE_WINDOW", close)
    poll_id = window.after(100, poll)
    return window

