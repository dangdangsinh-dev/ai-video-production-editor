# Creative Studio Lite — thử nghiệm kỹ thuật

Ứng dụng độc lập bằng Python chuẩn + FFmpeg có sẵn trên máy. Không dùng Electron, không tải mô hình hoặc thư viện web, không gọi mạng, không sử dụng AI trả phí. Không cài hoặc thay thế bản Creative Studio cũ.

## Chạy trên Windows
- Python 3.10+ có Tkinter, FFmpeg và FFprobe từ nguồn đáng tin cậy, đặt trong PATH.
- Trong thư mục này chạy `python creative_studio_lite.py`. Chọn nhiều clip, tỷ lệ, giữ/tắt âm thanh gốc hoặc chọn âm thanh mới, bấm Dựng và xuất MP4.
- Lệnh mẫu: `python creative_studio_lite.py shot-001.mp4 shot-002.mp4 --out phim.mp4 --ratio 9:16 --mute`
- Không ghi đè file đã có. Không thay đổi video nguồn. Chọn tên mới cho phim xuất.
- Kiểm thử: `python -m unittest -v test_lite.py` (cần FFmpeg/FFprobe trong PATH).

Đây là prototype dựng cục bộ, chưa tích hợp AI điều phối, thư viện Skill, chuyển cảnh, tạo giọng hay phụ đề; chưa kiểm thử GUI trên Windows. Không kèm Python hoặc FFmpeg dưới dạng file thực thi.
