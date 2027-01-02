"""Non-destructive, two-lane dialogue positioning with a still-frame playhead."""
from __future__ import annotations
from pathlib import Path
import math
import queue
import tempfile
import threading
import tkinter as tk
from tkinter import ttk,messagebox
import quick_voice as q


def open_quick_timeline(parent,info,turns,on_apply,*,smoke=False):
    draft=q.checked_turns(turns,info);initial=draft
    previous=parent.grab_current()
    win=tk.Toplevel(parent);win.title("Creative Studio · Căn lời theo khẩu hình")
    win.geometry("990x610");win.minsize(720,500);win.transient(parent);win.grab_set()
    temp=tempfile.TemporaryDirectory(prefix="creative-dialogue-timeline-")
    folder=Path(temp.name);cancel=threading.Event();events=queue.Queue();timer=None
    busy=False;closed=False;frame_no=0;selected=next((i for i,t in enumerate(draft) if t.action=="replace"),0)
    cursor=draft[selected].start_ms;drag=None;image=None
    duration=info.frames//48;pad=22;scale=1.
    zoom=tk.DoubleVar(master=win,value=1);detail=tk.StringVar(master=win);stamp=tk.StringVar(master=win)
    status=tk.StringVar(master=win,value="Kéo khối màu xanh sang trái/phải. Chỉ bản thu mới được di chuyển; không kéo giọng gốc.")
    root=ttk.Frame(win,padding=12);root.pack(fill="both",expand=True)
    foot=ttk.Frame(root);foot.pack(side="bottom",fill="x",pady=(4,0))
    ttk.Label(foot,textvariable=status,wraplength=620,style="Muted.TLabel").pack(anchor="w",pady=3)
    footbar=ttk.Frame(foot);footbar.pack(fill="x")
    ttk.Button(footbar,text="Áp dụng mốc mới",style="Primary.TButton",command=lambda:apply()).pack(side="left")
    ttk.Button(footbar,text="Khôi phục lúc mở",command=lambda:reset_all()).pack(side="left",padx=5)
    ttk.Button(footbar,text="Hủy",command=lambda:close()).pack(side="right")
    top=ttk.Frame(root);top.pack(fill="x")
    preview=tk.Label(top,text="Xem khung hình",bg="#10151c",fg="#d1dce9",width=36,height=10,compound="center")
    preview.pack(side="left",padx=(0,12))
    panel=ttk.Frame(top);panel.pack(side="left",fill="both",expand=True)
    ttk.Label(panel,text="Căn lời theo khẩu hình",style="Section.TLabel").pack(anchor="w")
    ttk.Label(panel,textvariable=stamp).pack(anchor="w",pady=3)
    ttk.Button(panel,text="Xem khung hình tại vạch",command=lambda:request_frame()).pack(anchor="w")
    ttk.Label(panel,textvariable=detail,wraplength=420).pack(anchor="w",pady=5)
    nav=ttk.Frame(panel);nav.pack(fill="x")
    ttk.Button(nav,text="◀ 10 ms",command=lambda:nudge(-10)).pack(side="left")
    ttk.Button(nav,text="10 ms ▶",command=lambda:nudge(10)).pack(side="left",padx=5)
    ttk.Button(nav,text="Về mốc gốc",command=lambda:restore_one()).pack(side="left")
    at=tk.StringVar(master=win)
    row=ttk.Frame(panel);row.pack(fill="x",pady=4)
    ttk.Label(row,text="Bắt đầu (s)").pack(side="left");ttk.Entry(row,textvariable=at,width=9).pack(side="left",padx=4)
    ttk.Button(row,text="Đặt",command=lambda:set_exact()).pack(side="left")
    nav=ttk.Frame(root);nav.pack(fill="x",pady=(6,2))
    ttk.Label(nav,text="Thu phóng timeline").pack(side="left")
    ttk.Scale(nav,from_=1,to=8,variable=zoom,command=lambda _:draw()).pack(side="left",fill="x",expand=True,padx=8)
    ttk.Label(nav,text="Gốc (xám)  ·  Bản thu (xanh)  ·  Vạch (vàng)").pack(side="right")
    graph=ttk.Frame(root);graph.pack(fill="both",expand=True)
    headings=tk.Canvas(graph,width=104,height=142,bg="#19212d",highlightthickness=0)
    headings.pack(side="left",fill="y")
    headings.create_text(10,45,text="Lời gốc",anchor="w",fill="#a9b5c6",font=("Segoe UI",10))
    headings.create_text(10,103,text="Lời xuất",anchor="w",fill="#d8e6e9",font=("Segoe UI",10,"bold"))
    track=ttk.Frame(graph);track.pack(side="left",fill="both",expand=True)
    scroll=ttk.Scrollbar(track,orient="horizontal");scroll.pack(side="bottom",fill="x")
    canvas=tk.Canvas(track,height=142,bg="#141c26",highlightthickness=0,xscrollcommand=scroll.set)
    canvas.pack(fill="both",expand=True);scroll.configure(command=canvas.xview)
    def x(ms):return pad+ms*scale
    def ms(px):return max(0,min(duration,round((px-pad)/scale)))
    def label(t):return t.speaker or "Chưa gán"
    def draw():
        nonlocal scale
        width=max(350,canvas.winfo_width());scale=max(.0001,(width-2*pad)*zoom.get()/duration)
        extent=x(duration)+pad;canvas.configure(scrollregion=(0,0,extent,142));canvas.delete("all")
        ticks=(10,20,50,100,200,500,1000,2000,5000,10000,20000,30000)
        step=next((u for u in ticks if u*scale>=62),60000)
        for t in range(0,duration+1,step):
            px=x(t);canvas.create_line(px,18,px,140,fill="#283444")
            canvas.create_text(px+3,10,text=f"{t/1000:g}s",anchor="w",fill="#9cabbc",font=("Segoe UI",9))
        canvas.create_line(x(duration),18,x(duration),140,fill="#566478")
        for i,t in enumerate(draft):
            a,b=q.source_span(t)
            canvas.create_rectangle(x(a),27,x(b),64,fill="#3e4c60",outline="#778496" if i==selected else "#3e4c60")
            if x(b)-x(a)>32:canvas.create_text(x(a)+4,45,text=str(i+1),fill="#dce4ef",anchor="w",font=("Segoe UI",9))
            color="#287a75" if t.action=="replace" else "#3d495b"
            canvas.create_rectangle(x(t.start_ms),83,x(t.end_ms),126,fill=color,
                                    outline="#f2bc62" if i==selected else color,width=2 if i==selected else 1)
            w=x(t.end_ms)-x(t.start_ms)
            if w>24:
                text=f"{i+1} {label(t)}"
                chars=max(1,int((w-8)/7))
                canvas.create_text(x(t.start_ms)+4,104,text=text[:chars],anchor="w",fill="#f3f6f7",font=("Segoe UI",9,"bold"))
        canvas.create_line(x(cursor),2,x(cursor),140,fill="#ffc36d",width=2)
        canvas.create_polygon(x(cursor)-5,1,x(cursor)+5,1,x(cursor),9,fill="#ffc36d",outline="")
        stamp.set(f"Vạch xem: {cursor/1000:.3f}s / {duration/1000:.3f}s")
        t=draft[selected];a,b=q.source_span(t)
        detail.set(f"Đoạn {selected+1} · {label(t)}\nGốc {a/1000:.3f}–{b/1000:.3f}s → xuất {t.start_ms/1000:.3f}–{t.end_ms/1000:.3f}s\n{t.text[:110]}")
        at.set(f"{t.start_ms/1000:.3f}")
    def move(to):
        nonlocal draft,cursor
        try:draft=q.move_turn(draft,selected,to,info)
        except ValueError as ex:status.set(str(ex));return
        t=draft[selected];cursor=t.start_ms
        status.set(f"Đã đặt đoạn {selected+1} tại {cursor/1000:.3f}s · kéo trong khoảng trống, không chồng lời.")
        draw()
    def press(e):
        nonlocal selected,drag,cursor
        pos=ms(canvas.canvasx(e.x));drag=None
        if 83<=e.y<=126:
            found=next((i for i,t in enumerate(draft) if t.start_ms<=pos<t.end_ms),None)
            if found is not None:
                selected=found;t=draft[selected];cursor=t.start_ms
                if t.action=="replace":drag=(pos,t.start_ms)
                else:status.set("Đoạn này chưa có bản thu mới; tạo hoặc nạp giọng trước.")
                draw();return
        cursor=pos;draw()
    def motion(e):
        if drag is not None:move(drag[1]+ms(canvas.canvasx(e.x))-drag[0])
    def release(e):
        nonlocal drag
        if drag is not None:motion(e)
        drag=None;request_frame()
    def nudge(delta):
        move(draft[selected].start_ms+delta);request_frame()
    def restore_one():
        original,_=q.source_span(draft[selected]);move(original);request_frame()
    def reset_all():
        nonlocal draft,cursor
        draft=initial;cursor=draft[selected].start_ms;draw();request_frame()
    def set_exact():
        try:
            raw=float(at.get().replace(",","."))
            if not math.isfinite(raw):raise ValueError()
            move(round(raw*1000));request_frame()
        except (ValueError,OverflowError):status.set("Nhập mốc thời gian bằng giây.")
    def request_frame():
        nonlocal busy,frame_no
        if smoke or closed:return
        # Coalesce scrub changes while the worker is extracting a frame.
        frame_no+=1
        if busy:return
        start_frame(frame_no,cursor)
    def start_frame(serial,time_ms):
        nonlocal busy
        busy=True
        def run():
            try:
                path=q.preview_video_frame(info,time_ms,folder/f"frame-{serial}.png",cancel)
                events.put((serial,path,None))
            except Exception as ex:events.put((serial,None,str(ex)))
        threading.Thread(target=run,daemon=True).start()
    def poll():
        nonlocal busy,timer,image
        if closed:return
        try:
            while True:
                serial,path,error=events.get_nowait();busy=False
                if serial==frame_no:
                    if error:status.set("Chưa xem được hình: "+error[:160])
                    else:
                        try:
                            image=tk.PhotoImage(file=str(path))
                            preview.configure(image=image,width=image.width(),height=image.height(),text="")
                        except tk.TclError as ex:status.set("Chưa mở được khung: "+str(ex))
                if serial!=frame_no:start_frame(frame_no,cursor)
        except queue.Empty:pass
        timer=win.after(100,poll)
    def close():
        nonlocal closed
        if busy:status.set("Đợi khung hình hiện tại hoàn thành rồi đóng.");return
        closed=True;cancel.set()
        if timer is not None:win.after_cancel(timer)
        win.destroy();temp.cleanup()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply():
        if busy:status.set("Đợi khung hình hiện tại hoàn thành.");return
        if draft!=initial and not messagebox.askyesno("Áp dụng",
            "Lời gốc sẽ được loại ở mốc cũ, bản thu mới đặt ở mốc mới. Hãy xem thử video sau khi xuất; khoảng trống có thể còn tiếng gốc nếu stem chưa sạch. Tiếp tục?",parent=win):return
        on_apply(draft);close()
    canvas.bind("<Configure>",lambda _:draw())
    canvas.bind("<Button-1>",press);canvas.bind("<B1-Motion>",motion);canvas.bind("<ButtonRelease-1>",release)
    win.protocol("WM_DELETE_WINDOW",close)
    win.update_idletasks();draw()
    if smoke:close();return None
    timer=win.after(100,poll);request_frame()
    return win
