"""Manage saved styles and combine reference summaries without media or AI access."""
from style_profiles import OPTIONS,validate_style
from style_library import (MAX_REFERENCES,library_folder,normalize_references,suggest_from_references,
                           list_entries,save_entry,delete_entry)
from reference_video import load_profile

LABELS={"pace":"Nhịp dựng","light":"Ánh sáng","contrast":"Tương phản","palette":"Tông màu",
        "color":"Độ rực màu","motion":"Chuyển động","framing":"Bố cục"}


def open_style_library(parent,skill_id,style,references,current_reference,on_use,*,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    window=tk.Toplevel(parent);window.title("Thư viện phong cách · học từ video")
    window.geometry("720x540");window.minsize(570,460);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    folder=library_folder() if not smoke else None
    draft=validate_style(style);refs=normalize_references(references);draft_skill=skill_id
    entries={};choices={}
    name=tk.StringVar(value=draft["name"]);status=tk.StringVar()
    preview=tk.StringVar()
    row=ttk.Frame(body);row.pack(fill="x",pady=(0,6))
    library=ttk.Combobox(row,state="readonly");library.pack(side="left",fill="x",expand=True)
    def refresh(selected=None):
        nonlocal entries,choices
        try:entries,invalid=list_entries(folder) if folder is not None else ({},0)
        except (ValueError,OSError) as error:
            status.set(str(error));entries={};invalid=0
            choices={};library.configure(values=[]);library.set("");return
        choices={f"{v['style']['name']} · {v['skillId']} · {k[:8]}":k for k,v in sorted(entries.items(),key=lambda x:x[1]["style"]["name"].casefold())}
        library.configure(values=list(choices))
        library.set(next((label for label,k in choices.items() if k==selected),""))
        status.set(f"{len(entries)} mẫu đã lưu"+(f" · {invalid} tệp lỗi được giữ nguyên" if invalid else ""))
    def redraw():
        listbox.delete(0,"end")
        for i,p in enumerate(refs,1):
            kind="nhịp + màu" if p["schemaVersion"]==2 else "nhịp"
            listbox.insert("end",f"Mẫu {i} · {p['analyzedSeconds']:g}s · {p['changeCount']} điểm đổi hình · {kind}")
        preview.set(" · ".join(f"{LABELS[k]}: {OPTIONS[k][draft[k]][0]}" for k in OPTIONS))
        reference_count.set(f"{len(refs)}/{MAX_REFERENCES} hồ sơ mẫu")
    def current():
        return validate_style({**draft,"name":name.get()})
    def open_saved():
        nonlocal draft,refs,draft_skill
        k=choices.get(library.get())
        if k is None:return
        if not messagebox.askyesno("Mở mẫu","Thay bản chỉnh đang mở bằng mẫu thư viện?",parent=window):return
        item=entries[k];draft=validate_style(item["style"]);refs=normalize_references(item["references"]);draft_skill=item["skillId"]
        name.set(draft["name"]);redraw();status.set("Đã mở mẫu, chưa áp dụng vào dự án.")
    def remove_saved():
        k=choices.get(library.get())
        if k is None:return
        if not messagebox.askyesno("Xóa mẫu",f"Xóa mẫu đã lưu '{entries[k]['style']['name']}'? Không ảnh hưởng video hoặc Skill.",parent=window):return
        try:delete_entry(folder,k,entries[k]);refresh()
        except (ValueError,OSError) as error:messagebox.showerror("Thư viện",str(error),parent=window)
    ttk.Button(row,text="Mở",command=open_saved).pack(side="left",padx=4)
    ttk.Button(row,text="Xóa mẫu",command=remove_saved).pack(side="left")
    row=ttk.Frame(body);row.pack(fill="x",pady=4)
    ttk.Label(row,text="Tên mẫu").pack(side="left",padx=(0,8))
    ttk.Entry(row,textvariable=name).pack(side="left",fill="x",expand=True)
    reference_count=tk.StringVar()
    ttk.Label(body,textvariable=reference_count).pack(anchor="w",pady=(8,2))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    theme=ttk.Style(window)
    listbox=tk.Listbox(area,height=5,selectmode="extended",exportselection=False,
        bg=theme.lookup("TEntry","fieldbackground") or "#101b28",fg=theme.lookup("TEntry","foreground") or "#dde5ef",
        selectbackground="#22566d",selectforeground="#ffffff",highlightthickness=0,borderwidth=0,font=("Segoe UI",10))
    bar=ttk.Scrollbar(area,command=listbox.yview);listbox.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");listbox.pack(side="left",fill="both",expand=True)
    def add_profiles(values):
        nonlocal refs
        combined=list(refs)
        for value in values:
            if value not in combined:combined.append(value)
        refs=normalize_references(combined);redraw();status.set("Đã thêm thống kê. Bấm Tổng hợp gợi ý nếu muốn thay phong cách.")
    def add_current():
        try:add_profiles([current_reference])
        except (ValueError,OSError) as error:messagebox.showerror("Hồ sơ mẫu",str(error),parent=window)
    def add_files():
        paths=filedialog.askopenfilenames(parent=window,filetypes=[("Hồ sơ tham chiếu JSON","*.json")])
        if not paths:return
        if len(paths)>MAX_REFERENCES:messagebox.showwarning("Hồ sơ mẫu","Chọn tối đa 12 hồ sơ một lần.",parent=window);return
        try:add_profiles([load_profile(p) for p in paths])
        except (ValueError,OSError) as error:messagebox.showerror("Hồ sơ mẫu",str(error),parent=window)
    def remove_refs():
        nonlocal refs
        selected=set(listbox.curselection())
        refs=[p for i,p in enumerate(refs) if i not in selected];redraw()
        status.set("Đã bỏ hồ sơ khỏi bản chỉnh, chưa thay đổi phong cách.")
    row=ttk.Frame(body);row.pack(fill="x",pady=5)
    ttk.Button(row,text="Thêm mẫu hiện tại",command=add_current,state="normal" if current_reference is not None else "disabled").pack(side="left")
    ttk.Button(row,text="Nhập hồ sơ JSON",command=add_files).pack(side="left",padx=5)
    ttk.Button(row,text="Bỏ hồ sơ chọn",command=remove_refs).pack(side="left")
    def combine():
        nonlocal draft
        if not refs:
            messagebox.showwarning("Tổng hợp","Thêm ít nhất một hồ sơ mẫu.",parent=window);return
        if not messagebox.askyesno("Tổng hợp","Tạo lại gợi ý nhịp và màu theo trung vị các hồ sơ đủ mẫu; bố cục/chuyển động theo Skill. Thay bản chỉnh?",parent=window):return
        try:draft=suggest_from_references(draft_skill,refs,name.get());redraw();status.set("Đã tổng hợp gợi ý; có thể chỉnh lại trước khi áp dụng.")
        except ValueError as error:messagebox.showerror("Tổng hợp",str(error),parent=window)
    ttk.Button(body,text="Tổng hợp gợi ý",command=combine).pack(anchor="w",pady=(2,4))
    preview_label=ttk.Label(body,textvariable=preview,wraplength=605);preview_label.pack(anchor="w",pady=4)
    note=ttk.Label(body,text="Chỉ học thống kê nhịp và màu; không lưu video, âm thanh, đường dẫn hoặc timeline gốc.",style="Muted.TLabel",wraplength=600);note.pack(anchor="w",pady=(0,5))
    def save():
        try:k=save_entry(folder,draft_skill,current(),refs);refresh(k);status.set("Đã lưu mẫu mới, không ghi đè mẫu cũ.")
        except (ValueError,OSError) as error:messagebox.showerror("Thư viện",str(error),parent=window)
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def use():
        try:value=current()
        except ValueError as error:messagebox.showwarning("Phong cách",str(error),parent=window);return
        on_use(value,normalize_references(refs),draft_skill);close()
    row=ttk.Frame(footer);row.pack(fill="x")
    ttk.Button(row,text="Lưu mẫu mới",command=save).pack(side="left")
    use_button=ttk.Button(row,text="Nạp vào bản chỉnh",style="Primary.TButton",command=use);use_button.pack(side="right")
    status_label=ttk.Label(footer,textvariable=status,wraplength=600);status_label.pack(anchor="w",pady=(5,0))
    def resize(event):
        for label in (preview_label,note,status_label):label.configure(wraplength=max(200,event.width-12))
    body.bind("<Configure>",resize)
    redraw();refresh();window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if not use_button.winfo_ismapped():raise RuntimeError("Style library action not mapped")
        close()
