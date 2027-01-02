# Creative Studio Lite — thử nghiệm kỹ thuật

Ứng dụng độc lập bằng Python chuẩn + FFmpeg có sẵn trên máy. Không dùng Electron, không tự tải mô hình hoặc thư viện web, không sử dụng AI trả phí. Phần dựng phim chạy ngoại tuyến; AI lập cảnh tùy chọn kết nối Ollama tại 127.0.0.1:11434; Voice Bridge tùy chọn kết nối phần mềm giọng nói AI v4.0 tại 127.0.0.1:18024. Không cài hoặc thay thế bản Creative Studio cũ.

## Chạy trên Windows
- Python 3.10+ có Tkinter, FFmpeg và FFprobe từ nguồn đáng tin cậy, đặt trong PATH.
- Trong thư mục này chạy `python creative_studio_lite.py`. Chọn nhiều clip, tỷ lệ, giữ/tắt âm thanh gốc hoặc chọn âm thanh mới, bấm Dựng và xuất MP4.
- Lệnh mẫu: `python creative_studio_lite.py shot-001.mp4 shot-002.mp4 --out phim.mp4 --ratio 9:16 --mute`
- Không ghi đè file đã có. Không thay đổi video nguồn. Chọn tên mới cho phim xuất.
- Nút **Lệnh** trên thanh trên cùng mở trình soạn lệnh ngay cả khi cửa sổ hẹp; ô **Lệnh Creative Studio** trong khung xem trước dùng chung bản nháp. Nhập lệnh dựng như trước, `Chỉ chỉnh Timeline: đặt giọng đọc 84%` hoặc `Hoàn tác lệnh Timeline`. Lệnh chỉnh/hoàn tác chỉ tác động dự án đang mở khi xác nhận; không dựng, không xuất, không gọi AI. Hủy tại trình soạn giữ nguyên bản nháp trước đó.
- Lệnh điều hướng chính xác: `Mở lập cảnh`, `Tiếp tục hồ sơ phim`, `Mở dự án`, `Kiểm tra kỹ thuật dự án`, `Kiểm tra MP4`, `Mở nhật ký hậu kỳ`, `Tiếp tục bản dựng đã lưu`. Mỗi lệnh mở đúng chức năng sẵn có, giữ nguyên các bước chọn nguồn và xác nhận. Không suy diễn lệnh ghép nhiều thao tác. `Lệnh sản xuất: Tạo phim tình cảm 8 cảnh 9:16 bằng Flow` mở cửa sổ lập cảnh và điền bản nháp vào hộp điều phối sản xuất, chưa nạp kịch bản hoặc gọi AI. Có thể sửa/nạp dài hơn tại hộp đó trước khi xác nhận.
- **Tiếp tục hồ sơ phim** (hoặc **Khôi phục bản tự lưu**) mở danh sách điểm tự lưu trong cửa sổ lập cảnh, giống mục Khôi phục bản tự lưu của Hồ sơ phim. Chỉ đọc tối đa 12 ứng viên gần nhất trong tối đa 256 mục trực tiếp của thư mục tự lưu cục bộ; không theo liên kết, không đọc gợi ý thư mục clip khi liệt kê. Xem ý tưởng, ngày sửa, số cảnh đã lưu/thiết lập, tỷ lệ và nguồn video rồi chủ động chọn bản. Mục lỗi bị bỏ qua; có thể Chọn tệp khác nếu không thấy bản mong muốn hoặc vượt giới hạn quét. Kiểm tra lại SHA-256 và thời điểm sửa trước và sau xác nhận; nếu bản đã thay đổi, không nạp hồ sơ cũ. Có thể dùng `Tiếp tục hồ sơ phim: Tiếp tục phim` (hoặc `Khôi phục bản tự lưu: Tiếp tục phim`) để điền bản nháp lệnh sản xuất sau khi khôi phục thành công. Nếu hủy, tệp lỗi hoặc khôi phục thất bại, không mở hộp lệnh tiếp theo. Nếu hủy ở hộp lệnh, hồ sơ đã khôi phục vẫn mở; chỉ khi kiểm tra và xác nhận lệnh mới thực hiện bước sản xuất. Không tự khôi phục, gọi AI, gửi lại tác vụ, xác nhận clip, dựng lại hoặc phát sinh phí. Nếu hủy, thiết lập dựng MP4 đang mở không đổi.
- Kiểm thử: `python -m unittest -v test_lite.py test_planner.py test_workflow.py test_comfy.py test_windows_preview.py` (cần FFmpeg/FFprobe trong PATH).
- Các ca tích hợp trong `test_lite.py` cô lập dữ liệu ứng dụng của tiến trình kiểm thử và CLI con trong thư mục tạm riêng, gồm lịch sử dự án. Không cần đổi thư mục dữ liệu hoặc cấu hình Creative Studio của người đang sử dụng.

## Ràng buộc tính liên tục trong prompt
- Trong **Bộ nhớ nhân vật**, nhập tên, ngoại hình, trang phục và tính cách. Ghi các đạo cụ và bối cảnh dài hạn vào Ghi chú dự án (ví dụ xe Hyundai nhỏ màu đỏ, ánh sáng chiều, không sân khấu). Dùng đúng tên ở trường nhân vật từng cảnh.
- Khi lập cảnh mới qua AI và đồng ý dùng bộ nhớ, phần mềm chèn khối ràng buộc văn bản vào prompt của từng cảnh. Chỉ hồ sơ có tên khớp chính xác (không phân biệt hoa/thường) được chèn; ghi chú dự án đi kèm nếu có. Trợ lý thủ công cũng hỗ trợ khi chọn bao gồm bộ nhớ.
- Với danh sách đã có, mở Bộ nhớ nhân vật → **Gắn vào cảnh hiện có**. Khối cũ được thay thế, không nhân bản. Chỉ cảnh thay đổi prompt bị đánh dấu làm lại. Bộ nhớ trống và gắn lại sẽ bỏ khối cũ. Hủy không thay đổi gì.
- Prompt đã chèn đi cùng JSON, hồ sơ phim, sao chép và tạo clip ComfyUI. Chỉ chia sẻ văn bản khi đồng ý gửi cho công cụ tạo video. Cần rà soát xung đột giữa mô tả cảnh và bộ nhớ; thay đổi trang phục có chủ ý theo cảnh được ưu tiên.
- Kiểm tra phim cảnh báo khi bộ nhớ và prompt chưa khớp hoặc tên nhân vật chưa có hồ sơ tương ứng. Đây là ràng buộc bằng văn bản, không nhận dạng hoặc khóa khuôn mặt thật, không đảm bảo mô hình video tuân thủ.

## Sửa cảnh trước khi tạo clip
- Mở **Tiến độ từng cảnh**, chọn đúng một dòng, bấm **Sửa cảnh**. Sửa mô tả, prompt, chuyển động, danh sách nhân vật hoặc bối cảnh rồi bấm **Áp dụng**.
- Mọi thay đổi hợp lệ giữ nguyên số cảnh, thư mục đang quét và các đánh dấu làm lại khác; cảnh vừa sửa được đánh dấu làm lại. Sao chép prompt mới sang Flow/Muse, tạo clip thay thế và bỏ đánh dấu sau khi xem duyệt. Hủy hoặc áp dụng nội dung không đổi không đánh dấu thêm cảnh.
- Lưu **Hồ sơ phim** mới để giữ danh sách cảnh đã sửa và đánh dấu làm lại. Không tự xóa, đổi tên hay tạo lại clip. Không gọi Ollama khi sửa thủ công.
- Nhận diện cả tên lặp đuôi như `shot-001.mp4..mp4`; vẫn báo trùng nếu có thêm tệp cùng số cảnh. Nên dùng tên chuẩn `shot-001.mp4`.

## Kiểm tra kỹ thuật từng clip
- Trong **Tiến độ từng cảnh**, chọn thư mục clip rồi bấm **Kiểm tra clip**. Báo cáo kiểm tra cả bộ, kể cả khi còn thiếu cảnh; phát hiện tệp trùng/trống, clip không đọc được, tỷ lệ khác mục tiêu, thời lượng ngoài gợi ý 5–8 giây.
- FFprobe đọc thông tin và FFmpeg giải mã một khung hình đầu vào bộ nhớ, không dựng hay thay đổi video nguồn. Báo độ phân giải, thời lượng, FPS và có/không có luồng tiếng; tổng thời lượng nếu đủ dữ liệu. Có thể đóng để dừng; tiến trình đang đọc một clip có thời hạn tối đa 15 giây.
- Đây là kiểm tra kỹ thuật mẫu, không xác nhận mọi khung hình hoặc chất lượng nội dung, không tự đánh dấu đã duyệt/làm lại và không thay đổi luồng xuất phim. Rà soát cảnh bằng **Xem clip**.

## Xem và duyệt clip từng cảnh
- Trong **Tiến độ từng cảnh**, chọn thư mục clip và một cảnh có đúng một tệp. Bấm **Xem clip** để mở trình phát mặc định của hệ điều hành. Không mở tệp thiếu, trùng hay liên kết.
- Sau khi kiểm tra nội dung, bấm **Duyệt clip** và xác nhận; phần mềm bỏ cờ làm lại của cảnh nếu có. Dấu duyệt được lưu cùng mã SHA-256 của nội dung clip; khi quét lại, chỉ khôi phục nếu clip khớp chính xác. Không kiểm tra nội dung bằng AI và không tự bảo đảm chất lượng clip.
- Nếu clip bị thay thế sau khi mở hoặc khi quét lại, phải xem lại trước khi duyệt. Bấm **Đánh dấu làm lại** nếu clip sai; sửa cảnh hoặc đánh dấu làm lại sẽ bỏ dấu duyệt của cảnh đó. Lưu Hồ sơ phim mới để giữ dấu duyệt và cờ làm lại. Hồ sơ v3 không chứa đường dẫn hay dữ liệu video, chỉ lưu mã SHA-256 và số cảnh; cần chọn lại thư mục để xác minh khi mở hồ sơ.
- Bộ lọc **Cần xem/duyệt** chỉ hiện cảnh có một tệp nhưng chưa có dấu duyệt khớp SHA-256 trong lần quét hiện tại. Cảnh đã xác minh được ẩn; nếu tệp thay đổi, quét lại để cảnh xuất hiện. Không tác động cảnh bị ẩn.
- Quy trình xuất MP4 không bị thay đổi; dấu duyệt là xác nhận thủ công tại thời điểm xem, không phải kiểm tra nội dung tự động. Nếu sửa tệp bên ngoài cần quét lại trước khi dựng.

## So sánh nối cảnh
- Trong **Tiến độ từng cảnh**, chọn thư mục clip (ít nhất hai cảnh trong danh sách), chọn cảnh cần so với cảnh kế tiếp rồi bấm **So sánh nối cảnh**. Nếu chọn cảnh cuối, mở cặp cuối. Nếu không chọn cảnh, mở cặp đầu.
- Hai ảnh đặt cạnh nhau: khung gần cuối cảnh trước (vị trí yêu cầu gần cuối) và khung đầu cảnh sau. Bấm **Cặp trước**, **Cặp sau**, **Đọc lại** để kiểm tra các điểm nối. Nếu thiếu clip/trùng/lỗi, bên tương ứng hiện lý do; vẫn có thể xem bên còn lại.
- Chỉ giải mã ảnh mẫu nhỏ vào bộ nhớ, không có tệp phụ, không gọi AI, không thay đổi video hay dấu duyệt khi chỉ xem ảnh. Mốc thời gian hiển thị là vị trí yêu cầu, không phải PTS chính xác. So sánh bằng mắt khuôn mặt, trang phục, đạo cụ và bối cảnh; quay về Tiến độ từng cảnh để xem clip đầy đủ. Không nhận dạng khuôn mặt tự động và không đánh giá chất lượng cả clip từ hai ảnh.
- Ngay dưới từng ảnh, bấm **Làm lại** (hoặc **Bỏ cờ**), **Sửa cảnh** và **Sao chép prompt** của đúng cảnh đó. Sửa cảnh mở trình chỉnh nội dung ngay trong luồng so sánh, cập nhật mô tả và cờ làm lại khi áp dụng; ảnh vẫn là clip hiện có cho đến khi thay tệp và đọc lại. Đánh dấu/sửa làm mất dấu duyệt cũ của đúng cảnh; bỏ cờ không khôi phục dấu duyệt. Sao chép chỉ đưa prompt cảnh đó vào clipboard, không gửi mạng. Lưu Hồ sơ phim mới để giữ thay đổi.

## Nhập hoặc thay clip đúng cảnh
- Trong **Tiến độ từng cảnh**, chọn một cảnh đang thiếu hoặc có đúng một clip, bấm **Nhập/thay clip**, chọn tệp MP4/MOV/WEBM/MKV tải từ Flow/Muse và xác nhận số cảnh. Không chọn clip đánh số đang nằm trong cùng dự án. Cảnh có tệp lỗi/trùng cần xử lý thủ công trước.
- Creative Studio sao chép video mới, kiểm tra luồng video và đọc một khung đầu trước khi nhập. Tạo tên `shot-002.mp4` (hoặc đuôi tệp tương ứng), giữ nguyên tệp tải về. Nếu có clip cũ, chuyển nó vào thư mục dự phòng riêng `creative-studio-backup-002-…` trong thư mục clip (không tính vào danh sách cảnh). Không tự ghi đè tệp khác.
- Nếu xuất bản clip mới thất bại sau khi lưu dự phòng, phần mềm cố gắng khôi phục clip cũ mà không ghi đè tệp mới phát sinh. Nếu không thể phục hồi hoặc chương trình bị ngắt giữa lúc thay, tìm clip cũ trong thư mục dự phòng; không xóa thư mục đó khi chưa kiểm tra. Nút Dừng chờ thao tác dừng an toàn; giai đoạn chuyển tệp có thể hoàn tất trước khi dừng.
- Cảnh vừa nhập được đánh dấu làm lại/chưa duyệt, không giữ dấu duyệt cũ. Bấm **Xem clip**, sau đó **Duyệt clip** nếu đạt. Lưu Hồ sơ phim mới. Việc đọc khung đầu không chứng minh video đúng nội dung, tỷ lệ hay chất lượng toàn bộ.

- **Nhập nhiều clip** trong Tiến độ từng cảnh: sau khi quét thư mục đang dựng, chọn thư mục bản mới có tên đánh số (ví dụ thư mục con ComfyUI hoặc bộ clip Flow/Muse đã đặt tên). Chỉ nhận cảnh thiếu hoặc đã có cờ làm lại; bỏ qua tệp trùng/lỗi, cảnh không cần thay và số ngoài danh sách. Hiển thị số cảnh sẽ nhập/thay và lý do bỏ qua trước khi xác nhận. Nguồn không bị xóa, bản cũ được sao lưu từng cảnh.
- Kiểm tra lại các tệp đã chọn trước khi ghi; xử lý tuần tự và dừng khi lỗi hoặc khi người dùng dừng. Không phải giao dịch toàn bộ: các cảnh đã nhập trước lỗi vẫn giữ; báo cảnh đã nhập, chưa nhập và lý do. Chỉ bỏ dấu duyệt/đánh dấu làm lại cảnh nhập thành công; cần xem và duyệt thủ công. Lưu Hồ sơ phim mới, không tự dựng toàn bộ.

## Lịch sử và khôi phục bản clip cũ
- Trong **Tiến độ từng cảnh**, chọn một cảnh rồi bấm **Bản clip cũ**. Danh sách chỉ hiện bản dự phòng hợp lệ của đúng số cảnh trong thư mục clip hiện tại, kèm tên, dung lượng và thời điểm sửa thư mục. Không quét video bên ngoài; bỏ qua thư mục liên kết, bản rỗng hoặc nhiều tệp đánh số.
- Chọn **Xem bản cũ** để mở bằng trình phát mặc định; việc xem bản cũ không duyệt clip hiện tại. Chọn **Khôi phục bản chọn**, xác nhận lại: sao chép bản dự phòng sang clip đang dùng theo cùng quy trình kiểm tra và sao lưu, giữ cả bản dự phòng đã chọn và clip đang dùng trước khi khôi phục. Không tự xóa/ghi đè kho dự phòng.
- Khôi phục nội dung video không khôi phục prompt, bộ nhớ hoặc dấu duyệt cũ. Cần xem và duyệt lại theo danh sách cảnh hiện hành; lưu Hồ sơ phim mới để giữ trạng thái. Nếu tệp dự phòng bị sửa hoặc xóa sau khi mở danh sách, tải lại trước khi sử dụng.

## Xem thử phim trước khi xuất
- Sau khi chọn clip và chỉnh âm thanh, bấm **Xem thử phim** ở thanh dưới. Phần mềm dựng một MP4 tạm bằng chính quy trình xuất phim (gồm tiếng nền gốc, lời thoại, nhạc nền, thứ tự clip, chuyển cảnh và phụ đề đã chọn).
- Bản xem thử có chiều rộng và chiều cao bằng một nửa bản xuất chính thức; được mở tự động bằng trình phát mặc định của máy, không phải trình phát nhúng. Nếu có Piper hoặc Whisper, bản xem thử cũng cần chạy các bước này. Có thể bấm Dừng trong khi dựng.
- Không cần chọn nơi lưu bản xem thử; không ghi đè nguồn hoặc phim đã xuất. Có thể chỉnh các mức âm lượng rồi bấm xem thử lại. Khi đóng Creative Studio, chương trình cố gắng dọn các bản tạm (Windows có thể giữ tệp đang phát). Bấm **Dựng và xuất MP4** để lưu phim chất lượng đầy đủ như trước.

Trước mỗi lần dựng, ứng dụng kiểm tra thông tin các clip và bản thu
lời thoại, phát hiện tệp không đọc được, thiếu luồng video/âm thanh,
chuyển cảnh quá dài rõ ràng và SRT vượt thời lượng ước tính quá nhiều,
trước khi mã hóa. Số cảnh thiếu giữa các tên shot đánh số chỉ là cảnh
báo, không tự bỏ hay tạo clip. Kiểm tra dựa trên metadata, không quét
toàn bộ khung hình; các kiểm tra sau chuẩn hóa vẫn được giữ nguyên.

- Mở dự án hiển thị tối đa 15 dự án đã mở/lưu gần đây trên máy, kể cả kế hoạch dựng đã lưu. Chọn tệp khác để mở dự án mới; Bỏ khỏi lịch sử chỉ xóa mục danh sách, không xóa tệp. Dự án chỉ được đọc khi bạn chọn mở và xác nhận; lịch sử không tự mở tệp hoặc kết nối mạng. Nếu tệp đã di chuyển, dùng Chọn tệp khác.

## Dựng theo lệnh và phụ đề
- Hỗ trợ thêm cách diễn đạt tiếng Việt có dấu hoặc không dấu, nối bằng dấu phẩy, dấu chấm, “và”, “rồi”, “sau đó”, “tiếp theo”. Ví dụ: **Hãy ghép nối tất cả clip theo số thứ tự tăng dần, chuyển cảnh mờ chồng 0,3 giây rồi xuất video MP4 dọc 9:16 và kiểm tra phim sau khi xuất nhé.**
- “Phim dọc/ngang/vuông” tương ứng 9:16, 16:9, 1:1; có thể chỉ định chung với “xuất video MP4”. Thời lượng chuyển cảnh chỉ nhận 0,2/0,3/0,5 giây hoặc 200/300/500 ms. “Tạo phụ đề từ lời thoại” chỉ dùng khi có lồng tiếng theo cảnh. Bộ phân tích chạy offline, không đoán phần lệnh chưa biết; vẫn từ chối yêu cầu xung đột và hiển thị kế hoạch trước khi dựng.
- Chọn clip, chọn MP3/WAV nếu thay âm thanh, chọn phụ đề SRT UTF-8 nếu cần. Câu lệnh mẫu: “Dựng 5 clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16; chèn phụ đề; xuất MP4”.
- Bấm **Dựng theo lệnh → Từ dự án đang mở**, kiểm tra kế hoạch rồi xác nhận. Mặc định giữ thiết lập và thứ tự hiện tại; “theo tên” sắp tăng dần, “theo tên giảm dần” sắp giảm dần, “đảo thứ tự hiện tại” đảo danh sách đang hiển thị. CLI có thể dùng “theo thứ tự hiện tại” để dựng theo thứ tự tham số clip. Đây là bộ lệnh cục bộ có giới hạn, không phải AI hiểu lệnh tự do.
- **Xuất dự án đang mở** (lệnh ngắn hoặc **Dựng theo lệnh → Kiểm tra và xuất dự án đang mở…**): sau khi mở nháp hậu kỳ hoặc dự án khác, đi thẳng tới xác nhận dựng với thiết lập hiện tại (thứ tự thực tế, tỷ lệ, nguồn, lời thoại, SRT/Whisper, nhạc, chuyển cảnh, âm lượng). Không cần soạn lại lệnh, không tìm clip/âm thanh khác. Kiểm tra kỹ thuật bắt buộc, xác nhận rồi chọn tên MP4 mới; lưu kế hoạch phục hồi trước dựng, ghi nhật ký khi có thể và kiểm tra kỹ thuật sau xuất. Nếu nguồn hoặc thiết lập thay đổi sau kiểm tra hay trong lúc chọn nơi xuất, dừng và kiểm tra lại. Không mở thư mục khác nếu chưa có clip, không tự sửa chuyển cảnh, không gọi AI hay ghi đè. Kiểm tra kỹ thuật và dấu vân tay mẫu nguồn không thay thế xem/nghe thử toàn phim.
- **Dựng theo lệnh → Từ thư mục clip riêng…**: chọn một thư mục (1–30 clip trực tiếp, sắp theo số/tên) mà không nhập clip vào dự án đang mở. Mặc định 9:16, tắt tiếng gốc, không kế thừa nhạc, phụ đề, giọng, thứ tự hoặc âm lượng của dự án khác. Mẫu ban đầu yêu cầu kiểm tra kỹ thuật, lưu MP4 và kế hoạch trong `exports`, kiểm tra sau xuất; bạn có thể sửa lệnh. Có thể dùng cụm tự tìm âm thanh/SRT/nhạc hoặc nhập lời thoại tự động nếu đã chuẩn bị đúng tệp. Hủy trước xác nhận không tạo thư mục xuất; xác nhận chỉ dựng nguồn đã duyệt, không thay đổi thiết lập dự án đang mở. Nút mở phim vừa xuất vẫn trỏ tới kết quả mới nhất. Mỗi chế độ nhớ lệnh đã xác nhận gần nhất cho cùng danh sách clip trong phiên.
- Với lệnh có **kiểm tra trước khi dựng** và **lưu kế hoạch tự động**, ứng dụng ghi các mốc riêng trong thư mục cạnh kế hoạch có đuôi `.cstudio.json.crender`: `prepared.json` (đã kiểm tra nguồn và lưu kế hoạch), `encoded.json` (đã xuất MP4), `reviewed.json` (số lỗi/cảnh báo khi kiểm tra sau xuất). Mỗi mốc chỉ tạo một lần, không ghi đè. Tiếp tục bản dựng hiển thị mốc hợp lệ; nếu MP4 khớp dấu vân tay mẫu nhưng chưa có mốc kiểm tra, có thể kiểm tra lại với cấu hình đã ghi mà không dựng lại, và lưu mốc kiểm tra đầu tiên. Tệp đã đổi, nhật ký thiếu/hỏng hoặc dự án cũ không có nhật ký chỉ được kiểm tra độc lập. Mốc nguồn cũ không thay thế kiểm tra nguồn mới; không phục hồi mã hóa dở, không kiểm tra toàn phim. Không ghi API key hay nội dung lời thoại vào nhật ký. Không lưu được nhật ký không xóa phim/kế hoạch; phần mềm báo lưu ý.
- **Dựng theo lệnh → Tiếp tục bản dựng đã lưu…**: chọn kế hoạch .cstudio.json từ lịch sử hoặc trên máy. Nếu có MP4 cùng tên, chỉ đề nghị kiểm tra kỹ thuật tệp đó; trùng tên không chứng minh phim thuộc kế hoạch. Không cần dựng lại hay đọc nguồn đã mất để kiểm tra MP4. Nếu chưa có MP4, đọc thiết lập đã lưu, kiểm tra nguồn bắt buộc, xác nhận và chọn tên MP4 mới; lưu kế hoạch mới trước khi dựng và kiểm tra sau xuất. Không sửa dự án đang mở, không ghi đè, không nối tiếp mã hóa dở; nếu tệp hoặc kế hoạch thay đổi trong lúc xác nhận thì dừng. Nguồn thiếu cần nối lại qua Mở dự án.
- **Đối chiếu nguồn giữa các phiên:** mốc `prepared.json` phiên bản 2 (khi lệnh có kiểm tra trước và lưu kế hoạch tự động) lưu số tệp và một SHA-256 tổng hợp từ đường dẫn cục bộ đã chuẩn hóa, kích thước và SHA-256 toàn bộ từng nguồn; không lưu danh sách đường dẫn, lời thoại hoặc bản thu trong mốc. Khi tiếp tục bản dựng chưa có MP4, Studio kiểm tra kỹ thuật mới và so sánh dấu mới với dấu cũ. Khớp chỉ xác nhận nội dung và đường dẫn nguồn, không xác nhận chất lượng phim; đổi metadata đơn thuần không làm đổi dấu nội dung. Nếu khác, thiếu, hỏng hoặc là nhật ký phiên bản 1 chưa có dấu toàn bộ, báo cảnh báo và yêu cầu xác nhận rõ dùng nguồn hiện tại cho phiên dựng mới; không ghi đè kế hoạch, nhật ký hay MP4 cũ. Dấu mốc thay đổi trong lúc xác nhận/kiểm tra thì dừng. CLI đọc riêng: `python creative_studio_lite.py check-resume "film.cstudio.json"` chỉ kiểm tra, không dựng/lưu; mã 0 khi khớp và không có lỗi kỹ thuật, mã 2 khi khác/chưa xác minh được/có lỗi hoặc MP4 cùng tên đã tồn tại. Không dùng dấu tổng hợp như chứng thực chống sửa có chủ ý, sao lưu media hay phục hồi phần mã hóa dang dở. Nhật ký nguồn phiên bản 1 cũ và kiểm tra MP4 hiện có tiếp tục hoạt động.
- **Dựng chuỗi Timeline**: trong Dựng theo lệnh, nhập “Dựng chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; chuyển cảnh 200ms; xuất MP4”. Yêu cầu 2–6 thao tác thứ tự hợp lệ, kết thúc bằng đúng một lần xuất MP4. Có thể chỉnh các lớp âm lượng như trong Chỉ chỉnh Timeline. Xem từng bước và danh sách cuối, kiểm tra nguồn bắt buộc, xác nhận và chọn tên MP4 mới; tự lưu kế hoạch phục hồi trước dựng, kiểm tra kỹ thuật sau xuất. Không đổi dự án đang mở, không ghi đè nguồn hoặc phim có sẵn. MP3/SRT chung giữ nguyên, người dùng cần kiểm tra nội dung/mốc thoại sau đổi thứ tự. Không gọi AI hay tự chạy lệnh ngoài phạm vi này.
- Đổi phần cuối câu lệnh thành “xem thử phim” để dựng bản xem thử ở độ phân giải một nửa, không xuất phim chính thức. Sau khi xem, mở lại Dựng theo lệnh (nhớ câu lệnh đã xác nhận gần nhất cho cùng danh sách clip trong phiên hiện tại), đổi thành “xuất MP4”. Các thiết lập khác vẫn giữ nguyên trong câu lệnh; thiết lập lấy từ giao diện sẽ phản ánh giá trị hiện tại. CLI dùng “xem thử phim” cùng `--out` để lưu bản xem thử vào tên tệp mới.
- Trình soạn Dựng theo lệnh có mẫu phim dọc, phim ngang, xem thử và chuyển cảnh nhẹ. Bấm Dùng mẫu để điền; Lưu mẫu với tên mới để dùng lại sau khi khởi động, Xóa mẫu nếu không cần. Mẫu chỉ lưu văn bản cục bộ (tối đa 50 mẫu), không tự chạy; câu lệnh được kiểm tra khi bấm Tiếp tục. Dùng “Dựng tất cả clip” thay cho số clip cố định.
- Kế hoạch dựng có vùng cuộn cho tối đa 30 clip, ghi độ phân giải, thứ tự, tên tệp âm thanh/SRT, mức âm lượng và chuyển cảnh. Nút xác nhận luôn ở dưới; Quay lại giữ nguyên câu lệnh để sửa. Nút Kiểm tra nhanh đọc thông tin clip và âm thanh theo đúng thiết lập câu lệnh, ước tính thời lượng và cảnh báo mà không render hoặc lưu phim. Báo cáo phân màu và lọc theo Lỗi/Cảnh báo/Thông tin; Sao chép đầy đủ giữ tất cả các mục. Nếu kiểm tra theo lệnh phát hiện lỗi, nút dựng bị khóa đến khi kiểm tra lại không còn lỗi; cảnh báo vẫn cho phép tiếp tục. Lỗi xung đột lồng tiếng được báo trước khi chọn nơi xuất.
- Nút Lưu kế hoạch trong cửa sổ xác nhận lưu một tệp dự án mới `.cstudio.json` với các thiết lập thực tế của câu lệnh, không đổi thiết lập đang mở và không dựng phim. Sau đó Mở dự án để xem thử hoặc xuất MP4. Tệp tham chiếu clip/âm thanh theo đường dẫn, không sao chép media; chế độ xem thử/xuất không được lưu cố định trong dự án.
- Phụ đề được chèn trực tiếp vào hình ảnh; cần FFmpeg có bộ lọc subtitles/libass. Lưu tên MP4 mới; không ghi đè. Phần mềm từ chối SRT sai mốc hoặc dài hơn video.
- Điều chỉnh âm lượng trong câu lệnh: “nhạc nền 20%; lời thoại 90%; tiếng nền gốc 10%”. Các mức 0–100%; nhạc nền cần tệp nhạc đã chọn, lời thoại/tiếng nền gốc cần tệp âm thanh mới hoặc lồng tiếng theo cảnh. Tác dụng chỉ trong lần dựng này, không sửa thanh âm lượng của dự án. Kiểm tra giá trị trong kế hoạch xác nhận.
- **Dựng theo lệnh → Chỉ chỉnh Timeline…**: nhập “Giảm nhạc nền xuống 20%, giữ tiếng môi trường ở mức 35% và đặt giọng đọc 90%”. Xem mức hiện tại → mức đích, xác nhận rồi mới thay các thanh âm lượng. Không dựng, không xuất, không thay tệp, không chọn nguồn mới; lưu dự án hoặc xem thử như bình thường. Mức không được nhắc tới giữ nguyên. “Tắt nhạc nền/giọng đọc/tiếng nền gốc” đặt mức tương ứng về 0%, không bỏ nguồn. Chỉ nhận mức đích nguyên 0–100 hoặc “phần trăm”; cụm giảm/tăng phải ghi xuống/lên mức đích (không tính phần trăm tương đối). Từ chối toàn bộ lệnh nếu nguồn chưa chọn, có giá trị lặp, câu mơ hồ hoặc phần không hỗ trợ. “Tiếng môi trường” là toàn bộ tiếng gốc của clip khi có lồng tiếng, không tách riêng tiếng mưa hay loại lời nói cũ.
- Có thể dùng “Đưa vị trí 3 về vị trí 1”, “Đổi chỗ vị trí 2 với vị trí 1” hoặc “Đảo thứ tự hiện tại”, kết hợp chuyển cảnh và âm lượng. Lệnh thường chỉ nhận một thao tác thứ tự. Để thực hiện 2–6 thao tác liên tiếp, nhập rõ tiền tố “Chuỗi Timeline: Đưa vị trí 3 về vị trí 1 rồi đổi chỗ vị trí 2 với vị trí 3; đặt giọng đọc 90%”. Vị trí ở mỗi bước dựa trên thứ tự sau bước trước, không phải số trong tên clip. Hộp xác nhận hiển thị từng bước; toàn bộ chuỗi áp dụng/hoàn tác cùng nhau. Từ chối toàn bộ chuỗi nếu có thao tác sai, thiết lập lặp hoặc thứ tự cuối quay về thứ tự ban đầu. Trong hộp Chỉ chỉnh Timeline, chỉ nhận lệnh chỉnh thiết lập; muốn dựng chuỗi dùng Dựng theo lệnh như hướng dẫn trên. Hộp cuộn hiển thị đầy đủ danh sách cũ/mới trước khi áp dụng; lời thoại theo clip giữ nguyên, không đổi nguồn, không dựng. Kiểm tra lại mốc SRT/âm thanh chung sau đổi thứ tự. **Hoàn tác lệnh Timeline…** (hoặc nhập riêng “Hoàn tác lệnh Timeline”) xem và phục hồi một lần thay đổi gần nhất trong phiên. Chỉ áp dụng khi toàn bộ thiết lập hiện tại còn khớp trạng thái sau lệnh; nếu đã sửa tiếp, từ chối để không ghi đè. Mở dự án/nhập danh sách clip mới hoặc đóng chương trình kết thúc khả năng hoàn tác; không sửa tệp dự án đã lưu hay phim xuất. Có thể kết hợp “Giảm chuyển cảnh xuống 0,2 giây và đặt giọng đọc 90%”, hoặc “Bỏ mờ chồng”. Chuyển cảnh chỉ nhận mức đích 200/300/500ms (ít nhất 2 clip) hoặc bỏ mờ chồng; không suy đoán mức tăng/giảm tương đối. Hộp xác nhận hiển thị giá trị cũ → mới, không dựng và không sửa nguồn. Sau đổi chuyển cảnh cần kiểm tra lại thời lượng thoại/SRT. Những cách nói phối âm này cũng dùng trong lệnh dựng đầy đủ hoặc riêng trong hộp thiết lập phim của AI lập cảnh. Lệnh dựng đầy đủ vẫn áp dụng cho lần dựng; hộp chỉ chỉnh phối âm và hộp thiết lập phim chỉ sửa giá trị đang mở sau xác nhận. Không cần thêm AI/API.
- CLI thêm `--subtitles captions.srt` hoặc `--command "Dựng 5 clip theo tên; chèn phụ đề; xuất MP4"`.

## Tự tìm tệp âm thanh và phụ đề bằng một lệnh
- Đặt các clip trong cùng thư mục với những tệp bạn đã chuẩn bị: `am-thanh-moi.mp3` (hoặc WAV/M4A/AAC/FLAC/OGG), `phu-de.srt`, `nhac-nen.mp3` (hoặc định dạng âm thanh hỗ trợ). Có thể dùng từng vai trò độc lập.
- Ví dụ: **Ghép tất cả clip theo tên, tự tìm âm thanh mới, tự tìm phụ đề SRT, tự tìm nhạc nền, nhạc nền 20% rồi xuất video MP4 dọc và kiểm tra phim sau xuất.**
- Chỉ tìm khi câu lệnh yêu cầu đúng vai trò, chỉ trong một thư mục chung của clip; không chọn ngẫu nhiên tệp khác. Nếu bạn đã chọn tệp trên giao diện hoặc bằng tùy chọn CLI, tệp đó được ưu tiên. Thiếu tệp, trùng tên gốc ở nhiều định dạng hoặc clip ở nhiều thư mục thì báo lỗi; không render một phần.
- Kế hoạch xác nhận/lưu dự án/kiểm tra và dựng dùng cùng bộ tệp đã xác định; không đổi các thiết lập đang mở. Tắt yêu cầu tự tìm nếu muốn bỏ vai trò đó. Không gọi API, không tạo nhạc mới.

## Lưu phim tự động bằng câu lệnh
- Thêm **lưu phim tự động** vào lệnh xuất MP4. Ví dụ: **Ghép tất cả clip theo tên, tự tìm âm thanh mới, tự tìm phụ đề SRT rồi xuất MP4 dọc và lưu phim tự động.**
- Nếu clip cùng thư mục, kế hoạch hiển thị đích chính xác `exports/Creative-Studio.mp4` trước khi xác nhận. Lần sau dùng `Creative-Studio-002.mp4`, `Creative-Studio-003.mp4`... Không ghi đè tên đã tồn tại và không nhập lại phim xuất vào bộ clip gốc.
- Chỉ tạo thư mục exports sau xác nhận trên giao diện; nếu đường dẫn bị thay đổi hoặc tên đã bị chiếm thì dừng. Không dùng cho bản xem thử hoặc nhiều thư mục clip; bỏ cụm “lưu phim tự động” để chọn nơi xuất thủ công.
- CLI: dùng `--clips-folder` và câu lệnh có “lưu phim tự động” thì không cần `--out`; nếu cung cấp `--out`, đường dẫn chỉ định được ưu tiên. Dự án lưu thiết lập dựng, không cố định nơi xuất tự động.

## Lưu kế hoạch dựng tự động
- Mẫu **Xuất MP4 và lưu kế hoạch** kiểm tra trước, lưu thiết lập, dựng phim và kiểm tra sau xuất. Có thể thêm cụm **lưu kế hoạch tự động** vào lệnh xuất MP4 bất kỳ.
- Kế hoạch `Creative-Studio.cstudio.json` được lưu cạnh `Creative-Studio.mp4` trước khi mã hóa, sau kiểm tra bắt buộc (nếu có). Kế hoạch lưu thành công được thêm vào lịch sử **Mở dự án** trước khi dựng. Nếu mã hóa lỗi hoặc bị dừng sau khi lưu, chọn lại kế hoạch trong lịch sử hoặc mở trực tiếp tệp rồi dựng lại. Nếu lịch sử bị lỗi, phần mềm báo lưu ý và giữ nguyên kế hoạch; không ghi đè lịch sử lỗi. Các tệp JSON có trường trùng tên hoặc lồng quá sâu bị từ chối, không tự sửa hay ghi đè; vẫn mở được kế hoạch hợp lệ trực tiếp.
- Tệp lưu thứ tự clip, tỷ lệ, chuyển cảnh, âm lượng, nguồn âm thanh/nhạc, SRT, Whisper và lời thoại đã chọn, không sao chép media hay mô hình. Giữ các tệp nguồn tại vị trí cũ hoặc dùng chức năng tìm lại nguồn khi di chuyển.
- Không ghi đè MP4 hoặc kế hoạch. Lưu phim tự động bỏ qua cả tên MP4 đã tồn tại và tên kế hoạch đã có dù chưa có MP4. Nếu chọn đích thủ công đang có kế hoạch, chọn tên khác. Không dùng lệnh này với chế độ chỉ kiểm tra/xem thử.

## Kiểm tra dự án bằng câu lệnh
- **Dựng tất cả clip; chỉ kiểm tra dự án**: trả báo cáo kỹ thuật của các thiết lập hiện hành/lệnh, không render, không tạo thư mục xuất. Có thể thêm các lệnh tự tìm tệp hoặc lồng tiếng để kiểm tra đúng nguồn định sử dụng; thiếu nguồn sẽ báo lỗi.
- **Dựng tất cả clip; kiểm tra trước khi dựng; xuất MP4; lưu phim tự động; kiểm tra sau xuất**: kiểm tra bắt buộc trước khi dựng, khóa nút xuất đến khi báo cáo hoàn tất và không có lỗi. CLI trả mã 2 khi báo cáo có lỗi. Cảnh báo vẫn cho phép tiếp tục; mốc thời gian rõ ràng không phù hợp sẽ được phân loại lỗi theo cùng dung sai của bộ dựng.
- Kiểm tra đọc metadata và thử bộ mã hóa H.264 với một khung tổng hợp, không tạo phim. Không khẳng định chất lượng nội dung, phát âm hay tất cả khung hình. Không dùng chung chế độ chỉ kiểm tra với yêu cầu xuất phim/lưu tự động/kiểm tra sau xuất.
- **Toàn vẹn nguồn khi dựng theo lệnh:** cả khi không yêu cầu kiểm tra kỹ thuật trước, Studio ghi nhận SHA-256 toàn bộ clip, âm thanh, SRT, bản thu và các tệp Piper/Whisper được tham chiếu (đọc theo khối 1 MiB, có thể dừng trong giao diện). Nếu đã kiểm tra trước, giữ dấu của chính lần kiểm tra đó. Đối chiếu lại sau preflight trước mã hóa và ngay trước công bố MP4 từ thư mục tạm; nếu nguồn đổi, không công bố video, giữ kế hoạch đã lưu nếu có. Với kiểm tra sau xuất, đối chiếu thêm trước khi xác nhận kết quả: nếu nguồn đổi sau khi MP4 đã xuất, giữ phim và báo kiểm tra chưa hoàn tất. Áp dụng cho lệnh giao diện/CLI và dựng dự án với kiểm tra bắt buộc. Tệp lớn hoặc mô hình có thể làm tăng thời gian đọc đĩa. Không sao chép hay khóa nguồn; dấu SHA-256 không chống việc sửa rồi phục hồi giữa hai lần đọc. Dấu lấy mẫu cũ trong nhật ký phục hồi/bản sửa vẫn tương thích, không được xem là SHA-256 toàn bộ nguồn; dựng thủ công không bật kiểm tra vẫn dùng quy trình cũ.

## Chuyển cảnh mờ chồng
- Chọn Không (mặc định), 0,2 / 0,3 / 0,5 giây; tự áp dụng vào mọi điểm nối. Khi giữ tiếng gốc, phần âm thanh cũng mờ chồng đồng thời.
- Mỗi điểm nối rút ngắn phim đúng thời lượng chồng. Ví dụ 5 clip × 8 giây, chuyển cảnh 300ms → 38,8 giây. Tệp âm thanh mới và phụ đề phải khớp thời gian mới; không tự dịch mốc lời thoại. Nếu phải giữ nguyên 40 giây, chọn Không.
- Cần từ 2 clip và mỗi clip phải dài hơn hai lần thời lượng mờ chồng. Cần FFmpeg có xfade/acrossfade. Đây là hiệu ứng dựng cục bộ, không tạo thêm hình ảnh bằng AI.
- CLI: `--transition-ms 300`, hoặc câu lệnh “Dựng 5 clip theo tên; chuyển cảnh 300ms; xuất MP4”. Các mức: 200ms, 300ms, 500ms hoặc không chuyển cảnh.

## Lồng tiếng và phụ đề theo cảnh
- Chọn toàn bộ video, bấm **Lồng tiếng theo cảnh**, chọn từng cảnh và bản thu MP3/WAV, nhập đúng nội dung lời thoại (tối đa 160 ký tự) rồi lưu cảnh. Bấm Áp dụng và Dựng và xuất MP4.
- Lời thoại gắn với tên clip; khi đảo thứ tự cũng tự di chuyển theo clip. Phụ đề được tạo từ nội dung đã nhập và thời lượng bản thu, không nhận dạng giọng nói. Có tùy chọn tạo giọng cục bộ Piper; chưa đồng bộ khẩu hình.
- Cảnh có mờ chồng chỉ đặt lời thoại sau phần chồng đầu cảnh, không cho lấn vào phần chồng cuối cảnh. Nếu bản thu dài quá, chương trình báo lỗi và không xuất phim thiếu lời.
- Chế độ này không dùng cùng MP3/SRT chung. Cảnh chưa nhập lời thoại vẫn có tiếng nền gốc nếu chọn mức tiếng nền; chọn Tắt để cảnh im lặng. Có thể thêm nhạc nền riêng; chưa hỗ trợ nhiều câu riêng trong một cảnh. Với Piper/bản thu có sẵn, không cần gọi API.

## Khẩu hình AI — cầu nối CPU thử nghiệm
- Tích hợp tùy chọn FaceFusion + EDTalk (không kèm mô hình, không cài đặt tự động, không dùng API trả phí). Cần cài riêng FaceFusion theo tài liệu chính thức: https://docs.facefusion.io/installation — chọn môi trường CPU. Kiểm tra giấy phép từng model tại https://docs.facefusion.io/introduction/licenses; chưa xác nhận quyền thương mại cho toàn bộ pipeline. Chỉ sử dụng khuôn mặt và giọng được phép.
- Chọn **Khẩu hình AI**, clip một người nói rõ mặt tối đa 8 giây, bản đọc MP3/WAV không dài hơn clip, thư mục chứa facefusion.py, Python của môi trường FaceFusion, và thư mục kết quả. Dùng CPU 1 luồng, EDTalk, giới hạn 45 phút, video thử 25 fps và tối đa 720 px cạnh dài. Lần đầu FaceFusion có thể tải trọng số; tắt các ứng dụng không cần thiết, có thể bấm Dừng. Chưa nghiệm thu tốc độ hoặc chất lượng khẩu hình trên GeForce 820M/CPU của người dùng.
- Trước khi chạy, bấm **Kiểm tra cài đặt** (chưa cần chọn clip). Kiểm tra ONNX Runtime CPU, các tùy chọn EDTalk của CLI và RAM khả dụng, không gọi inference hay tự cài đặt mô hình. Khi chọn thư mục FaceFusion, thử nhận diện Python trong venv hoặc môi trường Conda tên facefusion. Nếu RAM khả dụng dưới 3 GB, chỉ là cảnh báo thận trọng, không phải thông số tối thiểu chính thức. Nút Hướng dẫn cài mở tài liệu chính thức. Thư mục FaceFusion, Python và thư mục kết quả được nhớ trong phiên chạy Creative Studio, không ghi vào dự án hay ổ đĩa. Nếu không nhận diện được Python khi chọn thư mục khác, ô Python để trống để tránh gọi nhầm môi trường.
- Cầu nối tạo thư mục LipSync riêng. **Xem-thu-khau-hinh.mp4** chứa giọng đọc để xem khẩu hình; **Canh-da-chinh.mp4** giữ tiếng gốc của clip để đưa lại vào Creative Studio cùng bản đọc chính, tránh ghép giọng hai lần. Không tự thay clip trong dự án, không ghi đè nguồn hoặc kết quả trước. Nếu engine thay đổi kích thước hoặc thời lượng ngoài dung sai, từ chối kết quả.
- Kiểm thử tự động dùng chương trình mô phỏng FaceFusion và FFmpeg thật để xác minh gọi CPU, hai luồng âm thanh, an toàn tệp và kết quả lỗi; không chứng nhận khả năng tạo khẩu hình thực tế.

## Cân chỉnh ba nguồn âm thanh
- Thanh **Lời thoại** cạnh âm thanh thay thế điều chỉnh 0–100% cho bản thu chung, giọng AI hoặc lồng tiếng theo cảnh. 100% (mặc định) giữ nguyên mức của các phiên bản trước; 0% tắt lời thoại nhưng không tắt tiếng nền gốc hoặc nhạc nền. Không tác động đến tiếng gốc của clip khi không có lời thoại.
- Dùng các thanh Nền gốc, Lời thoại và Âm lượng nhạc nền độc lập, sau đó bấm Xem thử phim. Chức năng xuất MP4 và xem thử dùng cùng mức. Khi lời thoại ở 0%, nhạc nền không tự giảm âm theo mốc thoại. Phụ đề vẫn được giữ, Whisper nhận dạng trước khi giảm âm lượng thoại.
- Dự án lưu mức lời thoại; dự án cũ mặc định 100%. Dự án lưu mức khác 100% cần bản mới để đọc. CLI dùng `--voice-volume 80`.

## Giữ tiếng môi trường khi lồng tiếng
- Chọn bản thu hoặc giọng AI, kéo thanh **Nền gốc** từ 0 đến 100% (từng 1%). Mức 25% là mặc định của dự án mới trong giao diện; kéo về 0% nếu muốn thay toàn bộ tiếng gốc như bản cũ.
- Tiếng gốc được nối theo đúng các clip và chuyển cảnh, không lặp, trộn bên dưới bản thoại. Cả những khoảng không có lời thoại vẫn có tiếng môi trường. Áp dụng cho âm thanh mới chung và lồng tiếng theo cảnh. Không tách riêng tiếng mưa khỏi giọng, nhạc hay tiếng động đã có trong clip; đây là trộn toàn bộ luồng âm thanh gốc ở mức đã chọn.
- Các dự án cũ không lưu thiết lập này vẫn mở với mức Tắt. Nếu lưu mức lớn hơn 0 trong dự án mới, cần mở bằng phiên bản hỗ trợ trộn nền gốc.

## Giọng đọc tiếng Việt cục bộ (Piper — thử nghiệm)
- Cài riêng Python package Piper TTS từ tài liệu chính thức: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md. Không tự cài đặt thư viện, tự tải giọng hay gọi API đám mây.
- Chuẩn bị mô hình tiếng Việt tương thích và được phép sử dụng, gồm cặp `.onnx` và `.onnx.json` cùng thư mục; kiểm tra giấy phép từng mô hình trước khi sử dụng. Chỉ nhận cấu hình eSpeak tiếng Việt (vi), không tự gán giới tính hay vùng miền.
- Trong Lồng tiếng theo cảnh, chọn **Chọn giọng AI Piper**, mở mô hình, chọn mã giọng nếu có nhiều người nói, nhập câu thoại đúng nội dung cần đọc (không nhập tên nhân vật nếu không muốn đọc tên). Lưu từng cảnh. Có thể dùng mô hình khác nhau ở các cảnh khác nhau hoặc giữ bản thu có sẵn.
- Khi xuất, Piper đọc văn bản UTF-8 cục bộ. Sau đó phần mềm tự đo WAV, đồng bộ phụ đề/nhạc nền. Nếu câu đọc quá dài thì báo lỗi thay vì cắt lời hoặc chuyển sang dịch vụ trả phí.
- Kiểm thử tự động dùng bộ mô phỏng CLI tạo WAV hai mã giọng, kiểm tra truyền đúng tiếng Việt và đồng bộ đầu ra MP4; chưa chứng nhận chất lượng mô hình thực tế, giọng nam/nữ hay vùng miền. Cần thử giọng thật trên máy có Piper trước khi dùng cho dự án. Mẫu giọng gắn với cảnh trong phiên làm việc; có thể lưu tên giọng để tái sử dụng qua Thư viện giọng.

## Thư viện giọng Việt
- Mở **Thư viện giọng** ở đầu cửa sổ. Chọn mô hình Piper đã tải, mã giọng nếu có nhiều người nói, nhập câu đọc thử. Bấm **Tạo WAV nghe thử**, chọn tên tệp mới; khi hoàn tất có thể mở bằng trình phát âm thanh mặc định. Bản nghe thử cần Piper thực tế đã cài.
- Sau khi nghe, đặt tên riêng (ví dụ Đinh – Nam Bắc, Ninh – Nữ Bắc) và chọn **Lưu giọng**. Tên do bạn xác định, không phải phân loại giới tính/vùng miền tự động.
- Trong Lồng tiếng theo cảnh, chọn tên ở danh sách đã lưu rồi bấm **Dùng giọng đã lưu**. Lưu cảnh như trước. Tối đa 100 tên giọng; có thể lưu nhiều mã từ cùng mô hình. Chỉ cập nhật tên trùng khi xác nhận.
- Trên Windows, thư viện lưu tham chiếu cục bộ tại `%LOCALAPPDATA%/CreativeStudioLite/voices.json` (hoặc thư mục dự phòng trong thư mục người dùng). Trên hệ khác: `~/.creative-studio-lite/data/voices.json`. Không sao chép mô hình, không lưu bản thu, không gửi dữ liệu lên mạng. Nếu mô hình bị di chuyển, chọn lại và cập nhật tên. Xóa tên giọng không xóa mô hình.
- Bài kiểm thử lưu/đọc lại JSON và WAV nghe thử dùng dữ liệu giả lập, chưa xác minh phát âm hoặc âm thanh nghe thật. Bản xem trước WAV không ghi đè file hiện có.


## Voice Bridge — giọng nói AI v4.0 (thử nghiệm)

- Mở phần mềm giọng nói AI v4.0 trước. Bấm **Giọng AI v4.0** trong khung công cụ và **Kết nối / lấy giọng**. Chỉ gửi yêu cầu đến máy chủ cục bộ 127.0.0.1:18024 khi người dùng bấm nút.
- **Diễn xuất (thử nghiệm):** bấm Cười, Thở dài hoặc Hắng giọng để chèn dấu tương ứng vào vị trí con trỏ trong lời thoại. Các dấu được chuyển nguyên văn sang API AI v4.0; tài liệu OpenAPI không mô tả cú pháp biểu cảm, cần nghe thử trên máy thật để xác nhận engine hỗ trợ. Hàng nút tự xuống hai hàng khi cửa sổ hẹp. Chọn đoạn thoại rồi mở **Kiểu đọc** để thêm Trầm buồn, Hào hứng, Gấp gáp, Độc thoại, Uy nghiêm, Điện thoại hoặc Loa. Chỉ dẫn kiểu đọc được gửi nguyên văn cho engine, nhưng bỏ phần bao chỉ dẫn khỏi phụ đề theo cảnh; giữ nguyên lời nói và dấu âm thanh như [cười]. Tiếng ho riêng chưa xác nhận.
- Ô lời thoại tự xuống dòng theo chiều rộng, có lề trong để gõ tiếng Việt và thanh cuộn dọc. Xuống dòng hiển thị không thêm ký tự vào lời thoại gửi sang AI; Enter vẫn thêm xuống dòng thật. Cần thử bộ gõ tiếng Việt trên máy thực vì vùng soạn ký tự chưa xác nhận do Windows/bộ gõ quản lý.
- Chọn Nano/Turbo, tên giọng, lời thoại, WAV/MP3 và tốc độ; bấm **Tạo và lưu âm thanh**. Chọn tệp mới trên máy. Không ghi đè bản thu có sẵn.
- Nếu phản hồi API có tên tệp hoặc URL âm thanh nhận diện được, chương trình tải tệp và đề nghị dùng làm âm thanh chính. Nếu chưa nhận diện được cấu trúc phản hồi, hãy xuất WAV/MP3 từ ứng dụng giọng nói và nhập thủ công. Chưa xác minh phản hồi thực tế của máy chủ v4.0.
- Sau khi tạo thành công, phần mềm ghi nhớ tên giọng, chế độ, tốc độ và WAV/MP3 riêng cho lời thoại toàn phim và lồng tiếng từng cảnh. Không lưu nội dung lời thoại vào thiết lập này, không sửa thư viện Piper. Khi đổi chế độ, bấm **Kết nối / lấy giọng** để cập nhật danh sách mới. Nếu sửa giọng hoặc lời thoại sau khi tạo, cần tạo bản thu mới trước khi nghe/dùng; tệp âm thanh đã lưu không bị xóa.
- Sau khi tạo bản thu, bấm **Nghe thử** để mở bằng trình phát mặc định hoặc **Dùng làm âm thanh phim**. Trong **Lồng tiếng theo cảnh**, nút **Giọng AI v4.0** mở cầu nối với lời thoại của cảnh đang chọn. Bấm **Dùng bản thu cho cảnh**, sau đó **Lưu cảnh này** và **Áp dụng**. Phụ đề lấy lời thoại từ bản thu vừa tạo (loại bỏ dấu bao kiểu đọc nhận diện được), không dùng nội dung sửa sau khi tạo. Các cảnh đã lưu dựng được ngoại tuyến bằng tệp âm thanh đã tải, ngay cả khi tắt máy chủ giọng nói.
- Thư viện giọng Piper, lồng tiếng theo cảnh, nhập âm thanh bên ngoài, Skill và ComfyUI được giữ lại. Bản thu đã lưu có thể dùng như mọi tệp âm thanh khác, kể cả khi máy chủ ngoài bị tắt. Không quản lý kích hoạt, không truyền mã thiết bị giả, không xóa tệp/mô hình của ứng dụng giọng nói.
- Nút **Ẩn/Mở công cụ** giải phóng khung xem trước. Danh sách clip thu gọn mặc định; bấm số clip để mở danh sách. Nút xuất phim và thanh trạng thái luôn ở dưới.
- Kiểm thử riêng: python -m unittest -v test_vietnamese_voice_bridge.py. Đây là kiểm thử dữ liệu mô phỏng; cần chạy trên máy thật để nghiệm thu kết nối và giao diện Windows.
- Cầu nối chỉ gửi ba loại yêu cầu cần thiết (kiểm tra trạng thái/danh sách giọng, tạo lời thoại, tải âm thanh); từ chối chuyển hướng, proxy và các API xóa dữ liệu/kích hoạt. Kiểm thử dùng một máy chủ HTTP giả lập chạy trên loopback để xác minh tiếng Việt UTF-8 và tải tệp thật, không gọi phần mềm giọng nói hoặc dịch vụ mạng bên ngoài.


## Nhạc nền tự động
- Chọn **Chọn nhạc nền**, chọn tệp MP3/WAV có sẵn trên máy và kéo thanh **Âm lượng** độc lập từ 0 đến 100% (mặc định 25%). Tệp nhạc nền riêng, không thay thế tiếng chính.
- Nhạc được lặp nếu ngắn, cắt theo độ dài phim và giảm dần ở đầu/cuối. Khi có lời thoại theo cảnh, phần mềm giảm nhạc xuống 30% của mức đã chọn trong khoảng nói, chuyển nhẹ vào/ra. Ví dụ mức 25% sẽ còn 7,5% lúc nói.
- Khi sử dụng tiếng gốc hoặc MP3 chung mà không có mốc lời thoại, nhạc giữ mức đã chọn; chưa nhận dạng lời nói hoặc tự đồng bộ theo nhịp nhạc.
- Lệnh mẫu: `--music my-background.mp3 --music-volume 25`, hoặc “Dựng 5 clip theo tên; chèn nhạc nền; xuất MP4” sau khi chọn tệp. Dùng “không chèn nhạc nền” để bỏ nhạc trong lần dựng đó.
- Chỉ sử dụng tệp âm thanh bạn cung cấp; hoàn toàn cục bộ.

## Phụ đề tiếng Việt tự động (Whisper — thử nghiệm)
- Cài riêng package `faster-whisper` cùng một mô hình đa ngôn ngữ CTranslate2 đã tải sẵn. Tài liệu: https://github.com/SYSTRAN/faster-whisper. Thư mục cần model.bin, config.json, tokenizer.json và vocabulary.txt hoặc vocabulary.json. Không chọn model tiếng Anh (.en).
- Chọn **Phụ đề tự động (Whisper)**, chọn thư mục mô hình. Giữ âm thanh gốc hoặc dùng âm thanh mới; không dùng cùng SRT/lời thoại theo cảnh. Nhấn Dựng và xuất MP4.
- Nhận dạng tiếng Việt chạy CPU int8 trên âm thanh chính sau khi sắp xếp/chuyển cảnh và trước khi thêm nhạc nền. Không dịch, không tự xác định người nói. Phụ đề được chèn trực tiếp vào MP4; chưa có màn hình chỉnh văn bản nhận dạng trước khi xuất hay xuất SRT riêng.
- Không tự tải mô hình hoặc gọi dịch vụ trả phí. Dùng đường dẫn tuyệt đối, local_files_only và biến môi trường offline. Nếu thiếu mô hình, thiếu thư viện hoặc không tìm thấy lời nói, phần mềm báo lỗi thay vì xuất phim thiếu phụ đề.
- Lệnh mẫu: `--asr-model D:/models/whisper-small` (giữ âm thanh gốc) hoặc “Dựng 5 clip theo tên; giữ âm thanh gốc; tạo phụ đề tự động; xuất MP4”. Thời gian xử lý tùy CPU và mô hình, có thể dừng.
- Kiểm thử mô phỏng bộ nhận dạng để xác minh lựa chọn ngôn ngữ, mốc thời gian và việc chèn phụ đề thực tế vào MP4. Chưa kiểm chứng mức độ chính xác của mô hình thật trên máy của người dùng.

## AI lập cảnh (tùy chọn)
- Giữ tất cả tệp nguồn cùng thư mục, mở ứng dụng, chọn AI lập cảnh.
- Cần Ollama và mô hình GGUF cài riêng. Tắt Ollama Cloud và khởi động lại trước khi nhập ý tưởng. Xem https://docs.ollama.com/faq — phần mềm không tự xác minh cài đặt cloud.
- Chọn chủ đề trong 13 kỹ năng, số cảnh, tỷ lệ; tìm mô hình trên máy rồi bấm AI tạo cảnh. Xem kết quả và lưu JSON hoặc prompt TXT. Clip vẫn cần được tạo ở công cụ tương ứng rồi nhập vào mục dựng phim.
- Kiểm thử Ollama sử dụng mô phỏng API, chưa xác minh chất lượng đầu ra mô hình thật. Tạo clip qua ComfyUI cục bộ và nhận dạng phụ đề bằng Whisper cục bộ còn ở mức thử nghiệm; có thể nhập SRT để ghép tự động. Không kèm Python, Ollama hoặc FFmpeg dưới dạng file thực thi.

## Hồ sơ phong cách — gợi ý theo Skill và video mẫu
- Trong AI lập cảnh, chọn Skill hoặc Tự gợi ý, tùy chọn áp dụng hồ sơ video mẫu, rồi mở **Phong cách**. Chương trình gợi ý nhịp dựng, ánh sáng, tương phản, tông màu, độ rực màu, chuyển động máy và bố cục. Gợi ý theo quy tắc cục bộ, không cần mô hình. Khi đủ mẫu, số liệu ảnh có thể điều chỉnh nhịp/màu/độ sáng; chuyển động máy và bố cục chỉ là đề xuất theo Skill, không phải góc máy đã nhận dạng.
- Chỉnh từng mục, **Lưu JSON mới** để giữ hồ sơ riêng, **Mở JSON** để dùng lại. **Áp dụng phong cách** mới đưa lựa chọn vào phiên lập cảnh; **Bỏ phong cách** xóa tham chiếu phiên hiện tại. Không sửa 13 Skill gốc hoặc ghi đè hồ sơ cũ. Gợi ý lại sẽ thay bản nháp sau xác nhận.
- Khi tạo cảnh trực tiếp, chỉ dẫn phong cách đã duyệt được đưa vào yêu cầu AI, đồng thời bổ sung mô tả tiếng Anh chung vào prompt từng cảnh hợp lệ để mang theo khi lưu JSON, xuất prompt hoặc tạo clip. Với Trợ lý sản xuất thủ công, tùy chọn đưa phong cách vào prompt mặc định tắt. Không sao chép video mẫu, không tự đổi thông số render/clip. Chỉ dẫn là gợi ý và công cụ tạo hình có thể phản hồi khác.
- Định dạng danh sách cảnh v1 không đổi. Khi mở danh sách đã lưu, hồ sơ phong cách đang áp dụng được bỏ để tránh lẫn dự án; prompt đã sinh vẫn chứa chỉ dẫn trước đó. Hồ sơ JSON riêng không nhúng vào dự án. Không tự huấn luyện mô hình.
- Kiểm thử gợi ý 13 Skill, hồ sơ Unicode đọc/lưu không ghi đè, từ chối schema sai và bổ sung chỉ dẫn qua cả hai đường lập cảnh. Chưa nghiệm thu chất lượng hình ảnh model thật.

## Phân tích video mẫu — nhịp dựng tham chiếu (thử nghiệm)
- Trong AI lập cảnh, bấm **Phân tích video mẫu**, chọn video MP4/MOV/MKV/WebM đã có quyền sử dụng trên máy. Phân tích FFmpeg CPU một luồng, lấy mẫu RGB 96×54 ở 5 fps (chỉ co hình để thống kê, không dùng làm video đầu ra) tổng tối đa 90 giây (video dài hơn lấy ba cửa sổ 30 giây đầu, giữa và cuối; không tính khoảng nhảy giữa các cửa sổ); không giải mã nội dung âm thanh. Có thể Dừng, không sửa hay xuất lại video nguồn.
- Hiển thị độ phân giải, fps, thời lượng, có/không luồng âm thanh, thời gian đã phân tích, số điểm biến đổi hình mạnh, các vị trí ước tính và trung vị khoảng giữa các điểm. Chớp sáng, chuyển động nhanh có thể gây nhận nhầm; chuyển cảnh nhẹ có thể bị bỏ sót. Không phải bộ phát hiện chuyển cảnh AI hoàn chỉnh, chưa nhận dạng góc máy, khuôn mặt, nội dung, âm nhạc hoặc lời thoại. Bổ sung độ sáng trung bình luma, độ lệch chuẩn luma trong khung, chênh lệch kênh màu, cân bằng đỏ/lam và độ thay đổi luma giữa hai mẫu không đột biến. Đây là chỉ số pixel, không phải nhiệt độ màu vật lý, chất lượng ánh sáng hay tốc độ camera. Có thể bị ảnh hưởng bởi vật thể, viền đen và nội dung cảnh.
- **Lưu hồ sơ** tạo JSON v2 mới chỉ chứa thống kê nhịp dựng và hình ảnh tổng hợp. **Mở hồ sơ** nhận cả v1 (nhịp dựng) và v2 (thêm màu/độ sáng/biến đổi hình). **Dùng hồ sơ tham chiếu** áp dụng hồ sơ vào cửa sổ lập cảnh; **Bỏ tham chiếu** bỏ hồ sơ đang dùng. Không tự ghi vào Skill hoặc dự án.
- Khi AI tạo cảnh, xác nhận riêng nếu muốn gửi thống kê nhịp dựng tổng hợp cùng ý tưởng sang Ollama/Open WebUI. Trong Trợ lý sản xuất thủ công, tùy chọn đưa thống kê vào prompt mặc định tắt. Không gửi video, ảnh, âm thanh, tên tệp hay timeline mẫu. Chỉ gợi ý nhịp tương đối và đặc điểm màu/độ sáng tổng hợp để tạo nội dung nguyên bản, không tái tạo video mẫu.
- Kiểm thử bằng clip tổng hợp với điểm đổi màu đã biết, kiểm tra dừng trước khi chạy, tệp gốc bất biến và JSON hồ sơ không ghi đè. Chưa nghiệm thu video người dùng hoặc tốc độ trên máy cũ.

## Trợ lý sản xuất — dùng cả khi không cài AI
- Trong AI lập cảnh, nhập ý tưởng, chọn số cảnh, tỷ lệ, Skill (hoặc Tự gợi ý), nguồn video, rồi bấm **Trợ lý sản xuất**. Chương trình chuẩn bị quy trình theo 13 Skill hoàn toàn cục bộ, không chạy mô hình hoặc kết nối mạng.
- Tab **Prompt cho AI** chứa yêu cầu có cấu trúc JSON hiện hành; sao chép và tự dán vào AI bạn có quyền dùng. Bộ nhớ nhân vật không đi kèm mặc định; nếu muốn chia sẻ, bật tùy chọn rõ ràng. Không tự gửi dữ liệu, không đảm bảo công cụ ngoài miễn phí.
- Tab **Nhập kết quả** nhận JSON thuần hoặc một khối mã JSON, kiểm tra đúng số cảnh, trường, dữ liệu, giữ bộ cảnh hiện có nếu sai. Chỉ thay danh sách khi người dùng xác nhận. Sau đó có thể lưu JSON, lưu prompt từng cảnh, nhập clip hoặc tạo phim như trước.
- Cách này tương thích với AI nào trả đúng schema, không cần API key, không tự chạy lệnh/tool từ phản hồi. Gợi ý quy trình dựa trên Skill, chưa phân tích hình ảnh video hoặc tự suy luận bằng LLM. Thời lượng 5–8 giây/cảnh chỉ là ước tính chưa tính chuyển cảnh.

## Bộ nhớ nhân vật và dự án — dùng chung các bộ não AI
- Trong AI lập cảnh, bấm **Bộ nhớ nhân vật**. Mỗi nhân vật một dòng: `Tên | Ngoại hình | Trang phục | Tính cách`. Ví dụ: `Đinh | Tóc đen ngắn, gương mặt điềm tĩnh | Quần âu, giày | Điềm đạm`. Có thể để trống một trường mô tả nhưng giữ đủ 4 cột và ít nhất một mô tả. Thêm ghi chú bối cảnh, ánh sáng, phong cách ở ô riêng.
- Tối đa 8 nhân vật, 6000 ký tự nội dung tổng; chọn **Lưu JSON mới** để lưu tệp bộ nhớ độc lập (không ghi đè), **Mở JSON** để dùng lại. Chọn **Áp dụng** mới đưa bộ nhớ vào cửa sổ AI lập cảnh. Không tự quét tài liệu, không tải ảnh, không tự lưu nền.
- Khi bấm AI tạo cảnh, xác nhận gửi bộ nhớ văn bản cùng ý tưởng sang bộ não đang chọn. Làm việc như nhau với Ollama và Open WebUI. Chỉ đưa văn bản tham chiếu vào prompt, không thao tác hệ thống hay chạy công cụ. Không bảo đảm AI giữ đúng ngoại hình; ảnh tham chiếu vẫn do người dùng cung cấp tại công cụ tạo video.
- Định dạng danh sách cảnh v1 không đổi. Bộ nhớ lưu riêng, không nhúng vào dự án hoặc danh sách cảnh; khi mở một danh sách cảnh đã lưu, bộ nhớ đang áp dụng được xóa khỏi phiên lập cảnh để tránh dùng nhầm (tệp bộ nhớ đã lưu giữ nguyên). Mở lại tệp bộ nhớ đúng dự án nếu cần.
- Kiểm thử lưu/đọc JSON Unicode, từ chối hồ sơ sai, không ghi đè, không kết nối khi chưa xác nhận, kiểm tra nội dung prompt với adapter mô phỏng. Chưa nghiệm thu kết quả nhân vật do model thật tạo.

## Bộ não AI — Open WebUI (tùy chọn, thử nghiệm)
- Trong AI lập cảnh, mặc định vẫn là **Ollama trực tiếp**. Chọn **Open WebUI cục bộ** nếu đã cài máy chủ riêng; nhập cổng (mặc định 8080) và API key của chính máy chủ Open WebUI (không phải khóa OpenAI). Tài liệu chính thức: https://docs.openwebui.com/reference/api/
- Chỉ kết nối 127.0.0.1, chỉ GET /api/models và POST /api/chat/completions, không có proxy/redirect hay gửi dữ liệu sang provider khác từ Creative Studio. Key được che trong giao diện và chỉ giữ trong bộ nhớ của cửa sổ; không lưu dự án, thiết lập hoặc log. Máy chủ Open WebUI có thể lưu/chuyển tiếp dữ liệu tùy cấu hình của nó.
- Trước khi tìm mô hình và tạo cảnh, hãy xác nhận máy chủ tin cậy, chỉ dùng Ollama local, đã tắt Cloud, các Function/Filter, công cụ ngoài và kết nối từ xa. Danh sách chỉ nhận mã mô hình Ollama GGUF trùng chính xác với danh sách Ollama trực tiếp; không nhận alias workspace hoặc nhà cung cấp khác. Đây là bộ lọc thận trọng, không xác minh được toàn bộ hành vi máy chủ. Không tự tải hay cài AI.
- Hai bộ kết nối dùng chung kiểm tra JSON/Skill và định dạng lưu cảnh; không có tự động chuyển provider. Nếu mô hình, API key, phiên bản hoặc JSON không tương thích, báo lỗi và giữ kế hoạch cũ. Không chạy công cụ MCP, tác vụ hệ thống hay tự gửi file. Kho kiến thức và workspace model chưa được tích hợp.
- Kiểm thử Open WebUI dùng HTTP loopback mô phỏng, kiểm tra xác thực, lọc mô hình, UTF-8 và từ chối redirect/JSON sai. Chưa nghiệm thu máy chủ Open WebUI hoặc mô hình thật; bật tùy chọn này không làm mô hình thông minh hơn một cách tự động.

## Tạo clip bằng ComfyUI cục bộ (thử nghiệm)
- Cài sẵn ComfyUI và mô hình video phù hợp, chạy máy chủ tại 127.0.0.1:8188. Cần workflow video API JSON của bạn, không phải JSON bố cục canvas. Trong node CLIPTextEncode chứa prompt chính, đặt toàn bộ text thành `{{PROMPT}}`. Cần đúng một node SaveVideo chọn MP4.
- Trong AI lập cảnh, lập danh sách cảnh rồi bấm **Tạo clip ComfyUI cục bộ**. Chọn workflow API và thư mục lưu, xác nhận chạy trên máy. Phần mềm tự gửi từng prompt (kèm chuyển động) vào workflow và nhận MP4 theo thứ tự. Sau khi hoàn tất, có thể nhập cả bộ clip vào màn hình dựng.
- Giới hạn các node core đã hỗ trợ, kiểm tra metadata cục bộ; không nhận custom node, API node, máy chủ từ xa, không tự tải mô hình hoặc chuyển sang dịch vụ trả phí. Bộ kết nối không đăng nhập, không gửi khóa API. Bạn cần bảo đảm bản cài ComfyUI tin cậy; phần mềm không thể kiểm chứng tất cả hành vi nội bộ/ngoại tuyến của máy chủ.
- Tỷ lệ, thời lượng, độ phân giải, seed, ảnh tham chiếu và mô hình giữ theo workflow sẵn có. Không tự chuyển cấu hình canvas hoặc tự tải ảnh tham chiếu. Cần workflow xuất MP4 thực sự; không giả định mọi workflow video đều tương thích. Chỉ kiểm tra những file xuất từ SaveVideo đúng tác vụ.
- Mỗi lần tạo dùng một thư mục riêng và tên shot-001.mp4, shot-002.mp4… Không ghi đè. Khi dừng chờ, hết thời gian hoặc lỗi, giữ các cảnh đã tải; không tự gửi lại hay hủy toàn bộ queue (tác vụ ComfyUI đang chạy có thể tiếp tục). Không tự nhập bộ cảnh thiếu.
- **Kiểm tra phim → ComfyUI: tạo cảnh thiếu/làm lại…**: chọn thư mục clip đang làm; chỉ đề xuất các số cảnh thiếu hoặc được đánh dấu làm lại. Bỏ qua cảnh trùng/trống/lỗi tên liên kết, báo tệp ngoài danh sách; rà soát và xác nhận số cảnh trước khi chạy. Giữ nguyên số cảnh gốc, tạo trong thư mục con riêng, không thay thế clip hoặc tự bỏ cờ làm lại. Dùng **Tiến độ từng cảnh → Nhập/thay clip** để kiểm tra và nạp từng bản mới, sau đó duyệt clip. Nếu dừng/lỗi, giữ các bản đã tải và không tự gửi lại. Chế độ tạo toàn bộ phim và nhập clip Flow/Muse không đổi.

- CI dùng máy chủ HTTP giả lập trên loopback và MP4 tạo từ khung màu để kiểm thử gửi, nhận, thứ tự, giới hạn node và dừng chờ. Chưa kiểm thử mô hình video thật, tốc độ hoặc chất lượng trên GPU người dùng. Tài liệu API chính thức: https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx

## Mở lại danh sách cảnh và nhập cả thư mục
- Trong AI lập cảnh, dùng **Lưu JSON** để lưu danh sách đã tạo. Lần sau bấm **Mở JSON** để mở lại đúng danh sách Creative Studio Lite v1, không cần Ollama hoặc kết nối mạng. Danh sách khác định dạng, sai Skill/tỷ lệ/số cảnh hoặc thứ tự bị từ chối; không thay dữ liệu đang mở nếu đọc lỗi.
- Tạo clip bằng công cụ bất kỳ, lưu theo số cảnh (shot-001.mp4, shot-002.mp4...). Bấm **Nhập clip từ thư mục** sau khi mở hoặc tạo danh sách. Hỗ trợ MP4, MOV, WebM, MKV và đuôi lặp như shot-001.mp4.mp4; không phân biệt hoa/thường. Chỉ đọc thư mục được chọn, bỏ qua tệp không theo tên cảnh.
- Báo cụ thể những số cảnh thiếu, trùng hay ngoài danh sách; nhập cả bộ đúng thứ tự hoặc không nhập gì. Không đổi tên, di chuyển, xóa hoặc ghi đè nguồn. Bước này kiểm tra tên và tệp không rỗng; FFprobe/FFmpeg kiểm tra nội dung video thực tế khi dựng.
- Sau khi xác nhận nhập thành công, cửa sổ lập cảnh đóng và màn hình dựng hiển thị toàn bộ clip, tỷ lệ đã chọn và thứ tự tăng dần. Khi thay bộ clip, lời thoại theo cảnh cũ bị bỏ sau xác nhận; kiểm tra lại âm thanh chung, nhạc nền và phụ đề trước khi xuất MP4.

## Một lệnh: dùng một danh sách lời thoại cho cả phim
- Dùng clip có số cảnh riêng, ví dụ shot-001.mp4, shot_2_closeup.mp4. Số cảnh 1–30, không trùng; có thể nhập theo thứ tự tùy ý.
- Lưu một TXT UTF-8 theo mẫu của AI lập cảnh: mỗi dòng `1 | Đinh | Chào em!` hoặc `2 | Ninh | Chào anh!`. Tên giọng phải khớp chính xác tên đã lưu trong thư viện Piper. Giới hạn 160 ký tự mỗi lời thoại.
- Trong Dựng theo lệnh, chọn **Piper từ danh sách cảnh — MP4** Nếu các clip cùng thư mục có đúng tệp `loi-thoai.txt`, phần mềm tự tìm tệp này; nếu không, chọn TXT một lần. Dùng “tạo giọng Piper từ tệp danh sách cảnh” để buộc chọn tệp khác; CLI `--dialogue-script` luôn có ưu tiên. Lệnh: **Dựng tất cả clip; tạo giọng Piper từ danh sách cảnh; xuất MP4; kiểm tra phim sau xuất**. CLI: `--dialogue-script loi-thoai.txt` và tùy chọn `--voice-library`.
- Khớp theo số cảnh chứ không theo thứ tự dòng hoặc vị trí clip. Giữ lời thoại đã thiết lập; thiếu cảnh, trùng số hoặc sai tên giọng thì báo lỗi trước khi dựng. Không gọi API. Cần Piper và mô hình giọng Việt đã cài.

## Một lệnh: tạo giọng Piper từ kịch bản
- Lưu trước các giọng Piper tiếng Việt cục bộ, ví dụ Đinh/Ninh, trong Thư viện giọng. Cần cài Piper và mô hình .onnx/.onnx.json hợp lệ. Không tự tải mô hình.
- Mỗi clip chưa có lời thoại cần một TXT UTF-8 cùng tên gốc, gồm hai dòng: tên giọng đã lưu (dòng 1), câu thoại tối đa 160 ký tự (dòng 2). Ví dụ shot-2.txt: dòng 1 Ninh, dòng 2 Chào anh! Tên giọng khớp không phân biệt hoa thường, không tự đoán giọng vùng miền.
- Chọn clip, dùng lệnh **Dựng tất cả clip; tạo giọng Piper theo kịch bản; xuất MP4; kiểm tra phim sau xuất**. Với TXT nằm ở thư mục riêng, dùng “tạo giọng Piper từ thư mục”; CLI có thể dùng --dialogue-folder và --voice-library trỏ đến thư viện đã lưu.
- Kế hoạch hiển thị tên mô hình, mã giọng và lời thoại. Xác nhận trước khi tổng hợp giọng. Giữ cảnh đã thiết lập; thiếu TXT, tên giọng, mô hình hoặc Piper thì dừng; không gọi API, không chuyển provider. Phụ đề căn theo thời lượng bản thu thực tế, nếu giọng dài hơn khoảng cảnh có thể dùng thì dừng và yêu cầu rút ngắn câu hoặc giảm chuyển cảnh.
- Kiểm thử tự động dùng mô hình/engine Piper mô phỏng, tạo WAV thử phân biệt mã giọng và MP4 thật; chưa xác nhận chất lượng giọng Việt của mô hình trên máy người dùng.

## Một lệnh: nhập lời thoại, dựng, kiểm tra sau xuất
- Chọn các clip. Đặt bản thu (WAV/MP3...) và TXT cùng tên gốc với clip trong thư mục clip; cảnh đã có lời thoại thì giữ nguyên. Ví dụ: **Dựng tất cả clip theo tên; nhập lời thoại tự động; lời thoại 90%; tỷ lệ 9:16; xuất MP4; kiểm tra phim sau xuất**.
- Lệnh tự tạo phụ đề từ TXT, thay âm thanh/SRT/Whisper chung trong lần dựng này (không đổi thiết lập đang mở), giữ nhạc nền nếu đã chọn. Không chấp nhận lệnh giữ âm thanh gốc hay thiết lập phụ đề riêng cùng lúc. Nếu thiếu bất kỳ cặp nào, dừng trước khi dựng. Nếu clip nằm nhiều thư mục và chưa đủ lời thoại, chọn thư mục lời thoại chung. Nếu bản thu nằm riêng, thay cụm lệnh bằng “nhập lời thoại từ thư mục” rồi chọn thư mục một lần (CLI cung cấp --dialogue-folder).
- Xem kế hoạch, gồm từng tệp bản thu và nội dung lời thoại, rồi xác nhận và chọn nơi xuất. Không tự tạo giọng hay hiểu nội dung câu nói. Kiểm tra kỹ thuật sau xuất lấy mẫu tối đa 6 giây; có thể có cảnh báo và không xác nhận chất lượng toàn phim. Tệp đã xuất vẫn được giữ nếu kiểm tra bị hủy/lỗi.
- CLI: `python creative_studio_lite.py --clips-folder "D:/clip" --dialogue-folder "D:/voice" --out "D:/film.mp4" --command "Dựng tất cả clip theo tên; nhập lời thoại tự động; xuất MP4; kiểm tra phim sau xuất"`. Có thể bỏ --dialogue-folder nếu bản thu/TXT nằm cùng clip. Không nhập nhầm MP4 đã xuất trong thư mục clip; dùng thư mục nguồn riêng. CLI trả mã 2 nếu kiểm tra sau xuất báo lỗi hoặc không hoàn tất; MP4 đã tạo vẫn giữ nguyên.
- Lưu kế hoạch dựng chỉ lưu kết quả ghép lời thoại và thiết lập dựng; yêu cầu kiểm tra sau xuất thuộc câu lệnh này, không được lưu dưới dạng thiết lập dự án. Câu lệnh là bộ từ khóa tiếng Việt giới hạn, không phải AI tổng quát.

## Nhập lời thoại hàng loạt
- Trong **Lồng tiếng theo cảnh**, chọn **Nhập thư mục** chứa bản thu MP3/WAV/M4A/AAC/FLAC/OGG và TXT UTF-8 một dòng (tối đa 160 ký tự) cùng tên gốc với clip. Ví dụ: shot-2.mp4 → shot-2.wav + shot-2.txt.
- So khớp tên gốc không phân biệt hoa thường; không dựa vào vị trí trong danh sách. Chỉ bổ sung cảnh chưa có lời thoại, giữ nguyên cảnh đã lưu và liệt kê cảnh thiếu cặp. Từ chối cặp trùng, TXT lỗi, âm thanh rỗng; chỉ tìm trực tiếp trong thư mục, không lấy liên kết tượng trưng.
- Kiểm tra danh sách và xác nhận trước khi nhập. Nếu đang sửa cảnh, lưu cảnh đó trước. Sau đó bấm **Áp dụng** để đưa vào dự án; có thể nghe/kiểm tra bản thu theo cách thông thường. Không tự nhận dạng nội dung lời nói, không tạo giọng AI hoặc gọi mạng. Kiểm tra thời lượng và định dạng âm thanh thực tế khi dựng; phụ đề lấy từ TXT.

## Nhập nhanh các clip từ thư mục
- Bấm **Thư mục**, chọn thư mục chứa clip, xem đúng thứ tự dự kiến và xác nhận thay danh sách hiện tại. Tự sắp theo số trong tên (shot-2 trước shot-10); nếu đang bật đảo ngược, danh sách xác nhận cũng đảo ngược.
- Chỉ lấy video MP4/WebM/MOV/MKV trực tiếp trong thư mục, bỏ liên kết tượng trưng và tên bắt đầu bằng dấu chấm. Không tìm thư mục con, không phân tích nội dung. Nếu thư mục có phim đã xuất trước đó, hãy chọn clip riêng để tránh nhập nhầm.
- Tối đa 30 clip và 5.000 mục thư mục; nếu quá giới hạn hoặc gặp video rỗng, không nhập một phần. Không sửa tệp gốc. Lời thoại của cảnh còn lại được giữ; nếu mất lời thoại của cảnh bị bỏ, phần mềm hỏi xác nhận như khi chọn clip thủ công.

## Lưu và mở lại dự án dựng phim
- Chọn **Lưu dự án mới** để tạo tệp `.cstudio.json` chứa danh sách clip, tỷ lệ, thứ tự, tắt tiếng gốc, chuyển cảnh, âm thanh thay thế, phụ đề SRT, nhạc nền/âm lượng, tham chiếu mô hình Whisper và từng lời thoại/giọng theo cảnh. Sau đó **Mở dự án** để khôi phục cùng thiết lập; không cần chạy lại AI.
- Tệp dự án chỉ chứa thiết lập và đường dẫn, không nhúng media/mô hình, không lưu khóa API. Tệp nằm trong thư mục dự án được lưu bằng đường dẫn tương đối; nguồn ngoài thư mục giữ đường dẫn tuyệt đối. Có thể di chuyển cả thư mục cùng nguồn bên trong; nguồn bên ngoài cần ở đường dẫn cũ hoặc được nối lại thủ công như bên dưới.
- Mở tệp dự án tin cậy; định dạng không hợp lệ sẽ báo lỗi và giữ nguyên trạng thái đang mở. Không chạy AI hoặc render khi mở dự án. Chỉ kiểm tra tham chiếu/định dạng; các điều kiện tương thích âm thanh/phụ đề, thời lượng, khả năng đọc video và cài đặt thư viện được kiểm tra khi dựng. Không nhận URL/UNC, nhưng không thể xác định mọi ổ đĩa được ánh xạ từ mạng.
- Lưu phiên bản mới bằng tên mới (không tự lưu nền, không ghi đè). Đây là dự án dựng phim, tách biệt với JSON danh sách cảnh. Không tự cập nhật tệp dự án cũ.
- Khi thiếu nguồn, chọn lần lượt tối đa 8 thư mục chứa clip, âm thanh, phụ đề hoặc mô hình bị thiếu. Chỉ khớp tên tệp trực tiếp trong các thư mục đã chọn, không quét thư mục con hay xác minh nội dung. Xem và xác nhận danh sách thay thế; nếu thiếu tệp, trùng tên ở nhiều thư mục hoặc trùng đích, không mở dự án phục hồi. Nguồn còn hợp lệ giữ nguyên. Sau khi kiểm tra, lưu bản dự án mới; bản gốc không bị thay đổi.
- Trên màn hình xác nhận phục hồi, **Kiểm tra nhanh** mở báo cáo kỹ thuật tùy chọn (metadata toàn dự án và khung đầu của mỗi clip được nối lại). Có thể mở bản nháp còn lỗi để chỉnh sửa, không tự dựng. Trước khi thay dự án đang mở, chương trình luôn đối chiếu lại thiết lập, đường dẫn phục hồi và dấu vân tay mẫu nguồn; nếu thay đổi trong lúc xác nhận thì dừng. Không chứng minh tệp mới có cùng nội dung với nguồn gốc đã mất.
- Có thể tự động render từ dự án đã lưu bằng lệnh `python creative_studio_lite.py render-project "D:/video/phim.cstudio.json" --out "D:/video/phim.mp4"`. Lệnh dùng toàn bộ thiết lập đã lưu, không ghi đè đầu ra, không chuyển sang AI trả phí. Thêm `--verify` để kiểm tra kỹ thuật trước và sau khi dựng lại: lỗi trước xuất chặn MP4; lỗi sau xuất trả mã 2 nhưng giữ MP4 đã tạo và in đường dẫn. Cảnh báo không chặn xuất. Việc kiểm tra chỉ đọc metadata và lấy mẫu tối đa 6 giây sau xuất, không thay thế xem thử phim. Không có `--verify` thì giữ hành vi cũ.

## Tạo phim MP4 tự động từ danh sách cảnh (thử nghiệm)
- Mở hoặc tạo danh sách cảnh, chọn **Tạo phim MP4 tự động**, chọn workflow API JSON ComfyUI cục bộ như phần trên. Có thể chọn âm thanh chính, nhạc nền riêng, phụ đề SRT và mờ chồng. Điều chỉnh âm lượng lời thoại/âm thanh chính, nền gốc và nhạc nền độc lập (0–100%). Khu vực thiết lập cuộn được, nút xác nhận luôn ở dưới. Chọn nơi lưu MP4 và xác nhận một lần.
- Sau xác nhận, phần mềm tự tạo từng clip, lưu trong thư mục riêng cạnh phim, lưu `film.cstudio.json` (gồm nguồn tiếng và mức âm lượng), thêm vào lịch sử **Mở dự án**, kiểm tra kỹ thuật, rồi dựng và xuất MP4 theo tỷ lệ danh sách cảnh. Nếu không chọn lời thoại hoặc âm thanh chính, dùng hộp **Giữ tiếng gốc khi không có lời thoại** (mặc định tắt). Nếu chọn lời thoại hoặc âm thanh chính, thanh **Nền gốc khi có thoại** mặc định 25%, kéo về 0% để tắt nền gốc. Khi không có tiếng gốc, lời thoại hoặc nhạc nền, video im lặng. Giữ nguyên tiếng gốc toàn phần, không tách giọng nói cũ khỏi tiếng môi trường. Có thể phối nhạc nền có sẵn với Piper hoặc âm thanh chính; không tự tạo nhạc, tự viết lời thoại hay đồng bộ khẩu hình.
- Kiểm tra cấu hình, FFmpeg/FFprobe, bộ mã hóa H.264, tên đích chưa tồn tại và âm thanh/SRT trước khi gửi tác vụ. Từ chối cùng một tệp làm âm thanh chính và nhạc nền. Thời lượng clip do workflow quyết định. Sau khi đủ clip và lưu dự án, kiểm tra trước dựng bắt buộc; báo cáo có lỗi thì giữ dự án và không xuất MP4. Sau xuất, kiểm tra kỹ thuật lấy mẫu tối đa 6 giây; lỗi hoặc gián đoạn kiểm tra sau xuất giữ MP4 đã tạo và báo rõ để xem lại. Cảnh báo không chặn xuất.
- Hai báo cáo `quality-before.txt` và `quality-after.txt` được lưu khi hoàn tất từng lần kiểm tra, cạnh dự án trong thư mục phim. Báo cáo dùng cho nghiệm thu kỹ thuật, không chứng minh chất lượng toàn phim, độ khớp khẩu hình hoặc nhận diện nhân vật. Nếu lịch sử không ghi được, vẫn có thể mở tệp dự án trực tiếp.
- Không ghi đè, không tự chuyển sang AI trả phí, không tự gửi lại tác vụ lỗi. Nếu dựng lỗi, giữ clip và dự án đã lưu để sửa/xuất lại; nếu dừng trước khi lưu dự án, giữ clip. Dừng chờ không nhất thiết hủy tác vụ ComfyUI đang chạy.
- Kiểm thử tích hợp qua HTTP loopback mô phỏng ComfyUI, khung màu và tín hiệu âm thanh thử, dựng MP4 9:16 thật với chuyển cảnh và SRT. Chưa xác minh GPU/mô hình tạo video thực trên máy người dùng.

- Dòng lệnh xuất tiến trình/lỗi bằng UTF-8 kể cả khi chạy qua cửa sổ hoặc chương trình Windows dùng mã hóa ANSI.

- **Dùng kinh nghiệm** trong hộp thoại tạo phim: sau khi chọn nguồn âm thanh/nhạc, phần mềm ưu tiên gợi ý hậu kỳ đã duyệt trong hồ sơ phim nếu cùng tỷ lệ, số cảnh phù hợp và cùng kiểu âm thanh/nhạc. Nếu không có, tìm gợi ý đồng thuận từ ít nhất hai phim đã ghi nhớ đúng ngữ cảnh. Chỉ khi bấm nút và xác nhận mới thay chuyển cảnh (0, 200, 300, 500 ms nếu đủ số cảnh) và mức âm lượng của nguồn đang dùng. Không đổi tỷ lệ, clip, giọng, tệp nhạc hoặc kiểu âm thanh; có thể chỉnh lại trước khi xuất. Không tự ghi nhớ phim mới hoặc gọi AI.

- Sau khi phim tự động xuất thành công và kiểm tra kỹ thuật sau xuất không có lỗi, mở **Kiểm tra phim → Kinh nghiệm phim vừa xuất…** (hoặc chọn xem/đánh giá ngay trong thông báo hoàn thành). Bấm **Xem phim** để mở trình phát, quay lại và xác nhận **Hài lòng · Ghi nhớ** nếu đạt. Lưu thiết lập thực tế của dự án đã dựng, không lưu đường dẫn MP4, lời thoại hoặc nội dung video; mẫu dùng chung với bộ nhớ hậu kỳ ở màn hình chính. Một lần xuất chỉ có một mã đánh giá. Nếu tệp đã mất, trống hoặc thay đổi thông tin kích thước/dấu thời gian/định danh hệ thống tệp, không ghi nhận bản đó. Đây là kiểm tra tệp nhẹ, không băm toàn bộ video hay xác nhận người dùng đã xem hết phim. Mục chờ đánh giá chỉ giữ trong cửa sổ lập cảnh; không tạo mục chờ khi dựng hoặc kiểm tra sau xuất thất bại.

- **Thiết lập bằng lệnh** ở cửa sổ Tạo phim MP4 tự động: mở khung văn bản có sẵn lệnh phản ánh thiết lập hiện hành. Sửa rồi bấm Kiểm tra và nạp. Ví dụ khi đã chọn tệp lời thoại và nhạc nền: `Dựng tất cả cảnh; tỷ lệ 9:16; chuyển cảnh 300ms; tiếng nền gốc 25%; lời thoại 100%; nhạc nền 20%; xuất MP4`. Chỉ nạp mức âm lượng, chuyển cảnh, giữ/tắt tiếng gốc khi không có lời thoại sau xác nhận. Không đổi tỷ lệ/số cảnh/thứ tự hoặc chọn/bỏ nguồn; không tìm tệp, tạo giọng, xem thử hay xuất tự động từ nút này. Nếu lệnh không phù hợp thì không áp dụng phần nào; muốn xuất vẫn chọn nơi lưu và xác nhận. Dùng bộ lệnh tiếng Việt cục bộ, không cần AI.
- Trong cùng hộp lệnh, chọn **Mẫu dùng kinh nghiệm**, hoặc nhập `Dùng kinh nghiệm; lời thoại 90%`. Chỉ lấy kinh nghiệm đã duyệt tương thích tỷ lệ, số cảnh và kiểu âm thanh (ưu tiên kinh nghiệm dự án, nếu không có thì ít nhất hai phim đồng thuận theo đa số). Lệnh rõ ràng thay thế giá trị ghi nhớ; xem tổng hợp nguồn gợi ý và thông số cuối trước khi xác nhận. Không tự chuyển nguồn, không lưu thêm dữ liệu và không gọi AI. Nếu thiếu kinh nghiệm phù hợp, không áp dụng lệnh.

## Lồng tiếng và nhận dạng phụ đề trong quy trình tự động
- Trong hộp thoại **Tạo phim MP4 tự động**, chọn **Lồng tiếng Piper** để dán lời thoại đã duyệt, mỗi dòng: `1 | Tên giọng đã lưu | Chúc mừng năm mới!`. Mỗi cảnh tối đa một câu (160 ký tự); chọn đúng tên profile từ Thư viện giọng, có thể đổi giọng nam/nữ từng cảnh. Cảnh không có lời thoại vẫn có thể có nền gốc/nhạc nền nếu đã chọn. Phần mềm không tự sửa lời hay đại từ xưng hô, không tự viết thoại.
- Sau khi tạo clip, dự án tự gắn từng câu với clip tương ứng. Piper tạo WAV, phần dựng đặt lời thoại vào cảnh và sinh phụ đề theo chính nội dung/thời lượng giọng đọc. Không dùng đồng thời âm thanh mới, SRT hoặc Whisper. Nếu lời thoại dài hơn cảnh, giữ dự án để sửa; không cắt lời.
- Nếu có tệp âm thanh mới, có thể chọn **Phụ đề Whisper** và thư mục mô hình cục bộ để tự nhận dạng tiếng Việt. Không chọn đồng thời SRT hoặc Piper. Cần cài mô hình và thư viện trước; kiểm tra các điều kiện này trước khi gửi tác vụ tạo clip.
- Không tự tải giọng/mô hình, không gọi AI trả phí. Kiểm thử dùng bộ giọng/nhận dạng mô phỏng và video thử, không xác nhận chất lượng phát âm thật hay GPU.

## Kiểm tra dấu duyệt trước khi dựng clip có sẵn

- Trong **AI lập cảnh → Tạo phim MP4 tự động** với nguồn clip có sẵn và danh sách cảnh đã lập, sau khi chọn thư mục, Creative Studio kiểm tra đủ số cảnh và đối chiếu SHA-256 của những clip có dấu duyệt. Hiển thị các cảnh cần làm lại, dấu duyệt không còn khớp, cảnh chưa có dấu duyệt và số cảnh đã xác minh. Thiếu/trùng/tệp lỗi thì chưa mở bước xuất phim.
- Có thể tiếp tục với cảnh chưa duyệt sau khi xác nhận trạng thái; không tự duyệt hoặc thay cờ, không bắt buộc dùng bộ nhớ khi chỉ ghép clip. Trước khi lưu dự án mới, kiểm tra lại đường dẫn, kích thước, dấu thời gian và mã SHA-256 của các clip có dấu duyệt so với lần xác nhận. Nếu bộ cảnh thay đổi, dừng và yêu cầu kiểm tra lại.
- Chỉ xác minh nội dung byte của clip có dấu duyệt, không phân tích ngữ nghĩa hay khóa clip trong lúc dựng. Clip chưa duyệt chỉ có kiểm tra dấu tệp và kiểm tra kỹ thuật sẵn có. Không thay âm thanh, Skill, thư viện giọng hoặc tệp nguồn.

## Chọn nguồn video: nhẹ trên máy cũ hoặc ComfyUI
- Mặc định **Nguồn video: Clip có sẵn (Flow/Muse)** trong cửa sổ AI lập cảnh. Chọn số cảnh, tỷ lệ (hoặc mở danh sách cảnh đã lưu), chọn **Tạo phim MP4 tự động** và thư mục clip được đánh số shot-001.mp4, shot-002.mp4… Không cần kịch bản AI, Ollama, ComfyUI hay GPU để chạy chế độ này.
- Dùng chung tùy chỉnh âm thanh, nhạc nền, mức âm lượng, Piper, Whisper, phụ đề SRT và mờ chồng; thực hiện cùng quy trình lưu dự án và kiểm tra trước/sau xuất. Clip nguồn giữ nguyên; bản dựng, dự án và báo cáo được lưu cạnh nơi xuất, không cần ghi vào thư mục nguồn. Nếu có danh sách cảnh đang mở, số cảnh và tỷ lệ của danh sách được dùng; nếu không có thì dùng lựa chọn trên cửa sổ.
- Khi có máy mạnh và workflow phù hợp, đổi **Nguồn video** sang **ComfyUI cục bộ**. Chế độ này cần danh sách cảnh, workflow và mô hình đã cài; không tự chuyển qua lại giữa các cách. Chức năng chọn clip thông thường ở màn hình chính vẫn dùng được với tên file bất kỳ.

## Gói Windows chạy thử có trình khởi động
- Tải artifact `creative-studio-lite-windows-preview` từ lượt GitHub Actions thành công, giải nén toàn bộ ZIP. Đọc BAT-DAU.txt và bấm START-WINDOWS.cmd. Không chạy trực tiếp trong WinRAR.
- Trình khởi động kiểm tra Python 3.10+, Tkinter và khả năng gọi FFmpeg/FFprobe trên PATH; báo lỗi nếu thiếu. Chạy `.\START-WINDOWS.cmd --check` để chỉ kiểm tra điều kiện. Không cài phụ thuộc, không tải mô hình, không yêu cầu quyền quản trị và không thay đổi cài đặt bảo mật.
- Gói chỉ chứa mã nguồn, hướng dẫn, trình khởi động, BUILD-INFO.txt (commit) và SHA256SUMS.txt. Chưa phải bộ cài EXE/MSI, không kèm Python hoặc FFmpeg. Các thành phần AI tùy chọn cài riêng nếu cần.
- CI Windows chạy thử trình khởi động từ thư mục đóng gói có khoảng trắng và ký tự tiếng Việt (kiểm tra điều kiện và mở giao diện smoke). Không xác nhận driver/GPU của máy người dùng, không ký số gói. Nếu trình duyệt/Windows cảnh báo, không bỏ qua bảo vệ; kiểm tra nguồn gói trước.

### Kiểm tra khả năng xuất MP4 ngay trong gói Windows
- Chạy `.\START-WINDOWS.cmd --self-test` để tự kiểm tra dựng hai clip tổng hợp, chèn tín hiệu âm thanh thử và phụ đề tiếng Việt, xuất H.264 720x1280, xác minh kích thước/codec/thời lượng/âm thanh rồi dọn thư mục tạm. Không sử dụng AI hay media cá nhân; không sửa các tệp ứng dụng.
- Lượt đóng gói sẽ chạy chính phép thử này từ gói staged, ngoài kiểm tra điều kiện và giao diện. Công cụ đóng gói xuất log UTF-8 để hỗ trợ đường dẫn tiếng Việt kể cả khi Windows dùng mã hóa ANSI.

### Chọn đúng FFmpeg khi Windows có nhiều phiên bản
Ưu tiên cặp FFmpeg/FFprobe do người dùng cung cấp trong `ffmpeg/bin`,
sau đó tìm cặp hoàn chỉnh trong gói Gyan.FFmpeg được WinGet cài tại
`%LOCALAPPDATA%/Microsoft/WinGet/Packages`, rồi mới dùng PATH.
Không quét ổ đĩa hoặc thay đổi PATH hệ thống. Kiểm tra mã hóa H.264
(libx264 với preset) trước khi xử lý, in đường dẫn ở lệnh --check.

### Xem trước nhẹ
Chọn clip từ danh sách để xem ảnh đầu cảnh (PNG tối đa 300×260)
và thông tin kích thước/thời lượng. Với cửa sổ đủ rộng (1180 pixel),
khung xem trước nằm bên phải; cửa sổ hẹp tự ẩn khung và vẫn có nút
phát bằng trình phát mặc định. Đọc ảnh trong luồng nền, không tạo
tệp trung gian hoặc sửa video nguồn. Không phải trình phát timeline
thời gian thực; có thể mở clip gốc hoặc MP4 vừa xuất để nghe/xem.


### Chuẩn bị môi trường FaceFusion CPU tùy chọn
Gói Windows có SETUP-FACEFUSION-CPU.cmd. Cần Python 3.12 64-bit và mã nguồn
FaceFusion chính thức đã giải nén tại thư mục riêng. Trình trợ giúp yêu
cầu xác nhận trước khi tạo .venv và cài các phụ thuộc CPU qua Internet,
kiểm tra cú pháp installer (--skip-conda; lựa chọn default), giới hạn
pip vào môi trường riêng, kiểm tra phụ thuộc và ONNX CPU. Không ghi đè
môi trường đã có, không tự tải mô hình, không chạy cùng START-WINDOWS.cmd.
Dùng Kiểm tra cài đặt trong Creative Studio sau khi hoàn tất. Phương án
venv chưa được nghiệm thu với installer thật và model thực trên Windows;
nếu phiên bản không hỗ trợ, dùng Conda theo hướng dẫn chính thức.

### Kiểm tra trước khi dựng

- Khi dựng theo lệnh có kiểm tra trước hoặc dựng lại dự án đã lưu với `--verify`, chương trình đối chiếu trạng thái tệp clip, âm thanh, SRT và mô hình giọng/phụ đề cục bộ trước và sau kiểm tra, rồi kiểm tra lại trước khi dựng. Nếu nguồn đã đổi hoặc mất, hãy kiểm tra lại. Cơ chế nhẹ dùng thông tin tệp và dấu vân tay SHA-256 của tối đa 96 KiB mỗi tệp (toàn bộ tệp nhỏ, đầu/giữa/cuối tệp lớn), để nhận biết cả thay đổi cùng kích thước khi dấu thời gian chưa cập nhật. Không khóa nguồn, không lưu dấu vân tay vào dự án, không xác minh từng byte của tệp lớn hoặc trong lúc dựng.

- Trong báo cáo kiểm tra trước dựng, chọn **Hiển thị → Timeline** để xem thứ tự thực tế, mốc bắt đầu/kết thúc từng cảnh, thời lượng không chồng dành cho lời thoại theo cảnh và tổng thời gian dự kiến. Tính ngay từ metadata đã đọc, không tạo giọng hay render thêm. Nếu thiếu thời lượng hoặc cảnh quá ngắn cho mờ chồng, báo không đủ dữ liệu thay vì đưa Timeline thiếu cảnh. Sao chép đầy đủ bao gồm Timeline; đây là ước tính, chưa phải timeline chỉnh sửa theo khung hình.
- Timeline còn hiển thị độ dài bản thu lời thoại, thời gian dư/vượt cửa sổ thoại của cảnh, và độ dài âm thanh chính so với phim. Với SRT, đếm mục phụ đề xuất hiện từng cảnh, kể cả mục qua vùng mờ chồng (có thể đếm ở hai cảnh), và tổng số mục kết thúc ngoài phim ước tính. Không tự sửa/cắt lời thoại hay SRT; không đưa nội dung câu thoại vào Timeline. Piper và Whisper chưa chạy được ghi rõ chưa xác định. Timeline còn liệt kê số mục SRT giao từng điểm cắt/mờ chồng và vượt cuối phim (theo thứ tự mục trong tệp, không dựa vào số ID gốc). Hiển thị tối đa 8 số đầu cho mỗi vị trí và tổng số; chỉ là vị trí cần xem thử, không coi phụ đề qua chuyển cảnh là lỗi.
- Nếu lời thoại hoặc âm thanh/SRT vượt khung lớn hơn khoảng một khung hình, Timeline thử các mức mờ chồng thấp hơn (500/300/200/0 ms) và đề xuất mức lớn nhất có thể chứa mọi nguồn đã đo. Nếu không mờ chồng vẫn thiếu thời lượng, báo số giây cần bổ sung hình hoặc xem lại bản thu/mốc phụ đề. Nếu mức mờ chồng khiến một cảnh quá ngắn và Timeline hiện tại không hợp lệ, vẫn thử mức thấp hơn từ thời lượng đã đọc, kể cả lời thoại/SRT. Chỉ mở quyền điều chỉnh sau kiểm tra nguồn; không cho phép dựng bản lỗi, phải kiểm tra lại sau khi đổi. Chỉ gợi ý, không tự đổi thiết lập; nguồn chưa đo được đánh dấu rõ, và đổi chuyển cảnh cần kiểm tra lại mốc hình/SRT.
- Khi kiểm tra từ màn hình dựng chính, nếu có mức mờ chồng thay thế hợp lệ và nguồn đã đo đủ, nút **Áp dụng …s** (hoặc **Bỏ mờ chồng**) hiện cạnh bộ lọc. Chỉ đổi thông số sau khi xác nhận và đối chiếu lại thiết lập/trạng thái nguồn; đóng báo cáo cũ, bạn cần kiểm tra lại trước khi dựng. Không tự xuất phim, không đổi clip, âm thanh hoặc SRT. Trong Dựng theo lệnh, nút áp dụng có thể sửa riêng kế hoạch nhận được sau xác nhận, không sửa câu lệnh đã lưu hoặc dự án đang mở. Giao diện cập nhật mô tả và kế hoạch lưu, khóa nút dựng đến khi kiểm tra lại thành công. Nếu chỉ kiểm tra dự án hoặc dùng CLI, vẫn chỉ đưa gợi ý.
- Nút **Kiểm tra** ở khung công cụ: đọc metadata nguồn cục bộ, ước tính thời lượng sau mờ chồng, báo tỷ lệ khác nhau, lời thoại/SRT có nguy cơ vượt thời gian, cấu hình xung đột và thiếu tiếng gốc. Không dựng phim, không tạo giọng, không sửa nguồn.
- Trong AI lập cảnh, nút **Rà soát cảnh** kiểm tra prompt/mô tả trùng nguyên văn, mô tả chuyển động/bối cảnh trống, tên nhân vật lặp và thiết lập khác danh sách. Không đánh giá ngữ nghĩa hoặc tự sửa prompt.
- Thời lượng là ước tính; chưa thể đo thời lượng Piper chưa tạo hay khẳng định chất lượng khẩu hình. Kiểm tra cuối vẫn là Xem thử phim.

### Thư viện phong cách
- AI lập cảnh → Phong cách → **Thư viện**. Mở mẫu đã lưu hoặc thêm hồ sơ tham chiếu hiện tại/nhập các hồ sơ JSON do Phân tích video mẫu tạo. Tối đa 12 hồ sơ cho mỗi mẫu, 100 mẫu đã lưu.
- Tổng hợp gợi ý dùng trung vị thống kê theo từng hồ sơ đủ 2 giây (nhịp chỉ dùng khi có điểm đổi hình mạnh, màu chỉ dùng hồ sơ v2); hồ sơ giống hệt nhau chỉ tính một lần. Bố cục và chuyển động là gợi ý theo Skill, không phải nhận dạng.
- **Tổng hợp đồng thuận** là lựa chọn mới trong thư viện: xem số phiếu của từng nhóm nhịp, ánh sáng, tương phản, tông và độ rực màu. Với nhiều hồ sơ đủ mẫu, chỉ nạp lựa chọn có đa số nghiêm ngặt và ít nhất hai phiếu đã đo; nếu xung đột hoặc thiếu bằng chứng thì giữ bản chỉnh. Một hồ sơ hữu ích được ghi rõ là gợi ý một mẫu. Giữ nguyên bố cục và chuyển động đã chọn, xác nhận trước khi nạp; nút **Trung vị** vẫn giữ phương pháp cũ.
- Lưu mẫu mới không ghi đè; nạp mẫu vào bản chỉnh, tùy chỉnh rồi áp dụng. Xóa cần xác nhận. Mẫu lưu trong thư mục dữ liệu riêng cạnh thư viện giọng, không ghi vào Skill có sẵn. Không lưu tên/đường dẫn video, khung hình, âm thanh hoặc mốc cắt; không gọi AI hoặc huấn luyện mô hình.

- **AI lập cảnh → Trợ lý sản xuất → Phong cách → Học từ video cùng Skill**: chỉ tổng hợp hồ sơ đã lưu đúng Skill, bỏ bản trùng và hồ sơ không đủ dữ liệu. Ưu tiên mẫu hiện tại nếu hữu ích, sau đó mẫu lịch sử có thời gian phân tích dài hơn; tối đa 12 hồ sơ, hiển thị số dùng/tổng số đủ điều kiện và phiếu từng đặc điểm. Cần ít nhất một hồ sơ lịch sử, hai hồ sơ khác biệt và một đặc điểm có đa số nghiêm ngặt. Giữ phong cách đã duyệt (hoặc gợi ý Skill/mẫu hiện tại) ở các đặc điểm chưa đủ phiếu, kể cả bố cục/chuyển động. Khi duyệt, lưu kèm đúng hồ sơ được dùng; không tự đưa vào prompt hoặc gửi dữ liệu. Lựa chọn tổng hợp từ công thức đã lưu vẫn độc lập.

### Bộ nhớ kinh nghiệm sản xuất
- Sau khi kiểm tra phim đã xuất chính thức từ trình dựng, mở **Kinh nghiệm → Hài lòng · Ghi nhớ** và đặt tên. Chỉ lưu thiết lập thực tế của lần xuất thành công gần nhất trong phiên; không lưu tự động, không ghi nhận bản xem thử hoặc lần dựng lỗi.
- Mỗi lần xuất chỉ có một đánh giá. Có thể dùng lại hoặc bỏ đánh giá; tối đa 200 mục. Bộ nhớ lưu tỷ lệ, chuyển cảnh, kiểu nguồn âm thanh và mức âm lượng có sử dụng, không lưu đường dẫn, lời thoại, tên tệp phim hoặc nội dung video.
- Gợi ý chỉ xuất hiện nếu ít nhất hai phim cùng kiểu nguồn âm thanh/nhạc có thiết lập giống nhau và chiếm đa số. Khi xác nhận áp dụng chỉ thay tỷ lệ, chuyển cảnh và mức âm lượng; không đổi nguồn, thứ tự clip, Skill hoặc thư viện giọng. Nếu chỉ chọn một clip thì giữ nguyên chuyển cảnh. Không gọi AI, không tự huấn luyện.

### Trợ lý sản xuất dùng kinh nghiệm đã duyệt
- AI lập cảnh → Trợ lý sản xuất → **Kinh nghiệm**. Chọn kiểu âm thanh dự kiến và có/không nhạc nền. Trợ lý chỉ xét các đánh giá cùng tỷ lệ và kiểu âm thanh; loại mờ chồng nếu chỉ có một cảnh. Cần ít nhất hai đánh giá đồng thuận và chiếm đa số. Không đủ dữ liệu thì không đưa cấu hình chắc chắn.
- **Duyệt cho AI lập cảnh** cho phép bổ sung gợi ý hậu kỳ vào yêu cầu Ollama/Open WebUI, sau khi xác nhận lần nữa trước khi gửi. Không gửi tên đánh giá, tệp hoặc nội dung lời thoại. Bỏ duyệt để trở về prompt thường. Khi số cảnh/tỷ lệ không còn phù hợp, phải chọn lại hoặc bỏ duyệt.
- Tab Prompt cho AI có ô **Bao gồm gợi ý hậu kỳ** mặc định tắt, chỉ bật khi muốn sao chép lời khuyên tới AI ngoài. Schema JSON cảnh không đổi. **Nạp vào trình dựng chính** chỉ thay các nút tỷ lệ, chuyển cảnh, âm lượng được duyệt sau xác nhận, không đổi clip/nguồn tiếng, không áp dụng ngầm vào pipeline tự động.

### Cập nhật phong cách cho danh sách cảnh đã có

- Sau khi chọn phong cách (kể cả **Học từ video cùng Skill**), vào **AI lập cảnh → Kiểm tra phim → Cập nhật phong cách vào cảnh…**. Xác nhận danh sách cảnh bị thay đổi. Lựa chọn bỏ phong cách rồi chạy lệnh này sẽ gỡ dòng phong cách do Creative Studio gắn, không xóa văn bản tự viết hoặc ràng buộc nhân vật.
- Thay dòng phong cách chuẩn đã gắn, không nối thêm nhiều hướng dẫn mâu thuẫn. Nếu dòng đã sửa khác định dạng hoặc prompt vượt giới hạn, không thay bất kỳ cảnh nào; sửa prompt rồi thử lại. Rà soát kế hoạch cảnh báo nếu dòng hướng dẫn chưa khớp hồ sơ.
- Chỉ cảnh có prompt thay đổi được đánh dấu làm lại và bỏ dấu duyệt cũ. Giữ nguyên thư mục clip, các cảnh không đổi, tệp gốc, phần tiếng và thư viện. Lưu hồ sơ phim mới để giữ tiến độ. Prompt xuất cho Flow/Muse/ComfyUI dùng bản đã cập nhật; không tự tạo clip hoặc sửa nội dung video thực tế.

### Kiểm tra phim sau xuất
- Nút **Kiểm tra MP4** cạnh mở/lưu dự án: chọn phim vừa xuất hoặc MP4 khác. Đọc codec, kích thước, fps, thời lượng, sự hiện diện tiếng, chênh thời lượng luồng hình/tiếng. Với phim chính thức vừa xuất trong phiên và chưa bị sửa, đối chiếu tỷ lệ/tiếng đã chọn và thời lượng hình sau nối (trước ghép tiếng/phụ đề).
- Lấy tối đa ba đoạn ngắn (đầu, giữa, cuối), tổng vùng mẫu không quá 6 giây; cảnh báo hình gần đen, mẫu hình tĩnh, tiếng gần im lặng và đỉnh mẫu sát 0 dBFS. Có thể là chủ ý, không kết luận méo tiếng, độ khớp khẩu hình hay chất lượng nội dung. Không kiểm tra toàn phim.
- Kiểm tra chạy CPU, có thể dừng, không sửa nguồn, không lưu audio/khung hình mẫu. Có thể sao chép báo cáo; không tự ghi vào bộ nhớ kinh nghiệm hoặc gửi AI.

### Nhắc việc chất lượng đã duyệt
- Sau khi kiểm tra trước dựng, rà soát cảnh hoặc kiểm tra MP4, chọn **Nhắc chất lượng**. Các mục liên quan đến báo cáo được đánh dấu gợi ý, nhưng không được tự chọn. Chọn những mục bạn muốn nhớ, bỏ mục không còn cần rồi bấm Lưu nhắc việc. Chỉ lưu mã nhắc việc cố định trong tệp riêng cạnh thư viện giọng, không lưu báo cáo, tên video, đường dẫn, mốc thời gian, mẫu hình/tiếng. Tệp lỗi được giữ nguyên.
- Kiểm tra trước dựng hiển thị nhắc việc đã lưu dưới dạng thông tin, không phải lỗi mới. Trợ lý sản xuất → Quy trình có nhắc việc phù hợp kiểu âm thanh đã chọn và nút Quản lý nhắc việc. Các nhắc về hòa tiếng/lời thoại được lọc khi dự kiến phim im lặng.
- Prompt cho AI có lựa chọn Bao gồm nhắc việc chất lượng đã lưu mặc định tắt; khi bật chỉ chèn lời nhắc kỹ thuật chung. Không tự chuyển nhắc việc sang nhà cung cấp AI cục bộ/ngoài, tự đổi thiết lập hoặc cập nhật Skill.

### Hồ sơ phim — lưu và tiếp tục phần lập cảnh

Trong **AI lập cảnh → Hồ sơ phim**, chọn **Lưu hồ sơ mới…** để lưu tệp
`.cplan.json` ngay cả khi chưa có danh sách cảnh. Chọn **Mở hồ sơ…** để tiếp tục:
ý tưởng, Skill (kể cả Tự gợi ý), số cảnh, tỷ lệ, nguồn clip, bộ nhớ nhân vật,
hồ sơ phân tích video mẫu, phong cách và các mẫu thống kê đã duyệt, kinh nghiệm
hậu kỳ và danh sách cảnh cuối cùng đã kiểm tra đều được khôi phục.
Nếu thiết lập hiện tại khác danh sách cảnh cũ hoặc kinh nghiệm không còn phù hợp,
phần mềm hiện cảnh báo; không tự tạo cảnh mới.

Hồ sơ lưu tại nơi bạn chọn, không ghi đè tệp cũ, không tự tải/gửi dữ liệu.
Không chứa khóa API, cấu hình kết nối AI, tệp video/âm thanh hay liên kết tới
tệp phương tiện. Kết nối AI cần xác nhận lại khi mở hồ sơ.
Tệp có thể chứa nội dung kịch bản và tên nhân vật do bạn nhập; chỉ chia sẻ
khi phù hợp. Lưu JSON danh sách cảnh và dự án dựng MP4 `.cstudio.json` vẫn độc lập.
Thư viện Skill, giọng nói, phong cách và kinh nghiệm chung không bị thay đổi.

### Thư viện phong cách — tự gợi ý mẫu cho phim mới

Trong **AI lập cảnh → Phong cách → Thư viện**, các mẫu bạn đã lưu được xếp
theo Skill của phim hiện tại: cùng Skill trước, mẫu tổng quát tiếp theo,
các Skill khác vẫn mở được thủ công. Nếu đã phân tích video tham chiếu mới,
Creative Studio ưu tiên trong mỗi nhóm các mẫu có lựa chọn nhịp và màu gần
với thống kê đủ dữ liệu; nếu chưa có thống kê đủ, so với gợi ý mặc định của
Skill. Dòng trạng thái nói rõ lý do gợi ý và số hồ sơ đã lưu.
Đây là so sánh các lựa chọn đã duyệt, không phải điểm chất lượng phim hay
nhận dạng nội dung, bố cục, chuyển động máy từ video. Không tự áp dụng mẫu:
bấm **Mở**, rồi **Nạp vào bản chỉnh** và **Áp dụng phong cách** khi hài lòng.
Không cần mô hình AI, không gọi mạng, không thay đổi thư viện gốc.

### Trợ lý sản xuất — tổng hợp phong cách từ thư viện

Trong **AI lập cảnh → Trợ lý sản xuất → Phong cách**, xem mẫu đã lưu cùng
Skill hoặc mẫu tổng quát mà không cần mở thư viện riêng. Nếu cùng Skill
có ít nhất hai công thức phong cách khác nhau, trợ lý có thể tạo gợi ý
tổng hợp: chỉ ghi nhận lựa chọn có ít nhất hai công thức ủng hộ và chiếm
đa số tuyệt đối. Công thức trùng nhau (kể cả đổi tên) không tăng số phiếu.
Các lựa chọn chưa đồng thuận giữ gợi ý mặc định hoặc từ hồ sơ tham chiếu
hiện tại. Đây là tổng hợp sở thích đã lưu, không phải đánh giá kết quả phim
hay huấn luyện mô hình AI; không gắn hồ sơ nguồn giả cho mẫu tổng hợp.

Bấm **Duyệt cho phim** mới thay phong cách trong phần lập cảnh; có thể
chỉnh lại ở cửa sổ Phong cách hoặc bỏ. Tùy chọn đưa phong cách vào prompt
AI luôn cần chọn riêng, kể cả sau khi duyệt. Kinh nghiệm hậu kỳ và nhắc
việc chất lượng vẫn giữ cơ chế duyệt độc lập; không đổi clip, âm thanh,
thư viện chung hoặc tự gọi AI.

### Kiểm tra phim ngay từ phần lập cảnh

Trong **AI lập cảnh → Kiểm tra phim**, chọn **Kiểm tra kế hoạch** ngay cả
khi chưa có danh sách cảnh. Báo cáo phân biệt phần cần làm khi chọn ComfyUI
với phần tùy chọn khi ghép clip có sẵn; rà soát cài đặt khác danh sách
cảnh đã lưu, prompt trùng, nhân vật, phong cách và kinh nghiệm hậu kỳ.
Chọn **Kiểm tra nguồn video…** để đối chiếu thư mục clip đánh số hoặc kiểm
tra cấu trúc workflow API JSON cục bộ. Không gửi prompt, không kết nối
server, không dựng phim; kiểm tra tệp không xác nhận giải mã video hoặc
mô hình có thể chạy. Để kiểm tra kỹ thuật clip, giọng nói, thời lượng và
phụ đề, dùng nút Kiểm tra ở màn hình dựng chính sau khi nhập media.

Khi tạo/nhập clip từ danh sách đã lưu có số cảnh, tỷ lệ hoặc Skill khác
thiết lập đang chọn, chương trình hỏi xác nhận dùng danh sách đó thay vì
âm thầm lấy thông số cũ. Không buộc phải lập cảnh bằng AI nếu chỉ muốn
ghép clip có sẵn.

### Tiến độ từng cảnh

Trong **AI lập cảnh → Kiểm tra phim → Tiến độ từng cảnh…**, mở danh sách
cảnh đã tạo hoặc nhập JSON, rồi chọn thư mục chứa clip `shot-001.mp4`, …
Phần mềm phân biệt cảnh có tệp, còn thiếu, tệp lỗi/rỗng hoặc bị trùng số;
cảnh ngoài danh sách hiện ở dòng trạng thái. Tệp có mặt không được coi là
đã duyệt chất lượng. Bấm **Quét lại** sau khi tải clip mới từ Flow/Muse.
Chọn một hoặc nhiều cảnh để đánh dấu **Làm lại** hoặc bỏ đánh dấu, rồi
**Lưu prompt thiếu/làm lại**; prompt giữ nguyên số cảnh, không đánh số
lại. Tệp lỗi/trùng cần xử lý thủ công hoặc chủ động đánh dấu làm lại;
không tự đổi tên, xóa hay tạo lại clip. Có thể lưu prompt riêng cho
những cảnh đang chọn.

Khi lưu Hồ sơ phim mới, v3 lưu dấu duyệt thủ công bằng SHA-256 của clip
và số cảnh; v2 chỉ lưu đánh dấu làm lại, v1 không có tiến độ. Bản mới
mở được cả ba định dạng; bản cũ không đọc được v3. Sửa cảnh chỉ bỏ dấu
duyệt của cảnh bị sửa; tạo danh sách mới khởi tạo tiến độ mới. Thư mục
và kết quả quét chỉ giữ trong phiên làm việc, không lưu đường dẫn clip
vào hồ sơ. Mở lại hồ sơ cần chọn thư mục để xác minh nội dung tệp.
Nếu nhập/dựng clip có sẵn khi còn đánh dấu làm lại, chương trình hỏi
xác nhận. Không gọi AI hay tự đánh giá chất lượng video.

**Lọc và sao chép nhanh:** chọn bộ lọc Tất cả cảnh, Thiếu / làm lại,
Tệp lỗi / trùng, Đã đánh dấu làm lại hoặc Có tệp. Dòng trạng thái cho
biết số cảnh đang hiện và đang chọn. **Chọn tất cả** chỉ chọn những
cảnh đang hiện; chuyển bộ lọc sẽ bỏ chọn các cảnh bị ẩn. Nút **Sao chép
prompt** đưa prompt các cảnh đang chọn vào clipboard để dán vào Flow/Muse,
không tự gửi qua mạng. Nút lưu prompt thiếu/làm lại vẫn xử lý toàn bộ
danh sách, kể cả khi có bộ lọc đang bật.


### Lập cảnh bằng câu lệnh tiếng Việt
Trong AI lập cảnh, bấm **Lệnh sản xuất** (trước đây là Lệnh lập cảnh). Sửa các trường trên dòng đầu; từ dòng Ý tưởng trở đi là kịch bản tự do. Có thể gõ một lệnh ngắn riêng thay cho mẫu, không thay đổi thiết lập hoặc nội dung phim.

```text
Skill: Tự gợi ý; Số cảnh: 8; Tỷ lệ: 9:16; Nguồn: Clip có sẵn (Flow/Muse); Phong cách: Giữ hiện tại; Bước: Chỉ nạp
Ý tưởng: Chuyện tình Đinh và Ninh tại quán cà phê.
```

Dùng tên hoặc mã của một trong 13 Skill, hoặc Tự gợi ý. Gợi ý cục bộ hiển thị từ khóa khớp; nếu hòa điểm hoặc không có dữ liệu thì chọn Đa chủ đề. Với Bước: Chỉ nạp (hoặc bỏ trường Bước), sau xác nhận nạp ý tưởng, Skill cụ thể, số cảnh, tỷ lệ và nguồn video. Không thay danh sách cảnh đã mở, không sửa thư viện hay bộ nhớ, không tải mô hình hoặc gọi AI. Mở Trợ lý sản xuất để dùng quy trình tương ứng, hoặc bấm AI tạo cảnh sau khi kiểm tra kết nối và các thiết lập đã duyệt.

- Đổi trường tùy chọn thành `Phong cách: Học từ video` để lập một đề xuất phong cách từ thống kê tham khảo. Ưu tiên đa số ít nhất hai hồ sơ khác biệt của đúng Skill (tối đa 12, có thể gồm mẫu hiện tại); chỉ đổi các đặc điểm đo được có đồng thuận. Nếu chưa đủ đa số nhưng có video hiện tại đủ mẫu, ghi rõ gợi ý từ một video. Giữ các lựa chọn còn lại của phong cách đã duyệt tương thích hoặc gợi ý Skill. Nếu thiếu bằng chứng, từ chối cả lệnh, không nạp một phần.
- Xem đầy đủ 7 đặc điểm, nguồn bằng chứng, rồi xác nhận. Chỉ lưu phong cách trong dự án đang mở khi duyệt; không tự lưu vào thư viện, sửa danh sách cảnh cũ hoặc gửi dữ liệu tới AI. Đây là thống kê nhịp và màu/độ sáng, không phải học danh tính, nội dung, lời thoại hoặc sao chép video mẫu.

### Trợ lý sản xuất — Công cụ phù hợp kế hoạch

Mở **AI lập cảnh → Trợ lý sản xuất → Công cụ**. Danh sách đề xuất theo Skill, nguồn video và kiểu âm thanh/nhạc ở tab Kinh nghiệm. Clip có sẵn giữ ưu tiên nhẹ; ComfyUI cần workflow và mô hình riêng. Chọn AI cục bộ (Ollama/Open WebUI) và xác nhận trước mới được ưu tiên, nhưng vẫn chưa chứng minh chạy được. Dùng trợ lý nhập JSON nếu không có mô hình phù hợp.

**Kiểm tra cài đặt** chỉ tìm FFmpeg/FFprobe, gói Piper/faster-whisper và số hồ sơ trong thư viện giọng. Không đọc clip, không mở máy chủ AI, không thực thi mô hình hoặc tải tệp. Trạng thái “Tìm thấy thành phần” không phải nghiệm thu hoạt động. AI v4.0, ComfyUI, FaceFusion vẫn cần kiểm tra riêng; không tự chuyển nhà cung cấp. Lồng tiếng theo cảnh ưu tiên Piper nếu chưa phát hiện thiếu thành phần; bản thu ngoài là phương án dự phòng trong trình dựng chính. MV không tự tạo nhạc hoặc xác nhận khớp lời hát.

**Điều phối bước tiếp theo bằng tiếng Việt:** dùng lệnh ngắn Tiếp tục phim, Lập cảnh, Mở Trợ lý sản xuất, Kiểm tra kế hoạch, Tạo cảnh thiếu/làm lại, Dựng clip đã có hoặc Phục hồi lần dựng. Hoặc thêm `Bước: Tiếp tục phim` (hay một bước hợp lệ khác trừ phục hồi) vào dòng đầu lệnh lập cảnh. Không có trường Bước thì chỉ nạp như trước. Lệnh ngắn không nạp lại hồ sơ. Hộp lệnh hiển thị bước được hiểu trước khi xác nhận; các xác nhận cục bộ/nguồn/tệp ở từng chức năng vẫn được giữ nguyên. Lập cảnh dùng AI cục bộ đã chọn và xác nhận nếu sẵn sàng, nếu chưa thì mở Trợ lý sản xuất thủ công. Nếu tuyến điều phối thay đổi giữa duyệt và thực hiện, dừng và yêu cầu duyệt lại. Không thực thi lệnh shell, không hiểu tùy ý mọi câu tiếng Việt, không tự chuyển công cụ hay chạy liên tục các bước. Nội dung kịch bản sau Ý tưởng không được diễn giải như lệnh.

**Lệnh rút gọn tự nhiên:** có thể viết `Tạo phim tình cảm 8 cảnh 9:16 bằng Flow về Đinh và Ninh gặp nhau` hoặc `Lập cảnh: Đinh và Ninh đi chơi`. Các từ mở đầu Lập cảnh/Tạo phim/Tạo video/Tạo MV bắt đầu ở bước lập cảnh; Chuẩn bị phim chỉ nạp thiết lập. Các trường bỏ qua giữ lựa chọn hiện tại (Skill, số cảnh, tỷ lệ, nguồn video); hiển thị danh sách trường dùng lại và đoạn ý tưởng được nhận trước khi duyệt. Chọn thể loại, 1–30 cảnh, tỷ lệ, nguồn Flow/Muse/clip có sẵn hoặc ComfyUI cục bộ; có thể yêu cầu học từ video. Flow/Muse nghĩa là sử dụng clip có sẵn, không tự gửi nhiệm vụ đến website. Dùng dấu hai chấm, “Ý tưởng:” hoặc “về” để bắt đầu kịch bản; mọi nội dung sau đó không được thực thi như lệnh. Không tự chuyển thời lượng giây thành số cảnh hoặc suy đoán thiết lập chưa hỗ trợ; lệnh có trường lặp, mâu thuẫn hoặc không nhận dạng sẽ được từ chối, không sửa dự án. Đây là bộ phân tích ngữ pháp nhẹ chạy ngoại tuyến, không phải mô hình hiểu mọi câu tự do.

### Theo dõi tiến độ sản xuất

Mở **AI lập cảnh → Kiểm tra phim → Tiến độ sản xuất**. Màn hình tổng hợp ý tưởng/Skill, danh sách cảnh, bộ nhớ/phong cách, tình trạng bộ clip, dấu duyệt, hậu kỳ và bằng chứng bản xuất trong phiên. Có thể chọn thư mục clip để quét tên/tình trạng tệp, xác minh dấu duyệt SHA-256 đã lưu và đọc nhật ký phục hồi phù hợp. Không giải mã hay tự xác nhận nội dung. Thư mục không được ghi vào hồ sơ phim chỉ vì đã quét. Hiển thị cảnh khớp, cảnh không khớp/chưa xác minh được, cảnh thiếu tệp và cảnh còn cần xem/duyệt. Bước sau vẫn kiểm tra lại; có thể mất thời gian khi clip lớn, đóng hộp để dừng.
- Nếu chưa có danh sách cảnh cho ComfyUI, Tiến độ sản xuất gợi ý AI lập cảnh khi đã chọn mô hình và xác nhận cục bộ; nếu thiếu điều kiện, mở Trợ lý sản xuất. Chưa xác minh máy chủ chạy được.
- Khi đã có danh sách cảnh ComfyUI nhưng chưa có thư mục đã quét, ưu tiên **Chọn thư mục clip**, kể cả thư mục trống nếu bắt đầu mới, thay vì tự đề xuất tạo lại toàn bộ.
- Khi quét bộ cảnh ComfyUI, ưu tiên xử lý tệp trùng/lỗi/ngoài danh sách; nếu chỉ thiếu cảnh hoặc có cờ làm lại, **Tạo cảnh thiếu/làm lại** dùng đúng thư mục đã chọn, quét lại và xác nhận số cảnh. Không tự gửi lại tác vụ hoặc ghi đè.
- Khi bộ cảnh đã đủ nhưng còn clip chưa duyệt hoặc không khớp SHA-256, **Duyệt cảnh còn lại** mở Tiến độ từng cảnh với bộ lọc Cần xem/duyệt. Có thể dùng lệnh sản xuất `Duyệt cảnh còn lại` trực tiếp hoặc `Tiếp tục hồ sơ phim: Duyệt cảnh còn lại`; vẫn cần xác nhận. Chỉ khi đủ dấu duyệt khớp, mới đề xuất **Dựng clip đã có** và tiếp tục xác minh nguồn, không gọi lại ComfyUI hay đổi nguồn video. Vẫn có lựa chọn dựng thủ công với xác nhận riêng. Có thể chọn riêng **Kiểm tra phim → Dựng từ clip đã có…**. Nếu bấm tạo phim với nguồn ComfyUI khi đã có thư mục bộ cảnh đang làm, chọn dùng lại clip, tạo mới toàn bộ hoặc hủy.


Nút bước tiếp theo đề xuất mở đúng màn hình hiện có: lập cảnh, kiểm tra kế hoạch, chọn nguồn, quản lý từng cảnh hoặc chuẩn bị dựng. Không tự đổi nguồn, gọi ComfyUI, thay clip, lưu hồ sơ hoặc xuất phim; tất cả xác nhận và kiểm tra nguồn hiện có vẫn được giữ nguyên. Bản xuất trước trong phiên không xác nhận kế hoạch đang mở đã hoàn thành.

### Phục hồi lần dựng/xuất phim chưa hoàn tất
- Khi các clip đã có nhưng lưu dự án, kiểm tra trước dựng, mã hóa hoặc kiểm tra sau xuất gặp lỗi, chương trình chỉ báo các tệp đã thực sự lưu. Nếu dự án dựng đã lưu được, xác nhận mở trực tiếp trong trình dựng chính; hoặc chọn lại **Kiểm tra phim → Phục hồi lần dựng vừa lỗi…** trong phiên lập cảnh đang mở.
- Cửa sổ phục hồi có thể cuộn và sao chép chẩn đoán: phân biệt lỗi lưu dự án, kiểm tra trước dựng, mã hóa và kiểm tra sau xuất. Gợi ý sửa dựa trên mã lỗi kỹ thuật thực tế (SRT quá dài, lời thoại vượt cảnh, nguồn lỗi, chuyển cảnh, thiếu tiếng…). Nếu báo cáo chưa ghi được, vẫn hiển thị kết quả đã đo trong phiên nhưng không báo có tệp. Không tự sửa hoặc đổi thiết lập.
- Mở bản phục hồi vẫn kiểm tra nguồn và hỏi xử lý thay đổi chưa lưu. Không tự tạo lại clip, tự xuất phim hay ghi đè nguồn. Nếu MP4 đã xuất nhưng kiểm tra sau xuất chưa đạt, cần sửa/kiểm tra và xuất bản mới; không coi MP4 đó là đã nghiệm thu.
- Nếu chưa lưu được dự án, nhập lại bộ clip từ thư mục được thông báo. Sau khi đóng cửa sổ lập cảnh, dùng **Mở dự án** để tìm dự án đã lưu gần đây; nút phục hồi lần vừa lỗi chỉ lưu trạng thái trong phiên hiện tại.

### Điểm tiếp tục cục bộ và phục hồi bộ cảnh

Trong **AI lập cảnh → Hồ sơ phim → Lưu điểm tiếp tục…**, lưu tệp `.cresume.json` mới. Tệp gồm hồ sơ kế hoạch, phong cách, bộ nhớ, dấu duyệt/cờ làm lại và tùy chọn gợi ý thư mục clip cục bộ. Không lưu API key, clip, mô hình hoặc lịch sử máy chủ. Tệp có đường dẫn thư mục khi chọn lưu kèm, nên giữ riêng trên máy; hồ sơ `.cplan.json` vẫn là định dạng di động không chứa đường dẫn.

Mở **Mở điểm tiếp tục…**: xác nhận dùng thư mục đã lưu, mở hồ sơ không dùng thư mục, hoặc hủy để giữ dự án đang mở. Thư mục không được truy cập trước xác nhận. Nếu đã chuyển/xóa, có thể mở hồ sơ rồi chọn thư mục mới. Quét tệp và xác minh dấu duyệt ở Tiến độ từng cảnh; không coi tệp lưu là bằng chứng clip còn nguyên.

**Tiếp tục phim / Tiến độ sản xuất**: khi đã chọn bộ cảnh, Studio tìm tối đa 16 thư mục kết quả ComfyUI trực tiếp có tên `CreativeStudio-…` và nhật ký; chỉ đối chiếu cảnh thiếu/làm lại của kế hoạch đang mở. Nếu một batch duy nhất có clip khớp SHA-256 chưa nhập, đề xuất Nhập cảnh đã tải → Nhập batch (vẫn xem và xác nhận trước khi nhập). Nếu clip giống hệt đã ở bộ cảnh, đề xuất xem/duyệt thay vì nhập hoặc tạo lại. Nhiều batch, nhật ký lỗi, tệp đổi hoặc vượt giới hạn cần chọn/kiểm tra thủ công. Cảnh chưa có mốc tải trong batch cũ cần kiểm tra tác vụ trên máy chủ trước khi đề xuất tạo lại; không biết tác vụ còn chạy hay không; không tự tìm ở thư mục cha, không theo liên kết, không gọi AI. Lệnh tạo cảnh thiếu/làm lại được chọn trực tiếp vẫn có bước xác nhận riêng. Trước mỗi cảnh mới trong batch thiếu/làm lại, quét lại bộ cảnh chính; nếu danh sách cảnh thiếu/làm lại hoặc xung đột thay đổi sau xác nhận, dừng trước khi ghi ý định hoặc gửi prompt tiếp theo. Giữ các clip đã tải và nhật ký; không hủy tác vụ đang chạy ở máy chủ.
- Khi batch thiếu/làm lại hoàn tất hoặc bị gián đoạn, Studio đề nghị mở Tiến độ từng cảnh với đúng thư mục bộ cảnh chính và batch vừa chạy. **Nhập batch** xem đề xuất nhập clip đã tải; **Khôi phục batch** kiểm tra tác vụ chưa tải, kể cả khi chưa có clip nào. Giữ nguyên gợi ý nếu hủy nhập, kiểm tra thất bại hoặc tác vụ còn chờ/chạy/chưa xác định. Bấm **Bỏ gợi ý** để chọn batch khác thủ công. Không tự nhập, thay clip, duyệt, gửi prompt hay thăm dò máy chủ. Nếu nhật ký batch đề xuất mất hoặc đường dẫn thay đổi, từ chối nhập theo gợi ý thay vì tự coi đây là thư mục clip thủ công.

Mỗi batch ComfyUI mới lưu nhật ký bất biến trong thư mục con `.creative-scene-batch`: phạm vi cảnh được chọn, dấu SHA-256 của kế hoạch và từng clip đã tải/kiểm tra metadata thành công. Không lưu nội dung prompt hoặc khóa API. Batch v2 ghi thêm định danh batch, node lưu video, mốc ý định gửi và mã tác vụ máy chủ xác nhận. Batch v1 vẫn đọc được nhưng không có mã tác vụ để đối chiếu. Trong Tiến độ từng cảnh, quét thư mục batch sẽ xác minh toàn bộ SHA-256 clip và phân biệt cảnh đã tải, đang thiếu, thiếu mốc hoặc đã đổi. Nhập nhiều clip từ batch có nhật ký chỉ lấy clip khớp kế hoạch và mã SHA-256, còn thiếu/làm lại ở bộ cảnh đích; kiểm tra lại mã khi sao chép, không tự duyệt hoặc xóa cờ làm lại. Batch thiếu nhật ký vẫn dùng quy trình nhập thủ công theo số cảnh như trước. Nhật ký hỏng hoặc không khớp kế hoạch không được dùng nhập hàng loạt; vẫn có thể chủ động nhập từng clip để xem/duyệt. Không tự gửi lại tác vụ đang chạy.

Nếu ComfyUI dừng/lỗi sau khi đã tải một số cảnh, thông báo giữ số cảnh thực sự đã lưu và thư mục kết quả. Với bộ cảnh mới, có thể chọn dùng thư mục dang dở để tiếp tục; với lệnh tạo cảnh thiếu/làm lại, giữ bộ clip gốc, nhập các bản mới có chủ ý. Không tự gửi lại job, không tự ghi đè hay bỏ cờ làm lại. Dùng chức năng tạo cảnh thiếu/làm lại sau khi kiểm tra; chỉ cảnh thiếu hoặc được đánh dấu làm lại mới được đề xuất.

**Tự lưu khi lập phim:** Hồ sơ phim → Tự lưu cục bộ (5 giây) mặc định bật trong mỗi cửa sổ lập cảnh. Khi có dữ liệu phim, bản tự lưu cập nhật nếu nội dung thay đổi, trước tác vụ và khi đóng bình thường. Mỗi phiên giữ tệp riêng trong dữ liệu ứng dụng; không ghi đè hồ sơ xuất thủ công và không lưu API key. Với batch tạo toàn bộ cảnh, ghi thêm điểm tiếp tục chứa thư mục batch chính xác trước khi gửi prompt đầu tiên; nếu ghi thất bại, không gửi prompt. Tắt tự lưu trong menu nếu không muốn lưu cục bộ ở phiên này.

**Khôi phục bản tự lưu…** mở danh sách tệp theo ngày sửa đổi; chọn bản muốn dùng, xác nhận hồ sơ và thư mục như điểm tiếp tục thủ công. Không tự mở tệp media, chạy AI hoặc xác nhận xuất phim. Tệp tự lưu là dữ liệu cục bộ riêng tư; không tự xóa các bản từ phiên trước. Các thiết lập hậu kỳ chưa lưu thành dự án dựng, tiến trình máy chủ và MP4 chưa nghiệm thu không phải là trạng thái hoàn tất được phục hồi.


**Khôi phục ComfyUI** (Tiến độ từng cảnh): chọn thư mục batch chính xác và xác nhận máy chủ cục bộ. Studio đọc một lượt lịch sử tác vụ theo mã đã lưu, đối chiếu hàng đợi theo mã và namespace của batch, tải duy nhất MP4 hoàn thành đúng SaveVideo/cảnh; kiểm tra định dạng, không ghi đè clip, ghi SHA-256 rồi mới coi đã tải. Với batch con, dùng Nhập batch để duyệt cách nhập vào bộ cảnh chính. Nếu MP4 đã có nhưng thiếu mốc tải, chỉ bổ sung mốc khi đúng kết quả của tác vụ đã được xác nhận và SHA-256 khớp toàn bộ clip hiện có. Tệp khác hoặc máy chủ không xác minh được vẫn để kiểm tra thủ công. Batch v2 phải giữ tên thư mục tạo ban đầu. Chỉ đọc GET trên 127.0.0.1:8188; không gửi, hủy hay lặp prompt. Nếu mất kết nối giữa mốc ý định và mã xác nhận, không đủ bằng chứng nhận diện tác vụ: kiểm tra ComfyUI thủ công. Không có history/hàng đợi khớp cũng không chứng minh tác vụ đã dừng. Không tự duyệt cảnh hoặc xuất phim.

**Điều phối phục hồi tác vụ từ Tiếp tục phim:** ưu tiên nhập clip đã xác minh; nếu chưa có clip nhưng một batch duy nhất có mã tác vụ đã lưu cho cảnh đang thiếu/làm lại, đề xuất **Khôi phục tác vụ ComfyUI**. Mở Tiến độ từng cảnh với đúng batch đề xuất, bấm Khôi phục batch và xác nhận trước khi đọc máy chủ. Batch có nhiều ứng viên, nhật ký hỏng hoặc chưa có mã xác nhận cần kiểm tra thủ công. Cảnh v2 không có mốc gửi được phân biệt với cảnh đã gửi; đây chỉ là bằng chứng trong các batch được quét, không chứng minh mọi máy chủ/thư mục khác chưa chạy tác vụ. Khi không có bằng chứng phải phục hồi trong phạm vi quét, lệnh điều phối có thể đề xuất tạo cảnh còn thiếu, sau xác nhận sẽ kiểm tra lại nhật ký ngay trước khi gửi. Menu tạo cảnh thiếu/làm lại trực tiếp vẫn là thao tác chủ động sau khi người dùng đã kiểm tra, không tự kiểm tra máy chủ. Không tự chuyển bước, tự tạo lại, tự nhập hoặc tự duyệt.

**Thử lại có kiểm soát:** Khôi phục ComfyUI chỉ ghi mốc lỗi kết thúc khi history xác nhận đúng prompt ID, SaveVideo/namespace của cảnh, trạng thái error chưa hoàn thành, không có đầu ra SaveVideo và cả hai danh sách hàng đợi hợp lệ không chứa mã đó. Mốc lưu riêng, không ghi nội dung lỗi, prompt hoặc khóa API. Lỗi thiếu bằng chứng (kể cả timeout, mất kết nối, lỗi không có đồ thị trong history, hoặc tác vụ vẫn nằm trong hàng đợi) không được dùng để đề xuất thử lại. Tiếp tục phim phân biệt cảnh từng được xác nhận lỗi với cảnh chưa gửi/chưa rõ. Với đề xuất tạo cảnh thiếu/làm lại, sau khi duyệt workflow và số cảnh, Studio đọc lại history của tối đa 30 mốc lỗi liên quan và cả hai hàng đợi, xác minh lại nhật ký cục bộ. Ngay trước khi gửi riêng từng cảnh thử lại, kiểm tra lại các mã lỗi của cảnh đó (cảnh trước có thể chạy lâu); nếu thiếu bằng chứng, máy chủ đổi trạng thái hoặc tác vụ xuất hiện lại, không gửi prompt mới. Không tự thử lại, không hủy tác vụ, không ghi đè hoặc tự duyệt clip. Trạng thái máy chủ có thể thay đổi sau lần kiểm tra; lệnh tạo cảnh trực tiếp vẫn là thao tác chủ động riêng sau khi người dùng kiểm tra.

**Bảo vệ bộ cảnh khi dựng clip đã có:** trước khi chọn thiết lập hậu kỳ, Studio đọc SHA-256 toàn bộ từng clip, kể cả cảnh chưa duyệt hoặc cần làm lại; không cấp thêm dấu duyệt. Đối chiếu lại bộ cảnh trước khi lưu dự án, sau kiểm tra kỹ thuật trước dựng và sau kiểm tra MP4. Nếu nội dung, thứ tự hoặc tệp nguồn đổi thì dừng; nếu MP4 đã xuất, giữ phim và dự án nhưng không tạo mục đánh giá thành công. Quy trình đọc toàn bộ clip có thể tốn thời gian với video lớn; đây là các mốc xác minh riêng, không khóa tệp suốt quá trình FFmpeg và không chứng minh từng khung hình đã được xem. Phục hồi dự án dựng thủ công không mang theo dấu duyệt phiên này.

**Lưu nháp hậu kỳ:** trong hộp thoại tạo phim từ bộ clip có sẵn, nút **Lưu nháp hậu kỳ…** lưu dự án mới `.cstudio.json` với đúng thứ tự cảnh, tỷ lệ, nguồn âm thanh/nhạc, SRT hoặc Whisper/Piper, lời thoại, chuyển cảnh và âm lượng. Kiểm tra cấu hình và đối chiếu lại dấu vân tay bộ cảnh nếu đã có hồ sơ cảnh; trường hợp chỉ chọn thư mục clip thì kiểm tra danh sách tên/tệp. Lưu chạy nền, có thể yêu cầu dừng trước khi ghi; nếu đã ghi thành công vẫn báo đường dẫn. Giữ hộp thoại thiết lập nếu lưu lỗi. Không chạy FFmpeg/AI, không xuất MP4, không tạo báo cáo kiểm tra hoặc dấu duyệt. Mở lại bằng **Mở dự án** hoặc **Dự án gần đây** ở trình dựng chính; phải kiểm tra lại nguồn trước khi xuất. Tệp nháp chứa đường dẫn cục bộ và có thể chứa lời thoại, nên giữ riêng; không tự lưu vào hồ sơ phim di động, không ghi đè. Khi lưu từ đúng hồ sơ và thư mục clip đang mở, bản tự lưu hoặc điểm tiếp tục cục bộ (.cresume.json v2) có thể giữ đường dẫn nháp, SHA-256 tệp và mã băm ngữ cảnh. Chọn dùng thư mục khi khôi phục, sau đó dùng lệnh **Tiếp tục hậu kỳ đã lưu** hoặc menu **Mở nháp hậu kỳ đã lưu…**. Trong **Tiếp tục phim / Tiến độ sản xuất**, bước tiếp theo ưu tiên nháp đúng ngữ cảnh nếu bộ clip đã đủ và không có vấn đề cần xử lý trước (kế hoạch, batch, dấu duyệt, cảnh thiếu/làm lại hay xung đột); quét không đọc tệp nháp, chọn thư mục khác không sử dụng liên kết cũ, nếu liên kết thay đổi sau quét thì yêu cầu quét lại; xác nhận trước khi đọc và kiểm tra lại SHA-256 tệp trước khi áp dụng. Đổi hồ sơ/thư mục làm liên kết không còn khớp; nếu nháp đã sửa, mở dự án riêng. Không tự mở, xuất hoặc duyệt cảnh. Điểm tiếp tục v1 vẫn mở được; dấu băm nháp không thay thế kiểm tra nội dung clip nguồn.

**Nhật ký phục hồi hậu kỳ qua phiên:** nếu lần dựng tự động đã lưu `film.cstudio.json` rồi gặp lỗi/dừng có xử lý, Studio lưu riêng `movie-interrupted.crecovery.json` cạnh dự án, không ghi đè. Nhật ký chứa giai đoạn, thông báo lỗi, kết quả kiểm tra đã thực sự thu được (kể cả chưa ghi được báo cáo), đường dẫn cục bộ và SHA-256 của dự án tại lúc lưu; dữ liệu có thể riêng tư, không chia sẻ công khai. Mở **AI lập cảnh → Kiểm tra phim → Mở nhật ký phục hồi dựng phim…**, chọn tệp này. Chỉ đọc nhật ký; không tự đọc clip, mở dự án, gọi AI, dựng hoặc xác nhận MP4. Bấm **Mở dự án để sửa** mới đối chiếu SHA-256 dự án rồi mở bằng trình dựng chính; dự án đổi/mất cần mở riêng hoặc chọn lại nguồn. Báo cáo/MP4 ghi nhận trong nhật ký là thông tin lịch sử, không nghiệm thu. Nếu chưa lưu được dự án, nhật ký lỗi ghi thất bại, hoặc tắt/mất điện trước khi chương trình xử lý ngoại lệ thì không có bảo đảm có nhật ký; không thay thế các tệp tự lưu, báo cáo kỹ thuật và dự án đã ghi.

**Mốc dựng phim qua lần tắt đột ngột:** với dựng phim tự động, sau khi lưu dự án, Studio ghi `movie-run.crecovery.json` với đích MP4 chính xác và SHA-256 dự án. Các mốc riêng `movie-prepared.crecovery.json` (qua kiểm tra trước dựng và nguồn), `movie-encoded.crecovery.json` (MP4 đã ghi, dấu vân tay lấy mẫu), `movie-reviewed.crecovery.json` (kiểm tra kỹ thuật sau xuất đạt và nguồn được xác minh nếu có dấu duyệt) chỉ ghi một lần theo đúng thứ tự. Chọn **Kiểm tra phim → Mở nhật ký phục hồi dựng phim… → movie-run.crecovery.json** để xem mốc cuối cùng đã lưu. Không tự đọc media, tự tạo lại hay suy ra tác vụ đã dừng. **Kiểm tra MP4** đối chiếu mẫu tệp đích và thông báo thiếu/không khớp/chưa có mốc; **Mở dự án** xác minh dấu dự án. Nếu ghi nhật ký thất bại, vẫn giữ các tệp/dự án đã lưu và báo lưu ý; mốc thiếu/hỏng không dùng làm bằng chứng. Các mốc dùng flush/fsync khi có thể nhưng không bảo đảm SSD/hệ thống tệp giữ được mọi dữ liệu sau mất điện; có thể mất mốc cuối, không tiếp tục mã hóa dở và không coi kiểm tra kỹ thuật là duyệt phim. Giữ các tệp này riêng.

**Xuất nháp hậu kỳ đã lưu:** nhập trực tiếp tại Lệnh Creative Studio (hoặc “Tiếp tục hồ sơ phim: Xuất nháp hậu kỳ đã lưu”) để chọn bản tự lưu và xác nhận thư mục. Xác nhận lệnh, quét Tiến độ sản xuất; chỉ khi không còn cảnh thiếu/làm lại, xung đột, batch cần xử lý hoặc dấu duyệt chưa khớp mới hiện bước Xuất nháp hậu kỳ đã lưu. Không tự chuyển sang dựng thư mục khác khi nháp không khớp. Xác nhận mở đúng tệp nháp, xử lý thay đổi chưa lưu, sau đó đóng lập cảnh thành công thì mở kiểm tra xuất dự án đang mở. Nếu hủy đóng lập cảnh, dự án đã đồng ý mở vẫn giữ, không chuyển sang xuất. Kiểm tra lại liên kết, SHA-256 nháp, thứ tự clip và dấu duyệt trước/sau kiểm tra kỹ thuật và trong worker trước dựng; nếu nguồn được nối lại ở thư mục khác hoặc dữ liệu thay đổi, dừng. Hồ sơ không có danh sách cảnh chỉ kiểm tra bộ clip theo tên và kỹ thuật, không có dấu duyệt nội dung. Chọn tên MP4 mới sau khi xác nhận, lưu kế hoạch phục hồi trước dựng, kiểm tra sau xuất. Không tự tạo lại cảnh, tự duyệt hoặc gọi nhà cung cấp AI. Piper/Whisper cục bộ đã chọn vẫn được sử dụng khi dựng. Không thay thế xem/nghe thử toàn phim.

**Ghi nhớ giọng theo nhân vật:** trong **Giọng AI v4.0 theo cảnh…**, chọn tên nhân vật đọc (từ danh sách nhân vật của cảnh, hoặc bộ nhớ dự án nếu cảnh chưa có tên). Mặc định **Không gán**; không tự đoán người nói. Khi mở cầu nối theo tên đã chọn, nếu có cấu hình cục bộ đã lưu thì nạp tên giọng, chế độ, tốc độ và định dạng. Nếu chưa lưu, dùng thiết lập chung và hiển thị rõ. Chọn **Lưu giọng nhân vật** rồi xác nhận để lưu/thay riêng cấu hình của tên đó; việc tạo bản thu không tự sửa hồ sơ hay giọng mặc định chung. Khi danh sách giọng từ dịch vụ không chứa tên đã chọn, không tự chuyển sang giọng khác. Thư viện tên giọng nằm trong dữ liệu riêng trên máy, không gửi vào prompt, không lưu lời thoại; tên nhân vật trùng sau chuẩn hóa chữ hoa/thường dùng cùng hồ sơ. Thư viện không chứng minh giọng còn khả dụng, không sao chép nhận dạng giọng thật và không tự gán người nói cho cảnh mới.

**Kiểm tra thời lượng và khẩu hình tại cảnh:** trước khi gán bản thu từ cầu nối, Studio đọc metadata cục bộ bằng FFprobe cho đúng clip đánh số và bản thu; tính khoảng đặt thoại = độ dài clip trừ phần mờ chồng ở đầu/cuối cảnh. Hiển thị số giây đã đo, cảnh báo sát giới hạn hoặc thiếu metadata (ước tính container không phải thời lượng chính xác). Nếu xác định bản thu quá dài hoặc clip quá ngắn cho chuyển cảnh, không gán bản thu mới; tệp thu vẫn còn, có thể thu ngắn hoặc giảm mờ chồng rồi kiểm tra lại toàn phim. Nếu chưa tạo clip, chỉ đo bản thu và báo chưa đối chiếu được; không tự thay độ dài cảnh, không cắt lời. Nút **Kiểm tra thời lượng** xem lại bản thu đã gán mà không thay dự án. Nếu clip và bản thu có thời lượng phù hợp với bản thử CPU (clip tối đa khoảng 8 giây), **Khẩu hình AI…** mở cửa sổ FaceFusion với đúng hai nguồn đã kiểm tra và khóa hai trường này; giữ thông số cài đặt FaceFusion trong phiên. Kiểm tra lại nguồn trước khi mở và trước khi chạy engine; không tự chạy inference, không cài model, không tự thay clip hoặc dấu duyệt bằng kết quả. Xem và kiểm tra khẩu hình thật trước khi nhập bản kết quả riêng; vẫn cần kiểm tra đầy đủ trước/sau xuất MP4.

**Giọng AI v4.0 trực tiếp theo cảnh:** trong thiết lập hậu kỳ, bấm **Giọng AI v4.0 theo cảnh…**, chọn đúng số cảnh và xem lời thoại đã gán (nếu có). **Cảnh thiếu tiếp** chỉ điều hướng đến cảnh chưa có lời thoại; không tự tạo giọng. Bấm **Tạo giọng AI…** để mở cầu nối cục bộ với lời thoại cũ nếu đã có, hoặc ô trống nếu chưa có thoại. Tự kết nối/nhập nội dung/tạo và lưu WAV/MP3, nghe thử rồi bấm **Dùng bản thu cho cảnh** và xác nhận đúng cảnh, tệp và lời thoại. Nếu thay Piper, chỉ bỏ dòng Piper của cảnh đó, giữ các dòng Piper và bản thu khác. Từ chối phiên cũ, cảnh hoặc dữ liệu thay đổi trong lúc xác nhận. Nút **Bỏ thoại** chỉ bỏ gán cảnh đang chọn sau xác nhận, không xóa tệp. Các mức âm lượng không đổi; vẫn dùng quy trình lưu nháp/kiểm tra/xuất MP4 hiện có. Không tự kết nối, tự tổng hợp, duyệt cảnh, hoặc đồng bộ khẩu hình.

**Nhập lời thoại theo số cảnh trong hậu kỳ:** bấm **Lồng tiếng Piper → Nạp TXT…** và chọn tệp UTF-8 (chấp nhận BOM) gồm các dòng `1 | Ninh | Xin chào!`. Kiểm tra tên giọng đã lưu, số cảnh và câu thoại; xem lại trong ô chỉnh sửa rồi **Áp dụng Piper**. Hoặc bấm **Nhập bản thu…** và chọn thư mục chứa cặp `shot-001.wav` (hoặc MP3/M4A/AAC/FLAC/OGG) và `shot-001.txt` (một dòng lời thoại UTF-8, tối đa 160 ký tự) theo số cảnh, không phụ thuộc thứ tự tệp. Chỉ bổ sung cảnh chưa được gán; từ chối cặp trùng, thiếu hoặc số ngoài kế hoạch. Có thể kết hợp Piper với bản thu ở các cảnh khác nhau, không thay ngầm nguồn đã gán, không gọi AI khi nhập và lưu nháp. Hộp xác nhận liệt kê số cảnh nhập và số cảnh còn chưa có lời thoại; các cảnh không được gán vẫn dựng được. Lồng tiếng theo cảnh tự tạo phụ đề và giữ mức âm lượng nền gốc đã chọn; không dùng cùng âm thanh chính/SRT/Whisper. Kiểm tra luồng âm thanh khi dựng, không giả định đã đồng bộ khẩu hình. Có thể chỉnh từng cảnh chi tiết hơn khi mở nháp trong trình dựng chính.

**Giọng đọc chung trong hậu kỳ:** trong cửa sổ Tạo phim MP4 tự động (kể cả mở từ Hoàn thiện phim), bấm **Giọng AI v4.0**, tự kết nối, tạo và lưu bản thu, nghe thử rồi chọn **Dùng làm âm thanh phim**. Xác nhận sử dụng bản thu; giữ mức tiếng gốc dưới lời thoại, âm lượng lời thoại, nhạc nền, chuyển cảnh và phụ đề đã chọn. Nếu dùng SRT, cần kiểm tra lại thời điểm phụ đề. Không tự gắn bản thu vào từng cảnh, không thay lời thoại Piper: nếu đang có lời thoại Piper, cần chủ động bỏ trước khi dùng giọng chung. Bản thu đã lưu dùng được khi không còn kết nối dịch vụ; kiểm tra luồng âm thanh đầy đủ khi dựng. Không tự xuất phim hoặc gọi dịch vụ. Có thể lưu nháp hậu kỳ cùng bản thu và các mức âm lượng.

**Hoàn thiện phim đã lưu:** nhập trực tiếp tại Lệnh Creative Studio, hoặc `Tiếp tục hồ sơ phim: Hoàn thiện phim`. Chọn đúng bản tự lưu, xác nhận thư mục và lệnh ngắn. Nếu đang ở Lập cảnh, dùng **Hoàn thiện phim** hoặc **Kiểm tra phim → Hoàn thiện phim…**. Studio quét tiến độ hướng tới xuất MP4, ưu tiên kế hoạch chưa khớp, cảnh thiếu/lỗi, batch cần phục hồi và dấu duyệt chưa khớp. Chỉ mở bước đề xuất khi bấm nút; nếu hồ sơ hoặc cấu hình điều phối đã đổi từ lúc quét thì yêu cầu quét lại. Trong chế độ Hoàn thiện phim, sau khi đóng Trợ lý sản xuất, Tiến độ từng cảnh hoặc thiết lập hậu kỳ (kể cả hủy), hoặc sau kết quả lập cảnh/kiểm tra batch, bảng tiến độ tự quét lại đúng hồ sơ hiện tại. Chỉ quay lại một lần; không tự bấm bước mới, chỉ mở bước khi xác nhận lại. Nếu đổi/mở hồ sơ, cửa sổ đã đóng hoặc có thao tác khác, bỏ lượt quay lại cũ. Khi cần chỉnh ý tưởng, nguồn hay kế hoạch, nút **Hoàn thiện phim** ngay cạnh Kiểm tra phim mở lại bảng. Bấm **Tạm dừng** ở bảng tiến độ để rời chế độ. Khi đã bắt đầu xuất MP4 theo xác nhận, không tự mở lần xuất nữa. Khi đủ cảnh và đúng liên kết nháp, chuyển sang quy trình kiểm tra và xuất nháp đã lưu; nếu đã có liên kết nhưng thư mục quét không khớp, không tự chuyển sang dựng mới. Khi không có nháp liên kết, mở chuẩn bị dựng bộ clip đã chọn với thiết lập và đích xuất do người dùng quyết định. Không tự chọn hồ sơ, gọi AI, duyệt cảnh, dựng hoặc ghi đè. Điểm tiếp tục không có danh sách cảnh chỉ có kiểm tra kỹ thuật, không chứng minh duyệt nội dung.

**Tiếp tục hậu kỳ bằng lệnh:** dùng lệnh ngắn **Mở nhật ký hậu kỳ** (hoặc nút cùng tên ở Tiến độ sản xuất) để chọn nhật ký cục bộ; không đổi hồ sơ phim đang mở, không giả định nhật ký thuộc phim hiện tại. Trong mốc dựng phim, **Kiểm tra MP4** đối chiếu tệp trước: nếu chưa có thì đề nghị mở dự án và kiểm tra nguồn; nếu có, xác nhận một lần nữa để kiểm tra kỹ thuật độc lập bằng FFprobe/FFmpeg (metadata và tối đa 6 giây lấy mẫu). Phim không khớp hoặc không có mốc xuất vẫn được kiểm tra độc lập, không gán kết quả cho lần dựng cũ. Tệp/nhật ký thay đổi sau xác nhận hoặc trong lúc kiểm tra thì bỏ kết quả, không ghi mốc mới. Báo cáo gợi ý sửa lỗi hoặc xem/nghe thử; không tự xuất, duyệt phim, đọc dự án nguồn hoặc thay cấu hình.

**Nhật ký hậu kỳ gần đây:** lệnh **Mở nhật ký hậu kỳ** hoặc **Mở nhật ký hậu kỳ gần đây**, nút ở Tiến độ sản xuất và menu chính **Dựng theo lệnh → Nhật ký hậu kỳ gần đây…** mở danh sách đọc nền từ tối đa 15 dự án đã mở/lưu trong lịch sử. Chỉ kiểm tra hai tên nhật ký cố định cạnh `film.cstudio.json`; không tìm đệ quy, mở clip, đọc dự án hoặc gọi AI. Nếu có cả nhật ký lỗi và chuỗi mốc thì hiển thị riêng, kể cả khi dự án gốc đã mất; thứ tự là lịch sử mở/lưu, không suy ra thời điểm dựng. Mục lỗi, thư mục không truy cập được hoặc liên kết đổi đích bị bỏ qua và báo số lượng. Chọn dòng và bấm **Xem nhật ký** để đọc lại: nhật ký đổi/mất thì yêu cầu mở lại danh sách. Có thể **Chọn tệp khác…** khi lịch sử không có hoặc lỗi; không chỉnh sửa/xóa lịch sử. Không tự chuyển dự án đang mở, tự dựng lại hoặc xác nhận MP4. Khi chọn mở dự án từ nhật ký, vẫn giữ bước xác minh dấu dự án và xác nhận thay đổi chưa lưu. Dự án tự động đã lưu được ghi lịch sử trước mốc bắt đầu. Không bảo đảm tìm được lần dựng chưa kịp ghi lịch sử, lỗi ghi lịch sử hoặc đã ra ngoài 15 mục; giữ nhật ký riêng.


**Kiểm tra nguồn trực tiếp từ nhật ký:** chọn **Kiểm tra nguồn dự án** trong nhật ký lỗi hoặc mốc dựng. Sau xác nhận, đối chiếu bằng chứng đang hiển thị và SHA-256 bản `film.cstudio.json`, đọc thiết lập, đường dẫn và metadata media hiện có, kiểm tra FFmpeg/H.264 (mẫu tổng hợp một khung, không xuất phim), rồi kiểm tra lại đường dẫn, dấu vân tay lấy mẫu của các nguồn và nhật ký trước khi hiện kết quả. Nếu thiếu nguồn, hướng dẫn **Mở dự án** để chọn thư mục mới; không tự tìm hoặc sửa nguồn. Báo cáo kiểm tra mới độc lập với lần dựng cũ, không ghi vào nhật ký/biên nhận, không tự lưu kinh nghiệm hay áp dụng gợi ý chuyển cảnh. Nếu nhật ký đã ghi nhận MP4, báo cáo nhắc kiểm tra phim độc lập trước khi quyết định dựng lại. Chưa nghiệm thu nội dung.

Khi chọn **Mở dự án** từ nhật ký, chuyển cả điều kiện xác minh nhật ký và SHA-256 sang trình dựng chính; đối chiếu lại sau xác nhận, khi nối nguồn và trước khi thay thiết lập đang mở. Nhật ký đổi/mất hoặc dự án đổi thì dừng; khi không có SHA-256, mở dự án riêng bằng chức năng thông thường nếu cần. Giữ bước xác nhận thay đổi chưa lưu, không ghi đè nguồn/dự án gốc. Dấu vân tay theo các mốc riêng, không khóa tệp, không chứng minh nguồn hiện tại là nguồn cũ. Sau khi mở bản phục hồi, bấm **Kiểm tra** trước khi xuất bằng tên mới.


**Hướng xử lý sau kiểm tra phục hồi:** trong báo cáo kiểm tra nguồn hoặc MP4 độc lập, chọn bộ lọc **Hướng xử lý**. Gợi ý dựa trên mã lỗi của lần kiểm tra mới: lỗi cần xử lý trước, cảnh báo cần đối chiếu, rồi thông tin cần xác nhận theo ý đồ (ví dụ đoạn tĩnh hoặc im lặng). Các mục trùng hướng được nhóm cùng số lượng; xem Tất cả/Sao chép đầy đủ để đọc toàn bộ bằng chứng. Mã chưa có hướng cụ thể được đánh dấu để xem thủ công, không suy đoán nguyên nhân. Gợi ý chuyển cảnh chỉ xuất hiện nếu có bằng chứng thời lượng phù hợp và không có lỗi khác ngăn áp dụng; không tự áp dụng. Báo cáo MP4 không suy ra cấu hình cũ, không ghi kinh nghiệm chất lượng từ cửa sổ phục hồi độc lập. Nếu tệp thay đổi, phải kiểm tra lại. Giữ bản gốc và nhật ký; sửa trên bản dự án mới, kiểm tra lại, chỉ xuất MP4 tên mới khi người dùng quyết định. Không tự dựng, không tự nối nguồn, không nghiệm thu nội dung.

**Tạo bản sửa chuyển cảnh:** khi báo cáo nguồn từ nhật ký có gợi ý thời lượng hợp lệ và nguồn đã đối chiếu, nút **Tạo bản sửa…** xuất hiện. Xác nhận mức cũ → mới và tên dự án mới cạnh bản gốc. Studio đối chiếu nhật ký/SHA-256/nguồn, kiểm tra lại toàn bộ bản nháp đã chỉnh chuyển cảnh (FFprobe và H.264), chỉ ghi tệp tên mới nếu không còn lỗi. Kiểm tra ngay trước ghi và đọc lại sau ghi; nếu dữ liệu đổi sau ghi, giữ tệp mới nhưng báo không xác minh được. Không sửa tệp gốc, không tự mở vào trình dựng, không ghi lịch sử hoặc xuất MP4. Mở bản mới riêng nếu cần; quay lại bản gốc bằng Mở dự án. Cảnh báo và chất lượng nội dung vẫn cần xem/nghe thử. Chỉ hỗ trợ thay đổi chuyển cảnh được tính từ dữ liệu thực, không tự sửa lỗi khác.

**So sánh trước/sau bản sửa:** cửa sổ kết quả Tạo bản sửa mặc định mở bộ lọc **Trước / Sau**. Hiển thị chuyển cảnh cũ/mới, số lỗi/cảnh báo từng lần, chi tiết theo mã kiểm tra (kể cả mã mới ghi nhận và mã không còn được báo), thời lượng ước tính nếu đủ dữ liệu và tình trạng chạy thử H.264. So sánh dùng ảnh chụp kết quả kiểm tra gốc gắn với gợi ý hiện tại, không dùng lỗi lịch sử trong nhật ký; báo cáo toàn bộ có thể sao chép. Nếu lần sau còn lỗi, vẫn hiển thị đối chiếu nhưng không lưu bản sửa. Nếu dữ liệu thay đổi sau khi ghi, ẩn số liệu so sánh đã lỗi thời và yêu cầu kiểm tra lại. Không suy ra nguyên nhân từ số lỗi, không coi phép kiểm tra chưa chạy là đạt, không ghi vào nhật ký hay nghiệm thu phim.

**Hồ sơ bản sửa giữa các phiên:** xác nhận Tạo bản sửa bao gồm lưu hồ sơ riêng `film-repair-…crepair.json` cạnh bản mới nếu kiểm tra lại đạt và H.264 đã chạy thử; không ghi đè hay sửa nhật ký gốc. Hồ sơ chứa hai ảnh chụp kiểm tra, SHA-256 hai dự án, SHA-256 của danh sách metadata/dấu lấy mẫu nguồn (không lưu danh sách đường dẫn nguồn riêng) và checksum nội dung. Thông báo riêng nếu bản dự án đã lưu nhưng hồ sơ không ghi được. Mở **Mở nhật ký phục hồi dựng phim… → Duyệt tệp → Hồ sơ bản sửa**; chỉ đọc hồ sơ, sau xác nhận mới đối chiếu hai dự án và nguồn. Nếu thay đổi/mất tệp, ẩn số liệu so sánh cũ. Kết quả khớp chỉ xác nhận dữ liệu theo dấu đã ghi, không phải kiểm tra FFmpeg mới, chứng thực chống sửa có chủ ý, học tự động hoặc quyền dựng. Hồ sơ có thể chứa đường dẫn/tên tệp trong thông báo kiểm tra và nên giữ riêng trên máy. Di chuyển thư mục hoặc thay metadata nguồn có thể cần kiểm tra lại.

**Nhập kết quả khẩu hình vào cảnh (bản thử CPU):** nếu lời thoại vừa cảnh, mở **Khẩu hình AI…**, chạy model đã cài, bấm **Xem kết quả** và xem/nghe hết bản thử. Nút **Dùng bản dựng cho cảnh…** chỉ mở sau khi đã mở cả bản xem thử và bản đối chiếu, và kiểm tra kỹ thuật có khung hình thay đổi trong lời thoại; xác nhận chất lượng và cảnh đích. Studio chừa đúng khoảng mờ chồng 0/200/300/500 ms ở đầu và cuối theo vị trí cảnh (cảnh đầu không chừa đầu, cảnh cuối không chừa cuối); giải mã PCM trước khi tạo vùng im lặng và từ chối nếu lời thoại vượt vùng không chồng. Không cắt bản thu để vừa clip. Bản ghép thử có đúng thời điểm bắt đầu thoại, còn bản dựng giữ tiếng gốc và dùng bản thu riêng khi xuất phim. Studio đối chiếu SHA-256 bốn tệp kết quả, bản thu, clip gốc, thông số mờ chồng, video và thời lượng lại, chỉ nhập `Canh-da-chinh.mp4`. Clip cũ được lưu trong thư mục `creative-studio-backup-*`; không xóa đầu ra AI, bản thu hay clip khác. Xóa dấu duyệt cảnh đã thay, đánh dấu cần xem/duyệt lại, bỏ liên kết nháp hậu kỳ cũ, đối chiếu lại tất cả SHA-256 trước khi tiếp tục lưu/xuất với thiết lập đang mở. Nếu kiểm tra lại thất bại, chặn lưu/xuất đến khi bấm **Kiểm tra lại bộ cảnh…** và xác nhận bộ clip hiện tại, giữ lời thoại và âm lượng. Bản CPU tối đa 720 px cạnh dài và chuẩn hóa 25 fps; độ khớp khẩu hình thật vẫn cần xem/nghe lại. Nháp cũ không bị xóa nhưng không còn là bản liên kết hiện hành.

**Kiểm tra khẩu hình khi mở lại dự án:** bản clip dựng mới lưu dấu metadata cục bộ `creative_studio_lip_sync` gồm SHA-256 bản thu và các khoảng mờ chồng, không lưu đường dẫn hoặc lời thoại. Lúc kiểm tra kỹ thuật/xuất phim, đối chiếu với bản thu riêng và thứ tự cảnh hiện tại; nếu thay âm thanh, mờ chồng, hoặc chuyển cảnh sang vị trí có khoảng chồng khác, báo cảnh báo cần đồng bộ lại. Không tự khóa quyền dựng phim hoặc coi dấu metadata là xác thực chuyển động môi. Clip cũ không có dấu hoặc đã bị công cụ khác loại bỏ metadata thì không có bằng chứng để đối chiếu; không suy đoán đã đồng bộ. Dấu này được loại khỏi MP4 xuất cuối của Studio. Kiểm thử tự động dùng FaceFusion mô phỏng và FFmpeg thật; chưa chạy mô hình thực tế.

**Đối chiếu kết quả khẩu hình:** mỗi phiên tạo thêm `So-sanh-khau-hinh.mp4` (gốc chuẩn hóa bên trái, kết quả bên phải, có giọng đọc) và `Kiem-tra-khau-hinh.txt` (số khung khác/tổng số khung 25 fps trong khoảng lời thoại, thời gian chạy engine). Studio từ chối nhập trực tiếp khi khung hình thoại không đổi, khi clip gốc không đúng SHA-256 hoặc khi bất kỳ tệp nào trong bốn tệp đã bị thay đổi. Khung hình khác nhau có thể chỉ do nén hoặc thay đổi hình ảnh bất kỳ; không xác nhận chuyển động môi, độ khớp môi hay mô hình AI thật. Phải xem/nghe và xác nhận trước khi nhập. Chưa kiểm thử FaceFusion thật; bài thử tự động dùng FFmpeg thật với engine mô phỏng thay đổi hình hoặc sao chép nguyên hình.

**Kiểm tra tín hiệu bản thu:** Studio đọc PCM mono 16 kHz, chia theo lưới 25 fps (40 ms/khung), và tính RMS với ngưỡng -55 dBFS. Nếu không có khung nào đạt ngưỡng trong khoảng lời thoại, dừng trước khi gọi engine và yêu cầu kiểm tra lại bản thu. Báo cáo đối chiếu có cả số khung khác trong toàn khoảng lời thoại và số khung khác tại phần có tín hiệu. Nếu chỉ có khác biệt trong khoảng dưới ngưỡng, chặn nhập trực tiếp dù tổng số khung khác lớn hơn 0. Đây là ngưỡng kiểm tra kỹ thuật được lựa chọn cho bản thử, không phải VAD/nhận dạng lời nói hoặc đo chuyển động môi: tiếng ồn, nhạc, nén video và tín hiệu nhỏ có thể ảnh hưởng. Không tự tăng âm lượng hay thay đổi bản thu gốc. Chất lượng thật vẫn cần kiểm tra bằng video/giọng được phép sử dụng và mô hình thật.

**Dựng phiên mới từ nhật ký một chạm:** mục **Dựng theo lệnh → Nhật ký hậu kỳ gần đây → Mốc dựng phim → Dựng bản mới…** chỉ cho phép khi MP4 cũ chưa xuất hiện và người dùng xác nhận lần dựng cũ đã dừng. Nhật ký mới ghi dấu SHA-256 tổng hợp của toàn bộ nguồn tại mốc chuẩn bị; không lưu danh sách nguồn mới trong dấu. Kiểm tra mới đối chiếu nội dung, và khi nguồn thay đổi hoặc nhật ký cũ thiếu dấu thì cần xác nhận rõ nguồn hiện tại. Chọn đường dẫn MP4 mới khác đường dẫn cũ; kiểm tra lại dự án, nhật ký và nguồn trong lúc dựng. Không ghi đè, không sửa nhật ký cũ, không đổi dự án đang mở, không tiếp tục mã hóa dở hoặc tự gọi AI. Dấu nguồn không chứng minh chất lượng phim hay tính xác thực của nhật ký; bản xem thử vẫn cần được duyệt. Nhật ký gián đoạn không có ID lần dựng nên không tự gán dấu nguồn của nhật ký bên cạnh.

### Voice AI nội bộ (tích hợp thử nghiệm với ứng dụng Voice AI riêng)

Giữ **Giọng AI v4.0**, Piper và nhập bản thu thủ công nguyên như trước.
Để tạo giọng qua ứng dụng riêng của Creative Studio, cập nhật Voice AI bằng
gói *Phòng thu và kết nối Video* (cần có `voice_cli.py bridge-info`). Trong
Video Studio chọn **Voice AI nội bộ → Chọn thư mục…** (thư mục đã cài có
`2-MO-VOICE-AI.cmd` và `.venv`), chọn Turbo/Nano rồi **Lấy giọng**. Không
cần mở cửa sổ Voice AI hay chạy AL Voice Clone Pro, không dùng cổng 18024.
Chỉ cần Internet khi chuẩn bị mô hình chưa đủ trong ứng dụng Voice AI riêng.

Chọn giọng theo số/tên, tốc độ 0,75–1,25, WAV/MP3, biểu cảm và tùy chọn
xuất SRT. Giọng cá nhân cần xác nhận quyền sử dụng mỗi lần tạo; không lưu
xác nhận đó. Bấm **Tạo và lưu**, nghe thử, sau đó **Dùng cho phim** và xác
nhận để chọn bản âm thanh cùng SRT (nếu xuất). Không thay âm lượng nền/giọng,
không tự dựng phim, không thay nguồn thoại theo cảnh hoặc Whisper khi xung
đột. Bản thu/SRT luôn ở tên tệp mới; không ghi đè.

Trong **Lồng tiếng theo cảnh** chọn **Voice AI nội bộ**, tạo bản thu cho cảnh
đang chọn, bấm **Gán cho cảnh** rồi lưu cảnh. Trong Planner, mở hậu kỳ →
**Giọng AI theo cảnh…**, chọn cảnh, nhân vật và **Tạo bằng Voice AI nội bộ…**.
Nút **Lưu giọng vai** ghi nhớ mã giọng riêng của nhân vật trong cấu hình
Voice AI cục bộ, không đụng thư viện giọng AL/Piper. Cầu nối Planner kiểm
tra bản thu vừa thời lượng cảnh (trừ vùng chuyển tiếp) trước khi gán; trình
dựng kiểm tra lại lúc xuất. Lời thoại một vai vẫn dùng một mốc theo bản
thu. **Hội thoại nhiều vai cho toàn phim:** trong cửa sổ chính hoặc Planner,
chọn **Hội thoại nhiều vai**, kết nối thư mục Voice AI đã cài, chọn mô hình
và **Lấy giọng**. Dán kịch bản theo dạng `Đinh: ...`, `Ninh: ...` mỗi dòng,
chọn **Sửa lượt / gán giọng**; mọi lượt cùng vai dùng cùng mã giọng. Có thể
đổi tốc độ, khoảng nghỉ và hiệu ứng giọng từng lượt, thêm/xóa/sắp xếp lượt.
Trong **Sửa lượt / gán giọng**, chọn **Kiểu biến đổi giọng** ngay dưới lời
thoại; năm thanh trượt hiển thị giá trị và đơn vị, dùng phím mũi tên để chỉnh
từng bước. **Đặt lại thông số** đưa hiệu ứng về tự nhiên và thông số về mặc
định; chỉ áp dụng khi bấm lưu. Cửa sổ có thanh cuộn dọc và nút lưu/hủy cố
định, dùng được cả khi thu nhỏ. Giá trị số đã lưu được giữ nguyên nếu không
chỉnh thanh tương ứng. Có thể mở/lưu dự án JSON tương thích Creative Studio Voice AI (không lưu quyền dùng
giọng). **Nạp giọng vai đã lưu** chỉ điền giọng còn thiếu từ cùng cài đặt
và mô hình. Tạo WAV/MP3 kèm SRT bắt buộc, nghe bản thu, xem thời điểm bắt
đầu/kết thúc từng lượt rồi xác nhận **Dùng cho phim**. Timeline tính từ đầu
bản thu; kiểm tra số lượt, vai, lời thoại, thời gian nghỉ và SRT theo từng
lượt trước khi lưu. Không tự chia hội thoại cho từng cảnh hay tự khớp khẩu
hình; kiểm tra thời lượng phim trước khi dựng. Vẫn giữ nhập âm thanh/SRT
thủ công, Piper và AL độc lập.

**Hội thoại nhiều vai theo cảnh:** chọn clip, **Lồng tiếng theo cảnh →
Hội thoại nhiều vai cho cảnh…** (hoặc Planner → **Giọng AI theo cảnh…**
→ nút tương ứng). Tạo và nghe bản thu, bấm **Dùng cho cảnh**, xác nhận,
**Lưu cảnh này → Áp dụng** ở cửa sổ chính. Planner gán sau xác nhận.
Không thay các cảnh khác. Mỗi cảnh giữ tối đa 40 mốc đo từ bản thu,
lưu cả nội dung và SHA-256 âm thanh trong dự án .cstudio.json phiên bản
3 (v1/v2 vẫn mở được; bản cũ không đọc dự án v3). Khi dựng, cộng mốc
từng lượt vào thời điểm bắt đầu thoại của cảnh, chừa vùng mờ chồng
đầu/cuối và giảm nhạc nền theo từng lượt. Từ chối bản thu quá dài hoặc
âm thanh đã đổi, không tự cắt/tăng tốc. Nếu Planner chưa có clip, kiểm
tra thời lượng chính xác ở lúc dựng. SRT gốc vẫn giữ nguyên; các mốc
đã nhập được nhúng vào dự án, không cần giữ SRT cạnh bản thu để dựng lại.
Chưa có gán khẩu hình riêng từng người trong cùng clip; không gửi cả
bản thoại nhiều vai vào công cụ khẩu hình một mặt. Nối timeline không
phải nhận dạng khẩu hình hoặc tạo video nhân vật.

**Căn vừa cảnh:** cửa sổ hội thoại theo cảnh hiển thị thời lượng video
đo bằng FFprobe sau khi trừ phần mờ chồng, thời lượng bản thu và số giây
còn thiếu/vượt. Sau khi tạo bản đầu tiên, nếu dài hơn cảnh, bấm **Căn vừa
cảnh…**, xác nhận và chọn tên WAV/MP3 mới. Dựa trên mốc thoại đã đo, ưu
tiên bỏ nghỉ cuối và giảm khoảng nghỉ giữa lượt (giữ tối thiểu 0,1 giây
nếu khoảng nghỉ ban đầu không ngắn hơn), rồi tăng tốc trong phạm vi
tối đa 1,25×. Không thay chữ, người nói, mã giọng và hiệu ứng. Đây là
ước tính để tạo lại hội thoại, không phải cắt âm thanh. Thử tối đa hai
lần; kiểm tra lại thời lượng bản thu/SRT và FFprobe, chỉ lưu cặp tệp mới
nếu đã vừa cảnh. Nếu không thành công, giữ nguyên thông số, bản thu và
phụ đề cũ; có thể rút ngắn kịch bản hoặc dùng clip dài hơn. Nghe lại bản
mới, sau đó **Dùng cho cảnh** để xác nhận gán. Không tự gán, không thay
clip/chuyển cảnh/nhạc nền. Nếu thiếu clip hoặc thời lượng luồng video
không xác định, không tự đoán thời lượng; chức năng căn bị khóa.

Nếu bản thu chỉ vượt tối đa 0,10 giây và hiệu chỉnh tốc độ toàn bản thu
không quá 2%, **Căn vừa cảnh…** đề xuất **Căn tinh** sau khi xác nhận,
không cần chạy lại mô hình Voice AI. Ví dụ: 8,003 giây / cảnh 8 giây
hiển thị vượt 3 ms, không làm tròn thành 0,00 giây. Căn tinh bằng
FFmpeg, giữ thứ tự toàn bộ âm thanh (không cắt), cao độ có thể thay đổi
rất nhẹ; dịch mọi mốc SRT theo thời lượng PCM mới và chừa biên nhỏ cho
khung hình/mã hóa. Kiểm tra lại FFprobe, chỉ mở **Dùng cho cảnh** khi
bản thu đã vừa cảnh thực sự. Lưu tệp mới, giữ tệp cũ và thông số tốc độ
tạo giọng ban đầu. Căn tinh cũng có thể xử lý phần vượt nhỏ còn lại sau
khi tạo lại hội thoại, theo xác nhận từ đầu.

**Timeline hội thoại:** sau khi đã tạo bản thu (toàn phim hoặc theo cảnh),
bấm **Timeline hội thoại…** ở hàng định dạng. Mỗi nhân vật có một làn
màu, các khối là từng lượt thoại theo mốc PCM đo thực tế (mốc từ đầu bản
thu). Bấm khối hoặc chọn lượt trong danh sách; thu phóng 1×–8×, cuộn
ngang/dọc để xem các mốc. Thanh **Nghỉ trước lượt** đổi khoảng nghỉ sau
lượt liền trước; lượt đầu luôn bắt đầu tại 0. **Tốc độ lượt** thay đổi
độ dài lời, các lượt sau dịch tương ứng. Khi chỉnh, timeline hiện **Ước
tính nếu tạo lại**; không sửa mốc phụ đề cũ. Bấm **Tạo bản thu theo chỉnh
sửa…**, chọn tên WAV/MP3 mới; chỉ cập nhật dự án và mốc đo SRT mới khi
Voice AI tạo thành công, giữ tệp cũ. **Bỏ chỉnh sửa** hoặc đóng không
thay đổi dự án. Nghe lại và căn vừa cảnh nếu cần.
**Xem thử cảnh…** chỉ hoạt động khi có clip, bản thu đã đo vừa phần cảnh
và chưa có chỉnh sửa chờ tạo. Chọn tên MP4 mới; dựng bản xem thử nửa kích
thước với lời thoại, phụ đề và âm lượng nền gốc/lời thoại theo thiết lập
đã chọn. Chừa đúng khoảng thời gian mờ chồng đầu/cuối, dịch cả âm thanh
và SRT theo mốc đầu; không cắt lời thoại nếu vượt cảnh. Không có hình
cảnh liền kề, nhạc nền riêng của phim hay khẩu hình mới. Không thay clip
nguồn, bản thu, dự án hoặc xuất phim chính thức. Sau khi lưu, mở MP4 trong
trình phát video mặc định.

Sử dụng tiến trình Python cục bộ, kiểm tra giao thức phiên bản 1, SHA-256
bản thu/SRT, thời lượng, quyền sử dụng mẫu và chống ghi đè. Thư mục Voice AI
do người dùng chọn và được ghi nhớ sau kết nối thành công; không tự tìm hoặc
chạy thư mục lạ. Nếu chọn thư mục khác khi đã có giọng nhân vật được lưu,
kết nối phiên hiện tại và giữ cấu hình nhân vật cũ. Giọng mất khỏi danh mục
không tự đổi sang giọng khác. Không trộn dữ liệu bản quyền hoặc mẫu giọng
của AL Voice Clone Pro. Kiểm thử cục bộ dùng worker giọng mô phỏng và
FFmpeg thật; chưa chạy giao diện Windows hoặc mô hình Voice AI thật trong
lần tích hợp này. Bản cập nhật vẫn là source preview, không phát hành EXE.

### Đồng hồ lời thoại và phụ đề gọn

- Trong **Hội thoại nhiều vai cho cảnh**, **Dán kịch bản…** và **Sửa lượt /
  gán giọng**, xem thời lượng ước tính ngay khi gõ hoặc đổi tốc độ/khoảng nghỉ.
  Đồng hồ lượt tính cả nghỉ sau lượt; đồng hồ cả cảnh so sánh với phần cảnh
  đo bằng FFprobe sau khi chừa chuyển cảnh. Nếu chưa có clip, chỉ hiện dự
  đoán, không đoán thời lượng đích. **Voice AI nội bộ** một vai cũng có đồng hồ
  và nhận thời lượng cảnh khi chọn clip.
- Ước tính theo số tiếng tiếng Việt (4,2 tiếng/giây ở tốc độ 1×), dấu câu,
  tốc độ, khoảng nghỉ và thời lượng giả định của hiệu ứng; không gọi mô hình.
  Giọng, ngắt nhịp và mẫu hiệu ứng thật có thể khác. Chỉ thời lượng WAV/MP3
  đo sau khi tạo mới quyết định **Dùng cho cảnh**, không khóa theo dự đoán.
- Khi xem thử và xuất MP4, phụ đề mặc định chữ trắng viền đen nhỏ hơn, nằm
  gần đáy nhưng chừa lề dưới; văn bản thường được chia tối đa hai dòng một
  cụm (có điều chỉnh theo tỷ lệ video). Giữ tên nhân vật; ẩn mã biểu cảm
  được nhận biết ở câu có lời thoại, giữ cue chỉ có hiệu ứng. SRT nguồn và
  mọi mốc đầu/cuối của từng lượt giữ nguyên. Với câu quá dài, các cụm hiển
  thị được phân bổ thời gian theo độ dài chữ trong phạm vi cue, chưa phải
  căn từng từ qua nhận dạng âm thanh. Định dạng đặc biệt có thể xuống dòng
  khác. Chưa có lựa chọn riêng phông chữ, màu chữ và vị trí cho từng dự án.

## Thay giọng thoại nhanh (thử nghiệm)
- Mở **Thay giọng thoại nhanh…** ở đầu bảng công cụ. Chọn clip MP4/MOV/M4V có lời thoại (0,1–120 giây, tối đa 750 MB). Có thể trích WAV và nghe audio gốc. Đây là chế độ chỉnh trực tiếp clip, không thay thế các chức năng chuyên sâu.
- Nạp SRT có mốc thời gian (mỗi đoạn từ 100 ms, không chồng lấn, tối đa 60 đoạn). Hoặc dùng **Nhận dạng Whisper** với faster-whisper và thư mục model CTranslate2 đã cài cục bộ; không kèm model. Whisper cho mốc văn bản, chưa nhận diện người nói. Kiểm tra nội dung/mốc và gán tên nhân vật thủ công. Nếu không có SRT, ban đầu bảng chứa một đoạn phủ cả clip; sửa mốc hoặc xóa rồi thêm các đoạn cần sửa.
- Nếu có cả lời và tiếng môi trường, chọn hai stem cùng thời lượng/mốc clip (lời thoại, nền đã loại lời thoại). Có nút nghe từng stem. Chỉ xác nhận "audio gốc chỉ có lời thoại" nếu thật sự không có nền cần giữ. Không sửa trực tiếp audio hỗn hợp bằng mặc định. Đoạn không sửa giữ audio gốc trước mã hóa; đoạn sửa trộn lại stem nền với lời mới. Tách không sạch có thể còn tiếng gốc hoặc mất hiệu ứng môi trường; nghe kiểm tra trước khi xuất.
- Tùy chọn thử nghiệm **Tách nền Demucs**: cần môi trường Python riêng đã cài Demucs và thư mục trọng số đáng tin cậy, có model htdemucs (.th và cấu hình model cần thiết); chạy CPU, cung cấp `--repo` cục bộ. Không tự tải/cài; xem https://github.com/facebookresearch/demucs. Đây là tách vocals/nền, không phải tách từng nhân vật và không đảm bảo loại riêng mọi loại thoại/nền trong phim.
- Chọn một đoạn, **Sửa đoạn / giọng**: giữ nguyên; hiệu ứng FFmpeg (cao độ, trầm/cao/trẻ em giả lập, robot, điện thoại/bộ đàm, âm lượng); thay lời bằng bản thu WAV/MP3 hoặc tạo lời mới qua Voice AI nội bộ; hoặc thử chuyển đổi giọng trực tiếp bằng Seed-VC với mẫu có quyền sử dụng. Sửa văn bản khi giữ âm thanh chỉ sửa SRT. Tạo câu mới bằng Voice AI cho phép thêm các biểu cảm đã có của Voice AI, không tự suy diễn cảm xúc từ video.
- Seed-VC là tích hợp bên ngoài chưa nghiệm thu: cài độc lập Seed-VC v1 từ https://github.com/Plachtaa/seed-vc theo hướng dẫn của dự án, mô hình/cache phải sẵn sàng trước khi chạy. Chọn inference.py đáng tin cậy và Python của môi trường riêng; adapter gọi CLI offline, fp16=False, không kèm mã nguồn/trọng số Seed-VC. Chưa kiểm tra tốc độ CPU/độ tự nhiên tiếng Việt trên máy thực tế.
- Xuất MP4 bằng luồng video stream-copy và AAC mới, không mã hóa lại hình, không ghi đè video gốc. Giữ thời lượng và mốc đoạn; bản thu quá dài được phép tăng tốc nhẹ (tối đa khoảng 15%), nếu không vừa thì báo lỗi chứ không cắt lời. SRT xuất riêng nếu đã có nội dung. Không tự chỉnh khẩu hình hoặc tự đưa kết quả vào dự án hiện tại; chọn clip đã xuất khi dựng phim.
- Các thao tác cơ bản dùng Python chuẩn + FFmpeg đã cài, không phụ thuộc AL Voice Clone Pro. Kiểm thử riêng: `python -m unittest -v test_vietnamese_voice_bridge.QuickVoiceTests`. Các kiểm thử tách/chuyển giọng bằng mô hình dùng adapter giả lập, không phải chạy model thật.
- **Tự giảm nền khi nói**: sau khi chọn/tách đủ hai stem, tùy chọn bật sẵn. Thanh **Nền bình thường** đặt âm lượng nền 0–150%, mặc định 100%; thanh **Giảm khi nói** đặt mức giảm 0–18 dB, mặc định 8 dB (xấp xỉ 40% biên độ nền khi nói). Nền giảm theo năng lượng lời thoại, tăng dần về mức bình thường khi ngừng nói. Không thay âm lượng lời thoại, không thay thời lượng hình. Tắt tùy chọn nếu muốn nền cố định; cần nghe kiểm tra nếu stem còn lẫn lời hoặc nền có tiếng động bất thường. Không áp dụng tự động cho audio hỗn hợp chưa tách.

### Phân tích nhanh clip có lời thoại (thử nghiệm nhẹ, 1–30 giây)
- Trong **Thay giọng thoại nhanh**, chọn clip rồi bấm **Phân tích nhanh…**. Phương pháp đo năng lượng trung tâm/side stereo và khoảng nghỉ, ước tính các đoạn có âm nổi bật, tách phần trung tâm theo phổ nền học từ khoảng nghỉ. Dùng NumPy/SciPy đã có; nếu Video Studio chưa có, chọn thư mục gốc Voice AI đã cài để chạy bằng Python trong `.venv`. Không cài/tải gì thêm, không gọi mạng. Clip gần mono, dính tiếng liên tục, nhạc/tiếng động phức tạp hoặc không đủ khoảng nền có thể bị từ chối; dùng Demucs hoặc stem riêng thay thế.
- Hai stem PCM bổ sung nhau chính xác trước khi mã hóa; không tạo tiếng mưa/tiếng môi trường giả. Điều đó chỉ xác nhận tính nhất quán dữ liệu, không đảm bảo tách sạch về ngữ nghĩa. Bảng ứng viên chưa có văn bản; các nhóm âm vực A/B chỉ là gợi ý từ cao độ có tính tuần hoàn, không nhận diện người nói/giới tính. Một người đổi cao độ có thể bị gán thành hai nhóm; giọng giống nhau hoặc không rõ sẽ để trống. Không tự gán tên người thật hay giọng mẫu.
- **Nghe đoạn đang chọn**, **Nghe stem thoại**, **Nghe tiếng nền** để kiểm tra. Sửa mốc/tên/hiệu ứng, chọn **Áp tên + kiểu giọng cho mọi đoạn cùng nhóm** nếu đã xác nhận là cùng vai. Giữ nguyên nội dung và mốc của các đoạn còn lại, không sao chép bản thu khác nội dung; nếu đoạn khác có bản thu riêng, chỉ đổi tên. Có thể nạp SRT hoặc chạy Whisper để nhận dạng nội dung (model tùy chọn cài riêng). Khi nhận dạng Whisper sau phân tích, chỉ giữ gợi ý nhóm cho cue có ít nhất 80% thời lượng trùng duy nhất một nhóm; không tự gán cue xuyên nhiều nhóm.
- Tự giảm/tăng nền, xuất MP4 nguyên hình, các tính năng chuyên sâu và bộ chuyển giọng Seed-VC tùy chọn vẫn như trước. Khi dùng stem tách nhẹ để sửa giọng hoặc chỉnh nền, có bước xác nhận đã nghe/kiểm tra. Không đảm bảo giữ mọi tiếng môi trường hay khẩu hình chính xác; cần nghe bản xem thử.

### Nhận dạng lời theo mốc đã phân tích (Whisper cục bộ)
- Bấm **Nhận dạng lời…** sau phân tích nhanh. Chọn **Có** để chỉ điền các ô lời thoại đang trống, giữ nguyên mốc, tên/nhóm, tốc độ xử lý, hiệu ứng và bản thu hiện có; **Không** tạo lại bảng bằng mốc Whisper sau xác nhận. Nếu chưa chia đoạn, nhận dạng cả clip. Văn bản Whisper không được tự phân tích dấu hai chấm thành tên người nói.
- Có thể chọn stem lời thoại đã tách hoặc âm thanh gốc; cả hai được căn theo timeline video và đưa về WAV mono 16 kHz. Tách nhẹ không bảo đảm giảm lỗi nhận dạng; nếu stem mất tiếng, dùng audio gốc. Nhận dạng theo từng đoạn bằng một phiên Whisper CPU int8; đoạn không nhận được giữ trống. Người dùng kiểm tra/sửa văn bản, mốc và nhóm trước khi dùng.
- Phải có model Whisper CTranslate2 đa ngôn ngữ trên máy, và Python có faster-whisper. Nếu chưa có trong Python Video Studio, chọn python.exe của môi trường đã cài. Không tự cài đặt, không tự tải trọng số, không gọi dịch vụ mạng; không kèm model trong ZIP. Chưa nghiệm thu Whisper thật trên máy đích: kiểm thử adapter bằng model giả lập và FFmpeg thật.

### Tạo giọng theo nhóm · Voice AI nội bộ

- Trong **Thay giọng thoại nhanh**, phân tích/tách nền, nghe và xác nhận từng nhóm, gán tên nhân vật, nhận dạng hoặc nhập lời. Bấm **Tạo giọng theo nhóm…**, chọn thư mục gốc Voice AI đã cài, chọn Turbo/Nano. Giọng đã lưu được đề xuất chỉ khi khớp tên nhân vật, mô hình, ID khả dụng và chính thư mục cài đặt đã lưu; không suy đoán nam/nữ từ nhóm A/B, không tự lưu quyền sử dụng mẫu.
- Chọn giọng và tốc độ từng nhóm; mặc định giữ nguyên nếu không có giọng đã lưu. Có thể bỏ qua nhóm. Chỉ xử lý các đoạn có tên, trạng thái giữ/hiệu ứng; bảo toàn bản thu riêng và Seed-VC, mốc, nội dung, cao độ và âm lượng. Các đoạn thiếu lời của nhóm đã chọn phải được điền trước. Mỗi tác vụ tối đa 40 lượt, 12 nhóm, 240 ký tự/lượt, tổng 3000 ký tự (giới hạn bridge hội thoại). Muốn tạo lại đoạn có bản thu, chuyển cách xử lý về Giữ nguyên/Hiệu ứng trước.
- **Khung / ước tính** và đồng hồ trong cửa sổ sửa đoạn sử dụng ước lượng tại tốc độ 1×. Bảng gán giọng ước lượng theo tốc độ đã chọn. Tự căn dùng tốc độ không quá 1,25×, một tác vụ hội thoại dùng chung mô hình, kiểm tra timeline/SRT đo thực tế, cắt bản thu theo mốc của từng lượt (làm tròn mili giây), áp hiệu ứng và kiểm tra vừa khung. Có thể đọc lại các lượt quá dài một lần với tốc độ tăng, rồi dùng cơ chế căn nhẹ sẵn có (tối đa khoảng 15% tăng tốc); không cắt bỏ lời để vừa khung. Nếu không thành công, giữ nguyên bảng và báo số đoạn cần rút ngắn. Tắt tự căn để giữ tốc độ TTS đã chọn (xuất vẫn có căn nhẹ sẵn có).
- **Nghe đoạn đang chọn** cho phép nghe bản thu mới đã áp hiệu ứng/căn khung hoặc audio gốc. Bản thu nhóm là tệp tạm trong phiên; xuất video trước khi đóng. Giữ điều khiển nền/ducking và xuất hình stream-copy. Nếu bấm Dừng trong khi CLI Voice AI đang chạy, đợi tác vụ cục bộ đang chạy kết thúc; kết quả không được áp dụng sau yêu cầu dừng.
- Đây là TTS từ văn bản, không phải chuyển đổi timbre trực tiếp; không đảm bảo nhịp điệu, cảm xúc hay khẩu hình gốc. Muốn giữ giọng điệu gốc, dùng hiệu ứng trực tiếp hoặc Seed-VC nếu đã cấu hình; cần nghe kiểm tra kết quả. Kiểm thử tự động dùng Voice AI CLI giả lập PCM, timeline/SRT thật và FFmpeg thật; chưa chạy VieNeu thực tế hoặc nghiệm thu giao diện Windows trong môi trường này, không đóng gói trọng số.

### Timeline kéo lời theo khẩu hình

- Sau khi tạo hoặc nạp bản thu, bấm **Timeline kéo lời…** bên cạnh nút xuất. Hàng xám là mốc lời gốc, hàng dưới là mốc xuất; khối xanh là bản thu có thể kéo sang trái/phải. Kéo ngang giữ nguyên độ dài, giới hạn trong clip và khoảng trống giữa các đoạn (không đổi thứ tự hoặc cho chồng lời). Thu phóng/thanh cuộn ngang để căn chính xác hơn. Có nút ±10 ms, nhập mốc bắt đầu theo giây, **Về mốc gốc** (nếu khoảng trống cho phép), **Khôi phục lúc mở**, **Áp dụng mốc mới** hoặc **Hủy**.
- Bấm thước thời gian hoặc thả khối để xem khung hình gần vạch vàng. Đây là xem khung tĩnh, không nhận diện khẩu hình và không phải phát video đồng bộ thời gian thực. Xem thử MP4 đã xuất để xác nhận đồng bộ.
- Giữ mốc gốc riêng kể cả sau nhiều lần kéo. Khi xuất, xóa stem lời gốc tại mốc cũ, đặt bản thu ở mốc mới và bảo toàn tiếng môi trường; SRT theo mốc mới. Âm thanh ngoài hai vùng được giữ như quy trình hiện có; tùy chọn ducking vẫn dùng năng lượng thoại sau khi di chuyển. Chỉ kéo bản thu mới (TTS/nhập audio), không tự dịch giọng gốc, hiệu ứng trực tiếp hoặc Seed-VC chưa thành bản thu. Với stem tách chưa sạch có thể còn tiếng cũ; cần nghe lại. Timeline không chỉnh hình hay khẩu hình thực tế.
