"""Manual prompt/JSON dialogue review in the existing production assistant."""
from dialogue_assistant import DialogueBrief,dialogue_prompt,review_candidates,inspect_voice_file,parse_mouth_windows,inspect_voice_with_windows


def open_dialogue_assistant(parent,context=""):
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    import queue
    import threading
    win=tk.Toplevel(parent);win.title("Trợ lý lời thoại · Ưu tiên diễn xuất")
    win.geometry("680x650");win.minsize(540,480);win.transient(parent)
    old=parent.grab_current();win.grab_set()
    body=ttk.Frame(win,padding=10);body.pack(fill="both",expand=True)
    tabs=ttk.Notebook(body);tabs.pack(fill="both",expand=True)
    inputs=ttk.Frame(tabs,padding=8);result=ttk.Frame(tabs,padding=8)
    voice_tab=ttk.Frame(tabs,padding=8)
    tabs.add(inputs,text="Bối cảnh và diễn xuất");tabs.add(result,text="Kiểm tra lời thoại");tabs.add(voice_tab,text="Đo giọng đọc")
    fields=[]
    for label,initial in (("Bối cảnh / kịch bản",context),("Diễn xuất quan sát được (ánh mắt, nhép môi, khoảng lặng)",""),("Ý nghĩa câu thoại cần truyền tải","")):
        ttk.Label(inputs,text=label).pack(anchor="w")
        entry=tk.Text(inputs,height=3,wrap="word");entry.pack(fill="x",pady=(0,5));entry.insert("1.0",initial[:4000]);fields.append(entry)
    numbers=[]
    row=ttk.Frame(inputs);row.pack(fill="x",pady=4)
    for label,initial in (("Cảnh (giây)","8"),("Chừa đầu","0"),("Chừa cuối","2"),("Âm tiết/giây (ước tính)","3")):
        group=ttk.Frame(row);group.pack(side="left",fill="x",expand=True)
        ttk.Label(group,text=label).pack(anchor="w")
        var=tk.StringVar(value=initial);ttk.Entry(group,textvariable=var,width=7).pack(anchor="w");numbers.append(var)
    ttk.Label(inputs,text="Không tự phân tích video hay gửi dữ liệu. Sao chép prompt vào AI bạn chọn, rồi dán JSON vào tab kiểm tra.",wraplength=490).pack(anchor="w",pady=8)
    status=tk.StringVar(value="")
    def get_brief():
        return DialogueBrief(*(t.get("1.0","end-1c") for t in fields),*(float(v.get().replace(",",".")) for v in numbers))
    def copy_prompt():
        try:prompt=dialogue_prompt(get_brief())
        except ValueError as ex:messagebox.showwarning("Kiểm tra dữ liệu",str(ex),parent=win);return
        win.clipboard_clear();win.clipboard_append(prompt);tabs.select(result);status.set("Đã sao chép prompt; chỉ chia sẻ dữ liệu khi bạn tự dán.")
    ttk.Button(inputs,text="Sao chép prompt đề xuất lời thoại",command=copy_prompt).pack(anchor="w")
    ttk.Label(result,text="Dán JSON gồm 3 phương án từ AI").pack(anchor="w")
    reply=tk.Text(result,height=7,wrap="word");reply.pack(fill="both",expand=True)
    options=tk.Listbox(result,height=3,exportselection=False);options.pack(fill="x",pady=5)
    detail=tk.Text(result,height=5,wrap="word",state="disabled");detail.pack(fill="both",expand=True)
    candidates=();reviewed_brief=None
    def show(*_):
        selection=options.curselection()
        if not selection:return
        c=candidates[selection[0]]
        detail.configure(state="normal");detail.delete("1.0","end")
        detail.insert("1.0",f"{c.delivery}\n{c.reason}\nƯớc tính {c.estimate:.2f} giây / {reviewed_brief.available:.2f} giây. "+("Có thể vừa." if c.fits_estimate else "Có thể quá dài; cần rút ngắn.")+"\nChưa xác nhận bằng giọng thật hoặc khẩu hình.")
        detail.configure(state="disabled")
    def review():
        nonlocal candidates,reviewed_brief
        candidates=();reviewed_brief=None;options.delete(0,"end")
        detail.configure(state="normal");detail.delete("1.0","end");detail.configure(state="disabled")
        try:
            brief=get_brief();parsed=review_candidates(reply.get("1.0","end-1c"),brief)
        except ValueError as ex:messagebox.showwarning("Kiểm tra lời thoại",str(ex),parent=win);return
        candidates=parsed;reviewed_brief=brief
        for c in candidates:options.insert("end",("Vừa dự kiến · " if c.fits_estimate else "Quá dài dự kiến · ")+c.line)
        options.selection_set(0);show();status.set("Chọn câu phù hợp; thử giọng đọc và nghe xem trước khi dùng.")
    def copy_line():
        selection=options.curselection()
        if not selection:return
        try:
            if get_brief()!=reviewed_brief or review_candidates(reply.get("1.0","end-1c"),reviewed_brief)!=candidates:
                raise ValueError("Dữ liệu đã đổi. Kiểm tra lại trước khi sao chép.")
        except ValueError as ex:messagebox.showwarning("Kiểm tra lại",str(ex),parent=win);return
        win.clipboard_clear();win.clipboard_append(candidates[selection[0]].line);status.set("Đã sao chép lời thoại; chưa áp dụng vào cảnh.")
    options.bind("<<ListboxSelect>>",show)
    buttons=ttk.Frame(result);buttons.pack(fill="x")
    ttk.Button(buttons,text="Kiểm tra 3 phương án",command=review).pack(side="left")
    ttk.Button(buttons,text="Sao chép câu đã chọn",command=copy_line).pack(side="left",padx=5)
    ttk.Label(body,textvariable=status,wraplength=500).pack(anchor="w")
    ttk.Label(voice_tab,text="Chọn bản giọng đọc riêng để kiểm tra khoảng có tín hiệu, không chỉnh âm thanh hoặc video.",wraplength=490).pack(anchor="w",pady=6)
    voice_path=tk.StringVar()
    voice_row=ttk.Frame(voice_tab);voice_row.pack(fill="x")
    ttk.Entry(voice_row,textvariable=voice_path).pack(side="left",fill="x",expand=True)
    def pick_voice():
        path=filedialog.askopenfilename(parent=win,filetypes=[("Âm thanh","*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus")])
        if path:voice_path.set(path)
    ttk.Button(voice_row,text="Chọn",command=pick_voice).pack(side="right")
    ttk.Label(voice_tab,text="Khoảng nhép môi quan sát được (tùy chọn, giây; ví dụ 0.8-2.0; 2.4-3.8)").pack(anchor="w",pady=(8,0))
    mouth_windows=tk.StringVar()
    ttk.Entry(voice_tab,textvariable=mouth_windows).pack(fill="x")
    voice_summary=tk.StringVar(value="Chưa đo. Khai báo đúng thời lượng cảnh, khoảng chừa đầu/cuối ở tab thứ nhất.")
    ttk.Label(voice_tab,textvariable=voice_summary,wraplength=490,justify="left").pack(anchor="w",pady=10)
    ttk.Label(voice_tab,text="Đo RMS PCM ở ngưỡng -45 dBFS (20 ms). Tiếng ồn/nhạc cũng có thể được tính; lời thì thầm có thể bị bỏ qua. Không xác nhận khớp môi hay nội dung lời nói.",wraplength=490).pack(anchor="w")
    voice_events=queue.Queue();voice_poll=None
    def measure():
        nonlocal voice_poll
        try:
            brief=get_brief()
            path=voice_path.get().strip()
            if not path:raise ValueError("Chọn bản giọng đọc trước.")
            raw_windows=mouth_windows.get().strip()
            windows=parse_mouth_windows(raw_windows,brief) if raw_windows else ()
        except ValueError as ex:messagebox.showwarning("Thiếu dữ liệu",str(ex),parent=win);return
        measure_button.configure(state="disabled");voice_summary.set("Đang đo âm thanh…")
        def task():
            try:
                from creative_studio_lite import executable
                if windows:timing,alignment=inspect_voice_with_windows(path,brief,windows,ffmpeg=executable("ffmpeg"))
                else:timing,alignment=inspect_voice_file(path,brief,ffmpeg=executable("ffmpeg")),None
                voice_events.put(((timing,alignment),None))
            except Exception as ex:voice_events.put((None,str(ex)))
        threading.Thread(target=task,daemon=True).start()
        def poll():
            nonlocal voice_poll
            try:measured,error=voice_events.get_nowait()
            except queue.Empty:
                voice_poll=win.after(100,poll);return
            voice_poll=None;measure_button.configure(state="normal")
            try:
                if brief!=get_brief() or path!=voice_path.get().strip() or raw_windows!=mouth_windows.get().strip():raise ValueError("Thiết lập đã đổi; đo lại.")
            except ValueError as ex:voice_summary.set(str(ex));return
            if error:voice_summary.set(error);return
            timing,alignment=measured
            interval=("Không rõ" if timing.first_signal is None else f"{timing.first_signal:.2f}–{timing.last_signal:.2f} giây")
            summary=f"Thời lượng tệp: {timing.duration:.2f} giây\nKhoảng có tín hiệu: {interval}\nĐộ dài khoảng tín hiệu: {timing.signal_span:.2f} / {timing.available:.2f} giây dành cho thoại\n{timing.notice}"
            if alignment is not None:
                shift="Không có" if alignment.shift_seconds is None else f"{alignment.shift_seconds:+.2f} giây"
                summary+=(f"\nTrùng khoảng quan sát: {alignment.current_inside}/{alignment.active_blocks} khung RMS; thử: "
                          f"{alignment.proposed_inside}/{alignment.active_blocks}. Dịch: {shift}.\n{alignment.notice}")
            voice_summary.set(summary)
        voice_poll=win.after(100,poll)
    measure_button=ttk.Button(voice_tab,text="Đo thời lượng giọng đọc",command=measure);measure_button.pack(anchor="w",pady=8)
    def clear_voice_summary(*_):
        if voice_poll is None:voice_summary.set("Thiết lập đã đổi; đo lại bản giọng.")
    voice_path.trace_add("write",clear_voice_summary)
    mouth_windows.trace_add("write",clear_voice_summary)
    for var in numbers:var.trace_add("write",clear_voice_summary)
    def close():
        if voice_poll is not None:win.after_cancel(voice_poll)
        win.grab_release();win.destroy()
        if old is not None and old.winfo_exists():old.grab_set()
    win.protocol("WM_DELETE_WINDOW",close)
    return win
