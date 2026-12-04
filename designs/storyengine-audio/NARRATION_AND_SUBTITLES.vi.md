# C: audio kể truyện và SRT

Ngày 17/11/2026, cập nhật ngày 19/11/2026. **C 0.2.0 có entry point tạo clip
TTS ngắn và xuất WAV/SRT, tích hợp với bộ điều phối C.**
Tập trung nhánh giọng kể/SRT. Nhạc nền xuất thành track riêng.

Ngọc Huyền Best là giọng đã chốt. Timestamp ONNX từ MCP TTS là nguồn mốc
chính dự kiến. Dùng [MCP STT](STT_MCP_INTEGRATION.vi.md) để đối chiếu đoạn
nghi vấn. Chưa có bộ mốc nghe thủ công để đo sai số từng tiếng giữa câu.

## 1. Đầu ra người dùng cần

| Đầu ra | Mục đích |
|---|---|
| `narration.wav` | Một file giọng kể hoàn chỉnh, chưa trộn nhạc |
| `narration.srt` | Phụ đề đọc theo đúng audio kể truyện |
| `music/` | Một hoặc nhiều bản nhạc riêng, ở giai đoạn sau |
| `timing.json`, manifest | Liên kết nguồn A, audio, phụ đề và ảnh B cho D |

Các MP3 do MCP trả và receipts/chunks nằm trong dữ liệu nội bộ được giữ để
resume/đối chiếu, không bắt người dùng tự ráp hàng nghìn file. Bản phối tổng nếu
thực hiện sau là đầu ra dẫn xuất riêng; không thay thế các track tách riêng.

WAV ở đây là lựa chọn file ghép phục vụ dựng video, không phải thay output MCP.
Giữ nguyên sample rate/kênh thực của MCP; không đổi pitch/speed/EQ/compression,
không cân âm lượng hoặc lọc giọng thêm. File WAV là bản lắp ráp dẫn xuất từ các
MP3 gốc, không được gọi là byte nguyên gốc MCP. Các MP3 gốc giữ nguyên hash.

## 2. Làm audio kể truyện trước

1. Nhập bản A đã chốt, cùng revision/hash mà B dùng. Giữ snapshot và bảng ID/
   Unicode spans gốc. Không ghép narration của từng ảnh thành truyện.
2. Agent biên tập dấu câu cảm xúc theo cảnh trên render-text riêng, giữ nguyên
   từ/nghĩa/thứ tự/tên/số. Lưu sửa dấu và mapping nguồn → render; không sửa A.
   Giữ các từ tượng thanh như “Ting!” hay “Cốc, cốc.” trong lời đọc và căn phụ đề
   ở đúng vị trí trong bản A.
3. Chia ở ranh giới câu và đoạn văn. `storyengine-narrate` mặc định giữ vài
   câu liền ý trên một clip, ưu tiên khoảng 240 ký tự khi có ranh giới tự nhiên.
   Dùng `--chunking sentence` nếu muốn một clip mỗi câu. Câu dài giữ nguyên.
   Mỗi clip có ID, source span và kế hoạch được ghim để chạy lại dễ dàng.
4. Gọi MCP tuần tự với `timestamps: true` và bỏ `voice`. Kiểm mặc định và
   kết quả đều là Ngọc Huyền Best. Giữ cấu hình MCP. Ghi intent
   trước dispatch và result/hash/source span/render hash sau ACK; resume tái
   dùng clip đã nhận, đối chiếu output khi mất ACK trước khi cân nhắc gửi lại.
5. Kiểm decode, thứ tự và độ phủ nguồn. Tên riêng/câu dài/đoạn ngắn cần được
   nghe thử. ASR nếu dùng chỉ phát hiện chỗ nghi thiếu/lặp/đọc khác, không tự
   sửa văn bản hoặc chứng nhận audio chắc chắn đúng hết.
6. Lắp các đoạn thành một timeline âm thanh. Decode từng MP3 theo metadata
   delay/padding mà decoder hỗ trợ; đếm sample PCM thực, giữ biên clip và thứ tự.
   Không nối byte MP3 thô hoặc cộng thời lượng đã làm tròn của từng file.
7. Xuất một WAV lossless từ PCM đã giải mã, không thêm một vòng encode MP3 ở
   bản dựng chính. Không crossfade chồng lời/cắt đuôi âm tiết hoặc tự xóa silence
   của model. Khoảng nghỉ thêm ở cảnh/chương nếu cần được ghi thành event riêng;
   không chồng hai lần lên nghỉ TTS đã có.
8. Ghim hash file giọng kể cuối và timeline lắp ráp trước khi xuất SRT.

Ghi offset tích lũy bằng sample count nguyên, chỉ đổi sang giây/ms khi xuất.
File dài dùng định dạng WAV/RF64 phù hợp thay vì thêm trần thời lượng. Lắp ráp
theo luồng, không phải giữ toàn audio ba giờ trong RAM. Nếu cần bản MP3 tiện
nghe sau, đó là bản dẫn xuất; phải đối chiếu lại mốc đầu/cuối sau encode.

Luồng A → B → C vẫn tuần tự. B không cần chạy lại ảnh vì C tạo tiếng; căn lời
trong C diễn ra trên bản sao phân tích, không đổi giọng hoặc file kể truyện.

## 3. SRT chính xác cần hai loại dữ liệu

- **Chữ:** lấy từ văn bản nguồn/render đã biết, giữ tên và nội dung. Phụ đề hiển
  thị có thể dùng dấu câu gọn của A, không bắt lặp mọi chấm lửng dùng để diễn cảm.
  Giữ mapping riêng giữa chữ hiển thị và chữ dùng để đọc/căn mốc.
- **Thời gian:** dùng `word_timestamps` trong `*.mp3.words.json` của Ngọc Huyền
  Best. Kiểm hash ghép đúng MP3, thời lượng qua giải mã, thứ tự mốc và offsets
  Unicode trong `spoken_text`. Ánh xạ lời chuẩn hóa về render-text rồi bản A,
  ví dụ tiếng “tinh” về chữ “Ting!” của A. Gộp các tiếng thành cue ngắn.

Mốc ONNX tính từ đầu từng clip. Cộng offset sample đã lắp và các event nghỉ,
sau đó kiểm lại trên WAV giao cho D. Khi chữ hoặc mốc thiếu và chưa xác minh
được, giữ finding và có thể căn đoạn đó bằng MCP STT. C giữ nguyên các MP3 đã
tạo và lấy chữ SRT từ bản A đã chốt.

Không cần ASR chép lại toàn truyện để lấy chữ, vì đã có chữ gốc. Bộ căn có thể
vẫn dùng mô hình âm học/ASR ở bên trong, nhưng transcript máy nhận dạng không
trở thành nguồn chuẩn. Một chữ trong input chưa chứng minh TTS thực sự phát
chữ đó; đoạn thiếu chữ/không căn được phải có finding, không ép timestamp giả.

Số/ký hiệu hoặc từ viết tắt có thể được MCP đọc thành nhiều tiếng. Khi gặp,
alignment-text cần biểu diễn các tiếng thực đọc và mapping về chữ hiển thị A;
không ép một ký hiệu số thành một mốc từ giả hoặc đổi lời phụ đề theo ASR. Bản
chuẩn hóa phục vụ căn mốc không được gửi lại thành TTS hay sửa canon A.

Không resample/sửa audio chính để phục vụ aligner. Nếu aligner cần16kHz, tạo
bản sao phân tích, giữ phép đổi chỉ số mẫu và bù mọi offset được đo; narration
và raw MP3 giữ nguyên. Dùng track lời kể sạch để căn phụ đề.

## 4. Chọn backend sau khi kiểm tiếng Việt

Kiểm ngày 19/11 trên batch MP3 thật của Ngọc Huyền Best cho 57 mốc từng tiếng
với hash và offsets khớp. Xem
[JSON mẫu](../../reports/audio-c-tts-timestamp-check-20261119-499ab3ef/opening.mp3.words.json).

Thử nghiệm 17/11: MCP STT0.2 đã nhận reference và căn phần nghi vấn bằng chính
model đang dùng. Đã kiểm thật qua Docker: audio294.29s,1232/1232 từ chuẩn có
mốc,185 caption ngắn,0 từ mất mốc/chồng/vượt audio. Lượt không cache12.922s
server,14.353s client; dùng lại cache0.093s server. Xem mục6 của tài liệu
STT_MCP_INTEGRATION. C production vẫn chưa đóng gói; phần dưới là baseline cũ.

Baseline17/11: đã gọi thật MCP STT `D:/Develop/MCP/stt` qua Docker trên audio
294.29s; server báo9.672s CUDA/float16,1221 mốc từ,192 cue ASR. Chưa chốt ASR
thô làm SRT cuối: có36 khối khác biệt khi đối chiếu chữ với A sau chuẩn hóa số
đơn giản, và2 từ có duration0. Các khác biệt chưa chứng minh TTS đọc sai.
C cần lớp đối chiếu nguồn và căn cục bộ; không tự thay lời A bằng transcript.

Trước đó đã có bản đối chứng stable-ts2.19.1/OpenAI Whisper large-v3-turbo trong
`reports/audio-c-five-minute-20261117`, giữ riêng để so sánh. Không đổi TTS hoặc
ghi đè phụ đề demo khi kiểm MCP STT mới. Các ứng viên khảo sát trước gồm:

- [WhisperX](https://github.com/m-bain/whisperX) có forced alignment và có thể
  nhận transcript đã biết theo segment; chưa cần chạy đầy đủ nhánh nhận dạng/
  phân vai. [Mã alignment](https://github.com/m-bain/whisperX/blob/main/whisperx/alignment.py)
  hiện có route `vi` sang `nguyenvulebinh/wav2vec2-base-vi-vlsp2020`.
- [Model mặc định vi](https://huggingface.co/nguyenvulebinh/wav2vec2-base-vi-vlsp2020)
  ghi license CC-BY-NC4.0. Vì mục tiêu kênh thương mại, không tự chốt checkpoint
  này làm production chỉ vì WhisperX chọn mặc định; cần checkpoint/điều khoản
  phù hợp được kiểm. License thư viện không thay license weights.
- [Stable-ts](https://github.com/jianfch/stable-ts) hỗ trợ align audio với văn
  bản có sẵn và xuất SRT; repo hiện archived. Có thể làm đối chứng có ghim phiên
  bản với Whisper, nhưng không mặc nhiên chọn làm nền tảng duy trì lâu dài.
- [Qwen3-ForcedAligner0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B)
  công bố11 ngôn ngữ và không liệt kê tiếng Việt cho aligner. Không nhầm danh
  sách30 ngôn ngữ của Qwen3-ASR với phạm vi aligner rồi hứa hỗ trợ vi.

Chốt backend cần cùng thử audio Ngọc Huyền thật: tên riêng, số, nói nhanh, câu
dài, thì thầm/cảm xúc, nhiều chấm lửng và im lặng. So thời gian/độ phủ/chất lượng
mốc nghe bằng tay ở các đoạn khó. Không dùng WER của nhận dạng làm độ chính xác
timestamp, hoặc xem ba chữ số ms trong SRT như độ chính xác ba chữ số.

## 5. Xuất phụ đề để đọc theo

Từ token/cụm đã căn, ghép thành cue theo nhịp ý và khoảng nghỉ. Mục tiêu hiển
thị một đến hai dòng dễ đọc; không cắt đôi tên nhân vật hoặc tách từ ghép để vừa
khung. Đây là bố cục cue, không phải cắt audio hoặc giới hạn nội dung truyện.
Tránh cue dài nguyên một đoạn và cue một chữ nhấp nháy liên tục. Ngắt dòng chỉ
thay trình bày, không đổi lời; khoảng im lặng không giữ phụ đề câu trước suốt.

Entry point `storyengine-subtitles` dùng khoảng 38 ký tự làm mốc mỗi dòng.
Điểm ngắt ưu tiên chỗ nghỉ đo được, rồi xét cuối câu, cuối vế và độ dài dễ
đọc. Tên riêng, cụm được bảo vệ và lời thoại rất ngắn trong ngoặc kép giữ liền.
Ranh giới clip TTS không buộc phải đổi phụ đề. C có thể gộp qua hai clip khi
cụm lời còn liền và khoảng nghỉ ngắn. Cue được giữ thêm tối đa
350 ms sau lúc kết thúc lời nếu còn chỗ trước cue sau. JSON lưu riêng mốc nói
để D lấy timing ghép ảnh. Trường hợp một cụm đọc chuẩn hóa không tách được,
giữ cụm nguyên vẹn. Tham số ở [README package](../../storyengine-audio/README.md).

SRT giữ UTF-8, số thứ tự, thời gian `HH:MM:SS,mmm`, không chồng cue và không vượt
audio. Lưu token timing/source spans đầy đủ trong JSON; SRT không đủ chứa ID/
mapping/provenance cho đồng bộ ảnh. B/D lấy JSON này, không cần đoán lại ID từ
văn bản phụ đề có dấu câu hoặc xuống dòng khác.

Một cue phụ đề không bắt buộc tương ứng một ảnh. Bố cục SRT có thể ngắn hơn
phạm vi ảnh; D đổi hình theo mốc ý/ảnh của B trên cùng timeline, không sinh thêm
ảnh chỉ vì xuống dòng hoặc tách cue phụ đề.

Nếu D thêm lead-in trước audio, dịch mốc phụ đề, ảnh và nhạc đồng thời theo offset
đặt track. Nếu thay narration, hash không khớp thì không dùng SRT cũ. Không kéo
giãn giọng để vừa hình hoặc sửa timestamp riêng mà không cập nhật timeline.

## 6. Kiểm chất lượng và resume

- Code kiểm chữ/thứ tự, số đoạn, hash, sample count, timestamp hữu hạn/đơn điệu,
  không âm/chồng/vượt clip, độ phủ và liên kết về source IDs đã ghim.
- Alignment có từ thiếu mốc, điểm bám thấp, cue nằm trong im lặng hoặc một mốc
  kéo qua nhiều câu phải được đánh dấu. Không chia đều để gọi là đã căn chính xác.
- Người/AI nghe/xem để đánh giá phát âm, thiếu/lặp từ, ngắt nhịp và độ bám chữ.
  Nhận dạng lại nếu dùng chỉ là bằng chứng phụ, có thể sai tên tiếng Việt.
- Giữ file kể truyện/những đoạn thành công và findings khi còn lỗi; không reset
  cả lượt hoặc báo READY giả. Sửa/căn lại đúng đoạn ảnh hưởng; không mặc định
  gọi lại TTS vì lỗi phụ đề. Audio/SRT xuất độc lập với nhạc nền.

Độ chính xác cần đo trên một bộ mốc nghe đánh dấu thủ công. Ngưỡng sai số nhỏ
có thể đặt làm mục tiêu thử sau, không hứa100% hoặc gán confidence từ code thành
đánh giá cảm xúc. Mẫu nghe hiện có chưa có nhãn thời gian chuẩn nên chưa có số
đo độ chính xác SRT. Chưa thêm timeout hoặc trần nội dung mới.

## 7. Thứ tự làm từng phần

1. Hoàn thiện nhánh narration: render-text cảm xúc, receipt/resume, một WAV và
   timeline đoạn. Dùng một đoạn vài phút đủ kể/thoại/chuyển cảnh để nghe trước.
2. Chọn/căn phụ đề trên đúng đoạn đó; xuất SRT + JSON + HTML phát audio và tô
   cue hiện hành. Đánh dấu mốc tay để đo sai số, không chỉ xem file SRT parse được.
3. Sau khi đạt trên mẫu, mở rộng narration/SRT theo chương rồi toàn truyện;
   kiểm đoạn đầu/giữa/cuối và nối chương, đo thời gian riêng TTS/căn mốc/I/O.
4. Xuất file nhạc riêng và kế hoạch phối theo cùng timeline, giữ cấu hình TTS
   và file giọng kể đã chốt.

Chưa bắt đầu run truyện dài. Đã có prototype ở reports/ để thử nhánh audio/SRT
và MCP STT, chưa đóng gói/cài thành C production. Không xem tên output hoặc
phép thử thành công là đã hoàn tất cả plugin.
