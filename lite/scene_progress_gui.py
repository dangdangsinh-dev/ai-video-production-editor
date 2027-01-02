"""Compact checklist; optional read-only technical audit, no source modification."""
from pathlib import Path
from character_memory import CONTINUITY_BEGIN
from production_planner import scan_scene_clips,scene_file_status,prompt_pack
from scene_progress import validate_progress,pending_numbers,visible_scene_numbers,edit_scene,scene_review_digest,verify_approvals,approval_map,progress_value,set_redo,prepare_clip_import,import_scene_clip,list_scene_backups,validate_scene_backup,prepare_backup_restore,prepare_numbered_import,import_numbered_batch,inspect_scene_batch,scene_batch_summary,SCENE_BATCH_FOLDER

LABELS={"present":"Có tệp","missing":"Thiếu clip","invalid":"Tệp lỗi","duplicate":"Trùng tệp","unchecked":"Chưa quét"}
FILTERS={"Tất cả cảnh":"all","Thiếu / làm lại":"pending","Tệp lỗi / trùng":"conflicts","Đã đánh dấu làm lại":"redo","Có tệp":"present","Cần xem/duyệt":"review"}


def open_scene_progress(parent,palette,plan,skill,progress,on_change,*,folder=None,on_edit=None,on_play=None,smoke=False,batch_hint=None,job_hint=None,initial_filter="all",on_close=None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    initial_label=next((label for label,key in FILTERS.items() if key==initial_filter),None)
    if initial_label is None:raise ValueError("Bộ lọc cảnh không hợp lệ.")
    window=tk.Toplevel(parent);window.title("Tiến độ từng cảnh")
    window.geometry("760x510");window.minsize(570,380);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    state=validate_progress(progress,plan);redo=set(state["redo"]);inventory=None
    viewed={};saved=approval_map(state);approved=set();checked=set()  # verified against bytes in this scan only
    def digest_task(title,task,*,owner=None,detail="Đang đọc mã SHA-256 của video. Không thay đổi tệp nguồn.",wait_cancel=False):
        owner=owner or window
        # A cancellable worker keeps long clip hashes off the Tk thread.
        import threading,queue
        dialog=tk.Toplevel(owner);dialog.title(title);dialog.transient(owner)
        dialog.geometry("440x140");dialog.minsize(360,120);dialog.grab_set()
        frame=ttk.Frame(dialog,padding=12);frame.pack(fill="both",expand=True)
        detail_label=ttk.Label(frame,text=detail,wraplength=390);detail_label.pack(anchor="w")
        bar=ttk.Progressbar(frame,mode="indeterminate");bar.pack(fill="x",pady=8);bar.start(12)
        cancel=threading.Event();events=queue.Queue();outcome=[];timer=None
        def close():
            cancel.set()
            if timer is not None:dialog.after_cancel(timer)
            bar.stop();dialog.grab_release();dialog.destroy();owner.grab_set()
        def worker():
            try:events.put((True,task(cancel)))
            except Exception as error:events.put((False,error))
        def poll():
            nonlocal timer
            timer=None
            try:outcome.append(events.get_nowait())
            except queue.Empty:timer=dialog.after(50,poll);return
            close()
        def request_cancel():
            if not wait_cancel:close();return
            cancel.set()
            stop_button.configure(state="disabled")
            detail_label.configure(text="Đang dừng an toàn; chờ sao chép hoặc khôi phục hoàn tất…")
        stop_button=ttk.Button(frame,text="Dừng",command=request_cancel);stop_button.pack(anchor="e")
        dialog.protocol("WM_DELETE_WINDOW",request_cancel)
        threading.Thread(target=worker,daemon=True).start();timer=dialog.after(50,poll)
        owner.wait_window(dialog)
        if not outcome:raise RuntimeError("Đã dừng xác minh clip.")
        success,value=outcome[0]
        if not success:raise value
        return value
    summary=tk.StringVar();source_label=tk.StringVar();message=tk.StringVar()
    filter_name=tk.StringVar(value=initial_label);selection_label=tk.StringVar()
    summary_widget=ttk.Label(body,textvariable=summary,style="Section.TLabel",wraplength=620)
    summary_widget.pack(anchor="w",pady=(0,4))
    toolbar=ttk.Frame(body);toolbar.pack(fill="x")
    source_row=ttk.Frame(body);source_row.pack(fill="x",pady=4)
    source_widget=ttk.Label(source_row,textvariable=source_label,wraplength=450,style="Muted.TLabel")
    source_widget.pack(side="left",fill="x",expand=True)
    filter_row=ttk.Frame(body);filter_row.pack(fill="x",pady=(0,4))
    ttk.Label(filter_row,text="Hiện:").pack(side="left")
    filter_box=ttk.Combobox(filter_row,textvariable=filter_name,values=tuple(FILTERS),state="readonly",width=21)
    filter_box.pack(side="left",padx=(4,6))
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    flags=ttk.Frame(footer);flags.pack(fill="x",pady=(6,4))
    exports=ttk.Frame(footer);exports.pack(fill="x",pady=4)
    message_widget=ttk.Label(footer,textvariable=message,wraplength=620,style="Muted.TLabel")
    message_widget.pack(anchor="w",pady=4)
    def fit_labels(event):
        for widget in (summary_widget,message_widget):
            widget.configure(wraplength=max(200,event.width-24))
        hint_width=clear_hint_button.winfo_reqwidth()+8 if batch_hint is not None or job_hint is not None else 0
        source_widget.configure(wraplength=max(160,event.width-recover_button.winfo_reqwidth()-hint_width-40))
    body.bind("<Configure>",fit_labels)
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
        return sorted(int(i) for i in tree.selection() if i in tree.get_children())
    def publish():
        on_change(progress_value(plan,redo,saved),folder)
    def redraw():
        statuses=[]
        visible=visible_scene_numbers(plan,inventory,redo,FILTERS[filter_name.get()],approved=approved)
        # A filtered-out scene must never be affected by a selection action.
        keep=set(tree.selection()) & {str(i) for i in visible}
        if tree.selection():tree.selection_remove(*tree.selection())
        for shot in plan["shots"]:
            i=shot["shot"];row=inventory["rows"][i] if inventory else None
            status=scene_file_status(row) if row is not None else "unchecked";statuses.append(status)
            label=("Làm lại · " if i in redo else "Đã duyệt · " if i in approved and status=="present"
                   else "Chưa khớp · " if i in saved and i in checked and status=="present" else "Chờ xác minh · " if i in saved else "")+LABELS[status]
            files=", ".join(p.name for p in row["files"]+row["invalid"]) if row else ""
            tree.item(str(i),values=(label,files," ".join(shot["description"].split())))
            if i in visible:tree.move(str(i),"","end")
            else:tree.detach(str(i))
        if keep:tree.selection_set(*sorted(keep,key=int))
        source_label.set("Thư mục: "+str(folder) if folder else "Chưa chọn thư mục clip.")
        if inventory is None:summary.set(f"{len(statuses)} cảnh · {plan['ratio']} · {len(redo)} làm lại · chưa kiểm tra tệp")
        else:summary.set(f"{plan['ratio']} · {statuses.count('present')}/{len(statuses)} có tệp · {statuses.count('missing')} thiếu · "
                         f"{statuses.count('invalid')+statuses.count('duplicate')} lỗi/trùng · {len(redo)} làm lại · {len(approved)} duyệt")
        pending_button.configure(state="normal" if pending_numbers(inventory,redo) else "disabled")
        rescan_button.configure(state="normal" if folder else "disabled")
        audit_button.configure(state="normal" if folder else "disabled")
        batch_import_button.configure(state="normal" if folder and inventory is not None else "disabled")
        boundary_button.configure(state="normal" if folder and len(plan["shots"])>1 else "disabled")
        update_selection()
    def update_selection(*_):
        ids=selected();shown=len(tree.get_children())
        selection_label.set(f"{shown}/{len(plan['shots'])} hiện · {len(ids)} chọn")
        select_all_button.configure(state="normal" if shown else "disabled")
        copy_button.configure(state="normal" if ids else "disabled")
        edit_button.configure(state="normal" if len(ids)==1 and on_edit else "disabled")
        flag_button.configure(state="normal" if ids else "disabled")
        unflag_button.configure(state="normal" if any(i in redo for i in ids) else "disabled")
        selected_button.configure(state="normal" if ids else "disabled")
        can_play=bool(on_play and len(ids)==1 and inventory and scene_file_status(inventory["rows"][ids[0]])=="present")
        play_button.configure(state="normal" if can_play else "disabled")
        approve_button.configure(state="normal" if can_play and ids[0] in viewed and ids[0] not in approved else "disabled")
        can_import=bool(folder and inventory and len(ids)==1 and scene_file_status(inventory["rows"][ids[0]]) in ("present","missing"))
        replace_button.configure(state="normal" if can_import else "disabled")
        history_button.configure(state="normal" if folder and len(ids)==1 else "disabled")
    def scan():
        nonlocal inventory
        viewed.clear();approved.clear();checked.clear()
        try:inventory=scan_scene_clips(folder,len(plan["shots"]))
        except (ValueError,OSError) as error:
            inventory=None;redraw();message.set("Không quét được: "+str(error));return False
        redraw()
        if saved:
            try:
                approved.update(digest_task("Xác minh clip đã duyệt",lambda cancel:verify_approvals(
                folder,len(plan["shots"]),dict(saved),cancel)))
                checked.update(saved)
            except (OSError,ValueError,RuntimeError) as error:
                message.set(str(error)+" Các dấu duyệt chưa xác minh.");redraw();return True
            redraw()
        extra=inventory["extra"]
        journal_note=""
        import os
        if os.path.lexists(Path(folder)/SCENE_BATCH_FOLDER):
            try:journal_note=scene_batch_summary(digest_task("Xác minh nhật ký batch",lambda cancel:inspect_scene_batch(folder,plan,cancel)))
            except (OSError,ValueError,RuntimeError) as error:journal_note="Không xác minh được nhật ký batch: "+str(error)
        message.set(("Batch cần kiểm tra tác vụ: "+Path(job_hint).name+". Bấm Khôi phục batch để xác nhận. " if job_hint is not None else "")+
                    ("Có batch đề xuất: "+Path(batch_hint).name+". Bấm Nhập batch để kiểm tra và xác nhận. " if batch_hint is not None else "")+
                    (journal_note+" " if journal_note else "")+("Có clip ngoài danh sách: "+", ".join(p.name for p in extra[:6])+("…" if len(extra)>6 else "")+". " if extra else "")+
                    (f"Xác minh {len(approved)}/{len(saved)} dấu duyệt đã lưu. " if saved else "")+
                    "Có tệp không đồng nghĩa đã duyệt nội dung. Xử lý tệp lỗi/trùng trước khi nhập cả bộ.")
        return True
    def audit_clips(*,test=False):
        if not folder:return
        from quality_check import audit_scene_inventory
        from quality_gui import open_quality
        # The child dialog runs a worker; no changes to plan, inventory or redo.
        snapshot=plan;source=folder
        open_quality(window,palette,lambda cancel:audit_scene_inventory(snapshot,source,cancelled=cancel),
                     title="Kỹ thuật từng clip",smoke=test)
    def compare_boundaries():
        if not folder or len(plan["shots"])<2:return
        ids=selected()
        left=min(ids[0],len(plan["shots"])-1) if ids else 1
        open_boundary_review(window,palette,plan,folder,left,digest_task,
            get_plan=lambda:plan,is_redo=lambda number:number in redo,
            on_flag=lambda number,remove:flag_numbers([number],remove),
            on_copy=lambda number:copy_numbers([number]),
            on_edit=(lambda number,owner,changed:revise_scene(number,owner=owner,changed=changed)) if on_edit else None)
    def sync_hint_controls():
        batch_import_button.configure(text="Nhập batch" if batch_hint is not None else "Nhập nhiều clip")
        recover_button.configure(text="Khôi phục batch" if job_hint is not None else "Khôi phục ComfyUI")
        if batch_hint is not None or job_hint is not None:
            if not clear_hint_button.winfo_manager():clear_hint_button.pack(side="right",padx=(4,0))
        else:clear_hint_button.pack_forget()
    def clear_hints():
        nonlocal batch_hint,job_hint
        batch_hint=job_hint=None;sync_hint_controls()
        message.set("Đã bỏ gợi ý batch. Có thể chọn nguồn khác; các tệp và nhật ký vẫn giữ nguyên.")
    def choose():
        nonlocal folder
        path=filedialog.askdirectory(parent=window,title="Chọn thư mục clip shot-001…",initialdir=str(folder) if folder else None)
        if path:
            folder=Path(path);clear_hints()
            scan();publish()
    def recover_jobs():
        nonlocal batch_hint,job_hint
        from comfy_bridge import recover_scene_jobs
        path=str(job_hint) if job_hint is not None else filedialog.askdirectory(parent=window,title="Chọn chính thư mục batch ComfyUI cần khôi phục",
                                     initialdir=str(folder) if folder else None)
        if not path:return
        if not messagebox.askyesno("Kiểm tra tác vụ ComfyUI",
            "Thư mục batch: "+path+"\nChỉ đọc lịch sử/hàng đợi tại 127.0.0.1:8188 và tải MP4 hoàn thành đúng mã cảnh vào batch. "
            "Không gửi prompt, không hủy tác vụ, không ghi đè hay tự nhập vào bộ clip chính. Xác nhận máy chủ cục bộ tin cậy?",parent=window):return
        try:
            source=Path(path).resolve(strict=True)
            if job_hint is not None and source!=Path(job_hint):raise ValueError("Thư mục batch đã thay đổi; quét lại tiến độ.")
            outcome=digest_task("Khôi phục tác vụ ComfyUI",lambda cancel:recover_scene_jobs(plan,source,True,cancel),
                detail="Đọc mã tác vụ đã lưu và tải clip hoàn thành; không gọi tạo video mới.",wait_cancel=True)
        except Exception as error:
            if folder:scan()
            messagebox.showwarning("Chưa khôi phục hết",str(error)+"\nCác clip đã ghi vẫn giữ nguyên. Quét lại batch trước khi làm tiếp.",parent=window);return
        labels={"verified":"Đã có và khớp nhật ký","downloaded":"Vừa tải và xác minh","running":"Đang chạy (tại lúc kiểm tra)",
                "queued":"Đang chờ (tại lúc kiểm tra)","failed":"Máy chủ báo lỗi, chưa đủ bằng chứng thử lại",
                "failed-confirmed":"Đã ghi lỗi kết thúc; kiểm tra lại trước khi thử", "unknown":"Chưa xác định trạng thái",
                "uncertain":"Đã ghi ý định gửi, chưa có mã xác nhận","not-submitted":"Chưa có mốc gửi",
                "legacy":"Batch cũ chưa lưu mã tác vụ","conflict":"Tệp hoặc kết quả xung đột"}
        lines=[label+": "+", ".join(str(n) for n,v in outcome.items() if v==key)+"." for key,label in labels.items() if key in outcome.values()]
        same=folder is not None and Path(folder).resolve()==source
        # Keep the exact batch for another explicit check while jobs are unresolved.
        unresolved={"running","queued","unknown","failed","conflict"}
        job_hint=source if any(v in unresolved for v in outcome.values()) else None
        if not same and any(v in ("downloaded","verified") for v in outcome.values()):
            if folder:
                batch_hint=source
                lines.append("Có thể bấm Nhập batch để xem đề xuất nhập riêng.")
            else:lines.append("Chọn thư mục clip để dùng batch này hoặc nhập vào bộ cảnh chính.")
        sync_hint_controls()
        if folder:scan()
        if job_hint is not None:lines.append("Giữ gợi ý Khôi phục batch để kiểm tra lại đúng batch khi cần. Không tự thăm dò máy chủ.")
        if "failed-confirmed" in outcome.values():lines.append("Mở Tiếp tục phim để xem đề xuất thử lại; sẽ kiểm tra mới máy chủ sau xác nhận.")
        lines.append("Không tự tạo lại hoặc duyệt cảnh. Trạng thái có thể thay đổi sau khi kiểm tra.")
        messagebox.showinfo("Kết quả kiểm tra tác vụ","\n".join(lines),parent=window)
    recover_button=ttk.Button(source_row,text="Khôi phục batch" if job_hint is not None else "Khôi phục ComfyUI",command=recover_jobs)
    recover_button.pack(side="right",padx=(8,0))
    clear_hint_button=ttk.Button(source_row,text="Bỏ gợi ý",command=clear_hints)
    def replace_selected():
        ids=selected()
        if len(ids)!=1 or not folder:return
        number=ids[0]
        source=filedialog.askopenfilename(parent=window,title=f"Chọn video mới cho cảnh {number:03}",
            filetypes=[("Video","*.mp4 *.mov *.webm *.mkv"),("Tất cả tệp","*.*")])
        if not source:return
        try:prepared=prepare_clip_import(folder,len(plan["shots"]),number,source)
        except (ValueError,OSError) as error:
            messagebox.showwarning("Nhập/thay clip",str(error),parent=window);return
        commit_import(prepared)
    def import_batch(source_hint=None):
        if not folder or inventory is None:return
        source=source_hint if source_hint is not None else filedialog.askdirectory(parent=window,title="Chọn thư mục chứa bản clip mới đánh số",
                                       initialdir=str(folder))
        if not source:return
        try:prepared=digest_task("Chuẩn bị nhập nhiều clip",lambda cancel:prepare_numbered_import(
            plan,progress_value(plan,redo,saved),folder,source,cancelled=cancel,require_batch=source_hint is not None),
            detail="Đối chiếu số cảnh và nhật ký SHA-256 của batch đã đề xuất." if source_hint is not None else "Đối chiếu số cảnh và nhật ký SHA-256 nếu có.")
        except (ValueError,OSError,RuntimeError) as error:
            messagebox.showwarning("Nhập nhiều clip",str(error),parent=window);return
        jobs=prepared["jobs"]
        def numbers(items):return ", ".join(map(str,items))
        skips=[]
        for key,label in (("notNeeded","Không cần thay"),("conflict","Tệp lỗi/trùng"),
                          ("noSource","Chưa có bản mới"),("unavailable","Không thể chuẩn bị")):
            if prepared["skipped"][key]:skips.append(label+": "+numbers(prepared["skipped"][key]))
        if prepared["extra"]:skips.append(f"Tệp nguồn ngoài danh sách: {prepared['extra']}")
        details="\n".join(["Thư mục nguồn: "+str(prepared["source"])]+([scene_batch_summary(prepared["batch"])] if prepared["batch"] is not None else [])+skips)
        if not jobs:
            messagebox.showinfo("Nhập nhiều clip","Không có cảnh đủ điều kiện nhập.\n"+details,parent=window);return
        missing=[x.number for x in jobs if x.old is None];replacing=[x.number for x in jobs if x.old is not None]
        summary=("Nhập cảnh thiếu: "+numbers(missing)+"\n" if missing else "")+(
            "Thay cảnh đã đánh dấu: "+numbers(replacing)+"\n" if replacing else "")
        if not messagebox.askyesno("Nhập nhiều clip",summary+"\n"+details+
            "\n\nChỉ nhập các cảnh trên; giữ nguồn và sao lưu clip cũ. Dừng khi gặp lỗi; cảnh đã nhập trước lỗi vẫn giữ. "
            "Các cảnh mới cần xem và duyệt lại. Tiếp tục?",parent=window):return
        try:
            outcome=digest_task("Nhập nhiều clip",lambda cancel:import_numbered_batch(jobs,cancelled=cancel),
                detail="Sao chép tuần tự, kiểm tra video và giữ bản dự phòng. Không thay cảnh ngoài danh sách.",wait_cancel=True)
        except Exception as error:
            scan();messagebox.showwarning("Nhập nhiều clip",str(error),parent=window);return
        imported=[row["number"] for row in outcome["completed"]]
        if imported:flag_numbers(imported)
        scan()
        status=f"Đã nhập {len(imported)}/{len(jobs)} cảnh."
        if imported:status+=" Cần xem/duyệt: "+numbers(imported)+". Lưu Hồ sơ phim mới."
        if outcome["remaining"]:status+=" Chưa nhập: "+numbers(outcome["remaining"])+"."
        message.set(status)
        if outcome["failure"] or outcome["cancelled"]:
            failure=outcome["failure"]
            reason=(f"\nCảnh {failure['number']}: {failure['message']}" if failure else "\nĐã dừng.")
            messagebox.showwarning("Nhập chưa hoàn tất",status+reason,parent=window)
        else:messagebox.showinfo("Nhập nhiều clip",status,parent=window)
    def commit_import(prepared,*,owner=None,dismiss_owner=None,restoring=False):
        owner=owner or window
        number=prepared.number
        old_text=(f"Clip hiện tại {prepared.old.name} sẽ chuyển vào thư mục dự phòng riêng. "
                  if prepared.old else "Cảnh này chưa có clip. ")
        title="Khôi phục bản clip cũ" if restoring else "Nhập/thay clip"
        if not messagebox.askyesno(title,f"Cảnh {number:03}: {prepared.source.name} → {prepared.target.name}.\n\n"+
           old_text+"Tệp nguồn không bị xóa. Kiểm tra một khung đầu trước khi nhập. Cần xem và duyệt lại cảnh. Tiếp tục?",parent=owner):return
        try:
            target,backup=digest_task(title,lambda cancel:import_scene_clip(prepared,cancelled=cancel),
                owner=owner,detail="Sao chép và kiểm tra video trước khi nhập. Giữ nguyên tệp nguồn.",wait_cancel=True)
        except Exception as error:
            if dismiss_owner:dismiss_owner()
            scan()
            messagebox.showwarning("Không nhập được clip",str(error),parent=window);return
        if dismiss_owner:dismiss_owner()
        # The restored bytes are not proof that the current prompt was reviewed.
        flag_numbers([number])
        scan()
        message.set(("Đã khôi phục " if restoring else "Đã nhập ")+f"{target.name}. Xem clip và Duyệt clip nếu đạt."
                    +(f" Bản trước: {backup.parent.name}." if backup else "")+" Lưu Hồ sơ phim mới.")
    def history_selected(*,test=False):
        ids=selected()
        if len(ids)!=1 or not folder:return
        number=ids[0]
        open_clip_history(window,palette,folder,len(plan["shots"]),number,on_play=on_play,
                          on_restore=lambda prepared,owner,dismiss:commit_import(prepared,owner=owner,dismiss_owner=dismiss,restoring=True),smoke=test)
    def flag_numbers(ids,remove=False):
        nonlocal redo
        if not ids:return ""
        updated=set_redo(plan,progress_value(plan,redo,saved),ids,remove=remove)
        redo=set(updated["redo"])
        if not remove:
            approved.difference_update(ids);checked.difference_update(ids)
            for i in ids:viewed.pop(i,None);saved.pop(i,None)
        redraw();publish()
        text=("Đã bỏ cờ làm lại; không khôi phục dấu duyệt cũ." if remove else "Đã đánh dấu làm lại; bỏ dấu duyệt của cảnh được chọn.")
        message.set(text+" Lưu Hồ sơ phim mới để giữ thay đổi.")
        return message.get()
    def flag(remove=False):return flag_numbers(selected(),remove)
    def select_all():
        items=tree.get_children()
        if items:tree.selection_set(*items)
        update_selection()
    def copy_numbers(ids):
        if not ids:return
        try:
            content=prompt_pack(plan,skill,scene_numbers=ids)
            window.clipboard_clear();window.clipboard_append(content);window.update_idletasks()
        except (ValueError,tk.TclError) as error:
            message.set("Không sao chép được: "+str(error));return message.get()
        message.set((f"Đã sao chép prompt cảnh {ids[0]:03}." if len(ids)==1 else f"Đã sao chép prompt {len(ids)} cảnh.")+" Giữ số cảnh gốc."
                    +(" Có dữ liệu bộ nhớ; chỉ chia sẻ khi đồng ý." if CONTINUITY_BEGIN in content else " Dán vào công cụ tạo video."))
        return message.get()
    def copy_selected():return copy_numbers(selected())
    def play_selected():
        ids=selected()
        if len(ids)!=1 or on_play is None or not folder:return
        number=ids[0]
        try:
            path,signature=digest_task("Xác minh clip trước khi xem",lambda cancel:scene_review_digest(folder,len(plan["shots"]),number,cancel))
            on_play(path)
        except (ValueError,OSError,RuntimeError) as error:
            viewed.pop(number,None);approved.discard(number);redraw()
            message.set("Không mở được clip: "+str(error));return
        if number in saved:
            checked.add(number)
            if saved[number]!=signature:approved.discard(number)
        viewed[number]=(path,signature);redraw()
        message.set("Đã gửi clip tới trình phát mặc định. Xem xong, bấm Duyệt clip hoặc Đánh dấu làm lại.")
    def approve_selected():
        ids=selected()
        if len(ids)!=1 or ids[0] not in viewed or not folder:return
        number=ids[0]
        expected=viewed[number]
        if not messagebox.askyesno("Duyệt clip",f"Bạn đã xem và chấp nhận nội dung cảnh {number:03}? "
                                 "Bỏ đánh dấu làm lại nếu có.",parent=window):return
        try:
            current=digest_task("Xác minh clip sau khi xem",lambda cancel:scene_review_digest(folder,len(plan["shots"]),number,cancel))
            if current!=expected:raise ValueError("Clip đã thay đổi. Hãy xem lại.")
        except (ValueError,OSError,RuntimeError) as error:
            viewed.pop(number,None);approved.discard(number);redraw();message.set(str(error));return
        saved[number]=current[1];checked.add(number);approved.add(number);redo.discard(number);redraw();publish()
        message.set("Đã duyệt thủ công. Lưu hồ sơ phim mới để giữ dấu duyệt; quét lại sẽ xác minh mã clip.")
    def revise_selected(*,test=False):
        ids=selected()
        if len(ids)==1:revise_scene(ids[0],test=test)
    def revise_scene(number,*,owner=None,changed=None,test=False):
        nonlocal plan,state,redo
        if on_edit is None or not 1<=number<=len(plan["shots"]):return
        owner=owner or window
        shot=plan["shots"][number-1]
        editor=tk.Toplevel(owner);editor.title(f"Sửa cảnh {number:03}")
        editor.geometry("690x620");editor.minsize(520,510);editor.transient(owner)
        editor.grab_set()
        form=ttk.Frame(editor,padding=10);form.pack(fill="both",expand=True)
        footer=ttk.Frame(form);footer.pack(side="bottom",fill="x",pady=(6,0))
        ttk.Label(footer,text="Sửa nội dung sẽ đánh dấu cảnh cần làm lại; không đổi hoặc xóa clip gốc.",
                  wraplength=480,style="Muted.TLabel").pack(anchor="w",pady=(0,4))
        fields={}
        for key,label,height in (("description","Mô tả (tiếng Việt)",2),("prompt","Prompt hình ảnh",4),
                                ("motionPrompt","Chuyển động",2),("characters","Nhân vật (mỗi dòng một tên)",2),
                                ("environment","Bối cảnh",2)):
            ttk.Label(form,text=label).pack(anchor="w",pady=(3,0))
            row=ttk.Frame(form);row.pack(fill="both",expand=True)
            widget=tk.Text(row,height=height,width=1,wrap="word",bg=palette["field"],fg=palette["text"],
                           insertbackground=palette["text"],padx=5,pady=3,font=("Segoe UI",10))
            scroll=ttk.Scrollbar(row,orient="vertical",command=widget.yview)
            widget.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right",fill="y");widget.pack(side="left",fill="both",expand=True)
            widget.insert("1.0","\n".join(shot[key]) if key=="characters" else shot[key]);fields[key]=widget
        def dismiss():
            editor.grab_release();editor.destroy();owner.grab_set()
        def apply():
            nonlocal plan,state,redo
            values={key:widget.get("1.0","end-1c") for key,widget in fields.items()}
            values["characters"]=[name.strip() for name in values["characters"].splitlines() if name.strip()]
            try:new_plan,new_state=edit_scene(plan,progress_value(plan,redo,saved),number,values)
            except ValueError as error:
                messagebox.showwarning("Sửa cảnh",str(error),parent=editor);return
            if new_plan==plan:dismiss();return
            on_edit(new_plan,new_state,folder)
            plan,state,redo=new_plan,new_state,set(new_state["redo"])
            approved.discard(number);checked.discard(number);viewed.pop(number,None);saved.pop(number,None)
            dismiss();redraw();publish()
            message.set(f"Đã sửa cảnh {number:03}. Sao chép prompt mới và lưu hồ sơ phim để giữ thay đổi.")
            if changed:changed(message.get())
        ttk.Button(footer,text="Hủy",command=dismiss).pack(side="right",padx=5)
        apply_button=ttk.Button(footer,text="Áp dụng",style="Primary.TButton",command=apply)
        apply_button.pack(side="right")
        editor.protocol("WM_DELETE_WINDOW",dismiss)
        if test:
            editor.update_idletasks();editor.update()
            if not apply_button.winfo_ismapped():raise RuntimeError("Scene edit Apply button not visible")
            fields["prompt"].delete("1.0","end");fields["prompt"].insert("1.0","Revised outdoor scene")
            apply_button.invoke()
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
        if on_close is not None:on_close()
    ttk.Button(toolbar,text="Chọn thư mục clip",command=choose).pack(side="left")
    rescan_button=ttk.Button(toolbar,text="Quét lại",command=scan);rescan_button.pack(side="left",padx=5)
    play_button=ttk.Button(toolbar,text="Xem clip",command=play_selected);play_button.pack(side="left")
    approve_button=ttk.Button(toolbar,text="Duyệt clip",command=approve_selected);approve_button.pack(side="left",padx=5)
    audit_button=ttk.Button(toolbar,text="Kiểm tra clip",command=audit_clips);audit_button.pack(side="left")
    def import_batch_action():
        # Keep the exact hint when confirmation is declined, a task fails, or
        # more clips may arrive. The user can explicitly clear the suggestion.
        import_batch(batch_hint)
    batch_import_button=ttk.Button(toolbar,text="Nhập batch" if batch_hint is not None else "Nhập nhiều clip",command=import_batch_action);batch_import_button.pack(side="left",padx=5)
    sync_hint_controls()
    select_all_button=ttk.Button(filter_row,text="Chọn tất cả",command=select_all);select_all_button.pack(side="left")
    boundary_button=ttk.Button(filter_row,text="So sánh nối cảnh",command=compare_boundaries);boundary_button.pack(side="left",padx=5)
    ttk.Label(filter_row,textvariable=selection_label,style="Muted.TLabel").pack(side="right")
    flag_button=ttk.Button(flags,text="Đánh dấu làm lại",command=flag);flag_button.pack(side="left")
    unflag_button=ttk.Button(flags,text="Bỏ đánh dấu",command=lambda:flag(True));unflag_button.pack(side="left",padx=5)
    copy_button=ttk.Button(flags,text="Sao chép prompt",command=copy_selected);copy_button.pack(side="left")
    edit_button=ttk.Button(flags,text="Sửa cảnh",command=revise_selected);edit_button.pack(side="left",padx=5)
    replace_button=ttk.Button(flags,text="Nhập/thay clip",command=replace_selected);replace_button.pack(side="left")
    selected_button=ttk.Button(exports,text="Lưu prompt cảnh chọn",command=export);selected_button.pack(side="left")
    pending_button=ttk.Button(exports,text="Lưu prompt thiếu/làm lại",style="Primary.TButton",command=lambda:export(True));pending_button.pack(side="left",padx=5)
    history_button=ttk.Button(exports,text="Bản clip cũ",command=history_selected);history_button.pack(side="left")
    ttk.Button(exports,text="Về tiến độ" if on_close is not None else "Đóng",command=close).pack(side="right")
    tree.bind("<<TreeviewSelect>>",update_selection)
    filter_box.bind("<<ComboboxSelected>>",lambda _event:redraw())
    window.protocol("WM_DELETE_WINDOW",close)
    redraw()
    if folder:scan()
    else:message.set("Chọn thư mục để quét. Chọn dòng cảnh (Ctrl để chọn nhiều) để đánh dấu hoặc xuất prompt.")
    if smoke:
        window.update_idletasks();window.update()
        # Check the effective theme (including selected/unselected state maps),
        # not just the palette constants. The Windows table used to be white.
        style=ttk.Style(window)
        for option,states,expected in (
                ("background",("!selected",),palette["field"]),
                ("fieldbackground",(),palette["field"]),
                ("foreground",("!selected",),palette["text"]),
                ("background",("selected",),palette["selection"]),
                ("foreground",("selected",),palette["text"])):
            if str(style.lookup("Treeview",option,states)).lower()!=expected.lower():
                raise RuntimeError("Scene progress table contrast regression: "+option)
        for states,color in ((("!active",),palette["panel"]),(("active",),palette["secondary_hover"])):
            if str(style.lookup("Treeview.Heading","background",states)).lower()!=color.lower():
                raise RuntimeError("Scene progress table heading contrast regression")
        if not recover_button.winfo_ismapped() or not pending_button.winfo_ismapped() or tree.get_children()!=tuple(str(s["shot"]) for s in plan["shots"]):
            raise RuntimeError("Scene progress controls not ready")
        if folder and (inventory is None or LABELS["present"] not in tree.item("1","values")[0]):
            raise RuntimeError("Scene scan did not render present file")
        tree.selection_set("1");flag()
        if pending_button.instate(["disabled"]) or "Làm lại" not in tree.item("1","values")[0]:
            raise RuntimeError("Redo selection failed")
        filter_name.set("Tệp lỗi / trùng");redraw()
        if tree.get_children() or selected() or not copy_button.instate(["disabled"]):
            raise RuntimeError("Filtered-out scene remained selected")
        filter_name.set("Đã đánh dấu làm lại");redraw();select_all()
        if selected()!=[1] or copy_button.instate(["disabled"]):
            raise RuntimeError("Visible redo selection failed")
        # Verify the exact selected payload without replacing the real clipboard in CI.
        from unittest.mock import patch
        with patch.object(filedialog,"askdirectory",return_value=""),patch("comfy_bridge.recover_scene_jobs") as recover:
            recover_button.invoke();recover.assert_not_called()
        with patch.object(filedialog,"askdirectory",return_value=str(Path.cwd())),patch.object(messagebox,"askyesno",return_value=False),patch("comfy_bridge.recover_scene_jobs") as recover:
            recover_button.invoke();recover.assert_not_called()
        with patch.object(filedialog,"askdirectory",return_value=str(Path.cwd())),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showinfo") as info,patch("comfy_bridge.recover_scene_jobs",return_value={1:"queued"}) as recover:
            recover_button.invoke();recover.assert_called_once()
            if recover.call_args.args[:3]!=(plan,Path.cwd().resolve(),True) or "Đang chờ" not in info.call_args.args[1]:
                raise RuntimeError("Confirmed recovery did not display exact queued state")
        with patch.object(filedialog,"askdirectory",return_value=str(Path.cwd())),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showinfo") as info,patch("comfy_bridge.recover_scene_jobs",return_value={1:"failed-confirmed"}) as recover:
            recover_button.invoke();recover.assert_called_once()
            if "Đã ghi lỗi kết thúc" not in info.call_args.args[1] or "Tiếp tục phim" not in info.call_args.args[1]:
                raise RuntimeError("Confirmed error did not show controlled retry route")
        job_hint=Path.cwd().resolve();sync_hint_controls()
        with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Suggested batch must not reopen chooser")),patch.object(messagebox,"askyesno",return_value=False) as confirm,patch("comfy_bridge.recover_scene_jobs") as recover:
            recover_button.invoke();recover.assert_not_called()
            if str(job_hint) not in confirm.call_args.args[1]:raise RuntimeError("Job hint missing from confirmation")
        with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Suggested batch must not reopen chooser")),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showinfo"),patch("comfy_bridge.recover_scene_jobs",return_value={1:"queued"}) as recover:
            recover_button.invoke()
            if recover.call_args.args[:3]!=(plan,Path.cwd().resolve(),True) or job_hint!=Path.cwd().resolve():
                raise RuntimeError("Suggested job recovery lost an unresolved batch")
        with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Unresolved batch must remain selected")),patch.object(messagebox,"askyesno",return_value=False),patch("comfy_bridge.recover_scene_jobs") as recover:
            recover_button.invoke();recover.assert_not_called()
        if job_hint!=Path.cwd().resolve() or not clear_hint_button.winfo_manager():
            raise RuntimeError("Cancelled recovery lost exact hint or clear control")
        clear_hint_button.invoke()
        if job_hint is not None or batch_hint is not None or clear_hint_button.winfo_manager():
            raise RuntimeError("Clear batch hint did not restore manual selection")
        with patch.object(window,"clipboard_clear") as clear, patch.object(window,"clipboard_append") as append:
            copy_button.invoke()
            clear.assert_called_once_with()
            append.assert_called_once_with(prompt_pack(plan,skill,scene_numbers=[1]))
        flag(True)
        if 1 in redo or tree.get_children() or selected():
            raise RuntimeError("Redo clear did not refresh filter")
        filter_name.set("Tất cả cảnh");redraw();tree.selection_set("1");update_selection()
        if on_edit:
            if edit_button.instate(["disabled"]):raise RuntimeError("Scene edit unavailable")
            revise_selected(test=True)
            if plan["shots"][0]["prompt"]!="Revised outdoor scene" or 1 not in redo:
                raise RuntimeError("Edited scene or redo flag not updated")
            with patch.object(window,"clipboard_clear"),patch.object(window,"clipboard_append") as append:
                copy_button.invoke()
                if "Revised outdoor scene" not in append.call_args.args[0]:
                    raise RuntimeError("Edited prompt not copied")
        else:flag()
        if folder:
            if replace_button.instate(["disabled"]) or not replace_button.winfo_ismapped() or history_button.instate(["disabled"]) or not history_button.winfo_ismapped():
                raise RuntimeError("Scene import button unavailable")
            if audit_button.instate(["disabled"]) or not audit_button.winfo_ismapped():
                raise RuntimeError("Technical clip audit unavailable")
            audit_clips(test=True)
        if folder and on_play:
            if play_button.instate(["disabled"]) or not approve_button.instate(["disabled"]):
                raise RuntimeError("Scene review controls not ready")
            play_button.invoke()
            if approve_button.instate(["disabled"]):raise RuntimeError("Open did not enable review")
            with patch.object(messagebox,"askyesno",return_value=True):approve_button.invoke()
            if 1 in redo or "Đã duyệt" not in tree.item("1","values")[0]:
                raise RuntimeError("Manual review did not remove redo")
            if len(saved)!=1:raise RuntimeError("Approval digest was not retained")
            scan()
            if "Đã duyệt" not in tree.item("1","values")[0] or not approve_button.instate(["disabled"]):
                raise RuntimeError("Unchanged clip approval was not verified after rescan")
            filter_name.set("Cần xem/duyệt");redraw()
            if "1" in tree.get_children() or selected():
                raise RuntimeError("Verified scene was still in review filter or remained selected")
            (Path(folder)/"shot-001.mp4").write_bytes(b"changed fixture")
            scan()
            if "1" not in tree.get_children() or "Đã duyệt" in tree.item("1","values")[0] or "Chưa khớp" not in tree.item("1","values")[0]:
                raise RuntimeError("Replaced clip was not returned to review filter")
            filter_name.set("Tất cả cảnh");redraw()
            tree.selection_set("1");flag()
            if saved:raise RuntimeError("Redo must discard the persisted approval")
            from scene_progress import import_scene_clip as real_import
            downloaded=Path(folder)/"Flow download.mov";downloaded.write_bytes(b"new downloaded clip")
            with patch.object(filedialog,"askopenfilename",return_value=str(downloaded)), \
                 patch.object(messagebox,"askyesno",return_value=True), \
                 patch(__name__+".import_scene_clip",side_effect=lambda prepared,**kw:real_import(prepared,verify=lambda _:None,**kw)):
                replace_button.invoke()
            imported=Path(folder)/"shot-001.mov"
            if not imported.is_file() or imported.read_bytes()!=downloaded.read_bytes() or (Path(folder)/"shot-001.mp4").exists():
                raise RuntimeError("Scene import action failed to preserve the download or canonical name")
            backups=list(Path(folder).glob("creative-studio-backup-001-*/shot-001.mp4"))
            if len(backups)!=1 or backups[0].read_bytes()!=b"changed fixture" or 1 not in redo or 1 in saved:
                raise RuntimeError("Scene import backup or review status incorrect")
            with patch.object(messagebox,"askyesno",return_value=True), \
                 patch(__name__+".import_scene_clip",side_effect=lambda prepared,**kw:real_import(prepared,verify=lambda _:None,**kw)):
                history_selected(test=True)
            restored=Path(folder)/"shot-001.mp4"
            if restored.read_bytes()!=b"changed fixture" or imported.exists() or backups[0].read_bytes()!=b"changed fixture":
                raise RuntimeError("History restore did not preserve the archive or restore the chosen bytes")
            if len(list_scene_backups(folder,len(plan["shots"]),1))!=2 or 1 not in redo or 1 in saved:
                raise RuntimeError("History restore lost the previous version or incorrectly approved it")
            # A suggested source survives a declined import and cannot silently
            # become a manually selected folder if its journal disappears.
            from scene_progress import begin_scene_batch,record_scene_download
            hint=Path(folder).resolve()/"hinted-batch";hint.mkdir()
            begin_scene_batch(hint,plan,[1]);(hint/"shot-001.mp4").write_bytes(b"hinted fixture")
            record_scene_download(hint,plan,1)
            batch_hint=hint;sync_hint_controls()
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Hinted import must not browse")),patch.object(messagebox,"askyesno",return_value=False),patch(__name__+".import_numbered_batch") as imported_hint:
                batch_import_button.invoke();imported_hint.assert_not_called()
            if batch_hint!=hint or str(batch_import_button.cget("text"))!="Nhập batch" or not clear_hint_button.winfo_manager():
                raise RuntimeError("Declined import lost its exact batch hint")
            import shutil
            shutil.rmtree(hint/SCENE_BATCH_FOLDER)
            with patch.object(filedialog,"askdirectory",side_effect=AssertionError("Missing journal must not browse")),patch.object(messagebox,"showwarning") as warn,patch(__name__+".import_numbered_batch") as imported_hint:
                batch_import_button.invoke();warn.assert_called_once();imported_hint.assert_not_called()
            if batch_hint!=hint or restored.read_bytes()!=b"changed fixture":
                raise RuntimeError("Missing journal discarded hint or changed target")
            clear_hint_button.invoke()
            batch=Path(folder)/"new-batch";batch.mkdir()
            new_clip=batch/"shot-001.mp4";new_clip.write_bytes(b"batch replacement")
            if batch_import_button.instate(["disabled"]) or not batch_import_button.winfo_ismapped():
                raise RuntimeError("Numbered batch import not available")
            with patch.object(filedialog,"askdirectory",return_value=str(batch)),patch.object(messagebox,"askyesno",return_value=False):
                batch_import_button.invoke()
            if restored.read_bytes()!=b"changed fixture":raise RuntimeError("Rejected batch replaced clip")
            with patch.object(filedialog,"askdirectory",return_value=str(batch)),patch.object(messagebox,"askyesno",return_value=True), \
                    patch.object(messagebox,"showinfo"),patch("scene_progress.import_scene_clip",
                    side_effect=lambda prepared,**kw:real_import(prepared,cancelled=kw.get("cancelled"),verify=lambda _:None)):
                batch_import_button.invoke()
            if (restored.read_bytes()!=b"batch replacement" or new_clip.read_bytes()!=b"batch replacement" or
                    len(list_scene_backups(folder,len(plan["shots"]),1))!=3 or 1 not in redo or 1 in saved):
                raise RuntimeError("Numbered batch did not preserve source/backup/redo")

        close()


def open_boundary_review(parent,palette,plan,folder,left,run_task,*,get_plan=None,is_redo=None,on_flag=None,on_copy=None,on_edit=None,smoke=False):
    """Side-by-side visual review with explicit per-scene actions; never auto-approve."""
    import tkinter as tk
    from tkinter import ttk
    from quality_check import boundary_frames
    import base64
    count=len(plan["shots"])
    if not 1<=left<count:raise ValueError("Chọn hai cảnh liền nhau.")
    dialog=tk.Toplevel(parent);dialog.title("So sánh nối cảnh");dialog.transient(parent)
    dialog.geometry("740x570");dialog.minsize(660,500);dialog.grab_set()
    body=ttk.Frame(dialog,padding=10);body.pack(fill="both",expand=True)
    head=ttk.Frame(body);head.pack(fill="x")
    pair=tk.StringVar();status=tk.StringVar()
    ttk.Label(head,textvariable=pair,style="Section.TLabel").pack(side="left")
    def close():
        dialog.grab_release();dialog.destroy();parent.grab_set()
    ttk.Button(head,text="Đóng",command=close).pack(side="right")
    controls=ttk.Frame(body);controls.pack(fill="x",pady=6)
    panels=ttk.Frame(body);panels.pack(fill="both",expand=True)
    panels.columnconfigure(0,weight=1,uniform="pair");panels.columnconfigure(1,weight=1,uniform="pair")
    panels.rowconfigure(0,weight=1)
    items=[];actions=[]
    for i in range(2):
        pane=ttk.Frame(panels,padding=5);pane.grid(row=0,column=i,sticky="nsew")
        title=ttk.Label(pane,style="Section.TLabel");title.pack(anchor="w")
        # A fixed-size container keeps an absent image from changing the layout.
        holder=tk.Frame(pane,width=280,height=240,bg=palette["field"]);holder.pack(fill="x",pady=4)
        holder.pack_propagate(False)
        picture=tk.Label(holder,bg=palette["field"],fg=palette["text"],wraplength=255)
        picture.pack(fill="both",expand=True)
        detail=ttk.Label(pane,wraplength=290,style="Muted.TLabel");detail.pack(anchor="w",fill="x")
        items.append((title,picture,detail))
        row=ttk.Frame(pane);row.pack(anchor="w",fill="x",pady=(5,0))
        flag_btn=ttk.Button(row,text="Làm lại",width=8,command=lambda i=i:toggle_flag(i))
        edit_btn=ttk.Button(row,text="Sửa cảnh",width=10,command=lambda i=i:edit_boundary(i))
        copy_btn=ttk.Button(row,text="Sao chép prompt",width=15,command=lambda i=i:copy_boundary(i))
        for button,callback in ((flag_btn,on_flag),(edit_btn,on_edit),(copy_btn,on_copy)):
            if callback:button.pack(side="left",padx=(0,3))
        actions.append((flag_btn,edit_btn,copy_btn))
    def update_metadata():
        current=get_plan() if get_plan else plan
        for i,(_,_,detail) in enumerate(items):
            number=left+i
            marked=bool(is_redo and is_redo(number))
            shot=current["shots"][number-1]
            detail.configure(text=("Cần làm lại (ảnh clip hiện có) · " if marked else "")+" ".join(shot["description"].split())[:160])
            actions[i][0].configure(text="Bỏ cờ" if marked else "Làm lại")
    def toggle_flag(i):
        if on_flag:
            number=left+i
            status.set(on_flag(number,bool(is_redo and is_redo(number))))
            update_metadata()
    def copy_boundary(i):
        if on_copy:status.set(on_copy(left+i))
    def edit_boundary(i):
        if not on_edit:return
        def changed(text):
            update_metadata()
            status.set(text+" Ảnh vẫn là clip nguồn hiện tại.")
        on_edit(left+i,dialog,changed)
    def refresh():
        pair.set(f"Cảnh {left:03} → {left+1:03}  ·  {left}/{count-1} cặp")
        prev.configure(state="normal" if left>1 else "disabled")
        next_.configure(state="normal" if left<count-1 else "disabled")
        for i,(title,picture,detail) in enumerate(items):
            title.configure(text="Gần cuối cảnh "+f"{left:03}" if i==0 else "Đầu cảnh "+f"{left+1:03}")
            picture.configure(image="",text="Đang đọc…");picture.image=None
        update_metadata()
        status.set("Đang đọc khung hình cục bộ…")
        try:
            frames=run_task("So sánh nối cảnh",lambda cancel:boundary_frames(folder,count,left,cancelled=cancel),
                            owner=dialog,detail="Đang đọc hai khung hình. Không sửa clip nguồn.")
        except (ValueError,OSError,RuntimeError) as error:
            frames=[{"png":None,"error":str(error),"position":None}]*2
        for frame,(title,picture,detail) in zip(frames,items):
            if frame["png"] is None:picture.configure(text=frame["error"][:220]);continue
            try:
                photo=tk.PhotoImage(master=dialog,data=base64.b64encode(frame["png"]).decode("ascii"))
            except tk.TclError:
                picture.configure(text="Không hiển thị được ảnh.");continue
            picture.configure(image=photo,text="");picture.image=photo
            title.configure(text=title.cget("text")+f" · ~{frame['position']:.2f}s")
        status.set("So sánh bằng mắt: khuôn mặt, trang phục, đạo cụ và bối cảnh. Khung mẫu không xác nhận toàn bộ clip hay tự duyệt cảnh.")
    def move(step):
        nonlocal left
        if 1<=left+step<count:left+=step;refresh()
    prev=ttk.Button(controls,text="Cặp trước",command=lambda:move(-1));prev.pack(side="left")
    next_=ttk.Button(controls,text="Cặp sau",command=lambda:move(1));next_.pack(side="left",padx=5)
    ttk.Button(controls,text="Đọc lại",command=refresh).pack(side="left")
    ttk.Label(body,textvariable=status,wraplength=680,style="Muted.TLabel").pack(side="bottom",anchor="w")
    dialog.protocol("WM_DELETE_WINDOW",close)
    refresh()
    if smoke:
        dialog.update_idletasks();dialog.update()
        if not pair.get().startswith(f"Cảnh {left:03}") or not next_.winfo_ismapped() or not all(item[1].image for item in items):
            raise RuntimeError("Boundary review controls or PNG images not visible")
        next_.invoke()
        if left!=count-1 or not next_.instate(["disabled"]):raise RuntimeError("Boundary navigation failed")
        if on_flag:
            actions[1][0].invoke()
            if not is_redo(3) or is_redo(2) or actions[1][0].cget("text")!="Bỏ cờ":
                raise RuntimeError("Boundary redo action affected the wrong scene")
            actions[1][0].invoke()
            if is_redo(3):raise RuntimeError("Boundary redo removal failed")
        if on_edit:
            actions[0][1].invoke()
            if not is_redo(2) or "Edited" not in items[0][2].cget("text"):
                raise RuntimeError("Boundary edit did not refresh the affected scene")
        if on_copy:actions[0][2].invoke()
        prev.invoke()
        if left!=1 or not prev.instate(["disabled"]):raise RuntimeError("Boundary back navigation failed")
        close()

 
def open_clip_history(parent,palette,folder,count,number,*,on_play=None,on_restore=None,smoke=False):
    """Read-only archive browser; restoring is explicitly delegated to safe import."""
    import tkinter as tk
    from tkinter import ttk,messagebox
    from datetime import datetime
    dialog=tk.Toplevel(parent);dialog.title(f"Bản clip cũ – Cảnh {number:03}");dialog.transient(parent)
    dialog.geometry("720x430");dialog.minsize(580,330);dialog.grab_set()
    body=ttk.Frame(dialog,padding=10);body.pack(fill="both",expand=True)
    status=tk.StringVar()
    ttk.Label(body,text=f"Lịch sử clip cảnh {number:03}",style="Section.TLabel").pack(anchor="w")
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x",pady=5)
    ttk.Label(footer,textvariable=status,wraplength=650,style="Muted.TLabel").pack(anchor="w",fill="x",pady=4)
    buttons=ttk.Frame(footer);buttons.pack(fill="x")
    table=ttk.Frame(body);table.pack(fill="both",expand=True,pady=5)
    table.columnconfigure(0,weight=1);table.rowconfigure(0,weight=1)
    tree=ttk.Treeview(table,columns=("archive","file","size","time"),show="headings",selectmode="browse",height=7)
    for name,label,width in (("archive","Thư mục dự phòng",245),("file","Tệp",116),("size","Dung lượng",90),("time","Sửa thư mục",145)):
        tree.heading(name,text=label);tree.column(name,width=width,minwidth=75)
    vs=ttk.Scrollbar(table,orient="vertical",command=tree.yview)
    hs=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
    tree.grid(row=0,column=0,sticky="nsew");vs.grid(row=0,column=1,sticky="ns");hs.grid(row=1,column=0,sticky="ew")
    versions=[]
    def close():
        dialog.grab_release();dialog.destroy();parent.grab_set()
    def selected():
        ids=tree.selection()
        return versions[int(ids[0])] if len(ids)==1 and ids[0] in tree.get_children() else None
    def update_selection(*_):
        chosen=selected()
        play.configure(state="normal" if chosen and on_play else "disabled")
        restore.configure(state="normal" if chosen and on_restore else "disabled")
    def reload():
        nonlocal versions
        children=tree.get_children()
        if children:tree.delete(*children)
        try:versions=list_scene_backups(folder,count,number)
        except (ValueError,OSError,RuntimeError) as error:
            versions=[];status.set(str(error));update_selection();return
        for i,item in enumerate(versions):
            try:when=datetime.fromtimestamp(item.directory_mtime_ns/1_000_000_000).strftime("%d.%m.%Y %H:%M")
            except (OSError,ValueError,OverflowError):when="Không rõ"
            tree.insert("","end",iid=str(i),values=(item.path.parent.name,item.path.name,
                f"{item.signature[0]/1024/1024:.2f} MB",when))
        status.set(f"{len(versions)} bản hợp lệ. Xem trước hoặc chọn khôi phục; không tự xóa bản cũ."
                   if versions else "Chưa tìm thấy bản dự phòng hợp lệ cho cảnh này.")
        update_selection()
    def play_selected():
        backup=selected()
        if not backup or not on_play:return
        try:on_play(validate_scene_backup(folder,count,number,backup))
        except (ValueError,OSError,RuntimeError) as error:status.set(str(error));return
        status.set("Đã mở bản dự phòng; không thay clip đang dùng hoặc duyệt cảnh.")
    def restore_selected():
        backup=selected()
        if not backup or not on_restore:return
        try:prepared=prepare_backup_restore(folder,count,number,backup)
        except (ValueError,OSError,RuntimeError) as error:
            messagebox.showwarning("Khôi phục clip",str(error),parent=dialog);return
        on_restore(prepared,dialog,close)
    ttk.Button(buttons,text="Tải lại",command=reload).pack(side="left")
    play=ttk.Button(buttons,text="Xem bản cũ",command=play_selected);play.pack(side="left",padx=5)
    restore=ttk.Button(buttons,text="Khôi phục bản chọn",style="Primary.TButton",command=restore_selected);restore.pack(side="left")
    ttk.Button(buttons,text="Đóng",command=close).pack(side="right")
    tree.bind("<<TreeviewSelect>>",update_selection);dialog.protocol("WM_DELETE_WINDOW",close)
    reload()
    if smoke:
        dialog.update_idletasks();dialog.update()
        if not restore.winfo_ismapped() or not tree.get_children() or not restore.instate(["disabled"]):
            raise RuntimeError("Clip history controls unavailable")
        tree.selection_set("0");update_selection()
        if restore.instate(["disabled"]) or play.instate(["disabled"]):raise RuntimeError("Clip history selection failed")
        play.invoke();restore.invoke()
        if dialog.winfo_exists():close()
