"""Compact checklist of a storyboard and numbered files; no video decoding or renaming."""
from pathlib import Path
from production_planner import scan_scene_clips,scene_file_status,prompt_pack
from scene_progress import validate_progress,pending_numbers

LABELS={"present":"Có tệp","missing":"Thiếu clip","invalid":"Tệp lỗi","duplicate":"Trùng tệp","unchecked":"Chưa quét"}


def open_scene_progress(parent,palette,plan,skill,progress,on_change,*,folder=None,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    window=tk.Toplevel(parent);window.title("Tiến độ từng cảnh")
    window.geometry("760x510");window.minsize(570,380);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    state=validate_progress(progress,plan);redo=set(state["redo"]);inventory=None
    summary=tk.StringVar();source_label=tk.StringVar();message=tk.StringVar()
    ttk.Label(body,textvariable=summary,style="Section.TLabel",wraplength=620).pack(anchor="w",pady=(0,4))
    toolbar=ttk.Frame(body);toolbar.pack(fill="x")
    ttk.Label(body,textvariable=source_label,wraplength=620,style="Muted.TLabel").pack(anchor="w",pady=4)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    flags=ttk.Frame(footer);flags.pack(fill="x",pady=(6,4))
    exports=ttk.Frame(footer);exports.pack(fill="x",pady=4)
    ttk.Label(footer,textvariable=message,wraplength=620,style="Muted.TLabel").pack(anchor="w",pady=4)
    table=ttk.Frame(body);table.pack(fill="both",expand=True)
    tree=ttk.Treeview(table,columns=("status","files","description"),show="tree headings",selectmode="extended",height=7)
    tree.heading("#0",text="Cảnh");tree.column("#0",width=58,minwidth=48,stretch=False)
    for key,label,width in (("status","Trạng thái",135),("files","Tên clip",180),("description","Mô tả",290)):
        tree.heading(key,text=label);tree.column(key,width=width,minwidth=90)
    scrollbar=ttk.Scrollbar(table,orient="vertical",command=tree.yview)
    horizontal=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=scrollbar.set,xscrollcommand=horizontal.set)
    table.grid_rowconfigure(0,weight=1);table.grid_columnconfigure(0,weight=1)
    tree.grid(row=0,column=0,sticky="nsew");scrollbar.grid(row=0,column=1,sticky="ns");horizontal.grid(row=1,column=0,sticky="ew")
    for shot in plan["shots"]:tree.insert("","end",iid=str(shot["shot"]),text=f"{shot['shot']:03}")
    def selected():
        return sorted(int(i) for i in tree.selection())
    def publish():
        on_change({"planSha256":state["planSha256"],"redo":sorted(redo)},folder)
    def redraw():
        statuses=[]
        for shot in plan["shots"]:
            i=shot["shot"];row=inventory["rows"][i] if inventory else None
            status=scene_file_status(row) if row is not None else "unchecked";statuses.append(status)
            label=("Làm lại · " if i in redo else "")+LABELS[status]
            files=", ".join(p.name for p in row["files"]+row["invalid"]) if row else ""
            tree.item(str(i),values=(label,files," ".join(shot["description"].split())))
        source_label.set("Thư mục: "+str(folder) if folder else "Chưa chọn thư mục clip.")
        if inventory is None:summary.set(f"{len(statuses)} cảnh · {plan['ratio']} · {len(redo)} làm lại · chưa kiểm tra tệp")
        else:summary.set(f"{plan['ratio']} · {statuses.count('present')}/{len(statuses)} có tệp · {statuses.count('missing')} thiếu · "
                         f"{statuses.count('invalid')+statuses.count('duplicate')} lỗi/trùng · {len(redo)} làm lại")
        pending_button.configure(state="normal" if pending_numbers(inventory,redo) else "disabled")
        rescan_button.configure(state="normal" if folder else "disabled")
        update_selection()
    def update_selection(*_):
        ids=selected()
        flag_button.configure(state="normal" if ids else "disabled")
        unflag_button.configure(state="normal" if any(i in redo for i in ids) else "disabled")
        selected_button.configure(state="normal" if ids else "disabled")
    def scan():
        nonlocal inventory
        try:inventory=scan_scene_clips(folder,len(plan["shots"]))
        except (ValueError,OSError) as error:
            inventory=None;redraw();message.set("Không quét được: "+str(error));return False
        redraw()
        extra=inventory["extra"]
        message.set(("Có clip ngoài danh sách: "+", ".join(p.name for p in extra[:6])+("…" if len(extra)>6 else "")+". " if extra else "")+
                    "Có tệp không đồng nghĩa đã duyệt nội dung. Xử lý tệp lỗi/trùng trước khi nhập cả bộ.")
        return True
    def choose():
        nonlocal folder
        path=filedialog.askdirectory(parent=window,title="Chọn thư mục clip shot-001…",initialdir=str(folder) if folder else None)
        if path:folder=Path(path);scan();publish()
    def flag(remove=False):
        if remove:redo.difference_update(selected())
        else:redo.update(selected())
        redraw();publish();message.set("Đã cập nhật đánh dấu; lưu Hồ sơ phim mới để giữ lại khi mở lần sau.")
    def export(pending=False):
        if pending and folder and not scan():return
        numbers=pending_numbers(inventory,redo) if pending else selected()
        if not numbers:message.set("Không có cảnh cần xuất prompt.");return
        content=prompt_pack(plan,skill,scene_numbers=numbers)
        path=filedialog.asksaveasfilename(parent=window,defaultextension=".txt",initialfile="prompt-canh-can-lam.txt" if pending else "prompt-canh-chon.txt",filetypes=[("Văn bản","*.txt")])
        if not path:return
        try:
            with Path(path).open("x",encoding="utf-8") as file:file.write(content)
        except OSError as error:messagebox.showerror("Không lưu được (không ghi đè)",str(error),parent=window);return
        message.set(f"Đã lưu prompt {len(numbers)} cảnh, giữ nguyên số cảnh gốc.")
    def close():
        publish();window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    ttk.Button(toolbar,text="Chọn thư mục clip",command=choose).pack(side="left")
    rescan_button=ttk.Button(toolbar,text="Quét lại",command=scan);rescan_button.pack(side="left",padx=5)
    flag_button=ttk.Button(flags,text="Đánh dấu làm lại",command=flag);flag_button.pack(side="left")
    unflag_button=ttk.Button(flags,text="Bỏ đánh dấu",command=lambda:flag(True));unflag_button.pack(side="left",padx=5)
    selected_button=ttk.Button(exports,text="Lưu prompt cảnh chọn",command=export);selected_button.pack(side="left")
    pending_button=ttk.Button(exports,text="Lưu prompt thiếu/làm lại",style="Primary.TButton",command=lambda:export(True));pending_button.pack(side="left",padx=5)
    ttk.Button(exports,text="Đóng",command=close).pack(side="right")
    tree.bind("<<TreeviewSelect>>",update_selection)
    window.protocol("WM_DELETE_WINDOW",close)
    redraw()
    if folder:scan()
    else:message.set("Chọn thư mục để quét. Chọn dòng cảnh (Ctrl để chọn nhiều) để đánh dấu hoặc xuất prompt.")
    if smoke:
        window.update_idletasks();window.update()
        if not pending_button.winfo_ismapped() or tree.get_children()!=tuple(str(s["shot"]) for s in plan["shots"]):
            raise RuntimeError("Scene progress controls not ready")
        if folder and (inventory is None or LABELS["present"] not in tree.item("1","values")[0]):
            raise RuntimeError("Scene scan did not render present file")
        tree.selection_set("1");flag()
        if pending_button.instate(["disabled"]) or "Làm lại" not in tree.item("1","values")[0]:
            raise RuntimeError("Redo selection failed")
        flag(True)
        if 1 in redo:raise RuntimeError("Redo clear failed")
        flag()
        close()
