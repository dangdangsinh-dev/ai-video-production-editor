"""Optional local video reference analyzer and reusable pacing profile."""
import queue
import threading
from reference_video import analyze_reference,report_text,validate_profile,load_profile,save_profile,visual_text


def open_reference(parent,palette,initial,on_apply,*,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    window=tk.Toplevel(parent);window.title("Phân tích video tham chiếu · CPU")
    window.geometry("640x530");window.minsize(540,430);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    path=tk.StringVar()
    status=tk.StringVar(value="Chọn video trên máy hoặc mở hồ sơ hình ảnh đã lưu.")
    profile=validate_profile(initial) if initial is not None else None
    busy=False;cancel=threading.Event();events=queue.Queue();poll_id=None
    row=ttk.Frame(body);row.pack(fill="x",pady=(0,6))
    entry=ttk.Entry(row,textvariable=path);entry.pack(side="left",fill="x",expand=True)
    def pick():
        selected=filedialog.askopenfilename(parent=window,filetypes=[("Video","*.mp4 *.mov *.mkv *.webm")])
        if selected:path.set(selected)
    choose=ttk.Button(row,text="Chọn video",command=pick);choose.pack(side="left",padx=5)
    ttk.Label(body,text="Lấy mẫu tối đa 90 giây, 5 fps, CPU; video dài lấy mẫu đầu, giữa và cuối. Không sao chép hoặc đọc lời thoại/nhạc.",wraplength=500).pack(anchor="w",pady=(0,6))
    result_area=ttk.Frame(body);result_area.pack(fill="both",expand=True)
    result=tk.Text(result_area,width=1,height=6,wrap="word",padx=12,pady=6,font=("Segoe UI",11),
                   bg=palette["field"],fg=palette["text"],insertbackground=palette["text"])
    scroll=ttk.Scrollbar(result_area,orient="vertical",command=result.yview);result.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right",fill="y");result.pack(side="left",fill="both",expand=True)
    def show(value):
        result.configure(state="normal");result.delete("1.0","end");result.insert("1.0",value);result.configure(state="disabled")
    def profile_text(p):
        return (f"Hồ sơ nhịp dựng: {p['analyzedSeconds']:.1f} giây phân tích.\n"
                f"Điểm đổi hình mạnh: {p['changeCount']}.\n"
                f"Trung vị đoạn giữa các điểm: {p['medianSegmentSeconds']:.1f} giây.\n\n"
                + (visual_text(p)+"\n\n" if p["schemaVersion"]==2 else "")
                + "Đây là thống kê ước tính, không phải cảnh hay timeline gốc.")
    def set_busy(value):
        nonlocal busy
        busy=value
        for button in (choose,entry,start,open_button,clear_button):button.configure(state="disabled" if value else "normal")
        stop.configure(state="normal" if value else "disabled")
        for button in (save_button,use_button):button.configure(state="normal" if profile is not None and not value else "disabled")
    def changed_path(*_):
        nonlocal profile
        if busy:return
        profile=None
        show("Chưa phân tích video mới.")
        status.set("Bấm Phân tích CPU để tạo thống kê cho tệp đã chọn.")
        set_busy(False)
    def begin():
        nonlocal profile
        if busy:return
        video=path.get().strip()
        if not video:
            messagebox.showwarning("Phân tích video","Chọn một tệp video.",parent=window);return
        if not messagebox.askyesno("Phân tích CPU","Đọc video cục bộ, lấy mẫu hình ảnh thô tối đa 90 giây; video dài lấy mẫu đầu, giữa và cuối. Tiếp tục?",parent=window):return
        profile=None;cancel.clear();set_busy(True);show("Đang phân tích…")
        status.set("Đang lấy mẫu hình ảnh thô…")
        def task():
            try:events.put(("ok",analyze_reference(video,cancel)))
            except Exception as error:events.put(("error",str(error)))
        threading.Thread(target=task,daemon=True).start()
    def load():
        nonlocal profile
        selected=filedialog.askopenfilename(parent=window,filetypes=[("Hồ sơ JSON","*.json")])
        if not selected:return
        try:new=load_profile(selected)
        except (ValueError,OSError) as error:
            messagebox.showerror("Không mở được hồ sơ",str(error),parent=window);return
        path.set("");profile=new;show(profile_text(profile));status.set("Đã mở hồ sơ tổng hợp.");set_busy(False)
    def save():
        selected=filedialog.asksaveasfilename(parent=window,defaultextension=".json",
            initialfile="ho-so-video-tham-chieu.json",filetypes=[("Hồ sơ JSON","*.json")])
        if not selected:return
        try:save_profile(selected,profile)
        except (ValueError,OSError) as error:messagebox.showerror("Không lưu được hồ sơ",str(error),parent=window);return
        status.set("Đã lưu thống kê tổng hợp, không chứa media hay tên tệp.")
    def close():
        if busy:
            cancel.set();status.set("Đang dừng phân tích…");return
        if poll_id is not None:window.after_cancel(poll_id)
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply():
        if profile is not None:
            on_apply(dict(profile));close()
    def clear():
        on_apply(None);close()
    row2=ttk.Frame(footer);row2.pack(fill="x",pady=6)
    start=ttk.Button(row2,text="Phân tích CPU",style="Primary.TButton",command=begin);start.pack(side="left")
    stop=ttk.Button(row2,text="Dừng",command=cancel.set);stop.pack(side="left",padx=4)
    open_button=ttk.Button(row2,text="Mở hồ sơ",command=load);open_button.pack(side="left",padx=4)
    save_button=ttk.Button(row2,text="Lưu hồ sơ",command=save);save_button.pack(side="left",padx=4)
    row3=ttk.Frame(footer);row3.pack(fill="x")
    use_button=ttk.Button(row3,text="Dùng hồ sơ tham chiếu",command=apply);use_button.pack(side="right")
    clear_button=ttk.Button(row3,text="Bỏ tham chiếu",command=clear);clear_button.pack(side="right",padx=6)
    ttk.Label(footer,textvariable=status,wraplength=500).pack(anchor="w",pady=6)
    def poll():
        nonlocal profile,poll_id
        try:
            kind,value=events.get_nowait()
            if kind=="ok":
                profile=validate_profile(value.profile);show(report_text(value));status.set("Đã phân tích. Kiểm tra trước khi dùng hồ sơ.")
            else:
                status.set("Không hoàn thành.");show(value)
            set_busy(False)
        except queue.Empty:pass
        poll_id=window.after(100,poll)
    show(profile_text(profile) if profile else "Chưa có phân tích.")
    set_busy(False);path.trace_add("write",changed_path);window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if not start.winfo_ismapped() or (profile is None and not use_button.instate(["disabled"])):
            raise RuntimeError("Reference dialog controls not ready")
        close();return
    poll_id=window.after(100,poll)
