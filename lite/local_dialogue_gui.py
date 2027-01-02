"""Multi-role dialogue workspace directly in Video Studio."""
from __future__ import annotations

import queue
import threading
from pathlib import Path

import local_dialogue_source as d
from speech_clock import estimate_speech,estimate_dialogue,clock_text
from local_voice_source import CUES,MODES,settings_path,load_settings,remember_install,label_catalog
from voice_video_bridge import VoiceClient
from voice_bridge_gui import open_saved_audio

SAMPLE="Đinh: Em đến rồi à? Anh đợi em một lúc rồi.\nNinh: Em xin lỗi nhé, đường hôm nay hơi đông.\nĐinh: Không sao, chúng ta đi uống cà phê nhé?\nNinh: Vâng, đi thôi anh! [cười]"


def display_time(ms):
    minutes,rest=divmod(ms,60000);seconds,millis=divmod(rest,1000)
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


def scene_delta_label(delta):
    """Do not show a positive overrun as 'Vượt 0.00s'."""
    import math
    label="Vượt" if delta>0 else "Còn"
    seconds=abs(delta)
    if 0<seconds<.01:return f"{label} {max(1,math.ceil(seconds*1000-1e-8))} ms"
    return f"{label} {seconds:.2f}s"


# (label, lower, upper, step, unit, decimals)
SLIDER_SPECS={
    "speed":("Tốc độ",.75,1.25,.01,"×",2),
    "pause":("Nghỉ sau lượt",0,10,.1," s",1),
    "pitch":("Cao độ",-12,12,.5," bán âm",1),
    "volume":("Âm lượng",-18,6,.5," dB",1),
    "strength":("Cường độ hiệu ứng",0,100,1,"%",0),
}


def slider_value(name,value):
    """Snap a moved slider; merely opening a legacy draft preserves its exact number."""
    import math
    _,lo,hi,step,_,_=SLIDER_SPECS[name]
    value=float(value)
    if not math.isfinite(value):raise ValueError("Thông số phải là số hữu hạn.")
    return round(max(lo,min(hi,lo+round((max(lo,min(hi,value))-lo)/step)*step)),8)


def slider_label(name,value):
    _,_,_,_,unit,decimals=SLIDER_SPECS[name]
    # Preserve visible imported precision without quantizing until interaction.
    rounded=f"{value:.{decimals}f}"
    if float(rounded)!=value:rounded=f"{value:.6g}"
    if name in ("pitch","volume") and value>0:rounded="+"+rounded
    return rounded+unit


class ParameterSlider:
    def __init__(self,parent,name,value,*,label=None,on_change=None):
        import tkinter as tk
        from tkinter import ttk
        title,lo,hi,step,_,_=SLIDER_SPECS[name]
        self.name=name;self.on_change=on_change
        self.frame=ttk.Frame(parent,padding=(0,2,0,3))
        self.value=tk.DoubleVar(master=self.frame,value=value)
        self.display=tk.StringVar(master=self.frame,value=slider_label(name,value))
        heading=ttk.Frame(self.frame);heading.pack(fill="x")
        ttk.Label(heading,text=label or title).pack(side="left")
        ttk.Label(heading,textvariable=self.display,style="Section.TLabel").pack(side="right")
        self.scale=ttk.Scale(self.frame,from_=lo,to=hi,variable=self.value,orient="horizontal",
                             command=self.move,takefocus=True,length=180)
        self.scale.pack(fill="x",pady=(4,0))
        for key,delta in (("Left",-step),("Down",-step),("Right",step),("Up",step)):
            self.scale.bind("<"+key+">",lambda _e,delta=delta:self.key_move(self.value.get()+delta))
        self.scale.bind("<Home>",lambda _e:self.key_move(lo))
        self.scale.bind("<End>",lambda _e:self.key_move(hi))

    def move(self,value):
        value=slider_value(self.name,value)
        self.set_value(value)
        if self.on_change:self.on_change(value)

    def set_value(self,value):
        self.value.set(value);self.display.set(slider_label(self.name,value))

    def key_move(self,value):
        if self.scale.instate(["disabled"]):return "break"
        self.move(value)
        return "break"


class LineEditor:
    """Compact, scrollable editor with fixed actions and a visible preset picker."""
    def __init__(self,parent,old,characters,mapping,on_save,*,palette=None,adding=False,default_pause=.3,scene_budget=None,other_seconds=0.):
        import tkinter as tk
        from tkinter import ttk,messagebox
        self.parent=parent;self.mapping=mapping;self.on_save=on_save;self.default_pause=default_pause
        self.scene_budget=scene_budget;self.other_seconds=other_seconds
        self.win=child=tk.Toplevel(parent);child.title("Thêm lượt thoại" if adding else "Sửa lượt và gán giọng")
        # Work on the user's 1366x768 display as well as smaller/high-DPI work areas.
        width=min(760,max(560,child.winfo_screenwidth()-60))
        height=min(600,max(420,child.winfo_screenheight()-100))
        child.geometry(f"{width}x{height}");child.minsize(540,420);child.transient(parent)
        child.protocol("WM_DELETE_WINDOW",self.close)
        colors=palette or {"bg":"#15141B","field":"#111016","text":"#F4F1F8"}
        root=ttk.Frame(child,padding=12);root.pack(fill="both",expand=True)
        footer=ttk.Frame(root);footer.pack(side="bottom",fill="x",pady=(8,0))
        self.save_button=ttk.Button(footer,text="Lưu lượt và gán giọng",style="Primary.TButton",command=self.save)
        self.save_button.pack(side="left")
        self.cancel_button=ttk.Button(footer,text="Hủy",command=self.close);self.cancel_button.pack(side="right")
        body=ttk.Frame(root);body.pack(fill="both",expand=True)
        self.canvas=tk.Canvas(body,highlightthickness=0,bd=0,background=colors["bg"])
        self.canvas.pack(side="left",fill="both",expand=True)
        scroll=ttk.Scrollbar(body,orient="vertical",command=self.canvas.yview)
        scroll.pack(side="right",fill="y");self.canvas.configure(yscrollcommand=scroll.set)
        area=ttk.Frame(self.canvas,padding=(0,0,8,2))
        token=self.canvas.create_window((0,0),window=area,anchor="nw")
        area.bind("<Configure>",lambda _e:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(token,width=e.width))
        self.area=area

        def wheel(event):
            # Leave text scrolling and combobox keys to their own native widgets.
            if isinstance(event.widget,(tk.Text,ttk.Combobox)):return None
            delta=-1 if getattr(event,"num",0)==4 else 1 if getattr(event,"num",0)==5 else -int(event.delta/120)
            if delta:self.canvas.yview_scroll(delta,"units")
            return "break"
        child.bind("<MouseWheel>",wheel);child.bind("<Button-4>",wheel);child.bind("<Button-5>",wheel)

        self.name=tk.StringVar(master=child,value=old["speaker"])
        self.voice=tk.StringVar(master=child)
        self.preset=tk.StringVar(master=child,value=d.PRESETS[old["changer"]["preset"]])
        self.cue=tk.StringVar(master=child,value=CUES[0])
        role_row=ttk.Frame(area);role_row.pack(fill="x",pady=(0,7))
        for col in (0,1):role_row.columnconfigure(col,weight=1,uniform="role")
        ttk.Label(role_row,text="Nhân vật").grid(row=0,column=0,sticky="w")
        ttk.Label(role_row,text="Giọng cho mọi lượt của vai").grid(row=0,column=1,sticky="w",padx=(8,0))
        self.name_box=ttk.Combobox(role_row,textvariable=self.name,values=list(characters),width=10)
        self.name_box.grid(row=1,column=0,sticky="ew",pady=(3,0))
        self.voice_box=ttk.Combobox(role_row,textvariable=self.voice,values=tuple(mapping),state="readonly",width=10)
        self.voice_box.grid(row=1,column=1,sticky="ew",padx=(8,0),pady=(3,0))
        def select_role(*_):
            key=characters.get(self.name.get().strip())
            self.voice.set(next((label for label,value in mapping.items() if value==key),"Chưa gán"))
        self.trace=self.name.trace_add("write",select_role);select_role()

        title=ttk.Frame(area);title.pack(fill="x")
        ttk.Label(title,text="Lời thoại",style="Section.TLabel").pack(side="left")
        self.counter=tk.StringVar(master=child)
        ttk.Label(title,textvariable=self.counter,style="Muted.TLabel").pack(side="right")
        cue_row=ttk.Frame(area);cue_row.pack(fill="x",pady=(4,4))
        ttk.Combobox(cue_row,textvariable=self.cue,values=CUES,state="readonly",width=20).pack(side="left",fill="x",expand=True)
        ttk.Button(cue_row,text="Chèn biểu cảm",command=self.insert_cue).pack(side="right",padx=(5,0))
        self.clock=tk.StringVar(master=child)
        self.clock_label=ttk.Label(area,textvariable=self.clock,style="Muted.TLabel",wraplength=500)
        self.clock_label.pack(anchor="w",fill="x",pady=(0,3))
        self.clock_label.bind("<Configure>",lambda e:self.clock_label.configure(wraplength=max(200,e.width)))
        editor_wrap=ttk.Frame(area);editor_wrap.pack(fill="x",pady=(0,6))
        self.editor=tk.Text(editor_wrap,height=4,width=20,wrap="word",padx=8,pady=5,bg=colors["field"],fg=colors["text"],insertbackground=colors["text"])
        self.editor.pack(side="left",fill="x",expand=True)
        editor_scroll=ttk.Scrollbar(editor_wrap,orient="vertical",command=self.editor.yview)
        editor_scroll.pack(side="right",fill="y");self.editor.configure(yscrollcommand=editor_scroll.set)
        self.editor.insert("1.0",old["text"])
        def count(_e=None):
            self.counter.set(f"{len(self.editor.get('1.0','end-1c'))}/{d.MAX_LINE} ký tự")
            self.editor.edit_modified(False)
            self.update_clock()
        self.editor.bind("<<Modified>>",count);count()

        # Preset comes BEFORE the parameter controls; it cannot be pushed off
        # the bottom by text height or Windows font scaling.
        ttk.Label(area,text="Kiểu biến đổi giọng",style="Section.TLabel").pack(anchor="w")
        self.preset_box=ttk.Combobox(area,textvariable=self.preset,values=list(d.PRESETS.values()),state="readonly",width=18)
        self.preset_box.pack(fill="x",pady=(3,8))
        grid=ttk.Frame(area);grid.pack(fill="x")
        for col in (0,1):grid.columnconfigure(col,weight=1,uniform="parameters")
        initial={"speed":old["speed"],"pause":old["pause"],**old["changer"]}
        self.params={}
        for i,key in enumerate(SLIDER_SPECS):
            slider=ParameterSlider(grid,key,initial[key],on_change=lambda _v:self.update_clock() if len(self.params)==len(SLIDER_SPECS) else None);self.params[key]=slider
            slider.frame.grid(row=i//2,column=i%2,sticky="ew",padx=(0,8) if i%2==0 else (8,0),pady=(0,4))
        reset_row=ttk.Frame(grid);reset_row.grid(row=2,column=1,sticky="sew",padx=(8,0),pady=(0,4))
        self.reset_button=ttk.Button(reset_row,text="Đặt lại thông số",command=self.reset)
        self.reset_button.pack(side="right",pady=(5,0))
        # Never leave a focused control outside the scroll viewport when using Tab.
        for widget in (self.name_box,self.voice_box,self.editor,self.preset_box,self.reset_button,*(p.scale for p in self.params.values())):
            widget.bind("<FocusIn>",self.reveal,add="+")
        child.bind("<Destroy>",self.cleanup,add="+")
        self.update_clock()
        child.grab_set()

    def update_clock(self):
        if not hasattr(self,"params") or len(self.params)!=len(SLIDER_SPECS):return
        try:
            values=self.values()
            seconds=estimate_speech(self.editor.get("1.0","end-1c"),values["speed"],values["pause"])
            note=f"Lượt ≈ {seconds:.2f} s (gồm nghỉ)"
            if self.scene_budget is not None:
                note+=(" · Cả cảnh "+clock_text(self.other_seconds+seconds,self.scene_budget) if self.other_seconds is not None else " · Kiểm tra các lượt còn lại")
            self.clock.set(note)
        except (ValueError,TypeError):self.clock.set("Ước tính: kiểm tra lời thoại/thông số.")

    def reveal(self,event):
        self.win.update_idletasks()
        bounds=self.canvas.bbox("all")
        if not bounds or bounds[3]<=self.canvas.winfo_height():return
        top=event.widget.winfo_rooty()-self.canvas.winfo_rooty()
        bottom=top+event.widget.winfo_height()
        view_top=self.canvas.canvasy(0)
        if top<0:self.canvas.yview_moveto(max(0,(view_top+top-6)/bounds[3]))
        elif bottom>self.canvas.winfo_height():
            self.canvas.yview_moveto(max(0,(view_top+bottom-self.canvas.winfo_height()+6)/bounds[3]))

    def reset(self):
        defaults={"speed":1,"pause":self.default_pause,**d.DEFAULT_CHANGER}
        for name,param in self.params.items():param.move(defaults[name])
        self.preset.set(d.PRESETS["natural"])

    def values(self):
        return {key:param.value.get() for key,param in self.params.items()}

    def insert_cue(self):
        from tkinter import messagebox
        a=self.editor.get("1.0","insert");b=self.editor.get("insert","end-1c");cue=self.cue.get()
        fragment=(" " if a and not a[-1].isspace() else "")+cue+(" " if b and not b[0].isspace() else "")
        if len(a+fragment+b)>d.MAX_LINE:messagebox.showwarning("Lượt thoại","Tối đa 240 ký tự.",parent=self.win);return
        self.editor.insert("insert",fragment);self.editor.focus_set()

    def save(self):
        from tkinter import messagebox
        try:
            values=self.values()
            change={"preset":next(k for k,v in d.PRESETS.items() if v==self.preset.get()),
                    **{k:values[k] for k in ("pitch","strength","volume")}}
            line=d.make_line(self.name.get(),self.editor.get("1.0","end-1c"),values["speed"],values["pause"],change)
            self.on_save(line,self.mapping[self.voice.get()])
        except (ValueError,KeyError,TypeError,StopIteration) as ex:messagebox.showwarning("Lượt thoại",str(ex),parent=self.win);return
        self.close()

    def cleanup(self,event=None):
        import tkinter as tk
        if event is not None and event.widget is not self.win:return
        if self.trace is not None:
            try:self.name.trace_remove("write",self.trace)
            except tk.TclError:pass
            self.trace=None

    def close(self):
        self.cleanup();self.win.destroy()
        if self.parent.winfo_exists():self.parent.grab_set()



ROLE_COLORS=("#50C9B6","#78A8FE","#DB91CB","#E9AD59","#A9D875","#9F99F5",
             "#E9958A","#75CEDD","#D8C76B","#B2A6A1","#D5A5F1","#91CBA2")


class DialogueTimeline:
    """Measured multi-role lane view and non-destructive timing draft."""
    def __init__(self,parent,project,take,index,on_revision,on_preview,*,budget=None,preview_spec=None,palette=None):
        import tkinter as tk
        from tkinter import ttk,messagebox
        self.parent=parent;self.original=d.validate_project(project,draft=False);self.take=take
        self.revision=d.validate_project(project,draft=False)
        self.budget=budget;self.preview_spec=preview_spec;self.on_revision=on_revision;self.on_preview=on_preview
        self.index=max(0,min(index,len(self.original["lines"])-1));self.roles=list(self.original["characters"])
        self.zoom=1;self.loading=True;self.colors=palette or {"bg":"#15141B","panel":"#22212C","field":"#111016","text":"#F4F1F8","muted":"#C3BFD0"}
        self.win=child=tk.Toplevel(parent);child.title("Creative Studio · Timeline hội thoại")
        child.geometry(f"{min(1050,max(700,child.winfo_screenwidth()-60))}x{min(620,max(470,child.winfo_screenheight()-100))}")
        child.minsize(700,470);child.transient(parent);child.protocol("WM_DELETE_WINDOW",self.close)
        body=ttk.Frame(child,padding=12);body.pack(fill="both",expand=True)
        footer=ttk.Frame(body);footer.pack(side="bottom",fill="x",pady=(8,0))
        self.info=tk.StringVar(master=child)
        ttk.Label(footer,textvariable=self.info,style="Muted.TLabel",wraplength=665).pack(anchor="w",pady=(0,5))
        controls=ttk.Frame(footer);controls.pack(fill="x")
        self.save_button=ttk.Button(controls,text="Tạo bản thu theo chỉnh sửa…",style="Primary.TButton",command=self.apply)
        self.save_button.pack(side="left",padx=(0,5))
        self.preview_button=ttk.Button(controls,text="Xem thử cảnh…",command=self.preview)
        self.preview_button.pack(side="left",padx=(0,5))
        self.reset_button=ttk.Button(controls,text="Bỏ chỉnh sửa",command=self.reset)
        self.reset_button.pack(side="left")
        ttk.Button(controls,text="Đóng",command=self.close).pack(side="right")
        header=ttk.Frame(body);header.pack(fill="x",pady=(0,6))
        self.status=tk.StringVar(master=child)
        ttk.Label(header,textvariable=self.status,style="Section.TLabel").pack(side="left",fill="x",expand=True)
        ttk.Label(header,text="Thu phóng").pack(side="right",padx=(3,5))
        zoom=ttk.Combobox(header,values=("1×","2×","4×","8×"),state="readonly",width=4)
        zoom.current(0);zoom.pack(side="right")
        def zoom_changed(_e):
            self.zoom=(1,2,4,8)[zoom.current()];self.draw()
        zoom.bind("<<ComboboxSelected>>",zoom_changed)
        # Controls are fixed; the expanding timeline can scroll in both directions.
        detail=ttk.Frame(body);detail.pack(side="bottom",fill="x",pady=(8,0))
        self.turn_box=ttk.Combobox(detail,state="readonly",values=[f"{t.number:02d} · {t.speaker} · {t.text[:55]}" for t in take.turns])
        self.turn_box.pack(fill="x");self.turn_box.bind("<<ComboboxSelected>>",lambda _e:self.select(self.turn_box.current()))
        row=ttk.Frame(detail);row.pack(fill="x",pady=(5,0))
        for col in (0,1):row.columnconfigure(col,weight=1,uniform="time")
        self.gap=ParameterSlider(row,"pause",0,label="Nghỉ trước lượt",on_change=lambda v:self.adjust("pause",v))
        self.gap.frame.grid(row=0,column=0,sticky="ew",padx=(0,8))
        self.speed=ParameterSlider(row,"speed",1,label="Tốc độ lượt",on_change=lambda v:self.adjust("speed",v))
        self.speed.frame.grid(row=0,column=1,sticky="ew",padx=(8,0))
        self.detail=tk.StringVar(master=child)
        ttk.Label(detail,textvariable=self.detail,style="Muted.TLabel",wraplength=670).pack(anchor="w",pady=(4,0))
        frame=ttk.Frame(body);frame.pack(fill="both",expand=True)
        self.canvas=tk.Canvas(frame,highlightthickness=0,bd=0,bg=self.colors["field"],height=180)
        sy=ttk.Scrollbar(frame,orient="vertical",command=self.canvas.yview)
        sx=ttk.Scrollbar(frame,orient="horizontal",command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
        frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        self.canvas.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew")
        self.canvas.bind("<Configure>",lambda _e:self.draw())
        self.canvas.bind("<MouseWheel>",lambda e:self.canvas.yview_scroll(-int(e.delta/120),"units"))
        self.canvas.bind("<Button-4>",lambda _e:self.canvas.yview_scroll(-1,"units"))
        self.canvas.bind("<Button-5>",lambda _e:self.canvas.yview_scroll(1,"units"))
        self.loading=False;self.select(self.index);child.grab_set()

    def changed(self):return self.revision!=self.original

    def select(self,index):
        if not 0<=index<len(self.revision["lines"]):return
        self.index=index;self.loading=True
        self.turn_box.current(index);self.speed.set_value(self.revision["lines"][index]["speed"])
        self.gap.set_value(self.revision["lines"][index-1]["pause"] if index else 0)
        self.gap.scale.configure(state="normal" if index else "disabled")
        self.loading=False;self.draw()

    def adjust(self,key,value):
        if self.loading:return
        if key=="pause":
            if not self.index:return
            self.revision["lines"][self.index-1]["pause"]=value
        else:self.revision["lines"][self.index]["speed"]=value
        self.draw()

    def draw(self):
        if self.loading:return
        import math
        c=self.canvas;c.delete("all")
        dirty=self.changed()
        if dirty:rows,seconds=d.estimate_timeline(self.original,self.revision,self.take.turns)
        else:rows,seconds=self.take.turns,self.take.audio.seconds
        total=max(.1,seconds,self.budget or 0)
        left=120;right=24;top=36;row_h=38
        w=max(480,c.winfo_width()-left-right)*self.zoom
        scale=w/total
        height=top+len(self.roles)*row_h+12
        c.configure(scrollregion=(0,0,left+w+right,height))
        # Tick spacing uses a 1/2/5 scale, readable even for long takes.
        raw=total/(max(1,w/90));base=10**math.floor(math.log10(raw))
        step=next(k*base for k in (1,2,5,10) if k*base>=raw)
        for k in range(min(1000,int(total/step)+1)):
            t=k*step;x=left+t*scale
            c.create_line(x,top-5,x,height,fill="#36343F")
            c.create_text(x,14,text=f"{t:g}s",fill=self.colors["muted"],font=("Segoe UI",9))
        if self.budget is not None:
            x=left+self.budget*scale
            c.create_rectangle(x,top,left+w,height,fill="#39282B",outline="")
        for i,role in enumerate(self.roles):
            y=top+i*row_h
            c.create_rectangle(left,y,left+w,y+row_h-3,outline="#44414D")
            c.create_rectangle(8,y+9,17,y+27,fill=ROLE_COLORS[i],outline="")
            label=role if len(role)<=14 else role[:13]+"…"
            c.create_text(23,y+row_h/2,text=label,anchor="w",fill=self.colors["text"],font=("Segoe UI",10))
        for i,t in enumerate(rows):
            role=self.roles.index(t.speaker);y=top+role*row_h+3
            x0=left+t.start_ms/1000*scale;x1=left+t.end_ms/1000*scale
            tag=f"turn-{i}";color=ROLE_COLORS[role]
            c.create_rectangle(x0,y,max(x0+2,x1),y+row_h-10,fill=color,outline="#FAFAFA" if self.index==i else color,
                               width=2 if self.index==i else 1,tags=(tag,"speech"))
            width=x1-x0
            if width>22:
                label=f"{i+1:02d}" if width<80 else f"{i+1:02d} · {t.speaker}"
                c.create_text(x0+4,y+(row_h-10)/2,anchor="w",text=label[:max(2,int(width/8))],fill="#15141B",font=("Segoe UI",9,"bold"),tags=(tag,))
            c.tag_bind(tag,"<Button-1>",lambda _e,i=i:self.select(i))
        if self.budget is not None:
            x=left+self.budget*scale
            c.create_line(x,top-5,x,height,fill="#F2BA61",dash=(4,3),width=2)
            c.create_text(x-4,29,text="Giới hạn cảnh",anchor="e",fill="#F2BA61",font=("Segoe UI",9))
        t=rows[self.index]
        timing="Ước tính nếu tạo lại" if dirty else "Mốc đo từ bản thu"
        self.status.set(f"{timing} · {seconds:.3f}s"+(f" / cảnh {self.budget:.3f}s · {scene_delta_label(seconds-self.budget)}" if self.budget is not None else ""))
        self.detail.set(f"Lượt {t.number} · {t.speaker} · bắt đầu {display_time(t.start_ms)} · kết thúc {display_time(t.end_ms)}"
                        +f" · đọc {t.seconds:.2f}s")
        can_preview=not dirty and self.preview_spec is not None and self.budget is not None and seconds<=self.budget
        self.preview_button.configure(state="normal" if can_preview else "disabled")
        self.save_button.configure(state="normal" if dirty else "disabled")
        self.reset_button.configure(state="normal" if dirty else "disabled")
        if dirty:note="Mốc ước tính, chưa thay âm thanh/SRT. Tạo bản thu mới để đo thời gian thật."
        elif self.preview_spec is None:note="Chỉ có timeline bản thu; cần chọn clip trong Hội thoại theo cảnh để xem video."
        elif self.budget is None or seconds>self.budget:note="Chưa vừa phần cảnh; đóng timeline và chọn Căn vừa cảnh…"
        else:note=f"Xem thử một cảnh, giữ tiếng nền gốc và lời thoại; chưa ghép nhạc nền hoặc cảnh liền kề. Lời thoại bắt đầu sau {self.preview_spec.head_ms/1000:g}s."
        self.info.set(note)

    def reset(self):
        self.revision=d.validate_project(self.original,draft=False);self.select(self.index)

    def apply(self):
        from tkinter import messagebox
        if not self.changed():return
        try:new=d.timeline_revision(self.original,self.take,self.revision)
        except Exception as ex:messagebox.showwarning("Timeline",str(ex),parent=self.win);return
        if self.on_revision(new,self.index,self.win):self.close()

    def preview(self):
        if not self.changed() and self.preview_button.instate(["!disabled"]) and self.on_preview(self.win):self.close()

    def close(self):
        self.win.destroy()
        if self.parent.winfo_exists():self.parent.grab_set()


def open_local_dialogue(parent,on_audio=None,*,palette=None,smoke=False,scene=False,scene_budget=None,scene_preview=None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    if scene_preview is not None and (not scene or not isinstance(scene_preview,d.ScenePreviewSpec)):
        raise ValueError("Chỉ xem thử clip đã chọn theo cảnh.")
    if scene_budget is not None:
        if not scene:raise ValueError("Chỉ căn thời lượng theo cảnh.")
        scene_budget=d.numeric(scene_budget,.001,3600,"Thời lượng cảnh")
    previous=parent.grab_current()
    win=tk.Toplevel(parent);win.title("Creative Studio · Hội thoại theo cảnh" if scene else "Creative Studio · Hội thoại nhiều vai")
    win.geometry("1050x650");win.minsize(720,520);win.transient(parent);win.grab_set()
    path=settings_path();problem=""
    try:data={"install":"","characters":{}} if smoke else load_settings(path)
    except (OSError,ValueError,TypeError) as ex:data={"install":"","characters":{}};problem=str(ex)
    install=tk.StringVar(master=win,value=data["install"])
    mode=tk.StringVar(master=win,value="v3turbo");fmt=tk.StringVar(master=win,value="wav")
    consent=tk.BooleanVar(master=win,value=False)
    status=tk.StringVar(master=win,value="Chọn thư mục Voice AI và lấy giọng. Có thể sửa kịch bản trước.")
    summary=tk.StringVar(master=win);description=tk.StringVar(master=win)
    project=d.parse_script(SAMPLE);client=None;voices={};saved={};take=None
    busy=False;closed=False;poll_id=None;events=queue.Queue();controls=[];traces=[]
    body=ttk.Frame(win,padding=14);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    ttk.Label(footer,textvariable=description,wraplength=665,style="Muted.TLabel").pack(anchor="w",pady=(4,4))
    actions=ttk.Frame(footer);actions.pack(fill="x")
    def button(row,text,fn=None,primary=False):
        widget=ttk.Button(row,text=text,command=fn,**({"style":"Primary.TButton"} if primary else {}))
        widget.pack(side="left",padx=(0,5));controls.append((widget,"normal"));return widget
    edit=button(actions,"Sửa lượt / gán giọng");add=button(actions,"Thêm lượt")
    remove=button(actions,"Xóa lượt");up=button(actions,"Lên");down=button(actions,"Xuống")
    options=ttk.Frame(footer);options.pack(fill="x",pady=(6,3))
    ttk.Label(options,text="Định dạng").pack(side="left")
    fmt_box=ttk.Combobox(options,textvariable=fmt,values=("wav","mp3"),width=6,state="readonly");fmt_box.pack(side="left",padx=5);controls.append((fmt_box,"readonly"))
    ttk.Label(options,text="SRT theo lượt · tính từ đầu bản thu",style="Muted.TLabel").pack(side="left",padx=5)
    timeline_button=ttk.Button(options,text="Timeline hội thoại…")
    timeline_button.pack(side="right");controls.append((timeline_button,"normal"))
    consent_box=ttk.Checkbutton(footer,text="Tôi có quyền sử dụng tất cả mẫu giọng cá nhân đã chọn",variable=consent)
    consent_box.pack(anchor="w",pady=2);controls.append((consent_box,"normal"))
    out=ttk.Frame(footer);out.pack(fill="x",pady=5)
    generate=button(out,"Tạo & lưu hội thoại",primary=True)
    listen=button(out,"Nghe bản thu")
    fit=button(out,"Căn vừa cảnh…") if scene else None
    use=button(out,"Dùng cho cảnh" if scene else "Dùng cho phim",primary=True) if on_audio else None
    close_button=ttk.Button(out,text="Đóng");close_button.pack(side="right")
    ttk.Label(footer,textvariable=status,wraplength=690,style="Muted.TLabel").pack(anchor="w")
    ttk.Label(body,text="Hội thoại nhiều vai",style="Section.TLabel").pack(anchor="w")
    # Keep configuration in two compact rows, fixed footer above the expanding table.
    folder=ttk.Frame(body);folder.pack(fill="x",pady=(5,4))
    entry=ttk.Entry(folder,textvariable=install,state="readonly");entry.pack(side="left",fill="x",expand=True)
    choose=ttk.Button(folder,text="Chọn thư mục Voice AI…");choose.pack(side="left",padx=5);controls.append((choose,"normal"))
    connect=ttk.Button(folder,text="Lấy giọng");connect.pack(side="left");controls.append((connect,"normal"))
    toolbar=ttk.Frame(body);toolbar.pack(fill="x",pady=4)
    mode_box=ttk.Combobox(toolbar,textvariable=mode,values=MODES,state="readonly",width=10);mode_box.pack(side="left",padx=(0,5));controls.append((mode_box,"readonly"))
    paste=button(toolbar,"Dán kịch bản…");load=button(toolbar,"Mở JSON…");save=button(toolbar,"Lưu JSON…")
    recall=button(toolbar,"Nạp giọng vai đã lưu")
    ttk.Label(body,textvariable=summary,style="Muted.TLabel").pack(anchor="w",pady=(4,2))
    draft_clock=tk.StringVar(master=win)
    ttk.Label(body,textvariable=draft_clock,style="Muted.TLabel").pack(anchor="w",pady=(0,5))
    table=ttk.Frame(body);table.pack(fill="both",expand=True)
    columns=("n","speaker","voice","text","speed","gap","fx","start","end")
    tree=ttk.Treeview(table,columns=columns,show="headings",selectmode="browse",height=6)
    for name,label,width in zip(columns,("STT","Nhân vật","Giọng đọc","Lời thoại","Tốc độ","Nghỉ (s)","Hiệu ứng","Bắt đầu","Kết thúc"),(42,80,145,220,63,64,100,92,92)):
        tree.heading(name,text=label);tree.column(name,width=width,minwidth=38,stretch=name=="text",anchor="w")
    sy=ttk.Scrollbar(table,orient="vertical",command=tree.yview);sx=ttk.Scrollbar(table,orient="horizontal",command=tree.xview)
    tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
    table.columnconfigure(0,weight=1);table.rowconfigure(0,weight=1)
    tree.grid(row=0,column=0,sticky="nsew");sy.grid(row=0,column=1,sticky="ns");sx.grid(row=1,column=0,sticky="ew")

    def warn(ex):messagebox.showwarning("Hội thoại Voice AI",str(ex),parent=win)
    def selected():
        selection=tree.selection()
        return int(selection[0]) if selection else None
    def names():return {key:label for label,key in voices.items()}
    def missing():
        return sum(key not in names() for key in project["characters"].values())
    def update(*_):
        for widget,normal in controls:widget.configure(state="disabled" if busy else normal)
        i=selected();ok=i is not None and 0<=i<len(project["lines"])
        for widget,allowed in ((edit,ok),(remove,ok and len(project["lines"])>1),(up,ok and i>0),(down,ok and i<len(project["lines"])-1),
                               (add,len(project["lines"])<d.MAX_TURNS),(recall,bool(client and saved and voices)),(listen,take is not None)):
            widget.configure(state="normal" if allowed and not busy else "disabled")
        timeline_button.configure(state="normal" if take and not busy else "disabled")
        personal=any(key and key.startswith("profile:") for key in project["characters"].values())
        consent_box.configure(state="normal" if personal and not busy else "disabled")
        generate.configure(state="normal" if not busy and client and not missing() and (not personal or consent.get()) else "disabled")
        over=bool(take and scene_budget is not None and take.audio.seconds>scene_budget)
        if fit:fit.configure(state="normal" if over and client and not busy and not missing() and (not personal or consent.get()) else "disabled")
        if use:use.configure(state="normal" if take and not busy and not over else "disabled")
        if ok:
            line=project["lines"][i];description.set(line["speaker"]+": "+line["text"])
        else:description.set("Chọn lượt để gán giọng hoặc chỉnh thời gian nghỉ.")

    def refresh(index=None):
        if index is None:index=selected()
        for row in tree.get_children():tree.delete(row)
        labels=names();timing=take.turns if take else ()
        for i,line in enumerate(project["lines"]):
            key=project["characters"][line["speaker"]];t=timing[i] if timing else None;fx=line["changer"]
            label=labels.get(key,"Giọng thiếu / chưa nạp" if key else "Chưa gán")
            tree.insert("","end",iid=str(i),values=(i+1,line["speaker"],label,line["text"],f"{line['speed']:.2f}×",f"{line['pause']:g}",
                d.PRESETS[fx["preset"]],display_time(t.start_ms) if t else "—",display_time(t.end_ms) if t else "—"))
        if project["lines"]:
            keep=max(0,min(index if index is not None else 0,len(project["lines"])-1));tree.selection_set(str(keep));tree.see(str(keep))
        timing_note=""
        if scene:
            timing_note=(f" · Phần cảnh: {scene_budget:.3f}s" if scene_budget is not None else " · Chưa xác định thời lượng cảnh")
            if take and scene_budget is not None:
                delta=take.audio.seconds-scene_budget
                timing_note+=" · "+scene_delta_label(delta)
        summary.set(f"{len(project['characters'])} vai · {len(project['lines'])}/40 lượt · {sum(len(x['text']) for x in project['lines'])}/3000 ký tự · {missing()} vai chưa có giọng khả dụng"+
            (f" · {take.audio.seconds:.3f} giây" if take else "")+timing_note)
        try:draft_clock.set(clock_text(take.audio.seconds,scene_budget,measured=True) if take else clock_text(estimate_dialogue(project["lines"]),scene_budget)+" · dự đoán, chưa tạo giọng")
        except ValueError:draft_clock.set("Ước tính: kiểm tra khoảng nghỉ hoặc lời thoại.")
        update()

    def replace(new,index=None):
        nonlocal project,take
        project=d.validate_project(new);take=None;consent.set(False);mode.set(project["mode"]);refresh(index)
    def reset_connection():
        nonlocal client,voices,saved,take
        client=None;voices={};saved={};take=None;consent.set(False);refresh()
    def choose_folder():
        if busy:return
        folder=filedialog.askdirectory(parent=win,title="Chọn thư mục Creative Studio Voice AI đã cài")
        if folder and folder!=install.get():
            if any(project["characters"].values()) and not messagebox.askyesno("Đổi thư mục","Đổi thư mục và bỏ gán giọng hiện tại? Giữ mọi lượt thoại.",parent=win):return
            install.set(folder);new=d.validate_project(project);new["characters"]={name:None for name in new["characters"]}
            reset_connection();replace(new)
    def change_mode(_event=None):
        if busy:return
        new_mode=mode.get()
        if new_mode==project["mode"]:return
        if any(project["characters"].values()) and not messagebox.askyesno("Đổi mô hình","Bỏ gán giọng mọi vai, giữ nguyên lời thoại và hiệu ứng?",parent=win):
            mode.set(project["mode"]);return
        new=d.validate_project(project);new["mode"]=new_mode;new["characters"]={name:None for name in new["characters"]}
        reset_connection();replace(new);status.set("Đã đổi mô hình · bấm Lấy giọng.")

    def launch(kind,operation):
        nonlocal busy
        if busy:return
        busy=True;status.set("Đang "+("lấy danh mục giọng…" if kind=="connect" else "căn vừa cảnh trên CPU (tối đa 2 lần thử)…" if kind=="fit" else "dựng MP4 xem thử một cảnh…" if kind=="preview" else "tạo hội thoại trên CPU…"));update()
        def worker():
            try:events.put((kind,True,operation()))
            except Exception as ex:events.put((kind,False,str(ex)))
        threading.Thread(target=worker,daemon=True).start()
    def get_voices():
        if busy:return
        folder=install.get().strip();selected_mode=project["mode"]
        if not folder:warn("Chọn thư mục Voice AI đã cài.");return
        reset_connection()
        def operation():
            connected=VoiceClient(folder)
            return connected,label_catalog(connected.catalog(selected_mode))
        launch("connect",operation)
    def recall_roles():
        if busy or not client:return
        try:new,count=d.apply_saved_roles(project,saved,voices.values());replace(new);status.set(f"Đã nạp {count} giọng vai đã lưu; không thay giọng đã gán.")
        except Exception as ex:warn(ex)

    def paste_script():
        if busy:return
        child=tk.Toplevel(win);child.title("Dán kịch bản hội thoại");child.geometry("640x430");child.transient(win);child.grab_set()
        area=ttk.Frame(child,padding=12);area.pack(fill="both",expand=True)
        ttk.Label(area,text="Mỗi dòng: Tên nhân vật: Lời thoại.").pack(anchor="w")
        row=ttk.Frame(area);row.pack(side="bottom",fill="x",pady=5)
        script_clock=tk.StringVar(master=child)
        ttk.Label(area,textvariable=script_clock,style="Muted.TLabel",wraplength=570).pack(anchor="w",pady=4)
        editor=tk.Text(area,wrap="word",height=8,padx=10,pady=5)
        if palette:editor.configure(bg=palette["field"],fg=palette["text"],insertbackground=palette["text"])
        editor.pack(fill="both",expand=True);editor.insert("1.0","\n".join(f"{line['speaker']}: {line['text']}" for line in project["lines"]))
        def count_script(_event=None):
            if _event is not None and not editor.edit_modified():return
            editor.edit_modified(False)
            try:
                draft=d.parse_script(editor.get("1.0","end-1c"),project["mode"],project)
                script_clock.set(clock_text(estimate_dialogue(draft["lines"]),scene_budget)+" · tốc độ mặc định, chưa tạo giọng")
            except ValueError:script_clock.set("Ước tính: nhập từng dòng Tên nhân vật: Lời thoại.")
        editor.bind("<<Modified>>",count_script);count_script()
        def close_child():child.destroy();win.grab_set()
        def apply():
            try:new=d.parse_script(editor.get("1.0","end-1c"),project["mode"],project)
            except ValueError as ex:messagebox.showwarning("Kịch bản",str(ex),parent=child);return
            if not messagebox.askyesno("Thay kịch bản","Giữ mã giọng của vai trùng tên; đặt lại tốc độ, khoảng nghỉ, hiệu ứng từng lượt?",parent=child):return
            replace(new,0);status.set("Đã nạp kịch bản.");close_child()
        ttk.Button(row,text="Áp dụng",style="Primary.TButton",command=apply).pack(side="left")
        ttk.Button(row,text="Hủy",command=close_child).pack(side="right")
        child.protocol("WM_DELETE_WINDOW",close_child)

    def open_project():
        if busy:return
        f=filedialog.askopenfilename(parent=win,filetypes=[("Dự án hội thoại","*.json")])
        if not f:return
        try:new=d.read_project(f)
        except Exception as ex:warn(ex);return
        if not messagebox.askyesno("Mở dự án","Thay kịch bản đang sửa bằng dự án đã chọn?",parent=win):return
        if new["mode"]!=project["mode"]:reset_connection()
        replace(new,0);status.set("Đã mở dự án; kiểm tra giọng và quyền sử dụng trước khi tạo.")
    def save_current():
        if busy:return
        f=filedialog.asksaveasfilename(parent=win,defaultextension=".json",initialfile="Hoi-thoai.json",filetypes=[("Dự án hội thoại","*.json")])
        if f:
            try:d.save_project(project,f);status.set("Đã lưu dự án hội thoại JSON.")
            except Exception as ex:warn(ex)

    def edit_turn(index):
        if busy:return None
        old=project["lines"][index] if index is not None else d.make_line(next(iter(project["characters"])),"Nhập lời thoại mới.",pause=0)
        mapping={"Chưa gán":None,**voices}
        for key in project["characters"].values():
            if key and key not in mapping.values():mapping[f"Giọng cũ (chưa nạp): {key}"]=key
        def apply(line,key):
            new=d.edit_turn(project,index,line,key)
            replace(new,index if index is not None else len(new["lines"])-1)
        try:other=estimate_dialogue([line for i,line in enumerate(project["lines"]) if i!=index])
        except ValueError:other=None
        return LineEditor(win,old,project["characters"],mapping,apply,palette=palette,
                          adding=index is None,default_pause=0 if index is None or index==len(project["lines"])-1 else .3,
                          scene_budget=scene_budget,other_seconds=other)

    def remove_selected():
        i=selected()
        if not busy and i is not None and len(project["lines"])>1:
            if messagebox.askyesno("Xóa lượt","Xóa lượt đã chọn? Không xóa giọng hoặc bản thu.",parent=win):replace(d.remove_turn(project,i),i)
    def move_selected(delta):
        i=selected()
        if not busy and i is not None and 0<=i+delta<len(project["lines"]):replace(d.move_turn(project,i,delta),i+delta)

    def generate_dialogue():
        nonlocal take
        if busy or not client:return
        try:p=d.checked_render_project(project,voices.values(),consent.get())
        except ValueError as ex:warn(ex);return
        output=filedialog.asksaveasfilename(parent=win,defaultextension="."+fmt.get(),initialfile="Hoi-thoai."+fmt.get(),filetypes=[("Âm thanh","*."+fmt.get())])
        if not output:return
        if Path(output).suffix.lower()!="."+fmt.get():warn("Đuôi tệp không khớp định dạng.");return
        connected=client;catalog=tuple(voices.values());permission=consent.get();take=None;refresh()
        launch("render",lambda:d.render_dialogue_take(connected,output,p,catalog=catalog,consent=permission))
    def auto_fit():
        if busy or not client or not take or scene_budget is None or take.audio.seconds<=scene_budget:return
        try:
            p=d.checked_render_project(project,voices.values(),consent.get())
            target=d.microfit_target(take.audio.seconds,scene_budget,fmt.get())
            if target is not None:
                # The confirmed correction is much smaller than a new TTS read.
                note=(f"Căn tinh bản thu sát giới hạn tới khoảng {target:.3f}s.\n"
                      f"Hiệu chỉnh tốc độ toàn bản thu khoảng {(take.audio.seconds/target-1)*100:.2f}% (tối đa 2%); cao độ đổi rất nhẹ.\n"
                      "Không cắt lời, không tạo lại giọng. Căn lại toàn bộ mốc SRT theo âm thanh mới.\n")
            else:
                plan=d.scene_fit_plan(p,take,scene_budget)
                changes=sum(a["speed"]!=b["speed"] or a["pause"]!=b["pause"] for a,b in zip(p["lines"],plan.project["lines"]))
                note=(f"Dự kiến {plan.estimated_seconds:.2f}s · chỉnh {changes} lượt, ưu tiên giảm nghỉ rồi tăng tốc tối đa 1,25×.\n"
                      "Tạo lại tối đa 2 lần; nếu chỉ còn vượt rất ít, căn tinh âm thanh/SRT tối đa 2% (cao độ đổi rất nhẹ).\n")
        except Exception as ex:warn(ex);return
        if not messagebox.askyesno("Căn vừa cảnh",
                f"Bản thu {take.audio.seconds:.3f}s / cảnh {scene_budget:.3f}s · {scene_delta_label(take.audio.seconds-scene_budget)}.\n"
                +note+"Chỉ lưu nếu thời lượng đo được vừa cảnh. Bản thu cũ được giữ nguyên. Tiếp tục?",parent=win):return
        output=filedialog.asksaveasfilename(parent=win,defaultextension="."+fmt.get(),
            initialfile=take.audio.path.stem+"-vua-canh."+fmt.get(),filetypes=[("Âm thanh","*."+fmt.get())])
        if not output:return
        if Path(output).suffix.lower()!="."+fmt.get():warn("Đuôi tệp không khớp định dạng.");return
        connected=client;catalog=tuple(voices.values());permission=consent.get();original=take
        launch("fit",lambda:d.fit_dialogue_take(connected,output,p,original,scene_budget,catalog=catalog,consent=permission))
    def open_timeline():
        if busy or not take:return
        try:take.verify()
        except Exception as ex:warn(ex);return
        def revise(new,index,owner):
            if busy or not client or not take:return False
            try:p=d.checked_render_project(new,voices.values(),consent.get())
            except Exception as ex:warn(ex);return False
            output=filedialog.asksaveasfilename(parent=owner,defaultextension="."+fmt.get(),
                initialfile=take.audio.path.stem+"-timeline."+fmt.get(),filetypes=[("Âm thanh","*."+fmt.get())])
            if not output:return False
            if Path(output).suffix.lower()!="."+fmt.get():warn("Đuôi tệp không khớp định dạng.");return False
            connected=client;catalog=tuple(voices.values());permission=consent.get()
            tree.selection_set(str(index));tree.see(str(index))
            launch("timeline",lambda:(p,d.render_dialogue_take(connected,output,p,catalog=catalog,consent=permission)))
            return True
        def scene_preview_job(owner):
            if busy or not take or scene_preview is None or scene_budget is None or take.audio.seconds>scene_budget:return False
            output=filedialog.asksaveasfilename(parent=owner,defaultextension=".mp4",
                initialfile=scene_preview.clip.stem+"-xem-thu-hoi-thoai.mp4",filetypes=[("Video xem thử","*.mp4")])
            if not output:return False
            current=take;launch("preview",lambda:d.render_scene_preview(scene_preview,current,output))
            return True
        return DialogueTimeline(win,project,take,selected() or 0,revise,scene_preview_job,
                                budget=scene_budget,preview_spec=scene_preview,palette=palette)

    def listen_take():
        if take and not busy:
            try:open_saved_audio(take.verify().audio.path)
            except Exception as ex:warn(ex)
    def use_take():
        if take and on_audio and not busy:
            if scene_budget is not None and take.audio.seconds>scene_budget:
                warn("Bản thu vượt phần cảnh. Chọn Căn vừa cảnh… hoặc sửa lượt thoại.");return
            try:
                result=take.verify().audio
                if on_audio(result.path,result.caption,srt=result.srt):close()
            except Exception as ex:warn(ex)
    def invalidate(*_):
        nonlocal take
        if not busy and take:
            take=None;status.set("Thiết lập đã đổi; tạo lại hội thoại.");refresh()
        else:update()
    def cleanup(event=None):
        nonlocal poll_id,closed
        if event is not None and event.widget is not win:return
        closed=True
        for var,trace in traces:
            try:var.trace_remove("write",trace)
            except tk.TclError:pass
        traces.clear()
        if poll_id is not None:
            try:win.after_cancel(poll_id)
            except tk.TclError:pass
            poll_id=None
    def close():
        if busy:messagebox.showinfo("Đang tạo hội thoại","Đợi tác vụ hoàn thành hoặc hết thời gian chờ.",parent=win);return
        cleanup();win.grab_release();win.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def poll():
        nonlocal client,voices,saved,take,busy,poll_id,problem,project
        if closed:return
        try:kind,ok,value=events.get_nowait()
        except queue.Empty:pass
        else:
            if not ok:
                status.set("Chỉnh thời lượng chưa thành công; giữ nguyên bản thu và thông số cũ." if kind in ("fit","timeline") else
                           "Xem thử chưa hoàn thành; không thay bản thu." if kind=="preview" else "Không hoàn thành.");warn(value)
            elif kind=="connect":
                client,voices=value;saved={}
                if not problem:
                    try:saved=remember_install(path,client.install)["characters"]
                    except Exception as ex:problem=str(ex)
                status.set(f"Đã kết nối · {len(voices)} giọng. Chọn lượt và gán giọng."+(" Không lưu được cấu hình." if problem else ""))
            elif kind=="fit":
                project=d.validate_project(value.project);take=value.take
                if value.correction_rate>1:
                    status.set(f"Đã căn tinh {(value.correction_rate-1)*100:.2f}%: {take.audio.seconds:.3f}s / {scene_budget:.3f}s. Âm thanh và SRT mới; nghe thử rồi Dùng cho cảnh.")
                else:status.set(f"Đã căn {take.audio.seconds:.2f}s / {scene_budget:.2f}s sau {value.attempts} lần thử. WAV/MP3 và SRT mới; nghe thử rồi Dùng cho cảnh.")
            elif kind=="preview":
                status.set("Đã lưu MP4 xem thử: "+value.name+" · Chưa gán bản thu hoặc xuất phim chính thức.")
                try:
                    from creative_studio_lite import open_local_video
                    open_local_video(value)
                except Exception as ex:warn(f"Đã lưu {value}; không mở được trình phát: {ex}")
            else:
                if kind=="timeline":project,take=value
                else:take=value
                if scene_budget is not None and take.audio.seconds>scene_budget:
                    status.set("Đã lưu bản thu và SRT nhưng vượt phần cảnh. Bấm Căn vừa cảnh… để tạo bản mới.")
                else:status.set("Đã lưu WAV/MP3 và SRT. Mốc lấy từ số khung PCM; có thể nghe và dùng cho "+("cảnh." if scene else "phim."))
            busy=False;refresh()
        poll_id=win.after(120,poll)

    choose.configure(command=choose_folder);connect.configure(command=get_voices);mode_box.bind("<<ComboboxSelected>>",change_mode)
    paste.configure(command=paste_script);load.configure(command=open_project);save.configure(command=save_current);recall.configure(command=recall_roles)
    edit.configure(command=lambda:edit_turn(selected()) if selected() is not None else None);add.configure(command=lambda:edit_turn(None))
    remove.configure(command=remove_selected);up.configure(command=lambda:move_selected(-1));down.configure(command=lambda:move_selected(1))
    generate.configure(command=generate_dialogue);listen.configure(command=listen_take);close_button.configure(command=close)
    timeline_button.configure(command=open_timeline)
    if fit:fit.configure(command=auto_fit)
    if use:use.configure(command=use_take)
    for var in (fmt,consent):traces.append((var,var.trace_add("write",invalidate)))
    tree.bind("<<TreeviewSelect>>",update);tree.bind("<Double-1>",lambda _e:edit_turn(selected()) if selected() is not None else None)
    win.bind("<Destroy>",cleanup,add="+");win.protocol("WM_DELETE_WINDOW",close)
    refresh(0)
    if smoke:
        win.update_idletasks();win.update()
        if str(generate.cget("state"))!="disabled" or len(tree.get_children())!=4:
            raise RuntimeError("Hội thoại chưa kết nối không được tạo âm thanh.")
        if use and str(use.cget("state"))!="disabled":raise RuntimeError("Hội thoại chưa có bản thu không được áp dụng.")
        if not timeline_button.instate(["disabled"]) or not timeline_button.winfo_ismapped():
            raise RuntimeError("Nút timeline chưa có bản thu mà đã hoạt động hoặc bị che.")
        if fit and (str(fit.cget("state"))!="disabled" or not fit.winfo_ismapped()):
            raise RuntimeError("Chưa có bản thu mà đã căn thời lượng hoặc nút căn bị che.")
        # Exercise the actual editor through the same save and cancel actions.
        # Test both full-size and compact windows, not just the parent workspace.
        original=d.validate_project(project)
        editor=edit_turn(1)
        editor.win.update_idletasks();editor.win.update()
        def require(condition,message):
            if not condition:raise RuntimeError(message)
        def visible(widget,viewport):
            top=widget.winfo_rooty()-viewport.winfo_rooty()
            return widget.winfo_height()>10 and top>=-1 and top+widget.winfo_height()<=viewport.winfo_height()+1
        editor.canvas.yview_moveto(0);editor.win.update_idletasks()
        require(str(editor.preset_box.cget("state"))=="readonly","Không thể chọn kiểu biến đổi giọng.")
        require(visible(editor.preset_box,editor.canvas),"Hộp kiểu giọng bị che ở kích thước mặc định.")
        editor.win.geometry("560x440");editor.win.update_idletasks();editor.win.update()
        editor.canvas.yview_moveto(1);editor.win.update_idletasks()
        require(visible(editor.params["strength"].scale,editor.canvas),"Không cuộn tới thanh cường độ được.")
        require(visible(editor.save_button,editor.win),"Nút lưu bị che ở cửa sổ nhỏ.")
        from types import SimpleNamespace
        editor.reveal(SimpleNamespace(widget=editor.preset_box));editor.win.update_idletasks()
        require(visible(editor.preset_box,editor.canvas),"Không cuộn tới kiểu biến đổi giọng được.")
        require(editor.clock.get().startswith("Lượt ≈"),"Thiếu đồng hồ trong ô lời thoại.")
        prior_clock=editor.clock.get();editor.params["speed"].move(1.25)
        require(editor.clock.get()!=prior_clock,"Đồng hồ không cập nhật khi đổi tốc độ.")
        prior_clock=editor.clock.get();editor.editor.insert("end"," Xin chào.");editor.win.update()
        require(editor.clock.get()!=prior_clock,"Đồng hồ không cập nhật khi gõ lời thoại.")
        editor.editor.delete("1.0","end");editor.editor.insert("1.0",original["lines"][1]["text"]);editor.win.update()
        editor.reset_button.invoke()
        require(editor.values()=={"speed":1,"pause":.3,"pitch":0,"volume":0,"strength":100},"Đặt lại thông số không đúng.")
        editor.preset_box.current(list(d.PRESETS).index("robot"))
        expected={"speed":.85,"pause":.7,"pitch":3.5,"volume":-2.5,"strength":65}
        for name,value in expected.items():editor.params[name].scale.set(value)
        require(editor.values()==expected,"Giá trị thanh trượt sai.")
        for name,value in expected.items():require(editor.params[name].display.get()==slider_label(name,value),"Nhãn giá trị không cập nhật.")
        editor.save_button.invoke()
        require(not editor.win.winfo_exists(),"Sửa lượt không đóng sau khi lưu.")
        line=project["lines"][1]
        require(line["speed"]==.85 and line["pause"]==.7 and line["changer"]=={"preset":"robot","pitch":3.5,"volume":-2.5,"strength":65},"Thông số/kiểu giọng không lưu.")
        require(tree.set("1","fx")==d.PRESETS["robot"],"Bảng không cập nhật hiệu ứng.")
        require(project["lines"][0]==original["lines"][0] and project["lines"][2:]==original["lines"][2:],"Sửa lượt làm đổi lượt khác.")
        require(win.grab_current()==win,"Không trả điều khiển cho cửa sổ hội thoại.")
        editor=edit_turn(1);editor.win.update_idletasks()
        require(editor.values()==expected and editor.preset.get()==d.PRESETS["robot"],"Không nạp lại thông số đã lưu.")
        editor.reset_button.invoke();editor.cancel_button.invoke()
        require(project["lines"][1]==line,"Hủy vẫn thay đổi lượt.")
        if fit and scene_budget is not None:
            from unittest.mock import patch
            client=object();voices={"Nam":"preset:v3turbo:1","Nữ":"preset:v3turbo:2"}
            project["characters"]={"Đinh":voices["Nam"],"Ninh":voices["Nữ"]}
            rows=tuple(d.TurnTiming(i,line["speaker"],line["text"],1000*(i-1),1000*i)
                       for i,line in enumerate(project["lines"],1))
            take=SimpleNamespace(audio=SimpleNamespace(seconds=scene_budget+1.14,path=Path("original.wav")),turns=rows)
            refresh()
            require(fit.instate(["!disabled"]) and use.instate(["disabled"]),"Cảnh vượt thời lượng không chặn gán hoặc không mở Căn vừa cảnh.")
            require("Vượt 1.14s" in summary.get(),"Thiếu số giây vượt cảnh.")
            with patch.object(d,"scene_fit_plan",return_value=d.FitPlan(project,scene_budget-.08,scene_budget)), \
                    patch.object(messagebox,"askyesno",return_value=False) as confirm, \
                    patch.object(filedialog,"asksaveasfilename") as choose_output:
                fit.invoke()
                require(confirm.called and not choose_output.called and not busy,"Hủy căn vừa cảnh vẫn khởi chạy.")
            take.audio.seconds=scene_budget+.003;refresh()
            require("Vượt 3 ms" in summary.get() and fit.instate(["!disabled"]) and use.instate(["disabled"]),
                    "Vượt 3 ms bị làm tròn về 0 hoặc không hiện nút căn tinh.")
            with patch.object(d,"scene_fit_plan",side_effect=AssertionError("Không cần tạo lại giọng để căn tinh")), \
                    patch.object(messagebox,"askyesno",return_value=False) as confirm, \
                    patch.object(filedialog,"asksaveasfilename") as choose_output:
                fit.invoke()
                require(confirm.called and "Căn tinh" in confirm.call_args.args[1] and not choose_output.called,
                        "Căn tinh không xác nhận đúng hoặc hủy vẫn khởi chạy.")
            take.audio.seconds=scene_budget-.2;refresh()
            require(fit.instate(["disabled"]) and use.instate(["!disabled"]),"Bản thu vừa cảnh vẫn bị chặn.")
            require(timeline_button.instate(["!disabled"]),"Đã có bản thu nhưng khóa timeline.")
            original_timing=d.validate_project(project,draft=False)
            spec=d.ScenePreviewSpec(Path("clip.mp4"),1,3,200,"9:16",25,83,())
            timeline=DialogueTimeline(win,project,take,1,lambda *_:False,lambda *_:False,budget=scene_budget,preview_spec=spec,palette=palette)
            timeline.win.update_idletasks();timeline.win.update()
            blocks=timeline.canvas.find_withtag("speech")
            require(len(blocks)==4 and len({timeline.canvas.itemcget(b,"fill") for b in blocks})==2,"Timeline thiếu lượt hoặc màu nhân vật.")
            require(timeline.preview_button.instate(["!disabled"]) and timeline.save_button.instate(["disabled"]),"Timeline bản thu đã đo không đúng trạng thái.")
            timeline.gap.scale.set(.5);timeline.speed.scale.set(1.05)
            require(timeline.changed() and timeline.status.get().startswith("Ước tính") and timeline.preview_button.instate(["disabled"]) and timeline.save_button.instate(["!disabled"]),"Chỉnh timeline không đánh dấu ước tính.")
            timeline.select(0)
            require(timeline.gap.scale.instate(["disabled"]),"Lượt đầu được phép nghỉ trước lượt ngoài timeline.")
            require(project==original_timing,"Timeline sửa trực tiếp dự án trước xác nhận.")
            timeline.reset_button.invoke()
            require(not timeline.changed() and timeline.preview_button.instate(["!disabled"]),"Bỏ chỉnh sửa không phục hồi timeline.")
            timeline.win.geometry("700x470");timeline.win.update_idletasks();timeline.win.update()
            require(visible(timeline.save_button,timeline.win) and visible(timeline.preview_button,timeline.win),"Nút timeline bị che ở cửa sổ nhỏ.")
            timeline.close();require(win.grab_current()==win,"Timeline không trả điều khiển cho hội thoại.")
        close();return
    poll_id=win.after(120,poll)
    return win
