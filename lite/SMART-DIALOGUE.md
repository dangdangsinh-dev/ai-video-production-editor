# Trợ lý lời thoại — ưu tiên diễn xuất

Trong Trợ lý sản xuất → Quy trình → Trợ lý lời thoại · Ưu tiên diễn xuất, nhập bối cảnh, diễn xuất quan sát được, ý nghĩa lời thoại, thời lượng cảnh, khoảng chừa đầu/cuối và tốc độ đọc ước tính. Sao chép prompt vào AI bạn chọn, dán JSON ba phương án vào tab kiểm tra, chọn và sao chép lời thoại. Không tự gửi dữ liệu, không sửa video hoặc lời thoại dự án, không tạo giọng tự động.

Ví dụ thử nghiệm: cảnh cà phê 8 giây, chừa 2 giây cuối, ánh mắt trìu mến và cúi nhẹ. Câu đã được người dùng đánh giá hợp với diễn xuất: “Anh biết không… ở bên anh, em thấy vui lắm.” Ước lượng dựa trên số nhóm âm tiết viết và dấu câu; không suy luận cảm xúc từ video, không đánh giá khớp môi, không thay thế đo thời lượng TTS và duyệt của người dùng. Kết quả AI là đề xuất, không phải sự thật về video. Trường hợp mỉa mai hoặc cố che giấu cảm xúc cần xem trong ngữ cảnh. Giữ cảnh gốc và chỉ tinh chỉnh khẩu hình khi cần.

Kiểm thử cấu trúc, thời lượng và hồi quy khẩu hình: từ thư mục lite chạy python -m unittest -v test_dialogue_assistant test_mouth_blend_preview. Cần kiểm tra GUI trên máy Windows trước khi phát hành.

## Đo bản giọng đọc thực tế

Tab **Đo giọng đọc**: chọn WAV/MP3/M4A/AAC/FLAC/OGG/Opus của cảnh (tối đa 60 giây), bấm đo. FFmpeg giải mã PCM mono 16 kHz, không ghi vào nguồn. Đo thời lượng tệp và khoảng từ khung RMS 20 ms đầu đến khung cuối đạt -45 dBFS; giữ nguyên khoảng ngừng giữa hai mốc. So với khoảng thoại khai báo (thời lượng cảnh trừ chừa đầu/cuối), phân biệt đã nằm đúng khoảng, có thể vừa nếu căn chỉnh, quá dài hoặc không đủ tín hiệu. Tệp có thể dài hơn do khoảng im lặng; chưa có tự cắt, dời hoặc đổi tốc độ. Mốc RMS không phải nhận diện lời nói, âm vị hay nhép môi, có thể bị ảnh hưởng bởi âm lượng, tiếng ồn và nhạc. Dùng bản giọng riêng và nghe xem trước khi dùng.

## Căn thử giọng theo khoảng nhép môi quan sát

Trong tab Đo giọng đọc, nhập tùy chọn các khoảng nhép môi **quan sát thủ công**, ví dụ `0.8-2.0; 2.4-3.8` (giây từ đầu cảnh, khoảng không chồng lấn và phải nằm trong phần dành cho thoại). Đánh dấu chỉ những đoạn thực sự có ý nói, không đánh đồng nụ cười hoặc chuyển động mặt với nói.

Công cụ đếm số khung RMS 20 ms có tâm nằm trong khoảng được đánh dấu; thử dịch toàn bộ tín hiệu trên lưới 20 ms, tối đa ±1 giây. Giữ trọn phần có tín hiệu trong khoảng dành cho thoại; nếu đã nằm đúng khoảng và lợi ích dưới 5% tổng khung có tín hiệu thì không đề xuất dịch. Chọn độ dịch nhỏ nhất khi bằng điểm. Không tự sửa, cắt, tăng tốc hoặc áp dụng. Số khung trùng khoảng **không phải điểm khớp khẩu hình**; không đọc âm tiết hoặc tự nhận diện miệng. Cần xem nghe, cân nhắc sửa câu hoặc khoảng ngừng thay vì sửa biểu cảm.

## Thử nghiệm kỹ thuật: theo dõi vùng miệng có mốc

`mouth_motion_probe.py` là công cụ chẩn đoán độc lập, chưa tích hợp GUI hoặc gói Windows. Không cần landmark model, dùng FFmpeg và Python chuẩn. Chỉ thử với clip cục bộ tối đa 8,2 giây; cần mốc thủ công [frame 25fps,x,y,rx,ry] theo pixel video gốc tại khung 0, ít nhất mỗi 25 khung và sau cắt cảnh hoặc mất theo dõi. Đo khác biệt độ sáng trong vùng miệng sau khi bù dịch chuyển ước lượng từ vùng phía trên. Nếu ảnh ít chi tiết, mẫu mơ hồ, nghi cắt cảnh hoặc hết hạn mốc thì đánh dấu không theo dõi. Không tự chuyển khung mất dấu thành im lặng. JSON báo mốc, chuyển động và trạng thái từng khung; các khoảng `windows` chỉ là ứng viên chuyển động, không phải mốc lời nói.

```
python mouth_motion_probe.py original.mp4 seeds.json
python -m unittest -v test_mouth_motion_probe
```

Kết quả thực nghiệm 31/12/2026: cảnh Ninh 200 khung, với hai mốc đầu cảnh chỉ giữ được 50 khung do giới hạn thời gian mốc. Với chín mốc, thuật toán trả tâm ở 200 khung nhưng độ lệch trung bình khoảng 5,3 pixel trên ảnh giảm 203×360 tại chín mốc thủ công không đưa vào bộ theo dõi (mốc thủ công chỉ gần đúng, không phải ground truth); lớn nhất khoảng 10,8 pixel. Ngưỡng chuyển động mặc định không tìm được khoảng liên tục đủ dài. **Chưa phù hợp để suy ra nhép môi, không tự dùng vào chỉnh hình hoặc căn giọng.** Bước sau cần landmark môi thực sự và kiểm thử có nhãn; giữ cách duyệt thủ công hiện tại làm mặc định.

## Thử nghiệm landmark 68 điểm (chưa nghiệm thu mô hình)

`mouth_landmarks.py` dùng hình học 68 điểm (iBUG): độ mở môi trong và chiều rộng miệng được chuẩn hóa theo khoảng cách giữa mắt; giảm nhiễu bằng trung vị lân cận, không nối qua khung thiếu dữ liệu. Kiểm tra điểm hữu hạn, hình học hợp lệ, độ tin cậy; không suy ra lời nói hoặc cảm xúc. Nụ cười, góc mặt, occlusion và nhiễu vẫn có thể làm thay đổi hình học.

Cầu nối CLI thử nghiệm sử dụng Python FaceFusion **đã cài** (OpenCV, NumPy và ONNX Runtime CPU), file 2dfan4.onnx đã có trên máy, không gọi hàm pre-check tải model, không tự tải/cài. Mô hình phải phù hợp định dạng input/output kiểm tra tại runtime. Dò mặt chính diện trong vùng lựa chọn bằng cascade có sẵn của OpenCV; bỏ khung không thấy đúng một mặt, nghi cắt cảnh hoặc điểm không hợp lệ. Không xác nhận danh tính người nói. Chỉ nhận clip 25fps tối đa 205 khung. Tài liệu FaceFusion về lựa chọn mô hình: https://docs.facefusion.io/usage/cli-arguments/face-landmarker ; tham chiếu định dạng model: https://github.com/facefusion/facefusion/blob/master/facefusion/face_landmarker.py (API upstream có thể đổi).

Ví dụ (PowerShell; thay đường dẫn thực tế, ROI chuẩn hóa 0..1, chỉ chọn vùng có nhân vật cần phân tích):

```powershell
& "C:\path\to\FaceFusionPython\python.exe" .\mouth_landmarks.py "C:\clips\original.mp4" "C:\facefusion\.assets\models\2dfan4.onnx" --roi 0.4 0 1 0.8
```

Không chỉnh hoặc ghi video; JSON chỉ phục vụ kiểm tra. Không dùng kết quả vào chỉnh khẩu hình tự động. Máy kiểm thử hiện tại không có ONNX Runtime/OpenCV hoặc trọng số; kiểm thử mới chỉ xác minh hình học giả lập, dữ liệu thiếu/không hợp lệ, cửa sổ chuyển động và đường dẫn/ROI. Cần kiểm chứng tương thích với phiên bản FaceFusion của người dùng, đo chất lượng trên clip Ninh và kiểm tra góc nghiêng trước khi tích hợp. Không thêm vào gói Windows cho tới khi kiểm chứng.

### Gói kiểm tra độc lập

Thư mục lite có `START-LANDMARK-CHECK.cmd`, `landmark_check_gui.py`, `landmark_local_check.py` và hướng dẫn `LANDMARK-CHECK-README.txt`. Chọn Python, mô hình và clip trên máy; chạy subprocess CPU có giới hạn thời gian/dừng, không gọi shell hay tải mô hình. SHA-256 trước/sau cho nguồn và model, kiểm tra lại báo cáo hình học và xuất JSON độc quyền, không ghi đè. Thử nghiệm child giả lập đã kiểm tra nguồn không đổi, báo cáo và hủy; chưa chạy FaceFusion thật hoặc kiểm thử GUI Windows. Gói độc lập, không phải bản phát hành Studio.

### Đối chiếu với nhãn quan sát (thử nghiệm)

Trong gói kiểm tra độc lập, chọn đúng clip gốc, bấm **Đối chiếu nhãn**, chọn JSON đã tạo và nhập các khoảng chuyển tiếp đã xem thủ công. Ví dụ `1-5:move; 6-10:still; 11:unknown`. Khung đánh số từ 0, chuyển tiếp i so sánh khung i-1 với i; ở 25 fps, i=25 tương ứng mốc 1 giây. Không đánh dấu khung 0. `move` là chuyển động miệng quan sát được, `still` là ít hoặc không chuyển động, `unknown` là không rõ; không dùng các nhãn này để đánh giá âm vị hoặc nói. Các khoảng không chồng lấn, có thể bỏ qua những đoạn chưa xem.

CLI (dùng Python thông thường, không cần model): `python landmark_review.py report.json clip.mp4 "1-5:move; 6-10:still; 11:unknown"`. Xác minh SHA-256 clip và tính nhất quán hình học của báo cáo; so sánh các chuyển tiếp đã gắn nhãn với cửa sổ chuyển động ứng viên. Báo phân biệt TP/TN/FP/FN, nhãn không rõ, AI không rõ, chưa gắn nhãn, độ phủ và mức đồng thuận; precision/recall chỉ tính trên các chuyển tiếp có dữ liệu so sánh, mẫu số bằng 0 trả null. Báo những điểm bất đồng hoặc AI không rõ để xem lại. Không có ngưỡng tự động nghiệm thu, không nhập vào dự án, không chỉnh hình. SHA-256 xác nhận clip khớp báo cáo, không xác minh báo cáo đã ký hay mô hình đã được chạy thật. Kết quả hiện chỉ kiểm thử bằng dữ liệu tổng hợp, chưa đo chất lượng trên FaceFusion/Windows thực tế.
