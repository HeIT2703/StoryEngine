# StoryEngine Video · Plugin D · 0.7.1 (legacy)

Theo quyết định ngày 16/11/2026, engine dựng video cũ chuyển sang **Plugin D**.
Giữ technical ID/thư mục storyengine-video để không làm gãy import, receipt và
project cũ. Bản 0.7.1 đổi tên hiển thị/phân vai, không thay thuật toán render.

**Plugin C mới là StoryEngine Audio**: dùng MCP TTS D:/Develop/MCP/tts, giọng kể,
thoại nhân vật, nhạc nền và SFX. C hiện đang được nghiên cứu/đặc tả tại
[thiết kế Audio](../designs/storyengine-audio/SPEC.vi.md), chưa có runtime production.
D legacy còn các nhánh TTS/Gemini cũ để tương thích; chúng chưa được tháo/tách và
D chưa nhận audio_master_manifest mới của C. Không gọi D để thay cho C mới.

Phần dưới mô tả engine video lịch sử. Mọi chữ C dùng để chỉ engine video trong
tài liệu lịch sử nay được hiểu là D; không phải chức năng C âm thanh mới.

0.7.0 kiểm tra độ phủ nguồn và trạng thái B trước khi nhập production, kể cả phần đuôi truyện thiếu trong manifest legacy. `--allow-partial-visuals` là chế độ preview tường minh và chỉ báo `PREVIEW_COMPLETE`, không chứng nhận video production đã đủ ảnh. Không thay cấu hình TTS.

0.6.1 nhận mốc câu và trọng số khung từ Visual3.8.1: các khoảnh khắc ở câu khác nhau
bắt đầu theo mốc nguồn, các góc cùng câu chia trong window đó. Giữ nhịp cũ cho input
legacy, chuyển cue của B thành gợi ý cho bước đạo diễn. Không thay preset TTS hoặc giọng.

Nhận audio_script_3part_v1 từ A4.0: giữ nguyên lời mở đầu của A, chỉ đạo hình/giọng Leda
cho đoạn đó, không đưa intro vào lượt đọc VieNeu lần nữa. Body và outro giữ offset của
toàn kịch bản, outro là phần cuối. Nguồn cũ vẫn dùng workflow intro do C viết như trước.

Ghép truyện A và ảnh anime B thành video truyện nghe1080p24, có mốc chương,
chuyển động camera nhẹ, hiệu ứng theo cảnh và phối âm nền.

**Đã nối Gemini MCP tại D:/Develop/MCP/gemini cho cold open.** Giọng mặc định mới là **Leda**, đã được người nghe chọn:
giọng nữ sáng, trong, rõ chữ; intro hào hùng dùng nhịp câu gọn và tăng lực ở cao trào.
Tiếng Việt, Gemini3.8Flash TTS rồi Flash-Lite dự phòng. Lời đọc và hướng dẫn diễn cảm
được gửi riêng; nhận WAV qua cache chỉ đọc, key nằm ở MCP. Phần truyện chính vẫn VieNeu.

A hoàn tất → C prepare-intro (lời dẫn30–45s dự kiến và brief ảnh) → có thể nghe thử bằng
narrate-intro → B tạo ảnh → C init/run. Dùng lại audio đã chuẩn bị, giữ job/cache khi
mất kết nối. Model thực tế, thời gian và số ký tự/lượt MCP được ghi trong receipt.

Xem [GEMINI.md](docs/GEMINI.md) để nối dịch vụ và [PRODUCTION.md](docs/PRODUCTION.md)
để dựng video. Chạy `$storyengine-video:produce` trong Codex Docker qua Video launcher.
Thiếu intro thì giữ main.mp4 và báo phần còn chờ; không làm mất sản phẩm chính.
Nhạc/SFX tự tạo hiện là chất liệu thử kỹ thuật; có cơ chế đăng ký thư viện được phép dùng.
Mục tiêu3h video/6h pipeline cần đo thực tế; bản này không tự đăng video.


Bản0.4 nhận phản hồi qua --feedback-file/--previous-intro và viết intro từ góc nhìn
người nghe mới: con người, chi tiết cụ thể, một mối lo rõ trước thuật ngữ. Giữ mẫu cũ
để đối chiếu. --preview cân âm lượng mẫu thử; giọng của project/audio cũ vẫn được ghim.


Bản0.5 mặc định intro epic_urgent_v1: vào mạnh trong5giây, có cái giá và đồng hồ thật,
dồn áp lực rồi cắt ở đỉnh điểm. Khoảng90–130đơn vị tiếng Việt/30–45s chỉ là mục tiêu mềm.
Profile intimate_story_v1 chỉ dùng khi muốn cách kể dịu hơn. Main narration giữ nguyên.
