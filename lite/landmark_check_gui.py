"""Standalone Vietnamese launcher for the unverified local landmark diagnostic."""
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from landmark_local_check import check_setup,run_diagnostic
from landmark_review import review_file


def main():
    root=tk.Tk();root.title("Creative Studio · Kiểm tra vùng môi (thử nghiệm)")
    root.geometry("700x500");root.minsize(580,450)
    body=ttk.Frame(root,padding=14);body.pack(fill="both",expand=True)
    ttk.Label(body,text="Kiểm tra kỹ thuật 2DFAN4 CPU",font=("Segoe UI",15,"bold")).pack(anchor="w")
    ttk.Label(body,text="Chỉ dùng môi trường FaceFusion đã cài. Không tải mô hình, không thay đổi video. Chưa xác nhận khẩu hình.",wraplength=620).pack(anchor="w",pady=6)
    values=[tk.StringVar() for _ in range(3)]
    def picker(i):
        choices=[[("Python","python*"),("Tất cả","*")],[("Mô hình","2dfan4.onnx"),("Tất cả","*")],[("Video","*.mp4 *.mov *.mkv *.webm *.avi")]]
        path=filedialog.askopenfilename(parent=root,filetypes=choices[i])
        if path:values[i].set(path)
    controls=[]
    for i,label in enumerate(("Python FaceFusion","Tệp 2dfan4.onnx","Clip gốc 25 fps (≤ 8 giây)")):
        row=ttk.Frame(body);row.pack(fill="x",pady=4)
        ttk.Label(row,text=label,width=25).pack(side="left")
        e=ttk.Entry(row,textvariable=values[i]);e.pack(side="left",fill="x",expand=True)
        b=ttk.Button(row,text="Chọn",command=lambda i=i:picker(i));b.pack(side="right",padx=4)
        controls.extend((e,b))
    ttk.Label(body,text="Vùng chọn nhân vật (x0 y0 x1 y1, 0–1). Toàn ảnh: 0 0 1 1; nếu nhiều mặt, thu hẹp vùng.",wraplength=620).pack(anchor="w",pady=(8,0))
    roi=tk.StringVar(value="0 0 1 1");entry=ttk.Entry(body,textvariable=roi);entry.pack(fill="x");controls.append(entry)
    notice=tk.StringVar(value="Chọn Python và mô hình, rồi kiểm tra cài đặt trước.")
    ttk.Label(body,textvariable=notice,wraplength=620,justify="left").pack(anchor="w",pady=14)
    events=queue.Queue();cancel=threading.Event();active=False
    def busy(value):
        nonlocal active
        active=value
        for c in controls:c.configure(state="disabled" if value else "normal")
        check.configure(state="disabled" if value else "normal")
        run.configure(state="disabled" if value else "normal")
        review.configure(state="disabled" if value else "normal")
        stop.configure(state="normal" if value else "disabled")
    def start(full):
        if active:return
        python,model,video=(v.get().strip() for v in values)
        if not python or not model or (full and not video):
            messagebox.showwarning("Thiếu dữ liệu","Chọn đủ tệp.",parent=root);return
        output=None
        if full:
            try:region=tuple(float(x.replace(",",".")) for x in roi.get().split())
            except ValueError:messagebox.showwarning("Vùng chọn","Nhập 4 số.",parent=root);return
            output=filedialog.asksaveasfilename(parent=root,defaultextension=".json",filetypes=[("JSON","*.json")],initialfile="Kiem-tra-vung-moi.json")
            if not output:return
        cancel.clear();busy(True);notice.set("Đang kiểm tra CPU… Có thể mất vài phút.")
        def task():
            try:
                if full:
                    document=run_diagnostic(python,model,video,output,region,cancel=cancel)
                    report=document["report"]
                    msg=f"Có hình học hợp lệ: {report['valid']}/{report['frames']} khung. Không rõ: {report['unknown']}.\nBáo cáo: {output}\nChỉ là phép đo hình học, không xác nhận lời thoại hay danh tính."
                else:
                    check_setup(python,model,cancel=cancel);msg="Đã nạp mô hình CPU và bộ dò mặt. Chưa suy luận clip."
                events.put((True,msg))
            except Exception as ex:events.put((False,str(ex)))
        threading.Thread(target=task,daemon=True).start()
    def start_review():
        if active:return
        video=values[2].get().strip()
        if not video:
            messagebox.showwarning("Thiếu clip", "Chọn đúng clip gốc đã phân tích.", parent=root);return
        report=filedialog.askopenfilename(parent=root,filetypes=[("JSON","*.json")])
        if not report:return
        labels=simpledialog.askstring("Nhãn quan sát thủ công", "Nhập khoảng chuyển tiếp giữa khung i-1 và i (25 fps).\nVí dụ 1-5:move; 6-10:still; 11:unknown\nmove = miệng chuyển động; still = ít/không chuyển động; unknown = không rõ.\nChỉ đánh dấu sau khi xem clip, không đo lời nói.",parent=root)
        if not labels:return
        cancel.clear();busy(True);notice.set("Đang đối chiếu SHA-256 và nhãn…")
        def task():
            try:
                result=review_file(report,video,labels,cancel=cancel)
                def pct(value):return "chưa đủ dữ liệu" if value is None else f"{value:.1%}"
                msg=(f"Đối chiếu được {result['compared']}/{result['labeled']} nhãn; AI không rõ: {result['model_unknown']}; nhãn không rõ: {result['manual_unknown']}.\n"
                     f"Mức đồng thuận: {pct(result['agreement'])}; độ phủ: {pct(result['coverage'])}.\n"
                     f"Khung chưa gắn nhãn: {result['unlabeled']}; điểm cần xem lại: " + ", ".join(str(x['frame']) for x in result['disagreements'][:8]) + "\nKhông phải điểm khớp khẩu hình hay độ chính xác lời nói.")
                events.put((True,msg))
            except Exception as ex:events.put((False,str(ex)))
        threading.Thread(target=task,daemon=True).start()
    row=ttk.Frame(body);row.pack(fill="x")
    check=ttk.Button(row,text="Kiểm tra cài đặt",command=lambda:start(False));check.pack(side="left")
    run=ttk.Button(row,text="Phân tích clip",command=lambda:start(True));run.pack(side="left",padx=6)
    review=ttk.Button(row,text="Đối chiếu nhãn",command=start_review);review.pack(side="left",padx=6)
    stop=ttk.Button(row,text="Dừng",command=cancel.set,state="disabled");stop.pack(side="left")
    def poll():
        try:
            while True:
                ok,msg=events.get_nowait();busy(False);notice.set(msg if ok else "Chưa hoàn thành: "+msg)
        except queue.Empty:pass
        root.after(100,poll)
    def close():
        if active:cancel.set();notice.set("Đang dừng. Chờ tiến trình kết thúc trước khi đóng.")
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close);root.after(100,poll);root.mainloop()


if __name__=="__main__":main()
