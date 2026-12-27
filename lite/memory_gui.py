"""Portable project-specific character memory editor, independent from AI provider."""
from __future__ import annotations

from character_memory import editor_lines,parse_editor,load_memory,save_memory,validate_memory


def open_memory_editor(parent,memory,on_apply,palette,*,on_attach=None,smoke=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    window=tk.Toplevel(parent)
    window.title("Bộ nhớ nhân vật và dự án")
    window.geometry("660x510")
    window.minsize(540,430)
    window.transient(parent)
    previous=parent.grab_current()
    window.grab_set()
    body=ttk.Frame(window,padding=12);body.pack(fill="both",expand=True)
    footer=ttk.Frame(body);footer.pack(side="bottom",fill="x")
    ttk.Label(body,text="Nhân vật (tối đa 8)",style="Section.TLabel").pack(anchor="w")
    ttk.Label(body,text="Mỗi dòng: Tên | Ngoại hình | Trang phục | Tính cách",wraplength=510).pack(anchor="w",pady=(0,4))
    def text_area(height):
        frame=ttk.Frame(body);frame.pack(fill="both",expand=True)
        text=tk.Text(frame,height=height,width=1,wrap="word",padx=12,pady=5,
            bg=palette["field"],fg=palette["text"],insertbackground=palette["text"],font=("Segoe UI",11))
        scroll=ttk.Scrollbar(frame,orient="vertical",command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");text.pack(side="left",fill="both",expand=True)
        return text
    profiles=text_area(5)
    ttk.Label(body,text="Ghi chú dự án: bối cảnh, phong cách, tính liên tục",style="Section.TLabel").pack(anchor="w",pady=(8,4))
    notes=text_area(4)
    status=tk.StringVar(value="Chỉ dùng văn bản; chưa lưu hoặc nhận dạng khuôn mặt.")
    def populate(value):
        value=validate_memory(value)
        profiles.delete("1.0","end");profiles.insert("1.0",editor_lines(value))
        notes.delete("1.0","end");notes.insert("1.0",value["notes"])
    def current():
        return parse_editor(profiles.get("1.0","end-1c"),notes.get("1.0","end-1c"))
    def close():
        window.grab_release();window.destroy()
        if previous is not None and previous.winfo_exists():previous.grab_set()
    def apply():
        try:value=current()
        except ValueError as error:
            messagebox.showwarning("Kiểm tra bộ nhớ",str(error),parent=window);return
        on_apply(value);close()
    def attach():
        try:value=current()
        except ValueError as error:
            messagebox.showwarning("Kiểm tra bộ nhớ",str(error),parent=window);return
        if not messagebox.askyesno("Gắn bộ nhớ vào cảnh",
            "Cập nhật khối ràng buộc trong prompt của danh sách đang mở? Chỉ cảnh có prompt thay đổi được đánh dấu làm lại. "
            "Không sửa video nguồn.",parent=window):return
        try:on_attach(value)
        except ValueError as error:
            messagebox.showwarning("Gắn bộ nhớ vào cảnh",str(error),parent=window);return
        close()
    def load():
        path=filedialog.askopenfilename(parent=window,filetypes=[("Bộ nhớ JSON","*.json")])
        if not path:return
        try:value=load_memory(path)
        except (ValueError,OSError) as error:
            messagebox.showerror("Không mở được bộ nhớ",str(error),parent=window);return
        if not messagebox.askyesno("Mở bộ nhớ","Thay nội dung đang chỉnh trong cửa sổ này?",parent=window):return
        populate(value);status.set("Đã mở bộ nhớ. Bấm Áp dụng để dùng khi lập cảnh.")
    def save():
        try:value=current()
        except ValueError as error:
            messagebox.showwarning("Kiểm tra bộ nhớ",str(error),parent=window);return
        path=filedialog.asksaveasfilename(parent=window,defaultextension=".json",
            initialfile="bo-nho-nhan-vat.json",filetypes=[("Bộ nhớ JSON","*.json")])
        if not path:return
        try:save_memory(path,value)
        except (ValueError,OSError) as error:
            messagebox.showerror("Không lưu được bộ nhớ",str(error),parent=window);return
        status.set("Đã lưu bản riêng. Bấm Áp dụng để dùng khi lập cảnh.")
    row=ttk.Frame(footer);row.pack(fill="x",pady=8)
    ttk.Button(row,text="Mở JSON",command=load).pack(side="left")
    ttk.Button(row,text="Lưu JSON mới",command=save).pack(side="left",padx=5)
    use=ttk.Button(row,text="Áp dụng",style="Primary.TButton",command=apply);use.pack(side="right")
    ttk.Button(row,text="Hủy",command=close).pack(side="right",padx=5)
    if on_attach is not None:
        attach_button=ttk.Button(footer,text="Gắn vào cảnh hiện có",command=attach)
        attach_button.pack(anchor="e",pady=(0,4))
    ttk.Label(footer,textvariable=status,wraplength=510).pack(anchor="w")
    ttk.Label(footer,text="Áp dụng: dùng cho lần lập cảnh mới; Gắn vào cảnh: chèn văn bản vào prompt hiện có. Không gửi ảnh; khi sao chép prompt, dữ liệu bộ nhớ đi cùng.",wraplength=510,style="Muted.TLabel").pack(anchor="w")
    populate(memory)
    window.protocol("WM_DELETE_WINDOW",close)
    if smoke:
        window.update_idletasks();window.update()
        if current()!=validate_memory(memory):
            raise RuntimeError("Character memory editor did not preserve data")
        if not use.winfo_ismapped() or use.winfo_height()<2:
            raise RuntimeError("Character memory editor Apply button is not visible")
        if on_attach is not None:
            if not attach_button.winfo_ismapped():raise RuntimeError("Attach continuity control not visible")
            from unittest.mock import patch
            with patch.object(messagebox,"askyesno",return_value=True):attach_button.invoke()
        else:close()
