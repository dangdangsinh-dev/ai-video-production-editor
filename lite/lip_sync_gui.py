"""Small optional lip-sync dialog; engine is installed separately by the user."""
from pathlib import Path
import queue
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from lip_sync_bridge import run_lip_sync,check_lip_sync_setup,suggest_python,available_ram_mib,seal_lip_sync_result,verify_lip_sync_result,checked_lip_sync_window
from creative_studio_lite import open_local_video


def run_selected_lip_sync(*, video, voice, repo, python, output_parent, progress, cancelled,input_guard=None,
                          speech_delay_ms=0,speech_tail_ms=0):
    """Use named fields from the dialog; its visual order differs from the bridge."""
    delay,tail=checked_lip_sync_window(speech_delay_ms,speech_tail_ms)
    if input_guard is not None:input_guard()
    check_lip_sync_setup(python=python, repo=repo, cancelled=cancelled)
    if input_guard is not None:input_guard()
    options={"speech_delay_ms":delay,"speech_tail_ms":tail} if delay or tail else {}
    return run_lip_sync(video=video, voice=voice, python=python, repo=repo,
                        output_parent=output_parent, progress=progress, cancelled=cancelled,**options)


def open_lip_sync(parent, *, video="", voice="", settings=None, smoke=False,input_guard=None,on_import=None,
                  speech_delay_ms=0,speech_tail_ms=0):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    if input_guard is not None and (not callable(input_guard) or not video or not voice):
        raise ValueError("Chọn clip và bản thu theo cảnh đã kiểm tra.")
    if on_import is not None and (input_guard is None or not callable(on_import)):
        raise ValueError("Chỉ nhập kết quả của cảnh đã khóa.")
    delay,tail=checked_lip_sync_window(speech_delay_ms,speech_tail_ms)
    if (delay or tail) and input_guard is None:
        raise ValueError("Chỉ dùng mờ chồng với cảnh đã khóa.")
    window=tk.Toplevel(parent)
    window.title("Khẩu hình AI · CPU thử nghiệm")
    window.geometry("600x575" if on_import else "600x540")
    window.minsize(500,530 if on_import else 500)
    window.transient(parent)
    previous=parent.grab_current()
    window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    settings = settings if settings is not None else {}
    values=[tk.StringVar(master=window,value=v) for v in
            (str(video),str(voice),settings.get("repo",""),settings.get("python",""),settings.get("output_parent",""))]
    notice=tk.StringVar(master=window,value="Clip và bản thu đã khóa theo cảnh. Chưa chạy CPU." if input_guard else "Cần cài riêng FaceFusion CPU. Không gọi dịch vụ trả phí.")
    controls=[];locked_controls=[]
    for i,(label,kind,types) in enumerate((
        ("Clip (tối đa 8 giây)","file",[("Video","*.mp4 *.mov *.mkv *.webm *.avi")]),
        ("Bản giọng đọc","file",[("Âm thanh","*.wav *.mp3 *.m4a *.aac *.flac *.ogg")]),
        ("Thư mục FaceFusion","dir",None),
        ("Python của FaceFusion","file",[("Python","python*"),("Tất cả","*")]),
        ("Thư mục kết quả","dir",None))):
        row=ttk.Frame(body);row.pack(fill="x",pady=4)
        ttk.Label(row,text=label,width=23).pack(side="left")
        entry=ttk.Entry(row,textvariable=values[i]);entry.pack(side="left",fill="x",expand=True)
        def pick(i=i,kind=kind,types=types):
            path=filedialog.askdirectory(parent=window) if kind=="dir" else filedialog.askopenfilename(parent=window,filetypes=types)
            if path:
                values[i].set(path)
                if i==2:
                    suggested=suggest_python(path)
                    values[3].set(str(suggested) if suggested else "")
        button=ttk.Button(row,text="Chọn",command=pick);button.pack(side="right",padx=(4,0))
        controls.extend((entry,button))
        if input_guard is not None and i<2:
            locked_controls.extend((entry,button));entry.configure(state="disabled");button.configure(state="disabled")

    ttk.Label(body,text="Chỉ dùng một khuôn mặt rõ. Thử CPU 1 luồng, video tối đa 720 px cạnh dài. "
            +(f"Chừa {delay} ms đầu / {tail} ms cuối theo mờ chồng. " if delay or tail else "")+
            "Tắt ứng dụng không cần thiết để giải phóng RAM. Lần đầu FaceFusion có thể tải mô hình.",
            style="Muted.TLabel",wraplength=490).pack(anchor="w",pady=8)
    setup_row=ttk.Frame(body);setup_row.pack(fill="x",pady=(0,4))
    def check_setup():
        nonlocal worker
        if active:return
        python,repo=values[3].get().strip(),values[2].get().strip()
        if not python or not repo:
            messagebox.showwarning("Thiếu cài đặt","Chọn thư mục FaceFusion và Python trước.",parent=window);return
        cancel.clear();busy(True);notice.set("Đang kiểm tra Python CPU và CLI…")
        def task():
            try:events.put(("checked",check_lip_sync_setup(python=python,repo=repo,cancelled=cancel)))
            except Exception as error:events.put(("error",str(error)))
        worker=threading.Thread(target=task,daemon=True);worker.start()
    setup_button=ttk.Button(setup_row,text="Kiểm tra cài đặt",command=check_setup);setup_button.pack(side="left")
    guide_button=ttk.Button(setup_row,text="Hướng dẫn cài FaceFusion",command=lambda:webbrowser.open("https://docs.facefusion.io/installation"));guide_button.pack(side="left",padx=6)
    controls.extend((setup_button,guide_button))
    result=None;sealed=None;viewed=False;compared=False;imported=False
    worker=None
    cancel=threading.Event()
    events=queue.Queue()
    active=False
    def open_result():
        nonlocal viewed
        if result:
            try:
                if sealed is not None:verify_lip_sync_result(sealed)
                open_local_video(result.review)
                viewed=True;busy(False)
                notice.set(result.assessment.status)
            except Exception as error:messagebox.showerror("Không mở được",str(error),parent=window)
    def open_comparison():
        nonlocal compared
        if result:
            try:
                if sealed is not None:verify_lip_sync_result(sealed)
                open_local_video(result.comparison)
                compared=True;busy(False);notice.set(result.assessment.status)
            except Exception as error:messagebox.showerror("Không mở được",str(error),parent=window)
    def apply_result():
        nonlocal imported
        if active or not viewed or not compared or imported or sealed is None or on_import is None or not result.assessment.can_import:return
        busy(True)
        try:
            if on_import(window,sealed):
                imported=True;notice.set("Đã nhập bản dựng vào cảnh; clip cũ đã sao lưu. Cần duyệt lại.")
        except Exception as error:messagebox.showwarning("Chưa nhập khẩu hình",str(error),parent=window)
        finally:busy(False)
    def open_folder():
        if result:
            try:
                if os.name=="nt":os.startfile(str(result.folder))
                elif sys.platform=="darwin":subprocess.Popen(["open",str(result.folder)],shell=False)
                elif shutil.which("xdg-open"):subprocess.Popen(["xdg-open",str(result.folder)],shell=False)
            except OSError as error:messagebox.showerror("Không mở được",str(error),parent=window)
    def busy(value):
        nonlocal active
        active=value
        for item in controls:item.configure(state="disabled" if value or item in locked_controls else "normal")
        start.configure(state="disabled" if value else "normal")
        stop.configure(state="normal" if value else "disabled")
        play.configure(state="normal" if result and not value else "disabled")
        compare_button.configure(state="normal" if result and not value else "disabled")
        folder_button.configure(state="normal" if result and not value else "disabled")
        if import_button is not None:import_button.configure(state="normal" if sealed and viewed and compared and result.assessment.can_import and not imported and not value else "disabled")
    def begin():
        nonlocal worker,result,sealed,viewed,compared,imported
        if active:return
        fields=dict(zip(("video","voice","repo","python","output_parent"),
                        (v.get().strip() for v in values)))
        if not all(fields.values()):
            messagebox.showwarning("Thiếu dữ liệu","Chọn đủ clip, giọng đọc, FaceFusion, Python và thư mục kết quả.",parent=window);return
        if input_guard is not None and (fields["video"]!=str(video) or fields["voice"]!=str(voice)):
            messagebox.showwarning("Nguồn đã đổi","Mở lại khẩu hình từ cảnh cần xử lý.",parent=window);return
        ram=available_ram_mib()
        warning=(f" RAM khả dụng chỉ {ram/1024:.1f} GB. Nên đóng bớt ứng dụng trước khi tiếp tục." if ram is not None and ram<3072 else "")
        if not messagebox.askyesno("Chạy thử CPU",
            "Chạy FaceFusion cài riêng trên máy (không tự cài đặt). Có thể cần tải mô hình, xử lý lâu hoặc không thành công. "
            "Chỉ dùng video/giọng được phép sử dụng; bản thử chưa xác nhận quyền thương mại."+warning+" Tiếp tục?",parent=window):return
        if tuple(fields.values())!=tuple(v.get().strip() for v in values):
            messagebox.showwarning("Thiết lập đã đổi","Kiểm tra lại trường nhập và xác nhận.",parent=window);return
        if input_guard is not None:
            try:input_guard()
            except Exception as error:messagebox.showwarning("Nguồn cảnh đã đổi",str(error),parent=window);return
        result=None;sealed=None;viewed=False;compared=False;imported=False
        cancel.clear();busy(True)
        notice.set("Đang kiểm tra dữ liệu…")
        def task():
            try:
                value=run_selected_lip_sync(**fields,
                    progress=lambda s:events.put(("status",s)),cancelled=cancel,input_guard=input_guard,
                    speech_delay_ms=delay,speech_tail_ms=tail)
                if on_import is not None:
                    input_guard()
                    evidence=seal_lip_sync_result(value,cancel)
                    input_guard()
                    events.put(("sealed",evidence))
                else:events.put(("done",value))
            except Exception as error:events.put(("error",str(error)))
        worker=threading.Thread(target=task,daemon=True);worker.start()
    buttons=ttk.Frame(body);buttons.pack(fill="x",pady=4)
    start=ttk.Button(buttons,text="Chạy thử CPU",style="Primary.TButton",command=begin);start.pack(side="left")
    stop=ttk.Button(buttons,text="Dừng",state="disabled",command=cancel.set);stop.pack(side="left",padx=4)
    play=ttk.Button(buttons,text="Xem kết quả",command=open_result,state="disabled");play.pack(side="left",padx=4)
    folder_button=ttk.Button(buttons,text="Mở thư mục",command=open_folder,state="disabled");folder_button.pack(side="left")
    compare_row=ttk.Frame(body);compare_row.pack(fill="x",pady=(4,0))
    compare_button=ttk.Button(compare_row,text="So sánh gốc / kết quả",command=open_comparison,state="disabled");compare_button.pack(side="left")
    import_button=None
    if on_import is not None:
        import_button=ttk.Button(compare_row,text="Dùng bản dựng cho cảnh…",command=apply_result,state="disabled")
        import_button.pack(side="left",padx=4)
    ttk.Label(body,textvariable=notice,style="Muted.TLabel",wraplength=490).pack(anchor="w",pady=4)
    ttk.Label(body,text="Đối chiếu: trái là gốc, phải là kết quả. Kiểm tra khung có năng lượng âm thanh, không nhận dạng tiếng nói hay chứng minh khớp môi. Bản dựng giữ tiếng gốc; xem cả hai bản trước khi nhập.",
              wraplength=490).pack(anchor="w")
    poll_id=None
    def poll():
        nonlocal result,sealed,poll_id
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=="status":notice.set(value)
                elif kind=="checked":
                    notice.set(value.status);busy(False)
                elif kind=="sealed":
                    sealed=value;result=value.result;notice.set(result.assessment.status);busy(False)
                elif kind=="done":
                    result=value;notice.set(result.assessment.status);busy(False)
                else:
                    notice.set("Không hoàn thành.");busy(False)
                    messagebox.showerror("Khẩu hình AI",value,parent=window)
        except queue.Empty:pass
        poll_id=window.after(100,poll)
    def cleanup(event=None):
        nonlocal poll_id
        if event is not None and event.widget is not window:return
        cancel.set()
        if poll_id is not None:
            try:window.after_cancel(poll_id)
            except tk.TclError:pass
            poll_id=None
    window.bind("<Destroy>",cleanup,add="+")
    def close():
        if active:
            cancel.set();notice.set("Đang dừng. Đợi xử lý kết thúc trước khi đóng.");return
        cleanup()
        if not smoke:
            settings.update(zip(("repo","python","output_parent"),
                                (v.get().strip() for v in values[2:])))
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    if smoke:
        window.update_idletasks()
        window.update()
        if not play.instate(["disabled"]) or not folder_button.instate(["disabled"]) or not setup_button.winfo_ismapped() or (import_button is not None and not import_button.instate(["disabled"])):
            raise RuntimeError("Lip-sync result actions must wait for output")
        if input_guard is not None:
            busy(True);busy(False)
            if len(locked_controls)!=4 or not all(item.instate(["disabled"]) for item in locked_controls):
                raise RuntimeError("Scene lip-sync inputs must remain locked")
        if import_button is not None:
            from unittest.mock import patch
            from lip_sync_bridge import LipSyncResult,SealedLipSyncResult,LipSyncAssessment
            result=LipSyncResult(Path.cwd(),Path.cwd()/"Xem-thu-khau-hinh.mp4",Path.cwd()/"Canh-da-chinh.mp4",
                comparison=Path.cwd()/"So-sanh-khau-hinh.mp4",assessment=LipSyncAssessment(15,15,1,10,10))
            sealed=SealedLipSyncResult(result,"a"*64,"b"*64);busy(False)
            if not import_button.instate(["disabled"]):raise RuntimeError("Import enabled before preview")
            with patch(__name__+".verify_lip_sync_result"),patch(__name__+".open_local_video") as playback:
                play.invoke();playback.assert_called_once_with(result.review)
                if not import_button.instate(["disabled"]):raise RuntimeError("Import enabled before comparison")
                compare_button.invoke();playback.assert_called_with(result.comparison)
            if import_button.instate(["disabled"]):raise RuntimeError("Reviewed result cannot be imported")
            from dataclasses import replace
            changed_result,changed_seal=result,sealed
            result=replace(result,assessment=LipSyncAssessment(15,5,1,10,0));sealed=replace(sealed,result=result);busy(False)
            if not import_button.instate(["disabled"]):raise RuntimeError("Result changed only outside the active audio can be imported")
            result,sealed=changed_result,changed_seal;busy(False)
            import_button.invoke()
            if not imported or not import_button.instate(["disabled"]):raise RuntimeError("Imported result could be applied twice")
        close();return
    window.protocol("WM_DELETE_WINDOW",close)
    poll_id=window.after(100,poll)
    return window
