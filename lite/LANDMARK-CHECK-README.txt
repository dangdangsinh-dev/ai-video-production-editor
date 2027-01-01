CREATIVE STUDIO — KIỂM TRA LANDMARK CPU (THỬ NGHIỆM ĐỘC LẬP)

Đây không phải bản cập nhật Creative Studio chính thức; không ghi đè chương trình đang dùng.
Không có model hoặc thư viện đi kèm. Chỉ đọc clip và model đã có trên máy. Không tải thêm.
Chưa kiểm chứng giao diện Windows hoặc suy luận FaceFusion thật; kiểm thử trên Linux với dữ liệu giả lập.

1. Giải nén toàn bộ ZIP vào thư mục riêng.
2. Mở START-LANDMARK-CHECK.cmd (cần Python 3.12 hoặc Python có Tkinter).
3. Chọn python.exe trong môi trường FaceFusion đã dùng để chạy khẩu hình.
4. Chọn tệp 2dfan4.onnx có sẵn; thường trong thư mục FaceFusion/.assets/models.
   Nếu không thấy, chưa tải thêm, báo lại kết quả.
5. Bấm Kiểm tra cài đặt. Thành công chỉ nghĩa là mô hình CPU và bộ dò mặt đã được nạp.
6. Chọn video GỐC 25 fps, tối đa 8,2 giây (không dùng video đối chiếu hai nửa).
   Nếu nhiều người, khai báo vùng nhân vật theo tỷ lệ 0..1. Ví dụ 0.4 0 1 1
   chỉ xét phía phải hình, không phải lựa chọn mặc định cho mọi clip.
7. Bấm Phân tích clip, chọn tên JSON mới. Chờ hoặc bấm Dừng nếu cần.
8. Gửi JSON cho trợ lý để đánh giá số khung có/không có dữ liệu. Không nhập JSON vào dự án.
   Báo cáo không chứa hình ảnh, chỉ chứa số liệu hình học vùng môi, trạng thái và dấu SHA-256.
   Chỉ chia sẻ khi bạn muốn. Không khẳng định nhận dạng nhân vật hoặc khớp lời thoại.

Không tự thay đổi nguồn, video, giọng đọc và không tự chỉnh khẩu hình.

5. Đối chiếu nhãn: chọn lại clip gốc, bấm Đối chiếu nhãn và chọn JSON kết quả.
   Nhập các khoảng chuyển tiếp đã quan sát, ví dụ 1-5:move; 6-10:still; 11:unknown.
   Khung i so với i-1 (25 fps); 25 tương ứng 1 giây. Không đánh dấu khung 0.
   move = miệng chuyển động; still = ít/không chuyển động; unknown = không rõ.
   Không phải đánh giá lời thoại, không dùng tự động chỉnh khẩu hình.
   Chỉ dùng để so sánh các chuyển tiếp có nhãn; giữ riêng trường hợp không rõ.
