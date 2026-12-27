"""Small editable style recipe dialog; no AI request, media processing or auto-save."""
from style_profiles import OPTIONS,validate_style,suggest_style,load_style,save_style
from style_library_gui import open_style_library

LABELS={"pace":"Nhịp dựng","light":"Ánh sáng","contrast":"Tương phản","palette":"Tông màu",
        "color":"Độ rực màu","motion":"Chuyển động máy (đề xuất)","framing":"Bố cục (đề xuất)"}


def open_style_editor(parent,skill_id,reference,initial,on_apply,*,smoke=False,initial_references=None,initial_skill=None,on_evidence=None):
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
    references=list(initial_references) if initial_references is not None else ([reference] if initial is None and reference is not None else [])
    reference_skill=initial_skill or skill_id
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
        on_apply(value)
        if on_evidence is not None:on_evidence(references,reference_skill)
        close()
    def clear():
        on_apply(None)
        if on_evidence is not None:on_evidence([],skill_id)
        close()
    def suggest():
        nonlocal references,reference_skill
        if messagebox.askyesno("Tạo lại gợi ý","Thay lựa chọn đang chỉnh bằng gợi ý theo Skill/hồ sơ mẫu?",parent=window):
            populate(suggest_style(skill_id,reference));references=[reference] if reference is not None else [];reference_skill=skill_id;status.set("Đã tạo gợi ý, chưa áp dụng.")
    def load():
        nonlocal references,reference_skill
        path=filedialog.askopenfilename(parent=window,filetypes=[("Phong cách JSON","*.json")])
        if not path:return
        try:value=load_style(path)
        except (ValueError,OSError) as error:messagebox.showerror("Phong cách",str(error),parent=window);return
        if messagebox.askyesno("Mở hồ sơ","Thay các lựa chọn đang chỉnh?",parent=window):
            populate(value);references=[];reference_skill=skill_id;status.set("Đã mở hồ sơ, chưa áp dụng.")
    def save():
        try:value=current()
        except ValueError as error:messagebox.showwarning("Phong cách",str(error),parent=window);return
        path=filedialog.asksaveasfilename(parent=window,defaultextension=".json",initialfile="phong-cach.json",filetypes=[("JSON","*.json")])
        if not path:return
        try:save_style(path,value)
        except (ValueError,OSError) as error:messagebox.showerror("Phong cách",str(error),parent=window);return
        status.set("Đã lưu hồ sơ độc lập, chưa thay thư viện Skill.")
    def library(smoke=False):
        nonlocal references,reference_skill
        try:value=current()
        except ValueError as error:messagebox.showwarning("Phong cách",str(error),parent=window);return
        def use_library(profile,selected,origin_skill):
            nonlocal references,reference_skill
            populate(profile);references=selected;reference_skill=origin_skill
            status.set(f"Đã nạp mẫu thư viện · {len(references)} hồ sơ; chỉnh lại hoặc áp dụng.")
        open_style_library(window,reference_skill,value,references,reference,use_library,smoke=smoke)
    row=ttk.Frame(footer);row.pack(fill="x",pady=(6,4))
    ttk.Button(row,text="Gợi ý lại",command=suggest).pack(side="left")
    ttk.Button(row,text="Mở JSON",command=load).pack(side="left",padx=4)
    ttk.Button(row,text="Lưu JSON mới",command=save).pack(side="left")
    ttk.Button(row,text="Thư viện",command=library).pack(side="left",padx=4)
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
        library(smoke=True)
        close()
