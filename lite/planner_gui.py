"""Optional storyboard dialog. Does not require AI for the MP4 editor."""
from __future__ import annotations

import json
import queue
import threading
import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from production_planner import load_skills,suggest_skill,list_models,OllamaProvider,create_plan_with_provider,prompt_pack,load_saved_plan,find_scene_clips
from ai_providers import OpenWebUIProvider
from character_memory import empty_memory
from memory_gui import open_memory_editor
from assistant_gui import open_production_assistant
from reference_gui import open_reference
from style_gui import open_style_editor
from quality_check import audit_planning
from quality_gui import open_quality,open_production_progress
from scene_progress import sync_progress,update_continuity,update_style,generation_selection,review_existing_assembly,assembly_review_summary
from scene_progress_gui import open_scene_progress
from production_memory import experience_context,settings_text,audio_context,choose_movie_experience,memory_folder,list_records
from planning_workspace import KIND, SOURCES, validate_workspace, load_workspace, save_workspace, workspace_warnings, plan_settings_mismatch,save_resume,load_resume,confirmed_resume_folder,AutoResume,autosave_folder,list_autosave_records,load_autosave_record,dispatch_planner_startup,make_draft_hint,matching_draft_hint,make_draft_project_guard


def scoped_variable_traces(owner):
    """Remove Tcl variable callbacks on the owning window's main-thread destruction."""
    traces=[]
    def register(variable,callback):
        traces.append((variable,variable.trace_add("write",callback)))
    def cleanup(event):
        if event.widget is not owner:return
        for variable,trace in traces:
            try:variable.trace_remove("write",trace)
            except tk.TclError:pass
        traces.clear()
    owner.bind("<Destroy>",cleanup,add="+")
    return register


def wait_movie_media(parent,title,detail,task,*,wait_cancel=False):
    """Run a media task off Tk; a publishing task must report its actual outcome."""
    previous=parent.grab_current()
    dialog=tk.Toplevel(parent);dialog.title(title)
    dialog.transient(previous if previous is not None else parent);dialog.grab_set()
    area=ttk.Frame(dialog,padding=16);area.pack(fill="both",expand=True)
    ttk.Label(area,text=detail,wraplength=330).pack(anchor="w",pady=(0,8))
    cancel=threading.Event();results=queue.Queue();outcome=[];poll_id=None
    def cleanup(event=None):
        nonlocal poll_id
        if event is not None and event.widget is not dialog:return
        cancel.set()
        if poll_id is not None:
            try:dialog.after_cancel(poll_id)
            except tk.TclError:pass
            poll_id=None
    def close():
        cleanup();dialog.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def stop():
        if not wait_cancel:close();return
        cancel.set();stop_button.configure(state="disabled",text="Đang dừng…")
    stop_button=ttk.Button(area,text="Dừng",command=stop);stop_button.pack(anchor="e")
    dialog.protocol("WM_DELETE_WINDOW",stop);dialog.bind("<Destroy>",cleanup,add="+")
    def worker():
        try:results.put((True,task(cancel)))
        except Exception as error:results.put((False,error))
    def poll():
        nonlocal poll_id
        try:item=results.get_nowait()
        except queue.Empty:poll_id=dialog.after(70,poll);return
        outcome.append(item);close()
    threading.Thread(target=worker,daemon=True).start();poll_id=dialog.after(70,poll)
    parent.wait_window(dialog)
    if not outcome:return None
    ok,value=outcome[0]
    if not ok:raise value
    return value

def read_movie_scene_timing(parent,folder,count,scene,take,transition_ms):
    from comfy_bridge import inspect_movie_scene_voice
    return wait_movie_media(parent,"Kiểm tra thời lượng lời thoại",f"Đang đọc metadata clip và bản thu cảnh {scene}…",
        lambda cancel:inspect_movie_scene_voice(folder,count,scene,take,transition_ms,cancelled=cancel))

def choose_autosave_record(parent,palette,listing,*,smoke=False):
    """Display actual checkpoint summaries, never auto-select a production workspace."""
    from datetime import datetime
    dialog=tk.Toplevel(parent);dialog.title("Tiếp tục hồ sơ phim");dialog.geometry("700x440")
    dialog.minsize(480,330);dialog.transient(parent);dialog.configure(bg=palette["bg"])
    frame=ttk.Frame(dialog,padding=12);frame.pack(fill="both",expand=True)
    if listing.limited:note="Thư mục tự lưu vượt giới hạn quét. Chọn tệp thủ công."
    elif not listing.records:note="Chưa có bản tự lưu hợp lệ trong nhóm được kiểm tra. Có thể chọn tệp khác."
    else:note="Chọn một bản tự lưu để xem thông tin và xác nhận. Chưa đọc thư mục clip."
    if listing.invalid:note+=f" Bỏ qua {listing.invalid} mục lỗi."
    if listing.older:note+=f" Còn {listing.older} mục cũ chưa đọc; có thể chọn tệp khác."
    note_label=ttk.Label(frame,text=note,wraplength=620,justify="left")
    note_label.pack(fill="x",pady=(0,8))
    actions=ttk.Frame(frame);actions.pack(side="bottom",fill="x",pady=(8,0))
    detail=tk.StringVar(value="Chưa chọn bản tự lưu.")
    detail_label=ttk.Label(frame,textvariable=detail,wraplength=620,style="Muted.TLabel",justify="left")
    detail_label.pack(side="bottom",fill="x",pady=(8,0))
    host=ttk.Frame(frame);host.pack(fill="both",expand=True)
    tree=ttk.Treeview(host,columns=("time","idea"),show="headings",selectmode="browse",height=6)
    tree.heading("time",text="Cập nhật");tree.heading("idea",text="Ý tưởng / số cảnh")
    tree.column("time",width=150,minwidth=130,stretch=False);tree.column("idea",width=360,minwidth=180)
    scroll=ttk.Scrollbar(host,orient="vertical",command=tree.yview)
    tree.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
    for i,record in enumerate(listing.records):
        try:when=datetime.fromtimestamp(record.modified_ns/1_000_000_000).strftime("%d/%m/%Y %H:%M:%S")
        except (ValueError,OverflowError,OSError):when="Không rõ"
        tree.insert("","end",iid=str(i),values=(when,f"{record.idea or 'Chưa có ý tưởng'} · {record.saved_scenes}/{record.count} cảnh"))
    result=[]
    def selected():
        ids=tree.selection()
        return listing.records[int(ids[0])] if len(ids)==1 else None
    def selection_changed(_event=None):
        record=selected()
        if record is None:detail.set("Chưa chọn bản tự lưu.");open_button.configure(state="disabled");return
        detail.set(f"{record.idea or 'Chưa có ý tưởng'}\n{record.saved_scenes} cảnh đã lưu / {record.count} cảnh thiết lập · {record.ratio} · {record.source}\n"
                   +("Có gợi ý thư mục bộ clip; chỉ kiểm tra nếu bạn đồng ý." if record.has_folder else "Không lưu gợi ý thư mục bộ clip.")
                   +(" Có nháp hậu kỳ đã gắn; chưa kiểm tra tệp." if record.has_draft else ""))
        open_button.configure(state="normal")
    def go():
        record=selected()
        if record is not None:result.append(("record",record));dialog.destroy()
    def browse():
        result.append(("browse",None));dialog.destroy()
    cancel_button=ttk.Button(actions,text="Hủy",command=dialog.destroy);cancel_button.pack(side="left")
    browse_button=ttk.Button(actions,text="Chọn tệp khác…",command=browse);browse_button.pack(side="left",padx=5)
    open_button=ttk.Button(actions,text="Mở bản đã chọn",command=go,style="Primary.TButton",state="disabled")
    open_button.pack(side="right")
    tree.bind("<<TreeviewSelect>>",selection_changed)
    def update_wrap(event):
        width=max(200,event.width-24)
        note_label.configure(wraplength=width);detail_label.configure(wraplength=width)
    frame.bind("<Configure>",update_wrap)
    dialog.bind("<Escape>",lambda _e:dialog.destroy());dialog.update_idletasks();dialog.grab_set()
    if smoke:
        dialog.geometry("480x330");dialog.update_idletasks();dialog.update()
        if tree.selection() or not open_button.instate(["disabled"]):
            dialog.destroy();raise RuntimeError("Autosave catalog implicitly chose a project")
        if listing.records:
            tree.selection_set("0");selection_changed();dialog.update_idletasks()
        for control in (cancel_button,browse_button,open_button,tree,scroll):
            if not control.winfo_ismapped() or control.winfo_rooty()+control.winfo_height()>dialog.winfo_rooty()+dialog.winfo_height():
                dialog.destroy();raise RuntimeError("Autosave catalog controls clipped in narrow layout")
        if listing.records:open_button.invoke()
        else:browse()
    else:parent.wait_window(dialog)
    if parent.winfo_exists():parent.grab_set()
    return result[0] if result else None


def open_planner(parent,palette,initial_ratio="9:16",smoke=False,on_clips=None,*,audio_hint=None,on_editor_settings=None,on_play=None,on_open_project=None,on_checked_export=None,initial_command=None,initial_recovery=False,lip_sync_settings=None):
    lip_sync_settings=lip_sync_settings if lip_sync_settings is not None else {}
    skills=load_skills()
    window=tk.Toplevel(parent)
    window.title("Creative Studio Lite — Lập cảnh AI")
    window.geometry("760x720")
    window.minsize(620,560)
    window.configure(bg=palette["bg"])
    window.transient(parent)
    if not smoke:window.grab_set()
    frame=ttk.Frame(window,padding=16)
    frame.pack(fill="both",expand=True)
    title_row=ttk.Frame(frame);title_row.pack(fill="x")
    ttk.Label(title_row,text="AI lập danh sách cảnh",style="Heading.TLabel").pack(side="left")
    reference_profile=None
    def apply_reference(value):
        nonlocal reference_profile
        reference_profile=value
        reference_button.configure(text="Hồ sơ mẫu ✓" if value is not None else "Phân tích video mẫu")
    def reference_dialog():
        open_reference(window,palette,reference_profile,apply_reference)
    reference_button=ttk.Button(title_row,text="Phân tích video mẫu",command=reference_dialog)
    reference_button.pack(side="right")
    experience_profile=None
    style_profile=None;style_references=None;style_skill=None
    def apply_style(value):
        nonlocal style_profile,style_references,style_skill
        style_profile=value
        if value is None:style_references=None;style_skill=None
        style_button.configure(text="Phong cách ✓" if value is not None else "Phong cách")
    def remember_style_evidence(references,origin):
        nonlocal style_references,style_skill
        if style_profile is None:
            style_references=None;style_skill=None;return
        style_references=list(references);style_skill=origin
    def approve_assistant_style(value,references,origin):
        apply_style(value);remember_style_evidence(references,origin)
        mark("Đã duyệt phong cách cho phim." if value is not None else "Đã bỏ phong cách khỏi phim.")
    def style_dialog():
        content=idea.get("1.0","end-1c")
        chosen=next((x for x in skills if x["title"]==skill.get()),None)
        if chosen is None:chosen=next(x for x in skills if x["id"]==suggest_skill(content,skills))
        open_style_editor(window,chosen["id"],reference_profile,style_profile,apply_style,
                          initial_references=style_references if style_profile is not None else None,
                          initial_skill=style_skill if style_profile is not None else None,on_evidence=remember_style_evidence)
    style_button=ttk.Button(title_row,text="Phong cách",command=style_dialog)
    style_button.pack(side="right",padx=(0,5))
    ttk.Label(frame,text="Ý tưởng / kịch bản").pack(anchor="w",pady=(10,3))
    def text_area(height):
        return tk.Text(frame,height=height,wrap="word",bg=palette["field"],fg=palette["text"],insertbackground=palette["text"],
            selectbackground=palette["selection"],selectforeground=palette["text"],highlightbackground=palette["border"],highlightcolor=palette["primary"],
            highlightthickness=1,borderwidth=0,font=("Segoe UI",11))
    idea=text_area(4);idea.pack(fill="x")
    options=ttk.Frame(frame);options.pack(fill="x",pady=8)
    values=["Tự gợi ý"]+[s["title"] for s in skills]
    skill=ttk.Combobox(options,values=values,state="readonly",width=28);skill.current(0);skill.pack(side="left")
    ttk.Label(options,text="Số cảnh").pack(side="left",padx=(8,3))
    count=ttk.Combobox(options,values=[str(i) for i in range(1,31)],state="readonly",width=4);count.set("5");count.pack(side="left")
    ttk.Label(options,text="Tỷ lệ").pack(side="left",padx=(8,3))
    ratio=ttk.Combobox(options,values=["9:16","16:9","1:1"],state="readonly",width=6);ratio.set(initial_ratio);ratio.pack(side="left")
    provider_row=ttk.Frame(frame);provider_row.pack(fill="x",pady=(0,4))
    ttk.Label(provider_row,text="Bộ não AI:").pack(side="left")
    provider_name=tk.StringVar(value="Ollama trực tiếp")
    provider_combo=ttk.Combobox(provider_row,textvariable=provider_name,
        values=("Ollama trực tiếp","Open WebUI cục bộ"),state="readonly",width=23)
    provider_combo.pack(side="left",padx=6)
    memory=empty_memory()
    def apply_memory(value):
        nonlocal memory
        memory=value
        memory_button.configure(text=f"Bộ nhớ nhân vật ({len(memory['characters'])})" if memory["characters"] or memory["notes"] else "Bộ nhớ nhân vật")
    def attach_memory(value):
        nonlocal plan,scene_progress
        if plan is None or busy:raise ValueError("Chưa có danh sách cảnh để cập nhật.")
        new_plan,new_progress,changed=update_continuity(plan,sync_progress(scene_progress,plan),value)
        apply_memory(value)
        plan,scene_progress=new_plan,new_progress
        show_plan()
        mark(f"Đã cập nhật bộ nhớ: {len(changed)} cảnh thay đổi; lưu hồ sơ phim để giữ prompt và cờ làm lại.","success")
    def edit_memory():
        open_memory_editor(window,memory,apply_memory,palette,on_attach=attach_memory if plan is not None else None)
    memory_button=ttk.Button(provider_row,text="Bộ nhớ nhân vật",command=edit_memory)
    memory_button.pack(side="right")
    credentials=ttk.Frame(frame)
    port=tk.StringVar(value="8080")
    token=tk.StringVar()
    ttk.Label(credentials,text="Cổng").pack(side="left")
    port_entry=ttk.Entry(credentials,textvariable=port,width=7);port_entry.pack(side="left",padx=6)
    ttk.Label(credentials,text="API key").pack(side="left")
    token_entry=ttk.Entry(credentials,textvariable=token,show="*",width=25)
    token_entry.pack(side="left",fill="x",expand=True,padx=6)
    consent=tk.BooleanVar(value=False)
    check=ttk.Checkbutton(frame,text="Tôi đã tắt Ollama Cloud và khởi động lại Ollama",variable=consent)
    check.pack(anchor="w")
    provider_hint=tk.StringVar(value="Chỉ dùng mô hình GGUF đã cài trên máy. Không tự tải mô hình hoặc đổi nhà cung cấp.")
    ttk.Label(frame,textvariable=provider_hint,style="Muted.TLabel",wraplength=620).pack(anchor="w")
    row=ttk.Frame(frame);row.pack(fill="x",pady=8)
    model=ttk.Combobox(row,state="readonly",width=23);model.pack(side="left",padx=(0,8))
    actions=ttk.Frame(frame);actions.pack(fill="x",pady=(0,6))
    video_actions=ttk.Frame(frame);video_actions.pack(fill="x",pady=(0,6))
    result=text_area(6);result.configure(state="disabled");result.pack(fill="both",expand=True)
    status=tk.StringVar(value="Chọn bộ não AI và tìm mô hình đã cài.")
    status_row=ttk.Frame(frame);status_row.pack(side="bottom",fill="x",pady=(8,0),before=result)
    def review(check_source=False,*,smoke=False):
        if busy:return
        try:snapshot=capture_workspace()
        except (ValueError,TypeError) as error:
            messagebox.showwarning("Kiểm tra phim",str(error),parent=window);return
        path=None
        if check_source:
            if snapshot["source"]==SOURCES[0]:
                path=filedialog.askdirectory(parent=window,title="Kiểm tra thư mục chứa clip đánh số")
            else:
                path=filedialog.askopenfilename(parent=window,title="Kiểm tra cấu trúc workflow ComfyUI",filetypes=[("Workflow API JSON","*.json")])
            if not path:return
        selected=bool(model.get());confirmed=consent.get()
        open_quality(window,palette,lambda cancel:audit_planning(snapshot,model_selected=selected,
                     local_confirmed=confirmed,source_path=path,cancelled=cancel),title="Kiểm tra kế hoạch phim",smoke=smoke)
    def perform_production_step(action,folder=None,action_hint=None,*,on_return=None):
        """One shared dispatcher for the progress screen and explicit commands."""
        if busy:return
        def guided_call(fn,**kwargs):
            if on_return is None:return fn(**kwargs)
            started=fn(on_return=on_return,**kwargs)
            if started is not True:on_return()
            return started
        if action=="idea":idea.focus_set();mark("Nhập ý tưởng hoặc mở Lệnh sản xuất rồi lập danh sách cảnh.")
        elif action=="assistant":guided_call(manual_assistant)
        elif action=="local-plan":guided_call(generate_plan)
        elif action in ("plan-review","review"):review()
        elif action=="scene-review":guided_call(progress_dialog,folder_hint=folder)
        elif action=="approval-review":guided_call(progress_dialog,folder_hint=folder,initial_filter="review")
        elif action=="batch-recover":guided_call(progress_dialog,folder_hint=folder,batch_hint=action_hint)
        elif action=="job-recover":guided_call(progress_dialog,folder_hint=folder,job_hint=action_hint)
        elif action=="comfy":start_comfy()
        elif action=="comfy-pending":guided_call(start_comfy,pending=True,folder_hint=folder,guarded=True)
        elif action=="source":
            source_combo.focus_set();mark("Nếu dùng bộ clip đã có, không cần tạo lại bằng ComfyUI.","warning")
        elif action in ("movie","movie-existing"):guided_call(start_movie,folder_hint=folder,existing_only=True)
        elif action=="progress":production_overview()
        elif action=="finish-progress":production_overview(finish_movie=True)
        elif action=="recover":review_movie_failure()
        elif action=="movie-run-recovery":open_movie_recovery_file()
        elif action=="draft-resume":
            if offer_post_draft(expected_hint=action_hint):close()
        elif action=="draft-export-progress":
            if on_checked_export is None:
                messagebox.showwarning("Xuất nháp hậu kỳ","Cần mở Creative Studio để dùng lệnh này.",parent=window);return
            production_overview(export_linked_draft=True)
        elif action=="draft-export":
            if action_hint is None or on_checked_export is None:
                messagebox.showwarning("Xuất nháp hậu kỳ","Chọn nháp từ Tiến độ sản xuất trước khi xuất.",parent=window);return
            def handoff(path,owner,guard):
                snapshot=capture_workspace()
                hint=current_draft_hint(snapshot)
                if hint!=action_hint:return False
                return on_checked_export(path,owner,guard,close,snapshot,progress_folder,hint)
            if not offer_post_draft(handoff,expected_hint=action_hint,export_after=True) and on_return is not None:on_return()
    def selected_local_model():
        return bool(model.get()) and model.get() in model.cget("values")
    def production_overview(*,smoke=False,export_linked_draft=False,finish_movie=False,scan_folder=None):
        nonlocal guide_epoch
        if busy:return
        guide_epoch+=1
        epoch=guide_epoch;slot=auto_slot;initial_folder=progress_folder
        try:snapshot=capture_workspace();draft_hint=current_draft_hint(snapshot);stamp=command_route_stamp()
        except (ValueError,TypeError) as error:
            messagebox.showwarning("Tiến độ sản xuất",str(error),parent=window);return
        dispatched=False
        def dispatch_scanned_step(action,folder=None,action_hint=None):
            nonlocal dispatched
            if not active or busy or dispatched or guide_epoch!=epoch or auto_slot is not slot:return
            # The modal scan is a snapshot, not permission to run against a changed planner.
            try:unchanged=command_route_stamp()==stamp and capture_workspace()==snapshot
            except (TypeError,ValueError,OSError):unchanged=False
            if not unchanged:
                messagebox.showwarning("Tiến độ sản xuất","Hồ sơ hoặc thiết lập đã thay đổi từ lần quét. Mở Tiến độ sản xuất và quét lại.",parent=window);return
            if action=="draft-export" and on_checked_export is None:
                messagebox.showwarning("Xuất nháp hậu kỳ","Cần mở Creative Studio để dùng bước này.",parent=window);return
            dispatched=True
            from production_assistant import GUIDED_RETURN_ACTIONS,guided_return_callback
            if finish_movie and action in GUIDED_RETURN_ACTIONS:
                def current():
                    if not active or busy or guide_epoch!=epoch or auto_slot is not slot:return False
                    try:return window.grab_current() in (window,None)
                    except (tk.TclError,KeyError):return False
                def rescan():
                    # Preserve the folder explicitly selected in the guided scan when
                    # a user cancels before saving it. A changed planner folder wins.
                    chosen=progress_folder
                    if action not in ("assistant","local-plan") and chosen==initial_folder and folder is not None:
                        chosen=folder
                    production_overview(finish_movie=True,scan_folder=chosen)
                on_return=guided_return_callback(window.after_idle,current,rescan)
                perform_production_step(action,folder,action_hint,on_return=on_return)
            else:perform_production_step(action,folder,action_hint)
        open_production_progress(window,palette,snapshot,folder=scan_folder if finish_movie and scan_folder is not None else progress_folder,receipt=last_movie_receipt,
                                 model_selected=selected_local_model(),local_confirmed=consent.get(),
                                 on_action=dispatch_scanned_step,smoke=smoke,draft_hint=draft_hint,export_linked_draft=export_linked_draft,finish_movie=finish_movie)
    review_button=ttk.Menubutton(status_row,text="Kiểm tra phim")
    review_menu=tk.Menu(review_button,tearoff=False)
    review_menu.add_command(label="Tiến độ sản xuất…",command=production_overview)
    review_menu.add_command(label="Hoàn thiện phim…",command=lambda:production_overview(finish_movie=True))
    review_menu.add_command(label="Kiểm tra kế hoạch",command=review)
    review_menu.add_command(label="Kiểm tra nguồn video…",command=lambda:review(True))
    review_menu.add_command(label="Tiến độ từng cảnh…",command=lambda:progress_dialog(),state="disabled")
    review_menu.add_command(label="Cập nhật phong cách vào cảnh…",command=lambda:attach_style(),state="disabled")
    review_menu.add_command(label="ComfyUI: tạo cảnh thiếu/làm lại…",command=lambda:start_comfy(pending=True),state="disabled")
    review_menu.add_command(label="Dựng từ clip đã có…",command=lambda:start_movie(existing_only=True))
    review_menu.add_command(label="Kinh nghiệm phim vừa xuất…",command=lambda:review_last_movie(),state="disabled")
    review_menu.add_command(label="Phục hồi lần dựng vừa lỗi…",command=lambda:review_movie_failure(),state="disabled")
    review_menu.add_command(label="Mở nháp hậu kỳ đã lưu…",command=lambda:perform_production_step("draft-resume"))
    review_menu.add_command(label="Mở nhật ký phục hồi dựng phim…",command=lambda:open_movie_recovery_file())
    review_button.configure(menu=review_menu);review_button.pack(side="right")
    finish_button=ttk.Button(status_row,text="Hoàn thiện phim",command=lambda:production_overview(finish_movie=True))
    finish_button.pack(side="right",padx=(4,4))
    status_label=ttk.Label(status_row,textvariable=status,style="Status.TLabel",wraplength=460)
    status_label.pack(side="left",fill="x",expand=True)
    status_row.bind("<Configure>",lambda e:status_label.configure(wraplength=max(180,e.width-review_button.winfo_reqwidth()-finish_button.winfo_reqwidth()-20)))
    scene_progress=None;progress_folder=None;last_movie_receipt=None;last_movie_failure=None;last_post_draft=None
    events=queue.Queue();busy=False;plan=None;used_skill=None;active=True;poll_id=None;batch_cancel=threading.Event();busy_kind=None;pending_skill=None
    guide_epoch=0;pending_guided_return=None
    def mark(text,kind="normal"):
        status.set(text);status_label.configure(style="Status.TLabel" if kind=="normal" else kind.capitalize()+".Status.TLabel")
    def set_busy(value):
        nonlocal busy
        busy=value
        for button in (detect,generate,save_json,save_prompts,comfy_button,open_json,folder_button,movie_button,memory_button,assistant_button,reference_button,style_button,review_button,workspace_button,planning_command_button,finish_button):button.configure(state="disabled" if value else "normal")
        for combo in (model,skill,count,ratio,source_combo,provider_combo):combo.configure(state="disabled" if value else "readonly")
        check.configure(state="disabled" if value else "normal")
        for entry in (port_entry,token_entry):entry.configure(state="disabled" if value else "normal")
        idea.configure(state="disabled" if value else "normal")
        for label in ("Tiến độ từng cảnh…","Cập nhật phong cách vào cảnh…","ComfyUI: tạo cảnh thiếu/làm lại…"):
            review_menu.entryconfigure(label,state="disabled" if value or plan is None else "normal")
        review_menu.entryconfigure("Kinh nghiệm phim vừa xuất…",state="disabled" if value or last_movie_receipt is None else "normal")
        review_menu.entryconfigure("Phục hồi lần dựng vừa lỗi…",state="disabled" if value or last_movie_failure is None else "normal")
        if not value and plan is None:
            save_json.configure(state="disabled");save_prompts.configure(state="disabled");comfy_button.configure(state="disabled");folder_button.configure(state="disabled")
        update_movie_button()
    def update_movie_button(*_):
        movie_button.configure(state="disabled" if busy or (source_mode.get()=="ComfyUI cục bộ" and plan is None) else "normal")
    def launch(kind,fn,*,on_return=None):
        nonlocal busy_kind,pending_guided_return
        if busy:return
        if kind!="models" and not checkpoint_now(force=True):
            messagebox.showwarning("Tự lưu chưa thành công","Chưa bắt đầu tác vụ. Lưu điểm tiếp tục thủ công hoặc tắt tự lưu trong Hồ sơ phim rồi thử lại.",parent=window);return
        busy_kind=kind;pending_guided_return=on_return
        set_busy(True);mark("Đang kiểm tra mô hình…" if kind=="models" else "AI đang lập cảnh trên máy…" if kind=="plan" else "Đang chuẩn bị phim…" if kind=="movie" else "Đang xác minh dấu duyệt clip…" if kind=="review-existing" else "Đang kiểm tra workflow ComfyUI…","warning")
        stop_comfy.configure(text="Dừng phim" if kind=="movie" else "Dừng chờ",state="normal" if kind in ("comfy","comfy-pending","movie","review-existing") else "disabled")
        def task():
            try:events.put((kind,fn()))
            except Exception as error:
                from comfy_bridge import BatchInterrupted,MovieInterrupted
                events.put(("batch-interrupted",error) if isinstance(error,BatchInterrupted) else ("movie-interrupted",error) if isinstance(error,MovieInterrupted) else ("error",str(error)))
        threading.Thread(target=task,daemon=True).start()
        return True
    def current_provider():
        if provider_name.get()=="Ollama trực tiếp":
            return OllamaProvider()
        if provider_name.get()!="Open WebUI cục bộ":
            raise ValueError("Chọn bộ não AI được hỗ trợ.")
        if not consent.get():
            raise ValueError("Xác nhận Open WebUI tin cậy, chỉ dùng Ollama cục bộ, đã tắt Cloud và công cụ ngoài.")
        try:
            number=int(port.get())
        except ValueError:
            raise ValueError("Cổng Open WebUI phải là số.") from None
        return OpenWebUIProvider(number,token.get(),list_models)

    def reset_provider(*_):
        if busy:return
        consent.set(False)
        model.configure(values=());model.set("")
        if provider_name.get()=="Open WebUI cục bộ":
            credentials.pack(fill="x",after=provider_row,pady=(0,4))
            check.configure(text="Tôi đã tắt Cloud, công cụ ngoài và tin cậy máy chủ cục bộ")
            provider_hint.set("Chỉ nhận tên trùng với Ollama GGUF cục bộ. Open WebUI có thể chuyển tiếp dữ liệu nếu cấu hình sai; Creative Studio không xác minh được. Key chỉ giữ trong cửa sổ.")
        else:
            credentials.pack_forget()
            if token.get():token.set("")
            check.configure(text="Tôi đã tắt Ollama Cloud và khởi động lại Ollama")
            provider_hint.set("Chỉ dùng mô hình GGUF đã cài trên máy. Không tự tải mô hình hoặc đổi nhà cung cấp.")
        mark("Chọn mô hình của bộ não AI hiện tại.")

    def detect_models():
        try:provider=current_provider()
        except ValueError as error:
            messagebox.showwarning("Kết nối AI",str(error),parent=window);return
        model.configure(values=());model.set("")
        launch("models",provider.models)

    provider_combo.bind("<<ComboboxSelected>>",reset_provider)
    planner_trace=scoped_variable_traces(window)
    for var in (port,token):
        planner_trace(var,reset_provider)
    def generate_plan(*,on_return=None):
        nonlocal pending_skill
        if not consent.get():
            messagebox.showwarning("Chưa xác nhận","Xác nhận bộ não AI chỉ chạy cục bộ trước khi gửi ý tưởng.",parent=window);return
        content=idea.get("1.0","end-1c")
        chosen=next((s for s in skills if s["title"]==skill.get()),None)
        if chosen is None:chosen=next(s for s in skills if s["id"]==suggest_skill(content,skills))
        if not content.strip() or not model.get():
            messagebox.showwarning("Thiếu thông tin","Nhập ý tưởng và chọn mô hình.",parent=window);return
        if plan is not None and not messagebox.askyesno("Tạo danh sách mới","Thay danh sách đang mở nếu AI trả về kết quả hợp lệ?",parent=window):return
        try:provider=current_provider()
        except ValueError as error:
            messagebox.showwarning("Kết nối AI",str(error),parent=window);return
        pending_skill=chosen
        args=(content,int(count.get()),ratio.get(),chosen,model.get(),True,provider)
        reference=memory
        if (reference["characters"] or reference["notes"]) and not messagebox.askyesno(
                "Dùng bộ nhớ nhân vật","Gửi bộ nhớ văn bản đang áp dụng cùng ý tưởng tới bộ não AI đã chọn và gắn ràng buộc vào prompt từng cảnh?",parent=window):return
        pacing=reference_profile
        if pacing is not None and not messagebox.askyesno("Dùng hồ sơ video tham chiếu",
                "Gửi thống kê nhịp dựng và hình ảnh tổng hợp cùng ý tưởng? Không gửi video, âm thanh hoặc mốc cắt.",parent=window):return
        direction=style_profile
        selected_experience=experience_profile
        if selected_experience is not None:
            try:experience_context(selected_experience,int(count.get()),ratio.get())
            except ValueError as error:
                messagebox.showwarning("Kinh nghiệm",str(error)+" Mở Trợ lý sản xuất để duyệt lại hoặc bỏ duyệt.",parent=window);return
            if not messagebox.askyesno("Dùng kinh nghiệm","Gửi gợi ý hậu kỳ đã duyệt (không gửi tên phim, đường dẫn hoặc lời thoại) tới bộ não AI đã chọn?\n"+settings_text(selected_experience),parent=window):return
        return launch("plan",lambda:create_plan_with_provider(*args,memory=reference,reference=pacing,style=direction,experience=selected_experience),on_return=on_return)
    def set_experience(value):
        nonlocal experience_profile
        experience_profile=dict(value) if value is not None else None
        assistant_button.configure(text="Trợ lý sản xuất ✓" if experience_profile is not None else "Trợ lý sản xuất")
        mark("Đã duyệt kinh nghiệm cho AI lập cảnh." if experience_profile is not None else "Đã bỏ kinh nghiệm khỏi yêu cầu AI.")
    def planning_action(action,value=None):
        from production_assistant import production_action_route
        return production_action_route(action,has_idea=bool(value["idea"].strip() if value is not None else idea.get("1.0","end-1c").strip()),
            model_selected=selected_local_model(),local_confirmed=consent.get(),plan_open=plan is not None,
            source=value["source"] if value is not None else source_mode.get(),has_failure=last_movie_failure is not None,
            has_draft=bool(current_draft_hint()) and (action!="draft-export" or on_checked_export is not None) if action in ("draft-resume","draft-export") else False)
    def command_route_stamp():
        # Session-only guard. Do not retain or record the API key itself.
        import hashlib
        return (idea.get("1.0","end-1c"),skill.get(),count.get(),ratio.get(),source_mode.get(),
                provider_name.get(),model.get(),selected_local_model(),consent.get(),port.get(),
                hashlib.sha256(token.get().encode("utf-8","surrogatepass")).digest(),
                progress_folder,id(plan),id(scene_progress),id(memory),id(reference_profile),id(style_profile),
                id(experience_profile),id(last_movie_failure),id(last_post_draft))
    def apply_planning_command(command,owner):
        from production_assistant import resolve_production_command,COMMAND_ACTIONS
        if busy:return False
        proposal=None;invalid_styles=0
        try:
            resolved=resolve_production_command(command,skills,defaults={"skill":skill.get(),"count":int(count.get()),
                                                                          "ratio":ratio.get(),"source":source_mode.get()})
            value=resolved["settings"];action=resolved["action"]
            target,route_note=planning_action(action,value)
            if target=="blocked":raise ValueError(route_note)
            if target=="local-plan":route_note+=f"\nBộ não: {provider_name.get()} · {model.get()}"
            if value is not None and value["style_mode"]=="learn":
                from style_library import library_folder,list_entries,planning_style_proposal,planning_style_preview
                entries,invalid_styles=list_entries(library_folder())
                proposal=planning_style_proposal(entries,value["skill"],reference_profile,style_profile,style_skill)
        except (ValueError,OSError) as error:
            messagebox.showwarning("Lệnh sản xuất",str(error),parent=owner);return False
        if value is None:
            if not messagebox.askyesno("Thực hiện lệnh",COMMAND_ACTIONS[action]+"\n"+route_note+
                    "\nGiữ nguyên ý tưởng, Skill, nguồn và thiết lập phim. Tiếp tục?",parent=owner):return False
            return (action,target,command_route_stamp())
        summary=f"{value['skill_title']} · {value['count']} cảnh · {value['ratio']}\n{value['source']}\n{value['reason']}"
        if value.get("natural"):
            summary+="\nĐã nhận lệnh rút gọn; ‘Tạo phim’ bắt đầu bằng lập cảnh, không tự dựng toàn bộ."
            if value.get("inherited"):summary+="\nDùng thiết lập hiện tại cho: "+", ".join(value["inherited"])+"."
            excerpt=" ".join(value["idea"].split())
            summary+="\nÝ tưởng được nhận: "+excerpt[:220]+("…" if len(excerpt)>220 else "")
        if plan is not None:summary+="\nDanh sách cảnh đang mở được giữ nguyên; tạo danh sách mới là bước riêng."
        if proposal is not None:
            summary+="\n\nPhong cách đề xuất — duyệt cho phim:\n"+planning_style_preview(proposal)
            if style_profile is not None:summary+="\nThay phong cách dự án đang dùng (không sửa cảnh đã tạo)."
            if invalid_styles:summary+=f"\n{invalid_styles} hồ sơ lỗi bị bỏ qua, giữ nguyên tệp."
        elif style_profile is not None and style_skill not in (None,"general",value["skill"]):
            summary+="\nPhong cách đã duyệt thuộc Skill khác; kiểm tra lại trong Trợ lý sản xuất."
        if experience_profile is not None:
            try:experience_context(experience_profile,value["count"],value["ratio"])
            except ValueError:summary+="\nKinh nghiệm hậu kỳ hiện tại không tương thích; duyệt lại hoặc bỏ trước khi lập cảnh AI."
        summary+="\n\nBước: "+COMMAND_ACTIONS[action]+". "+route_note
        if not messagebox.askyesno("Nạp lệnh sản xuất",summary+
                "\nNạp ý tưởng và thiết lập; nếu có bước tiếp theo, mở đúng chức năng đã chọn với các kiểm tra/xác nhận sẵn có. Tiếp tục?",parent=owner):return False
        idea.delete("1.0","end");idea.insert("1.0",value["idea"])
        skill.set(value["skill_title"]);count.set(str(value["count"]));ratio.set(value["ratio"]);source_mode.set(value["source"])
        if proposal is not None:approve_assistant_style(proposal["style"],proposal["references"],proposal["skill"])
        update_movie_button()
        mark("Đã nạp lệnh · "+value["skill_title"]+(" · đã duyệt phong cách." if proposal else ".")+" "+COMMAND_ACTIONS[action]+".","success")
        return (action,target,command_route_stamp())
    def dispatch_planning_command(approved,handler=perform_production_step):
        if busy:return False
        action,approved_target,stamp=approved
        target,note=planning_action(action)
        if target=="blocked" or target!=approved_target or command_route_stamp()!=stamp:
            messagebox.showwarning("Lệnh sản xuất","Trạng thái đã thay đổi sau khi duyệt. Kiểm tra và xác nhận lại lệnh.\n"+note,parent=window);return False
        if target!="load":
            handler(target,progress_folder if target in ("movie-existing","comfy-pending","approval-review") else None)
        return True
    def planning_command_dialog(*,smoke=False,initial_command=None):
        from production_assistant import planning_command_text,COMMAND_ACTIONS
        if busy:return
        dialog=tk.Toplevel(window);dialog.title("Điều phối sản xuất bằng câu lệnh");dialog.geometry("670x440")
        dialog.minsize(480,300);dialog.transient(window);dialog.grab_set()
        area=ttk.Frame(dialog,padding=12);area.pack(fill="both",expand=True)
        ttk.Label(area,text="Ví dụ: Tạo phim tình cảm 8 cảnh 9:16 bằng Flow về Đinh và Ninh. Có thể gõ lệnh ngắn (Tiếp tục phim…) hoặc dùng mẫu; nội dung phim không phải lệnh.",
                  wraplength=420).pack(anchor="w",pady=(0,8))
        quick_row=ttk.Frame(area);quick_row.pack(fill="x",pady=(0,6))
        quick=tk.StringVar()
        quick_values=[name for key,name in COMMAND_ACTIONS.items() if key!="load"]
        quick_combo=ttk.Combobox(quick_row,textvariable=quick,values=quick_values,state="readonly",width=27)
        quick_combo.pack(side="left",fill="x",expand=True)
        host=ttk.Frame(area);host.pack(fill="both",expand=True)
        editor=tk.Text(host,wrap="word",width=1,height=7,padx=8,pady=5,bg=palette["field"],fg=palette["text"],insertbackground=palette["text"],font=("Segoe UI",11))
        bar=ttk.Scrollbar(host,orient="vertical",command=editor.yview);editor.configure(yscrollcommand=bar.set)
        bar.pack(side="right",fill="y");editor.pack(side="left",fill="both",expand=True)
        def template():
            return planning_command_text(idea.get("1.0","end-1c"),skill.get(),count.get(),ratio.get(),source_mode.get())
        draft_baseline=template() if initial_command is None else initial_command
        def set_text(value):
            nonlocal draft_baseline
            current=editor.get("1.0","end-1c")
            if current.strip() and current!=draft_baseline and not messagebox.askyesno("Thay nội dung lệnh","Thay lệnh đang soạn? Không đổi hồ sơ phim.",parent=dialog):return
            editor.delete("1.0","end");editor.insert("1.0",value);draft_baseline=value
        quick_button=ttk.Button(quick_row,text="Dùng lệnh nhanh",command=lambda:set_text(quick.get()) if quick.get() in quick_values else None)
        quick_button.pack(side="right",padx=(6,0))
        quick.set(quick_values[0])
        editor.insert("1.0",draft_baseline)
        controls=ttk.Frame(area);controls.pack(fill="x",pady=(8,0))
        def close_dialog():
            dialog.destroy();window.grab_set()
        def apply():
            action=apply_planning_command(editor.get("1.0","end-1c"),dialog)
            if action:
                close_dialog()
                dispatch_planning_command(action)
        ttk.Button(controls,text="Hủy",command=close_dialog).pack(side="left")
        template_button=ttk.Button(controls,text="Mẫu lập cảnh",command=lambda:set_text(template()))
        template_button.pack(side="left",padx=5)
        apply_button=ttk.Button(controls,text="Kiểm tra và thực hiện",style="Primary.TButton",command=apply)
        apply_button.pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW",close_dialog)
        if smoke:
            from unittest.mock import patch
            dialog.geometry("480x300");dialog.update_idletasks();dialog.update()
            if not all(w.winfo_ismapped() for w in (editor,bar,quick_combo,quick_button,template_button,apply_button)):
                raise RuntimeError("Production command controls not visible")
            if editor.get("1.0","end-1c")!=draft_baseline:
                raise RuntimeError("Production command draft not preserved")
            quick.set(COMMAND_ACTIONS["continue"]);quick_button.invoke()
            if editor.get("1.0","end-1c")!=COMMAND_ACTIONS["continue"]:raise RuntimeError("Quick command not inserted")
            editor.insert("end"," chỉnh sửa")
            with patch.object(messagebox,"askyesno",return_value=False):template_button.invoke()
            if editor.get("1.0","end-1c")!=COMMAND_ACTIONS["continue"]+" chỉnh sửa":
                raise RuntimeError("Declined replacement lost edited command")
            close_dialog()

    def manual_assistant(*,on_return=None):
        if busy:return
        content=idea.get("1.0","end-1c")
        chosen=next((x for x in skills if x["title"]==skill.get()),None)
        if chosen is None:chosen=next(x for x in skills if x["id"]==suggest_skill(content,skills))
        def use_manual_plan(value):
            nonlocal plan,used_skill
            if plan is not None and not messagebox.askyesno("Dùng danh sách mới","Thay danh sách cảnh đang mở bằng kết quả JSON đã kiểm tra?",parent=window):return False
            plan,used_skill=value,chosen
            skill.set(chosen["title"]);count.set(str(len(value["shots"])));ratio.set(value["ratio"])
            show_plan();set_busy(False)
            return True
        try:
            open_production_assistant(window,palette,content,int(count.get()),ratio.get(),chosen,
                                      source_mode.get(),memory,use_manual_plan,reference=reference_profile,style=style_profile,
                                      experience=experience_profile,audio_hint=audio_hint,on_experience=set_experience,on_editor_settings=on_editor_settings,
                                      on_style=approve_assistant_style,provider=provider_name.get(),
                                      model_selected=bool(model.get()) and model.get() in model.cget("values"),
                                      local_confirmed=consent.get(),plan_open=plan is not None,on_close=on_return)
            return True
        except ValueError as error:
            messagebox.showwarning("Trợ lý sản xuất",str(error),parent=window)
    def attach_style():
        nonlocal plan,scene_progress
        if plan is None or busy:return
        try:new_plan,new_progress,changed=update_style(plan,sync_progress(scene_progress,plan),style_profile)
        except ValueError as error:
            messagebox.showwarning("Cập nhật phong cách",str(error),parent=window);return
        if not changed:
            mark("Prompt cảnh đã khớp lựa chọn phong cách; không đổi tiến độ.","success");return
        warning=(" Phong cách được lưu từ Skill khác với danh sách." if style_profile is not None and
                 style_skill not in (None,"general",plan["skillId"]) else "")
        action="Gắn phong cách "+style_profile["name"] if style_profile is not None else "Bỏ dòng phong cách đã gắn"
        if not messagebox.askyesno("Cập nhật phong cách",action+" vào prompt cảnh "+", ".join(map(str,changed))+
                                   "?"+warning+" Các cảnh thay đổi sẽ được đánh dấu làm lại và mất dấu duyệt cũ. "
                                   "Không xóa clip, đổi âm thanh hay gọi AI.",parent=window):return
        plan,scene_progress=new_plan,new_progress
        show_plan()
        mark(f"Đã cập nhật {len(changed)} cảnh. Lưu hồ sơ phim để giữ prompt và cờ làm lại.","success")
    def sync_scene_progress():
        nonlocal scene_progress,progress_folder
        updated=sync_progress(scene_progress,plan)
        if updated!=scene_progress:progress_folder=None
        scene_progress=updated
    def progress_dialog(*,smoke=False,folder_hint=None,batch_hint=None,job_hint=None,initial_filter="all",on_return=None):
        nonlocal scene_progress,progress_folder
        if plan is None or busy:return
        sync_scene_progress()
        def updated(value,folder):
            nonlocal scene_progress,progress_folder
            scene_progress=value;progress_folder=folder
            mark(f"Tiến độ: {len(value['redo'])} làm lại · {len(value.get('approved',[]))} dấu duyệt lưu. Lưu hồ sơ phim để giữ trạng thái.")
        def revised(new_plan,new_progress,folder):
            nonlocal plan,scene_progress,progress_folder
            plan,scene_progress,progress_folder=new_plan,new_progress,folder
            show_plan()
        open_scene_progress(window,palette,plan,used_skill,scene_progress,updated,folder=folder_hint if folder_hint is not None else progress_folder,on_edit=revised,on_play=on_play,smoke=smoke,batch_hint=batch_hint,job_hint=job_hint,initial_filter=initial_filter,on_close=on_return)
        return True
    def show_plan():
        sync_scene_progress()
        result.configure(state="normal");result.delete("1.0","end")
        result.insert("1.0",prompt_pack(plan,used_skill));result.configure(state="disabled")
        mark(f"Đã có {len(plan['shots'])} cảnh · {plan['ratio']} · {used_skill['title']}. Kiểm tra trước khi tạo/nhập clip.","success")
    def capture_workspace():
        selected=next((x["id"] for x in skills if x["title"]==skill.get()),None)
        progress=sync_progress(scene_progress,plan)
        extra={"sceneProgress":progress} if progress and (progress["redo"] or progress.get("approved")) else {}
        version=3 if progress and progress.get("approved") else 2 if extra else 1
        return validate_workspace({"schemaVersion":version,"kind":KIND,"idea":idea.get("1.0","end-1c"),
            "skillId":selected,"count":int(count.get()),"ratio":ratio.get(),"source":source_mode.get(),
            "memory":memory,"reference":reference_profile,"style":style_profile,"styleReferences":style_references,
            "styleSkill":style_skill,"experience":experience_profile,"plan":plan,**extra},skills)
    def current_draft_hint(state=None,folder=None):
        state=capture_workspace() if state is None else state
        folder=progress_folder if folder is None else folder
        return matching_draft_hint(last_post_draft,state,folder,skills)
    auto_enabled=tk.BooleanVar(value=True)
    auto_slot=AutoResume();auto_baseline=None;auto_failed=False;auto_id=None
    def checkpoint_now(*,force=False):
        nonlocal auto_failed,auto_baseline
        if smoke or not auto_enabled.get():return True
        try:
            state=capture_workspace()
            draft=current_draft_hint(state)
            current=(state,progress_folder,draft)
            if not force and current==auto_baseline:return True
            if progress_folder is None and state["plan"] is None and not state["idea"].strip() and not state["memory"]["characters"] and not state["memory"]["notes"] and not state["style"] and not state["reference"] and not state["experience"]:return True
            auto_slot.write(state,progress_folder,skills,draft_hint=draft)
            from copy import deepcopy
            auto_baseline=deepcopy(current);auto_failed=False
            return True
        except (OSError,ValueError,TypeError) as error:
            if not auto_failed:mark("Tự lưu chưa thành công: "+str(error),"warning")
            auto_failed=True
            return False
    def rotate_autosave():
        nonlocal auto_slot,auto_baseline,auto_failed
        if not checkpoint_now():
            messagebox.showwarning("Tự lưu chưa thành công","Giữ hồ sơ đang mở. Lưu thủ công hoặc tắt tự lưu trước khi mở hồ sơ khác.",parent=window);return False
        auto_slot=AutoResume();auto_baseline=None;auto_failed=False
        return True
    def auto_tick():
        nonlocal auto_id
        if not active:return
        if not busy:checkpoint_now()
        auto_id=window.after(5000,auto_tick)
    def open_autosave():
        if busy:return
        folder=autosave_folder()
        try:listing=list_autosave_records(folder,skills)
        except (ValueError,OSError) as error:
            if messagebox.askyesno("Không đọc được danh sách tự lưu",str(error)+"\nChọn tệp điểm tiếp tục thủ công?",parent=window):
                return open_checkpoint()
            return False
        chosen=choose_autosave_record(window,palette,listing)
        if chosen is None:return False
        mode,record=chosen
        if mode=="browse":return open_checkpoint(initialdir=folder if folder.is_dir() else None)
        def verify():return load_autosave_record(folder,record,skills)
        try:value=verify()
        except (ValueError,OSError) as error:messagebox.showwarning("Không mở được bản tự lưu",str(error),parent=window);return False
        return apply_checkpoint(value,window,snapshot_guard=verify)
    def new_batch_checkpoint():
        # A separate slot is written by the worker before any prompt is sent.
        # Its captured state contains no Tk variables or API credentials.
        if smoke or not auto_enabled.get():return None
        snapshot=capture_workspace()
        slot=AutoResume()
        def created(folder):
            slot.write(snapshot,folder,skills)
            events.put(("batch-location",folder))
        return created
    def restore_workspace(value):
        nonlocal plan,used_skill,style_references,style_skill,scene_progress,progress_folder,last_movie_receipt,last_movie_failure,last_post_draft,guide_epoch
        value=validate_workspace(value,skills)
        guide_epoch+=1
        idea.delete("1.0","end");idea.insert("1.0",value["idea"])
        skill.set(next((x["title"] for x in skills if x["id"]==value["skillId"]),values[0]))
        count.set(str(value["count"]));ratio.set(value["ratio"]);source_mode.set(value["source"])
        apply_memory(value["memory"]);apply_reference(value["reference"]);apply_style(value["style"])
        style_references=value["styleReferences"];style_skill=value["styleSkill"]
        set_experience(value["experience"])
        provider_name.set("Ollama trực tiếp");token.set("");port.set("8080");reset_provider()
        plan=value["plan"];scene_progress=sync_progress(value.get("sceneProgress"),plan);progress_folder=None
        last_movie_receipt=last_movie_failure=last_post_draft=None
        used_skill=next((x for x in skills if plan is not None and x["id"]==plan["skillId"]),None)
        if plan is not None:show_plan()
        else:
            result.configure(state="normal");result.delete("1.0","end");result.configure(state="disabled")
        set_busy(False)
        warnings=workspace_warnings(value)
        mark(("Đã mở hồ sơ phim. "+" ".join(warnings)) if warnings else
             ("Đã mở hồ sơ và danh sách cảnh cuối đã lưu." if plan is not None else "Đã mở hồ sơ phim.")+" Kết nối AI lại khi cần.",
             "warning" if warnings else "success")
    def save_planning():
        path=filedialog.asksaveasfilename(parent=window,title="Lưu hồ sơ phim mới",defaultextension=".cplan.json",
            initialfile="creative-studio.cplan.json",filetypes=[("Hồ sơ phim","*.cplan.json")])
        if not path:return
        try:save_workspace(path,capture_workspace(),skills)
        except Exception as error:messagebox.showerror("Không lưu được hồ sơ phim",str(error),parent=window);return
        mark("Đã lưu hồ sơ phim: "+Path(path).name,"success")
    def open_planning():
        path=filedialog.askopenfilename(parent=window,title="Mở hồ sơ phim",filetypes=[("Hồ sơ phim","*.cplan.json")])
        if not path:return
        try:value=load_workspace(path,skills)
        except Exception as error:messagebox.showerror("Không mở được hồ sơ phim",str(error),parent=window);return
        if not messagebox.askyesno("Mở hồ sơ phim","Thay phần lập phim đang mở? Thư viện chung và clip gốc không thay đổi.",parent=window):return
        if not rotate_autosave():return
        restore_workspace(value)
    def save_checkpoint():
        if busy:return
        try:value=capture_workspace()
        except (ValueError,TypeError) as error:messagebox.showwarning("Điểm tiếp tục",str(error),parent=window);return
        detail="Lưu cả gợi ý thư mục clip đang chọn (đường dẫn cục bộ)?" if progress_folder else "Chọn một thư mục clip để lưu kèm điểm tiếp tục?"
        choice=messagebox.askyesnocancel("Lưu điểm tiếp tục",detail+
            "\nCó: lưu gợi ý thư mục và nháp hậu kỳ khớp hồ sơ (nếu có). Không: chỉ lưu hồ sơ. Hủy: không lưu. Không gửi AI hay lưu API key.",parent=window)
        if choice is None:return
        folder=progress_folder if choice else None
        if choice and folder is None:
            folder=filedialog.askdirectory(parent=window,title="Chọn thư mục bộ clip đang làm")
            if not folder:return
        path=filedialog.asksaveasfilename(parent=window,title="Lưu điểm tiếp tục mới",defaultextension=".cresume.json",
            initialfile="creative-studio.cresume.json",filetypes=[("Điểm tiếp tục cục bộ","*.cresume.json")])
        if not path:return
        try:save_resume(path,value,folder,skills,draft_hint=last_post_draft if choice else None)
        except (ValueError,OSError) as error:messagebox.showerror("Không lưu được điểm tiếp tục",str(error),parent=window);return
        mark("Đã lưu điểm tiếp tục: "+Path(path).name,"success")
    def apply_checkpoint(value,owner,*,snapshot_guard=None):
        nonlocal progress_folder,last_post_draft
        def unchanged():
            if snapshot_guard is None:return True
            try:snapshot_guard();return True
            except (OSError,ValueError) as error:
                messagebox.showwarning("Bản tự lưu đã thay đổi",str(error)+"\nGiữ hồ sơ đang mở.",parent=owner);return False
        hint=value["folderHint"];folder=None
        if hint is not None:
            choice=messagebox.askyesnocancel("Mở điểm tiếp tục",
                "Thay hồ sơ đang mở và kiểm tra thư mục cục bộ đã lưu?\n"+hint+
                "\nCó: nạp hồ sơ và dùng gợi ý thư mục (gắn nháp hậu kỳ nếu khớp, chưa mở tệp). Không: nạp hồ sơ không dùng thư mục/nháp. Hủy: giữ nguyên.",parent=owner)
            if choice is None:return False
            if not unchanged():return False
            if choice:
                try:folder=confirmed_resume_folder(hint)
                except (ValueError,OSError):
                    if not messagebox.askyesno("Thư mục không còn dùng được","Mở hồ sơ mà không dùng gợi ý thư mục? Chọn thư mục mới trong Tiến độ sản xuất.",parent=owner):return False
        elif not messagebox.askyesno("Mở điểm tiếp tục","Thay hồ sơ đang mở? Không thay clip nguồn hoặc gọi AI.",parent=owner):return False
        if not unchanged():return False
        if not rotate_autosave():return False
        if not unchanged():return False
        restore_workspace(value["workspace"]);progress_folder=folder
        last_post_draft=matching_draft_hint(value.get("draftHint"),capture_workspace(),folder,skills)
        mark("Đã mở điểm tiếp tục. "+("Đã chọn thư mục gợi ý; chưa xác minh clip." if folder else "Chọn thư mục clip khi cần.")+
             (" Có nháp hậu kỳ; dùng Tiếp tục hậu kỳ đã lưu (chưa kiểm tra tệp)." if last_post_draft else " Mở Tiến độ sản xuất để tiếp tục."),"success")
        return True
    def open_checkpoint(*,initialdir=None):
        if busy:return
        options={"initialdir":str(initialdir)} if initialdir is not None else {}
        path=filedialog.askopenfilename(parent=window,title="Mở điểm tiếp tục",filetypes=[("Điểm tiếp tục cục bộ","*.cresume.json")],**options)
        if not path:return
        try:value=load_resume(path,skills)
        except (ValueError,OSError) as error:messagebox.showerror("Không mở được điểm tiếp tục",str(error),parent=window);return
        return apply_checkpoint(value,window)
    def open_saved():
        nonlocal plan,used_skill
        path=filedialog.askopenfilename(parent=window,title="Mở danh sách cảnh đã lưu",filetypes=[("JSON","*.json")])
        if not path:return
        try:new_plan,new_skill=load_saved_plan(path,skills)
        except Exception as error:
            messagebox.showerror("Không mở được danh sách cảnh",str(error),parent=window);return
        if plan is not None and not messagebox.askyesno("Mở danh sách khác","Thay danh sách cảnh đang mở?",parent=window):return
        if not rotate_autosave():return
        plan,used_skill=new_plan,new_skill
        apply_memory(empty_memory())  # A saved plan can contain prompt blocks, not the separate editable memory.
        apply_reference(None)
        apply_style(None)
        set_experience(None)
        count.set(str(len(plan["shots"])));ratio.set(plan["ratio"]);skill.set(used_skill["title"])
        idea.delete("1.0","end")
        show_plan();set_busy(False)
    def confirm_saved_plan():
        selected=next((x["id"] for x in skills if x["title"]==skill.get()),None)
        if plan_settings_mismatch(plan,int(count.get()),ratio.get(),selected):
            return messagebox.askyesno("Thiết lập khác danh sách cảnh",
                f"Danh sách đang mở có {len(plan['shots'])} cảnh · {plan['ratio']} · {used_skill['title']}. "
                f"Bạn đang chọn {count.get()} cảnh · {ratio.get()} · {skill.get()}. "
                "Tiếp tục dùng danh sách đang mở, thay vì thiết lập hiện tại?",parent=window)
        return True
    def confirm_redo():
        current=sync_progress(scene_progress,plan)
        if current and current["redo"]:
            numbers=", ".join(map(str,current["redo"]))
            return messagebox.askyesno("Cảnh cần làm lại",f"Cảnh {numbers} đang được đánh dấu làm lại. Vẫn dùng clip hiện có?",parent=window)
        return True
    def import_folder():
        if not plan or not confirm_saved_plan() or not confirm_redo():return
        path=filedialog.askdirectory(parent=window,title="Chọn thư mục chứa shot-001.mp4, shot-002.mp4…")
        if not path:return
        try:clips=find_scene_clips(path,len(plan["shots"]))
        except Exception as error:
            messagebox.showerror("Chưa đủ bộ cảnh",str(error),parent=window);return
        if not on_clips:
            mark(f"Đủ {len(clips)} tệp đúng số cảnh.","success");return
        if not messagebox.askyesno("Nhập bộ clip",f"Nhập {len(clips)} tệp theo số cảnh 1–{len(clips)}, tỷ lệ {plan['ratio']}? Tệp gốc giữ nguyên.",parent=window):return
        try:
            if on_clips(clips,plan["ratio"]):close()
        except Exception as error:messagebox.showerror("Không nhập được clip",str(error),parent=window)
    def save(kind):
        if not plan:return
        suffix=".json" if kind=="json" else ".txt"
        path=filedialog.asksaveasfilename(parent=window,defaultextension=suffix,initialfile="creative-studio-scenes"+suffix,
            filetypes=[("JSON","*.json")] if kind=="json" else [("Văn bản","*.txt")])
        if not path:return
        try:
            with Path(path).open("x",encoding="utf-8") as file:
                file.write(json.dumps(plan,ensure_ascii=False,indent=2) if kind=="json" else prompt_pack(plan,used_skill))
            mark("Đã lưu: "+path,"success")
        except OSError as error:mark("Không lưu được (không ghi đè): "+str(error),"error")
    detect=ttk.Button(row,text="Tìm mô hình",command=detect_models);detect.pack(side="left")
    assistant_button=ttk.Button(row,text="Trợ lý sản xuất",command=manual_assistant);assistant_button.pack(side="right")
    planning_command_button=ttk.Button(row,text="Lệnh sản xuất",command=planning_command_dialog);planning_command_button.pack(side="right",padx=5)
    generate=ttk.Button(actions,text="AI tạo cảnh",style="Primary.TButton",command=generate_plan);generate.pack(side="left")
    save_json=ttk.Button(actions,text="Lưu JSON",command=lambda:save("json"),state="disabled");save_json.pack(side="left",padx=8)
    save_prompts=ttk.Button(actions,text="Lưu prompt",command=lambda:save("txt"),state="disabled");save_prompts.pack(side="left")
    open_json=ttk.Button(actions,text="Mở JSON",command=open_saved);open_json.pack(side="left",padx=5)
    workspace_button=ttk.Menubutton(actions,text="Hồ sơ phim")
    workspace_menu=tk.Menu(workspace_button,tearoff=False)
    workspace_menu.add_command(label="Lưu hồ sơ mới…",command=save_planning)
    workspace_menu.add_command(label="Mở hồ sơ…",command=open_planning)
    workspace_menu.add_separator()
    workspace_menu.add_command(label="Lưu điểm tiếp tục…",command=save_checkpoint)
    workspace_menu.add_command(label="Mở điểm tiếp tục…",command=open_checkpoint)
    workspace_menu.add_separator()
    workspace_menu.add_checkbutton(label="Tự lưu cục bộ (5 giây)",variable=auto_enabled)
    workspace_menu.add_command(label="Khôi phục bản tự lưu…",command=open_autosave)
    workspace_button.configure(menu=workspace_menu);workspace_button.pack(side="left")
    def start_comfy(movie=False,*,pending=False,folder_hint=None,guarded=False,on_return=None):
        nonlocal progress_folder
        if busy or not plan or not confirm_saved_plan():return
        selection=None
        if pending:
            source=folder_hint if folder_hint is not None else filedialog.askdirectory(parent=window,title="Chọn thư mục bộ cảnh đang làm",
                                           initialdir=str(progress_folder) if progress_folder else None)
            if not source:return
            try:selection=generation_selection(plan,sync_progress(scene_progress,plan),source)
            except (ValueError,OSError) as error:messagebox.showerror("Kiểm tra cảnh",str(error),parent=window);return
            conflicts=", ".join(map(str,selection["conflicts"]))
            if not selection["selected"]:
                messagebox.showinfo("Không có cảnh cần tạo","Không có cảnh thiếu/làm lại đủ điều kiện."
                    +(" Xử lý tệp trùng/lỗi ở cảnh "+conflicts+" trước." if conflicts else ""),parent=window);return

        from comfy_bridge import load_workflow,generate_batch,generate_movie
        workflow=filedialog.askopenfilename(parent=window,title="Chọn workflow API JSON cục bộ ({{PROMPT}} và SaveVideo MP4)",filetypes=[("Workflow API JSON","*.json")])
        if not workflow:return
        try:graph,_,_=load_workflow(workflow)
        except Exception as error:messagebox.showerror("Workflow không hợp lệ",str(error),parent=window);return
        if movie:
            setup_movie(graph,generate_movie,plan)
            return
        if pending:
            dest=selection["folder"]
            selected=selection["selected"]
            detail="Cảnh sẽ tạo: "+", ".join(map(str,selected))+". Thư mục bộ cảnh: "+str(dest)+"."
            if conflicts:detail+=" Bỏ qua cảnh trùng/lỗi: "+conflicts+"."
            if not guarded:detail+=" Kiểm tra tác vụ ComfyUI cũ và batch đã tải trước khi chủ động tạo lại; lệnh trực tiếp này không tự đối chiếu máy chủ."
            else:detail+=" Kiểm tra lại nhật ký phục hồi trước khi gửi; nếu có cảnh đã ghi lỗi, xác minh lịch sử/hàng đợi cục bộ rồi mới thử lại đúng cảnh đã chọn."
            if selection["extra"]:detail+=f" Có {selection['extra']} tệp ngoài danh sách; giữ nguyên."
            if not messagebox.askyesno("Chạy ComfyUI cục bộ",detail+" Chạy workflow core trên 127.0.0.1:8188; "
                "xác nhận máy chủ tin cậy, chỉ mô hình cục bộ, không dịch vụ trả phí. "
                "Bản mới nằm trong thư mục con riêng; không thay clip hiện có hoặc bỏ cờ làm lại. Tiếp tục?",parent=window):return
            try:
                if generation_selection(plan,sync_progress(scene_progress,plan),dest)!=selection:
                    raise ValueError("Danh sách cảnh thiếu/làm lại đã thay đổi. Hãy chọn lại.")
            except (ValueError,OSError) as error:messagebox.showwarning("Kiểm tra cảnh",str(error),parent=window);return
            progress_folder=dest
            batch_cancel.clear()
            snapshot=plan;state=sync_progress(scene_progress,plan)
            def run_pending():
                from scene_progress import guard_pending_scene
                failed_refs=[]
                if guarded:
                    from scene_progress import guard_recommended_generation
                    from comfy_bridge import verify_failed_scene_jobs
                    events.put(("progress","Kiểm tra lại nhật ký phục hồi trước khi gửi…"))
                    def verify_retry(refs):
                        result=verify_failed_scene_jobs(snapshot,refs,True,batch_cancel)
                        failed_refs.extend(refs)
                        return result
                    guard_recommended_generation(snapshot,state,selection,batch_cancel,verify_failed=verify_retry)
                def before_scene(number):
                    # A previous scene may take minutes. Stop before a new POST if
                    # the selected target changed, even on the direct pending route.
                    guard_pending_scene(snapshot,state,selection,number,batch_cancel)
                    relevant=[ref for ref in failed_refs if ref[1]==number]
                    if relevant:
                        events.put(("progress",f"Xác minh lại tác vụ lỗi cảnh {number} trước khi gửi…"))
                        verify_failed_scene_jobs(snapshot,relevant,True,batch_cancel)
                        guard_pending_scene(snapshot,state,selection,number,batch_cancel)
                return generate_batch(snapshot,graph,dest,True,batch_cancel,lambda v:events.put(("progress",v)),
                                      scene_numbers=selected,before_scene=before_scene)
            return launch("comfy-pending",run_pending,on_return=on_return)
        dest=filedialog.askdirectory(parent=window,title="Chọn thư mục lưu clip")
        if not dest:return
        if not messagebox.askyesno("Chạy ComfyUI cục bộ",
            f"Tạo {len(plan['shots'])} clip bằng ComfyUI tại 127.0.0.1:8188. Cần workflow và mô hình đã cài, máy có thể xử lý lâu. Tỷ lệ, độ phân giải và thời lượng do workflow quyết định. Chỉ gửi node core đã hỗ trợ; xác nhận bạn tin cậy máy chủ cục bộ và không bật dịch vụ trả phí. Tiếp tục?",parent=window):return
        batch_cancel.clear()
        try:callback=new_batch_checkpoint()
        except (ValueError,TypeError,OSError) as error:messagebox.showwarning("Điểm tự lưu",str(error),parent=window);return
        launch("comfy",lambda:generate_batch(plan,graph,dest,True,batch_cancel,lambda v:events.put(("progress",v)),on_batch=callback))
    def start_movie(*,folder_hint=None,existing_only=False,on_return=None):
        nonlocal progress_folder
        if busy:return
        if source_mode.get()=="ComfyUI cục bộ" and not existing_only:
            if progress_folder is not None:
                reuse=messagebox.askyesnocancel("Đã có bộ clip",
                    f"Bộ clip đang làm: {progress_folder}\nCó: dùng clip đã có để dựng, không gọi ComfyUI. "
                    "Không: chuẩn bị tạo mới toàn bộ cảnh. Hủy: giữ nguyên.",parent=window)
                if reuse is None:return
                if reuse:return start_movie(folder_hint=progress_folder,existing_only=True)
            start_comfy(True);return
        if not confirm_saved_plan() or not confirm_redo():return
        from comfy_bridge import assemble_existing_movie
        movie_plan=plan if plan is not None else {"ratio":ratio.get(),"shots":[{"shot":i} for i in range(1,int(count.get())+1)]}
        suggested_folder=folder_hint if folder_hint is not None else progress_folder
        # The overview already showed the selected folder and asked for an explicit next-step click.
        folder=folder_hint if existing_only and folder_hint is not None else filedialog.askdirectory(
            parent=window,title="Chọn thư mục clip đã tạo (shot-001.mp4, shot-002.mp4…)",
            initialdir=str(suggested_folder) if suggested_folder else None)
        if not folder:return
        try:find_scene_clips(folder,len(movie_plan["shots"]))
        except Exception as error:
            messagebox.showerror("Kiểm tra thư mục cảnh",str(error)+"\nMở Tiến độ từng cảnh để xử lý clip thiếu/trùng/lỗi.",parent=window);return
        progress_folder=Path(folder).resolve()
        if plan is not None:
            state=sync_progress(scene_progress,plan)
            batch_cancel.clear()
            return launch("review-existing",lambda:(movie_plan,state,review_existing_assembly(movie_plan,state,folder,batch_cancel)),on_return=on_return)
        else:
            setup_movie(None,assemble_existing_movie,movie_plan,existing_folder=folder,on_return=on_return)
            return True
    def review_last_movie():
        if busy or last_movie_receipt is None:return
        from production_memory_gui import open_movie_receipt
        from creative_studio_lite import open_local_video
        open_movie_receipt(window,palette,last_movie_receipt,on_play or open_local_video)
    def offer_movie_recovery(failure,callback=on_open_project,*,smoke=False):
        from quality_gui import open_movie_recovery
        return open_movie_recovery(window,palette,failure,callback,smoke=smoke)
    def review_movie_failure():
        if not busy and last_movie_failure is not None and offer_movie_recovery(last_movie_failure):
            close()
    def open_movie_recovery_file():
        if busy:return
        from creative_studio_lite import recent_projects_path
        from quality_gui import open_recent_movie_recovery
        initialdir=str(last_movie_failure.recovery_path.parent) if last_movie_failure is not None and last_movie_failure.recovery_path is not None else None
        if open_recent_movie_recovery(window,palette,recent_projects_path(),on_open_project,initialdir=initialdir):close()
    def offer_post_draft(opener=on_open_project,*,expected_hint=None,export_after=False):
        if busy:return False
        try:hint=current_draft_hint()
        except (ValueError,TypeError) as error:messagebox.showwarning("Nháp hậu kỳ",str(error),parent=window);return False
        if hint is None or opener is None:
            messagebox.showwarning("Nháp hậu kỳ","Chưa có nháp đã gắn với đúng hồ sơ/thư mục đang mở. Lưu nháp mới hoặc mở dự án riêng.",parent=window);return False
        if expected_hint is not None and expected_hint!=hint:
            messagebox.showwarning("Nháp hậu kỳ","Liên kết đã thay đổi từ lần quét tiến độ. Mở Tiến độ sản xuất và quét lại.",parent=window);return False
        guard=make_draft_project_guard(hint)
        purpose=("\nSau khi mở thành công và đóng lập cảnh, kiểm tra xuất từ đúng nháp này; không tự xuất." if export_after else "\nKhông tự xuất, duyệt clip hoặc gọi AI.")
        if not messagebox.askyesno("Xuất nháp hậu kỳ đã lưu" if export_after else "Tiếp tục hậu kỳ đã lưu",str(guard.project)+
                "\nĐối chiếu SHA-256 rồi mở đúng dự án trong trình dựng chính."+purpose+" Tiếp tục?",parent=window):return False
        if current_draft_hint()!=hint:
            messagebox.showwarning("Nháp hậu kỳ","Hồ sơ đã thay đổi trong lúc xác nhận.",parent=window);return False
        # The editor verifies the guard before reading and immediately before applying.
        return bool(opener(guard.project,window,guard))
    def setup_movie(graph,run_movie,movie_plan,existing_folder=None,*,check_layout=False,review_guard=None,on_return=None):
        nonlocal scene_progress,last_post_draft,progress_folder
        review_failed=False;imported_alignment={}
        settings=tk.Toplevel(window);settings.title("Tạo phim MP4 tự động");settings.geometry("650x490")
        settings.minsize(500,350);settings.transient(window);settings.grab_set()
        settings.configure(bg=palette["bg"])
        movie_trace=scoped_variable_traces(settings)
        footer=ttk.Frame(settings,padding=(16,8));footer.pack(side="bottom",fill="x")
        host=ttk.Frame(settings);host.pack(fill="both",expand=True)
        scroll=ttk.Scrollbar(host,orient="vertical");scroll.pack(side="right",fill="y")
        canvas=tk.Canvas(host,bg=palette["bg"],highlightthickness=0,yscrollcommand=scroll.set)
        canvas.pack(side="left",fill="both",expand=True);scroll.configure(command=canvas.yview)
        body=ttk.Frame(canvas,padding=16)
        body_id=canvas.create_window(0,0,anchor="nw",window=body)
        body.bind("<Configure>",lambda _:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda event:canvas.itemconfigure(body_id,width=event.width))
        settings.bind("<MouseWheel>",lambda event:canvas.yview_scroll(-int(event.delta/120),"units"))
        settings.bind("<Button-4>",lambda _:canvas.yview_scroll(-1,"units"))
        settings.bind("<Button-5>",lambda _:canvas.yview_scroll(1,"units"))
        ttk.Label(body,text=f"{len(movie_plan['shots'])} cảnh · {movie_plan['ratio']} · "+("Clip có sẵn" if existing_folder else "ComfyUI cục bộ"),style="Heading.TLabel").pack(anchor="w")
        if existing_folder:
            ttk.Label(body,text="Thư mục clip: "+str(existing_folder),wraplength=450,style="Muted.TLabel").pack(anchor="w",pady=(4,0))
        ttk.Label(body,text="Chọn tiếng gốc, lời thoại, nhạc nền và phụ đề nếu cần.",wraplength=450,style="Muted.TLabel").pack(anchor="w",pady=8)
        review_text=assembly_review_summary(review_guard[1]) if review_guard is not None else ""
        review_notice=tk.StringVar(master=settings,value=review_text)
        review_label=ttk.Label(body,textvariable=review_notice,wraplength=450,style="Muted.TLabel");review_label.pack(anchor="w",pady=(0,5))
        def refresh_import_review():
            nonlocal review_guard,review_failed,review_text
            if not review_failed or not existing_folder or plan!=movie_plan:return
            state=sync_progress(scene_progress,plan)
            try:
                checked=wait_movie_media(settings,"Kiểm tra lại bộ cảnh","Đang đối chiếu SHA-256 và dấu duyệt của toàn bộ cảnh…",
                    lambda cancel:review_existing_assembly(movie_plan,state,existing_folder,cancel))
                if checked is None:return
                note=assembly_review_summary(checked)
                if not messagebox.askyesno("Xác nhận bộ cảnh hiện tại",note+"\nDùng bộ cảnh hiện tại, giữ lời thoại và âm lượng?",parent=settings):return
                if plan!=movie_plan or sync_progress(scene_progress,plan)!=state:
                    raise ValueError("Tiến độ đã đổi; kiểm tra lại.")
                review_guard=(state,checked);review_failed=False;review_text=note;review_notice.set(note)
                recheck_button.pack_forget()
            except Exception as error:messagebox.showwarning("Chưa kiểm tra lại bộ cảnh",str(error),parent=settings)
        recheck_button=ttk.Button(body,text="Kiểm tra lại bộ cảnh…",command=refresh_import_review)
        sound=tk.StringVar(master=settings);captions=tk.StringVar(master=settings);fade=tk.StringVar(master=settings,value="Không")
        music=tk.StringVar(master=settings);music_volume=tk.StringVar(master=settings,value="25");voice_volume=tk.StringVar(master=settings,value="100")
        keep_original=tk.BooleanVar(master=settings,value=False);ambient_level=tk.IntVar(master=settings,value=25)
        whisper=tk.StringVar(master=settings);dialogue_text=tk.StringVar(master=settings);voice_status=tk.StringVar(master=settings,value="Chưa có lời thoại")
        dialogue={}
        def select_file(var,kinds):
            path=filedialog.askopenfilename(parent=settings,filetypes=kinds)
            if path:var.set(path)
        for label,var,kinds in (("Âm thanh mới",sound,[("Âm thanh","*.mp3 *.wav *.m4a *.aac *.flac *.ogg")]),
                                ("Nhạc nền",music,[("Âm thanh","*.mp3 *.wav *.m4a *.aac *.flac *.ogg")]),
                                ("Phụ đề SRT",captions,[("SRT","*.srt")])):
            row=ttk.Frame(body);row.pack(fill="x",pady=6)
            ttk.Button(row,text=label,command=lambda v=var,k=kinds:select_file(v,k)).pack(side="left")
            ttk.Label(row,textvariable=var,width=1).pack(side="left",fill="x",expand=True,padx=6)
            ttk.Button(row,text="Bỏ",command=lambda v=var:v.set("")).pack(side="left")
        voice_ticket=None
        def movie_voice_state():
            # The bridge is modal, but a delayed callback may outlive its original settings.
            return (sound.get(),music.get(),captions.get(),whisper.get(),fade.get(),
                    keep_original.get(),ambient_level.get(),voice_volume.get(),music_volume.get(),
                    dialogue_text.get(),dict(dialogue))
        def open_movie_voice(*,local=False,multi=False):
            nonlocal voice_ticket
            if draft_saving or voice_ticket is not None:return
            if dialogue:
                messagebox.showwarning("Lồng tiếng theo cảnh",
                    "Đang có lời thoại theo cảnh. Chủ động bỏ lời thoại theo cảnh trước khi dùng bản thu chung cho cả phim.",parent=settings)
                return
            from voice_bridge_gui import open_voice_bridge
            from local_voice_gui import open_local_voice
            from local_dialogue_gui import open_local_dialogue
            from local_voice_source import checked_srt_for_audio,file_signature
            from vietnamese_voice_bridge import checked_movie_take
            ticket=object();voice_ticket=ticket
            before=movie_voice_state()
            def current():
                return (voice_ticket is ticket and settings.winfo_exists() and not draft_saving
                        and movie_voice_state()==before)
            def use_take(path,_text,*,srt=None):
                nonlocal voice_ticket
                if multi and srt is None:raise ValueError("Hội thoại nhiều vai cần SRT theo lượt.")
                if not current():raise ValueError("Thiết lập phim đã đổi. Mở lại Giọng AI để chọn bản thu.")
                take=checked_movie_take(path,music.get());take_stat=take.stat()
                if srt and whisper.get():
                    messagebox.showwarning("Phụ đề","Bỏ Whisper trước khi dùng SRT của Voice AI.",parent=settings);return False
                sub=checked_srt_for_audio(take,srt) if srt else None
                sub_stamp=file_signature(sub) if sub else None
                note=("Thay bản âm thanh chính đang chọn?" if sound.get() else "Dùng bản thu này làm lời thoại chung của phim?")
                if sub:note+="\n"+("Thay SRT hiện tại bằng " if captions.get() else "Dùng SRT ")+sub.name
                elif captions.get():note+="\nGiữ SRT hiện tại; cần xem lại thời điểm phụ đề."
                if whisper.get():note+="\nGiữ mô hình Whisper đã chọn."
                note+=f"\n{take.name}\nNền gốc {ambient_level.get()}% · lời thoại {voice_volume.get()}%. Giữ các thiết lập khác; chưa xuất phim."
                if not messagebox.askyesno("Chọn bản thu cho phim",note,parent=settings):return False
                if not current():raise ValueError("Thiết lập phim đã đổi trong lúc xác nhận. Chọn lại bản thu.")
                if checked_movie_take(path,music.get())!=take:
                    raise ValueError("Đường dẫn bản thu đã đổi. Chọn lại.")
                after=take.stat()
                if any(getattr(take_stat,key)!=getattr(after,key) for key in ("st_dev","st_ino","st_size","st_mtime_ns")):
                    raise ValueError("Bản thu đã đổi trong lúc xác nhận. Chọn lại.")
                if sub and (checked_srt_for_audio(take,srt)!=sub or file_signature(sub)!=sub_stamp):
                    raise ValueError("SRT đã đổi trong lúc xác nhận. Chọn lại.")
                voice_ticket=None
                sound.set(str(take))
                if sub:captions.set(str(sub))
                return True
            try:
                opener=open_local_dialogue if multi else (open_local_voice if local else open_voice_bridge)
                child=opener(settings,on_audio=use_take,palette=palette)
                if child is not None:
                    def bridge_closed(event):
                        nonlocal voice_ticket
                        if event.widget is child and voice_ticket is ticket:voice_ticket=None
                    child.bind("<Destroy>",bridge_closed,add="+")
                elif voice_ticket is ticket:voice_ticket=None
            except Exception as error:
                if voice_ticket is ticket:voice_ticket=None
                if check_layout:raise
                messagebox.showerror("Giọng AI v4.0",str(error),parent=settings)
        voice_bridge_row=ttk.Frame(body);voice_bridge_row.pack(fill="x",pady=(0,4))
        movie_voice_button=ttk.Button(voice_bridge_row,text="Giọng AI v4.0",command=open_movie_voice)
        movie_voice_button.pack(side="left")
        local_movie_voice_button=ttk.Button(voice_bridge_row,text="Voice AI nội bộ",command=lambda:open_movie_voice(local=True))
        local_movie_voice_button.pack(side="left",padx=5)
        movie_dialogue_button=ttk.Button(voice_bridge_row,text="Hội thoại nhiều vai",command=lambda:open_movie_voice(multi=True))
        movie_dialogue_button.pack(side="left")
        original_check=ttk.Checkbutton(body,text="Giữ tiếng gốc khi không có lời thoại",variable=keep_original)
        original_check.pack(anchor="w",pady=(4,0))
        ambient_row=ttk.Frame(body);ambient_row.pack(fill="x",pady=4)
        ttk.Label(ambient_row,text="Nền gốc khi có thoại").pack(side="left")
        ambient_readout=tk.StringVar(master=settings,value="25%")
        movie_trace(ambient_level,lambda *_:ambient_readout.set(f"{ambient_level.get()}%"))
        ttk.Label(ambient_row,textvariable=ambient_readout,width=5,anchor="e").pack(side="right")
        ambient_slider=tk.Scale(ambient_row,from_=0,to=100,resolution=1,orient="horizontal",variable=ambient_level,
            length=150,width=9,sliderlength=16,showvalue=False,takefocus=True,bg=palette["bg"],
            fg=palette["text"],troughcolor=palette["field"],activebackground=palette["primary"],
            highlightthickness=0,borderwidth=0)
        ambient_slider.pack(side="right",fill="x",expand=True,padx=6)
        def sync_sound_mode(*_):
            has_voice=bool(sound.get() or dialogue)
            original_check.configure(state="disabled" if has_voice else "normal")
            ambient_slider.configure(state="normal" if has_voice else "disabled")
        movie_trace(sound,sync_sound_mode);sync_sound_mode()
        levels=ttk.Frame(body);levels.pack(fill="x",pady=6)
        ttk.Label(levels,text="Lời thoại %").pack(side="left")
        ttk.Spinbox(levels,from_=0,to=100,textvariable=voice_volume,width=5).pack(side="left",padx=(4,14))
        ttk.Label(levels,text="Nhạc nền %").pack(side="left")
        ttk.Spinbox(levels,from_=0,to=100,textvariable=music_volume,width=5).pack(side="left",padx=4)
        row=ttk.Frame(body);row.pack(fill="x",pady=6)
        def select_whisper():
            path=filedialog.askdirectory(parent=settings,title="Chọn mô hình Whisper cục bộ")
            if path:whisper.set(path)
        ttk.Button(row,text="Phụ đề Whisper",command=select_whisper).pack(side="left")
        ttk.Label(row,textvariable=whisper,width=1).pack(side="left",fill="x",expand=True,padx=6)
        ttk.Button(row,text="Bỏ",command=lambda:whisper.set("")).pack(side="left")
        def update_movie_dialogue():
            from creative_studio_lite import LocalVoice
            piper=sum(isinstance(voice,LocalVoice) for voice,_ in dialogue.values())
            voice_status.set(f"{piper} Piper · {len(dialogue)-piper} bản thu" if dialogue else "Chưa có lời thoại")
            sync_sound_mode();refresh_movie_experience()
        def scene_voice_conflict(parent):
            if sound.get() or captions.get() or whisper.get():
                messagebox.showwarning("Chọn một kiểu âm thanh/phụ đề",
                    "Bỏ âm thanh chung, SRT và Whisper trước khi áp dụng lời thoại theo cảnh. Không tự xóa nguồn đang chọn.",parent=parent)
                return True
            return False
        def edit_movie_dialogue():
            from creative_studio_lite import LocalVoice,load_voice_library,voice_library_path
            from comfy_bridge import parse_movie_dialogue,read_movie_dialogue_text
            try:profiles=load_voice_library(voice_library_path())
            except Exception as error:messagebox.showerror("Thư viện giọng",str(error),parent=settings);return
            if not profiles:
                messagebox.showwarning("Chưa có giọng","Vào Thư viện giọng ở màn hình chính để lưu mô hình Piper tiếng Việt trước.",parent=settings);return
            before=movie_voice_state()
            recordings={n:entry for n,entry in dialogue.items() if not isinstance(entry[0],LocalVoice)}
            w=tk.Toplevel(settings);w.title("Lời thoại Piper theo số cảnh");w.geometry("640x450")
            w.minsize(480,350);w.transient(settings);w.grab_set()
            area=ttk.Frame(w,padding=16);area.pack(fill="both",expand=True)
            ttk.Label(area,text="Mỗi dòng: số cảnh | tên giọng đã lưu | lời thoại",style="Section.TLabel",wraplength=550).pack(anchor="w")
            ttk.Label(area,text="Giọng đang có: "+", ".join(profiles),style="Muted.TLabel",wraplength=550).pack(anchor="w",pady=6)
            if recordings:
                ttk.Label(area,text="Cảnh đã có bản thu (giữ nguyên): "+", ".join(map(str,sorted(recordings))),
                          style="Muted.TLabel",wraplength=550).pack(anchor="w")
            ttk.Label(area,text="Ví dụ: 1 | "+next(iter(profiles))+" | Chúc mừng năm mới!",wraplength=550).pack(anchor="w")
            editor=tk.Text(area,height=9,wrap="word",bg=palette["field"],fg=palette["text"],insertbackground=palette["text"],font=("Segoe UI",11))
            editor.pack(fill="both",expand=True,pady=8);editor.insert("1.0",dialogue_text.get())
            def check_rows(rows):
                if set(rows)&set(recordings):
                    raise ValueError("Một số cảnh đã có bản thu. Không thay bản thu bằng Piper trong cửa sổ này.")
            def import_txt():
                path=filedialog.askopenfilename(parent=w,title="Chọn danh sách lời thoại theo số cảnh",filetypes=[("TXT","*.txt")])
                if not path:return
                try:
                    value,rows=read_movie_dialogue_text(path,len(movie_plan["shots"]),profiles);check_rows(rows)
                    previous=editor.get("1.0","end-1c")
                    if not rows:raise ValueError("Danh sách không có lời thoại.")
                    if not messagebox.askyesno("Nạp TXT",f"Nạp lời thoại Piper cho {len(rows)} cảnh vào ô chỉnh sửa? "
                        "Thay nội dung Piper trong ô, chưa áp dụng vào phim.",parent=w):return
                    if not w.winfo_exists() or movie_voice_state()!=before or editor.get("1.0","end-1c")!=previous:
                        raise ValueError("Nội dung đã đổi trong lúc xác nhận. Nạp lại.")
                    editor.delete("1.0","end");editor.insert("1.0",value)
                except Exception as error:messagebox.showwarning("Không nạp TXT",str(error),parent=w)
            def done_dialogue():
                try:
                    if movie_voice_state()!=before:raise ValueError("Thiết lập phim đã đổi. Mở lại lời thoại.")
                    value=editor.get("1.0","end-1c")
                    checked=parse_movie_dialogue(value,len(movie_plan["shots"]),profiles);check_rows(checked)
                except Exception as error:messagebox.showerror("Lời thoại chưa hợp lệ",str(error),parent=w);return
                if (checked or recordings) and scene_voice_conflict(w):return
                dialogue.clear();dialogue.update(recordings);dialogue.update(checked);dialogue_text.set(value)
                update_movie_dialogue();close_dialogue()
            def close_dialogue():w.destroy();settings.grab_set()
            actions=ttk.Frame(area);actions.pack(fill="x")
            import_button=ttk.Button(actions,text="Nạp TXT…",command=import_txt);import_button.pack(side="left")
            apply_button=ttk.Button(actions,text="Áp dụng Piper",style="Primary.TButton",command=done_dialogue);apply_button.pack(side="right")
            ttk.Button(actions,text="Hủy",command=close_dialogue).pack(side="right",padx=5)
            w.protocol("WM_DELETE_WINDOW",close_dialogue)
            if check_layout:return w,editor,import_button,apply_button

        def import_movie_recordings():
            from comfy_bridge import numbered_movie_recordings
            if draft_saving or scene_voice_conflict(settings):return
            before=movie_voice_state()
            folder=filedialog.askdirectory(parent=settings,title="Thư mục shot-001.wav + shot-001.txt")
            if not folder:return
            try:
                if movie_voice_state()!=before:raise ValueError("Thiết lập phim đã đổi. Chọn lại thư mục.")
                count=len(movie_plan["shots"])
                added=numbered_movie_recordings(folder,count,dialogue)
                if not added:raise ValueError("Không có cặp bản thu/TXT mới cho cảnh chưa có lời thoại.")
                def signatures(rows):
                    return {n:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns) for n,(path,_) in rows.items()
                        for st in (path.stat(),)}
                checked=signatures(added)
                remaining=count-len(dialogue)-len(added)
                note="Cảnh sẽ nạp: "+", ".join(map(str,sorted(added)))+f". Giữ {len(dialogue)} cảnh đã gán, còn {remaining} cảnh không có lời thoại."
                note+="\nĐọc bản thu và TXT theo số cảnh; không gọi AI, không thay âm lượng hoặc xuất phim. Áp dụng?"
                if not messagebox.askyesno("Nhập bản thu theo cảnh",note,parent=settings):return
                if movie_voice_state()!=before or numbered_movie_recordings(folder,count,dialogue)!=added or signatures(added)!=checked:
                    raise ValueError("Dữ liệu đã đổi trong lúc xác nhận. Chọn lại thư mục.")
                dialogue.update(added);update_movie_dialogue()
            except Exception as error:messagebox.showwarning("Không nhập bản thu",str(error),parent=settings)
        scene_voice_window=None
        def open_scene_voice_dialog():
            nonlocal scene_voice_window,voice_ticket
            if draft_saving or voice_ticket is not None or scene_voice_window is not None:return
            if scene_voice_conflict(settings):return
            from creative_studio_lite import LocalVoice,input_stat_signature
            from comfy_bridge import (revise_movie_scene_dialogue,verify_movie_scene_voice,
                scene_voice_timing_text,scene_voice_lip_sync_reason,scene_voice_lip_sync_window)
            from vietnamese_voice_bridge import scene_character_names
            from scene_dialogue import SceneDialogue
            count=len(movie_plan["shots"])
            w=tk.Toplevel(settings);scene_voice_window=w
            w.title("Giọng AI theo cảnh");w.geometry("560x530");w.minsize(420,480)
            w.transient(settings);w.grab_set()
            area=ttk.Frame(w,padding=14);area.pack(fill="both",expand=True)
            labels=[f"Cảnh {i:02}" for i in range(1,count+1)]
            selected=tk.StringVar(master=w,value=labels[next((i for i in range(count) if i+1 not in dialogue),0)])
            header=ttk.Frame(area);header.pack(fill="x")
            ttk.Label(header,text="Chọn cảnh:").pack(side="left")
            scene_box=ttk.Combobox(header,textvariable=selected,values=labels,width=12,state="readonly")
            scene_box.pack(side="left",padx=8)
            assigned=tk.StringVar(master=w);ttk.Label(header,textvariable=assigned,style="Muted.TLabel").pack(side="right")
            speaker_row=ttk.Frame(area);speaker_row.pack(fill="x",pady=(6,0))
            ttk.Label(speaker_row,text="Nhân vật đọc:").pack(side="left")
            no_character="Không gán"
            speaker_choice=tk.StringVar(master=w,value=no_character)
            speaker_box=ttk.Combobox(speaker_row,textvariable=speaker_choice,state="readonly",width=22)
            speaker_box.pack(side="left",padx=8,fill="x",expand=True)
            speaker_options={no_character:None};speaker_by_scene={};speaker_scene=None
            description=tk.StringVar(master=w);source_status=tk.StringVar(master=w)
            ttk.Label(area,textvariable=description,wraplength=390,style="Muted.TLabel").pack(anchor="w",pady=(8,4))
            ttk.Label(area,textvariable=source_status,wraplength=390,style="Section.TLabel").pack(anchor="w",pady=(4,4))
            preview=tk.Text(area,height=5,wrap="word",bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),state="disabled")
            preview.pack(fill="both",expand=True,pady=(0,8))
            ttk.Label(area,text="Nội dung gửi đi là lời thoại trong cầu nối khi bạn bấm tạo. "
                       "Chưa áp dụng bản thu hoặc xuất phim.",wraplength=390,style="Muted.TLabel").pack(anchor="w",pady=(0,6))
            def number():return labels.index(selected.get())+1
            def summary(entry):
                if entry is None:return "Chưa có lời thoại"
                return "Giọng Piper đã gán" if isinstance(entry[0],LocalVoice) else ("Hội thoại nhiều vai: " if isinstance(entry[1],SceneDialogue) else "Bản thu: ")+Path(entry[0]).name
            def chosen_character():return speaker_options.get(speaker_choice.get())
            def refresh(*_):
                nonlocal speaker_scene,speaker_options
                n=number();shot=movie_plan["shots"][n-1]
                if speaker_scene!=n:
                    if speaker_scene is not None:speaker_by_scene[speaker_scene]=speaker_choice.get()
                    speaker_options={no_character:None,**{f"Nhân vật: {name}":name for name in scene_character_names(shot,memory)}}
                    speaker_box.configure(values=tuple(speaker_options))
                    previous=speaker_by_scene.get(n,no_character)
                    speaker_choice.set(previous if previous in speaker_options else no_character)
                    speaker_scene=n
                desc=str(shot.get("description") or shot.get("prompt") or "")
                description.set(desc[:180]+("…" if len(desc)>180 else ""))
                entry=dialogue.get(n);source_status.set(summary(entry))
                assigned.set(f"{len(dialogue)}/{count} cảnh có thoại")
                preview.configure(state="normal");preview.delete("1.0","end")
                if entry:preview.insert("1.0",str(entry[1]))
                preview.configure(state="disabled")
                remove_button.configure(state="normal" if entry else "disabled")
                next_button.configure(state="normal" if len(dialogue)<count else "disabled")
                recorded=entry is not None and not isinstance(entry[0],LocalVoice)
                timing_button.configure(state="normal" if recorded else "disabled")
                lip_button.configure(state="normal" if recorded and existing_folder is not None and not isinstance(entry[1],SceneDialogue) else "disabled")
            def next_missing():
                if voice_ticket is not None:return
                n=number()
                for candidate in (*range(n+1,count+1),*range(1,n+1)):
                    if candidate not in dialogue:selected.set(labels[candidate-1]);break
            def apply_revision(rows,text):
                dialogue.clear();dialogue.update(rows);dialogue_text.set(text)
                update_movie_dialogue();refresh()
            def remove_scene():
                if voice_ticket is not None or number() not in dialogue:return
                n=number();before=movie_voice_state()
                try:
                    rows,text=revise_movie_scene_dialogue(dialogue,dialogue_text.get(),count,n)
                    if not messagebox.askyesno("Bỏ lời thoại cảnh",f"Bỏ lời thoại cảnh {n}? Giữ các cảnh khác và không xóa tệp nguồn.",parent=w):return
                    if scene_voice_window is not w or not w.winfo_exists() or number()!=n or movie_voice_state()!=before:
                        raise ValueError("Cảnh hoặc thiết lập đã đổi. Chọn lại.")
                    apply_revision(rows,text)
                except Exception as error:messagebox.showwarning("Chưa bỏ lời thoại",str(error),parent=w)
            def create_scene_voice(*,local=False,multi=False):
                nonlocal voice_ticket
                if draft_saving or voice_ticket is not None or scene_voice_conflict(w):return
                from voice_bridge_gui import open_voice_bridge
                from local_voice_gui import open_local_voice
                from local_dialogue_gui import open_local_dialogue
                from scene_dialogue import SceneDialogue,from_srt
                n=number();before=movie_voice_state();old=dialogue.get(n);character=chosen_character()
                ticket=object();voice_ticket=ticket
                def current():
                    return (voice_ticket is ticket and scene_voice_window is w and w.winfo_exists()
                        and settings.winfo_exists() and not draft_saving and number()==n and chosen_character()==character
                        and movie_voice_state()==before)
                def use_take(path,caption,*,srt=None):
                    nonlocal voice_ticket
                    if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi. Chọn lại cảnh cần lồng tiếng.")
                    if multi:
                        if srt is None:raise ValueError("Thiếu SRT hội thoại theo cảnh.")
                        caption=from_srt(path,srt)
                    rows,text=revise_movie_scene_dialogue(dialogue,dialogue_text.get(),count,n,take=path,caption=caption,music=music.get())
                    take,line=rows[n];signature=input_stat_signature(take.stat())
                    transition=fades[fade.get()]
                    timing=read_movie_scene_timing(w,existing_folder,count,n,take,transition)
                    if timing is None:return False
                    if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi trong lúc kiểm tra.")
                    if timing.blocked:
                        messagebox.showwarning("Lời thoại chưa vừa cảnh",scene_voice_timing_text(timing)+
                            "\nBản thu đã lưu. Không gán hoặc thay lời thoại đang có.",parent=w)
                        return False
                    if isinstance(line,SceneDialogue) and timing.take_seconds is not None:
                        line.check_duration(round(timing.take_seconds*1000),round(timing.available_seconds*1000) if timing.available_seconds is not None else None)
                    note=f"Cảnh {n}"+(f" · {character}" if character else "")+": "+("thay lời thoại đang gán?" if old else "dùng bản thu này?")+f"\n{summary(old)} → {take.name}\n{line}"
                    note+="\n"+scene_voice_timing_text(timing)
                    note+=f"\nGiữ các cảnh khác, nền gốc {ambient_level.get()}% và lời thoại {voice_volume.get()}%. Chưa xuất phim."
                    if not messagebox.askyesno("Gán bản thu vào cảnh",note,parent=w):return False
                    if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi trong lúc xác nhận.")
                    verify_movie_scene_voice(timing,existing_folder,count,n,take,transition)
                    if (multi and from_srt(path,srt)!=caption) or revise_movie_scene_dialogue(dialogue,dialogue_text.get(),count,n,take=path,caption=caption,music=music.get())!=(rows,text) or input_stat_signature(take.stat())!=signature:
                        raise ValueError("Bản thu đã đổi trong lúc xác nhận. Chọn lại.")
                    voice_ticket=None
                    apply_revision(rows,text)
                    return True
                try:
                    kwargs={"character":character} if character else {}
                    if multi:
                        from comfy_bridge import numbered_scene_clip
                        from local_dialogue_source import scene_dialogue_budget,make_scene_preview
                        # Missing clip or unreadable stream metadata is not a
                        # guessed target; the user may still prepare dialogue.
                        budget=None;preview_spec=None
                        try:
                            clip=numbered_scene_clip(existing_folder,count,n)
                            budget=scene_dialogue_budget(clip,n-1,count,fades[fade.get()])
                            if clip and budget is not None:
                                preview_spec=make_scene_preview(clip,n-1,count,fades[fade.get()],movie_plan["ratio"],ambient_level.get(),int(voice_volume.get()))
                        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):pass
                        if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi trong lúc kiểm tra.")
                        child=open_local_dialogue(w,on_audio=use_take,scene=True,palette=palette,scene_budget=budget,scene_preview=preview_spec)
                    else:
                        opener=open_local_voice if local else open_voice_bridge
                        if local:
                            from comfy_bridge import numbered_scene_clip
                            from local_dialogue_source import scene_dialogue_budget
                            budget=None
                            try:budget=scene_dialogue_budget(numbered_scene_clip(existing_folder,count,n),n-1,count,fades[fade.get()])
                            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):pass
                            kwargs["scene_budget"]=budget
                        child=opener(w,on_audio=use_take,initial_text=old[1] if old and isinstance(old[1],str) else "",scene=True,palette=palette,**kwargs)
                    if child is not None:
                        def bridge_closed(event):
                            nonlocal voice_ticket
                            if event.widget is child and voice_ticket is ticket:voice_ticket=None
                        child.bind("<Destroy>",bridge_closed,add="+")
                    elif voice_ticket is ticket:voice_ticket=None
                except Exception as error:
                    if voice_ticket is ticket:voice_ticket=None
                    if check_layout:raise
                    messagebox.showerror("Giọng AI theo cảnh",str(error),parent=w)
            def check_assigned_voice(*,lip=False):
                nonlocal voice_ticket,review_guard,review_failed,review_text,scene_progress,last_post_draft,progress_folder
                if draft_saving or voice_ticket is not None:return
                n=number();old=dialogue.get(n)
                if old is None or isinstance(old[0],LocalVoice):return
                if lip and isinstance(old[1],SceneDialogue):
                    messagebox.showwarning("Khẩu hình nhiều vai","Chưa hỗ trợ khẩu hình từng nhân vật trong cùng cảnh.",parent=w);return
                take=old[0];transition=fades[fade.get()];before=movie_voice_state()
                ticket=object();voice_ticket=ticket
                def current():
                    return (voice_ticket is ticket and scene_voice_window is w and w.winfo_exists()
                        and settings.winfo_exists() and not draft_saving and number()==n and movie_voice_state()==before)
                child=None;retained=False
                try:
                    timing=read_movie_scene_timing(w,existing_folder,count,n,take,transition)
                    if timing is None:return
                    if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi. Kiểm tra lại.")
                    verify_movie_scene_voice(timing,existing_folder,count,n,take,transition)
                    note=scene_voice_timing_text(timing)
                    if not lip:
                        show=messagebox.showwarning if timing.blocked else messagebox.showinfo
                        show("Thời lượng cảnh",note+"\nChỉ kiểm tra; không đổi bản thu, clip hay chuyển cảnh.",parent=w)
                        return
                    reason=scene_voice_lip_sync_reason(timing)
                    if reason:
                        messagebox.showwarning("Chưa thể mở khẩu hình",note+"\n"+reason,parent=w);return
                    delay,tail=scene_voice_lip_sync_window(timing)
                    if not messagebox.askyesno("Mở khẩu hình cho cảnh",
                        note+f"\nClip: {timing.clip.name} · bản thu: {timing.take.name}."
                        "\nMở công cụ CPU đã cài riêng; chưa chạy mô hình, không thay clip gốc."
                        +(f"\nChừa {delay} ms đầu / {tail} ms cuối theo mờ chồng; bản thu gốc không đổi." if delay or tail else "")+" Tiếp tục?",parent=w):return
                    if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi trong lúc xác nhận.")
                    def input_guard():
                        verify_movie_scene_voice(timing,existing_folder,count,n,take,transition)
                    input_guard()
                    from lip_sync_gui import open_lip_sync
                    def use_result(owner,sealed):
                        nonlocal review_guard,review_failed,review_text,scene_progress,last_post_draft,progress_folder
                        from comfy_bridge import import_movie_scene_lip_sync
                        if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi. Mở lại khẩu hình.")
                        input_guard()
                        held=review_guard
                        if held is not None and (plan!=movie_plan or sync_progress(scene_progress,plan)!=held[0]):
                            raise ValueError("Tiến độ bộ cảnh đã đổi. Mở lại hậu kỳ.")
                        if not messagebox.askyesno("Nhập bản dựng khẩu hình",
                            f"Cảnh {n}: bạn đã xem và nghe hết bản thử, khẩu hình đạt yêu cầu?\n"
                            "Chỉ nhập Canh-da-chinh.mp4 (tiếng gốc), không nhập bản xem thử có giọng. "
                            "Giữ bản thu và các âm lượng; sao lưu clip cũ, bỏ dấu duyệt cảnh này và bỏ liên kết nháp cũ. "
                            "Bản dựng thử CPU có thể giảm độ phân giải. Xác nhận nhập?",parent=owner):return False
                        if not current():raise ValueError("Cảnh hoặc thiết lập đã đổi khi xác nhận.")
                        input_guard()
                        outcome=wait_movie_media(owner,"Nhập bản dựng khẩu hình","Đang xác minh SHA-256, kiểm tra video và sao lưu clip cũ…",
                            lambda cancel:import_movie_scene_lip_sync(timing,sealed,existing_folder,plan=movie_plan if held else None,
                                review_guard=held,cancelled=cancel),wait_cancel=True)
                        if outcome is None:return False
                        target,backup,state,checked,warning=outcome
                        last_post_draft=None
                        imported_alignment[n]=(take,transition)
                        if state is not None:
                            scene_progress=state;progress_folder=Path(existing_folder).resolve()
                            if checked is not None:
                                review_guard=(state,checked);review_text=assembly_review_summary(checked)
                            else:
                                review_failed=True;review_text="Đã nhập cảnh nhưng chưa đối chiếu lại bộ clip. Bấm Kiểm tra lại bộ cảnh để giữ thiết lập."
                                recheck_button.pack(anchor="w",after=review_label,pady=(0,5))
                        else:review_text="Đã nhập cảnh; cần xem và duyệt lại trước khi xuất."
                        review_notice.set(review_text)
                        saved=checkpoint_now(force=True) if not check_layout else True
                        mark(f"Đã nhập bản dựng khẩu hình cảnh {n}; cần duyệt lại.","success")
                        messagebox.showinfo("Đã nhập clip",f"{target.name}\nBản cũ: {backup}\nGiữ bản thu và thiết lập hiện tại. Cần xem/duyệt lại cảnh."
                            +(f"\nChưa hoàn tất kiểm tra toàn bộ cảnh: {warning}. Bấm Kiểm tra lại bộ cảnh." if warning else "")
                            +( "\nTự lưu chưa thành công; lưu hồ sơ thủ công." if not saved else ""),parent=owner)
                        return True
                    # The engine receives the exact incoming and outgoing overlap margins.
                    can_import=not timing.blocked and not review_failed
                    child=open_lip_sync(w,video=str(timing.clip),voice=str(timing.take),settings=lip_sync_settings,input_guard=input_guard,
                        on_import=use_result if can_import else None,speech_delay_ms=delay,speech_tail_ms=tail)
                    if child is not None:
                        def lip_closed(event):
                            nonlocal voice_ticket
                            if event.widget is child and voice_ticket is ticket:voice_ticket=None
                        child.bind("<Destroy>",lip_closed,add="+");retained=True
                except Exception as error:messagebox.showwarning("Chưa kiểm tra được cảnh",str(error),parent=w)
                finally:
                    if not retained and voice_ticket is ticket:voice_ticket=None
            def close():
                nonlocal scene_voice_window
                if voice_ticket is not None:return
                if scene_voice_window is w:scene_voice_window=None
                w.destroy()
                if settings.winfo_exists():settings.grab_set()
            def destroyed(event):
                nonlocal scene_voice_window,voice_ticket
                if event.widget is w and scene_voice_window is w:
                    scene_voice_window=None;voice_ticket=None
            actions=ttk.Frame(area);actions.pack(fill="x")
            create_button=ttk.Button(actions,text="Tạo giọng AI…",style="Primary.TButton",command=create_scene_voice);create_button.pack(side="left")
            next_button=ttk.Button(actions,text="Cảnh thiếu tiếp",command=next_missing);next_button.pack(side="left",padx=5)
            remove_button=ttk.Button(actions,text="Bỏ thoại",command=remove_scene);remove_button.pack(side="left")
            close_button=ttk.Button(actions,text="Đóng",command=close);close_button.pack(side="right")
            source_actions=ttk.Frame(area);source_actions.pack(fill="x",pady=(6,0))
            local_create_button=ttk.Button(source_actions,text="Tạo bằng Voice AI nội bộ…",command=lambda:create_scene_voice(local=True))
            local_create_button.pack(side="left")
            multi_actions=ttk.Frame(area);multi_actions.pack(fill="x",pady=(6,0))
            multi_create_button=ttk.Button(multi_actions,text="Hội thoại nhiều vai cho cảnh…",command=lambda:create_scene_voice(multi=True))
            multi_create_button.pack(side="left")
            media_actions=ttk.Frame(area);media_actions.pack(fill="x",pady=(6,0))
            timing_button=ttk.Button(media_actions,text="Kiểm tra thời lượng",command=check_assigned_voice);timing_button.pack(side="left")
            lip_button=ttk.Button(media_actions,text="Khẩu hình AI…",command=lambda:check_assigned_voice(lip=True));lip_button.pack(side="left",padx=6)
            w.protocol("WM_DELETE_WINDOW",close);w.bind("<Destroy>",destroyed,add="+")
            scoped_variable_traces(w)(selected,refresh);refresh()
            if check_layout:return w,selected,speaker_choice,create_button,next_button,remove_button,close_button,timing_button,lip_button,local_create_button,multi_create_button

        scene_bridge_row=ttk.Frame(body);scene_bridge_row.pack(fill="x",pady=(4,0))
        scene_voice_button=ttk.Button(scene_bridge_row,text="Giọng AI theo cảnh…",command=open_scene_voice_dialog)
        scene_voice_button.pack(side="left")
        ttk.Label(scene_bridge_row,text="Chọn cảnh, tạo và gán bản thu",style="Muted.TLabel").pack(side="left",padx=6)
        row=ttk.Frame(body);row.pack(fill="x",pady=6)
        ttk.Button(row,text="Lồng tiếng Piper",command=edit_movie_dialogue).pack(side="left")
        recording_button=ttk.Button(row,text="Nhập bản thu…",command=import_movie_recordings);recording_button.pack(side="left",padx=6)
        ttk.Label(row,textvariable=voice_status).pack(side="left",padx=6)
        def clear_dialogue():
            dialogue.clear();dialogue_text.set("");update_movie_dialogue()
        ttk.Button(row,text="Bỏ",command=clear_dialogue).pack(side="left")
        row=ttk.Frame(body);row.pack(fill="x",pady=8)
        ttk.Label(row,text="Chuyển cảnh:").pack(side="left")
        from creative_studio_lite import TRANSITIONS
        fades={label:ms for label,ms in TRANSITIONS.items() if not ms or len(movie_plan["shots"])>1}
        ttk.Combobox(row,textvariable=fade,values=list(fades),state="readonly",width=22).pack(side="left",padx=8)
        # Reuse only compatible, explicitly stored production preferences.
        record_error="";records=[]
        try:
            if check_layout:
                from production_memory import snapshot,export_snapshot
                sample=snapshot(movie_plan["ratio"],500 if len(movie_plan["shots"])>1 else 0,
                                True,"mock.wav",{},None,42,76,25)
                records=[{"schemaVersion":1,"name":"Kiểm thử",**export_snapshot(sample)} for _ in range(2)]
            else:stored,invalid=list_records(memory_folder());records=list(stored.values())
        except (ValueError,OSError) as error:record_error=str(error)
        experience_status=tk.StringVar(master=settings)
        row=ttk.Frame(body);row.pack(fill="x",pady=(2,4))
        experience_button=ttk.Button(row,text="Dùng kinh nghiệm",command=lambda:apply_movie_experience())
        experience_button.pack(side="left")
        ttk.Label(row,textvariable=experience_status,style="Muted.TLabel",wraplength=280).pack(side="left",fill="x",expand=True,padx=6)
        def movie_choice():
            context=audio_context(not keep_original.get(),sound.get(),dialogue,music.get())
            return choose_movie_experience(experience_profile,records,movie_plan["ratio"],len(movie_plan["shots"]),context)
        def refresh_movie_experience(*_):
            try:choice=movie_choice()
            except ValueError as error:
                choice=None;experience_status.set(str(error))
            else:
                experience_status.set(("Đã duyệt cho phim" if choice["source"]=="approved" else
                    f"{choice['support'][0]}/{choice['support'][1]} phim cùng kiểu đồng thuận") if choice else
                    ("Không đọc được bộ nhớ" if record_error else "Chưa có kinh nghiệm phù hợp"))
            experience_button.configure(state="normal" if choice else "disabled")
        def apply_movie_experience():
            try:choice=movie_choice()
            except ValueError as error:messagebox.showwarning("Kinh nghiệm",str(error),parent=settings);return
            if choice is None:return
            if not messagebox.askyesno("Dùng kinh nghiệm hậu kỳ",settings_text(choice["settings"])+
                  "\nChỉ thay chuyển cảnh và âm lượng của nguồn đang chọn, không đổi tệp hoặc tỷ lệ. Áp dụng?",parent=settings):return
            controls=choice["controls"]
            fade.set(next(label for label,ms in fades.items() if ms==controls["transition_ms"]))
            for key,var in (("ambient_volume",ambient_level),("voice_volume",voice_volume),("music_volume",music_volume)):
                if key in controls:var.set(controls[key])
            experience_status.set("Đã nạp thiết lập; có thể chỉnh lại.")
        for var in (sound,music,keep_original):movie_trace(var,refresh_movie_experience)
        refresh_movie_experience()

        def movie_command_context():
            return {"keep_original":keep_original.get(),"audio":bool(sound.get()),"dialogue":bool(dialogue),
                    "music":bool(music.get()),"transition_ms":fades[fade.get()],
                    "ambient_volume":ambient_level.get(),"voice_volume":int(voice_volume.get()),
                    "music_volume":int(music_volume.get())}
        def apply_movie_command(command,owner):
            from production_memory import resolve_movie_command
            try:
                context=movie_command_context()
                controls,choice=resolve_movie_command(command,len(movie_plan["shots"]),movie_plan["ratio"],
                    experience_profile,records,
                    subtitles=bool(captions.get()),asr=bool(whisper.get()),**context)
            except ValueError as error:
                messagebox.showwarning("Câu lệnh",str(error),parent=owner);return False
            transition_label=next(label for label,ms in fades.items() if ms==controls["transition_ms"])
            details=[transition_label]
            if choice is not None:
                source="Kinh nghiệm đã duyệt cho dự án" if choice["source"]=="approved" else f"Kinh nghiệm: {choice['support'][0]}/{choice['support'][1]} phim đồng thuận"
                details.insert(0,source)
            if context["audio"] or context["dialogue"]:
                details.extend((f"Nền gốc: {controls['ambient_volume']}%",f"Lời thoại: {controls['voice_volume']}%"))
            else:details.append("Giữ tiếng gốc" if controls["keep_original"] else "Tắt tiếng gốc")
            if context["music"]:details.append(f"Nhạc nền: {controls['music_volume']}%")
            if not messagebox.askyesno("Nạp thiết lập bằng lệnh"," · ".join(details)+
                    "\nGiữ nguyên số cảnh, tỷ lệ và nguồn đã chọn. Chưa tạo hoặc xuất phim. Áp dụng?",parent=owner):return False
            fade.set(transition_label);keep_original.set(controls["keep_original"])
            ambient_level.set(controls["ambient_volume"]);voice_volume.set(str(controls["voice_volume"]));music_volume.set(str(controls["music_volume"]))
            return True
        def movie_command_dialog():
            from assembly_workflow import movie_settings_command_text
            try:initial=movie_settings_command_text(len(movie_plan["shots"]),movie_plan["ratio"],**movie_command_context())
            except ValueError as error:messagebox.showwarning("Câu lệnh",str(error),parent=settings);return
            dialog=tk.Toplevel(settings);dialog.title("Thiết lập phim bằng câu lệnh");dialog.geometry("600x300")
            dialog.minsize(440,240);dialog.transient(settings);dialog.grab_set()
            area=ttk.Frame(dialog,padding=12);area.pack(fill="both",expand=True)
            ttk.Label(area,text="Sửa lệnh để nạp thiết lập, hoặc nhập riêng “giảm nhạc nền xuống 20%”. Không đổi nguồn.",
                      wraplength=480).pack(anchor="w",pady=(0,6))
            editor=tk.Text(area,height=5,width=1,wrap="word",padx=8,pady=5,bg=palette["field"],fg=palette["text"],insertbackground=palette["text"],font=("Segoe UI",11))
            editor.pack(fill="both",expand=True);editor.insert("1.0",initial)
            footer=ttk.Frame(area);footer.pack(fill="x",pady=(8,0))
            def close_dialog():
                dialog.destroy();settings.grab_set()
            def apply():
                if apply_movie_command(editor.get("1.0","end-1c"),dialog):close_dialog()
            ttk.Button(footer,text="Hủy",command=close_dialog).pack(side="left")
            ttk.Button(footer,text="Kiểm tra và nạp",style="Primary.TButton",command=apply).pack(side="right")
            def use_experience_command():
                editor.delete("1.0","end")
                editor.insert("1.0","Dùng kinh nghiệm")
                editor.focus_set()
            ttk.Button(footer,text="Mẫu dùng kinh nghiệm",command=use_experience_command,
                       state="normal" if not experience_button.instate(["disabled"]) else "disabled").pack(side="left",padx=5)
            dialog.protocol("WM_DELETE_WINDOW",close_dialog)
        final_hint=ttk.Label(body,text="Mờ chồng làm phim ngắn hơn. Tự lưu dự án, kiểm tra trước và sau khi xuất; giữ nguồn gốc. "+("Không cần AI tạo clip." if existing_folder else "Cần ComfyUI và mô hình đã cài. Không tự gọi API trả phí."),wraplength=450,style="Muted.TLabel")
        final_hint.pack(anchor="w",pady=6)
        draft_saving=False
        def dismiss(*,rescan=True):
            if draft_saving:return
            settings.destroy();window.grab_set()
            if rescan and on_return is not None:on_return()
        def collect_options():
            if review_failed:
                messagebox.showwarning("Cần kiểm tra lại bộ cảnh","Đã nhập clip nhưng chưa đối chiếu lại toàn bộ. Bấm Kiểm tra lại bộ cảnh trước khi lưu/xuất.",parent=settings);return
            for n,(take,transition) in imported_alignment.items():
                entry=dialogue.get(n)
                if entry is None or entry[0]!=take or fades[fade.get()]!=transition:
                    if not messagebox.askyesno("Khẩu hình có thể lệch",f"Cảnh {n}: bản thu hoặc mờ chồng đã đổi sau nhập khẩu hình. Cần xem lại kết quả; tiếp tục lưu/xuất với thay đổi này?",parent=settings):return
            if dialogue and (sound.get() or captions.get() or whisper.get()):
                messagebox.showwarning("Chọn một kiểu âm thanh/phụ đề","Lồng tiếng theo cảnh tự tạo phụ đề từ lời thoại. Bỏ âm thanh mới, SRT và Whisper.",parent=settings);return
            if whisper.get() and (not sound.get() or captions.get()):
                messagebox.showwarning("Chọn một kiểu phụ đề","Whisper cần âm thanh mới và không dùng cùng SRT.",parent=settings);return
            try:
                voice_level=int(voice_volume.get());music_level=int(music_volume.get());ambient=ambient_level.get()
                if not all(0<=v<=100 for v in (voice_level,music_level,ambient)):raise ValueError
            except ValueError:
                messagebox.showwarning("Âm lượng chưa hợp lệ","Nhập số nguyên từ 0 đến 100%.",parent=settings);return
            options={"audio":sound.get() or None,"subtitles":captions.get() or None,
                "transition_ms":fades[fade.get()],"dialogue":dict(dialogue),
                "asr_model":whisper.get() or None,"music":music.get() or None,
                "music_volume":music_level,"voice_volume":voice_level,
                "keep_original":keep_original.get(),"ambient_volume":ambient}
            if review_guard is not None:options["review_guard"]=review_guard
            return options
        def save_draft():
            nonlocal draft_saving
            if not existing_folder or draft_saving:return
            options=collect_options()
            if options is None:return
            dest=filedialog.asksaveasfilename(parent=settings,title="Lưu nháp hậu kỳ mới",defaultextension=".cstudio.json",
                initialfile="Creative-Studio-nhap.cstudio.json",filetypes=[("Dự án Creative Studio","*.cstudio.json")])
            if not dest:return
            if not messagebox.askyesno("Lưu nháp hậu kỳ",
                "Lưu bộ clip và thiết lập hiện tại vào dự án cục bộ mới. Có thể chứa đường dẫn và lời thoại riêng tư. "
                "Không tạo MP4, không gọi AI, không cấp dấu duyệt. Gắn đường dẫn và SHA-256 của nháp với hồ sơ hiện tại để tiếp tục hậu kỳ (tự lưu cục bộ nếu bật). Lưu?",parent=settings):return
            try:
                draft_state=capture_workspace();draft_folder=progress_folder
                if Path(existing_folder).resolve(strict=True)!=draft_folder:draft_folder=None
            except (ValueError,TypeError,OSError):draft_state=draft_folder=None
            from comfy_bridge import save_existing_movie_draft
            cancel=threading.Event();results=queue.Queue()
            draft_saving=True
            wait=tk.Toplevel(settings);wait.title("Lưu nháp hậu kỳ");wait.transient(settings);wait.grab_set()
            area=ttk.Frame(wait,padding=16);area.pack(fill="both",expand=True)
            ttk.Label(area,text="Đang kiểm tra bộ clip và lưu dự án…",wraplength=330).pack(anchor="w",pady=(0,8))
            stop=ttk.Button(area,text="Dừng lưu",command=cancel.set);stop.pack(anchor="e")
            wait.protocol("WM_DELETE_WINDOW",cancel.set)
            def worker():
                try:results.put((True,save_existing_movie_draft(movie_plan,existing_folder,dest,True,cancel,with_digest=True,**options)))
                except Exception as error:results.put((False,str(error)))
            def poll_draft():
                nonlocal draft_saving,last_post_draft
                try:ok,value=results.get_nowait()
                except queue.Empty:
                    wait.after(100,poll_draft);return
                draft_saving=False;wait.destroy();settings.grab_set()
                if not ok:messagebox.showwarning("Chưa lưu bản nháp",value,parent=settings);return
                path,notice,digest=value
                link_note=" Mở lại bằng Mở dự án/Dự án gần đây."
                try:
                    candidate=make_draft_hint(draft_state,draft_folder,path,digest,skills)
                    if matching_draft_hint(candidate,capture_workspace(),progress_folder,skills) is not None:
                        last_post_draft=candidate
                        if checkpoint_now(force=True):
                            link_note=" Đã gắn với hồ sơ. Dùng Tiếp tục hậu kỳ đã lưu; nếu tự lưu tắt, lưu điểm tiếp tục kèm thư mục để giữ liên kết."
                        else:link_note=" Đã gắn trong phiên, nhưng tự lưu thất bại. Lưu điểm tiếp tục thủ công hoặc mở dự án riêng."
                except (TypeError,ValueError,OSError):
                    link_note=" Không gắn được nháp vào hồ sơ; dự án đã lưu, mở riêng bằng Mở dự án."
                messagebox.showinfo("Đã lưu nháp hậu kỳ",f"{path}\nChưa xuất phim; cần kiểm tra lại nguồn và chất lượng."+link_note+notice,parent=settings)
            threading.Thread(target=worker,daemon=True).start();wait.after(100,poll_draft)
        if existing_folder:
            draft_button=ttk.Button(body,text="Lưu nháp hậu kỳ…",command=save_draft)
            draft_button.pack(anchor="w",before=final_hint,pady=(4,0))
        def execute():
            if draft_saving:return
            options=collect_options()
            if options is None:return
            voice_level=options["voice_volume"];music_level=options["music_volume"];ambient=options["ambient_volume"]
            dest=filedialog.asksaveasfilename(parent=settings,defaultextension=".mp4",initialfile="Creative-Studio.mp4",filetypes=[("MP4","*.mp4")])
            if not dest:return
            confirmation=(f"Dựng {len(movie_plan['shots'])} clip từ {existing_folder} và lưu phim tại {dest}. Không gọi ComfyUI, không đổi file nguồn." if existing_folder else
                f"Tạo {len(movie_plan['shots'])} clip và ghép phim tại {dest}. Xác nhận workflow và máy chủ ComfyUI cục bộ tin cậy, không bật dịch vụ trả phí.")
            confirmation+="\nChuyển cảnh: "+fade.get()
            if review_text:confirmation+="\n"+review_text+"\nTiếp tục với trạng thái duyệt hiện tại? Không tự duyệt cảnh."
            if sound.get():confirmation+=f"\nÂm thanh chính: {Path(sound.get()).name} · {voice_level}%"
            if dialogue:confirmation+=f"\nLời thoại: {voice_status.get()} · {voice_level}%"
            if sound.get() or dialogue:confirmation+=f"\nNền gốc dưới lời thoại: {ambient}%"
            else:confirmation+="\nTiếng gốc: "+("giữ nguyên" if keep_original.get() else "tắt")
            if music.get():confirmation+=f"\nNhạc nền: {Path(music.get()).name} · {music_level}%"
            confirmation+="\nTự lưu kế hoạch và kiểm tra kỹ thuật trước/sau xuất. Tiếp tục?"
            if not messagebox.askyesno("Xác nhận tạo phim",confirmation,parent=settings):return
            if existing_folder is None:
                try:options["on_batch"]=new_batch_checkpoint()
                except (ValueError,TypeError,OSError) as error:messagebox.showwarning("Điểm tự lưu",str(error),parent=settings);return
            dismiss(rescan=False);batch_cancel.clear()
            def run():
                receipt=[]
                movie,project=run_movie(movie_plan,existing_folder if existing_folder else graph,dest,True,
                    batch_cancel,lambda v:events.put(("progress",v)),on_export=receipt.append,**options)
                return movie,project,receipt[0] if receipt else None
            if launch("movie",run) is not True and on_return is not None:on_return()
        ttk.Button(footer,text="Về tiến độ" if on_return is not None else "Hủy",command=dismiss).pack(side="left")
        command_button=ttk.Button(footer,text="Thiết lập bằng lệnh",command=movie_command_dialog)
        command_button.pack(side="left",padx=5)
        run_button=ttk.Button(footer,text="Chọn nơi lưu và tạo phim",style="Primary.TButton",command=execute)
        run_button.pack(side="right")
        settings.protocol("WM_DELETE_WINDOW",dismiss)
        if check_layout:
            settings.geometry("560x350");settings.update_idletasks();settings.update()
            if str(ambient_slider.cget("state"))!="disabled":
                raise RuntimeError("Ambient control must wait for speech source")
            sound.set("mock.wav");ambient_slider.set(37);settings.update_idletasks()
            if ambient_level.get()!=37 or ambient_readout.get()!="37%" or not original_check.instate(["disabled"]):
                raise RuntimeError("Ambient slider or source mode not synchronized")
            if experience_button.instate(["disabled"]):
                raise RuntimeError("Matching production experience unavailable")
            from unittest.mock import patch
            with patch.object(messagebox,"askyesno",return_value=False):experience_button.invoke()
            if ambient_level.get()!=37:raise RuntimeError("Rejected experience changed levels")
            with patch.object(messagebox,"askyesno",return_value=True):experience_button.invoke()
            if ambient_level.get()!=42 or voice_volume.get()!="76" or fades[fade.get()]!=(500 if len(movie_plan["shots"])>1 else 0) or sound.get()!="mock.wav":
                raise RuntimeError("Compatible production experience not applied to movie controls")
            if not command_button.winfo_ismapped():raise RuntimeError("Movie command control clipped")
            if existing_folder:
                with patch.object(filedialog,"asksaveasfilename",return_value="mock.cstudio.json"),patch.object(messagebox,"askyesno",return_value=False),patch("comfy_bridge.save_existing_movie_draft",side_effect=AssertionError("Declined draft save")):
                    draft_button.invoke()
            with patch.object(messagebox,"askyesno",return_value=False):
                if apply_movie_command("Dựng tất cả cảnh; tiếng nền gốc 31%; lời thoại 72%; xuất MP4",settings):
                    raise RuntimeError("Rejected movie command was applied")
            if ambient_level.get()!=42:raise RuntimeError("Rejected command changed ambient")
            with patch.object(messagebox,"askyesno",return_value=True):
                if not apply_movie_command("Dựng tất cả cảnh; tiếng nền gốc 31%; lời thoại 72%; xuất MP4",settings):
                    raise RuntimeError("Valid movie command was rejected")
            if ambient_level.get()!=31 or voice_volume.get()!="72" or sound.get()!="mock.wav":
                raise RuntimeError("Movie command changed wrong settings or source")
            with patch.object(messagebox,"askyesno",return_value=False):
                if apply_movie_command("Dùng kinh nghiệm; lời thoại 83%",settings):
                    raise RuntimeError("Rejected experience command was applied")
            if ambient_level.get()!=31:raise RuntimeError("Rejected experience command changed ambient")
            with patch.object(messagebox,"askyesno",return_value=True):
                if not apply_movie_command("Dùng kinh nghiệm; lời thoại 83%",settings):
                    raise RuntimeError("Compatible experience command was rejected")
            if ambient_level.get()!=42 or voice_volume.get()!="83" or sound.get()!="mock.wav":
                raise RuntimeError("Experience command failed to preserve sources or explicit override")
            # Exercise the actual movie button/callback without invoking AI or changing any source implicitly.
            import tempfile,wave
            with tempfile.TemporaryDirectory() as folder:
                take=Path(folder)/"voice.wav"
                with wave.open(str(take),"wb") as wav:
                    wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b"\0\0"*1600)
                music.set(str(Path(folder)/"background.wav"));captions.set("mock.srt")
                original_state=movie_voice_state()
                def rejected_bridge(_parent,*,on_audio,palette):
                    if on_audio(take,"Chào em!"):raise AssertionError("Declined voice applied")
                with patch("voice_bridge_gui.open_voice_bridge",side_effect=rejected_bridge),patch.object(messagebox,"askyesno",return_value=False) as confirm:
                    movie_voice_button.invoke()
                    if confirm.call_count!=1:raise RuntimeError("Declined voice confirmation count incorrect")
                if movie_voice_state()!=original_state:raise RuntimeError("Declined voice changed settings")
                def stale_bridge(_parent,*,on_audio,palette):
                    ambient_level.set(41)
                    try:on_audio(take,"Chào em!")
                    except ValueError:pass
                    else:raise AssertionError("Stale voice callback accepted")
                with patch("voice_bridge_gui.open_voice_bridge",side_effect=stale_bridge),patch.object(messagebox,"askyesno") as confirm:
                    movie_voice_button.invoke()
                    if confirm.called:raise RuntimeError("Stale voice reached confirmation")
                ambient_level.set(original_state[6])
                def changed_during_confirmation(*_,**__):
                    voice_volume.set("79")
                    return True
                def stale_confirmation_bridge(_parent,*,on_audio,palette):
                    try:on_audio(take,"Chào em!")
                    except ValueError:pass
                    else:raise AssertionError("Voice accepted after settings changed during confirmation")
                with patch("voice_bridge_gui.open_voice_bridge",side_effect=stale_confirmation_bridge),patch.object(messagebox,"askyesno",side_effect=changed_during_confirmation) as confirm:
                    movie_voice_button.invoke()
                    if confirm.call_count!=1 or sound.get()!=original_state[0]:raise RuntimeError("Stale voice confirmation changed source")
                voice_volume.set(original_state[7])
                def accepted_bridge(_parent,*,on_audio,palette):
                    if not on_audio(take,"Chào em!"):raise AssertionError("Confirmed voice rejected")
                    try:on_audio(take,"Chào em!")
                    except ValueError:pass
                    else:raise AssertionError("Voice applied twice")
                with patch("voice_bridge_gui.open_voice_bridge",side_effect=accepted_bridge),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                    movie_voice_button.invoke()
                    if confirm.call_count!=1:raise RuntimeError("Voice confirmation count incorrect")
                if sound.get()!=str(take.resolve()) or movie_voice_state()[1:]!=original_state[1:]:
                    raise RuntimeError("Voice bridge changed unrelated movie settings")
                options=collect_options()
                if options is None or options["audio"]!=str(take.resolve()) or options["ambient_volume"]!=42 or options["voice_volume"]!=83:
                    raise RuntimeError("Voice take missing from movie pipeline")
                # The local provider reuses the same guarded handoff and attaches only its paired SRT.
                local_srt=take.with_suffix(".srt")
                local_srt.write_text("1\n00:00:00,000 --> 00:00:00,100\nChào em!\n",encoding="utf-8")
                def local_movie(_parent,*,on_audio,palette):
                    if not on_audio(take,"Chào em!",srt=local_srt):raise AssertionError("Local voice was rejected")
                with patch("local_voice_gui.open_local_voice",side_effect=local_movie),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                    local_movie_voice_button.invoke()
                    if confirm.call_count!=1:raise RuntimeError("Local voice confirmation missing")
                if sound.get()!=str(take.resolve()) or captions.get()!=str(local_srt.resolve()) or music.get()!=original_state[1] or movie_voice_state()[3:]!=original_state[3:]:
                    raise RuntimeError("Local provider did not preserve unrelated movie settings")
                def multi_movie(_parent,*,on_audio,palette):
                    try:on_audio(take,"Đinh: Chào")
                    except ValueError:pass
                    else:raise AssertionError("Multi-role take without SRT accepted")
                    if not on_audio(take,"Đinh: Chào",srt=local_srt):raise AssertionError("Multi-role voice was rejected")
                multi_before=movie_voice_state()
                with patch("local_dialogue_gui.open_local_dialogue",side_effect=multi_movie),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                    movie_dialogue_button.invoke()
                    if confirm.call_count!=1:raise RuntimeError("Multi-role confirmation missing")
                if movie_voice_state()!=multi_before:raise RuntimeError("Multi-role handoff changed unrelated settings")
                sound.set("mock.wav");music.set("");captions.set("")
                dialogue[1]=("Piper","Chào em!")
                with patch("voice_bridge_gui.open_voice_bridge") as bridge,patch.object(messagebox,"showwarning") as warn:
                    movie_voice_button.invoke()
                    if bridge.called or not warn.called:raise RuntimeError("Voice bridge implicitly replaced Piper dialogue")
                dialogue.clear()
                # A child which closes without using a take cannot later change settings.
                callbacks=[]
                def cancelled_bridge(_parent,*,on_audio,palette):
                    callbacks.append(on_audio)
                    return None
                with patch("voice_bridge_gui.open_voice_bridge",side_effect=cancelled_bridge):
                    movie_voice_button.invoke()
                try:callbacks[0](take,"Chào em!")
                except ValueError:pass
                else:raise RuntimeError("Closed voice session changed settings")
                if sound.get()!="mock.wav":raise RuntimeError("Cancelled voice changed source")
                # Import numbered offline recordings, without replacing the current audio mode.
                with patch.object(filedialog,"askdirectory") as choose,patch.object(messagebox,"showwarning") as warn:
                    recording_button.invoke()
                    if choose.called or not warn.called:raise RuntimeError("Recording import ignored whole-film audio")
                sound.set("")
                count=len(movie_plan["shots"])
                recording=Path(folder)/f"shot-{count:03}.wav";recording.write_bytes(take.read_bytes())
                (Path(folder)/f"shot-{count:03}.txt").write_text("Chào em!",encoding="utf-8-sig")
                with patch.object(filedialog,"askdirectory",return_value=folder),patch.object(messagebox,"askyesno",return_value=False):
                    recording_button.invoke()
                if dialogue:raise RuntimeError("Declined recording import changed dialogue")
                with patch.object(filedialog,"askdirectory",return_value=folder),patch.object(messagebox,"askyesno",return_value=True):
                    recording_button.invoke()
                if dialogue!={count:(recording.resolve(),"Chào em!")} or voice_status.get()!="0 Piper · 1 bản thu":
                    raise RuntimeError("Numbered recording did not reach movie settings")
                with patch.object(filedialog,"askdirectory",return_value=folder),patch.object(messagebox,"askyesno") as confirm,patch.object(messagebox,"showwarning") as warn:
                    recording_button.invoke()
                    if confirm.called or not warn.called:raise RuntimeError("Recording import tried to replace an assigned scene")
                from creative_studio_lite import LocalVoice
                model=Path(folder)/"voice.onnx";profile=LocalVoice(model,0)
                manifest=Path(folder)/"loi-thoai.txt"
                manifest.write_text(f"{count} | Ninh | Trùng cảnh",encoding="utf-8")
                with patch("creative_studio_lite.load_voice_library",return_value={"Ninh":profile}):
                    child,editor,load_button,apply_button=edit_movie_dialogue()
                    with patch.object(filedialog,"askopenfilename",return_value=str(manifest)),patch.object(messagebox,"askyesno") as confirm,patch.object(messagebox,"showwarning") as warn:
                        load_button.invoke()
                        if confirm.called or not warn.called or editor.get("1.0","end-1c"):raise RuntimeError("Piper TXT collided with recorded scene")
                    child.destroy();settings.grab_set()
                    if count==1:clear_dialogue()
                    manifest.write_text("1 | Ninh | Xin chào!",encoding="utf-8-sig")
                    child,editor,load_button,apply_button=edit_movie_dialogue()
                    with patch.object(filedialog,"askopenfilename",return_value=str(manifest)),patch.object(messagebox,"askyesno",return_value=False):
                        load_button.invoke()
                    if editor.get("1.0","end-1c"):raise RuntimeError("Declined TXT changed draft")
                    with patch.object(filedialog,"askopenfilename",return_value=str(manifest)),patch.object(messagebox,"askyesno",return_value=True):
                        load_button.invoke()
                    if editor.get("1.0","end-1c")!="1 | Ninh | Xin chào!":raise RuntimeError("TXT not loaded into editor")
                    if 1 in dialogue:raise RuntimeError("TXT was applied before review")
                    apply_button.invoke()
                wanted={1:(profile,"Xin chào!")}
                if count>1:wanted[count]=(recording.resolve(),"Chào em!")
                if dialogue!=wanted or collect_options()["dialogue"]!=wanted:
                    raise RuntimeError("Piper and recorded dialogue did not survive application")
                if ambient_level.get()!=42 or voice_volume.get()!="83":raise RuntimeError("Dialogue import changed mix")
                test_clip=Path(folder)/"timing-fixture.mp4";test_clip.write_bytes(b"fixture video")
                voice_seconds=[.6]
                def inspect_timing_fixture(path,_binary):
                    if path==test_clip.resolve():return {"streams":[{"codec_type":"video","duration":"1.5"}],"format":{"duration":"1.5"}}
                    return {"streams":[{"codec_type":"audio","duration":str(voice_seconds[0])}],"format":{"duration":str(voice_seconds[0])}}
                with patch("comfy_bridge.numbered_scene_clip",return_value=test_clip.resolve()),patch("quality_check.local_probe",side_effect=inspect_timing_fixture):
                    with patch("vietnamese_voice_bridge.scene_character_names",return_value=("Đinh","Ninh")):
                        manager,selected,speaker_choice,create,next_missing,remove,close,timing_button,lip_button,local_create,multi_create=open_scene_voice_dialog()
                    selected.set("Cảnh 01");before=movie_voice_state()
                    if speaker_choice.get()!="Không gán":raise RuntimeError("Character was automatically selected")
                    speaker_choice.set("Nhân vật: Ninh")
                    callbacks=[]
                    def declined_scene(_parent,*,on_audio,initial_text,scene,palette,character=None):
                        if not scene or initial_text!="Xin chào!" or character!="Ninh":raise AssertionError("Wrong scene dialogue or character passed to bridge")
                        callbacks.append(on_audio)
                        if on_audio(take,"Lời mới"):raise AssertionError("Declined scene voice applied")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=declined_scene),patch.object(messagebox,"askyesno",return_value=False) as confirm:
                        create.invoke()
                        if confirm.call_count!=1:raise RuntimeError("Scene voice confirmation count incorrect")
                    if movie_voice_state()!=before:raise RuntimeError("Declined scene voice changed settings")
                    def changed_character(_parent,*,on_audio,initial_text,scene,palette,character=None):
                        if character!="Ninh":raise AssertionError("Wrong saved character selected")
                        speaker_choice.set("Nhân vật: Đinh")
                        try:on_audio(take,"Lời mới")
                        except ValueError:pass
                        else:raise AssertionError("Changed character selection accepted")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=changed_character),patch.object(messagebox,"askyesno") as confirm:
                        create.invoke()
                        if confirm.called or dialogue!=wanted:raise RuntimeError("Stale character received a take")
                    speaker_choice.set("Không gán")
                    try:callbacks[0](take,"Lời mới")
                    except ValueError:pass
                    else:raise RuntimeError("Closed scene bridge callback was accepted")
                    def stale_scene(_parent,*,on_audio,initial_text,scene,palette):
                        ambient_level.set(41)
                        try:on_audio(take,"Lời mới")
                        except ValueError:pass
                        else:raise AssertionError("Stale scene voice callback accepted")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=stale_scene),patch.object(messagebox,"askyesno") as confirm:
                        create.invoke()
                        if confirm.called:raise RuntimeError("Stale scene voice reached confirmation")
                    ambient_level.set(before[6])
                    def changed_during_scene_confirmation(*_,**__):
                        voice_volume.set("79")
                        return True
                    def stale_scene_confirm(_parent,*,on_audio,initial_text,scene,palette):
                        try:on_audio(take,"Lời mới")
                        except ValueError:pass
                        else:raise AssertionError("Stale scene voice confirmation accepted")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=stale_scene_confirm),patch.object(messagebox,"askyesno",side_effect=changed_during_scene_confirmation) as confirm:
                        create.invoke()
                        if confirm.call_count!=1 or dialogue!=wanted:raise RuntimeError("Stale scene confirmation changed dialogue")
                    voice_volume.set(before[7])
                    # Simulate the saved file changing during the confirmation dialog.
                    original_take=take.read_bytes()
                    def changed_take_during_confirmation(*_,**__):
                        take.write_bytes(original_take+b"changed")
                        return True
                    def stale_file_confirm(_parent,*,on_audio,initial_text,scene,palette):
                        try:on_audio(take,"Lời mới")
                        except ValueError:pass
                        else:raise AssertionError("Changed take was accepted")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=stale_file_confirm),patch.object(messagebox,"askyesno",side_effect=changed_take_during_confirmation) as confirm:
                        create.invoke()
                        if confirm.call_count!=1 or dialogue!=wanted:raise RuntimeError("Changed take altered assigned scene")
                    take.write_bytes(original_take)
                    if count>1:
                        def changed_scene(_parent,*,on_audio,initial_text,scene,palette):
                            selected.set("Cảnh 02")
                            try:on_audio(take,"Lời mới")
                            except ValueError:pass
                            else:raise AssertionError("Changed scene selection accepted")
                        with patch("voice_bridge_gui.open_voice_bridge",side_effect=changed_scene),patch.object(messagebox,"askyesno") as confirm:
                            create.invoke()
                            if confirm.called or dialogue!=wanted:raise RuntimeError("Wrong scene received voice")
                        selected.set("Cảnh 01")
                    # A definite overrun is rejected before the confirmation/assignment.
                    voice_seconds[0]=2.5
                    def long_take(_parent,*,on_audio,initial_text,scene,palette):
                        if on_audio(take,"Lời mới"):raise AssertionError("Overlong take was assigned")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=long_take),patch.object(messagebox,"askyesno") as confirm,patch.object(messagebox,"showwarning") as warn:
                        create.invoke()
                        if confirm.called or not warn.called or dialogue!=wanted:raise RuntimeError("Overlong take changed scene dialogue")
                    voice_seconds[0]=.6
                    def accepted_scene(_parent,*,on_audio,initial_text,scene,palette):
                        if not on_audio(take,"Lời mới"):raise AssertionError("Confirmed scene voice was rejected")
                        try:on_audio(take,"Lời mới")
                        except ValueError:pass
                        else:raise AssertionError("Scene voice callback applied twice")
                    with patch("voice_bridge_gui.open_voice_bridge",side_effect=accepted_scene),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                        create.invoke()
                        if confirm.call_count!=1:raise RuntimeError("Scene voice applied without one confirmation")
                    revised={**wanted,1:(take.resolve(),"Lời mới")}
                    # Local Voice AI must pass the same timing guard and character selection.
                    speaker_choice.set("Nhân vật: Ninh")
                    def local_scene(_parent,*,on_audio,initial_text,scene,palette,character=None):
                        if not scene or character!="Ninh" or initial_text!="Lời mới":raise AssertionError("Local scene handoff lost character/text")
                        if not on_audio(take,"Lời mới"):raise AssertionError("Local scene take rejected")
                    with patch("local_voice_gui.open_local_voice",side_effect=local_scene),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                        local_create.invoke()
                        if confirm.call_count!=1:raise RuntimeError("Local scene did not confirm")
                    speaker_choice.set("Không gán")
                    if dialogue!=revised or dialogue_text.get() or movie_voice_state()[:9]!=before[:9]:
                        raise RuntimeError("Scene replacement modified other sources or left stale Piper text")
                    with patch.object(messagebox,"showinfo") as info:
                        timing_button.invoke()
                        if not info.called or "1.50s" not in info.call_args.args[1]:raise RuntimeError("Timing check did not display measured scene")
                    with patch("lip_sync_gui.open_lip_sync") as opener,patch.object(messagebox,"askyesno",return_value=False):
                        lip_button.invoke()
                        if opener.called:raise RuntimeError("Declined lip-sync started tool")
                    def open_locked(_parent,*,video,voice,settings,input_guard,on_import=None,speech_delay_ms=0,speech_tail_ms=0):
                        if video!=str(test_clip.resolve()) or voice!=str(take.resolve()):
                            raise AssertionError("Wrong scene inputs handed to lip-sync")
                        input_guard()
                        if (speech_delay_ms,speech_tail_ms)!=(0,fades[fade.get()] if count>1 else 0):
                            raise AssertionError("Incorrect overlap window handed to lip-sync")
                        if not callable(on_import):raise AssertionError("Scene result import callback missing")
                        return None
                    with patch("lip_sync_gui.open_lip_sync",side_effect=open_locked) as opener,patch.object(messagebox,"askyesno",return_value=True):
                        lip_button.invoke()
                        if opener.call_count!=1:raise RuntimeError("Confirmed lip-sync handoff missing")
                    # A changed clip during handoff cannot open even the guarded dialog.
                    original_clip=test_clip.read_bytes()
                    def change_clip(*_,**__):
                        test_clip.write_bytes(original_clip+b"changed");return True
                    with patch("lip_sync_gui.open_lip_sync") as opener,patch.object(messagebox,"askyesno",side_effect=change_clip),patch.object(messagebox,"showwarning") as warn:
                        lip_button.invoke()
                        if opener.called or not warn.called:raise RuntimeError("Stale scene lip-sync handoff opened")
                    test_clip.write_bytes(original_clip)
                    from scene_dialogue import from_srt
                    local_srt.write_text("1\n00:00:00,000 --> 00:00:00,100\nĐinh: Chào!\n\n2\n00:00:00,200 --> 00:00:00,300\nNinh: Vâng.\n",encoding="utf-8")
                    def multi_scene(_parent,*,on_audio,scene,palette,scene_budget=None,scene_preview=None):
                        if not scene:raise AssertionError("Wrong multi-role scope")
                        if scene_budget is None or abs(scene_budget-(1.5-(fades[fade.get()]/1000 if count>1 else 0)))>.04:
                            raise AssertionError("Missing or incorrect measured scene budget")
                        if scene_preview is None or scene_preview.clip!=test_clip.resolve() or scene_preview.index!=0 or scene_preview.ambient!=42 or scene_preview.voice!=83:
                            raise AssertionError("Scene preview lost clip or mix settings")
                        try:on_audio(take,"Đinh: Chào!")
                        except ValueError:pass
                        else:raise AssertionError("Scene multi-role accepted missing SRT")
                        if not on_audio(take,"Đinh: Chào!",srt=local_srt):raise AssertionError("Multi-role scene rejected")
                    with patch("local_dialogue_gui.open_local_dialogue",side_effect=multi_scene),patch.object(messagebox,"askyesno",return_value=True) as confirm:
                        multi_create.invoke()
                        if confirm.call_count!=1:raise RuntimeError("Multi-role scene missing confirmation")
                    revised[1]=(take.resolve(),from_srt(take,local_srt))
                    if dialogue!=revised or collect_options()["dialogue"]!=revised or not lip_button.instate(["disabled"]):
                        raise RuntimeError("Multi-role scene handoff lost timing or enabled one-face lip-sync")
                    with patch.object(messagebox,"askyesno",return_value=False):remove.invoke()
                    if dialogue!=revised:raise RuntimeError("Declined scene removal changed dialogue")
                    with patch.object(messagebox,"askyesno",return_value=True):remove.invoke()
                    del revised[1]
                    if dialogue!=revised or collect_options()["dialogue"]!=revised:
                        raise RuntimeError("Scene removal changed unrelated scenes")
                    next_missing.invoke()
                    if int(selected.get().split()[-1]) in dialogue:raise RuntimeError("Next missing selected an assigned scene")
                    close.invoke()
                    if manager.winfo_exists() or selected.trace_info():raise RuntimeError("Scene voice window retained callbacks")
                clear_dialogue()
            if not movie_voice_button.winfo_ismapped():raise RuntimeError("Movie voice button not mapped")
            sound.set("")
            with patch.object(messagebox,"showwarning"),patch.object(messagebox,"askyesno") as confirm:
                if apply_movie_command("Dùng kinh nghiệm",settings) or confirm.called:
                    raise RuntimeError("Incompatible experience command reached confirmation")
            if not experience_button.instate(["disabled"]):raise RuntimeError("Incompatible experience remained available")
            if original_check.instate(["disabled"]) or str(ambient_slider.cget("state"))!="disabled":
                raise RuntimeError("Original soundtrack mode not restored")
            if not run_button.winfo_ismapped() or run_button.winfo_rooty()+run_button.winfo_height()>settings.winfo_rooty()+settings.winfo_height():
                raise RuntimeError("Movie confirmation footer clipped")
            canvas.yview_moveto(0);settings.update_idletasks()
            canvas.yview_moveto(1);settings.update_idletasks()
            hint_y=final_hint.winfo_rooty()-canvas.winfo_rooty()
            if (canvas.yview()[1]<.99 or hint_y<0 or hint_y+final_hint.winfo_height()>canvas.winfo_height()+1):
                raise RuntimeError("Movie options cannot scroll to final settings")
            dismiss()
            if any(var.trace_info() for var in (sound,music,keep_original,ambient_level)):
                raise RuntimeError("Movie settings retained Tcl variable callbacks")
        return settings
    comfy_button=ttk.Button(video_actions,text="Tạo clip ComfyUI cục bộ",command=start_comfy,state="disabled");comfy_button.pack(side="left")
    stop_comfy=ttk.Button(video_actions,text="Dừng chờ",command=batch_cancel.set,state="disabled");stop_comfy.pack(side="left",padx=8)
    folder_button=ttk.Button(video_actions,text="Nhập clip từ thư mục",command=import_folder,state="disabled");folder_button.pack(side="left",padx=8)
    movie_row=ttk.Frame(frame);movie_row.pack(fill="x",before=result,pady=(0,6))
    ttk.Label(movie_row,text="Nguồn video:").pack(side="left")
    source_mode=tk.StringVar(value="Clip có sẵn (Flow/Muse)")
    source_combo=ttk.Combobox(movie_row,textvariable=source_mode,values=SOURCES,state="readonly",width=24)
    source_combo.pack(side="left",padx=6);source_combo.bind("<<ComboboxSelected>>",update_movie_button)
    movie_button=ttk.Button(movie_row,text="Tạo phim MP4 tự động",style="Primary.TButton",command=start_movie);movie_button.pack(side="left")
    update_movie_button()
    def offer_pending_batch(source,completed,*,interrupted=False,selected=None,detail="",on_return=None):
        """Open only the exact consented batch handoff, preserving the main clip folder."""
        from scene_progress import pending_batch_handoff
        try:
            if plan is None or progress_folder is None:raise ValueError("Chưa có bộ cảnh đang làm.")
            hints=pending_batch_handoff(plan,progress_folder,source,completed,selected=selected,interrupted=interrupted)
        except (OSError,ValueError,TypeError) as error:
            messagebox.showwarning("Kiểm tra batch",detail+"\n"+str(error)+
                "\nGiữ nguyên bộ clip; mở Tiến độ sản xuất để kiểm tra thủ công.",parent=window)
            return False
        note="\nBatch: "+str(source)+"\nBộ cảnh chính: "+str(hints["folder"])+"."
        if hints["batch_hint"] is not None:note+="\nNhập batch để xem đề xuất nhập những cảnh đã tải."
        if hints["job_hint"] is not None:note+="\nKhôi phục batch để kiểm tra các cảnh chưa ghi nhận tải."
        if not messagebox.askyesno("Tiếp tục batch",detail+note+
                "\nMở Tiến độ từng cảnh với đúng batch này? Chưa nhập clip, gọi AI hoặc gửi lại tác vụ.",parent=window):
            return False
        return progress_dialog(folder_hint=hints["folder"],batch_hint=hints["batch_hint"],job_hint=hints["job_hint"],on_return=on_return) is True
    def poll():
        nonlocal plan,used_skill,poll_id,progress_folder,last_movie_receipt,last_movie_failure,pending_guided_return
        if not active:return
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=="progress":
                    mark(value,"warning");continue
                if kind=="batch-location":
                    progress_folder=value;continue
                step_return=pending_guided_return;pending_guided_return=None
                if kind=="models":
                    model.configure(values=value)
                    model.set(value[0] if value else "")
                    mark(f"Tìm thấy {len(value)} mô hình phù hợp." if value else "Chưa tìm thấy mô hình GGUF phù hợp.","success" if value else "warning")
                elif kind=="plan":
                    plan=value;used_skill=pending_skill
                    show_plan()
                elif kind=="review-existing":
                    movie_plan,state,reviewed=value
                    stop_comfy.configure(state="disabled");set_busy(False)
                    if batch_cancel.is_set():
                        mark("Đã dừng kiểm tra bộ cảnh.","warning")
                        if step_return is not None:step_return()
                        continue
                    from comfy_bridge import assemble_existing_movie
                    progress_folder=reviewed["folder"]
                    mark("Đã kiểm tra bộ cảnh. Dấu duyệt được đối chiếu theo nội dung tệp.","success")
                    setup_movie(None,assemble_existing_movie,movie_plan,existing_folder=progress_folder,review_guard=(state,reviewed),on_return=step_return)
                    continue
                elif kind=="comfy":
                    progress_folder=value[0].parent
                    mark(f"Đã lưu {len(value)} clip tại {value[0].parent}","success")
                    if on_clips and messagebox.askyesno("Nhập clip","Đưa toàn bộ clip mới vào màn hình dựng phim?",parent=window):
                        try:
                            if on_clips(value,plan["ratio"]):
                                set_busy(False);close();return
                        except Exception as error:messagebox.showerror("Không nhập được clip",str(error),parent=window)
                elif kind=="comfy-pending":
                    stop_comfy.configure(state="disabled");set_busy(False)
                    mark(f"Đã tạo {len(value)} bản clip riêng. Nhập batch trong Tiến độ từng cảnh.","success")
                    handed_off=False
                    try:
                        source=Path(value[0]).parent
                        completed=[int(Path(path).stem.split("-")[1]) for path in value]
                        if any(Path(path).parent!=source or Path(path).name!=f"shot-{n:03}.mp4" for path,n in zip(value,completed)):
                            raise ValueError("Đường dẫn clip không khớp batch.")
                    except (IndexError,ValueError,TypeError) as error:
                        messagebox.showwarning("Kiểm tra batch",str(error)+"\nMở Tiến độ sản xuất để kiểm tra thủ công.",parent=window)
                    else:
                        handed_off=offer_pending_batch(source,completed,detail=f"Đã tải {len(completed)} bản clip riêng.",on_return=step_return)
                    if not handed_off and step_return is not None:step_return()
                    continue
                elif kind=="batch-interrupted":
                    interrupted_kind=busy_kind
                    stop_comfy.configure(state="disabled");set_busy(False)
                    mark("Tạo clip bị gián đoạn; giữ các bản đã tải.","warning")
                    handed_off=False
                    if interrupted_kind=="comfy-pending" and plan is not None:
                        handed_off=offer_pending_batch(value.folder,value.completed,interrupted=True,selected=value.selected,detail=str(value),on_return=step_return)
                    elif not value.completed or plan is None:
                        messagebox.showwarning("Tạo phim chưa hoàn tất",str(value),parent=window)
                    elif messagebox.askyesno("Tiếp tục bộ clip dang dở",str(value)+
                            "\nDùng thư mục mới làm bộ cảnh đang làm? Không xóa bộ clip cũ; dấu duyệt phải xác minh lại. Lưu điểm tiếp tục nếu cần đóng phần mềm.",parent=window):
                        progress_folder=value.folder
                        handed_off=progress_dialog(folder_hint=value.folder,on_return=step_return) is True
                    if not handed_off and step_return is not None:step_return()
                    continue
                elif kind=="movie-interrupted":
                    last_movie_failure=value
                    stop_comfy.configure(state="disabled");set_busy(False)
                    mark("Dựng phim chưa hoàn tất. Có thể phục hồi trong Kiểm tra phim.","warning")
                    if offer_movie_recovery(value):close();return
                    continue
                elif kind=="movie":
                    movie,project,last_movie_receipt=value
                    last_movie_failure=None
                    mark(f"Đã xuất MP4: {movie}","success")
                    stop_comfy.configure(state="disabled");set_busy(False)
                    detail=f"Video: {movie}\nDự án để sửa lại: {project}\nBáo cáo kỹ thuật trước/sau xuất: {project.parent}"
                    if last_movie_receipt is not None:
                        if messagebox.askyesno("Đã tạo phim",detail+"\nXem và đánh giá phim ngay?",parent=window):
                            review_last_movie()
                    else:messagebox.showinfo("Đã tạo phim",detail+"\nChưa có mục kinh nghiệm cho lần xuất này.",parent=window)
                    continue
                elif busy_kind=="review-existing":
                    mark("Chưa xác minh được bộ cảnh.","error")
                    messagebox.showwarning("Kiểm tra bộ cảnh",value,parent=window)
                elif busy_kind=="comfy-pending":
                    mark("Tạo cảnh chưa hoàn tất; giữ các bản đã tải.","error")
                    messagebox.showerror("Tạo cảnh chưa hoàn tất",value,parent=window)
                elif busy_kind=="movie":
                    mark("Quy trình phim chưa hoàn tất. Xem thông báo để phục hồi.","error")
                    messagebox.showerror("Quy trình phim chưa hoàn tất",value,parent=window)
                else:mark("Lỗi: "+value,"error")
                stop_comfy.configure(state="disabled")
                set_busy(False)
                if step_return is not None:step_return()
        except queue.Empty:pass
        poll_id=window.after(100,poll)
    def close():
        nonlocal active
        if busy and busy_kind=="movie":
            if messagebox.askyesno("Đang tạo phim","Dừng quy trình? Chờ phần mềm kết thúc xử lý cục bộ rồi đóng cửa sổ. Tác vụ ComfyUI đang chạy có thể vẫn tiếp tục.",parent=window):
                batch_cancel.set();mark("Đang dừng quy trình…","warning")
            return
        if busy and not messagebox.askyesno("AI đang xử lý","Đóng cửa sổ? Tác vụ hiện tại trên máy chủ có thể vẫn chạy.",parent=window):return
        if not checkpoint_now(force=True) and not messagebox.askyesno("Tự lưu chưa thành công","Đóng mà không lưu được điểm tiếp tục mới? Bản tự lưu trước vẫn giữ nguyên.",parent=window):return
        if busy_kind in ("comfy","comfy-pending","movie","review-existing"):batch_cancel.set()
        active=False
        if auto_id is not None:window.after_cancel(auto_id)
        if poll_id is not None:window.after_cancel(poll_id)
        window.destroy();return True
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks()
        model.configure(values=("old-model",));model.set("old-model");consent.set(True)
        provider_name.set("Open WebUI cục bộ");reset_provider();window.update_idletasks()
        if not credentials.winfo_ismapped() or model.get() or consent.get():
            raise RuntimeError("Switching provider must clear stale model/consent")
        token.set("test-key")
        provider_name.set("Ollama trực tiếp");reset_provider();window.update_idletasks()
        if credentials.winfo_ismapped() or token.get():
            raise RuntimeError("Switching away must hide credentials and clear key")
        open_memory_editor(window,memory,apply_memory,palette,smoke=True)
        smoke_applied=[];smoke_styles=[];assistant_closed=[]
        def smoke_style(value,references,origin):
            approve_assistant_style(value,references,origin)
            current=capture_workspace()
            smoke_styles.append((current["style"],current["styleReferences"],current["styleSkill"]))
        open_production_assistant(window,palette,"Một cảnh thử",1,"9:16",skills[0],
                                  "Clip có sẵn (Flow/Muse)",memory,lambda _:True,smoke=True,
                                  on_experience=set_experience,on_editor_settings=lambda value,parent:smoke_applied.append(value) or True,
                                  on_style=smoke_style,on_close=lambda:assistant_closed.append(True))
        if assistant_closed!=[True]:raise RuntimeError("Assistant did not return after closing")
        if experience_profile is not None or len(smoke_applied)!=1 or smoke_applied[0]["ratio"]!="9:16":
            raise RuntimeError("Experience assistant dispatch failed")
        if (len(smoke_styles)!=2 or smoke_styles[0][0] is None or smoke_styles[0][1:]!=([],skills[0]["id"])
                or smoke_styles[1]!=(None,None,None)):
            raise RuntimeError("Assistant style approval/clear must update workspace evidence")
        open_reference(window,palette,None,apply_reference,smoke=True)
        from style_profiles import suggest_style
        apply_style(suggest_style(skills[0]["id"]))
        remember_style_evidence([],skills[0]["id"])
        open_style_editor(window,skills[0]["id"],None,style_profile,apply_style,smoke=True,
                          initial_references=style_references,initial_skill=style_skill,on_evidence=remember_style_evidence)
        if style_profile is not None or style_references is not None or style_skill is not None:
            raise RuntimeError("Cleared style must not retain its workspace evidence")
        idea.insert("1.0","Đinh và Ninh — cảnh thử")
        count.set("3");source_mode.set(SOURCES[1])
        draft=capture_workspace()
        provider_name.set("Open WebUI cục bộ");token.set("test-key");port.set("8081");consent.set(True)
        idea.delete("1.0","end");count.set("5")
        restore_workspace(draft)
        if capture_workspace()!=draft or token.get() or port.get()!="8080" or consent.get() or model.get():
            raise RuntimeError("Planning workspace restore failed")
        if not review_button.winfo_ismapped() or review_button.instate(["disabled"]):
            raise RuntimeError("Planning check must be accessible before a storyboard exists")
        review(smoke=True);production_overview(smoke=True)
        from production_planner import validate_plan
        from unittest.mock import patch
        used_skill=skills[0]
        plan=validate_plan({"shots":[{"description":"Thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}]},
                           1,"9:16",used_skill["id"])
        old_plan=plan
        initial_command_state=capture_workspace()
        command="Skill: Tự gợi ý; Số cảnh: 4; Tỷ lệ: 16:9; Nguồn: ComfyUI cục bộ\nÝ tưởng: MV ca nhạc mới"
        with patch.object(messagebox,"askyesno",return_value=False):
            if apply_planning_command(command,window) or capture_workspace()!=initial_command_state:
                raise RuntimeError("Rejected planning command changed workspace")
        with patch.object(messagebox,"showwarning"),patch.object(messagebox,"askyesno") as confirm:
            if apply_planning_command("Lệnh không hợp lệ",window) or confirm.called:
                raise RuntimeError("Invalid planning command reached confirmation")
        with patch.object(messagebox,"askyesno",return_value=True):
            if not apply_planning_command(command,window):
                raise RuntimeError("Valid planning command rejected")
        if (skill.get()!=next(x["title"] for x in skills if x["id"]=="music-video") or count.get()!="4" or ratio.get()!="16:9"
                or source_mode.get()!=SOURCES[1] or idea.get("1.0","end-1c")!="MV ca nhạc mới" or plan is not old_plan):
            raise RuntimeError("Planning command failed to resolve Skill or preserve storyboard")
        # Short commands must not change any project settings and only dispatch an allowed step.
        from unittest.mock import Mock
        before_short=capture_workspace()
        handler=Mock()
        with patch.object(messagebox,"askyesno",return_value=False):
            if apply_planning_command("Tiếp tục phim",window):raise RuntimeError("Declined quick command was accepted")
        with patch.object(messagebox,"askyesno",return_value=True):
            action=apply_planning_command("Tiếp tục phim",window)
            if not action or action[:2]!=("continue","progress") or not dispatch_planning_command(action,handler):
                raise RuntimeError("Quick continue did not dispatch")
        handler.assert_called_once_with("progress",None)
        if capture_workspace()!=before_short:raise RuntimeError("Quick command changed planning settings")
        handler.reset_mock()
        with patch.object(messagebox,"askyesno",return_value=True):
            action=apply_planning_command("Hoàn thiện phim",window)
            if not action or action[:2]!=("finish","finish-progress") or not dispatch_planning_command(action,handler):
                raise RuntimeError("Guided completion command did not dispatch")
        handler.assert_called_once_with("finish-progress",None)
        if capture_workspace()!=before_short:raise RuntimeError("Guided completion changed planning settings")
        with patch("planner_gui.open_production_progress") as overview:
            perform_production_step("finish-progress")
            overview.assert_called_once()
            if overview.call_args.kwargs["finish_movie"] is not True:
                raise RuntimeError("Guided completion lost the requested goal")
            dispatch=overview.call_args.kwargs["on_action"]
        idea.insert("end"," Changed after scan")
        with patch.object(messagebox,"showwarning") as warn,patch.object(messagebox,"askyesno",side_effect=AssertionError("Stale scan reached action")):
            dispatch("assistant")
            warn.assert_called_once()
        idea.delete("1.0","end");idea.insert("1.0",before_short["idea"])
        if capture_workspace()!=before_short:raise RuntimeError("Stale scan test changed workspace")
        # A guided child returns once to a fresh scan, not straight into another action.
        with patch("planner_gui.open_production_progress") as overview,patch("planner_gui.open_production_assistant") as assistant:
            finish_button.invoke()
            overview.assert_called_once()
            dispatch=overview.call_args.kwargs["on_action"]
            dispatch("assistant");dispatch("assistant")
            assistant.assert_called_once()
            on_close=assistant.call_args.kwargs["on_close"]
            if not callable(on_close):raise RuntimeError("Guided assistant did not receive return callback")
            idea.insert("end"," Updated during guided step")
            on_close();on_close()
            window.update_idletasks()
            if overview.call_count!=2 or overview.call_args.args[2]["idea"]!=idea.get("1.0","end-1c") or not overview.call_args.kwargs["finish_movie"]:
                raise RuntimeError("Guided return did not scan the latest workspace exactly once")
            assistant.assert_called_once()
            # A different overview supersedes the old continuation.
            dispatch=overview.call_args.kwargs["on_action"]
            dispatch("assistant")
            delayed=assistant.call_args.kwargs["on_close"]
            production_overview()
            count_before=overview.call_count
            delayed();window.update_idletasks()
            if overview.call_count!=count_before:raise RuntimeError("Superseded guide reopened")
        idea.delete("1.0","end");idea.insert("1.0",before_short["idea"])
        if capture_workspace()!=before_short:raise RuntimeError("Guided return changed project data")
        handler.reset_mock()
        with patch.object(messagebox,"askyesno",return_value=True):
            action=apply_planning_command("Duyệt cảnh còn lại",window)
            if not action or action[:2]!=("approval-review","approval-review") or not dispatch_planning_command(action,handler):
                raise RuntimeError("Review-only command did not dispatch")
        handler.assert_called_once_with("approval-review",progress_folder)
        if capture_workspace()!=before_short:raise RuntimeError("Review-only command changed planning settings")
        handler.reset_mock()
        with patch.object(messagebox,"askyesno",return_value=True):
            action=apply_planning_command("Mở nhật ký hậu kỳ",window)
            if not action or action[:2]!=("run-recovery","movie-run-recovery") or not dispatch_planning_command(action,handler):
                raise RuntimeError("Persistent recovery command did not dispatch")
        handler.assert_called_once_with("movie-run-recovery",None)
        if capture_workspace()!=before_short:raise RuntimeError("Persistent recovery changed workspace")
        handler.reset_mock()
        with patch.object(messagebox,"askyesno",return_value=True):
            action=apply_planning_command(command.replace("\nÝ tưởng:","; Bước: Dựng clip đã có\nÝ tưởng:"),window)
            if not action or action[:2]!=("reuse","movie-existing") or not dispatch_planning_command(action,handler):
                raise RuntimeError("Explicit reuse command failed")
        handler.assert_called_once_with("movie-existing",progress_folder)
        if capture_workspace()!=before_short or plan is not old_plan:raise RuntimeError("Reuse command changed saved plan")
        handler.reset_mock()
        with patch.object(messagebox,"showwarning") as warn,patch.object(messagebox,"askyesno") as confirm:
            if apply_planning_command("Phục hồi lần dựng",window):raise RuntimeError("Missing recovery accepted")
            warn.assert_called_once();confirm.assert_not_called()
        if not dispatch_planning_command(("load","load",command_route_stamp()),handler):raise RuntimeError("Load command dispatch failed")
        handler.assert_not_called()
        # A previously approved automatic step cannot silently fall back to another tool.
        with patch.object(messagebox,"showwarning") as warn:
            if dispatch_planning_command(("plan","local-plan",command_route_stamp()),handler):
                raise RuntimeError("Changed AI readiness silently switched route")
            warn.assert_called_once();handler.assert_not_called()
        # Even the same route must be reapproved if the chosen context changes.
        approved=("continue","progress",command_route_stamp())
        old_model=model.get();old_values=model.cget("values")
        model.configure(values=("different-model",));model.set("different-model")
        with patch.object(messagebox,"showwarning") as warn:
            if dispatch_planning_command(approved,handler):
                raise RuntimeError("Changed model reused old command approval")
            warn.assert_called_once();handler.assert_not_called()
        model.configure(values=old_values);model.set(old_model)
        # Parse a natural sentence using actual current defaults, and preview the inherited Skill.
        before_natural=capture_workspace()
        with patch.object(messagebox,"askyesno",return_value=False):
            if apply_planning_command("Chuẩn bị phim 2 cảnh về Một phim khác",window) or capture_workspace()!=before_natural:
                raise RuntimeError("Declined natural command changed workspace")
        with patch.object(messagebox,"showwarning") as warn,patch.object(messagebox,"askyesno") as confirm:
            if apply_planning_command("Tạo phim 2 cảnh 5 cảnh: A",window):raise RuntimeError("Conflicting natural command accepted")
            warn.assert_called_once();confirm.assert_not_called()
        handler.reset_mock()
        with patch.object(messagebox,"askyesno",return_value=True) as confirm:
            natural=apply_planning_command("Lập cảnh 4 cảnh 16:9 dùng ComfyUI về MV ca nhạc mới",window)
            if not natural or natural[:2]!=("plan","assistant") or not dispatch_planning_command(natural,handler):
                raise RuntimeError("Natural command did not route to the current safe planning tool")
            if "Dùng thiết lập hiện tại cho: Skill" not in confirm.call_args.args[1] or "Ý tưởng được nhận: MV ca nhạc mới" not in confirm.call_args.args[1]:
                raise RuntimeError("Natural command preview lost inherited settings or narrative")
        handler.assert_called_once_with("assistant",None)
        if capture_workspace()!=before_natural or plan is not old_plan:
            raise RuntimeError("Natural command unexpectedly replaced the plan")
        planning_command_dialog(smoke=True)
        planning_command_dialog(smoke=True,initial_command="Tạo phim tình cảm 8 cảnh 9:16 bằng Flow")
        learned_command=command.replace("Nguồn: ComfyUI cục bộ","Nguồn: ComfyUI cục bộ; Phong cách: Học từ video")
        active_ref={"schemaVersion":1,"analyzedSeconds":8,"changeCount":1,"medianSegmentSeconds":1}
        apply_reference(active_ref)
        before_learning=capture_workspace()
        with patch("style_library.list_entries",return_value=({},0)),patch.object(messagebox,"askyesno",return_value=False):
            if apply_planning_command(learned_command,window) or capture_workspace()!=before_learning:
                raise RuntimeError("Rejected style learning command changed workspace")
        with patch("style_library.list_entries",return_value=({},0)),patch.object(messagebox,"askyesno",return_value=True):
            if not apply_planning_command(learned_command,window):
                raise RuntimeError("Valid style learning command was rejected")
        if (style_profile is None or style_profile["pace"]!="energetic" or style_skill!="music-video"
                or style_references!=[active_ref] or plan is not old_plan):
            raise RuntimeError("Style learning command did not attach project evidence")
        apply_reference(None)
        before_learning=capture_workspace()
        with patch("style_library.list_entries",return_value=({},0)),patch.object(messagebox,"showwarning"),patch.object(messagebox,"askyesno") as confirm:
            if apply_planning_command(learned_command,window) or confirm.called or capture_workspace()!=before_learning:
                raise RuntimeError("Missing video evidence should not apply partial settings")
        restore_workspace(initial_command_state)
        count.set("3");source_mode.set(SOURCES[0])
        with patch.object(messagebox,"askyesno",return_value=False) as confirm,                 patch.object(filedialog,"askdirectory",side_effect=AssertionError("Rejected plan must not open source selection")):
            start_movie()
            if confirm.call_count!=1:raise RuntimeError("Mismatched plan was not confirmed before assembly")
        count.set("1");ratio.set("9:16");skill.set(used_skill["title"])
        setup_movie(None,lambda *_,**__:None,plan,existing_folder=Path.cwd(),check_layout=True)
        with patch.object(messagebox,"askyesno",side_effect=AssertionError("Matching plan does not need confirmation")):
            if not confirm_saved_plan():raise RuntimeError("Matching plan rejected")
        import tempfile
        sync_scene_progress()
        with tempfile.TemporaryDirectory() as temp:
            progress_folder=Path(temp).resolve();(progress_folder/"shot-001.mp4").write_bytes(b"fixture")
            from comfy_bridge import MovieInterrupted,save_movie_recovery,load_movie_recovery,movie_project_digest
            from quality_check import MovieCheckEvidence,Report
            from unittest.mock import Mock
            saved=progress_folder/"film.cstudio.json";saved.write_text("fixture",encoding="utf-8")
            report=Report("Lỗi trước dựng");report.add("error","srt_end","SRT dài hơn phim")
            failure=MovieInterrupted(RuntimeError("preflight failed"),progress_folder,saved,None,"before",
                                     checks=(MovieCheckEvidence.capture("before",report),))
            journal=save_movie_recovery(failure,movie_project_digest(saved))
            failure=load_movie_recovery(journal)
            from comfy_bridge import begin_movie_run,load_movie_run
            from quality_gui import open_movie_run_recovery
            run=begin_movie_run(saved,progress_folder/"unwritten.mp4",movie_project_digest(saved))
            if open_movie_run_recovery(window,palette,load_movie_run(run),smoke=True,on_resume_run=lambda _:(_ for _ in ()).throw(AssertionError("Unconfirmed resume"))):
                raise RuntimeError("Run journal smoke must not open project")
            candidate=progress_folder/"unwritten.mp4";candidate.write_bytes(b"independent audit candidate")
            if open_movie_run_recovery(window,palette,load_movie_run(run),smoke=True,on_resume_run=lambda _:(_ for _ in ()).throw(AssertionError("Unconfirmed resume"))):
                raise RuntimeError("Independent audit smoke must not open project")
            candidate.unlink()
            from creative_studio_lite import write_recent_projects
            from quality_gui import choose_recent_movie_recovery
            history=progress_folder/"recent-fixture.json"
            write_recent_projects(history,[saved])
            entry=choose_recent_movie_recovery(window,palette,history,smoke=True)
            if entry.path!=journal:raise RuntimeError("Recent journal selection failed")
            with patch("quality_gui.choose_recent_movie_recovery",return_value=None),patch.object(filedialog,"askopenfilename",side_effect=AssertionError("Cancelled chooser opened browse")):
                open_movie_recovery_file()
            with patch("quality_gui.choose_recent_movie_recovery",return_value=""),patch.object(filedialog,"askopenfilename",return_value=""),patch("comfy_bridge.load_movie_recovery",side_effect=AssertionError("Cancelled journal selection")):
                open_movie_recovery_file()
            with patch("quality_gui.choose_recent_movie_recovery",return_value=entry),patch("quality_gui.open_movie_recovery",return_value=False) as reviewed:
                before_journal=capture_workspace()
                open_movie_recovery_file()
                if reviewed.call_count!=1 or reviewed.call_args.args[2].recovery_path!=journal or capture_workspace()!=before_journal:
                    raise RuntimeError("Recent journal changed workspace or opened wrong evidence")
            opener=Mock(return_value=False)
            if offer_movie_recovery(failure,opener,smoke=True):raise RuntimeError("Cancelled project open closed planner")
            opener.assert_called_once()
            if opener.call_args.args[0]!=saved or opener.call_args.args[2].verify()!=saved:
                raise RuntimeError("Recovery opened wrong project or omitted journal guard")
            opener.reset_mock();opener.return_value=True
            saved.write_bytes(b"changed")
            with patch.object(messagebox,"showerror") as warning:
                if offer_movie_recovery(failure,opener,smoke=True):raise RuntimeError("Stale recovery opened changed project")
                warning.assert_called_once();opener.assert_not_called()
            saved.write_text("fixture",encoding="utf-8")
            if not offer_movie_recovery(failure,opener,smoke=True):raise RuntimeError("Recovery did not open saved project")
            opener.assert_called_once()
            opener.reset_mock()
            if offer_movie_recovery(MovieInterrupted(RuntimeError("save failed"),progress_folder,None,None,"save-project"),opener,smoke=True):
                raise RuntimeError("Missing recovery project reported successful open")
            opener.assert_not_called()
            from planning_workspace import make_resume
            checkpoint=make_resume(capture_workspace(),progress_folder,skills)
            before_checkpoint=capture_workspace()
            catalog_folder=Path(temp)/"catalog"
            slot=AutoResume(catalog_folder);slot.write(before_checkpoint,progress_folder,skills)
            listing=list_autosave_records(catalog_folder,skills)
            chosen=choose_autosave_record(window,palette,listing,smoke=True)
            if chosen!=("record",listing.records[0]):raise RuntimeError("Autosave catalog selected wrong record")
            def stale_checkpoint():raise ValueError("Changed fixture")
            with patch.object(messagebox,"askyesnocancel",return_value=True),patch.object(messagebox,"showwarning") as warn,patch("planner_gui.confirmed_resume_folder",side_effect=AssertionError("Stale hint accessed")):
                if apply_checkpoint(checkpoint,window,snapshot_guard=stale_checkpoint):raise RuntimeError("Stale checkpoint was accepted")
                warn.assert_called_once()
            if capture_workspace()!=before_checkpoint or progress_folder!=Path(temp).resolve():
                raise RuntimeError("Stale checkpoint changed planner")
            with patch.object(messagebox,"askyesnocancel",return_value=None):
                if apply_checkpoint(checkpoint,window) or capture_workspace()!=before_checkpoint or progress_folder!=Path(temp).resolve():
                    raise RuntimeError("Cancel checkpoint modified workspace")
            with patch.object(messagebox,"askyesnocancel",return_value=False),patch("planner_gui.confirmed_resume_folder",side_effect=AssertionError("Unapproved hint accessed")):
                if not apply_checkpoint(checkpoint,window) or progress_folder is not None:
                    raise RuntimeError("Checkpoint opened an unapproved folder")
            with patch.object(messagebox,"askyesnocancel",return_value=True):
                if not apply_checkpoint(checkpoint,window) or progress_folder!=Path(temp).resolve():
                    raise RuntimeError("Confirmed checkpoint folder was not restored")
            if capture_workspace()!=before_checkpoint:raise RuntimeError("Checkpoint changed saved project data")
            import hashlib
            draft_fixture=Path(temp).resolve()/"linked.cstudio.json"
            draft_fixture.write_bytes(b"fixture")
            linked_hint=make_draft_hint(before_checkpoint,progress_folder,draft_fixture,hashlib.sha256(b"fixture").hexdigest(),skills)
            linked=make_resume(before_checkpoint,progress_folder,skills,draft_hint=linked_hint)
            with patch.object(messagebox,"askyesnocancel",return_value=False):
                if not apply_checkpoint(linked,window) or current_draft_hint() is not None:
                    raise RuntimeError("Declined folder retained linked draft")
            with patch.object(messagebox,"askyesnocancel",return_value=True):
                if not apply_checkpoint(linked,window) or current_draft_hint()!=linked_hint:
                    raise RuntimeError("Exact checkpoint did not restore linked draft")
            opener=Mock(return_value=True)
            with patch.object(messagebox,"askyesno",return_value=False):
                if offer_post_draft(opener):raise RuntimeError("Declined linked draft reported success")
                opener.assert_not_called()
            with patch.object(messagebox,"askyesno",return_value=True):
                if not offer_post_draft(opener):raise RuntimeError("Linked draft not offered")
                opener.assert_called_once()
                if opener.call_args.args[2].verify()!=draft_fixture:raise RuntimeError("Wrong linked draft")
            opener.reset_mock()
            with patch.object(messagebox,"showwarning") as warn,patch.object(messagebox,"askyesno",side_effect=AssertionError("Stale hint confirmed")):
                if offer_post_draft(opener,expected_hint={**linked_hint,"sha256":"0"*64}):
                    raise RuntimeError("Stale progress hint opened a draft")
                opener.assert_not_called();warn.assert_called_once()
            ready_folder=Path(temp).resolve()/"draft-progress-fixture";ready_folder.mkdir()
            (ready_folder/"shot-001.mp4").write_bytes(b"fixture")
            ready_state={**before_checkpoint,"schemaVersion":1,"plan":None,"count":1,"source":SOURCES[0]}
            ready_state.pop("sceneProgress",None)
            ready_hint=make_draft_hint(ready_state,ready_folder,draft_fixture,hashlib.sha256(b"fixture").hexdigest(),skills)
            callback=Mock()
            open_production_progress(window,palette,ready_state,folder=ready_folder,on_action=callback,smoke=True,smoke_dispatch=True,draft_hint=ready_hint)
            callback.assert_called_once_with("draft-resume",ready_folder,ready_hint)
            callback.reset_mock()
            open_production_progress(window,palette,ready_state,folder=ready_folder,on_action=callback,smoke=True,smoke_dispatch=True,draft_hint=ready_hint,export_linked_draft=True)
            callback.assert_called_once_with("draft-export",ready_folder,ready_hint)
            callback.reset_mock()
            open_production_progress(window,palette,ready_state,folder=ready_folder,on_action=callback,smoke=True,smoke_dispatch=True,draft_hint=ready_hint,finish_movie=True)
            callback.assert_called_once_with("draft-export",ready_folder,ready_hint)
            callback.reset_mock()
            open_production_progress(window,palette,ready_state,folder=ready_folder,on_action=callback,smoke=True,smoke_dispatch=True,finish_movie=True)
            callback.assert_called_once_with("movie",ready_folder)
            callback.reset_mock()
            other_ready=Path(temp).resolve()/"other-ready-fixture";other_ready.mkdir()
            (other_ready/"shot-001.mp4").write_bytes(b"fixture")
            open_production_progress(window,palette,ready_state,folder=other_ready,on_action=callback,smoke=True,smoke_dispatch=True,draft_hint=ready_hint,finish_movie=True)
            callback.assert_not_called()
            if on_checked_export is not None:
                ready_checkpoint=make_resume(ready_state,ready_folder,skills,draft_hint=ready_hint)
                with patch.object(messagebox,"askyesnocancel",return_value=True):
                    if not apply_checkpoint(ready_checkpoint,window) or current_draft_hint()!=ready_hint:
                        raise RuntimeError("Export checkpoint not restored")
                handler=Mock()
                with patch.object(messagebox,"askyesno",return_value=True):
                    action=apply_planning_command("Xuất nháp hậu kỳ đã lưu",window)
                    if not action or action[:2]!=("draft-export","draft-export-progress") or not dispatch_planning_command(action,handler):
                        raise RuntimeError("Linked export command bypassed progress or failed dispatch")
                handler.assert_called_once_with("draft-export-progress",None)
                with patch.object(messagebox,"askyesno",return_value=False):
                    perform_production_step("draft-export",ready_folder,ready_hint)
                with patch.object(messagebox,"askyesno",return_value=True):
                    perform_production_step("draft-export",ready_folder,ready_hint)
                if capture_workspace()!=ready_state or current_draft_hint()!=ready_hint:
                    raise RuntimeError("Cancelled fixture handoff changed restored workspace")
                with patch.object(messagebox,"askyesnocancel",return_value=True):
                    if not apply_checkpoint(linked,window) or current_draft_hint()!=linked_hint:
                        raise RuntimeError("Original linked checkpoint not restored")

            idea.insert("end"," Changed")
            if current_draft_hint() is not None:raise RuntimeError("Changed plan retained draft link")
            with patch.object(messagebox,"askyesnocancel",return_value=True):
                if not apply_checkpoint(checkpoint,window) or current_draft_hint() is not None:
                    raise RuntimeError("Legacy checkpoint retained draft link")
            draft_command="Tiếp tục phim"
            # Exercise the actual catalog/confirmation path, not just routing.
            with patch("planner_gui.autosave_folder",return_value=catalog_folder),patch("planner_gui.choose_autosave_record",return_value=None):
                next_dialog=Mock()
                if dispatch_planner_startup(draft_command,True,open_autosave,next_dialog):
                    raise RuntimeError("Cancelled catalog reported success")
                next_dialog.assert_not_called()
            with patch("planner_gui.autosave_folder",return_value=catalog_folder),patch("planner_gui.choose_autosave_record",return_value=chosen),patch.object(messagebox,"askyesnocancel",return_value=None):
                if dispatch_planner_startup(draft_command,True,open_autosave,next_dialog):
                    raise RuntimeError("Cancelled checkpoint reported success")
                next_dialog.assert_not_called()
            with patch("planner_gui.autosave_folder",return_value=catalog_folder),patch("planner_gui.choose_autosave_record",return_value=chosen),patch("planner_gui.load_autosave_record",side_effect=[checkpoint,ValueError("Changed fixture")]),patch.object(messagebox,"askyesnocancel",return_value=True),patch.object(messagebox,"showwarning") as warn:
                if dispatch_planner_startup(draft_command,True,open_autosave,next_dialog):
                    raise RuntimeError("Changed checkpoint reported success")
                warn.assert_called_once();next_dialog.assert_not_called()
            # Deliberately change the active draft so ordering is observable.
            idea.insert("end"," Changed before recovery")
            def compose_recovered(*,initial_command):
                if capture_workspace()!=before_checkpoint or progress_folder!=Path(temp).resolve():
                    raise RuntimeError("Command opened before checkpoint restored")
                planning_command_dialog(smoke=True,initial_command=initial_command)
            with patch("planner_gui.autosave_folder",return_value=catalog_folder),patch("planner_gui.choose_autosave_record",return_value=chosen),patch.object(messagebox,"askyesnocancel",return_value=True):
                if not dispatch_planner_startup(draft_command,True,open_autosave,compose_recovered):
                    raise RuntimeError("Confirmed recovery did not open the command draft")
            if capture_workspace()!=before_checkpoint:raise RuntimeError("Dismissed draft changed recovered project")
            scene_closed=Mock()
            progress_dialog(smoke=True,on_return=scene_closed)
            scene_closed.assert_called_once_with()
            if capture_workspace()["sceneProgress"]["redo"]!=[1]:raise RuntimeError("Progress flag did not persist")
            if capture_workspace()["plan"]["shots"][0]["prompt"]!="Revised outdoor scene" or "Revised outdoor scene" not in result.get("1.0","end"):
                raise RuntimeError("Edited prompt did not reach planner and workspace")
            with patch.object(messagebox,"askyesno",return_value=False) as confirm, patch.object(filedialog,"askdirectory",side_effect=AssertionError("Redo rejection must not open source selection")):
                start_movie()
                if confirm.call_count!=1:raise RuntimeError("Redo warning not shown")
            from character_memory import parse_editor
            example_memory=parse_editor("Đinh | Tóc đen | Áo đen | ","Chiếc xe đỏ")
            open_memory_editor(window,example_memory,apply_memory,palette,on_attach=attach_memory,smoke=True)
            after=capture_workspace()
            if "Chiếc xe đỏ" not in after["plan"]["shots"][0]["prompt"] or after["sceneProgress"]["redo"]!=[1] or progress_folder!=Path(temp).resolve():
                raise RuntimeError("Continuity attachment did not preserve progress, folder or prompt")
            apply_style(suggest_style(used_skill["id"]))
            remember_style_evidence([],used_skill["id"])
            set_busy(False)
            if review_menu.entrycget("Cập nhật phong cách vào cảnh…","state")!="normal":
                raise RuntimeError("Style attachment not available")
            with patch.object(messagebox,"askyesno",return_value=False):
                review_menu.invoke("Cập nhật phong cách vào cảnh…")
            if capture_workspace()["plan"]!=after["plan"]:raise RuntimeError("Rejected style attachment changed plan")
            with patch.object(messagebox,"askyesno",return_value=True):
                review_menu.invoke("Cập nhật phong cách vào cảnh…")
            attached=capture_workspace()
            if ("Approved visual direction" not in attached["plan"]["shots"][0]["prompt"] or
                    "Chiếc xe đỏ" not in attached["plan"]["shots"][0]["prompt"] or
                    attached["sceneProgress"]["redo"]!=[1] or progress_folder!=Path(temp).resolve()):
                raise RuntimeError("Style attachment failed")
            apply_style(None)
            with patch.object(messagebox,"askyesno",return_value=True):
                review_menu.invoke("Cập nhật phong cách vào cảnh…")
            if capture_workspace()["plan"]!=after["plan"]:raise RuntimeError("Style removal changed other prompt content")
            with patch.object(filedialog,"askdirectory",return_value=temp),patch.object(filedialog,"askopenfilename",return_value="mock.json"), \
                    patch("comfy_bridge.load_workflow",return_value=({},None,None)),patch.object(messagebox,"askyesno",return_value=False) as confirm, \
                    patch("comfy_bridge.generate_batch",side_effect=AssertionError("Rejected selection must not generate")):
                review_menu.invoke("ComfyUI: tạo cảnh thiếu/làm lại…")
                if confirm.call_count!=1 or "Cảnh sẽ tạo: 1." not in confirm.call_args.args[1]:
                    raise RuntimeError("Pending generation confirmation missing original scene number")
            if capture_workspace()["sceneProgress"]["redo"]!=[1] or progress_folder!=Path(temp).resolve():
                raise RuntimeError("Rejected pending generation changed progress")
            # Verify the explicit recovery route reaches scene progress, without AI or import.
            from scene_progress import begin_scene_batch,record_scene_download
            suggested=progress_folder/"CreativeStudio-abcdef1234";suggested.mkdir()
            begin_scene_batch(suggested,plan,[1])
            (suggested/"shot-001.mp4").write_bytes(b"new downloaded scene")
            record_scene_download(suggested,plan,1)
            from quality_check import production_progress
            if production_progress(capture_workspace(),folder=progress_folder)["next_action"]!="batch-recover":
                raise RuntimeError("Production overview did not prioritize downloaded clip")
            with patch(__name__+".open_scene_progress") as opener:
                perform_production_step("batch-recover",progress_folder,suggested)
                opener.assert_called_once()
                if opener.call_args.kwargs["folder"]!=progress_folder or opener.call_args.kwargs["batch_hint"]!=suggested:
                    raise RuntimeError("Recovery route lost the verified batch or target")
            # Test the exact completion and interruption handoff, including a declined dialog.
            with patch.object(messagebox,"askyesno",return_value=False),patch(__name__+".open_scene_progress") as opener:
                if offer_pending_batch(suggested,[1],detail="Fixture batch complete"):
                    raise RuntimeError("Declined batch handoff reported success")
                opener.assert_not_called()
            with patch.object(messagebox,"askyesno",return_value=True),patch(__name__+".open_scene_progress") as opener:
                if not offer_pending_batch(suggested,[1],detail="Fixture batch complete"):
                    raise RuntimeError("Completed batch handoff did not open")
                opener.assert_called_once()
                if opener.call_args.kwargs["folder"]!=progress_folder or opener.call_args.kwargs["batch_hint"]!=suggested or opener.call_args.kwargs["job_hint"] is not None:
                    raise RuntimeError("Completed batch changed the main folder or lost its source hint")
            pending_id="f"*32;pending_folder=progress_folder/("CreativeStudio-"+pending_id[:10]);pending_folder.mkdir()
            begin_scene_batch(pending_folder,plan,[1],batch_id=pending_id,save_node="3")
            with patch.object(messagebox,"askyesno",return_value=True),patch(__name__+".open_scene_progress") as opener:
                if not offer_pending_batch(pending_folder,[],selected=[1],interrupted=True,detail="Fixture before download"):
                    raise RuntimeError("Interrupted batch without downloaded clips did not open")
                opener.assert_called_once()
                if opener.call_args.kwargs["folder"]!=progress_folder or opener.call_args.kwargs["job_hint"]!=pending_folder or opener.call_args.kwargs["batch_hint"] is not None:
                    raise RuntimeError("Interrupted batch redirected target or lost job hint")
            with patch(__name__+".open_scene_progress") as opener:
                perform_production_step("approval-review",progress_folder)
                opener.assert_called_once()
                if opener.call_args.kwargs["folder"]!=progress_folder or opener.call_args.kwargs["initial_filter"]!="review":
                    raise RuntimeError("Review route lost folder or unresolved-scene filter")
            # Acknowledged jobs use their own hint, not the import hint or target folder.
            with patch(__name__+".open_scene_progress") as opener:
                perform_production_step("job-recover",progress_folder,suggested)
                opener.assert_called_once()
                if opener.call_args.kwargs["folder"]!=progress_folder or opener.call_args.kwargs["job_hint"]!=suggested or opener.call_args.kwargs["batch_hint"] is not None:
                    raise RuntimeError("Job recovery route lost the selected batch or target")
            # Exercise the overview's actual Next callback with an acknowledged batch.
            from scene_progress import record_scene_intent,record_scene_ack
            jobroot=progress_folder/"job-probe";jobroot.mkdir()
            bid="e"*32;jobfolder=jobroot/("CreativeStudio-"+bid[:10]);jobfolder.mkdir()
            begin_scene_batch(jobfolder,plan,[1],batch_id=bid,save_node="3")
            record_scene_intent(jobfolder,plan,1);record_scene_ack(jobfolder,plan,1,"job-1")
            callback=Mock()
            open_production_progress(window,palette,capture_workspace(),folder=jobroot,on_action=callback,smoke=True,smoke_dispatch=True)
            callback.assert_called_once_with("job-recover",jobroot,jobfolder)
            # Guarded generation must recheck after confirmation, even when called directly.
            with patch.object(filedialog,"askopenfilename",return_value="mock.json"),patch("comfy_bridge.load_workflow",return_value=({},None,None)),patch.object(messagebox,"askyesno",return_value=True),patch("comfy_bridge.generate_batch") as generation,patch("planner_gui.threading.Thread") as thread:
                perform_production_step("comfy-pending",progress_folder)
                thread.assert_called_once();thread.call_args.kwargs["target"]()
                first=events.get_nowait();second=events.get_nowait()
                if first[0]!="progress" or second[0]!="error" or "phục hồi" not in second[1]:
                    raise RuntimeError("Guarded generation did not block a verified batch")
                generation.assert_not_called()
            stop_comfy.configure(state="disabled");set_busy(False)
            review_state=sync_progress(scene_progress,plan)
            reviewed=review_existing_assembly(plan,review_state,progress_folder)
            if reviewed["redo"]!=(1,) or reviewed["approved"]:
                raise RuntimeError("Assembly review did not use current scene states")
            # Reuse the already selected ComfyUI folder without changing the saved source
            # or opening a new generation workflow. Re-run the exact review worker.
            before_route=capture_workspace()
            source_mode.set(SOURCES[1])
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Known folder must not re-open chooser")), \
                    patch.object(filedialog,"askopenfilename",side_effect=AssertionError("Reuse must not select AI workflow")), \
                    patch("comfy_bridge.generate_batch",side_effect=AssertionError("Reuse must not generate clips")), \
                    patch.object(messagebox,"askyesnocancel",return_value=None),patch("planner_gui.threading.Thread") as thread:
                start_movie()
                thread.assert_not_called()
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Known folder must not re-open chooser")), \
                    patch.object(filedialog,"askopenfilename",side_effect=AssertionError("Reuse must not select AI workflow")), \
                    patch("comfy_bridge.generate_batch",side_effect=AssertionError("Reuse must not generate clips")), \
                    patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"askyesnocancel",return_value=True), \
                    patch("planner_gui.threading.Thread") as thread:
                start_movie()
                thread.assert_called_once()
                thread.call_args.kwargs["target"]()
                kind,data=events.get_nowait()
                if kind!="review-existing" or data[2]["folder"]!=progress_folder or data[2]["redo"]!=(1,):
                    raise RuntimeError("Reuse did not verify selected local clips")
                if source_mode.get()!=SOURCES[1]:raise RuntimeError("Reuse changed future video source")
            stop_comfy.configure(state="disabled");set_busy(False)
            # Direct pending action keeps its selected folder; decline before submitting.
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Known folder must not re-open chooser")), \
                    patch.object(filedialog,"askopenfilename",return_value="mock.json"),patch("comfy_bridge.load_workflow",return_value=({},None,None)), \
                    patch.object(messagebox,"askyesno",return_value=False) as confirm,patch("comfy_bridge.generate_batch",side_effect=AssertionError("Declined generation")):
                start_comfy(pending=True,folder_hint=progress_folder)
                if confirm.call_count!=1 or "Cảnh sẽ tạo: 1." not in confirm.call_args.args[1] or str(progress_folder) not in confirm.call_args.args[1]:
                    raise RuntimeError("Pending route did not confirm the intended folder and scene")
            selected_folder=Path(temp).resolve()/"guided-folder";selected_folder.mkdir()
            prior_folder=progress_folder
            with patch("planner_gui.open_production_progress") as overview,patch.object(filedialog,"askopenfilename",return_value=""),patch.object(messagebox,"askyesno",return_value=True),patch("planner_gui.threading.Thread") as thread:
                production_overview(finish_movie=True)
                overview.call_args.kwargs["on_action"]("comfy-pending",selected_folder)
                window.update_idletasks()
                if overview.call_count!=2 or overview.call_args.kwargs["folder"]!=selected_folder or progress_folder!=prior_folder:
                    raise RuntimeError("Canceled guided workflow lost the selected scan folder or altered saved folder")
                thread.assert_not_called()
            source_mode.set(before_route["source"])
            if capture_workspace()!=before_route:raise RuntimeError("Routing changed planning settings")
            movie_closed=Mock()
            setup_movie(None,lambda *_,**__:None,plan,existing_folder=progress_folder,
                        review_guard=(review_state,reviewed),check_layout=True,on_return=movie_closed)
            movie_closed.assert_called_once_with()
            export_return=Mock()
            export_settings=setup_movie(None,lambda *_,**__:None,plan,existing_folder=progress_folder,
                                        review_guard=(review_state,reviewed),on_return=export_return)
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            export_button=next(w for w in descendants(export_settings) if isinstance(w,ttk.Button) and str(w.cget("text"))=="Chọn nơi lưu và tạo phim")
            with patch.object(filedialog,"asksaveasfilename",return_value="fixture.mp4"),patch.object(messagebox,"askyesno",return_value=True),patch("planner_gui.threading.Thread") as thread:
                export_button.invoke()
                thread.assert_called_once()
                export_return.assert_not_called()
            if not busy or pending_guided_return is not None or export_settings.winfo_exists():
                raise RuntimeError("Confirmed export retained a guided return or settings window")
            stop_comfy.configure(state="disabled");set_busy(False)
            # Simulate the asynchronous completion event, without a model/network.
            def check_return():
                if busy:raise RuntimeError("Rescan while worker is busy")
            plan_return=Mock(side_effect=check_return)
            pending_skill=used_skill
            with patch("planner_gui.threading.Thread") as thread:
                if launch("plan",lambda:plan,on_return=plan_return) is not True:raise RuntimeError("Guided worker was not launched")
                plan_return.assert_not_called()
                thread.call_args.kwargs["target"]()
                poll()
                plan_return.assert_called_once_with()
                window.after_cancel(poll_id);poll_id=None
            if busy or pending_guided_return is not None:raise RuntimeError("Guided worker left a pending return")




        from scene_progress_gui import open_boundary_review
        import struct,zlib
        def chunk(tag,data):
            return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
        png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"\x00\xff\x00\x00"))+chunk(b"IEND",b"")
        from scene_progress import new_progress,set_redo,edit_scene
        mock_shot={"description":"Cảnh thử","prompt":"Test scene","motionPrompt":"Steady","characters":[],"environment":"Room"}
        mock_plan=validate_plan({"shots":[mock_shot]*3},3,"9:16",used_skill["id"])
        mock_progress=new_progress(mock_plan);copied=[]
        def mock_boundary_task(*args,**kwargs):
            return [{"png":png,"position":1.5,"error":None},{"png":png,"position":0.0,"error":None}]
        def mock_flag(number,remove):
            nonlocal mock_progress
            mock_progress=set_redo(mock_plan,mock_progress,[number],remove=remove)
            return "Updated"
        def mock_edit(number,owner,changed):
            nonlocal mock_plan,mock_progress
            mock_plan,mock_progress=edit_scene(mock_plan,mock_progress,number,{**mock_shot,"description":"Edited scene"})
            changed("Edited")
        def mock_copy(number):
            copied.append(prompt_pack(mock_plan,used_skill,scene_numbers=[number]));return "Copied"
        open_boundary_review(window,palette,mock_plan,Path(temp),1,mock_boundary_task,
                             get_plan=lambda:mock_plan,is_redo=lambda n:n in mock_progress["redo"],
                             on_flag=mock_flag,on_edit=mock_edit,on_copy=mock_copy,smoke=True)
        if mock_progress["redo"]!=[2] or len(copied)!=1 or "shot-002.mp4" not in copied[0] or "shot-003.mp4" in copied[0]:
            raise RuntimeError("Boundary actions did not preserve the exact scene identity")
        from production_memory import make_movie_receipt,snapshot
        from production_memory_gui import open_movie_receipt
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp:
            path=Path(temp)/"demo.mp4";path.write_bytes(b"fixture")
            receipt=make_movie_receipt(path,snapshot("9:16",0,True,None,{},None,25,100,25))
            played=[]
            open_movie_receipt(window,palette,receipt,played.append,folder=Path(temp)/"memory",smoke=True)
            if played!=[path.resolve()]:raise RuntimeError("Movie experience did not open the completed film")
        restore_workspace(draft)
        if not workspace_button.winfo_ismapped() or not finish_button.winfo_ismapped():
            raise RuntimeError("Planning workspace control is not visible")
        if not auto_enabled.get() or workspace_menu.entrycget("Khôi phục bản tự lưu…","state")=="disabled":
            raise RuntimeError("Automatic checkpoint controls unavailable")
        window.destroy();return
    poll_id=window.after(100,poll)
    auto_baseline=(capture_workspace(),progress_folder,current_draft_hint())
    auto_id=window.after(5000,auto_tick)
    # Recovery is consent-gated. The next command is only a draft in the
    # established confirmation dialog, never a production action by itself.
    dispatch_planner_startup(initial_command,initial_recovery,open_autosave,planning_command_dialog)
