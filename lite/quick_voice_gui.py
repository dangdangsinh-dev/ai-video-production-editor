"""Quick dialogue workbench: source audio first, advanced editing on demand."""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import queue
import os
import sys
import importlib.util
import tempfile
import threading
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import quick_voice as q
from voice_bridge_gui import open_saved_audio

def open_quick_voice(parent,*,initial_video=None,smoke=False):
    previous=parent.grab_current()
    win=tk.Toplevel(parent);win.title("Creative Studio · Thay giọng thoại nhanh")
    win.geometry("1050x650");win.minsize(720,520);win.transient(parent);win.grab_set()
    temp=tempfile.TemporaryDirectory(prefix="creative-quick-")
    work=Path(temp.name);info=None;turns=();speech=background=None;seed=None;last=None;analysis_python=None;asr_python=None;auto_stems=False
    busy=False;cancel=threading.Event();events=queue.Queue();timer=None;controls=[]
    source=tk.StringVar(master=win,value="Chọn video có lời thoại từ Flow / Muse.")
    status=tk.StringVar(master=win,value="Trích xuất âm thanh hoặc nạp phụ đề; giữ nguyên video nguồn.")
    stems=tk.StringVar(master=win,value="Chưa tách nền — chỉ sửa giọng khi đã xác nhận audio thuần lời thoại.")
    clean=tk.BooleanVar(master=win,value=False);subtitles=tk.BooleanVar(master=win,value=True)
    auto_duck=tk.BooleanVar(master=win,value=True);base_volume=tk.DoubleVar(master=win,value=100.);duck_amount=tk.DoubleVar(master=win,value=8.)
    root=ttk.Frame(win,padding=12);root.pack(fill="both",expand=True)
    footer=ttk.Frame(root);footer.pack(side="bottom",fill="x")
    ttk.Label(footer,textvariable=status,wraplength=680,style="Muted.TLabel").pack(anchor="w",pady=4)
    action=ttk.Frame(footer);action.pack(fill="x")
    def button(row,text,fn,primary=False):
        w=ttk.Button(row,text=text,command=fn,**({"style":"Primary.TButton"} if primary else {}))
        w.pack(side="left",padx=(0,5));controls.append(w);return w
    export_btn=button(action,"Xuất video mới",lambda:export(),True)
    play_btn=button(action,"Mở video đã xuất",lambda:play())
    stop=ttk.Button(action,text="Dừng",command=cancel.set,state="disabled");stop.pack(side="left")
    close_btn=ttk.Button(action,text="Đóng",command=lambda:close());close_btn.pack(side="right")
    ttk.Label(root,text="Thay giọng thoại nhanh",style="Section.TLabel").pack(anchor="w")
    bar=ttk.Frame(root);bar.pack(fill="x",pady=5)
    button(bar,"Chọn video…",lambda:choose())
    button(bar,"Trích WAV gốc…",lambda:extract())
    listen_btn=button(bar,"Nghe âm thanh gốc",lambda:listen())
    ttk.Label(root,textvariable=source,style="Muted.TLabel").pack(anchor="w")
    bar=ttk.Frame(root);bar.pack(fill="x",pady=5)
    button(bar,"Phân tích nhanh…",lambda:analyze(),True)
    button(bar,"Nạp SRT…",lambda:load_srt())
    button(bar,"Nhận dạng lời…",lambda:recognize())
    button(bar,"Thêm đoạn…",lambda:edit(None))
    button(bar,"Sửa đoạn / giọng…",lambda:edit(selected()))
    button(bar,"Xóa đoạn",lambda:remove())
    bar=ttk.Frame(root);bar.pack(fill="x",pady=4)
    button(bar,"Chọn stem thoại + nền…",lambda:pick_stems())
    button(bar,"Tách nền Demucs…",lambda:demucs())
    button(bar,"Cấu hình Seed-VC…",lambda:pick_seed())
    button(bar,"Bỏ stem",lambda:clear_stems())
    checkrow=ttk.Frame(root);checkrow.pack(fill="x")
    button(checkrow,"Nghe stem thoại",lambda:listen_stem(speech))
    button(checkrow,"Nghe tiếng nền",lambda:listen_stem(background))
    button(checkrow,"Nghe đoạn đang chọn",lambda:listen_turn())
    ttk.Label(root,textvariable=stems,style="Muted.TLabel",wraplength=700).pack(anchor="w")
    mixrow=ttk.Frame(root);mixrow.pack(fill="x",pady=2)
    duck_check=ttk.Checkbutton(mixrow,text="Tự giảm nền khi nói",variable=auto_duck,command=lambda:update())
    duck_check.pack(side="left",padx=(0,8))
    def mixslider(label,var,lo,hi,unit):
        cell=ttk.Frame(mixrow);cell.pack(side="left",fill="x",expand=True,padx=3)
        val=tk.StringVar(master=win,value=f"{var.get():.0f}{unit}")
        ttk.Label(cell,text=label).pack(side="left")
        ttk.Label(cell,textvariable=val,width=6).pack(side="right")
        w=ttk.Scale(cell,from_=lo,to=hi,variable=var,command=lambda x:val.set(f"{float(x):.0f}{unit}"))
        w.pack(side="left",fill="x",expand=True);return w
    base_slider=mixslider("Nền bình thường",base_volume,0,150,"%")
    duck_slider=mixslider("Giảm khi nói",duck_amount,0,18," dB")
    cb=ttk.Checkbutton(root,text="Xác nhận audio gốc chỉ có lời thoại (không có nền cần giữ)",variable=clean)
    cb.pack(anchor="w",pady=3);controls.append(cb)
    ttk.Checkbutton(footer,text="Xuất SRT theo đoạn (tệp riêng)",variable=subtitles).pack(anchor="w",pady=3)
    table=ttk.Frame(root);table.pack(fill="both",expand=True)
    keys=("n","speaker","start","end","text","action","effect")
    tree=ttk.Treeview(table,columns=keys,show="headings",selectmode="browse",height=6)
    for k,label,width in zip(keys,("STT","Nhân vật","Bắt đầu","Kết thúc","Lời thoại / phụ đề","Xử lý","Hiệu ứng"),(42,160,85,85,250,155,100)):
        tree.heading(k,text=label);tree.column(k,width=width,minwidth=38,stretch=k=="text",anchor="w")
    sy=ttk.Scrollbar(table,orient="vertical",command=tree.yview);sx=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
    tree.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew")
    table.columnconfigure(0,weight=1);table.rowconfigure(0,weight=1)
    tree.bind("<Double-1>",lambda _e:edit(selected()))
    def warn(e):messagebox.showwarning("Thay giọng thoại",str(e),parent=win)
    def selected():
        rows=tree.selection();return int(rows[0]) if rows else None
    def refresh():
        i=selected()
        for row in tree.get_children():tree.delete(row)
        for n,t in enumerate(turns):
            tree.insert("","end",iid=str(n),values=(n+1,t.speaker or "Chưa gán",f"{t.start_ms/1000:.3f}s",f"{t.end_ms/1000:.3f}s",t.text,q.ACTIONS[t.action],q.EFFECTS[t.effect]))
        if turns:tree.selection_set(str(min(i or 0,len(turns)-1)))
        update()
    def update():
        for w in controls:w.configure(state="disabled" if busy else "normal")
        export_btn.configure(state="normal" if not busy and info and turns else "disabled")
        play_btn.configure(state="normal" if not busy and last else "disabled")
        listen_btn.configure(state="normal" if not busy and info else "disabled")
        stop.configure(state="normal" if busy else "disabled")
        mix_enabled=not busy and speech is not None and background is not None
        duck_check.configure(state="normal" if mix_enabled else "disabled")
        base_slider.configure(state="normal" if mix_enabled else "disabled")
        duck_slider.configure(state="normal" if mix_enabled and auto_duck.get() else "disabled")
    def launch(kind,fn):
        nonlocal busy
        if busy:return
        busy=True;cancel.clear();status.set("Đang "+kind+"…");update()
        def run():
            try:events.put(("done",kind,fn()))
            except Exception as e:events.put(("error",kind,str(e)))
        threading.Thread(target=run,daemon=True).start()
    def poll():
        nonlocal timer,busy,info,turns,speech,background,last,auto_stems,analysis_python,asr_python
        try:
            while True:
                typ,kind,value=events.get_nowait()
                if typ=="progress":status.set(value);continue
                busy=False
                if typ=="error":
                    status.set("Không hoàn thành.")
                    if kind=="phân tích nhanh":analysis_python=None
                    if kind in ("nhận dạng","điền lời"):asr_python=None
                    warn(value)
                elif kind=="phân tích video":
                    info=value;turns=(q.Turn(0,info.frames//48,"",""),);speech=background=last=None;clean.set(False);auto_stems=False
                    source.set(f"{info.path.name} · {info.seconds:.3f}s · {info.width}×{info.height}")
                    stems.set("Chưa tách nền — chỉ sửa giọng nếu audio thuần lời thoại.");status.set("Đã mở clip. Nạp SRT hoặc sửa mốc đoạn.")
                elif kind=="trích âm thanh":status.set("Đã lưu WAV gốc: "+value.name)
                elif kind in ("nghe audio","nghe đoạn"):
                    try:open_saved_audio(value);status.set("Đã mở WAV trích xuất.")
                    except Exception as e:warn(e)
                elif kind=="nhận dạng":
                    turns=value;last=None;status.set("Whisper đã tạo văn bản và mốc. Kiểm tra lời nhận dạng và nhóm âm vực.")
                elif kind=="điền lời":
                    count=sum(not old.text.strip() and bool(new.text.strip()) for old,new in zip(turns,value))
                    turns=value;last=None
                    status.set(f"Đã điền {count} đoạn; còn {sum(not t.text.strip() for t in turns)} đoạn trống. Giữ nguyên mốc, tên và hiệu ứng. Kiểm tra nội dung.")
                elif kind=="phân tích nhanh":
                    turns=value.turns;speech=value.speech;background=value.background;last=None;auto_stems=True;clean.set(False)
                    groups=len({t.speaker for t in turns if t.speaker})
                    stems.set("Đã tách thử bằng phân tích nhẹ · nghe thoại/nền trước khi dùng.")
                    status.set(f"{len(turns)} đoạn ứng viên · {groups} nhóm âm vực gợi ý. Chưa nhận diện nhân vật; nghe từng đoạn và gán tên.")
                elif kind=="tách nền":
                    auto_stems=False;last=None;clean.set(False)
                    speech,background=value;stems.set(f"Đã tách: {speech.name} + {background.name} · cần nghe kiểm tra độ sạch.")
                    status.set("Đã tách âm thanh bằng Demucs. Hãy kiểm tra chất lượng.")
                elif kind=="xuất video":
                    last=value;status.set(f"Đã xuất {last.movie.name} · {last.changed} đoạn xử lý · giữ luồng hình ảnh.")
                refresh()
        except queue.Empty:pass
        timer=win.after(120,poll)
    def choose(path=None):
        if busy:return
        path=path or filedialog.askopenfilename(parent=win,filetypes=[("Video MP4/MOV","*.mp4 *.mov *.m4v")])
        if path:launch("phân tích video",lambda:q.inspect_clip(path))
    def ready():
        if not info or busy:warn("Chọn video và đợi phân tích trước.");return False
        return True
    def extract():
        if not ready():return
        path=filedialog.asksaveasfilename(parent=win,defaultextension=".wav",initialfile=info.path.stem+"-goc.wav",filetypes=[("WAV","*.wav")])
        if path:launch("trích âm thanh",lambda:q.extract_audio(info,path,cancel))
    def listen():
        if not ready():return
        folder=Path(tempfile.mkdtemp(dir=work));launch("nghe audio",lambda:q.extract_audio(info,folder/"original.wav",cancel))
    def analyze():
        nonlocal analysis_python
        if not ready():return
        if not 1<=info.seconds<=30:return warn("Phân tích nhẹ nhận clip 1–30 giây. Clip dài hơn dùng Whisper/Demucs hoặc SRT.")
        if speech is not None or len(turns)>1 or any(t.text or t.speaker or t.action!="keep" for t in turns):
            if not messagebox.askyesno("Phân tích lại","Phân tích mới sẽ thay bảng đoạn và stem hiện tại nếu thành công. Tiếp tục?",parent=win):return
        if analysis_python is None:
            if all(importlib.util.find_spec(n) is not None for n in ("numpy","scipy")):
                analysis_python=Path(sys.executable)
            else:
                start=""
                try:
                    from local_voice_source import load_settings,settings_path
                    start=load_settings(settings_path()).get("install","")
                except Exception:pass
                if not messagebox.askyesno("Môi trường phân tích","Python Video Studio chưa có NumPy/SciPy. Dùng môi trường .venv của Creative Studio Voice AI đã cài; không tải hay cài thêm. Chọn thư mục Voice AI?",parent=win):return
                folder=filedialog.askdirectory(parent=win,title="Chọn thư mục Creative-Studio-Voice-AI đã cài",initialdir=start or None)
                if not folder:return
                p=Path(folder)/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
                if not p.is_file():return warn("Không thấy Python trong .venv. Chọn thư mục gốc Voice AI đã cài.")
                analysis_python=p
        if not messagebox.askyesno("Phân tích nhẹ thử nghiệm","Phân tích năng lượng stereo và khoảng nghỉ, không nhận dạng lời hay danh tính. Chỉ phù hợp clip có giọng nổi bật ở giữa và nền tương đối ổn định. Kiểm tra stem và mốc trước khi sử dụng. Tiếp tục?",parent=win):return
        folder=Path(tempfile.mkdtemp(dir=work))
        launch("phân tích nhanh",lambda:q.analyze_quick(info,analysis_python,folder,cancel))
    def listen_turn():
        if not ready():return
        i=selected()
        if i is None:return warn("Chọn đoạn cần nghe.")
        turn=replace(turns[i],action="keep")
        folder=Path(tempfile.mkdtemp(dir=work))
        launch("nghe đoạn",lambda:q.extract_turn_audio(info,turn,folder,cancel,speech))
    def load_srt():
        nonlocal turns,last
        if not ready():return
        path=filedialog.askopenfilename(parent=win,filetypes=[("SRT","*.srt")])
        if not path:return
        try:rows=q.load_turns(path,info)
        except Exception as e:warn(e);return
        if messagebox.askyesno("Nạp phụ đề","Thay bảng đoạn hiện tại? Không thay đổi video hoặc SRT nguồn.",parent=win):
            turns=rows;last=None;refresh()
    def recognize():
        nonlocal asr_python
        if not ready():return
        meaningful=len(turns)>1 or any(t.speaker or t.text.strip() or t.action!="keep" or t.start_ms!=0 or t.end_ms!=info.frames//48 for t in turns)
        fill=False
        if meaningful:
            mode=messagebox.askyesnocancel("Nhận dạng lời thoại",
                "Có: điền lời vào các đoạn còn trống, giữ tên/mốc/hiệu ứng.\nKhông: tạo lại bảng bằng mốc Whisper (thay bảng hiện tại).\nHủy: giữ nguyên.",
                parent=win)
            if mode is None:return
            fill=mode
            if fill and not any(not t.text.strip() for t in turns):return warn("Bảng đã có lời ở mọi đoạn. Không ghi đè nội dung.")
            if not fill and not messagebox.askyesno("Thay bảng","Tạo mốc mới sẽ bỏ các chỉnh sửa hiện tại. Tiếp tục?",parent=win):return
        model=filedialog.askdirectory(parent=win,title="Chọn mô hình Whisper CTranslate2 đa ngôn ngữ đã tải")
        if not model:return
        try:
            from creative_studio_lite import checked_asr_model
            model=checked_asr_model(model)
        except Exception as e:return warn(e)
        if asr_python is None:
            if importlib.util.find_spec("faster_whisper") is not None:
                asr_python=Path(sys.executable)
            else:
                if not messagebox.askyesno("Python Whisper",
                    "Video Studio chưa có faster-whisper. Nếu đã cài ở môi trường Python khác, hãy chọn python.exe đáng tin cậy của môi trường đó. Không tự tải hay cài thêm. Tiếp tục?",parent=win):return
                chosen=filedialog.askopenfilename(parent=win,title="Chọn Python đã cài faster-whisper",filetypes=[("Python","*.exe *python*"),("Tất cả","*")])
                if not chosen:return
                asr_python=Path(chosen)
        use_stem=None
        if speech is not None:
            choice=messagebox.askyesnocancel("Nguồn nhận dạng",
                "Có: dùng stem lời thoại đã tách, giảm nhiễu nền.\nKhông: dùng âm thanh gốc.\nHủy: dừng.",parent=win)
            if choice is None:return
            if choice:use_stem=speech
        snapshot=turns;folder=Path(tempfile.mkdtemp(dir=work))
        launch("điền lời" if fill else "nhận dạng",lambda:q.recognize_quick(info,model,asr_python,folder,cancel,speech=use_stem,turns=snapshot,fill=fill))
    def pick_stems():
        nonlocal speech,background,last,auto_stems
        if not ready():return
        files=[("Âm thanh","*.wav *.mp3 *.m4a *.flac")]
        v=filedialog.askopenfilename(parent=win,title="Stem lời thoại đã tách, cùng mốc clip",filetypes=files)
        if not v:return
        b=filedialog.askopenfilename(parent=win,title="Stem tiếng nền đã loại lời thoại",filetypes=files)
        if not b:return
        if Path(v).resolve()==Path(b).resolve():warn("Hai stem phải khác nhau.");return
        if not messagebox.askyesno("Xác nhận stem","Hai stem phải được tách từ chính video này và cùng mốc thời gian. Nếu còn giọng gốc trong nền, bản mới có thể bị chồng tiếng. Tiếp tục?",parent=win):return
        speech,background=Path(v),Path(b);last=None;auto_stems=False;clean.set(False);stems.set(f"Thoại: {speech.name} · Nền: {background.name}");refresh()
    def listen_stem(path):
        if not path:return warn("Chưa có stem. Chọn hoặc tách thoại/nền trước.")
        try:open_saved_audio(path)
        except Exception as e:warn(e)
    def clear_stems():
        nonlocal speech,background,last,auto_stems
        speech=background=last=None;auto_stems=False;stems.set("Chưa tách nền.");refresh()
    def pick_seed():
        nonlocal seed
        script=filedialog.askopenfilename(parent=win,title="Chọn inference.py của Seed-VC đã cài",filetypes=[("Python","*.py")])
        if not script:return
        python=filedialog.askopenfilename(parent=win,title="Chọn python.exe trong môi trường Seed-VC",filetypes=[("Python","*.exe *python*"),("Tất cả","*")])
        if not python:return
        if Path(script).name!="inference.py":warn("Chọn inference.py (Seed-VC v1).");return
        if not messagebox.askyesno("Seed-VC thử nghiệm","Chỉ dùng mã nguồn đã cài và tin cậy. Mô hình phải được chuẩn bị trước; không bảo đảm chạy trên CPU hoặc giữ nguyên khẩu hình. Kết nối?",parent=win):return
        seed=q.SeedConfig(Path(script),Path(python));status.set("Đã chọn đường dẫn Seed-VC; chưa kiểm tra chạy mô hình.")
    def demucs():
        if not ready():return
        python=filedialog.askopenfilename(parent=win,title="Chọn Python môi trường Demucs đã cài",filetypes=[("Python","*.exe *python*"),("Tất cả","*")])
        if not python:return
        repo=filedialog.askdirectory(parent=win,title="Chọn thư mục model Demucs cục bộ (.th và cấu hình)")
        if not repo:return
        if not messagebox.askyesno("Tách nền thử nghiệm","Chỉ chọn môi trường và trọng số tin cậy. Chạy Demucs đã cài trên CPU với trọng số cục bộ; có thể mất vài phút và tách không sạch. Tiếp tục?",parent=win):return
        folder=Path(tempfile.mkdtemp(dir=work));launch("tách nền",lambda:q.separate_stems(info,python,repo,folder,cancel))
    def edit(index):
        nonlocal turns,last
        if not ready():return
        if index is None and len(turns)>=q.MAX_TURNS:return warn("Đã đủ 60 đoạn.")
        old=turns[index] if index is not None else q.Turn(0, min(1000,info.frames//48),"")
        child=tk.Toplevel(win);child.title("Sửa mốc và giọng thoại");child.geometry("650x625");child.transient(win);child.grab_set()
        body=ttk.Frame(child,padding=12);body.pack(fill="both",expand=True)
        endrow=ttk.Frame(body);endrow.pack(side="bottom",fill="x")
        def close_child():child.destroy();win.grab_set()
        name=tk.StringVar(value=old.speaker);a=tk.StringVar(value=str(old.start_ms/1000));b=tk.StringVar(value=str(old.end_ms/1000))
        act=tk.StringVar(value=q.ACTIONS[old.action]);effect=tk.StringVar(value=q.EFFECTS[old.effect]);pitch=tk.DoubleVar(value=old.pitch);vol=tk.DoubleVar(value=old.volume)
        replacement_path=old.replacement;reference_path=old.reference;permission=old.consent
        apply_all=tk.BooleanVar(master=child,value=False)
        files=tk.StringVar(value=f"Bản thu: {replacement_path.name if replacement_path else '—'} · Mẫu: {reference_path.name if reference_path else '—'}")
        row=ttk.Frame(body);row.pack(fill="x")
        for label,var in (("Nhân vật",name),("Bắt đầu (s)",a),("Kết thúc (s)",b)):
            cell=ttk.Frame(row);cell.pack(side="left",fill="x",expand=True,padx=3);ttk.Label(cell,text=label).pack(anchor="w");ttk.Entry(cell,textvariable=var,width=15).pack(fill="x")
        ttk.Label(body,text="Nội dung (chỉ sửa phụ đề nếu giữ audio; thay lời thật cần bản thu mới)").pack(anchor="w",pady=4)
        editor=tk.Text(body,height=4,wrap="word");editor.pack(fill="x");editor.insert("1.0",old.text)
        ttk.Label(body,text="Cách xử lý audio").pack(anchor="w",pady=3)
        ttk.Combobox(body,textvariable=act,values=list(q.ACTIONS.values()),state="readonly").pack(fill="x")
        ttk.Label(body,text="Hiệu ứng / biến đổi").pack(anchor="w",pady=3)
        ttk.Combobox(body,textvariable=effect,values=list(q.EFFECTS.values()),state="readonly").pack(fill="x")
        for label,var,lo,hi in (("Cao độ (bán âm)",pitch,-12,12),("Âm lượng (dB)",vol,-18,6)):
            row=ttk.Frame(body);row.pack(fill="x",pady=3)
            col=ttk.Frame(row);col.pack(side="left",fill="x",expand=True);ttk.Label(col,text=label).pack(anchor="w")
            value=tk.StringVar(value=f"{var.get():+.1f}")
            ttk.Label(row,textvariable=value,width=7).pack(side="right")
            ttk.Scale(col,from_=lo,to=hi,variable=var,command=lambda x,v=value:v.set(f"{float(x):+.1f}")).pack(fill="x")
        def labels():files.set(f"Bản thu: {replacement_path.name if replacement_path else '—'} · Mẫu: {reference_path.name if reference_path else '—'}")
        def pick_take():
            nonlocal replacement_path
            p=filedialog.askopenfilename(parent=child,filetypes=[("Âm thanh","*.wav *.mp3 *.m4a *.flac")])
            if p:replacement_path=Path(p);act.set(q.ACTIONS["replace"]);labels()
        def create_take():
            nonlocal replacement_path
            from local_voice_gui import open_local_voice
            try:budget=float(b.get().replace(",","."))-float(a.get().replace(",","."))
            except ValueError:return warn("Kiểm tra mốc thời gian.")
            if budget<=0:return warn("Mốc kết thúc phải sau bắt đầu.")
            def accept(path,text):
                nonlocal replacement_path
                replacement_path=Path(path);editor.delete("1.0","end");editor.insert("1.0",text);act.set(q.ACTIONS["replace"]);labels();return True
            try:open_local_voice(child,on_audio=accept,initial_text=editor.get("1.0","end-1c"),scene=True,scene_budget=budget)
            except Exception as ex:warn(ex)
        def pick_reference():
            nonlocal reference_path,permission
            p=filedialog.askopenfilename(parent=child,title="Chọn mẫu giọng được phép sử dụng",filetypes=[("Âm thanh","*.wav *.mp3 *.m4a *.flac")])
            if p and messagebox.askyesno("Quyền sử dụng","Bạn có quyền dùng mẫu giọng này để chuyển đổi lời thoại?",parent=child):
                reference_path=Path(p);permission=True;act.set(q.ACTIONS["seed"]);labels()
        row=ttk.Frame(body);row.pack(fill="x",pady=4)
        ttk.Button(row,text="Chọn bản thu",command=pick_take).pack(side="left",padx=3)
        ttk.Button(row,text="Tạo lời mới bằng Voice AI",command=create_take).pack(side="left",padx=3)
        ttk.Button(row,text="Chọn mẫu Seed-VC",command=pick_reference).pack(side="left",padx=3)
        ttk.Label(body,textvariable=files,wraplength=580,style="Muted.TLabel").pack(anchor="w")
        if index is not None and old.speaker and sum(t.speaker==old.speaker for t in turns)>1:
            ttk.Checkbutton(body,text="Áp tên + kiểu giọng cho mọi đoạn cùng nhóm",variable=apply_all).pack(anchor="w",pady=4)
            ttk.Label(body,text="Giữ nguyên nội dung/mốc. Bản thu riêng không sao chép.",style="Muted.TLabel").pack(anchor="w")
        def save():
            nonlocal turns,last
            try:
                start,finish=[round(float(v.get().replace(",","."))*1000) for v in (a,b)]
                action=next(k for k,v in q.ACTIONS.items() if v==act.get());fx=next(k for k,v in q.EFFECTS.items() if v==effect.get())
                if action=="keep" and (fx!="natural" or abs(pitch.get())>.01 or abs(vol.get())>.01):action="effect"
                line=q.Turn(start,finish,editor.get("1.0","end-1c").strip(),name.get().strip(),action,fx,pitch.get(),vol.get(),replacement_path,reference_path,permission)
                rows=list(turns)
                if index is None:rows.append(line)
                else:rows[index]=line
                if apply_all.get():turns=q.group_edit(turns,index,line,info)
                else:
                    rows.sort(key=lambda t:t.start_ms);turns=q.checked_turns(rows,info)
            except (ValueError,TypeError,OverflowError,StopIteration) as e:messagebox.showwarning("Đoạn thoại",str(e),parent=child);return
            last=None;refresh();close_child()
        ttk.Button(endrow,text="Lưu đoạn",style="Primary.TButton",command=save).pack(side="left")
        ttk.Button(endrow,text="Hủy",command=close_child).pack(side="right");child.protocol("WM_DELETE_WINDOW",close_child)
    def remove():
        nonlocal turns,last
        i=selected()
        if busy or i is None:return
        turns=tuple(t for j,t in enumerate(turns) if i!=j);last=None;refresh()
    def export():
        if not ready() or not turns:return
        output=filedialog.asksaveasfilename(parent=win,defaultextension=".mp4",initialfile=info.path.stem+"-giong-moi.mp4",filetypes=[("MP4","*.mp4")])
        if not output:return
        p=clean.get();rows=turns;sub=subtitles.get()
        if any(t.action!="keep" for t in rows) and not speech and not p:warn("Cần tách stem thoại/nền hoặc xác nhận clip thuần thoại.");return
        if any(t.action=="seed" for t in rows) and seed is None:warn("Cần cấu hình Seed-VC trước.");return
        base=round(base_volume.get()) if speech else 100
        reduction=round(duck_amount.get()) if speech and auto_duck.get() else 0
        if auto_stems and (any(t.action!="keep" for t in rows) or base!=100 or reduction):
            if not messagebox.askyesno("Kiểm tra tách thử","Đã nghe và kiểm tra stem thoại/nền, mốc đoạn và nhóm âm vực chưa? Phương pháp nhẹ có thể còn giọng gốc hoặc mất âm môi trường. Chỉ tiếp tục nếu bạn chấp nhận chất lượng.",parent=win):return
        launch("xuất video",lambda:q.render_quick(info,rows,output,clean_voice=p,speech=speech,background=background,seed=seed,export_srt=sub,cancelled=cancel,progress=lambda msg:events.put(("progress","",msg)),background_pct=base,duck_db=reduction))
    def play():
        if last:
            from creative_studio_lite import open_local_video
            try:open_local_video(last.movie)
            except Exception as e:warn(e)
    def close():
        nonlocal timer
        if busy:warn("Đợi xử lý hoặc bấm Dừng trước khi đóng.");return
        if timer is not None:win.after_cancel(timer);timer=None
        win.destroy()
        try:temp.cleanup()
        except OSError:pass # a media player may still have the WAV open
        if previous is not None and previous.winfo_exists():previous.grab_set()
    win.protocol("WM_DELETE_WINDOW",close);update()
    if smoke:
        win.update_idletasks();win.update()
        if not export_btn.instate(["disabled"]) or not export_btn.winfo_ismapped():raise RuntimeError("Nút xuất nhanh không đúng trạng thái.")
        close();return
    timer=win.after(120,poll)
    if initial_video:choose(initial_video)
    return win
