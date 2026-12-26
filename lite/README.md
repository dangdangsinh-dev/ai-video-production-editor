# Creative Studio Lite — thử nghiệm kỹ thuật

Ứng dụng độc lập bằng Python chuẩn + FFmpeg có sẵn trên máy. Không dùng Electron, không tự tải mô hình hoặc thư viện web, không sử dụng AI trả phí. Phần dựng phim chạy ngoại tuyến; AI lập cảnh tùy chọn chỉ kết nối Ollama tại 127.0.0.1:11434. Không cài hoặc thay thế bản Creative Studio cũ.

## Chạy trên Windows
- Python 3.10+ có Tkinter, FFmpeg và FFprobe từ nguồn đáng tin cậy, đặt trong PATH.
- Trong thư mục này chạy `python creative_studio_lite.py`. Chọn nhiều clip, tỷ lệ, giữ/tắt âm thanh gốc hoặc chọn âm thanh mới, bấm Dựng và xuất MP4.
- Lệnh mẫu: `python creative_studio_lite.py shot-001.mp4 shot-002.mp4 --out phim.mp4 --ratio 9:16 --mute`
- Không ghi đè file đã có. Không thay đổi video nguồn. Chọn tên mới cho phim xuất.
- Kiểm thử: `python -m unittest -v test_lite.py test_planner.py test_workflow.py` (cần FFmpeg/FFprobe trong PATH).

## Dựng theo lệnh và phụ đề
- Chọn toàn bộ clip, chọn MP3/WAV nếu thay âm thanh, chọn phụ đề SRT UTF-8 nếu cần. Câu lệnh mẫu: “Dựng 5 clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16; chèn phụ đề; xuất MP4”.
- Bấm Dựng theo lệnh, kiểm tra kế hoạch rồi xác nhận. Đây là bộ lệnh cục bộ có giới hạn, không phải AI hiểu lệnh tự do.
- Phụ đề được chèn trực tiếp vào hình ảnh; cần FFmpeg có bộ lọc subtitles/libass. Lưu tên MP4 mới; không ghi đè. Phần mềm từ chối SRT sai mốc hoặc dài hơn video.
- CLI thêm `--subtitles captions.srt` hoặc `--command "Dựng 5 clip theo tên; chèn phụ đề; xuất MP4"`.

## Chuyển cảnh mờ chồng
- Chọn Không (mặc định), 0,2 / 0,3 / 0,5 giây; tự áp dụng vào mọi điểm nối. Khi giữ tiếng gốc, phần âm thanh cũng mờ chồng đồng thời.
- Mỗi điểm nối rút ngắn phim đúng thời lượng chồng. Ví dụ 5 clip × 8 giây, chuyển cảnh 300ms → 38,8 giây. Tệp âm thanh mới và phụ đề phải khớp thời gian mới; không tự dịch mốc lời thoại. Nếu phải giữ nguyên 40 giây, chọn Không.
- Cần từ 2 clip và mỗi clip phải dài hơn hai lần thời lượng mờ chồng. Cần FFmpeg có xfade/acrossfade. Đây là hiệu ứng dựng cục bộ, không tạo thêm hình ảnh bằng AI.
- CLI: `--transition-ms 300`, hoặc câu lệnh “Dựng 5 clip theo tên; chuyển cảnh 300ms; xuất MP4”. Các mức: 200ms, 300ms, 500ms hoặc không chuyển cảnh.

## AI lập cảnh (tùy chọn)
- Giữ tất cả tệp nguồn cùng thư mục, mở ứng dụng, chọn AI lập cảnh.
- Cần Ollama và mô hình GGUF cài riêng. Tắt Ollama Cloud và khởi động lại trước khi nhập ý tưởng. Xem https://docs.ollama.com/faq — phần mềm không tự xác minh cài đặt cloud.
- Chọn chủ đề trong 13 kỹ năng, số cảnh, tỷ lệ; tìm mô hình trên máy rồi bấm AI tạo cảnh. Xem kết quả và lưu JSON hoặc prompt TXT. Clip vẫn cần được tạo ở công cụ tương ứng rồi nhập vào mục dựng phim.
- Kiểm thử Ollama sử dụng mô phỏng API, chưa xác minh chất lượng đầu ra mô hình thật. Chưa có AI tự tạo clip, giọng nói hay tự nhận dạng phụ đề; có thể nhập SRT để ghép tự động. Không kèm Python, Ollama hoặc FFmpeg dưới dạng file thực thi.
