# Chuẩn bị hợp nhất A, B, C, D

A/B và video legacy có mã nguồn, kiểm tra và bản phát hành riêng. Video cũ nay là
D; C âm thanh mới đang được thiết kế ở designs/storyengine-audio/SPEC.vi.md.
Chưa có C runtime và chưa có importer C mới ở D. Khi hợp nhất, giữ bốn trách nhiệm
riêng cùng nguồn/revision chung, không giả định đã triển khai chỉ vì đã đổi tên.

## Điểm nối cần giữ

Quy trình thẩm định/điều phối hiện hành ở
[PRODUCTION_AND_IMPROVEMENT.vi.md](PRODUCTION_AND_IMPROVEMENT.vi.md). Gate ngoài A
phải được giữ khi hợp nhất: hoàn tất A chưa đồng nghĩa được tự chạy B. A độc lập
có thể song song giữa các kênh; các project B dùng hàng đợi tuần tự trên GPU local.

1. **A và biên tập xuất bản nguồn đã chốt**: giữ bản A nguyên gốc, đưa Gemini hoặc
   Claude thẩm định, hoàn tất chỉnh sửa sản phẩm thành revision mới trước B. Bộ
   `full_novel_audio.txt`, `audio_manifest.json`, canon/handoff và hash/offset cùng
   trỏ đúng bản biên tập được chọn. Giữ bản gốc, changelog và nhận xét còn tồn tại.
2. **Intro/body/outro có ở A**: giữ TXT sạch và nguồn đã chốt sau biên tập.
   C một giọng không cần tách người nói. Speech map là hướng mở rộng chưa triển
   khai ở A4.9.1, không phải điều kiện chạy C; nếu dùng thì phải cùng revision/
   hash/offset. `prepare-intro` của D chỉ là luồng legacy.
3. **B tạo ảnh**: đọc đúng nguồn audio, visual_handoff.json của A và brief intro nếu có; tạo hồ sơ hình ảnh, ảnh nhân vật nền trắng trước rồi tạo
   từng ảnh cảnh. Xuất `video_manifest.json`, PNG và liên kết về nguồn.
4. **C tạo âm thanh sau B**: dùng một giọng mặc định của MCP đọc toàn bộ A, không
   đổi preset/thiết bị/cấu hình và không xử lý giọng thêm. Giữ MP3 gốc, đo timing
   thật; nhạc/SFX dùng stems riêng. A → B → C tuần tự, không chạy B/C song song.
5. **D nhập và dựng**: kiểm hash/revision của ảnh B và master/timing C, retime qua
   source spans; dùng nguyên master, không gọi TTS/phối âm lại. Importer này chưa có
   trong D legacy0.7.1, cần triển khai/kiểm chung ở giai đoạn sau.

Hash nguồn phải thống nhất giữa A, B, C và D. Khi gộp không thay bằng tên file gần giống,
không đoán lại vị trí đoạn và không cắt mất truyện để đạt chỉ tiêu thời gian.

**Nguồn TTS là bản A đã chốt mà B đã dùng**, có thể nhập snapshot A trong B nếu
metadata/hash/revision đã kiểm. Không nối narration của từng ảnh thành truyện vì
phạm vi lời có thể lặp giữa ảnh. C sửa dấu câu trên render-text dẫn xuất, giữ
source IDs/offsets gốc và mapping riêng; không chia lại render-text để gán ID.
Sau TTS cần timing thực theo nguồn; D đổi ảnh qua mapping đó, không chia đều
thời gian. Đổi TTS phải cập nhật timing/mix/video, có thể giữ PNG cũ. Chi tiết
và khoảng thiếu runtime ở mục3.1 của thiết kế Audio; chưa có căn mốc từ MP3 tự động.

## Các quyết định đã được người dùng chốt

- Nội dung phục vụ audio. AI đánh giá nội dung, logic và độ cuốn; code kiểm tra
  định dạng, cấu trúc, mã đoạn, hash và dữ liệu kỹ thuật. Độ dài là ước tính mềm.
- Giữ hai lượt sửa của A và cơ chế giao sản phẩm kèm findings khi còn điểm chưa đạt.
- B tạo nhân vật nhất quán và ảnh anime màu. Mỗi ảnh tạo một lần; không tự thêm vòng
  kiểm ảnh/tái tạo. Model hình theo tài liệu MCP image đang dùng.
- Leda giữ trong intro Gemini legacy của D. C mới chọn MCP D:/Develop/MCP/tts,
  kế thừa một giọng và toàn bộ mặc định hiện hành; không truyền voice để đổi preset,
  không ép CPU hoặc thêm pitch/speed/EQ/compression/loudnorm vào giọng đọc.
- Lời và chỉ dẫn diễn xuất gửi riêng. Audio đã tạo được dùng lại, không gọi TTS trùng.
- Âm thanh tham chiếu để sao chép chất giọng chưa được tích hợp trong MCP hiện tại.
- Luôn giữ lịch sử, auth và home volume của Codex Docker. AI/plugin chạy trong Docker;
  worker Windows đảm nhiệm media. Không gọi Codex Windows để cài/gỡ.

## Công việc cho lượt hợp nhất

- Một manifest plugin và một skill điều phối, dùng chung cấu hình, trạng thái và báo cáo.
- Một lớp kết nối model/MCP và ghi usage, thay cho việc lặp cấu hình qua ba engine.
- Một checkpoint chạy xuyên pipeline, vẫn giữ nguồn/asset/receipt bất biến và cơ chế resume.
- Gate thẩm định/biên tập A trước B, có nhận diện revision gốc và bản được chọn;
  không tự nối A→B từ riêng trạng thái COMPLETED/PASS nội bộ.
- Điều phối A nhiều kênh độc lập và hàng đợi B chung; không nâng cấp plugin giữa
  lượt để xử lý nhận xét sản phẩm. Nghiên cứu/nâng cấp sau khi xong phạm vi đã giao.
- Dùng các bộ kiểm tra hiện có để xác minh tương thích; thêm kiểm tra bàn giao end-to-end
  khi triển khai điều phối. Không cần viết lại cả ba engine chỉ để đổi tên plugin.

## Mốc đang dùng

Codex CLI Linux0.166.0, image `codex-proxypal-local:0.166.0`, user node1000,
`CODEX_HOME=/home/node/.codex`, volume `codex-proxypal-7964d6b385d0-home`.
Novel4.9.1, Visual3.15.0, Video/D0.7.1; C đang đặc tả. Routing B là NTT/gpt-6.1-sol/medium;
A giữ phân công hiện có trong sol-hybrid-routing.json. Vận hành B xem
story-to-manhua/docs/OPERATIONS.md. A sở hữu toàn bộ intro/body/outro. C mới sẽ đọc
đúng mỗi phần một lần; project cũ giữ hợp đồng đã ghim. B/C/D phải kiểm hash/offset.

Intro Leda đầy đủ của lượt Kenh-B hiện tại:
`D:\My Job\Youtube\New_2\codex-novel\Kenh-B\production\cold-open-leda-v1-20261110`.
Đây là package legacy để nhập vào D, không phải C âm thanh mới; các thư mục `female-voices-v1` là đoạn thử chọn giọng.
Giọng Leda đã được chọn, còn chất lượng từng bản đọc tiếp tục nhận phản hồi riêng.
