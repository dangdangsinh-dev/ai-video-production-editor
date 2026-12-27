"""Offline helper: prepare a request and import a reviewed response manually."""
from production_assistant import prepare_brief,import_manual_reply
from production_memory import (memory_folder,list_records,recommend_for_plan,settings_text,
                               snapshot,export_snapshot)
from quality_lessons import lesson_path,load_lessons,applicable_lessons
from quality_lessons_gui import open_quality_lessons


def open_production_assistant(parent,palette,idea,count,ratio,skill,source,memory,on_plan,*,reference=None,style=None,experience=None,audio_hint=None,on_experience=None,on_editor_settings=None,smoke=False):
    import tkinter as tk
    from tkinter import ttk,messagebox
    brief=prepare_brief(idea,count,ratio,skill,source)
    window=tk.Toplevel(parent);window.title("Trợ lý sản xuất · không cần mô hình cục bộ")
    window.geometry("700x600");window.minsize(580,520);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    ttk.Label(body,text=f"{brief.skill_title} · {count} cảnh · {ratio}",style="Section.TLabel",wraplength=550).pack(anchor="w",pady=(0,6))
    tabs=ttk.Notebook(body);tabs.pack(fill="both",expand=True)
    guide=ttk.Frame(tabs,padding=8);prompt_tab=ttk.Frame(tabs,padding=8);import_tab=ttk.Frame(tabs,padding=8)
    experience_tab=ttk.Frame(tabs,padding=10)
    tabs.add(guide,text="Quy trình");tabs.add(experience_tab,text="Kinh nghiệm");tabs.add(prompt_tab,text="Prompt cho AI");tabs.add(import_tab,text="Nhập kết quả")
    def editor(frame):
        area=ttk.Frame(frame);area.pack(fill="both",expand=True)
        text=tk.Text(area,width=1,height=5,wrap="word",padx=12,pady=6,font=("Segoe UI",11),
                     bg=palette["field"],fg=palette["text"],insertbackground=palette["text"])
        scroll=ttk.Scrollbar(area,orient="vertical",command=text.yview)
        text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
        return text
    stored_lessons=()
    planned_context=experience or audio_hint or {"audioMode":"silent","hasMusic":False}
    try:stored_lessons=("dark_frames","audio_mix") if smoke else load_lessons(lesson_path())
    except (ValueError,OSError) as error:lesson_load_error=str(error)
    else:lesson_load_error=""
    active_lessons=applicable_lessons(stored_lessons,planned_context.get("audioMode")!="silent" or bool(planned_context.get("hasMusic")))
    def manage_lessons():
        def updated(value):
            nonlocal stored_lessons,active_lessons,lesson_load_error
            stored_lessons=value;lesson_load_error=""
            active_lessons=applicable_lessons(stored_lessons,selected_mode.get()!="Tắt âm thanh gốc" or has_music.get())
            include_lessons.set(False);update_lesson_controls();refresh_prompt()
        open_quality_lessons(window,palette,on_saved=updated)
    lesson_row=ttk.Frame(guide);lesson_row.pack(fill="x",pady=(0,5))
    lesson_status=tk.StringVar()
    ttk.Label(lesson_row,textvariable=lesson_status,wraplength=390,style="Muted.TLabel").pack(side="left",fill="x",expand=True)
    manage_button=ttk.Button(lesson_row,text="Quản lý nhắc việc",command=manage_lessons);manage_button.pack(side="right")
    guidance=editor(guide)
    guidance.insert("1.0","\n\n".join(f"{i}. {step}" for i,step in enumerate(brief.steps,1)))
    guidance.configure(state="disabled")
    include=tk.BooleanVar(value=False)
    include_reference=tk.BooleanVar(value=False)
    include_style=tk.BooleanVar(value=False)
    include_experience=tk.BooleanVar(value=False)
    include_lessons=tk.BooleanVar(value=False)
    proposal=None
    ttk.Label(prompt_tab,text="Sao chép để dán vào AI bạn chọn. Creative Studio không tự gửi dữ liệu.",wraplength=520).pack(anchor="w",pady=(0,6))
    def refresh_prompt():
        nonlocal brief
        brief=prepare_brief(idea,count,ratio,skill,source,memory=memory if include.get() else None,reference=reference if include_reference.get() else None,style=style if include_style.get() else None,
            experience=proposal[0] if proposal and include_experience.get() else None,
            lessons=active_lessons,include_lessons=include_lessons.get())
        prompt.configure(state="normal");prompt.delete("1.0","end");prompt.insert("1.0",brief.prompt)
        prompt.configure(state="disabled")
        guidance.configure(state="normal");guidance.delete("1.0","end")
        guidance.insert("1.0","\n\n".join(f"{i}. {step}" for i,step in enumerate(brief.steps,1)));guidance.configure(state="disabled")
    if memory and (memory["characters"] or memory["notes"]):
        ttk.Checkbutton(prompt_tab,text="Bao gồm bộ nhớ nhân vật và dự án trong prompt (tùy chọn)",variable=include,command=refresh_prompt).pack(anchor="w")
    if reference is not None:
        ttk.Checkbutton(prompt_tab,text="Bao gồm thống kê nhịp dựng/hình ảnh tham chiếu",variable=include_reference,command=refresh_prompt).pack(anchor="w")
    if style is not None:
        ttk.Checkbutton(prompt_tab,text="Bao gồm phong cách đã duyệt",variable=include_style,command=refresh_prompt).pack(anchor="w")
    experience_check=ttk.Checkbutton(prompt_tab,text="Bao gồm gợi ý hậu kỳ từ kinh nghiệm đã duyệt",variable=include_experience,command=refresh_prompt,state="disabled")
    experience_check.pack(anchor="w")
    lessons_check=ttk.Checkbutton(prompt_tab,text="Bao gồm nhắc việc chất lượng đã lưu",variable=include_lessons,command=refresh_prompt,state="disabled")
    lessons_check.pack(anchor="w")
    def update_lesson_controls():
        lesson_status.set(("Không đọc được nhắc việc: "+lesson_load_error) if lesson_load_error else
                          f"{len(active_lessons)} nhắc việc chất lượng phù hợp kế hoạch.")
        lessons_check.configure(state="normal" if active_lessons else "disabled")
    update_lesson_controls()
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
    modes={"Tắt âm thanh gốc":"silent","Giữ âm thanh gốc":"original","Âm thanh mới / giọng đọc":"replacement","Lồng tiếng theo cảnh":"scene-dialogue"}
    suggested_context=experience or audio_hint or {"audioMode":"silent","hasMusic":False}
    selected_mode=tk.StringVar(value=next((k for k,v in modes.items() if v==suggested_context.get("audioMode")),next(iter(modes))))
    has_music=tk.BooleanVar(value=bool(suggested_context.get("hasMusic")))
    current_experience=experience
    proposal_text=tk.StringVar();approval_text=tk.StringVar()
    records=[]
    try:
        if smoke:
            sample=snapshot(ratio,0,True,None,{},None,25,100,25)
            records=[{"schemaVersion":1,"name":"Kiểm thử",**export_snapshot(sample)} for _ in range(2)]
            invalid=0
        else:
            stored,invalid=list_records(memory_folder());records=list(stored.values())
        load_note=f"{len(records)} đánh giá đã duyệt"+(f" · {invalid} tệp lỗi được giữ nguyên" if invalid else "")
    except (ValueError,OSError) as error:load_note="Không đọc được bộ nhớ: "+str(error)
    ttk.Label(experience_tab,text="Kiểu âm thanh dự kiến",style="Section.TLabel").pack(anchor="w")
    mode_combo=ttk.Combobox(experience_tab,textvariable=selected_mode,values=list(modes),state="readonly")
    mode_combo.pack(fill="x",pady=(3,5))
    music_check=ttk.Checkbutton(experience_tab,text="Có nhạc nền",variable=has_music)
    music_check.pack(anchor="w")
    ttk.Label(experience_tab,text=load_note,wraplength=520,style="Muted.TLabel").pack(anchor="w",pady=(6,4))
    ttk.Separator(experience_tab).pack(fill="x",pady=6)
    ttk.Label(experience_tab,textvariable=proposal_text,wraplength=520).pack(anchor="w",pady=4)
    ttk.Label(experience_tab,text="Chỉ gợi ý từ các phim cùng tỷ lệ và kiểu âm thanh đã duyệt; cần ít nhất hai phim có thiết lập giống nhau và chiếm đa số. Không tự đổi nguồn hoặc tạo âm thanh.",wraplength=520,style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    def update_approval():
        approval_text.set("AI lập cảnh: "+(settings_text(current_experience) if current_experience is not None else "chưa chọn kinh nghiệm."))
    def approve():
        nonlocal current_experience
        if not proposal or on_experience is None:return
        current_experience=dict(proposal[0]);on_experience(current_experience);update_approval()
        status.set("Đã chọn cho AI lập cảnh. Trước khi gửi tới bộ não AI, ứng dụng sẽ hỏi xác nhận.")
    def clear_approval():
        nonlocal current_experience
        current_experience=None
        if on_experience is not None:on_experience(None)
        update_approval()
    def apply_to_editor():
        if proposal and on_editor_settings and on_editor_settings(proposal[0],window):
            status.set("Đã nạp thiết lập vào trình dựng chính; không đổi nguồn âm thanh hoặc clip.")
    row=ttk.Frame(experience_tab);row.pack(fill="x",pady=4)
    approve_button=ttk.Button(row,text="Duyệt cho AI lập cảnh",command=approve);approve_button.pack(side="left")
    clear_button=ttk.Button(row,text="Bỏ duyệt",command=clear_approval,state="normal" if on_experience else "disabled");clear_button.pack(side="left",padx=5)
    editor_button=ttk.Button(experience_tab,text="Nạp vào trình dựng chính",command=apply_to_editor);editor_button.pack(anchor="w",pady=4)
    ttk.Label(experience_tab,textvariable=approval_text,wraplength=520).pack(anchor="w",pady=5)
    def refresh_experience(*_):
        nonlocal proposal,active_lessons
        proposal=recommend_for_plan(records,ratio,count,{"audioMode":modes[selected_mode.get()],"hasMusic":has_music.get()})
        include_experience.set(False)
        include_lessons.set(False)
        active_lessons=applicable_lessons(stored_lessons,modes[selected_mode.get()]!="silent" or has_music.get())
        update_lesson_controls()
        if proposal:
            s,votes,total=proposal
            proposal_text.set(f"Gợi ý từ {votes}/{total} phim phù hợp:\n"+settings_text(s))
        else:
            proposal_text.set("Chưa đủ kinh nghiệm đồng thuận cho kế hoạch này. Giữ thiết lập hiện tại hoặc điều chỉnh thủ công.")
        experience_check.configure(state="normal" if proposal else "disabled")
        approve_button.configure(state="normal" if proposal and on_experience else "disabled")
        editor_button.configure(state="normal" if proposal and on_editor_settings else "disabled")
        refresh_prompt()
    mode_combo.bind("<<ComboboxSelected>>",refresh_experience)
    music_check.configure(command=refresh_experience)
    update_approval();refresh_experience()
    ttk.Label(body,textvariable=status,wraplength=550,style="Muted.TLabel").pack(anchor="w",pady=(6,0))
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update();tabs.select(prompt_tab);window.update_idletasks();window.update()
        if not prompt.get("1.0","end-1c") or include.get() or include_reference.get() or include_style.get() or include_experience.get() or include_lessons.get():
            raise RuntimeError("Manual AI assistant must prepare prompt without including memory by default")
        if not proposal or experience_check.instate(["disabled"]):raise RuntimeError("Experience suggestion not available in smoke fixture")
        if not active_lessons or "Nhắc việc chất lượng người dùng" in brief.prompt:raise RuntimeError("Quality lessons must stay local by default")
        include_lessons.set(True);refresh_prompt()
        if "Nhắc việc chất lượng người dùng" not in brief.prompt:raise RuntimeError("Quality lessons opt-in failed")
        include_experience.set(True);refresh_prompt()
        if "Kinh nghiệm hậu kỳ" not in brief.prompt:raise RuntimeError("Approved experience did not reach prompt")
        tabs.select(experience_tab);window.update_idletasks();window.update()
        if not approve_button.winfo_ismapped() or not editor_button.winfo_ismapped():
            raise RuntimeError("Experience actions are not visible")
        if on_experience:
            approve_button.invoke()
            if current_experience!=proposal[0]:raise RuntimeError("Experience was not approved")
            clear_button.invoke()
            if current_experience is not None:raise RuntimeError("Experience was not cleared")
        if on_editor_settings:editor_button.invoke()
        selected_mode.set("Giữ âm thanh gốc");refresh_experience()
        if proposal is not None or include_experience.get() or include_lessons.get() or "Kinh nghiệm hậu kỳ" in brief.prompt or "Nhắc việc chất lượng người dùng" in brief.prompt:
            raise RuntimeError("Changing context did not reset experience")
        tabs.select(import_tab);window.update_idletasks();window.update()
        if not apply_button.winfo_ismapped():raise RuntimeError("Manual result import missing")
        close()
