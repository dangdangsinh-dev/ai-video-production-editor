"""Compact, scrollable and cancellable preflight dialog."""
import queue
import threading
import tkinter as tk
from tkinter import ttk


def open_quality(parent,palette,task,*,smoke=False,title="Kiểm tra trước khi dựng",on_report=None,on_apply_transition=None,allow_lessons=True,on_repair_copy=None):
    window=tk.Toplevel(parent);window.title(title)
    window.geometry("620x420");window.minsize(410,250);window.configure(bg=palette["bg"])
    window.transient(parent)
    previous=parent.grab_current()
    if not smoke:window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    # Reserve the action bar before giving the remaining space to the report.
    actions=ttk.Frame(body);actions.pack(side="bottom",fill="x",pady=(8,0))
    filters=ttk.Frame(body);filters.pack(fill="x",pady=(0,6))
    ttk.Label(filters,text="Hiển thị:").pack(side="left")
    selected=tk.StringVar(value="Tất cả")
    options={"Tất cả":None,"Lỗi":"error","Cảnh báo":"warning","Thông tin":"info"}
    selector=ttk.Combobox(filters,textvariable=selected,values=list(options),state="disabled",width=13)
    selector.pack(side="left",padx=(6,0))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)

    text=tk.Text(area,wrap="word",bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),borderwidth=0,padx=8,pady=8)
    scrollbar=ttk.Scrollbar(area,command=text.yview);scrollbar.pack(side="right",fill="y")
    text.configure(yscrollcommand=scrollbar.set);text.pack(fill="both",expand=True)
    text.insert("1.0","Đang kiểm tra…");text.configure(state="disabled")
    for tag,color in (("error",palette.get("error","#FCA5A5")),("warning",palette.get("warning","#FDE68A")),("info",palette.get("muted","#B9C9DD"))):
        text.tag_configure(tag,foreground=color)
    cancel=threading.Event();events=queue.Queue();timer=None;completed_report=None
    def display(value):
        text.configure(state="normal");text.delete("1.0","end")
        for line in value.splitlines(keepends=True):
            tag=next((key for prefix,key in (("[Lỗi]","error"),("[Cảnh báo]","warning"),("[Thông tin]","info")) if line.startswith(prefix)),None)
            text.insert("end",line,tag or ())
        text.configure(state="disabled");text.yview_moveto(0)
    def update_filters():
        if completed_report is not None and getattr(completed_report,"timeline",None) is not None:
            options["Timeline"]="timeline"
        else:options.pop("Timeline",None)
        if completed_report is not None and getattr(completed_report,"recovery_phase",None) is not None:
            options["Hướng xử lý"]="repair"
        else:options.pop("Hướng xử lý",None)
        if completed_report is not None and getattr(completed_report,"recovery_comparison",None) is not None:
            options["Trước / Sau"]="compare"
        else:options.pop("Trước / Sau",None)
        selector.configure(values=list(options))
    def apply_filter(*_):
        if completed_report is not None:display(completed_report.text(options.get(selected.get())))
    selector.bind("<<ComboboxSelected>>",apply_filter)

    def close():
        cancel.set()
        if timer is not None:window.after_cancel(timer)
        if not smoke:window.grab_release()
        window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply_transition():
        if completed_report is not None and on_apply_transition is not None:
            if on_apply_transition(window,completed_report):close()
    apply_button=ttk.Button(filters,text="Áp dụng chuyển cảnh",command=apply_transition)
    def update_transition_action():
        recommendation=getattr(completed_report,"suggested_transition_ms",None)
        if on_apply_transition is not None and recommendation is not None:
            label=f"Áp dụng {recommendation/1000:g}s" if recommendation else "Bỏ mờ chồng"
            apply_button.configure(text=label)
            apply_button.pack(side="right",padx=(4,0))
        else:apply_button.pack_forget()
    def repair_copy():
        proposal=getattr(completed_report,"recovery_transition",None)
        if proposal is not None and on_repair_copy is not None:on_repair_copy(window,proposal)
    repair_button=ttk.Button(filters,text="Tạo bản sửa…",command=repair_copy)
    def update_repair_action():
        if on_repair_copy is not None and getattr(completed_report,"recovery_transition",None) is not None:
            repair_button.pack(side="right",padx=(4,0))
        else:repair_button.pack_forget()
    button=ttk.Button(actions,text="Dừng / Đóng",command=close);button.pack(side="right")
    def copy_report():
        window.clipboard_clear();window.clipboard_append(completed_report.text() if completed_report is not None else text.get("1.0","end-1c"))
    copy_button=ttk.Button(actions,text="Sao chép đầy đủ",command=copy_report,state="disabled");copy_button.pack(side="left")
    def remember_lessons():
        from quality_lessons import report_candidates
        from quality_lessons_gui import open_quality_lessons
        if completed_report is not None:
            open_quality_lessons(window,palette,report_candidates(completed_report),
                                 on_saved=lambda values:lessons_button.configure(text=f"Nhắc chất lượng ({len(values)})"))
    lessons_button=ttk.Button(actions,text="Nhắc chất lượng",command=remember_lessons,state="disabled")
    if allow_lessons:lessons_button.pack(side="left",padx=5)
    def worker():
        try:
            report=task(cancel);events.put((report,report.text()))
        except Exception as err:events.put((None,"Không hoàn tất kiểm tra: "+str(err)))
    def poll():
        nonlocal timer,completed_report
        timer=None
        try:completed_report,value=events.get_nowait()
        except queue.Empty:
            timer=window.after(100,poll);return
        update_filters()
        update_transition_action()
        update_repair_action()
        if completed_report is not None and getattr(completed_report,"recovery_comparison",None) is not None:
            selected.set("Trước / Sau");apply_filter()
        else:display(value)
        selector.configure(state="readonly" if completed_report is not None else "disabled")
        if on_report is not None:on_report(completed_report)
        button.configure(text="Đóng");copy_button.configure(state="normal")
        lessons_button.configure(state="normal" if allow_lessons and completed_report is not None else "disabled")
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        from quality_lessons_gui import open_quality_lessons
        window.update_idletasks();window.update()
        if allow_lessons and (not lessons_button.winfo_ismapped() or lessons_button.winfo_height()<2):raise RuntimeError("Quality lesson action missing")
        if not allow_lessons and lessons_button.winfo_ismapped():raise RuntimeError("Read-only review exposes lesson action")
        from quality_check import Report
        completed_report=Report("Kiểm thử giao diện")
        completed_report.add("error","test","Lỗi mẫu")
        completed_report.add("warning","test","Cảnh báo mẫu")
        selected.set("Lỗi");apply_filter()
        if "Lỗi mẫu" not in text.get("1.0","end-1c") or "Cảnh báo mẫu" in text.get("1.0","end-1c") or not text.tag_ranges("error"):
            raise RuntimeError("Report filter or severity color unavailable")
        from pathlib import Path
        from quality_check import TimelineEntry
        completed_report.timeline=(TimelineEntry(Path("shot-001.mp4"),0,8,0,8),)
        update_filters()
        if "Timeline" not in selector.cget("values"):raise RuntimeError("Timeline filter missing")
        selected.set("Timeline");apply_filter()
        content=text.get("1.0","end-1c")
        if "shot-001.mp4" not in content or "00:08.00" not in content or "Lỗi mẫu" in content:
            raise RuntimeError("Timeline filter content unavailable")
        completed_report.recovery_phase="source"
        update_filters()
        selected.set("Hướng xử lý");apply_filter()
        content=text.get("1.0","end-1c")
        if "Hướng xử lý" not in selector.cget("values") or "Ưu tiên 1" not in content or "Giữ nguyên dự án" not in content:
            raise RuntimeError("Independent recovery guidance filter missing")
        completed_report.recovery_phase=None
        update_filters()
        if "Hướng xử lý" in selector.cget("values"):raise RuntimeError("Recovery filter exposed on unrelated report")
        from quality_check import RecoveryTechnicalSnapshot,RecoveryRepairComparison
        snapshot=RecoveryTechnicalSnapshot.capture(completed_report,1)
        completed_report.recovery_comparison=RecoveryRepairComparison(500,200,snapshot,snapshot,"blocked")
        update_filters();selected.set("Trước / Sau");apply_filter()
        content=text.get("1.0","end-1c")
        if "Trước / Sau" not in selector.cget("values") or "SO SÁNH TRƯỚC / SAU" not in content or "chưa lưu bản sửa" not in content:
            raise RuntimeError("Recovery comparison filter missing")
        completed_report.recovery_comparison=None
        update_filters()
        if "Trước / Sau" in selector.cget("values"):raise RuntimeError("Comparison filter exposed on unrelated report")

        update_transition_action()
        window.update_idletasks()
        if apply_button.winfo_ismapped():raise RuntimeError("Transition action must be hidden without recommendation")
        if on_apply_transition is not None:
            completed_report.suggested_transition_ms=0
            update_transition_action();window.update_idletasks();window.update()
            if not apply_button.winfo_ismapped() or apply_button.cget("text")!="Bỏ mờ chồng":
                raise RuntimeError("Transition action missing")
            completed_report.suggested_transition_ms=200
            update_transition_action()
            if apply_button.cget("text")!="Áp dụng 0.2s":raise RuntimeError("Transition action label unavailable")
        update_repair_action();window.update_idletasks()
        if repair_button.winfo_ismapped():raise RuntimeError("Copy action without proposal")
        if on_repair_copy is not None:
            completed_report.recovery_transition=object()
            update_repair_action();window.update_idletasks();window.update()
            if not repair_button.winfo_ismapped():raise RuntimeError("Recovery copy action missing")
            completed_report.recovery_transition=None
            update_repair_action()
        if allow_lessons:open_quality_lessons(window,palette,("dark_frames",),smoke=True)
        close();return
    threading.Thread(target=worker,daemon=True).start();poll()


def confirm_movie_recovery_transition_copy(parent,palette,proposal):
    """Separate consent for creating a new file, never modifying the original."""
    from tkinter import messagebox
    from comfy_bridge import save_movie_recovery_transition_copy,MovieRecoveryTransition
    if not isinstance(proposal,MovieRecoveryTransition):return False
    dest=proposal.new_path()
    if not messagebox.askyesno("Tạo bản sửa chuyển cảnh",
        f"Chuyển cảnh: {proposal.before_ms/1000:g}s → {proposal.after_ms/1000:g}s."
        f"\nBản gốc: {proposal.guard.project}\nBản mới: {dest}"
        "\nKiểm tra kỹ thuật lại trước khi lưu. Nếu còn lỗi, không lưu. Nếu đạt, lưu bản mới và hồ sơ kiểm tra riêng trên máy. Có thể trở về bản gốc bằng Mở dự án. "
        "Không đổi tệp nguồn, nhật ký, dự án đang mở hoặc MP4. Tiếp tục?",parent=parent):return False
    open_quality(parent,palette,lambda cancel:save_movie_recovery_transition_copy(proposal,dest,True,cancel),
                 title="Kiểm tra và lưu bản sửa riêng",allow_lessons=False)
    return True


def open_movie_recovery_source_check(parent,palette,guard):
    """Ask before reading; creating a new file needs an independent consent."""
    from tkinter import messagebox
    from comfy_bridge import audit_movie_recovery_project
    if guard is None:return False
    if not messagebox.askyesno("Kiểm tra nguồn dự án phục hồi",str(guard.project)+
        "\nĐối chiếu nhật ký, dự án và các tệp nguồn hiện tại; kiểm tra kỹ thuật cục bộ. "
        "Không mở dự án vào trình dựng, tự nối nguồn, ghi báo cáo hoặc xuất MP4. Tiếp tục?",parent=parent):return False
    open_quality(parent,palette,lambda cancel:audit_movie_recovery_project(guard,cancel),
                 title="Kiểm tra nguồn phục hồi (độc lập)",allow_lessons=False,
                 on_repair_copy=lambda owner,proposal:confirm_movie_recovery_transition_copy(owner,palette,proposal))
    return True


def _smoke_recovery_source_button(button,guard):
    from tkinter import messagebox
    from unittest.mock import patch
    if guard is None:
        if not button.instate(["disabled"]):raise RuntimeError("Unverified recovery source action enabled")
        return
    with patch.object(messagebox,"askyesno",return_value=False) as no,patch(
            "quality_gui.open_quality",side_effect=AssertionError("Unconfirmed recovery source check")):
        button.invoke();no.assert_called_once()
    with patch.object(messagebox,"askyesno",return_value=True) as yes,patch("quality_gui.open_quality") as audit:
        button.invoke();yes.assert_called_once();audit.assert_called_once()
        if (not callable(audit.call_args.args[2]) or audit.call_args.kwargs.get("allow_lessons") is not False or
                audit.call_args.kwargs.get("on_report") is not None or audit.call_args.kwargs.get("on_apply_transition") is not None or
                not callable(audit.call_args.kwargs.get("on_repair_copy"))):
            raise RuntimeError("Recovery source report must have independent copy action and no mutation callbacks")

def open_movie_recovery(parent,palette,failure,on_open_project=None,*,smoke=False):
    """Review the failed run in a scrollable modal; opening a draft is always explicit."""
    from tkinter import messagebox
    from quality_check import movie_recovery_text
    from comfy_bridge import make_movie_recovery_project_guard
    try:project_guard=make_movie_recovery_project_guard(failure)
    except (ValueError,TypeError):project_guard=None
    content=movie_recovery_text(failure)
    window=tk.Toplevel(parent);window.title("Phục hồi lần dựng phim")
    window.geometry("690x500");window.minsize(460,300);window.transient(parent)
    window.configure(bg=palette["bg"])
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    actions=ttk.Frame(body);actions.pack(side="bottom",fill="x",pady=(8,0))
    ttk.Label(body,text="Quy trình phim chưa hoàn tất",style="Heading.TLabel").pack(anchor="w",pady=(0,4))
    ttk.Label(body,text="Kiểm tra lỗi và tệp đã lưu trước khi tiếp tục.",style="Muted.TLabel").pack(anchor="w",pady=(0,8))
    source_button=ttk.Button(body,text="Kiểm tra nguồn dự án",command=lambda:open_movie_recovery_source_check(window,palette,project_guard),
                             state="normal" if project_guard is not None else "disabled")
    source_button.pack(anchor="w",pady=(0,6))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    text=tk.Text(area,wrap="word",bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),borderwidth=0,padx=10,pady=8)
    scrollbar=ttk.Scrollbar(area,command=text.yview);scrollbar.pack(side="right",fill="y")
    text.configure(yscrollcommand=scrollbar.set);text.pack(fill="both",expand=True)
    text.tag_configure("heading",font=("Segoe UI",11,"bold"))
    text.tag_configure("error",foreground=palette.get("error","#FCA5A5"))
    text.tag_configure("warning",foreground=palette.get("warning","#FDE68A"))
    for line in content.splitlines(keepends=True):
        label=line.strip()
        tag=("heading" if label in ("TỆP ĐÃ GHI NHẬN KHI DỪNG","VIỆC NÊN LÀM","THÔNG BÁO GỐC") or label.startswith("Giai đoạn:") else
             "error" if label.startswith("[Lỗi]") else "warning" if label.startswith("[Cảnh báo]") else ())
        text.insert("end",line,tag)
    text.configure(state="disabled");text.yview_moveto(0)
    opened=False
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def copy_details():
        window.clipboard_clear();window.clipboard_append(content)
    def open_draft():
        nonlocal opened
        if project_guard is None or on_open_project is None:return
        try:
            if not on_open_project(project_guard.verify(),window,project_guard):return
        except Exception as error:
            messagebox.showerror("Không mở được dự án phục hồi",str(error),parent=window);return
        opened=True;close()
    copy_button=ttk.Button(actions,text="Sao chép chẩn đoán",command=copy_details);copy_button.pack(side="left")
    close_button=ttk.Button(actions,text="Đóng",command=close);close_button.pack(side="right")
    open_button=ttk.Button(actions,text="Mở dự án để sửa",style="Primary.TButton",command=open_draft,
                           state="normal" if project_guard is not None and on_open_project is not None else "disabled")
    open_button.pack(side="right",padx=6)
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        from unittest.mock import patch
        window.update_idletasks();window.update()
        if not all(widget.winfo_ismapped() for widget in (text,scrollbar,copy_button,close_button,open_button,source_button)):
            raise RuntimeError("Movie recovery dialog controls are not visible")
        if text.get("1.0","end-1c")!=content or not text.tag_ranges("heading"):
            raise RuntimeError("Movie recovery lost diagnostic details")
        with patch.object(window,"clipboard_clear"),patch.object(window,"clipboard_append") as copied:
            copy_button.invoke();copied.assert_called_once_with(content)
        _smoke_recovery_source_button(source_button,project_guard)
        if project_guard is None or on_open_project is None:
            if not open_button.instate(["disabled"]):raise RuntimeError("Missing recovery draft must not be opened")
        elif open_button.instate(["disabled"]):raise RuntimeError("Recovery draft action unavailable")
        else:open_button.invoke()
        if not opened:close_button.invoke()
        return opened
    parent.wait_window(window)
    return opened


def open_movie_run_recovery(parent,palette,state,on_open_project=None,*,smoke=False,on_resume_run=None):
    """Show durable run evidence without reading media until an explicit action."""
    from tkinter import messagebox
    from comfy_bridge import movie_run_text,make_movie_recovery_project_guard,movie_run_output_route,audit_movie_run_output
    project_guard=make_movie_recovery_project_guard(state)
    window=tk.Toplevel(parent);window.title("Mốc phục hồi dựng phim")
    window.geometry("660x430");window.minsize(460,300);window.transient(parent);window.configure(bg=palette["bg"])
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    actions=ttk.Frame(body);actions.pack(side="bottom",fill="x",pady=(8,0))
    source_actions=ttk.Frame(body);source_actions.pack(fill="x",pady=(0,6))
    source_button=ttk.Button(source_actions,text="Kiểm tra nguồn dự án",command=lambda:open_movie_recovery_source_check(window,palette,project_guard))
    source_button.pack(side="left")
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    text=tk.Text(area,wrap="word",bg=palette["field"],fg=palette["text"],padx=10,pady=8,relief="flat",font=("Segoe UI",11))
    scroll=ttk.Scrollbar(area,command=text.yview);scroll.pack(side="right",fill="y");text.configure(yscrollcommand=scroll.set)
    text.pack(fill="both",expand=True);text.insert("1.0",movie_run_text(state));text.configure(state="disabled")
    opened=False
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def inspect_output():
        try:decision=movie_run_output_route(state)
        except (OSError,ValueError,TypeError) as error:messagebox.showwarning("Chưa xác minh được MP4",str(error),parent=window);return
        if decision["action"]=="open-project":
            messagebox.showinfo("Đối chiếu MP4",decision["detail"],parent=window);return
        if not messagebox.askyesno("Kiểm tra kỹ thuật MP4",decision["detail"]+"\n\n"+str(state["output"])+
            "\nChỉ đọc metadata và lấy mẫu hình/tiếng, không đổi dự án, nhật ký hay MP4. Kiểm tra ngay?",parent=window):return
        open_quality(window,palette,lambda cancel:audit_movie_run_output(state,decision,cancel),
            title="Kiểm tra MP4 phục hồi (độc lập)",allow_lessons=False)
    def open_project():
        nonlocal opened
        if on_open_project is None:return
        try:
            if not on_open_project(project_guard.verify(),window,project_guard):return
        except Exception as error:messagebox.showerror("Không mở được dự án",str(error),parent=window);return
        opened=True;close()
    def resume_run():
        if on_resume_run is None:return
        try:decision=movie_run_output_route(state)
        except (OSError,ValueError,TypeError) as error:messagebox.showwarning("Chưa xác minh được MP4",str(error),parent=window);return
        if decision["action"]!="open-project":
            messagebox.showinfo("MP4 đã có",decision["detail"],parent=window);return
        if not messagebox.askyesno("Dựng bản mới","Chỉ tiếp tục nếu lần dựng cũ đã dừng. Tạo phiên mới từ dự án đã lưu, không ghi đè hay thay editor. Tiếp tục kiểm tra?",parent=window):return
        close();on_resume_run(state)
    resume_button=None
    if on_resume_run is not None:
        resume_button=ttk.Button(source_actions,text="Dựng bản mới…",command=resume_run)
        resume_button.pack(side="left",padx=6)
    output_button=ttk.Button(actions,text="Kiểm tra MP4",command=inspect_output);output_button.pack(side="left")
    ttk.Button(actions,text="Đóng",command=close).pack(side="right")
    project_button=ttk.Button(actions,text="Mở dự án",command=open_project,style="Primary.TButton",
        state="normal" if on_open_project is not None else "disabled");project_button.pack(side="right",padx=6)
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if not all(w.winfo_ismapped() for w in (text,scroll,output_button,project_button,source_button)):
            raise RuntimeError("Movie run recovery controls clipped")
        if text.get("1.0","end-1c")!=movie_run_text(state):raise RuntimeError("Movie run evidence lost")
        from unittest.mock import patch
        from pathlib import Path
        _smoke_recovery_source_button(source_button,project_guard)
        open_quality(window,palette,lambda cancel:None,smoke=True,allow_lessons=False,on_repair_copy=lambda *_:None)
        if not Path(state["output"]).exists():
            with patch.object(messagebox,"showinfo") as info,patch.object(messagebox,"askyesno",side_effect=AssertionError("No candidate")),patch(
                    "quality_gui.open_quality",side_effect=AssertionError("Missing MP4 cannot be audited")):
                output_button.invoke();info.assert_called_once()
        else:
            with patch.object(messagebox,"askyesno",return_value=False) as no,patch(
                    "quality_gui.open_quality",side_effect=AssertionError("Unconfirmed recovery audit")):
                output_button.invoke();no.assert_called_once()
            with patch.object(messagebox,"askyesno",return_value=True) as yes,patch("quality_gui.open_quality") as audit:
                output_button.invoke();yes.assert_called_once();audit.assert_called_once()
                if (not callable(audit.call_args.args[2]) or audit.call_args.kwargs.get("on_report") is not None
                    or audit.call_args.kwargs.get("allow_lessons") is not False):
                    raise RuntimeError("Independent audit must not attach an original-run report")
        if resume_button is not None:
            if not resume_button.winfo_ismapped():raise RuntimeError("Movie resume control clipped")
            with patch.object(messagebox,"askyesno",return_value=False) as no,patch.object(messagebox,"showinfo") as info:
                resume_button.invoke()
                if Path(state["output"]).exists():info.assert_called_once();no.assert_not_called()
                else:no.assert_called_once();info.assert_not_called()
        close()
        return False
    parent.wait_window(window)
    return opened



def choose_recent_movie_recovery(parent,palette,history,*,smoke=False):
    """Return a selected snapshot, "" for manual browse, or None for cancel."""
    from comfy_bridge import recent_movie_recoveries,movie_recovery_candidate_label
    window=tk.Toplevel(parent);window.title("Nhật ký hậu kỳ gần đây")
    window.geometry("720x450");window.minsize(480,330);window.transient(parent);window.configure(bg=palette["bg"])
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    actions=ttk.Frame(body);actions.pack(side="bottom",fill="x",pady=(8,0))
    # Fixed-height, scrollable path detail: long Windows paths cannot push
    # the list or footer below the bottom edge.
    path_area=ttk.Frame(body);path_area.pack(side="bottom",fill="x",pady=(6,0))
    path_view=tk.Text(path_area,height=2,width=1,wrap="char",bg=palette["field"],fg=palette["text"],
                      relief="flat",state="disabled")
    path_scroll=ttk.Scrollbar(path_area,command=path_view.yview);path_scroll.pack(side="right",fill="y")
    path_view.configure(yscrollcommand=path_scroll.set);path_view.pack(fill="x",expand=True)
    status=tk.StringVar(value="Đang tìm trong tối đa 15 dự án đã mở/lưu gần đây…")
    status_label=ttk.Label(body,textvariable=status,wraplength=430,style="Muted.TLabel")
    status_label.pack(fill="x",pady=(0,8))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    box=tk.Listbox(area,exportselection=False,bg=palette["field"],fg=palette["text"],selectbackground=palette["selection"],
                   selectforeground=palette["text"],highlightthickness=0,activestyle="dotbox")
    scroll=ttk.Scrollbar(area,command=box.yview);scroll.pack(side="right",fill="y")
    box.configure(yscrollcommand=scroll.set);box.pack(fill="both",expand=True)
    body.bind("<Configure>",lambda e:status_label.configure(wraplength=max(200,e.width-12)))
    result=[];entries=();events=queue.Queue();cancel=threading.Event();timer=None
    def close(value=None):
        result.append(value);cancel.set()
        if timer is not None:window.after_cancel(timer)
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def selected():
        indices=box.curselection()
        return entries[indices[0]] if indices and indices[0]<len(entries) else None
    def update_selection(*_):
        entry=selected()
        path_view.configure(state="normal");path_view.delete("1.0","end")
        if entry:path_view.insert("1.0",str(entry.path))
        path_view.configure(state="disabled");path_view.yview_moveto(0)
        open_button.configure(state="normal" if entry else "disabled")
    def open_selected():
        entry=selected()
        if entry is not None:close(entry)
    browse_button=ttk.Button(actions,text="Chọn tệp khác…",command=lambda:close(""))
    browse_button.pack(side="left")
    ttk.Button(actions,text="Hủy",command=close).pack(side="right")
    open_button=ttk.Button(actions,text="Xem nhật ký",style="Primary.TButton",command=open_selected,state="disabled")
    open_button.pack(side="right",padx=6)
    box.bind("<<ListboxSelect>>",update_selection);box.bind("<Double-Button-1>",lambda _:open_selected())
    window.protocol("WM_DELETE_WINDOW",close);window.bind("<Escape>",lambda _:close())
    def finish(found,error=None):
        nonlocal entries
        if error is not None:
            status.set("Không đọc được lịch sử dự án. Chọn tệp nhật ký khác; lịch sử không đổi.")
            return
        entries,invalid,unavailable=found
        for entry in entries:
            box.insert("end",entry.path.parent.name+" · "+movie_recovery_candidate_label(entry))
        detail=(f"{len(entries)} nhật ký · theo lịch sử mở/lưu dự án (không phải thời điểm dựng)."
                if entries else "Không tìm thấy nhật ký trong lịch sử gần đây. Có thể chọn tệp khác.")
        if invalid or unavailable:detail+=f" Bỏ qua {invalid} nhật ký không đọc được và {unavailable} thư mục không truy cập được."
        detail+=" Chỉ xem nhật ký; chưa xác nhận MP4."
        status.set(detail)
        if entries:box.selection_set(0)
        update_selection()
    def poll():
        nonlocal timer
        timer=None
        try:found,error=events.get_nowait()
        except queue.Empty:timer=window.after(100,poll);return
        finish(found,error)
    def worker():
        try:events.put((recent_movie_recoveries(history,cancel),None))
        except Exception as error:events.put((None,error))
    if smoke:
        finish(recent_movie_recoveries(history,cancel))
        window.geometry("480x330");window.update_idletasks();window.update()
        if not all(w.winfo_ismapped() for w in (box,scroll,browse_button,open_button,status_label,path_view,path_scroll)):
            raise RuntimeError("Recent movie recovery controls clipped")
        if open_button.winfo_rooty()+open_button.winfo_height()>window.winfo_rooty()+window.winfo_height():
            raise RuntimeError("Recent movie recovery footer clipped")
        if entries:
            if path_view.get("1.0","end-1c")!=str(entries[0].path):raise RuntimeError("Recent journal path missing")
            open_button.invoke()
        else:
            if not open_button.instate(["disabled"]):raise RuntimeError("Missing recovery cannot be selected")
            browse_button.invoke()
    else:
        threading.Thread(target=worker,daemon=True).start();poll();parent.wait_window(window)
    return result[0] if result else None


def open_recent_movie_recovery(parent,palette,history,on_open_project=None,*,initialdir=None,on_resume_run=None):
    """Shared planner/editor entry: discovery or manual browse, no automatic open."""
    from tkinter import filedialog,messagebox
    from pathlib import Path
    from comfy_bridge import (MovieRecoveryCandidate,reopen_recent_movie_recovery,load_movie_recovery,
                              load_movie_run,MOVIE_RUN_NAME,load_movie_repair_receipt,review_movie_repair_receipt)
    choice=choose_recent_movie_recovery(parent,palette,history)
    if choice is None:return False
    try:
        if isinstance(choice,MovieRecoveryCandidate):
            value=reopen_recent_movie_recovery(choice);kind=choice.kind
        elif choice=="":
            path=filedialog.askopenfilename(parent=parent,title="Chọn nhật ký phục hồi dựng phim đã lưu",
                initialdir=initialdir,filetypes=[("Nhật ký phục hồi dựng phim","*.crecovery.json"),("Hồ sơ bản sửa","*.crepair.json")])
            if not path:return False
            if Path(path).name.endswith(".crepair.json"):
                value=load_movie_repair_receipt(path);kind="repair"
            else:
                kind="run" if Path(path).name==MOVIE_RUN_NAME else "interrupted"
                value=load_movie_run(path) if kind=="run" else load_movie_recovery(path)
        else:raise ValueError("Chưa chọn nhật ký hợp lệ.")
    except (OSError,ValueError,TypeError) as error:
        messagebox.showwarning("Không mở được nhật ký hậu kỳ",str(error),parent=parent);return False
    if kind=="repair":
        if not messagebox.askyesno("Đối chiếu hồ sơ bản sửa",
            str(value.path)+"\nĐối chiếu SHA-256 của hai dự án và dấu lấy mẫu nguồn hiện tại. Chỉ đọc; không chạy AI, kiểm tra FFmpeg mới, mở dự án hoặc xuất phim. Kết quả ghi nhận là lịch sử. Tiếp tục?",parent=parent):return False
        open_quality(parent,palette,lambda cancel:review_movie_repair_receipt(value,cancel),
                     title="Hồ sơ bản sửa đã lưu (lịch sử)",allow_lessons=False)
        return False
    if kind=="run":return open_movie_run_recovery(parent,palette,value,on_open_project,**({"on_resume_run":on_resume_run} if on_resume_run is not None else {}))
    return open_movie_recovery(parent,palette,value,on_open_project)

def open_production_progress(parent,palette,workspace,*,folder=None,receipt=None,model_selected=False,local_confirmed=False,on_action=None,smoke=False,smoke_dispatch=False,draft_hint=None,export_linked_draft=False,finish_movie=False):
    """Show an ephemeral snapshot; only an explicit click opens the next existing workflow."""
    from tkinter import filedialog
    from quality_check import production_progress,production_progress_text,PROGRESS_ACTIONS,progress_next_action
    window=tk.Toplevel(parent);window.title("Hoàn thiện phim" if finish_movie else "Tiến độ sản xuất phim")
    window.geometry("660x480");window.minsize(480,350);window.configure(bg=palette["bg"])
    window.transient(parent);previous=parent.grab_current()
    if not smoke:window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    top=ttk.Frame(body);top.pack(fill="x",pady=(0,5))
    source_text=tk.StringVar()
    source_label=ttk.Label(top,textvariable=source_text,style="Muted.TLabel",wraplength=365)
    source_label.pack(side="left",fill="x",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x",pady=(8,0))
    area=ttk.Frame(body);area.pack(fill="both",expand=True)
    text=tk.Text(area,wrap="word",width=1,bg=palette["field"],fg=palette["text"],font=("Segoe UI",11),padx=8,pady=8,borderwidth=0)
    bar=ttk.Scrollbar(area,command=text.yview);text.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
    cancel=threading.Event();events=queue.Queue();timer=None;report=None;running=False
    def display(value):
        text.configure(state="normal");text.delete("1.0","end");text.insert("1.0",value);text.configure(state="disabled")
        text.yview_moveto(0)
    def close():
        cancel.set()
        if timer is not None:window.after_cancel(timer)
        window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def choose_folder():
        nonlocal folder
        if running:return
        selected=filedialog.askdirectory(parent=window,title="Chọn thư mục clip đánh số",
                                         initialdir=str(folder) if folder else None)
        if selected:folder=selected;refresh()
    def next_step():
        if report is None or running:return
        action=progress_next_action(report,export_linked_draft=export_linked_draft,finish_movie=finish_movie)
        if action=="scan":choose_folder();return
        if action=="draft-export-unavailable":return
        if on_action is not None:
            current_folder=folder
            hint_key={"batch-recover":"batch_hint","job-recover":"job_hint"}.get(action)
            action_hint=(report.get("recovery") or {}).get(hint_key) if hint_key else None
            if action in ("draft-resume","draft-export"):
                # Bind the click to the exact hint shown by this scan, not whatever
                # draft might be associated with the planner when it is dispatched.
                action_hint=report.get("draft_hint")
                if action_hint is None:return
            close()
            if action_hint is not None:on_action(action,current_folder,action_hint)
            else:on_action(action,current_folder)
    scan_button=ttk.Button(top,text="Chọn thư mục",command=choose_folder);scan_button.pack(side="right")
    def open_recovery():
        if on_action is None:return
        close();on_action("movie-run-recovery",None)
    recovery_row=ttk.Frame(body);recovery_row.pack(fill="x",before=area,pady=(0,5))
    recovery_button=ttk.Button(recovery_row,text="Mở nhật ký hậu kỳ…",command=open_recovery,
        state="normal" if on_action is not None else "disabled")
    recovery_button.pack(side="left")
    reload_button=ttk.Button(footer,text="Quét lại",command=lambda:refresh());reload_button.pack(side="left")
    ttk.Button(footer,text="Tạm dừng" if finish_movie else "Đóng",command=close).pack(side="right")
    next_button=ttk.Button(footer,text="Bước tiếp theo",style="Primary.TButton",command=next_step,state="disabled")
    next_button.pack(side="right",padx=5)
    def finish(value,error=None):
        nonlocal report,running
        report=value;running=False
        scan_button.configure(state="normal");reload_button.configure(state="normal")
        if value is not None:
            display(production_progress_text(value,export_linked_draft=export_linked_draft,finish_movie=finish_movie))
            action=progress_next_action(value,export_linked_draft=export_linked_draft,finish_movie=finish_movie)
            next_button.configure(text=PROGRESS_ACTIONS[action],
                state="normal" if action!="draft-export-unavailable" and (action=="scan" or on_action is not None) else "disabled")
        else:
            display("Không hoàn tất kiểm tra: "+str(error));next_button.configure(state="disabled")
    def poll():
        nonlocal timer
        timer=None
        try:value,error=events.get_nowait()
        except queue.Empty:timer=window.after(100,poll);return
        finish(value,error)
    def refresh():
        nonlocal running,report
        if running:return
        running=True;report=None
        source_text.set("Thư mục clip: "+str(folder) if folder else "Chưa chọn thư mục clip.")
        scan_button.configure(state="disabled");reload_button.configure(state="disabled");next_button.configure(state="disabled")
        display("Đang kiểm tra dữ liệu kế hoạch…")
        selected_folder=folder
        def worker():
            try:events.put((production_progress(workspace,folder=selected_folder,receipt=receipt,model_selected=model_selected,local_confirmed=local_confirmed,cancelled=cancel,draft_hint=draft_hint),None))
            except Exception as error:events.put((None,error))
        threading.Thread(target=worker,daemon=True).start();poll()
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        source_text.set("Kiểm thử giao diện")
        finish(production_progress(workspace,folder=folder,receipt=receipt,model_selected=model_selected,local_confirmed=local_confirmed,draft_hint=draft_hint))
        window.geometry("480x350");window.update_idletasks();window.update()
        if not scan_button.winfo_ismapped() or not recovery_button.winfo_ismapped() or not next_button.winfo_ismapped() or "Bước tiếp theo đề xuất" not in text.get("1.0","end-1c"):
            raise RuntimeError("Production progress actions or report missing")
        if next_button.winfo_rooty()+next_button.winfo_height()>window.winfo_rooty()+window.winfo_height():
            raise RuntimeError("Next production action clipped")
        if str(next_button.cget("text"))!=PROGRESS_ACTIONS[progress_next_action(report,export_linked_draft=export_linked_draft,finish_movie=finish_movie)]:
            raise RuntimeError("Next action label does not match the reported route")
        if smoke_dispatch and progress_next_action(report,export_linked_draft=export_linked_draft,finish_movie=finish_movie) not in ("scan","draft-export-unavailable"):
            next_button.invoke();return
        close();return
    refresh()
