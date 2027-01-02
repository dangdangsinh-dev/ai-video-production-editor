"""Independent, local Voice AI dialog; no AL endpoint or model imports."""
from __future__ import annotations

import queue
import threading
from pathlib import Path

from voice_video_bridge import VoiceClient
from speech_clock import estimate_speech,clock_text
from local_voice_source import (CUES, MODES, settings_path, load_settings,
    remember_install, remember_character, choice, label_catalog, normalized_caption, render_take)
from vietnamese_voice_bridge import checked_character_name, character_voice_key
from voice_bridge_gui import open_saved_audio


def open_local_voice(parent,on_audio=None,*,initial_text="",scene=False,palette=None,character=None,smoke=False,scene_budget=None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    character=checked_character_name(character) if character else None
    if character and not scene:raise ValueError("Nhân vật chỉ dùng cho lời thoại cảnh.")
    if scene_budget is not None:
        from local_dialogue_source import numeric
        if not scene:raise ValueError("Chỉ dùng thời lượng cảnh khi lồng tiếng cảnh.")
        scene_budget=numeric(scene_budget,.001,3600,"Thời lượng cảnh")
    previous=parent.grab_current()
    win=tk.Toplevel(parent);win.title("Creative Studio Voice AI · "+("Lồng tiếng cảnh" if scene else "Lời thoại phim"))
    win.geometry("650x570");win.minsize(520,505);win.transient(parent);win.grab_set()
    path=settings_path();problem=""
    try:data={"version":1,"install":"","characters":{}} if smoke else load_settings(path)
    except (OSError,ValueError,TypeError) as error:
        data={"version":1,"install":"","characters":{}};problem=str(error)
    assigned=data["characters"].get(character_voice_key(character)) if character else None
    saved=assigned
    install=tk.StringVar(master=win,value=data["install"])
    mode=tk.StringVar(master=win,value=(saved or {}).get("mode","v3turbo"))
    voice=tk.StringVar(master=win);speed=tk.StringVar(master=win,value=str((saved or {}).get("speed",1.0)))
    fmt=tk.StringVar(master=win,value=(saved or {}).get("format","wav"))
    srt=tk.BooleanVar(master=win,value=True);consent=tk.BooleanVar(master=win,value=False)
    cue=tk.StringVar(master=win,value=CUES[0]);status=tk.StringVar(master=win,value="Chọn thư mục Voice AI đã cài; không cần mở ứng dụng Voice AI.")
    if problem:status.set("Không đọc được cấu hình; không ghi đè. "+problem[:150])
    busy=False;client=None;voices={};take=None;closed=False;poll_id=None;events=queue.Queue();traces=[]
    body=ttk.Frame(win,padding=14);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    ttk.Label(footer,textvariable=status,wraplength=485,style="Muted.TLabel").pack(anchor="w",pady=(4,4))
    buttons=ttk.Frame(footer);buttons.pack(fill="x")
    use_button=ttk.Button(buttons,text="Gán cho cảnh" if scene else "Dùng cho phim",style="Primary.TButton")
    if on_audio:use_button.pack(side="left")
    listen=ttk.Button(buttons,text="Nghe bản thu");listen.pack(side="left",padx=5)
    close_button=ttk.Button(buttons,text="Đóng");close_button.pack(side="right")
    ttk.Label(body,text="Voice AI nội bộ"+(" · "+character if character else ""),style="Section.TLabel").pack(anchor="w")
    ttk.Label(body,text="Thư mục có 2-MO-VOICE-AI.cmd và .venv",style="Muted.TLabel").pack(anchor="w",pady=(4,0))
    folder_row=ttk.Frame(body);folder_row.pack(fill="x",pady=(2,6))
    entry=ttk.Entry(folder_row,textvariable=install,state="readonly");entry.pack(side="left",fill="x",expand=True)
    choose=ttk.Button(folder_row,text="Chọn thư mục…");choose.pack(side="left",padx=5)
    connect=ttk.Button(folder_row,text="Lấy giọng");connect.pack(side="left")
    row=ttk.Frame(body);row.pack(fill="x",pady=(1,5))
    mode_box=ttk.Combobox(row,textvariable=mode,values=MODES,state="readonly",width=10);mode_box.pack(side="left")
    voice_box=ttk.Combobox(row,textvariable=voice,state="readonly",width=25);voice_box.pack(side="left",padx=5,fill="x",expand=True)
    save=ttk.Button(row,text="Lưu giọng vai")
    if character:save.pack(side="left")
    check=ttk.Checkbutton(body,text="Tôi có quyền sử dụng mẫu giọng cá nhân",variable=consent)
    check.pack(anchor="w")
    ttk.Label(body,text="Lời thoại (1 dòng, tối đa 160 ký tự)" if scene else "Lời thoại (tối đa 3000 ký tự)").pack(anchor="w",pady=(6,0))
    row=ttk.Frame(body);row.pack(fill="x",pady=(2,3))
    cue_box=ttk.Combobox(row,textvariable=cue,values=CUES,state="readonly",width=20);cue_box.pack(side="left")
    insert=ttk.Button(row,text="Chèn biểu cảm");insert.pack(side="left",padx=5)
    options=ttk.Frame(body);options.pack(side="bottom",fill="x",pady=6)
    ttk.Label(options,text="Tốc độ").pack(side="left")
    speed_box=ttk.Entry(options,textvariable=speed,width=6);speed_box.pack(side="left",padx=5)
    fmt_box=ttk.Combobox(options,textvariable=fmt,values=("wav","mp3"),state="readonly",width=6);fmt_box.pack(side="left",padx=3)
    srt_box=ttk.Checkbutton(options,text="Xuất SRT",variable=srt);srt_box.pack(side="left",padx=5)
    generate=ttk.Button(options,text="Tạo và lưu",style="Primary.TButton");generate.pack(side="right")
    speech_clock=tk.StringVar(master=win)
    ttk.Label(body,textvariable=speech_clock,style="Muted.TLabel",wraplength=485).pack(anchor="w",pady=(0,4))
    edit_area=ttk.Frame(body);edit_area.pack(fill="both",expand=True)
    editor=tk.Text(edit_area,height=5,width=1,wrap="word",font=("Segoe UI",11),padx=10,pady=6)
    if palette:editor.configure(bg=palette["field"],fg=palette["text"],insertbackground=palette["text"])
    scroll=ttk.Scrollbar(edit_area,orient="vertical",command=editor.yview);scroll.pack(side="right",fill="y")
    editor.configure(yscrollcommand=scroll.set);editor.pack(side="left",fill="both",expand=True)
    editor.insert("1.0",initial_text);editor.edit_modified(False)

    def update():
        try:
            if take:speech_clock.set(clock_text(take.seconds,scene_budget,measured=True))
            else:speech_clock.set(clock_text(estimate_speech(editor.get("1.0","end-1c"),float(speed.get())),scene_budget)+" · chưa tạo giọng")
        except (ValueError,TypeError):speech_clock.set("Ước tính: kiểm tra tốc độ và lời thoại.")
        valid=client is not None and voice.get() in voices and not busy
        personal=valid and voices[voice.get()].startswith("profile:")
        for widget in (choose,connect,insert,speed_box,srt_box):widget.configure(state="disabled" if busy else "normal")
        for widget in (mode_box,voice_box,fmt_box,cue_box):widget.configure(state="disabled" if busy else "readonly")
        editor.configure(state="disabled" if busy else "normal")
        check.configure(state="normal" if personal else "disabled")
        generate.configure(state="normal" if valid and (not personal or consent.get()) else "disabled")
        save.configure(state="normal" if character and valid and not problem else "disabled")
        listen.configure(state="normal" if take and not busy else "disabled")
        use_button.configure(state="normal" if take and on_audio and not busy else "disabled")

    def invalidate(*_):
        nonlocal take
        if not busy and take:
            take=None;status.set("Thiết lập đã đổi; tạo bản thu mới.")
        update()
    def reset(*_):
        nonlocal client,voices,take
        if busy:return
        client=None;voices={};take=None;voice_box.configure(values=());voice.set("");consent.set(False)
        status.set("Bấm Lấy giọng để kết nối đúng mô hình.");update()
    def choose_folder():
        if busy:return
        result=filedialog.askdirectory(parent=win,title="Chọn thư mục Creative Studio Voice AI đã cài")
        if result:
            install.set(result);reset()
    def launch(kind,fn):
        nonlocal busy
        if busy:return
        busy=True;status.set("Đang "+("lấy danh mục giọng…" if kind=="connect" else "tạo bản thu trên CPU…"));update()
        def worker():
            try:events.put((kind,True,fn()))
            except Exception as error:events.put((kind,False,str(error)))
        threading.Thread(target=worker,daemon=True).start()
    def get_voices():
        if busy:return
        folder=install.get().strip();selected=mode.get()
        if not folder:
            messagebox.showwarning("Voice AI","Chọn thư mục đã cài trước.",parent=win);return
        reset()
        def operation():
            connected=VoiceClient(folder)
            return connected,label_catalog(connected.catalog(selected))
        launch("connect",operation)
    def prefs():
        return choice(mode.get(),voices.get(voice.get()),float(speed.get()),fmt.get())
    def save_role():
        nonlocal saved
        if busy or not client or not character or problem:return
        try:
            p=prefs()
            if messagebox.askyesno("Lưu giọng nhân vật",f"Lưu {voice.get()} cho {character}? Không lưu quyền sử dụng giọng.",parent=win):
                saved=remember_character(path,client.install,character,p,expected=saved)
                status.set("Đã lưu giọng nhân vật.")
        except Exception as error:messagebox.showwarning("Voice AI",str(error),parent=win)
    def add_cue():
        if busy:return
        before=editor.get("1.0","insert");after=editor.get("insert","end-1c")
        fragment=(" " if before and not before[-1].isspace() else "")+cue.get()+(" " if after and not after[0].isspace() else "")
        if len(before+fragment+after)>(160 if scene else 3000):
            messagebox.showwarning("Lời thoại","Vượt giới hạn ký tự.",parent=win);return
        editor.insert("insert",fragment);editor.focus_set();invalidate()
    def generate_take():
        nonlocal take
        if busy or not client:return
        try:
            p=prefs();text=editor.get("1.0","end-1c");normalized_caption(text,scene)
            permission=consent.get()
            if p["key"].startswith("profile:") and not permission:raise ValueError("Xác nhận quyền dùng mẫu giọng.")
        except (ValueError,TypeError) as error:messagebox.showwarning("Voice AI",str(error),parent=win);return
        dest=filedialog.asksaveasfilename(parent=win,defaultextension="."+p["format"],initialfile="Loi-thoai."+p["format"],filetypes=[("Âm thanh","*."+p["format"])])
        if not dest:return
        connected=client;sub=srt.get();take=None
        launch("generate",lambda:render_take(connected,dest,text=text,mode=p["mode"],key=p["key"],speed=p["speed"],fmt=p["format"],scene=scene,consent=permission,export_srt=sub))
    def listen_take():
        if take and not busy:
            try:open_saved_audio(take.verify().path)
            except Exception as error:messagebox.showwarning("Voice AI",str(error),parent=win)
    def use_take():
        if not take or not on_audio or busy:return
        try:
            verified=take.verify()
            accepted=on_audio(verified.path,verified.caption) if scene else on_audio(verified.path,verified.caption,srt=verified.srt)
            if accepted:close()
        except Exception as error:messagebox.showwarning("Chưa gán bản thu",str(error),parent=win)
    def changed_voice(*_):
        consent.set(False);invalidate()
    def changed_text(_event):
        if editor.edit_modified():editor.edit_modified(False);invalidate()
    def cleanup(event=None):
        nonlocal poll_id,closed
        if event is not None and event.widget is not win:return
        closed=True
        for variable,trace in traces:
            try:variable.trace_remove("write",trace)
            except tk.TclError:pass
        traces.clear()
        if poll_id is not None:
            try:win.after_cancel(poll_id)
            except tk.TclError:pass
            poll_id=None
    def close():
        if busy:
            messagebox.showinfo("Đang xử lý","Đợi Voice AI hoàn thành hoặc hết thời gian chờ.",parent=win);return
        cleanup();win.grab_release();win.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def poll():
        nonlocal busy,client,voices,take,poll_id,saved,problem
        if closed:return
        try:kind,ok,value=events.get_nowait()
        except queue.Empty:pass
        else:
            if not ok:status.set("Không hoàn thành.");messagebox.showwarning("Voice AI",value,parent=win)
            elif kind=="connect":
                client,voices=value;voice_box.configure(values=tuple(voices))
                saved=None
                if not problem:
                    try:
                        data=remember_install(path,client.install)
                        saved=data["characters"].get(character_voice_key(character)) if character else None
                    except Exception as error:problem=str(error)
                # Restore only exact stable key in this installation, never a similar name.
                match=next((k for k,v in voices.items() if saved and saved["mode"]==mode.get() and saved["key"]==v),"")
                voice.set(match)
                if match:
                    fmt.set(saved["format"]);speed.set(str(saved["speed"]))
                status.set(f"Đã kết nối · {len(voices)} giọng. "+("Chọn giọng để tạo." if not match else "Đã nạp giọng nhân vật.")+(" Không lưu được cấu hình." if problem else ""))
            else:
                take=value;status.set(f"Đã lưu {take.path.name} · {take.seconds:.2f} giây"+(" · có SRT" if take.srt else ""))
            busy=False;update()
        poll_id=win.after(120,poll)
    choose.configure(command=choose_folder);connect.configure(command=get_voices);insert.configure(command=add_cue)
    generate.configure(command=generate_take);save.configure(command=save_role);listen.configure(command=listen_take);use_button.configure(command=use_take);close_button.configure(command=close)
    for var,callback in ((mode,reset),(voice,changed_voice),(speed,invalidate),(fmt,invalidate),(srt,invalidate),(consent,invalidate)):
        traces.append((var,var.trace_add("write",callback)))
    editor.bind("<<Modified>>",changed_text);win.bind("<Destroy>",cleanup,add="+");win.protocol("WM_DELETE_WINDOW",close)
    update()
    if smoke:
        win.update_idletasks();win.update()
        if str(generate.cget("state"))!="disabled":raise RuntimeError("Voice AI allowed generation without catalog")
        if editor.get("1.0","end-1c")!=initial_text:raise RuntimeError("Voice AI initial speech changed")
        if not speech_clock.get().startswith("Ước tính:"):raise RuntimeError("Thiếu đồng hồ lời thoại.")
        editor.insert("end"," Chúc bạn một ngày thật đẹp.");win.update();require_text=speech_clock.get()
        speed.set("1.25");win.update()
        if speech_clock.get()==require_text:raise RuntimeError("Đồng hồ không cập nhật khi đổi tốc độ.")
        close();return
    poll_id=win.after(120,poll)
    return win
