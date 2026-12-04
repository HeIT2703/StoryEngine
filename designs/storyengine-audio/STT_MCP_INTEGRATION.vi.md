# C kết hợp MCP STT của người dùng

Ngày17/11/2026. Đã đọc README, source, VERIFY và gọi thật qua Docker.
**Cập nhật 19/11/2026:** Ngọc Huyền Best xuất mốc ONNX ngay trong lượt TTS.
Bộ mốc này là nguồn chính dự kiến. Luồng bên dưới mô tả nhánh STT để kiểm
đoạn nghi vấn hoặc thiếu mốc. Xem [thiết kế phụ đề](NARRATION_AND_SUBTITLES.vi.md).

Theo chỉ đạo cho phép sửa MCP, STT đã lên0.2.0, nhận reference,
căn cục bộ và xuất video_short. Chi tiết đang vận hành ở mục6; phần baseline
0.1 bên dưới giữ làm lịch sử kiểm chứng. Chưa có C production adapter.

## 1. Luồng được chọn để phát triển

1. **Agent biên tập văn bản đọc trước TTS:** hiểu cảnh/cảm xúc rồi điều chỉnh
   dấu câu và ngắt nghỉ theo văn nói. Giữ nguyên từ/nội dung/tên/số, lưu render
   riêng và mapping về A. Không regex rải chấm lửng/chấm than, không rewrite A.
2. **MCP TTS:** đọc bằng một giọng Ngọc Huyền Best, kế thừa cấu hình hiện hành. C giữ
   MP3 gốc, lắp một narration và ghim audio hash/sample timeline.
3. **MCP STT:** nhận đúng file narration để nhận dạng/timestamp. Giữ transcript
   và SRT thô làm bằng chứng. Không tạo TTS lại vì STT hoặc phụ đề có lỗi.
4. **C đối chiếu chữ và thời gian:** dùng A làm chữ chuẩn, đối chiếu transcript
   theo thứ tự và source mapping; xử lý số/tên/đoạn nghi thiếu/lặp. Căn lại cục
   bộ khi cần; không lấy số từ chia đều hoặc sao thời gian từ một từ sang cả
   cụm khác nghĩa. Còn nghi vấn thì ghi finding để nghe, không báo chính xác giả.
5. **Xuất SRT/timing cuối:** chữ đọc theo A, mốc gắn audio thực và source IDs
   mà B dùng. Caption có thể gộp/tách để dễ đọc, không quyết định số ảnh.

Nhạc nền có track riêng. A → B → C vẫn tuần tự. C tạo TTS rồi căn phụ đề
trên track lời kể sạch. Từ tượng thanh trong bản A là một phần lời kể cần căn.
Không cần một LLM request cho mỗi câu phụ đề: agent làm công việc ngôn ngữ theo
phạm vi cảnh/chương, MCP/code xử lý media, đối chiếu cấu trúc và xuất file.

## 2. MCP STT hiện có gì

Tài liệu nguồn: `D:/Develop/MCP/stt/README.md`.

- Model cố định `deepdml/faster-whisper-large-v3-turbo-ct2`, luôn vi/transcribe.
- `get_server_info`; `transcribe_file`; `submit_transcription`; `get_transcription_job`.
- Kết quả có text, segments, word_timestamps, device/compute_type, duration,
  duration_after_vad, processing_seconds, cache_hit và output_files.
- Xuất `VietSub.srt`/`VietSub.json`; có gom câu hoặc gom theo dấu/khoảng nghỉ.
- Cache theo hash toàn file và cấu hình nhận dạng; gom SRT khác có thể dùng lại
  mốc đã nhận dạng. Không xóa hoặc chỉnh cache toàn cục để thử adapter.
- Job nền sống qua mất kết nối client; danh sách job ở RAM và mất sau restart.
  Kết quả/cache trên đĩa vẫn giữ. Hàng đợi vận hành4 job, lưu32 job gần nhất,
  không phải giới hạn độ dài nội dung. C chạy một job của lượt mình mỗi lần.

**Ở baseline0.1 chưa có** trường reference_text/align_text hoặc tool forced-align A.
API0.2 đã thêm reference_path/reference_text vào hai tool nhận dạng, xem mục6.
initial_prompt chỉ gợi ý, không ràng buộc transcript đúng nguyên
văn. Word timestamps của ASR có thể mất mốc hoặc sai; SRT không chồng lấn chưa
chứng minh các từ đúng hoặc bám tiếng chính xác.

## 3. Kiểm thử thực tế đã thực hiện

Nguồn là file narration.wav4phút54.29giây đã có ở bản thử C; không tạo TTS mới.
Khởi động STT bằng mặc định, nhận model thật cuda/float16. Client Python trong
đúng Docker image/user/home volume gọi endpoint local, không gọi Codex Windows.

| Số đo | Kết quả |
|---|---:|
| Audio được STT đọc | 294.2936875s |
| Thời gian xử lý server, gồm lần nạp model của instance | 9.672s |
| Thời gian client quan sát từ trước submit đến hoàn tất | 10.256s |
| Cache hit | false |
| Segment ASR | 11 |
| Phần tử word_timestamps | 1221 |
| Cue SRT ASR | 192 |
| Word duration0 | 2 |
| Mốc từ đi lùi/chồng/vượt audio | 0/0/0 |
| Khối khác biệt chữ sau chuẩn hóa số đơn giản | 36 |

Ví dụ đối chiếu: nguồn “Chương” → ASR “Trường”; “Nguyễn Thu” → “Nguyễn Thù”.
Đây là khác biệt giữa ASR và nguồn, **chưa kết luận TTS thực sự đọc sai**. So
1232 tiếng nguồn với1221 mốc ASR không được suy ra thiếu11 tiếng: số có thể
thành chữ số và tokenizer/grouping khác. Không có bộ mốc thủ công để đo sai số.

MCP STT hoạt động với WAV/FLOAT của C. SRT ASR192 cue và SRT đã căn theo nguồn
trước đó127 cue cùng được giữ riêng. Không coi số cue nhiều hơn là tốt hơn.
Audio, SRT trước, A và source MCP TTS/STT đã kiểm hash không đổi.

Bằng chứng: `reports/stt-mcp-integration-20261117/` gồm receipts, stt-result,
raw-stt/VietSub.*, comparison.json và báo cáo. Server do phép thử khởi động đã
end bình thường; không để model chạy nền sau kiểm tra.

## 4. Kết nối từ Docker

Windows MCP endpoint: `http://127.0.0.1:1035/mcp`.
Trong Docker dùng `http://host.docker.internal:1035/mcp` và Host header
`127.0.0.1:1035`, do server kiểm Host/Origin và chỉ bind loopback.
Đã xác nhận handshake/gọi job thật với MCP client hiện có trong Docker.

**source_path và output_dir là đường dẫn Windows trên máy STT**, không gửi
`/workspace/...` hoặc `/research/...` cho server. Khi làm C production cần ánh
xạ workspace Windows/Docker đã biết, không đoán theo tên file. Client cần đưa
full absolute file path, không chọn thư mục vì có thể trúng media ưu tiên khác.

Request mẫu đã dùng, giữ nguyên mặc định model/vad/beam/prompt:

```json
{
  "source_path": "D:/Develop/skill-plugin/codex-novel/StoryEngine/reports/audio-c-five-minute-20261117/narration.wav",
  "output_dir": "D:/Develop/skill-plugin/codex-novel/StoryEngine/reports/stt-mcp-integration-20261117/raw-stt",
  "full_sentence": false,
  "export_srt": true,
  "export_json": true,
  "overwrite": false,
  "use_cache": true
}
```

source_path bắt buộc và file phải tồn tại trên Windows; output_dir riêng cho
mỗi source/lượt vì tên VietSub cố định. Không ghi đè narration.srt đã chốt.
initial_prompt bỏ qua để dùng mặc định; nếu sau này thêm từ vựng canon thì lưu
đúng prompt và cache key/provenance, không nhồi cả truyện như một lệnh chép lại.
Không thay cấu hình MCP trong đợt sản xuất.

Submit trả job_id; poll `get_transcription_job` với include_result=true khi cần
toàn bộ mốc. queued/running là trạng thái đang làm việc, không phải lý do submit
lại. Client giữ timeout request disabled; không thêm idle timeout cho inference.
CLI MCP vẫn có timeout startup/shutdown riêng đang giữ nguyên.

## 5. Adapter C cần bổ sung

- Intent/result ledger: audio hash, source/render hashes, source spans, cấu
  hình request, job_id, service instance, output_dir và hash kết quả. Health
  endpoint hiện có instance ID; không log token quản lý local trong server.json.
- Khi client rớt, poll lại đúng job. Khi server restart, job ID cũ không còn:
  đối chiếu output/cache trên đĩa và instance trước khi submit cùng audio, giữ
  receipt cũ. Không lặp poll mã không tồn tại hoặc tạo job trùng khi vẫn running.
- Lớp đối chiếu A ↔ STT có chuẩn hóa số phục vụ matching riêng; hiển thị giữ
  nguyên A. Các thay tên, chèn/xóa từ hoặc vị trí ánh xạ mơ hồ cần bằng chứng
  âm thanh/căn cục bộ, không sửa máy móc cho đủ chữ rồi gọi là đúng.
- SRT cuối dùng nhóm từ dễ đọc và giấu phụ đề qua khoảng nghỉ lớn. Chuẩn hóa
  để cue không chồng chỉ kiểm format/timeline, không chữa mốc giọng bị sai.
- Dùng JSON source-linked cuối cho ảnh B/D. File raw STT không có source IDs
  của A và không thay timing manifest. Không chia lại A theo dấu câu ASR.
- Nên ghim/ghi phiên bản thực của runtime và checkpoint. Cache hiện chứa model
  ID và version thư viện nhưng chưa trả SHA checkpoint trong output; không suy
  model ID không đổi nghĩa là weights/phiên bản kết quả không đổi vĩnh viễn.

Phép thử baseline chưa triển khai các lớp adapter/đối chiếu/căn fallback thành C
plugin. Nâng cấp MCP0.2 bên dưới không thay cho phần orchestration và nguồn A của C.

## 6. MCP STT0.2 đã triển khai và kiểm thật

Nguồn cập nhật: `D:/Develop/MCP/stt`, giữ bản sao0.1 ở
`reports/stt-c-upgrade-20261117/before/stt-source-0.1.0.zip`.

Luồng mới của hai tool transcribe/submit:

1. Nhận source_path audio và reference_path UTF-8 trên Windows (hoặc reference_text).
2. Nhận dạng độc lập; so với nguồn, giữ các mốc khớp. Nguồn chuẩn giữ nguyên tên,
   dấu, thứ tự, hash và offsets. Không lấy chữ ASR ghi đè A.
3. Dùng model Whisper/CTranslate2 hiện có căn cục bộ phần lệch/thiếu mốc/số có
   nhiều tiếng; không dùng thêm LLM, không tải model thứ hai, không tạo TTS lại.
4. `video_short`: mục tiêu42ký tự/2.8giây, ngắt ở dấu câu/khoảng nghỉ/mệnh đề,
   giữ tên trong protected_terms. Mục tiêu mềm cho bố cục, không giới hạn truyện.
5. Caption quá ngắn có thể lưu trong im lặng, hướng tới0.9giây mà không đè
   caption tiếp theo; speech_end và mốc đọc từng từ giữ riêng, audio không sửa.
6. Xuất VietSub.srt/json; text_source=provided_reference, asr thô, reference hash,
   word/cue source offsets, differences, attempts, unresolved_words, validation.

Cache ASR và cache căn reference tách riêng; đổi layout không cần nhận dạng/căn
lại. Kiểm hash audio/file reference trước khi xuất; cache sai coverage/mốc/offset
bị bỏ. Từ chưa căn được phải báo needs_review, không cache thành công giả và
không tạo mốc1ms cho đủ số lượng. C phải kiểm display_text_complete và unresolved
trước khi dùng sản phẩm; status completed của job không thay việc kiểm này.

### Phép thử với bản4phút54giây đã có

Gọi từ đúng image/user/home volume qua Docker Python MCP client; không gọi model
Codex, không dùng quota NTT/ProxyPal, không tạo audio mới. Giữ A/WAV/SRT cũ.

| Số đo | Kết quả |
|---|---:|
| Audio | 294.2936875s |
| Từ nguồn/từ có mốc | 1232/1232 |
| Mốc khớp ASR giữ lại | 1178 |
| Từ căn âm học cục bộ | 54 |
| Từ chưa căn/zero/chồng/vượt audio | 0/0/0/0 |
| Caption cuối | 185 |
| Số ký tự trung vị/cao nhất | 31/46 |
| Thời lượng cue trung vị | 1.36s |
| Thời lượng cue ngắn nhất/dài nhất | 0.60s/2.44s |
| Cue dưới0.6s | 0 |
| Lần xử lý đầy đủ không cache | 12.922s server;14.353s client |
| Lần dùng lại cache ASR+căn | 0.093s server;2.282s client gồm poll |
| Khối khác biệt ASR↔nguồn để nghe lại | 37 |

37 khối từ thuật toán so sánh mới, không phải37 lỗi TTS đã xác nhận; khác bộ
chuẩn hóa/bố cục so sánh cũ36 khối nên không suy chất lượng nhận dạng suy giảm.
SRT kiểm đủ chữ nguồn, source offsets/timeline nhất quán. Chưa có nhãn nghe thủ
công để đo sai số word timestamps; forced alignment không chứng minh audio đã
đọc đúng mọi từ. HTML cho nghe từng cue và nhảy đến các vùng khác biệt.

Ví dụ request C dùng (file reference là đúng phạm vi voice đã sinh):

```json
{
  "source_path": "D:/.../narration.wav",
  "reference_path": "D:/.../approved_text_snapshot.txt",
  "output_dir": "D:/.../subtitles",
  "subtitle_profile": "video_short",
  "protected_terms": ["Lâm Huyền", "Lâm Chính", "Nguyễn Thu"],
  "use_cache": true,
  "overwrite": false
}
```

source_start/end là Unicode code points trong file reference. Với excerpt C phải
ghép tiếp mapping của excerpt về revision/source IDs A mà B đang dùng. Không coi
reference hash/offset cục bộ là đã có manifest đồng bộ toàn A→B→C→D.

Artifact/receipts/HTML/báo cáo: `reports/stt-c-upgrade-20261117/`. Engine C production,
receipt/resume toàn pipeline, mapping B và nhạc nền vẫn là các phần cần làm tiếp.
