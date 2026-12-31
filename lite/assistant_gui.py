"""Offline helper: prepare a request and import a reviewed response manually."""
from production_assistant import prepare_brief,import_manual_reply,production_tool_route,production_tool_route_text,inspect_tool_installation
from production_memory import (memory_folder,list_records,recommend_for_plan,settings_text,
                               snapshot,export_snapshot)
from quality_lessons import lesson_path,load_lessons,applicable_lessons
from quality_lessons_gui import open_quality_lessons
from style_library import library_folder,list_entries,rank_styles,consensus_style,learned_reference_style
from style_profiles import OPTIONS,validate_style,suggest_style


def open_production_assistant(parent,palette,idea,count,ratio,skill,source,memory,on_plan,*,reference=None,style=None,experience=None,audio_hint=None,on_experience=None,on_editor_settings=None,on_style=None,provider=None,model_selected=False,local_confirmed=False,plan_open=False,smoke=False,on_close=None):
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
    experience_tab=ttk.Frame(tabs,padding=10);style_tab=ttk.Frame(tabs,padding=10);tools_tab=ttk.Frame(tabs,padding=8)
    tabs.add(guide,text="Quy trình");tabs.add(tools_tab,text="Công cụ");tabs.add(style_tab,text="Phong cách");tabs.add(experience_tab,text="Kinh nghiệm");tabs.add(prompt_tab,text="Prompt cho AI");tabs.add(import_tab,text="Nhập kết quả")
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
    def open_dialogue():
        from dialogue_gui import open_dialogue_assistant
        open_dialogue_assistant(window,idea)
    dialogue_button=ttk.Button(guide,text="Trợ lý lời thoại · Ưu tiên diễn xuất",command=open_dialogue)
    dialogue_button.pack(anchor="w",pady=(0,5))
    guidance=editor(guide)
    guidance.insert("1.0","\n\n".join(f"{i}. {step}" for i,step in enumerate(brief.steps,1)))
    guidance.configure(state="disabled")
    include=tk.BooleanVar(value=False)
    include_reference=tk.BooleanVar(value=False)
    include_style=tk.BooleanVar(value=False)
    include_experience=tk.BooleanVar(value=False)
    include_lessons=tk.BooleanVar(value=False)
    proposal=None
    current_style=validate_style(style) if style is not None else None
    ttk.Label(prompt_tab,text="Sao chép để dán vào AI bạn chọn. Creative Studio không tự gửi dữ liệu.",wraplength=520).pack(anchor="w",pady=(0,6))
    def refresh_prompt():
        nonlocal brief
        brief=prepare_brief(idea,count,ratio,skill,source,memory=memory if include.get() else None,reference=reference if include_reference.get() else None,style=current_style if include_style.get() else None,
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
    style_check=ttk.Checkbutton(prompt_tab,text="Bao gồm phong cách đã duyệt",variable=include_style,command=refresh_prompt,
        state="normal" if current_style is not None else "disabled")
    style_check.pack(anchor="w")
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
        if on_close is not None:on_close()
    def apply():
        try:plan=import_manual_reply(reply.get("1.0","end-1c"),brief)
        except ValueError as error:
            messagebox.showwarning("Kiểm tra JSON",str(error),parent=window);return
        if on_plan(plan):close()
    apply_button=ttk.Button(import_footer,text="Kiểm tra và dùng danh sách cảnh",style="Primary.TButton",command=apply)
    apply_button.pack(anchor="e",pady=6)
    # Suggestions stay local until the user expressly selects a style and then
    # separately opts into including it in the manually copied AI prompt.
    style_labels={"pace":"Nhịp dựng","light":"Ánh sáng","contrast":"Tương phản","palette":"Tông màu",
                  "color":"Độ rực màu","motion":"Chuyển động máy (gợi ý)","framing":"Bố cục (gợi ý)"}
    candidates={}
    try:
        if smoke:
            base=suggest_style(skill["id"])
            other={**base,"name":"Mẫu thứ hai","pace":next(k for k in OPTIONS["pace"] if k!=base["pace"])}
            sample={"schemaVersion":1,"analyzedSeconds":8,"changeCount":1,"medianSegmentSeconds":1}
            entries={"a"*32:{"schemaVersion":1,"skillId":skill["id"],"style":base,"references":[sample]},
                     "b"*32:{"schemaVersion":1,"skillId":skill["id"],"style":other,"references":[{**sample,"analyzedSeconds":9}]}}
            invalid_styles=0
        else:entries,invalid_styles=list_entries(library_folder())
        summary=consensus_style(entries,skill["id"],reference)
        if summary:
            candidates["Tổng hợp cùng Skill"]=(summary["style"],[],skill["id"],
                f"{len(summary['agreed'])}/{len(OPTIONS)} lựa chọn đồng thuận trong {summary['distinct']} công thức khác nhau. Khác biệt dùng gợi ý Skill/mẫu hiện tại.",
                summary["agreed"])
        learned=learned_reference_style(entries,skill["id"],reference,current_style)
        if learned:
            agreed={k:f"{v['votes'][v['selected']]}/{v['total']} hồ sơ đồng thuận"
                    for k,v in learned["fields"].items() if v["reason"]=="majority"}
            candidates["Học từ video cùng Skill"]=(learned["style"],learned["references"],skill["id"],
                f"Dùng {learned['used']}/{learned['total']} hồ sơ khác biệt đủ mẫu cùng Skill (tối đa 12). "
                +("Có mẫu hiện tại. " if learned["current_included"] else "")
                +"Chỉ đổi đặc điểm có đa số; phần chưa đủ bằng chứng giữ phong cách hiện tại/gợi ý.",
                agreed)
        for match in rank_styles(entries,skill["id"],reference):
            if not match["recommended"]:continue
            k=match["id"];entry=entries[k]
            candidates[f"{entry['style']['name']} · {k[:8]}"]=(entry["style"],entry["references"],entry["skillId"],match["reason"],None)
        style_note=f"{len(entries)} mẫu thư viện · {len(candidates)} gợi ý có thể chọn"
        if invalid_styles:style_note+=f" · {invalid_styles} tệp lỗi được giữ nguyên"
    except (ValueError,OSError) as error:
        candidates={};style_note="Không đọc được thư viện phong cách: "+str(error)
    ttk.Label(style_tab,text=style_note,wraplength=520,style="Muted.TLabel").pack(anchor="w",pady=(0,5))
    choice=tk.StringVar(value=next(iter(candidates),""))
    style_combo=ttk.Combobox(style_tab,textvariable=choice,values=list(candidates),state="readonly" if candidates else "disabled")
    style_combo.pack(fill="x",pady=(0,5))
    selected_style_status=tk.StringVar()
    style_footer=ttk.Frame(style_tab);style_footer.pack(side="bottom",fill="x")
    ttk.Label(style_footer,textvariable=selected_style_status,wraplength=520).pack(anchor="w",pady=(4,4))
    style_row=ttk.Frame(style_footer);style_row.pack(fill="x")
    def update_style_controls():
        selected_style_status.set("Đang dùng: "+current_style["name"] if current_style is not None else "Chưa duyệt phong cách cho phim.")
        style_check.configure(state="normal" if current_style is not None else "disabled")
        clear_style_button.configure(state="normal" if current_style is not None and on_style else "disabled")
    def set_style(candidate):
        nonlocal current_style
        if on_style is None:return
        if candidate is None:
            on_style(None,[],skill["id"]);current_style=None
        else:
            profile,refs,origin,_,_=candidate
            current_style=validate_style(profile);on_style(current_style,refs,origin)
        include_style.set(False);update_style_controls();refresh_prompt()
    def approve_style():
        candidate=candidates.get(choice.get())
        if candidate is not None:set_style(candidate)
    approve_style_button=ttk.Button(style_row,text="Duyệt cho phim",style="Primary.TButton",command=approve_style,
        state="normal" if candidates and on_style else "disabled")
    approve_style_button.pack(side="left")
    clear_style_button=ttk.Button(style_row,text="Bỏ phong cách",command=lambda:set_style(None))
    clear_style_button.pack(side="left",padx=6)
    style_preview=editor(style_tab)
    def display_style(*_):
        candidate=candidates.get(choice.get())
        if candidate is None:
            content="Chưa có mẫu cùng Skill hoặc tổng quát. Bạn có thể lưu mẫu trong Phong cách → Thư viện."
        else:
            profile,_,_,reason,agreed=candidate
            lines=[reason,""]
            for key,options in OPTIONS.items():
                suffix=""
                if agreed is not None:
                    if key not in agreed:suffix=" · giữ phong cách/gợi ý"
                    else:
                        value=agreed[key]
                        suffix=" · "+(value if isinstance(value,str) else f"{value} công thức đồng thuận")
                lines.append(f"{style_labels[key]}: {options[profile[key]][0]}"+suffix)
            lines.extend(("","Không tự áp dụng hoặc gửi AI. Sau khi duyệt, chọn riêng mục đưa phong cách vào prompt nếu muốn."))
            content="\n".join(lines)
        style_preview.configure(state="normal");style_preview.delete("1.0","end");style_preview.insert("1.0",content);style_preview.configure(state="disabled")
    style_combo.bind("<<ComboboxSelected>>",display_style)
    display_style();update_style_controls()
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
    inspection=None
    tools_note=tk.StringVar()
    tools_top=ttk.Frame(tools_tab);tools_top.pack(fill="x",pady=(0,5))
    ttk.Label(tools_top,textvariable=tools_note,style="Muted.TLabel",wraplength=310).pack(side="left",fill="x",expand=True)
    def inspect_tools():
        nonlocal inspection
        inspection=({"ffmpeg":True,"piper":False,"whisper":False,"voice_profiles":0} if smoke else inspect_tool_installation())
        refresh_tools()
    inspect_button=ttk.Button(tools_top,text="Kiểm tra cài đặt",command=inspect_tools)
    inspect_button.pack(side="right")
    tool_details=editor(tools_tab)
    def refresh_tools():
        route=production_tool_route(skill["id"],source,modes[selected_mode.get()],has_music.get(),
            provider=provider,model_selected=model_selected,local_confirmed=local_confirmed,plan_open=plan_open,inspection=inspection)
        tools_note.set("Theo nguồn video và kiểu âm thanh đã chọn ở Kinh nghiệm. "+(
            "Đã kiểm tra thành phần trên máy, chưa chạy công cụ." if inspection is not None else "Chưa kiểm tra cài đặt."))
        tool_details.configure(state="normal");tool_details.delete("1.0","end")
        tool_details.insert("1.0",production_tool_route_text(route));tool_details.configure(state="disabled")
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
        refresh_prompt();refresh_tools()
    mode_combo.bind("<<ComboboxSelected>>",refresh_experience)
    music_check.configure(command=refresh_experience)
    update_approval();refresh_experience()
    footer=ttk.Frame(body);footer.pack(fill="x",pady=(6,0))
    ttk.Label(footer,textvariable=status,wraplength=470 if on_close is not None else 550,style="Muted.TLabel").pack(side="left",fill="x",expand=True)
    if on_close is not None:ttk.Button(footer,text="Về tiến độ",command=close).pack(side="right",padx=(4,0))
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update();tabs.select(prompt_tab);window.update_idletasks();window.update()
        if not prompt.get("1.0","end-1c") or include.get() or include_reference.get() or include_style.get() or include_experience.get() or include_lessons.get():
            raise RuntimeError("Manual AI assistant must prepare prompt without including memory by default")
        tabs.select(tools_tab);window.update_idletasks();window.update()
        if not inspect_button.winfo_ismapped() or "Chưa kiểm tra FFmpeg/FFprobe" not in tool_details.get("1.0","end-1c"):
            raise RuntimeError("Tool routing must be accessible without probing")
        inspect_button.invoke()
        if "Tìm thấy cặp công cụ" not in tool_details.get("1.0","end-1c"):
            raise RuntimeError("Local tool inspection status not shown")
        selected_mode.set("Lồng tiếng theo cảnh");refresh_experience()
        if "Chưa tìm thấy gói Piper" not in tool_details.get("1.0","end-1c"):
            raise RuntimeError("Tool recommendation did not refresh with audio mode")
        selected_mode.set("Tắt âm thanh gốc");refresh_experience()
        tabs.select(style_tab);window.update_idletasks();window.update()
        if not approve_style_button.winfo_ismapped() or choice.get()!="Tổng hợp cùng Skill" or "đồng thuận" not in style_preview.get("1.0","end-1c"):
            raise RuntimeError("Style recommendation tab not ready")
        choice.set("Học từ video cùng Skill");display_style()
        if choice.get() not in candidates or len(candidates[choice.get()][1])<2 or "hồ sơ đồng thuận" not in style_preview.get("1.0","end-1c"):
            raise RuntimeError("Learned reference recommendation not ready")
        choice.set("Tổng hợp cùng Skill");display_style()
        if on_style:
            approve_style_button.invoke()
            if current_style is None or include_style.get() or "Phong cách đã được người dùng duyệt" in brief.prompt:
                raise RuntimeError("Style approval must not opt in to an AI prompt")
            include_style.set(True);refresh_prompt()
            if "Phong cách đã được người dùng duyệt" not in brief.prompt:raise RuntimeError("Style prompt opt-in failed")
            clear_style_button.invoke()
            if current_style is not None or include_style.get():raise RuntimeError("Style clear failed")
        tabs.select(prompt_tab);window.update_idletasks();window.update()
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

