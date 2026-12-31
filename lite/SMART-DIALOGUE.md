# Trợ lý lời thoại — ưu tiên diễn xuất

Trong Trợ lý sản xuất → Quy trình → Trợ lý lời thoại · Ưu tiên diễn xuất, nhập bối cảnh, diễn xuất quan sát được, ý nghĩa lời thoại, thời lượng cảnh, khoảng chừa đầu/cuối và tốc độ đọc ước tính. Sao chép prompt vào AI bạn chọn, dán JSON ba phương án vào tab kiểm tra, chọn và sao chép lời thoại. Không tự gửi dữ liệu, không sửa video hoặc lời thoại dự án, không tạo giọng tự động.

Ví dụ thử nghiệm: cảnh cà phê 8 giây, chừa 2 giây cuối, ánh mắt trìu mến và cúi nhẹ. Câu đã được người dùng đánh giá hợp với diễn xuất: “Anh biết không… ở bên anh, em thấy vui lắm.” Ước lượng dựa trên số nhóm âm tiết viết và dấu câu; không suy luận cảm xúc từ video, không đánh giá khớp môi, không thay thế đo thời lượng TTS và duyệt của người dùng. Kết quả AI là đề xuất, không phải sự thật về video. Trường hợp mỉa mai hoặc cố che giấu cảm xúc cần xem trong ngữ cảnh. Giữ cảnh gốc và chỉ tinh chỉnh khẩu hình khi cần.

Kiểm thử cấu trúc, thời lượng và hồi quy khẩu hình: từ thư mục lite chạy python -m unittest -v test_dialogue_assistant test_mouth_blend_preview. Cần kiểm tra GUI trên máy Windows trước khi phát hành.
