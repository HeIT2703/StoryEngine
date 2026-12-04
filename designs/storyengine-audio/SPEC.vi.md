# Plugin C — StoryEngine Audio: thiết kế hiện hành

Ngày 16/11/2026, cập nhật ngày 19/11/2026. **C 0.2.0 có luồng chạy đầu cuối,**
đã kiểm trên mẫu ngắn. Quyết định mới nhất
của người dùng thay thế đề xuất nhiều giọng và chạy B/C song song trước đó.
Bản đặc tả trước được giữ trong `reports/audio-single-voice-20261116/before/`.

## 1. Phân vai và trình tự

| Plugin | Sở hữu |
|---|---|
| A — Novel | Truyện, canon, intro/body/outro và revision bàn giao |
| B — Visual | Hồ sơ/ảnh nhân vật, ảnh cảnh và mapping về nguồn A |
| C — Audio | Một giọng TTS mặc định, timeline thực, phụ đề và nhạc riêng |
| D — Video | Đồng bộ hình B và audio/timing C; engine video cũ thuộc D legacy |

Đầu ra cập nhật ngày 19/11/2026 gồm **một audio kể truyện hoàn chỉnh, SRT của
audio kể truyện và một hoặc nhiều file nhạc riêng**. A viết tiếng động cần nghe
vào lời truyện. C đọc và căn phụ đề cho các từ đó như phần lời còn lại.
Ưu tiên nhánh giọng kể/SRT trước. Chi tiết tại
[NARRATION_AND_SUBTITLES.vi.md](NARRATION_AND_SUBTITLES.vi.md).

Luồng tích hợp là **biên tập dấu câu và nhịp văn nói → MCP TTS Ngọc Huyền Best
cùng timestamp ONNX → ánh xạ sang chữ A → SRT và timing**. Agent chỉ sửa lớp
render-text theo ngữ cảnh. Code kiểm cấu trúc và mapping. MCP STT 0.2 dùng
cho đoạn nghi đọc sai, thiếu, lặp hoặc chưa căn được, đã thử từ ngày 17/11.
C phối theo nguồn thời gian TTS. Chi tiết nhánh đối chiếu STT ở
[STT_MCP_INTEGRATION.vi.md](STT_MCP_INTEGRATION.vi.md).

**A → B → C chạy tuần tự trong một lượt.** Luồng đầy đủ: A hoàn tất → Gemini
hoặc Claude thẩm định → biên tập sản phẩm A thành revision mới → B hoàn tất → C
thực hiện phần âm thanh được giao → D khi có tích hợp và thuộc phạm vi nhiệm vụ.
B/C cùng dùng bản A đã chốt, không dùng kết quả PASS của A thay thẩm định ngoài.
Không tự khởi động công đoạn chưa được giao.

Không chạy C trên CPU để chồng với MOSS. Khi tới C, dùng lifecycle khởi động bình
thường của MCP TTS, không truyền `--device` hoặc `--voice` để tự đổi mặc định.
Kết thúc tác vụ B trước; nếu cần giải phóng backend do lượt đó khởi động thì dùng
lệnh chính thức khi đã xác minh không còn tác vụ. Không dừng dịch vụ của lượt khác.
Khả năng A độc lập nhiều kênh đã được duyệt không biến B/C cùng lượt thành song song.

## 2. Một giọng, kế thừa toàn bộ mặc định MCP

- Ngày 19/11/2026 người dùng chốt **Ngọc Huyền Best (ONNX) là giọng duy nhất**
  sau khi [nghe so sánh A/B](../../reports/audio-c-voice-ab-20261119-7cd00c46/nghe-so-sanh.html).
  Kiểm mặc định và kết quả MCP khớp đúng tên giọng. Các mẫu dấu câu vẫn là lớp
  thử riêng, không tự áp dụng biến đổi lên bản A production.
- Một giọng đọc xuyên suốt lời kể, đối thoại, độc thoại, hệ thống và tiêu đề có
  trong script A. Không cast nhân vật, không đổi preset theo tuổi hoặc cảm xúc.
- **Bỏ trường `voice` và bật `timestamps: true` khi gọi TTS**. Ghi
  `get_status` và giọng thực trả về vào receipt. Nếu mặc định đổi giữa lượt thì
  checkpoint và ghi khác biệt; không âm thầm trộn hai cấu hình hoặc tự đổi lại MCP.
- Giữ nguyên cấu hình MCP: model, thiết bị, speed, pitch, DSP và định dạng output.
  Không coi việc đặt speed=1 hoặc pitch=0 là trở về mặc định.
- Giữ nguyên byte MP3 MCP trả về và SHA256. Bản nghe nền tảng phát trực tiếp MP3
  này, không chuyển WAV/cân âm lượng/cắt ghép để gọi là bản gốc.
- Không thêm pitch/speed, EQ, compression, de-ess, limiter, loudnorm hoặc xử lý
  khác trên lời đọc. Không time-stretch để vừa số phút mục tiêu.
- Mặc định gửi từng khúc ngắn, gồm vài câu liền ý trong cùng đoạn văn. Có
  chế độ một clip mỗi câu. Điểm chia là ranh giới câu hoặc đoạn văn.
  `storyengine-narrate` lưu thứ tự và phạm vi nguồn, giữ clip đã xác minh
  trên lần chạy lại và ghép theo số sample thực.
- Không chèn chỉ dẫn diễn xuất, SSML hoặc tag cảm xúc chưa được hỗ trợ vào lời
  đọc. Không tự viết lại truyện hoặc thay tên riêng để chữa phát âm. Thử nghiệm
  dấu câu gợi cảm xúc là lớp văn bản dẫn xuất riêng theo mục2.1, không sửa bản A.

Trạng thái MCP kiểm ngày 19/11/2026 báo Ngọc Huyền Best chạy ONNX Nhóm B trên
CPU, preset A2, tốc độ 1.0×, pitch +1.5 semitone, gain yêu cầu +10 dB, trần
đỉnh −3 dBFS và MP3 mono 48 kHz/320 kbps. MCP quản lý các thông số này.
C đọc trạng thái thực và giữ cùng cấu hình trong một sản phẩm.

### 2.1. Phản hồi nghe: ưu tiên dấu câu tạo nhịp

Ngày17/11/2026 người dùng nhận xét: **“Nhận xét là thêm dấu câu cảm xúc thì dễ
nghe hơn hẳn...”** về mẫu `03_emotional` trong phép thử ba bản cùng110 chữ.
Đây là phản hồi nghe của người dùng; Codex chưa tự nghe/chấm, mẫu ngắn chưa đủ
chứng minh mọi đoạn truyện đều được cải thiện hoặc tách hết biến thiên sinh.

Hướng thiết kế ưu tiên cho C là biên tập dấu câu trước TTS theo ý nghĩa cảnh:

- Dấu phẩy/chấm phân nhịp ý và điểm kết; hai chấm làm rõ lời dẫn khi phù hợp.
- Chấm lửng dành cho chờ đợi, do dự hoặc khoảnh khắc hé lộ; chấm than dùng cho
  lời cảnh báo, khẩn cấp hoặc bộc phát đúng nội dung. Không rải lên mọi câu,
  không chuyển toàn bộ dấu chấm thành chấm lửng hoặc dùng chuỗi ký tự để ép hét.
- Opening có thể nhấn nhịp mạnh hơn; đoạn gia đình, hồi tưởng và phần kể dài
  giữ nhịp tự nhiên theo nội dung. Không ép toàn truyện dùng một kiểu diễn cảm.
- AI biên tập chịu trách nhiệm vị trí dấu câu và ý nghĩa; code kiểm chữ/thứ tự/
  hash/mapping. Không dùng một regex thay dấu hàng loạt để chấm nội dung.

Hợp đồng dự kiến khi triển khai: giữ snapshot A và source hash bất biến; xuất
`tts_render_text` riêng, lưu render hash, danh sách sửa dấu và liên kết spans
render → nguồn A. Giữ nguyên từ, thứ tự từ, tên riêng, số và nội dung. Không
được biến câu hỏi thành khẳng định, đổi quan hệ lời thoại hoặc thêm thông tin.
Render offsets khác source offsets phải ghi riêng, không dùng lẫn cho B/D.
Receipt TTS giữ đúng văn bản thực gửi và cả source/render hash. Dùng render-text
không thay thế canon hoặc revision A mà B đã nhận.

Giọng duy nhất là Ngọc Huyền Best. Toàn bộ thiết lập MCP và MP3 gốc được giữ nguyên.
Lớp render-text áp dụng cho từng project C theo hướng dẫn trên.
Trước phát hành, thử đoạn dài có kể chuyện/đối thoại/cảm xúc nhẹ/căng thẳng để
kiểm độ rõ, nhịp và hiện tượng ngắt vụn; không suy mức cải thiện từ duration.

## 3. Nguồn A và hợp đồng dữ liệu

C nhập `full_novel_audio.txt`, audio manifest, canon/handoff và revision đã chốt.
Kiểm hash, Unicode offsets `[start,end)`, thứ tự và độ phủ nguồn; giữ snapshot
bất biến. Intro/body/outro đọc đúng một lần, không ghép lại câu nối đã có trong A.
Bản gốc A và revision biên tập được giữ riêng cùng changelog/findings.

**Speaker map không cần cho C một giọng.** Hướng A đánh dấu canonical speaker ID
là mở rộng để sau, chưa triển khai ở A4.9.1; không yêu cầu sửa A trước khi làm C.
C không gọi thêm model để đoán người nói nếu kết quả vẫn dùng một giọng. Sidecar
nào đã có và thực sự được dùng phải cùng revision/hash/offset, không tái dùng map
cũ sau khi sửa TXT. Metadata diễn xuất nếu có chỉ là metadata, không phải lời đọc.

Dữ liệu dự kiến: source snapshot; plan theo chương/cảnh; intent/result receipts;
MP3 TTS gốc; timing thực; stems nhạc; manifest và HTML kiểm tra.
Định dạng mix/master phục vụ D là phần phải triển khai/kiểm chứng sau, không
khẳng định D legacy0.7.1 hiện đã nhận được hợp đồng này.

### 3.1. Nguồn TTS và đồng bộ với ảnh B

**A sở hữu lời đọc; B cung cấp liên kết ảnh về đúng lời đọc đó.** Mẫu TTS hiện
tại lấy từ A. Khi chạy C sau B, đọc đúng revision A đã chốt mà B sử dụng. Có thể
nhập bản A bất biến B đã ghim ở `source.txt` cùng metadata A đã kiểm; vị trí file
ở project B không biến nó thành nội dung do B sáng tác. Kiểm hash/revision với
manifest/snapshot B trước khi tạo tiếng, không tự chọn bản A mới khác ảnh đã có.

Không nối các trường `frames[].narration` để tạo toàn truyện: hai ảnh có thể cùng
trích một câu, và một ảnh có thể phủ nhiều câu. Bản đọc vẫn là một luồng A duy
nhất, đúng thứ tự, đủ intro/body/outro; số ảnh không quyết định số lần đọc câu.

Hợp đồng chung dự kiến:

- Danh sách đơn vị nguồn cố định gắn với source hash/revision của A, có ID và
  Unicode offsets trên bản A đó. B hiện tạo source_units từ snapshot; C cần nhận
  cùng bảng đã ghim hoặc tái hiện đúng thuật toán/phiên bản trên nguyên văn A.
  Không gán ID mới bằng cách chia câu trên render-text sau chỉnh dấu.
- B giữ ảnh/shot → phạm vi ID nguồn và mốc ý đang được minh họa. C giữ đoạn
  render-text → phạm vi nguồn gốc, cùng các thay đổi dấu câu. Các quan hệ này có
  thể nhiều-một hoặc một-nhiều, không ép mỗi câu thành một ảnh hoặc một TTS call.
- C tạo TTS theo đoạn liên tục để giữ nhịp. Sau đó cần căn văn bản đã biết với
  audio thực để lấy mốc câu/ý; khoảng bắt đầu/kết thúc clip được đo bằng sample
  count, mốc bên trong clip phải phân biệt đã căn và còn ước lượng. Căn mốc không
  sửa lời A, không kéo giãn giọng hoặc tạo transcript mới làm nguồn chuẩn.
- D ghép ảnh qua cùng ID/spans nguồn và mốc C; hình đổi theo thời điểm lời đọc,
  không lấy tổng thời lượng chia đều số ảnh. Nhạc dùng cùng mốc sự kiện.
  Khoảng nghỉ giữ hình phù hợp; thêm nghỉ chuyển chương phải cập nhật toàn tuyến.
- Nhiều ảnh của cùng một câu cần mốc ý/từ đã căn để cắt đúng lúc. Nếu chỉ có thời
  gian cả câu, phân chia trong câu vẫn là nội suy, không báo chính xác từng từ.
- Tạo lại TTS hoặc đổi render-text làm thay đổi thời gian: giữ ảnh gốc, xuất
  revision timing/mix/video mới; không dùng lại timestamp cũ như thể còn khớp.

Rủi ro đã tái hiện ngày17/11/2026 bằng chính hàm source_units hiện có của B:
đoạn thử nguyên mẫu có10 đơn vị nguồn, bản thêm dấu câu cảm xúc có14 nếu chia
lại. Đơn vị đầu cũng đổi từ cả câu sang “Cha Lâm Huyền...”. Dùng số thứ tự mới
để ghép ảnh cũ sẽ sai dù toàn bộ từ/nghĩa vẫn giữ nguyên. Bảng nguồn gốc phải
được giữ độc lập với dấu câu diễn cảm trong render-text.

Trạng thái hiện tại: B có hash nguồn, ranges/character offsets, clips và cơ chế
nhập source-unit JSON/SRT/VTT timing; khi chưa nhập thì thời gian là ước tính.
Mốc do B ước tính cần phân biệt với mốc từng tiếng từ MCP TTS. C 0.2.0
xuất mapping mốc thật cho từng phạm vi A, cùng mốc chương và cue nhạc theo
sample. Importer C → D thuộc công đoạn dựng video và vẫn cần triển khai.

## 4. Cách gọi MCP đã xác minh

Tài liệu: `D:/Develop/MCP/tts/README.md`. Khởi động từ Windows bằng
`tts-mcp.cmd start` không cờ đổi thiết bị/giọng. `start` mặc định auto ưu tiên
CUDA; không tự chọn CPU khi có lỗi. Nếu server đang chạy, giữ cấu hình hiện có.

Endpoint Windows `http://127.0.0.1:8779/mcp`; Docker gọi
`http://host.docker.internal:8779/mcp` với Host header mà server chấp nhận.
Công cụ có `get_status`, `list_voices`, `generate_speech`, `generate_speech_batch`.
Danh sách giọng chỉ để tra cứu, không phải một bước cast bắt buộc.

Ví dụ một request theo thiết kế mới:

```json
{
  "text": "Văn bản nguyên vẹn của phạm vi A đã chọn.",
  "id": "project_revision_segment_001",
  "overwrite": false,
  "include_audio": true
}
```

Không có `voice`, speed, pitch, device hay style. ID cần theo quy tắc MCP
ASCII1–64 ký tự, không dùng ví dụ chung này làm ID cho mọi project. Batch nếu dùng
cũng bỏ `voice`, giữ thứ tự items và kiểm từng item; lỗi một phần không coi cả
batch thành công. File lớn vượt giới hạn inline vẫn lưu ở server: lấy file gốc
qua đường dẫn/resource được phép, không xem thiếu AudioContent là đã thất bại
inference rồi gọi lại. Không chỉnh cấu hình hoặc source MCP trong lượt sản xuất.

## 5. Quy trình và phục hồi dự kiến

Từ 21/11/2026, lượt C mới dùng một lượt Luna cho kế hoạch nền chill và các
gợi ý dấu câu ở intro. Chặng nhạc bắt đầu ở ID chương và được căn vào timing
thật sau TTS. Phần thân truyện dùng dấu câu của A. Khi phối lại
`-RemixFrom`, C dùng lại WAV giọng, SRT và timing của bản hoàn tất cùng revision.
Quy trình theo cửa sổ bên dưới tiếp tục áp dụng khi resume checkpoint cũ.

Tuyến điều phối C do người dùng chốt là **ProxyPal / `gpt-6-luna` /
effort `max`**. Dùng cho biên tập dấu câu và lập kế hoạch nhạc. TTS Ngọc Huyền
Best, sinh nhạc Medium, xuất SRT và phối âm chạy qua model local hoặc code
theo từng bước. Launcher Windows điều phối các bước, mở Codex CLI trong đúng
Docker cô lập cho từng tác vụ Luna, và giữ kết quả từng cửa sổ để resume.

1. Xác minh B đã kết thúc; nhập snapshot A cùng revision với B và ghi baseline.
2. Đọc trạng thái MCP; kế thừa mặc định, kiểm không chạy trùng và ghi tham số thực.
3. Lập các đoạn TTS liên tục và plan nền theo cảnh/chương. Khi triển khai hướng
   dấu câu đã được người dùng ưu tiên, tạo render-text dẫn xuất theo mục2.1 và
   giữ mapping về A; gộp công việc theo phạm vi cảnh/chương. Tác vụ agent nhận
   nguồn đúng phạm vi, schema đầy đủ, ví dụ và hướng dẫn điền; không một LLM
   request cho mỗi câu chỉ để tách người nói hoặc thêm một dấu câu.
4. Lưu intent trước dispatch, task hash/source spans và ID output; sau ACK lưu
   result, đường dẫn, hash MP3, giọng thực, thời gian model/client và lỗi.
5. Đo sample count/duration từ decode chỉ để kiểm tra; không thay file MP3 gốc.
   Timing nội bộ từng câu nếu chưa align phải ghi ước lượng.
6. Dựng timeline với nghỉ chuyển cảnh/chương ngoài clip khi cần; không cắt âm
   tiết, không nhân đôi khoảng nghỉ đã có, không sửa tốc độ giọng.
7. Khi triển khai nhạc nền, thêm stem riêng theo timing thật và kiểm độ rõ lời.
8. Xuất receipt/completeness, manifest và HTML: có MP3 gốc, nguồn nguyên văn,
   tham số thực và bản phối riêng nếu có. Dùng bản mix đã chốt cho D sau tích hợp.

MCP hiện chưa có durable claim/get_generation như Image MCP. Mất ACK cần đối
chiếu ID, file output/resource và bằng chứng tiến trình; không blind retry khi
request có thể vẫn đang sinh. Không reset checkpoint hoặc ghi đè output cũ.
Đề xuất request lookup bền vững là backlog, chưa triển khai ở MCP trong lượt này.

Client không đặt deadline lên request TTS đang chạy. MCP hiện còn readiness
180s và timeout subprocess DSP600s theo mã hiện có: giữ và báo đúng, không tuyên
bố mọi lớp đều không timeout. Không sửa các giá trị đó để xử lý phản hồi âm sắc.

## 6. Nhạc nền và tiếng động trong lời kể

Ngày 19/11/2026, người dùng chọn **Stable Audio 3 Medium qua ComfyUI CUDA** cho
nhạc nền. Phối với mốc 12 dB RMS dưới lời kể khi có lời và crossfade
equal-power 4 giây giữa các chặng. Xem [thiết kế nhạc](MUSIC_AND_SFX.vi.md).

Từ 21/11/2026, lượt mới chọn nền nhạc cụ chill theo các chặng lớn, tối đa 10
asset và có thể dùng lại theo sắc thái. Mốc mới là 16 dB RMS dưới lời, trần
-28 dBFS RMS, crossfade tối đa 10 giây giữa chặng và 6 giây khi nối vòng.
Các mức và fade chỉ áp dụng trên nền, với gain giọng 1.0.

Chính sách phân nhạc theo thể loại tiếp nối các thông số trên và thay mốc
chênh RMS bằng 18 dB. Piano là nhạc cụ chính. Lượt Luna chọn màu phụ theo
thể loại và các điểm rơi theo trích đoạn. Code tạo nhịp intro, đặt vùng nhạc
cao trào ngắn theo điểm neo có timestamp, trở về nền dẫn truyện và giảm
2.5 dB quanh 1.5 kHz trên nhạc trước khi phối. Cố định trần 10 asset,
preview ghi cue và receipt giữ đầy đủ prompt. Các bản đã chốt chạy lại theo
chính sách ghi lúc khởi tạo.

### Lập nhạc theo mạch truyện dài

1. C nhập đúng bản A đã chốt, thứ tự intro/chương/outro và các phạm vi nguồn
   từ audio manifest. Chuẩn bị mã cho câu hoặc cụm lời theo phạm vi nguồn
   bất biến. Nếu đọc dữ liệu cảnh của B thì dùng làm gợi ý ngữ cảnh và đối
   chiếu cùng revision/hash. Ranh giới đổi ảnh và đổi phụ đề có thể khác
   ranh giới đổi nhạc.
2. Luna lập cung cảm xúc chung từ tóm tắt từng chương, các bước ngoặt và kết
   cục. Chọn màu nhạc cụ và chủ đề giai điệu có thể quay lại khi câu chuyện
   gặp lại nhân vật hoặc tình cảm tương ứng.
3. Luna đọc lời gốc theo chương hoặc cụm cảnh, kèm đoạn nối với phần trước và
   sau. Mỗi chặng nhạc cần có mã và phạm vi bắt đầu/kết thúc trong A, lý do
   đổi hoặc giữ nhạc, cảm xúc và cường độ đi từ đâu đến đâu. Kế hoạch chọn
   sinh mới, sử dụng chủ đề có sẵn/biến tấu, giữ cue trước hoặc để lặng. Khi
   sinh mới, prompt nêu nhạc cụ, nhịp, chuyển động giai điệu và phần kết để
   nối bài; đoạn căng thẳng do ý nghĩa và hành động của cảnh quyết định.
4. Code kiểm ID, thứ tự, phạm vi và nguồn của các cue. Sau TTS, đối chiếu
   phạm vi nguồn với `subtitle_timing.json` để lấy mốc nói thật. Một mốc
   chưa ánh xạ được sẽ được ghi để đối chiếu, không tự đổi sang số giây ước
   lượng hay dựa vào thời gian phụ đề được giữ thêm trên màn hình.
5. Medium sinh hoặc dùng tài sản phù hợp với thời lượng đã đo. Chặng dài
   có thể nối nhiều phần có chung chủ đề và nhạc cụ, phát triển dần theo
   tình tiết. Chỉ đổi khi cảm xúc, mức căng hoặc điểm nhìn thay đổi đáng kể.
   Một câu đối thoại ngắn có thể giữ nền đang chạy hoặc hạ nền để nghe rõ.
   Bản bàn giao ghi cue, mốc, nhạc đã dùng và prompt thực gửi cho mỗi asset.

Ví dụ, khi nhân vật nghe tin cha bị bắt, Luna có thể giữ nền gia đình lúc
mọi người ăn cơm, mở nền căng thẳng tại câu tin dữ, rồi để nhạc lặng ở câu
người mẹ quyết định đi tìm. Nếu cảnh sau vẫn là cuộc tìm kiếm, tiếp tục
phát triển cùng nhạc chủ đề. Khi cha được tìm thấy, có thể đưa chủ đề gia
đình trở lại bằng biến tấu nhẹ hơn. Các quyết định này do Luna gắn vào
câu trong A, còn giờ, phút và giây được C đo từ audio thật.

Quyết định 19/11/2026 bỏ lớp SFX riêng. C nhận tiếng động từ bản A đã chốt,
giữ từ tượng thanh trong audio và SRT, ví dụ “Ting!” khi Hệ Thống lên tiếng.
Các mẫu SFX từ prototype được lưu cùng hồ sơ thử nghiệm.

Nhạc có lớp riêng, giữ nguyên cấu hình TTS. Thư viện lưu
nguồn/model/license/seed/revision và hash; tái sử dụng có chọn lọc theo cảnh.

Nền không lời, tiết chế, đổi theo cảm xúc và chuyển cảnh; có thể dùng im lặng.
Giải mã lời đọc ở sample rate gốc và cộng stem nhạc vào PCM giọng ở gain 1.0.
Với bản stereo, nhân kênh mono của giọng sang hai kênh ở cùng biên độ. Chỉ
resample nhạc để khớp rate. Fade, crossfade, ducking và hạ đỉnh chỉ trên nhạc.
Nếu tổng có nguy cơ clipping, giảm lớp nhạc. Stem lời và MP3 gốc được lưu riêng.

Bản mix là sản phẩm dẫn xuất. Xuất master lossless cho D, giữ bản MP3 MCP
nguyên vẹn để nghe đối chiếu. Không thêm loudnorm, compressor, limiter, EQ
hay đổi tốc độ/cao độ sau khi phối. Kiểm clip đỉnh và xác nhận phần giọng trong
master bằng PCM nguồn trong sai số lượng tử của định dạng xuất.

SA3 Small INT8 đã cài/đo riêng trong lượt thử mới; các ứng viên khác trong báo
cáo cũ chưa được thử. Điều kiện thương mại và chất lượng nghe còn cần đánh giá;
không cài vào venv TTS/Image. Không hứa một model hoặc intro sẽ đảm bảo bật kiếm
tiền YouTube.

## 7. QC và bàn giao

Code kiểm decode, mẫu hữu hạn, clipping/silence bất thường, hash, ID, source
coverage và timeline. Đo chất lượng kỹ thuật không chứng minh nghe rõ/hay.
Người/AI kiểm nghe phát âm, lặp/nuốt chữ, âm sắc, nhịp và nền có che tiếng không.
Không dùng đạt LUFS để kết luận âm thanh đạt chất lượng nghệ thuật.

Thử trước có dùng CPU ép, nhiều preset, ghép đoạn và loudnorm ở bản nghe. Giữ
chúng như lịch sử thử nghiệm đã bị bác bỏ, không dùng làm đường mặc định. Hiện
chưa đủ bằng chứng xác định thao tác nào gây lỗi mà người dùng nghe thấy.
SDK chuẩn hóa một số câu ngắn có dấu hỏi/cảm thán thành dấu chấm đã được tái hiện;
ảnh hưởng âm thanh chưa được kết luận. Không tự vá SDK/MCP theo giả thuyết đó.

D sau tích hợp cần source hash/revision chung B/C và timing thật; không dùng
estimated seconds của B như số đo audio. Mốc sample/clip đã đo được phân biệt
với word timestamps chưa align. Giữ toàn văn, không báo COMPLETE khi thiếu lời.

## 8. Thứ tự triển khai

1. Bản nghe nền tảng: một giọng mặc định, nguyên văn A, MP3 gốc không hậu xử lý.
2. C runtime riêng: receipt/checkpoint, vận chuyển file lớn, timeline và HTML.
3. Thử đoạn dài rồi30phút để đánh giá phát âm/nhịp và thời gian thực.
4. Kiểm chất lượng nhạc nền từ backend đã chọn và đo tài nguyên.
5. Phối stems không thay giọng, so với bản gốc; thêm importer vào D và kiểm chung.
6. Đo toàn tuyến3giờ với A → B → C tuần tự, ghi time/token từng bước/provider.

Mục tiêu3giờ video trong6giờ pipeline là mục tiêu đo, không suy từ mẫu vài giây.
Không bỏ chữ hoặc tăng tốc MCP để đạt số phút. C 0.2.0 đã chạy mẫu đầu cuối;
đổi tài liệu không được báo thành đã triển khai engine hoặc cơ chế tự phục hồi.
