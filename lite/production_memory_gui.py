"""Explicit approval and replay of export settings; no background collection."""
from production_memory import (memory_folder,list_records,approve_export,revoke_record,
                               recommendation,settings_text)


def open_production_memory(parent,palette,last_export,context,on_apply,*,smoke=False):
    import tkinter as tk
    from tkinter import ttk,messagebox
    window=tk.Toplevel(parent);window.title("Bộ nhớ kinh nghiệm sản xuất")
    window.geometry("640x460");window.minsize(530,380);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    folder=memory_folder() if not smoke else None
    items={};labels=[];suggestion=None
    status=tk.StringVar();details=tk.StringVar(value="Chọn một đánh giá để xem thiết lập.")
    note=ttk.Label(body,text="Chỉ học từ phim bạn xác nhận hài lòng. Không lưu đường dẫn, lời thoại hoặc video.",style="Muted.TLabel",wraplength=570);note.pack(anchor="w",pady=(0,6))
    recent=tk.StringVar(value=settings_text(last_export["settings"]) if last_export else "Chưa xuất phim thành công trong phiên này.")
    ttk.Label(body,text="Phim xuất thành công gần nhất",style="Heading.TLabel").pack(anchor="w")
    recent_label=ttk.Label(body,textvariable=recent,wraplength=570);recent_label.pack(anchor="w",pady=(3,5))
    row=ttk.Frame(body);row.pack(fill="x")
    name=tk.StringVar(value=("Phim "+last_export["settings"]["ratio"]) if last_export else "")
    ttk.Entry(row,textvariable=name).pack(side="left",fill="x",expand=True)
    def remember():
        if not last_export:return
        if not messagebox.askyesno("Ghi nhớ","Bạn xác nhận hài lòng với phim vừa xuất? Lưu duy nhất thiết lập đã dùng, không lưu tệp phim.",parent=window):return
        try:value=approve_export(folder,last_export,name.get());refresh(value["id"])
        except (ValueError,OSError) as error:messagebox.showerror("Bộ nhớ",str(error),parent=window)
    save=ttk.Button(row,text="Hài lòng · Ghi nhớ",command=remember);save.pack(side="right",padx=(6,0))
    ttk.Separator(body).pack(fill="x",pady=8)
    ttk.Label(body,text="Kinh nghiệm đã lưu",style="Heading.TLabel").pack(anchor="w")
    area=ttk.Frame(body);area.pack(fill="both",expand=True,pady=4)
    listing=tk.Listbox(area,height=5,exportselection=False,bg=palette["field"],fg=palette["text"],selectbackground=palette["selection"],
                      selectforeground=palette["text"],highlightthickness=0,borderwidth=0,font=("Segoe UI",10))
    scroll=ttk.Scrollbar(area,command=listing.yview);listing.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right",fill="y");listing.pack(side="left",fill="both",expand=True)
    def selected():
        indices=listing.curselection()
        return items[labels[indices[0]]] if indices and indices[0]<len(labels) else None
    def select(*_):
        value=selected()
        details.set(settings_text(value["settings"]) if value else "Chọn một đánh giá để xem thiết lập.")
        for button in (use,remove):button.configure(state="normal" if value else "disabled")
    listing.bind("<<ListboxSelect>>",select)
    details_label=ttk.Label(body,textvariable=details,wraplength=570);details_label.pack(anchor="w",pady=(0,5))
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply(value):
        if on_apply(value,window):close()
    def revoke():
        value=selected()
        if not value:return
        if not messagebox.askyesno("Bỏ đánh giá",f"Bỏ '{value['name']}' khỏi bộ nhớ? Không xóa phim.",parent=window):return
        try:revoke_record(folder,value);refresh()
        except (ValueError,OSError) as error:messagebox.showerror("Bộ nhớ",str(error),parent=window)
    row=ttk.Frame(footer);row.pack(fill="x")
    use=ttk.Button(row,text="Dùng thiết lập chọn",command=lambda:apply(selected()["settings"]) if selected() else None);use.pack(side="left")
    remove=ttk.Button(row,text="Bỏ đánh giá",command=revoke);remove.pack(side="left",padx=5)
    suggest=ttk.Button(row,text="Dùng gợi ý",style="Primary.TButton",command=lambda:apply(suggestion[0]) if suggestion else None);suggest.pack(side="right")
    status_label=ttk.Label(footer,textvariable=status,wraplength=570);status_label.pack(anchor="w",pady=(6,0))
    def resize(event):
        for label in (note,recent_label,details_label,status_label):label.configure(wraplength=max(200,event.width-12))
    body.bind("<Configure>",resize)
    def refresh(select_id=None):
        nonlocal items,labels,suggestion
        try:
            items,invalid=list_records(folder) if folder is not None else ({},0)
            suggestion=recommendation(items.values(),context)
        except (ValueError,OSError) as error:
            items={};invalid=0;suggestion=None;status.set(str(error))
        else:
            status.set(f"{len(items)} đánh giá"+(f" · {invalid} tệp lỗi được giữ nguyên" if invalid else "")+
                (f" · Gợi ý: {suggestion[1]}/{suggestion[2]} phim cùng kiểu âm thanh chọn thiết lập giống nhau." if suggestion else " · Chưa đủ đánh giá đồng thuận cho kiểu âm thanh hiện tại."))
        labels=sorted(items,key=lambda k:items[k]["name"].casefold())
        listing.delete(0,"end")
        for key in labels:listing.insert("end",items[key]["name"]+" · "+items[key]["settings"]["ratio"]+" · "+key[:8])
        if select_id in labels:listing.selection_set(labels.index(select_id))
        select()
        save.configure(state="normal" if last_export and last_export["id"] not in items else "disabled")
        suggest.configure(state="normal" if suggestion else "disabled")
    refresh();window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if not save.instate(["disabled"]) or not use.winfo_ismapped():raise RuntimeError("Production memory not ready")
        close()

def open_movie_receipt(parent,palette,receipt,on_play,*,folder=None,smoke=False):
    """Review a completed automatic export before saving its settings."""
    import tkinter as tk
    from tkinter import ttk,messagebox
    from pathlib import Path
    from production_memory import verify_movie_receipt,approve_movie_receipt
    folder=Path(folder) if folder is not None else memory_folder()
    window=tk.Toplevel(parent);window.title("Kinh nghiệm phim vừa xuất")
    window.geometry("580x300");window.minsize(460,260);window.transient(parent)
    previous=parent.grab_current();window.grab_set()
    body=ttk.Frame(window,padding=14);body.pack(fill="both",expand=True)
    ttk.Label(body,text=receipt.movie.name,style="Heading.TLabel",wraplength=510).pack(anchor="w")
    ttk.Label(body,text=settings_text(receipt.export["settings"]),wraplength=510).pack(anchor="w",pady=8)
    status=tk.StringVar(value="Mở phim để xem lại. Chỉ lưu thiết lập khi bạn xác nhận hài lòng.")
    name=tk.StringVar(value="Phim "+receipt.export["settings"]["ratio"])
    ttk.Label(body,text="Tên kinh nghiệm").pack(anchor="w")
    ttk.Entry(body,textvariable=name).pack(fill="x",pady=(3,8))
    actions=ttk.Frame(body);actions.pack(fill="x")
    viewed=False
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def refresh():
        try:verify_movie_receipt(receipt)
        except (ValueError,OSError) as error:
            status.set(str(error));play_button.configure(state="disabled");save_button.configure(state="disabled");return
        play_button.configure(state="normal")
        existing=folder/(receipt.export["id"]+".json")
        if existing.exists() or existing.is_symlink():
            status.set("Lần xuất này đã có mục kinh nghiệm; không ghi đè.")
            save_button.configure(state="disabled")
        else:save_button.configure(state="normal" if viewed else "disabled")
    def play():
        nonlocal viewed
        try:on_play(verify_movie_receipt(receipt))
        except Exception as error:
            viewed=False;status.set("Không mở được phim: "+str(error));refresh();return
        viewed=True;status.set("Xem phim trong trình phát. Nếu hài lòng, quay lại và bấm Ghi nhớ.");refresh()
    def remember():
        if not viewed:return
        if not messagebox.askyesno("Ghi nhớ kinh nghiệm","Bạn đã xem và hài lòng với phim vừa xuất? "
            "Chỉ lưu các thiết lập hậu kỳ thực tế, không lưu tệp phim hoặc lời thoại.",parent=window):return
        try:approve_movie_receipt(folder,receipt,name.get())
        except (ValueError,OSError) as error:status.set(str(error));refresh();return
        refresh();status.set("Đã ghi nhớ. Có thể dùng lại trong Trợ lý sản xuất và Tạo phim tự động.")
    play_button=ttk.Button(actions,text="Xem phim",command=play);play_button.pack(side="left")
    save_button=ttk.Button(actions,text="Hài lòng · Ghi nhớ",style="Primary.TButton",command=remember);save_button.pack(side="left",padx=6)
    ttk.Button(actions,text="Đóng",command=close).pack(side="right")
    ttk.Label(body,textvariable=status,wraplength=510,style="Muted.TLabel").pack(anchor="w",pady=10)
    refresh();window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        from unittest.mock import patch
        window.update_idletasks();window.update()
        if not save_button.instate(["disabled"]):raise RuntimeError("Movie must be opened before approval")
        play_button.invoke()
        if save_button.instate(["disabled"]):raise RuntimeError("Movie review did not enable approval")
        with patch.object(messagebox,"askyesno",return_value=False):save_button.invoke()
        if (folder/(receipt.export["id"]+".json")).exists():raise RuntimeError("Rejected approval was saved")
        with patch.object(messagebox,"askyesno",return_value=True):save_button.invoke()
        if not (folder/(receipt.export["id"]+".json")).is_file() or not save_button.instate(["disabled"]):
            raise RuntimeError("Movie experience approval was not saved once")
        close()
