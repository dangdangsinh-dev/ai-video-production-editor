# Thử nghiệm hòa trộn vùng miệng (bản xem thử)

Mục đích: thử giữ mắt, tóc và biểu cảm ngoài vùng miệng từ bản gốc đã chuẩn hóa, không chạy lại FaceFusion. Công cụ độc lập, chưa tích hợp GUI hoặc luồng nhập cảnh. Không đưa kết quả này vào quy trình duyệt tự động.

Đầu vào: video đối chiếu 25 fps từ Creative Studio (trái là gốc, phải là AI), tối đa 205 khung, có âm thanh xem thử. Thư viện chuẩn Python + FFmpeg/FFprobe trên PATH, không cài mô hình mới.

Đánh dấu thủ công tâm miệng và bán kính bao phủ cả hai bản theo từng khung mốc. JSON: danh sách `[frame,x,y,rx,ry]`, tọa độ pixel của **một nửa** video, đánh số khung từ 0, mốc đầu và cuối bắt buộc. Ví dụ giả lập cho clip 100 khung, mỗi nửa 406×720:

```json
[[0,230,220,40,25],[99,240,235,40,25]]
```

Không dùng tọa độ ví dụ cho clip khác. Với điểm cắt cảnh, đặt hai mốc ở hai khung liên tiếp. Nếu che khuất miệng hoặc lệch vị trí giữa hai bản, cần đánh dấu lại hoặc bỏ phương án này.

```
python mouth_blend_preview.py So-sanh-khau-hinh.mp4 track.json Xem-thu-vung-mieng.mp4
python -m unittest -v test_mouth_blend_preview
```

Chỉ hòa trộn trong ellipse có biên mềm; ngoài vùng đó giữ pixel RGB của nửa trái trước mã hóa. MP4 mới vẫn có sai khác nén; không cam kết pixel sau mã hóa giống tuyệt đối. Âm thanh lấy lại từ bản đối chiếu (giọng xem thử), KHÔNG phải bản dựng giữ tiếng nền gốc. Không ghi đè đầu vào hoặc đầu ra đã có. Không kết luận độ khớp khẩu hình từ thay đổi pixel. Cần xem và nghe để đánh giá, đặc biệt khi nhân vật quay đầu hoặc có vật che miệng.

Bước tiếp theo sau khi người dùng duyệt chất lượng: nhận diện/track môi theo khung hình, kiểm tra độ tin cậy, bảo toàn độ phân giải và ghép vào cầu nối chính có xác minh nguồn, giữ tiếng nền, hủy tác vụ và duyệt trước nhập.

## Chế độ ưu tiên cảm xúc

Thêm `--strength 0.9 --preserve-quiet` để giới hạn cường độ ghép và giữ nguyên hình gốc ở khoảng âm thanh có RMS ≤ -40 dBFS kéo dài ít nhất 4 khung (160 ms). Có chuyển tiếp mềm ở 3 khung bên ngoài khoảng bảo vệ. Đây là ngưỡng năng lượng PCM, **không** phải nhận diện lời thoại, diễn xuất hay cảm xúc. Lời nói nhỏ có thể bị coi là khoảng yên; nhạc hoặc ồn có thể làm ngưỡng không phát hiện khoảng yên. Mặc định không bật chức năng này để không đổi hành vi thử nghiệm trước đó.

Có thể bảo vệ thủ công khoảng biểu cảm bằng `--protect protected.json`, danh sách cặp mốc đầu/cuối **bao gồm cả hai đầu**, tính theo số khung. Ví dụ giả lập cho clip 100 khung: `[[20,29],[80,99]]`. Các khoảng bảo vệ tay và tự động được hợp cùng nhau. `--strength 0` vô hiệu hóa toàn bộ ghép AI. Khung bảo vệ giữ RGB gốc trước mã hóa, không cam kết MP4 bit-identical.

```
python mouth_blend_preview.py So-sanh-khau-hinh.mp4 track.json Xem-thu-cam-xuc.mp4 --strength 0.9 --preserve-quiet
```

Không dùng bản xem thử để thay cảnh chính thức. Cần duyệt bằng tai và mắt; nếu ghép AI làm giảm thần thái, ưu tiên giữ video gốc.
