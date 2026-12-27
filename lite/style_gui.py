"""Small editable style recipe dialog; no AI request, media processing or auto-save."""
from style_profiles import OPTIONS,validate_style,suggest_style,load_style,save_style

LABELS={"pace":"Nhịp dựng","light":"Ánh sáng","contrast":"Tương phản","palette":"Tông màu",
        "color":"Độ rực màu","motion":"Chuyển động máy (đề xuất)","framing":"Bố cục (đề xuất)"}


def open_style_editor(parent,skill_id,reference,initial,on_apply,*,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    window=tk.Toplevel(parent);window.title("Phong cách dựng phim")
    window.geometry("630x490");window.minsize(540,430);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    status=tk.StringVar(value="Gợi ý theo Skill và hồ sơ mẫu (nếu có). Chỉnh lại trước khi áp dụng.")
    label=ttk.Label(body,text="Chuyển động máy và bố cục là gợi ý theo Skill, không phải kết quả nhận dạng từ video.",wraplength=510,style="Muted.TLabel")
    label.pack(anchor="w",pady=(0,8))
    name=tk.StringVar()
    row=ttk.Frame(body);row.pack(fill="x",pady=3)
    ttk.Label(row,text="Tên phong cách",width=25).pack(side="left")
    ttk.Entry(row,textvariable=name).pack(side="left",fill="x",expand=True)
    choices={}
    for key,options in OPTIONS.items():
        row=ttk.Frame(body);row.pack(fill="x",pady=3)
        ttk.Label(row,text=LABELS[key],width=25).pack(side="left")
        choice=ttk.Combobox(row,state="readonly",values=[v[0] for v in options.values()])
        choice.pack(side="left",fill="x",expand=True);choices[key]=choice
    def populate(profile):
        profile=validate_style(profile);name.set(profile["name"])
        for key,combo in choices.items():combo.set(OPTIONS[key][profile[key]][0])
    def current():
        return validate_style({"schemaVersion":1,"name":name.get(),**{
            key:next((id_ for id_,option in OPTIONS[key].items() if option[0]==combo.get()),"")
            for key,combo in choices.items()}})
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply():
        try:value=current()
        except ValueError as error:messagebox.showwarning("Phong cách",str(error),parent=window);return
        on_apply(value);close()
    def clear():
        on_apply(None);close()
    def suggest():
        if messagebox.askyesno("Tạo lại gợi ý","Thay lựa chọn đang chỉnh bằng gợi ý theo Skill/hồ sơ mẫu?",parent=window):
            populate(suggest_style(skill_id,reference));status.set("Đã tạo gợi ý, chưa áp dụng.")
    def load():
        path=filedialog.askopenfilename(parent=window,filetypes=[("Phong cách JSON","*.json")])
        if not path:return
        try:value=load_style(path)
        except (ValueError,OSError) as error:messagebox.showerror("Phong cách",str(error),parent=window);return
        if messagebox.askyesno("Mở hồ sơ","Thay các lựa chọn đang chỉnh?",parent=window):
            populate(value);status.set("Đã mở hồ sơ, chưa áp dụng.")
    def save():
        try:value=current()
        except ValueError as error:messagebox.showwarning("Phong cách",str(error),parent=window);return
        path=filedialog.asksaveasfilename(parent=window,defaultextension=".json",initialfile="phong-cach.json",filetypes=[("JSON","*.json")])
        if not path:return
        try:save_style(path,value)
        except (ValueError,OSError) as error:messagebox.showerror("Phong cách",str(error),parent=window);return
        status.set("Đã lưu hồ sơ độc lập, chưa thay thư viện Skill.")
    row=ttk.Frame(footer);row.pack(fill="x",pady=(6,4))
    ttk.Button(row,text="Gợi ý lại",command=suggest).pack(side="left")
    ttk.Button(row,text="Mở JSON",command=load).pack(side="left",padx=4)
    ttk.Button(row,text="Lưu JSON mới",command=save).pack(side="left")
    row=ttk.Frame(footer);row.pack(fill="x",pady=(0,4))
    use=ttk.Button(row,text="Áp dụng phong cách",style="Primary.TButton",command=apply);use.pack(side="right")
    ttk.Button(row,text="Bỏ phong cách",command=clear).pack(side="right",padx=6)
    ttk.Label(footer,textvariable=status,wraplength=510).pack(anchor="w")
    value=initial if initial is not None else suggest_style(skill_id,reference)
    populate(value)
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if current()!=validate_style(value) or not use.winfo_ismapped():
            raise RuntimeError("Style editor not ready")
        close()
