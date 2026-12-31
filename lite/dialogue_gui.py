"""Manual prompt/JSON dialogue review in the existing production assistant."""
from dialogue_assistant import DialogueBrief,dialogue_prompt,review_candidates


def open_dialogue_assistant(parent,context=""):
    import tkinter as tk
    from tkinter import ttk,messagebox
    win=tk.Toplevel(parent);win.title("Trợ lý lời thoại · Ưu tiên diễn xuất")
    win.geometry("680x650");win.minsize(540,480);win.transient(parent)
    old=parent.grab_current();win.grab_set()
    body=ttk.Frame(win,padding=10);body.pack(fill="both",expand=True)
    tabs=ttk.Notebook(body);tabs.pack(fill="both",expand=True)
    inputs=ttk.Frame(tabs,padding=8);result=ttk.Frame(tabs,padding=8)
    tabs.add(inputs,text="Bối cảnh và diễn xuất");tabs.add(result,text="Kiểm tra lời thoại")
    fields=[]
    for label,initial in (("Bối cảnh / kịch bản",context),("Diễn xuất quan sát được (ánh mắt, nhép môi, khoảng lặng)",""),("Ý nghĩa câu thoại cần truyền tải","")):
        ttk.Label(inputs,text=label).pack(anchor="w")
        entry=tk.Text(inputs,height=3,wrap="word");entry.pack(fill="x",pady=(0,5));entry.insert("1.0",initial[:4000]);fields.append(entry)
    numbers=[]
    row=ttk.Frame(inputs);row.pack(fill="x",pady=4)
    for label,initial in (("Cảnh (giây)","8"),("Chừa đầu","0"),("Chừa cuối","2"),("Âm tiết/giây (ước tính)","3")):
        group=ttk.Frame(row);group.pack(side="left",fill="x",expand=True)
        ttk.Label(group,text=label).pack(anchor="w")
        var=tk.StringVar(value=initial);ttk.Entry(group,textvariable=var,width=7).pack(anchor="w");numbers.append(var)
    ttk.Label(inputs,text="Không tự phân tích video hay gửi dữ liệu. Sao chép prompt vào AI bạn chọn, rồi dán JSON vào tab kiểm tra.",wraplength=490).pack(anchor="w",pady=8)
    status=tk.StringVar(value="")
    def get_brief():
        return DialogueBrief(*(t.get("1.0","end-1c") for t in fields),*(float(v.get().replace(",",".")) for v in numbers))
    def copy_prompt():
        try:prompt=dialogue_prompt(get_brief())
        except ValueError as ex:messagebox.showwarning("Kiểm tra dữ liệu",str(ex),parent=win);return
        win.clipboard_clear();win.clipboard_append(prompt);tabs.select(result);status.set("Đã sao chép prompt; chỉ chia sẻ dữ liệu khi bạn tự dán.")
    ttk.Button(inputs,text="Sao chép prompt đề xuất lời thoại",command=copy_prompt).pack(anchor="w")
    ttk.Label(result,text="Dán JSON gồm 3 phương án từ AI").pack(anchor="w")
    reply=tk.Text(result,height=7,wrap="word");reply.pack(fill="both",expand=True)
    options=tk.Listbox(result,height=3,exportselection=False);options.pack(fill="x",pady=5)
    detail=tk.Text(result,height=5,wrap="word",state="disabled");detail.pack(fill="both",expand=True)
    candidates=();reviewed_brief=None
    def show(*_):
        selection=options.curselection()
        if not selection:return
        c=candidates[selection[0]]
        detail.configure(state="normal");detail.delete("1.0","end")
        detail.insert("1.0",f"{c.delivery}\n{c.reason}\nƯớc tính {c.estimate:.2f} giây / {reviewed_brief.available:.2f} giây. "+("Có thể vừa." if c.fits_estimate else "Có thể quá dài; cần rút ngắn.")+"\nChưa xác nhận bằng giọng thật hoặc khẩu hình.")
        detail.configure(state="disabled")
    def review():
        nonlocal candidates,reviewed_brief
        candidates=();reviewed_brief=None;options.delete(0,"end")
        detail.configure(state="normal");detail.delete("1.0","end");detail.configure(state="disabled")
        try:
            brief=get_brief();parsed=review_candidates(reply.get("1.0","end-1c"),brief)
        except ValueError as ex:messagebox.showwarning("Kiểm tra lời thoại",str(ex),parent=win);return
        candidates=parsed;reviewed_brief=brief
        for c in candidates:options.insert("end",("Vừa dự kiến · " if c.fits_estimate else "Quá dài dự kiến · ")+c.line)
        options.selection_set(0);show();status.set("Chọn câu phù hợp; thử giọng đọc và nghe xem trước khi dùng.")
    def copy_line():
        selection=options.curselection()
        if not selection:return
        try:
            if get_brief()!=reviewed_brief or review_candidates(reply.get("1.0","end-1c"),reviewed_brief)!=candidates:
                raise ValueError("Dữ liệu đã đổi. Kiểm tra lại trước khi sao chép.")
        except ValueError as ex:messagebox.showwarning("Kiểm tra lại",str(ex),parent=win);return
        win.clipboard_clear();win.clipboard_append(candidates[selection[0]].line);status.set("Đã sao chép lời thoại; chưa áp dụng vào cảnh.")
    options.bind("<<ListboxSelect>>",show)
    buttons=ttk.Frame(result);buttons.pack(fill="x")
    ttk.Button(buttons,text="Kiểm tra 3 phương án",command=review).pack(side="left")
    ttk.Button(buttons,text="Sao chép câu đã chọn",command=copy_line).pack(side="left",padx=5)
    ttk.Label(body,textvariable=status,wraplength=500).pack(anchor="w")
    def close():
        win.grab_release();win.destroy()
        if old is not None and old.winfo_exists():old.grab_set()
    win.protocol("WM_DELETE_WINDOW",close)
    return win
