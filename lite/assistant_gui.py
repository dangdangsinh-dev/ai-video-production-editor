"""Offline helper: prepare a request and import a reviewed response manually."""
from production_assistant import prepare_brief,import_manual_reply


def open_production_assistant(parent,palette,idea,count,ratio,skill,source,memory,on_plan,*,reference=None,style=None,smoke=False):
    import tkinter as tk
    from tkinter import ttk,messagebox
    brief=prepare_brief(idea,count,ratio,skill,source)
    window=tk.Toplevel(parent);window.title("Trợ lý sản xuất · không cần mô hình cục bộ")
    window.geometry("700x600");window.minsize(580,450);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    ttk.Label(body,text=f"{brief.skill_title} · {count} cảnh · {ratio}",style="Section.TLabel",wraplength=550).pack(anchor="w",pady=(0,6))
    tabs=ttk.Notebook(body);tabs.pack(fill="both",expand=True)
    guide=ttk.Frame(tabs,padding=8);prompt_tab=ttk.Frame(tabs,padding=8);import_tab=ttk.Frame(tabs,padding=8)
    tabs.add(guide,text="Quy trình");tabs.add(prompt_tab,text="Prompt cho AI");tabs.add(import_tab,text="Nhập kết quả")
    def editor(frame):
        area=ttk.Frame(frame);area.pack(fill="both",expand=True)
        text=tk.Text(area,width=1,height=5,wrap="word",padx=12,pady=6,font=("Segoe UI",11),
                     bg=palette["field"],fg=palette["text"],insertbackground=palette["text"])
        scroll=ttk.Scrollbar(area,orient="vertical",command=text.yview)
        text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
        return text
    guidance=editor(guide)
    guidance.insert("1.0","\n\n".join(f"{i}. {step}" for i,step in enumerate(brief.steps,1)))
    guidance.configure(state="disabled")
    include=tk.BooleanVar(value=False)
    include_reference=tk.BooleanVar(value=False)
    include_style=tk.BooleanVar(value=False)
    ttk.Label(prompt_tab,text="Sao chép để dán vào AI bạn chọn. Creative Studio không tự gửi dữ liệu.",wraplength=520).pack(anchor="w",pady=(0,6))
    def refresh_prompt():
        nonlocal brief
        brief=prepare_brief(idea,count,ratio,skill,source,memory=memory if include.get() else None,reference=reference if include_reference.get() else None,style=style if include_style.get() else None)
        prompt.configure(state="normal");prompt.delete("1.0","end");prompt.insert("1.0",brief.prompt)
        prompt.configure(state="disabled")
    if memory and (memory["characters"] or memory["notes"]):
        ttk.Checkbutton(prompt_tab,text="Bao gồm bộ nhớ nhân vật và dự án trong prompt (tùy chọn)",variable=include,command=refresh_prompt).pack(anchor="w")
    if reference is not None:
        ttk.Checkbutton(prompt_tab,text="Bao gồm thống kê nhịp dựng/hình ảnh tham chiếu",variable=include_reference,command=refresh_prompt).pack(anchor="w")
    if style is not None:
        ttk.Checkbutton(prompt_tab,text="Bao gồm phong cách đã duyệt",variable=include_style,command=refresh_prompt).pack(anchor="w")
    prompt_footer=ttk.Frame(prompt_tab);prompt_footer.pack(side="bottom",fill="x")
    prompt=editor(prompt_tab);refresh_prompt()
    status=tk.StringVar(value="Không liên hệ dịch vụ AI. Bạn tự chọn nơi dán prompt.")
    def copy():
        window.clipboard_clear();window.clipboard_append(brief.prompt)
        status.set("Đã sao chép prompt. Chỉ dán dữ liệu bạn đồng ý chia sẻ.")
    ttk.Button(prompt_footer,text="Sao chép prompt",command=copy).pack(anchor="e",pady=6)
    ttk.Label(import_tab,text="Dán JSON do AI trả về. Chỉ chấp nhận đúng số cảnh và trường dữ liệu đã yêu cầu.",wraplength=520).pack(anchor="w",pady=(0,6))
    import_footer=ttk.Frame(import_tab);import_footer.pack(side="bottom",fill="x")
    reply=editor(import_tab)
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply():
        try:plan=import_manual_reply(reply.get("1.0","end-1c"),brief)
        except ValueError as error:
            messagebox.showwarning("Kiểm tra JSON",str(error),parent=window);return
        if on_plan(plan):close()
    apply_button=ttk.Button(import_footer,text="Kiểm tra và dùng danh sách cảnh",style="Primary.TButton",command=apply)
    apply_button.pack(anchor="e",pady=6)
    ttk.Label(body,textvariable=status,wraplength=550,style="Muted.TLabel").pack(anchor="w",pady=(6,0))
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update();tabs.select(prompt_tab);window.update_idletasks();window.update()
        if not prompt.get("1.0","end-1c") or include.get() or include_reference.get() or include_style.get():
            raise RuntimeError("Manual AI assistant must prepare prompt without including memory by default")
        tabs.select(import_tab);window.update_idletasks();window.update()
        if not apply_button.winfo_ismapped():raise RuntimeError("Manual result import missing")
        close()
