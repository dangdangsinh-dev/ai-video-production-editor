"""Compact, scrollable and cancellable preflight dialog."""
import queue
import threading
import tkinter as tk
from tkinter import ttk


def open_quality(parent,palette,task,*,smoke=False,title="Kiểm tra trước khi dựng",on_report=None,on_apply_transition=None):
    window=tk.Toplevel(parent);window.title(title)
    window.geometry("620x420");window.minsize(410,250);window.configure(bg=palette["bg"])
    window.transient(parent)
    previous=parent.grab_current()
    if not smoke:window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    # Reserve the action bar before giving the remaining space to the report.
    actions=ttk.Frame(body);actions.pack(side="bottom",fill="x",pady=(8,0))
    filters=ttk.Frame(body);filters.pack(fill="x",pady=(0,6))
    ttk.Label(filters,text="Hiển thị:").pack(side="left")
    selected=tk.StringVar(value="Tất cả")
    options={"Tất cả":None,"Lỗi":"error","Cảnh báo":"warning","Thông tin":"info"}
    selector=ttk.Combobox(filters,textvariable=selected,values=list(options),state="disabled",width=13)
    selector.pack(side="left",padx=(6,0))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)

    text=tk.Text(area,wrap="word",bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),borderwidth=0,padx=8,pady=8)
    scrollbar=ttk.Scrollbar(area,command=text.yview);scrollbar.pack(side="right",fill="y")
    text.configure(yscrollcommand=scrollbar.set);text.pack(fill="both",expand=True)
    text.insert("1.0","Đang kiểm tra…");text.configure(state="disabled")
    for tag,color in (("error",palette.get("error","#FCA5A5")),("warning",palette.get("warning","#FDE68A")),("info",palette.get("muted","#B9C9DD"))):
        text.tag_configure(tag,foreground=color)
    cancel=threading.Event();events=queue.Queue();timer=None;completed_report=None
    def display(value):
        text.configure(state="normal");text.delete("1.0","end")
        for line in value.splitlines(keepends=True):
            tag=next((key for prefix,key in (("[Lỗi]","error"),("[Cảnh báo]","warning"),("[Thông tin]","info")) if line.startswith(prefix)),None)
            text.insert("end",line,tag or ())
        text.configure(state="disabled");text.yview_moveto(0)
    def update_filters():
        if completed_report is not None and getattr(completed_report,"timeline",None) is not None:
            options["Timeline"]="timeline"
        else:options.pop("Timeline",None)
        selector.configure(values=list(options))
    def apply_filter(*_):
        if completed_report is not None:display(completed_report.text(options.get(selected.get())))
    selector.bind("<<ComboboxSelected>>",apply_filter)

    def close():
        cancel.set()
        if timer is not None:window.after_cancel(timer)
        if not smoke:window.grab_release()
        window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply_transition():
        if completed_report is not None and on_apply_transition is not None:
            if on_apply_transition(window,completed_report):close()
    apply_button=ttk.Button(filters,text="Áp dụng chuyển cảnh",command=apply_transition)
    def update_transition_action():
        recommendation=getattr(completed_report,"suggested_transition_ms",None)
        if on_apply_transition is not None and recommendation is not None:
            label=f"Áp dụng {recommendation/1000:g}s" if recommendation else "Bỏ mờ chồng"
            apply_button.configure(text=label)
            apply_button.pack(side="right",padx=(4,0))
        else:apply_button.pack_forget()
    button=ttk.Button(actions,text="Dừng / Đóng",command=close);button.pack(side="right")
    def copy_report():
        window.clipboard_clear();window.clipboard_append(completed_report.text() if completed_report is not None else text.get("1.0","end-1c"))
    copy_button=ttk.Button(actions,text="Sao chép đầy đủ",command=copy_report,state="disabled");copy_button.pack(side="left")
    def remember_lessons():
        from quality_lessons import report_candidates
        from quality_lessons_gui import open_quality_lessons
        if completed_report is not None:
            open_quality_lessons(window,palette,report_candidates(completed_report),
                                 on_saved=lambda values:lessons_button.configure(text=f"Nhắc chất lượng ({len(values)})"))
    lessons_button=ttk.Button(actions,text="Nhắc chất lượng",command=remember_lessons,state="disabled")
    lessons_button.pack(side="left",padx=5)
    def worker():
        try:
            report=task(cancel);events.put((report,report.text()))
        except Exception as err:events.put((None,"Không hoàn tất kiểm tra: "+str(err)))
    def poll():
        nonlocal timer,completed_report
        timer=None
        try:completed_report,value=events.get_nowait()
        except queue.Empty:
            timer=window.after(100,poll);return
        update_filters()
        update_transition_action()
        display(value)
        selector.configure(state="readonly" if completed_report is not None else "disabled")
        if on_report is not None:on_report(completed_report)
        button.configure(text="Đóng");copy_button.configure(state="normal")
        lessons_button.configure(state="normal" if completed_report is not None else "disabled")
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        from quality_lessons_gui import open_quality_lessons
        window.update_idletasks();window.update()
        if not lessons_button.winfo_ismapped() or lessons_button.winfo_height()<2:raise RuntimeError("Quality lesson action missing")
        from quality_check import Report
        completed_report=Report("Kiểm thử giao diện")
        completed_report.add("error","test","Lỗi mẫu")
        completed_report.add("warning","test","Cảnh báo mẫu")
        selected.set("Lỗi");apply_filter()
        if "Lỗi mẫu" not in text.get("1.0","end-1c") or "Cảnh báo mẫu" in text.get("1.0","end-1c") or not text.tag_ranges("error"):
            raise RuntimeError("Report filter or severity color unavailable")
        from pathlib import Path
        from quality_check import TimelineEntry
        completed_report.timeline=(TimelineEntry(Path("shot-001.mp4"),0,8,0,8),)
        update_filters()
        if "Timeline" not in selector.cget("values"):raise RuntimeError("Timeline filter missing")
        selected.set("Timeline");apply_filter()
        content=text.get("1.0","end-1c")
        if "shot-001.mp4" not in content or "00:08.00" not in content or "Lỗi mẫu" in content:
            raise RuntimeError("Timeline filter content unavailable")
        update_transition_action()
        window.update_idletasks()
        if apply_button.winfo_ismapped():raise RuntimeError("Transition action must be hidden without recommendation")
        if on_apply_transition is not None:
            completed_report.suggested_transition_ms=0
            update_transition_action();window.update_idletasks();window.update()
            if not apply_button.winfo_ismapped() or apply_button.cget("text")!="Bỏ mờ chồng":
                raise RuntimeError("Transition action missing")
            completed_report.suggested_transition_ms=200
            update_transition_action()
            if apply_button.cget("text")!="Áp dụng 0.2s":raise RuntimeError("Transition action label unavailable")
        open_quality_lessons(window,palette,("dark_frames",),smoke=True)
        close();return
    threading.Thread(target=worker,daemon=True).start();poll()
