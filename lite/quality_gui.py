"""Compact, scrollable and cancellable preflight dialog."""
import queue
import threading
import tkinter as tk
from tkinter import ttk


def open_quality(parent,palette,task,*,smoke=False,title="Kiểm tra trước khi dựng"):
    window=tk.Toplevel(parent);window.title(title)
    window.geometry("620x420");window.minsize(360,250);window.configure(bg=palette["bg"])
    window.transient(parent)
    previous=parent.grab_current()
    if not smoke:window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    text=tk.Text(area,wrap="word",bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),borderwidth=0,padx=8,pady=8)
    scrollbar=ttk.Scrollbar(area,command=text.yview);scrollbar.pack(side="right",fill="y")
    text.configure(yscrollcommand=scrollbar.set);text.pack(fill="both",expand=True)
    text.insert("1.0","Đang kiểm tra…");text.configure(state="disabled")
    cancel=threading.Event();events=queue.Queue();timer=None
    def close():
        cancel.set()
        if timer is not None:window.after_cancel(timer)
        if not smoke:window.grab_release()
        window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    actions=ttk.Frame(body);actions.pack(fill="x",pady=(8,0))
    button=ttk.Button(actions,text="Dừng / Đóng",command=close);button.pack(side="right")
    def copy_report():
        window.clipboard_clear();window.clipboard_append(text.get("1.0","end-1c"))
    copy_button=ttk.Button(actions,text="Sao chép báo cáo",command=copy_report,state="disabled");copy_button.pack(side="left")
    def worker():
        try:events.put(task(cancel).text())
        except Exception as err:events.put("Không hoàn tất kiểm tra: "+str(err))
    def poll():
        nonlocal timer
        timer=None
        try:value=events.get_nowait()
        except queue.Empty:
            timer=window.after(100,poll);return
        text.configure(state="normal");text.delete("1.0","end");text.insert("1.0",value);text.configure(state="disabled")
        button.configure(text="Đóng");copy_button.configure(state="normal")
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();close();return
    threading.Thread(target=worker,daemon=True).start();poll()
