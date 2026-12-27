"""A small explicit checklist editor for technical lessons."""
from quality_lessons import CATALOG,checked_lessons,lesson_path,load_lessons,save_lessons


def open_quality_lessons(parent,palette,candidates=(),on_saved=None,*,smoke=False):
    import tkinter as tk
    from tkinter import ttk,messagebox
    candidates=checked_lessons(candidates)
    window=tk.Toplevel(parent);window.title("Nhắc việc chất lượng")
    window.geometry("640x450");window.minsize(480,340);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    status=tk.StringVar()
    initial=();path=None;readable=True
    try:
        if smoke:initial=()
        else:path=lesson_path();initial=load_lessons(path)
        status.set(f"{len(initial)} nhắc việc đang lưu.")
    except (ValueError,OSError) as error:
        readable=False;status.set(str(error))
    note=ttk.Label(body,text="Chọn những điều bạn muốn kiểm tra lại trong phim sau. Gợi ý báo cáo chưa được chọn tự động; có thể bỏ bất kỳ nhắc việc đã lưu nào.",wraplength=590,style="Muted.TLabel")
    note.pack(anchor="w",pady=(0,8))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    keys=sorted(CATALOG,key=lambda k:(k not in candidates,k not in initial,list(CATALOG).index(k)))
    listing=tk.Listbox(area,selectmode="multiple",exportselection=False,bg=palette["field"],fg=palette["text"],
        selectbackground=palette["selection"],selectforeground=palette["text"],font=("Segoe UI",10),borderwidth=0,highlightthickness=0,height=8)
    scrollbar=ttk.Scrollbar(area,command=listing.yview);listing.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right",fill="y");listing.pack(side="left",fill="both",expand=True)
    for i,k in enumerate(keys):
        listing.insert("end",CATALOG[k][0]+(" · Gợi ý từ báo cáo" if k in candidates else ""))
        if k in initial:listing.selection_set(i)
    detail=tk.StringVar(value="Bấm vào một mục để chọn/bỏ chọn.")
    detail_label=ttk.Label(body,textvariable=detail,wraplength=590);detail_label.pack(anchor="w",pady=6)
    def selection():
        return checked_lessons([keys[i] for i in listing.curselection()])
    def select(*_):
        active=listing.index("active")
        if 0<=active<len(keys):
            detail.set(CATALOG[keys[active]][1]+f" · Đã chọn {len(selection())} mục.")
    listing.bind("<<ListboxSelect>>",select)
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def save():
        if not readable:return
        try:value=save_lessons(path,selection(),initial)
        except (ValueError,OSError) as error:messagebox.showerror("Nhắc việc",str(error),parent=window);return
        if on_saved is not None:on_saved(value)
        close()
    row=ttk.Frame(footer);row.pack(fill="x")
    ttk.Button(row,text="Hủy",command=close).pack(side="left")
    save_button=ttk.Button(row,text="Lưu nhắc việc",style="Primary.TButton",command=save,state="normal" if readable else "disabled")
    save_button.pack(side="right")
    status_label=ttk.Label(footer,textvariable=status,wraplength=590);status_label.pack(anchor="w",pady=(6,0))
    def resize(event):
        for label in (note,detail_label,status_label):label.configure(wraplength=max(200,event.width-12))
    body.bind("<Configure>",resize)
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if selection() or not save_button.winfo_ismapped():raise RuntimeError("New quality lessons must start unselected")
        close()
