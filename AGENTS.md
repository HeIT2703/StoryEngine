# StoryEngine — quy tắc làm việc đã thống nhất

## Phân vai hiện hành — quyết định mới ngày 16/11/2026

- A = nội dung/canon; B = hình ảnh; **C mới = lời đọc TTS, nhạc và phụ đề**;
  **D = StoryEngine Video 1.2.0**, dựng B/C bằng `storyengine-render/Run-StoryEngineRender.ps1`
  trên Windows. Mã 0.7.1 nằm ở kho lịch sử. D xuất 1080p ngang 24 fps,
  camera nội suy dưới pixel có chuyển động xuyên shot, chuyển cảnh, audio master,
  SRT và lớp nhận diện.
  Người kể cách điệu là lớp tùy chọn. D giữ dữ liệu B/C ghim theo hash.
- C 0.2.1 chạy bằng `storyengine-audio/Run-StoryEngineAudio.ps1`. Codex Docker
  lập kế hoạch âm thanh, còn TTS và Medium chạy local trên Windows.
  Xem `designs/storyengine-audio/SPEC.vi.md`. D là công đoạn dựng video.
- Quyết định mới nhất: **A → B → C chạy tuần tự trong một lượt**; không chạy B/C
  song song và không ép TTS sang CPU để nhường MOSS. Khi tới C, dùng cơ chế khởi
  động mặc định của MCP TTS; không tự đổi thiết bị hoặc preset.
- **C chỉ dùng Ngọc Huyền Best (ONNX) cho toàn bộ lời kể và lời thoại**, chốt
  ngày 19/11/2026 sau khi nghe A/B. Kiểm đúng mặc định từ trạng thái MCP và
  giọng thực trả về. Không gửi `voice` để đổi giọng, không tạo cast nhân vật.
  Giữ byte MP3 gốc và cấu hình MCP. Khi phối, thêm nhạc vào PCM giọng ở gain
  1.0. Mọi điều chỉnh mức, fade, ducking và chống quá tải chỉ áp lên lớp nhạc.
  Không thêm đổi pitch/speed, EQ, compression, limiter hoặc loudnorm lên lời
  đọc hay bản phối tổng.
- Phản hồi nghe ngày 17/11/2026: người dùng thấy mẫu thêm dấu câu cảm xúc dễ
  nghe hơn hẳn. Ưu tiên hướng này cho thiết kế C, dùng dấu câu theo ý nghĩa và
  nhịp cảnh; không rải chấm lửng/chấm than tự động. Giữ nguyên lời và bản A;
  nếu C tạo văn bản đọc dẫn xuất thì lưu riêng hash/chỉnh sửa/mapping về nguồn.
  Đây là lựa chọn từ mẫu ngắn, chưa phải quy tắc preprocessing đã cài vào runtime.
- Phạm vi C hiện hành: xuất một file audio kể truyện hoàn chỉnh,
  nhạc riêng và SRT khớp audio kể truyện. Ưu tiên làm
  giọng kể và SRT trước; thiết kế ở `designs/storyengine-audio/NARRATION_AND_SUBTITLES.vi.md`.
  SRT lấy chữ từ nguồn đã chốt và căn theo audio thật; không ước lượng thời gian
  bằng số chữ hoặc lấy bản ASR tự nhận dạng làm lời chuẩn. Entry point
  `storyengine-subtitles` đã xuất SRT, WAV và timing từ các clip có sẵn.
- Nhịp chữ cho C lấy từ timestamp ONNX của Ngọc Huyền Best, đã gọi thử MCP
  bằng `timestamps: true`. Ánh xạ `spoken_text` về chữ A để xuất SRT và mốc
  ghép ảnh. Dùng MCP STT ở `D:\Develop\MCP\stt\README.md` để đối chiếu những
  đoạn có nghi vấn. Luồng STT đã thử riêng trên mẫu 4 phút 54 giây.
  Xem `designs/storyengine-audio/NARRATION_AND_SUBTITLES.vi.md`.
- C dùng `storyengine-narrate` để gửi từng đoạn ngắn theo thứ tự, ưu tiên
  câu trọn ý trong cùng đoạn văn. Có chế độ từng câu. SRT nhận các clip đã
  ghép, ưu tiên khoảng nghỉ thực và có thể gộp các clip ngắn khi liền lời.
- Speech map người nói là hướng mở rộng để sau, không phải điều kiện chạy C
  một giọng và chưa được triển khai ở A hiện tại. Nếu dùng sidecar nào thì phải
  kiểm cùng revision/hash/offset, không tự dùng metadata cũ sau biên tập.
- Thử nghiệm lịch sử ngày 17/11 dùng SA3 Small-Music/Small-SFX INT8 LiteRT
  trong môi trường riêng để sinh 3 bản nhạc và 6 hiệu ứng
  trên audio gần5phút. Kết quả này thuộc prototype alpha. Chi tiết
  `designs/storyengine-audio/MUSIC_AND_SFX.vi.md`. Giữ voice/TTS nguyên cấu hình.
- Phản hồi18/11: nhạc thử chưa hợp, lặp, đơn điệu, thiếu cảm xúc/diễn tiến.
  Khi thiết kế nhạc C, ưu tiên giai điệu và cung cảm xúc của đoạn/cảnh; không
  mặc định kéo vài mẫu ambient45s lặp xuyên truyện. Đã có revision thử5 chặng,
  single-use/equal-power trong `reports/audio-c-music-revision-20261118/` để so
  với bản cũ; chưa coi là được duyệt chất lượng. Giọng/SFX/SRT giữ nguyên.
- Làm rõ18/11: “nhẹ hơn” nghĩa là **âm lượng nhỏ hơn**, nhạc không lấn giọng
  kể. Giữ sắc thái chill/buồn/vui/sôi động/kịch tính/kinh dị theo cảnh; không
  biến mọi loại thành ambient nhạt. Chỉ chỉnh gain nền, giữ giọng Ngọc Huyền.
  Đã thử6 mẫu và đo tốc độ/CPU/RAM/VRAM tại
  `reports/audio-c-mood-palette-20261118/`; đây là mẫu thử guard nền trước
  bản phối 12 dB RMS hiện hành.
- Chốt ngày 19/11/2026 sau khi nghe so sánh: dùng **Stable Audio 3 Medium**
  chạy CUDA qua ComfyUI cho nhạc nền C. Lấy khoảng **12 dB RMS dưới giọng kể**
  làm mốc khi có lời. Chuyển nhạc theo chặng cảm xúc bằng crossfade hai chiều
  khoảng 4 giây. Xem `designs/storyengine-audio/MUSIC_AND_SFX.vi.md` và bản thử
  `reports/audio-c-medium-transitions-20261119/`.
- Cập nhật 21/11/2026 cho lượt C mới: nền chill nhạc cụ, đổi theo các chặng
  lớn của truyện, trần 10 asset; có thể dùng lại cùng một nền khi cùng sắc thái.
  Mốc RMS dưới lời 16 dB, trần RMS nền -28 dBFS. Crossfade tối đa 10 giây giữa
  các chặng và 6 giây khi nối vòng trong một chặng. Gain giọng vẫn 1.0.
  C có thể phối lại trên WAV/SRT/timestamp của bản hoàn tất cùng revision qua
  `-RemixFrom` và xuất vào thư mục revision riêng.
- Sau khi nghe bản chill đầu, người dùng muốn nền sáng, nhẹ, vui và có nhịp
  hơn, lấy piano làm chính và bỏ guitar. Dùng celesta hoặc nhạc cụ gõ mềm
  điểm nhẹ. Cảnh nặng dùng nền ấm hoặc nhích nhịp vừa phải để giọng kể giữ
  phần kịch tính. Giữ trần asset, mức nền và fade đã chốt. Tiếp tục chính
  sách cũ khi resume.
- Chính sách nhạc mới cho C chọn màu nhạc theo thể loại và nhịp truyện trong
  một lượt Luna. Dùng piano làm chính xuyên suốt. Intro vào nhịp sớm, thân
  truyện đều và thưa, chỉ nâng nhịp tại các điểm cao trào có căn cứ trong
  thoại hoặc lời kể rồi trả về nền. Dùng mốc TTS thật cho cả điểm giữa chương.
  Mốc phối mới là 18 dB RMS dưới lời khi có lời, với EQ giảm 2.5 dB quanh
  1.5 kHz chỉ trên nền. Giữ trần 10 asset, fade giữa các chặng và không thêm SFX.
- Bộ piano 8 vai trò + 2 dự phòng là mặc định mới nhất. Với Medium đã hậu
  huấn luyện giữ 8 bước và CFG 1, thử bốn seed theo từng vai trò dùng thật.
  Mốc mix mới 20 dB dưới giọng, high-pass 45 Hz trên nhạc, giữ mid dip,
  cao trào giảm thêm 2,5 dB. Fade intro qua khoảng tĩnh ở tiêu đề nếu
  có mốc nguồn. Nối vòng equal power 1,25 giây, ưu tiên nhịp đo được.
  Xuất trang nghe duyệt từng bản ghép giọng trước khi đưa vào kho dùng chung.
- Chốt tuyến điều phối C ngày 19/11/2026: **ProxyPal, `gpt-6-luna`, effort
  `max`**. Luna biên tập lớp dấu câu và lập kế hoạch nhạc theo chặng cảm xúc
  có mốc nguồn A, dùng một bản đồ cảm xúc toàn truyện và đọc các cảnh liên
  quan trước khi chọn nền, biến tấu hoặc khoảng lặng. Code lấy giây thực từ
  timestamp TTS rồi giao việc sinh nhạc cho Medium.
  Chi tiết ở `designs/storyengine-audio/SPEC.vi.md`.
- Lượt mới theo chính sách nền chill chỉ gọi Luna một lần với outline, trích
  đoạn và ID chương. Có thể gợi ý dấu câu ở intro cho run TTS mới. Cảnh thân
  truyện đọc dấu câu từ A đã chốt. Bỏ đề xuất intro không hợp lệ tại chỗ thay
  vì bắt buộc gọi lại cả tác vụ. Checkpoint cũ tiếp tục dùng chính sách đã ghi.
- Quyết định 19/11/2026: bỏ lớp SFX riêng khỏi C. Plugin A biên tập tiếng động
  theo góc nhìn, cảm xúc và nhịp từng cảnh. Từ tượng thanh, mô tả xen trong
  lời kể và khoảng lặng đều có thể dùng nếu hợp tình huống. Một giọng đọc
  cả phần này từ đúng bản A đã chốt.
  Phụ đề khớp lời đọc và thời gian thật. Các mẫu SFX trước đó là hồ sơ thử.
- Quyết định này đổi phân vai cho việc mới; giữ nguyên project/config/receipt cũ.
  Tài liệu lịch sử gọi engine video là C nay thuộc D, không sửa dữ liệu lịch sử.

Quy trình sản xuất và cải tiến hiện hành ở:
[docs/PRODUCTION_AND_IMPROVEMENT.vi.md](docs/PRODUCTION_AND_IMPROVEMENT.vi.md).
Đọc tài liệu này khi điều phối lượt chạy, bàn giao sản phẩm hoặc đề xuất nâng cấp.
Quyết định ngày 16/11/2026 dưới đây thay thế luồng chuyển tự động A → B trong các
tài liệu/launcher lịch sử, trừ khi người dùng chỉ đạo rõ một ngoại lệ.

## Sản xuất

- Codex Desktop, thường dùng Luna do người dùng chọn, là bên điều phối/khởi động,
  theo dõi, resume khi được phép và báo cáo. Model Desktop và model trong Docker
  là hai cấu hình riêng; usage/quota cũng phải tách riêng.
- Chạy A riêng. Khi A hoàn tất, giữ nguyên bản gốc, revision, findings và receipt;
  đóng gói toàn bộ sản phẩm để người dùng đưa cho Gemini Web **hoặc** Claude Web.
  Một bên thẩm định là đủ nếu người dùng chọn; không tự yêu cầu cả hai.
- Chờ nhận xét bên ngoài, sau đó biên tập **sản phẩm A** theo nhiệm vụ đã giao.
  Reviewer có thể trả bản chỉnh sửa; Codex nhập/áp dụng phần chỉnh sửa được giao,
  đối chiếu nguồn và lưu một revision mới cùng changelog. Không ghi đè bản gốc.
- Chỉ cho B/C mới nhận bản A đã qua thẩm định và hoàn tất biên tập. Khi được giao việc
  biên tập/chốt bản, thực hiện trong phạm vi đó, không tự thêm vòng xin xác nhận.
  A tự báo COMPLETED/PASS không thay cho bước thẩm định bên ngoài này.
- Kiểm bộ script/canon/handoff/audio manifest, revision, source hash và offsets
  của bản biên tập cùng khớp; kiểm cả sidecar tùy chọn nếu có. Không sửa riêng TXT
  rồi dùng metadata cũ. B/C phải nhập
  đúng revision đã chốt và giữ snapshot nguồn bất biến.
- Theo quy trình này, không dùng launcher A+B tự nối bước nếu chưa có cơ chế dừng
  tại mốc thẩm định. Dùng entry point A riêng, rồi B riêng sau khi đủ điều kiện.
- Có thể điều phối 2–3 kênh A độc lập song song; mỗi kênh có workspace/run ID/log/
  checkpoint riêng. Đây là độ rộng vận hành, không phải trần nội dung hay context.
- B chạy tuần tự giữa các kênh: một project B đang hoạt động trên MCP/GPU local tại
  một thời điểm, hàng đợi dùng chung. Có thể chạy B của kênh đã sẵn sàng trong khi
  A kênh khác còn chạy. Giữ worker chữ nội bộ của B theo cấu hình đã duyệt.
- Với B mới chạy NTT, launcher Kênh A dùng `ntt-sol-tiered-v1` từ Visual 3.17.
  Sol 6 Medium trích dữ kiện và soạn tác vụ shot thường có dưới ba nhân vật có tên.
  Sol 6.1 Medium lập/duyệt plan, chốt hồ sơ, viết mở đầu, xử lý tác vụ đông người
  và sửa lỗi. So baseline theo model, role và input token thực trước khi đổi tuyến
  của một project đang chạy. Policy của checkpoint cũ tiếp tục áp dụng cho project đó.
- Trong cùng lượt, B hoàn tất rồi mới tới C theo phạm vi được giao. Không tự
  khởi động C chỉ vì B xong. Không lấy khả
  năng chạy CPU làm lý do thêm B/C song song.
- Kiểm tránh chạy trùng; không cài/gỡ plugin hay đổi cấu hình chung khi có run dùng
  chúng đang chạy. Giữ đúng Docker image/home volume/auth/history, routing đã duyệt
  và preset MCP; mỗi asset ảnh vẫn một generation, không tự thêm QA/reroll.
- Theo dõi đến kết thúc phạm vi được giao; lưu bằng chứng lỗi và tình trạng thiếu
  thật, không biến bản chưa đủ thành COMPLETE. Không tự viết nội dung/prompt/ảnh
  thay engine trong chế độ chỉ theo dõi.

## Cải tiến

- Trong lượt sản xuất, thu bằng chứng và ghi backlog. Sau nhận xét về A, sửa sản
  phẩm A trước; không nâng cấp Plugin A ngay giữa quy trình để xử lý nhận xét đó.
- Sau khi hoàn tất toàn bộ phạm vi sản xuất đã giao, Codex mới tổng hợp nhận xét
  A/B/C, điều tra quy trình, nghiên cứu, thử nghiệm và nâng cấp plugin. Giữ bản
  production ổn định; so bản thử với bộ kiểm chuẩn trước khi phát hành.
- Sửa khẩn cấp giữa run chỉ theo chỉ đạo rõ của người dùng; lưu checkpoint,
  provenance/phiên bản và kiểm tương thích trước resume. Chỉ đạo mới của người dùng
  có ưu tiên, không tự tạo thêm quy trình xin phép cho việc đã được giao.
- Nội dung/nghệ thuật do người và AI đánh giá; code kiểm cấu trúc, ID, hash, scope,
  mapping và receipt. Nhận xét cần bằng chứng, không tự coi mọi đánh giá AI là đúng.

AGENTS.md chỉ hướng dẫn agent trong phạm vi thư mục; nó không tự sửa runtime hay
thêm một gate vào launcher cũ. Với Desktop mở workspace khác, đọc tài liệu chung
bằng đường dẫn tuyệt đối. Với Docker, đưa đúng phạm vi A-only/B-only vào nhiệm vụ;
không giả định file Windows ngoài mount tự xuất hiện trong container.
