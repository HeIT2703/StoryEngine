# StoryEngine Audio — Plugin C 0.2.1

Plugin C nhập bản xuất A đã chốt. Codex CLI Linux 0.166.0 dùng GPT-6 Luna
`max` qua ProxyPal để biên tập dấu câu và chỉ đạo nhạc. Windows dùng Ngọc
Huyền Best qua MCP cho lời kể và timestamp, Stable Audio 3 Medium qua
ComfyUI CUDA cho nhạc. Bộ phối ghi theo khối 30 giây và giữ gain giọng 1.0.
Lượt mới tách khối phụ đề ở chỗ kết câu thoại và chuyển đoạn. Chính sách nền
chill dùng một lượt Luna với outline và các trích đoạn. Luna chọn các chặng
nhạc theo ID chương và có thể gợi ý dấu câu ở intro. C giữ lời và dấu câu bản
A ở thân truyện. Những checkpoint cũ tiếp tục theo chính sách đã ghim.

Nhạc nền theo thể loại dùng tối đa 10 asset cho một truyện. Luna nhận thể
loại từ project A khi có, tóm tắt chương và các trích đoạn hiện hành để chọn
màu nhạc. Piano làm chính, với một màu phụ như đàn tranh mềm cho cổ phong
hoặc synth nhẹ cho khoa huyễn. Bảng nhạc piano không dùng guitar.

Engine thêm nhịp mở đầu và hạ về nền đọc ở ranh giới intro đã đo từ lời kể.
Luna chọn các thay đổi lớn và có thể gắn cao trào ngắn vào một mốc giữa
chương. C căn mốc từ timestamp TTS rồi đưa nhạc trở về nền sau cao trào.
C nối vòng bằng fade 6 giây; đổi chặng bằng fade tối đa 10 giây, ngắn hơn
ở đoạn nhích nhịp. Bộ phối lấy mốc nền thấp hơn giọng 18 dB RMS, trần
nền -28 dBFS RMS và giảm 2.5 dB quanh 1.5 kHz trên track nhạc. Đầu ra tiếp
tục dùng Stable Audio 3 Medium CUDA và lưu prompt thật trong receipt.

### Bộ nhạc piano hiện hành

Lượt mới dùng tám vai trò từ tài liệu duyệt nhạc: hook 98 BPM, nền kể 92,
phiêu 88, tôn giọng 85, đẩy nhịp 102, bí ẩn 86, cao trào 94 và outro 82.
Hai vai trò dự phòng dành cho chất vui hoặc buồn đặc biệt. BPM và tông là
mục tiêu prompt. C sinh bốn seed tuần tự cho mỗi vai trò được dùng, giữ
các phương án cùng receipt và chọn theo mức quá ngưỡng, độ ổn định,
độ im và tín hiệu nhịp. Chất lượng cảm nhận được duyệt bằng mẫu nghe.
Checkpoint Medium hiện tại dùng 8 bước và CFG 1. Các điều cấm đi vào
prompt sinh vì preset này không vận hành negative CFG riêng.

V5 cắt dưới 45 Hz và giảm 2,5 dB quanh 1,5 kHz chỉ trên nền. Mốc nền thấp
hơn lời 20 dB RMS. Cue cao trào giảm thêm 2,5 dB ở phần giữa. Nhạc intro
tan trước tiêu đề chương nhận diện được, rồi nền xuất hiện khi vào lời kể.
Nối vòng equal power 1,25 giây, dùng mốc nhịp ước tính nếu tín hiệu đủ rõ.
Trang `delivery/music-review.html` có giọng trần và mẫu ghép từng track
ở mốc nền thấp hơn lời 24 dB để nghe trên loa điện thoại và tai nghe.
Các mẫu nghe có đệm 0,5 giây. Master giữ sample count của lời và timeline ảnh.
Trang ghi trạng thái chờ nghe duyệt trước khi đưa track vào kho dùng chung.

## Chạy toàn Plugin C

Chạy launcher từ PowerShell trên Windows. ProxyPal, Docker image/volume đã
chốt và hai môi trường local phải sẵn sàng. Launcher nạp khóa qua env file
có sẵn. Các lượt Codex chỉ đọc phần workspace được gắn trong Docker.

```powershell
& '.\storyengine-audio\Run-StoryEngineAudio.ps1' `
    -Workspace 'D:\My Job\Youtube\New_2\codex-novel\Kenh-A' `
    -AOutput '<thư mục output của A đã chốt>' `
    -BProject '<project B đã hoàn tất từ cùng bản A>' `
    -Project '<thư mục riêng của lượt C>'
```

Nguồn A gồm `full_novel_audio.txt` và `audio_manifest.json`. Khi đưa
`-BProject`, C kiểm trạng thái hoàn tất, hash và revision đã nhập của B.
Chỉ dùng launcher sau khi bản A qua thẩm định và hoàn tất biên tập.

- `delivery/master.wav` là bản phối, `delivery/music.wav` là stem nhạc.
- `voice/audio/` có WAV giọng kể, SRT và mốc thời gian từ MCP TTS.
- `delivery/timeline.json` giữ mốc chương và nhạc theo sample, kèm nguồn,
  hash và đường dẫn các track. `delivery/preview.html` có trình nghe và cue nhạc.
- `status.json` ghi công đoạn hiện tại. `progress.jsonl` giữ lịch sử công
  đoạn. `codex/` có request, event JSONL và receipt usage từng lần gọi.
- Chạy lại cùng lệnh để tiếp tục. Engine xác minh nguồn, kết quả Luna, clip,
  nhạc và các file đầu ra đã có. Để đổi nguồn hoặc cách chia clip, tạo thư
  mục C mới.

Lượt mẫu đầu cuối đã chạy đủ Docker, MCP TTS, Medium CUDA và bản phối.
[Prompt bàn giao Luna](../reports/audio-c-release-20261119/RUN_C_LUNA.vi.txt).

### Chỉ đổi nhạc của bản C đã hoàn tất

Thêm `-RemixFrom '<thư mục C gốc>'` và chọn `-Project` là thư mục mới.
Launcher kiểm revision nguồn và hash của WAV giọng cùng SRT theo tệp mốc lời.
Bản phối mới tham chiếu các file lời đọc đã có, vì vậy cần giữ thư mục gốc
cùng cấu trúc đường dẫn khi chuyển cả project. Timeline ảnh vẫn dùng các
mốc lời cũ. Lệnh phối lại chạy direction, sinh nhạc và mix, rồi xuất preview
và master riêng cho revision đó.

## Prototype trước bản 0.2.0

Prototype nhạc nền/SFX trước đó đã thử trên narration có sẵn dài 4 phút 54 giây.
Các mẫu lịch sử giữ giọng và cấu hình MCP đã ghi trong receipt.

Quyết định 19/11/2026 bỏ track SFX khỏi phạm vi C. Phần sinh và phối SFX
dưới đây phục vụ tái lập các mẫu cũ. Hướng hiện hành ở
[đặc tả C](../designs/storyengine-audio/SPEC.vi.md).

Giọng dùng cho C là **Ngọc Huyền Best (ONNX)**, đã chốt sau khi nghe hai cảnh
có nhạc. Bản phối giữ gain giọng 1.0 và dùng lớp nhạc riêng để chỉnh mức.
[Mẫu A/B](../reports/audio-c-voice-ab-20261119-7cd00c46/nghe-so-sanh.html).

## Thành phần đã có

- `assets.py`: gọi tuần tự runtime Stable Audio3 LiteRT chính thức, lưu prompt/
  seed/phiên bản/hash, intent/result, thời gian/RAM và log. Tái sử dụng asset đã
  hoàn tất sau kiểm hash; giữ bằng chứng khi còn attempt chưa rõ, không blind retry.
- `source.py`: ghim đoạn nguồn A, kiểm nội dung/hash, ánh xạ offsets reference
  về A, kể cả bản trích CRLF so với A LF. Nội dung khác không được che bằng mapping.
- `score.py`: lấy mốc âm thanh từ word timing, resample **background** về rate
  giọng, nối vòng/chuyển nhạc, đặt SFX, duck lớp nền và giữ gain lời1.0.
- `background.py`: guard RMS/peak400ms chỉ trên nền, trần tương đối theo giọng
  và trần tuyệt đối, hold/lookahead/ramp liên tục. Không sửa sample giọng.
- Xuất các track riêng và bản phối dẫn xuất; giữ WAV/MP3 gốc. Căn SRT/STT vẫn
  có nhánh thử riêng ở mục phụ đề bên dưới.

Renderer của prototype dùng RAM cho toàn bộ stem. Luồng 0.2.0 dùng
`soundtrack.py` để ghi theo khối. Importer của D thuộc công đoạn riêng.

## Tạo giọng theo đoạn ngắn và xuất SRT

Trên Windows host, khởi động MCP TTS theo mặc định rồi chạy
`storyengine-narrate` từ môi trường có package C và extra `tts`. Entry point
đọc bản A đã chốt, gửi từng khúc ngắn theo thứ tự và xuất audio/SRT. Các clip
dùng giọng mặc định Ngọc Huyền Best và có timestamp. Có thể chạy lại cùng lệnh
để tái dùng các clip khớp kế hoạch đã lưu.

```powershell
storyengine-narrate --source '.\full_novel_audio.txt' --output '.\audio-c' `
    --protect 'Lâm Huyền'
```

Mặc định `--chunking short` giữ vài câu liền ý trong một clip. Chọn
`--chunking sentence` để chia mỗi câu một clip. Đầu ra đã ghép nằm trong
`audio/`. SRT ưu tiên khoảng nghỉ thực và có thể gộp chữ của các clip liền nhau.

### Xuất lại phụ đề từ các clip có sẵn

Giữ mỗi MP3 cạnh `<tên>.mp3.words.json`. Khi đã có các clip, gọi entry point
`storyengine-subtitles` từ môi trường đã cài package C. Cũng có thể gọi
`python -m storyengine_audio.subtitles` từ môi trường trỏ vào `src/`.

```powershell
storyengine-subtitles --source '.\full_novel_audio.txt' --output '.\audio-c' `
    --clips-file '.\clips.txt' --protect 'Lâm Huyền' --protect 'Đoàn Thị'
```

`clips.txt` là UTF-8, mỗi dòng một đường dẫn MP3 theo thứ tự phát. Đường dẫn
tương đối tính từ thư mục chứa danh sách. Có thể đưa các đường dẫn MP3 trực
tiếp ở cuối lệnh thay cho `--clips-file`. `--source` là bản lời đọc A đã chốt.
Lớp dấu câu TTS có thể khác, còn từ và thứ tự phải khớp với nguồn. `--protect`
giữ tên hoặc cụm quan trọng liền nhau khi chia cue hoặc xuống dòng.

Thư mục mới nhận `narration.srt`, WAV 48 kHz mono ghép theo sample và
`subtitle_timing.json` có hash, mốc chữ, offset clip và phạm vi nguồn của từng
cue. Một cue thường một hoặc hai dòng. C dùng nhịp nói, dấu câu và khoảng
nghỉ để chia, rồi dùng mốc ONNX cho thời gian. Dáng chữ và nội dung lấy từ A.
Với chữ đọc biến đổi như “20” thành “hai mươi”, cả cụm có chung phạm vi nguồn và
mốc nói. Nếu một đoạn thiếu mốc hoặc không ánh xạ được, CLI chỉ rõ clip đó để
đối chiếu và giữ nguyên MP3 đầu vào. Lệnh xuất phụ đề này đã chạy độc lập.
Nhánh giọng/SRT cũng có thể chạy riêng qua MCP TTS trên Windows.

## Runtime đang thử

[Stable Audio3 LiteRT chính thức](https://github.com/Stability-AI/stable-audio-3/tree/main/optimized/tflite):
Small-Music + Small-SFX INT8, chung T5Gemma và SAME-S decoder. Runtime riêng ở
`.runtime/stable-audio-3`, môi trường `.venv-audio`; không cài vào venv MCP TTS/
STT/Image. CPU8threads,8steps,CFG1.0. Weights4file tổng1,736,611,344bytes;
không tải Medium, encoder audio, fp32 tiers hoặc ACE-Step.

Giấy phép code upstream MIT; weights Stability AI Community License, encoder
text có Gemma Terms. Giữ LICENSE/NOTICE cùng artifact. Lượt nghe thử không thay
việc kiểm điều kiện thương mại/đăng ký khi phát hành. Không hứa bật kiếm tiền.

## Chạy lại / kiểm tra mẫu

Từ root StoryEngine:

```powershell
& '.\.venv-audio\Scripts\python.exe' -X utf8 '.\reports\audio-c-bgm-sfx-20261117\plan_assets.py'
& '.\.venv-audio\Scripts\python.exe' -X utf8 '.\reports\audio-c-bgm-sfx-20261117\compose_demo.py'
& '.\.venv-audio\Scripts\python.exe' -X utf8 '.\reports\audio-c-bgm-sfx-20261117\verify_outputs.py'
```

Run này đã xong: asset/comp hoàn tất được kiểm rồi reuse, không gọi model lại.
Đổi prompt/seed/model cần asset ID/revision mới; giữ output cũ. Thay input/timing/
recipe không cho phép ghi đè stem khác nội dung. Phần export dở có thể xác minh
và tái dùng file đúng khi dựng lại bằng cùng recipe.

HTML/SRT/stems nằm ở `reports/audio-c-bgm-sfx-20261117/`. Đầu ra:
`narration.wav` bản sao byte-identical; `music.wav` và `sfx.wav` đã đặt mốc/gain/
duck; `narration_music.wav`, `narration_music_sfx.wav`; SRT/VTT và timeline nguồn.
Khi dùng bản phối tổng không cộng thêm cùng stems lần nữa. Asset gốc trong assets/
giữ nguyên để đổi nền/biên tập mà không tạo tiếng lại.

16tests đã kiểm: source anchors, CRLF/LF, coverage, vòng lặp/offset, duck chỉ nền,
chống overload mà không đổi gain lời, bảo toàn file và resume stem. Không dùng
test code để chấm nhạc hay/cảm xúc/đúng loại nhạc cụ. Những việc đó cần nghe.

## Phản hồi nhạc và revision18/11

Người dùng nhận xét nhạc bản đầu chưa hợp, lặp, đơn điệu, thiếu cảm xúc và diễn
tiến. Revision mới ở `reports/audio-c-music-revision-20261118/`:5 nhạc riêng dài
48–82s, mỗi file dùng một lần theo5 chặng của truyện. Giữ nguyên giọng/SFX/SRT
để so riêng nhạc. Prompt ưu tiên chủ đề giai điệu, nhạc cụ dẫn/đáp, hòa âm và
phát triển câu nhạc; không mặc định cả truyện là ambient ngân dài.

`render_music` thêm `playback="once"`, `transition_seconds` và
`transition_curve="equal_power"`. Mode once kiểm asset đủ dài cho toàn đoạn+
crossfade, không âm thầm loop hoặc kéo giọng để bù thiếu. Mặc định loop cũ được
giữ cho khả năng tương thích; director phải chọn chế độ theo mục tiêu nghe.
Không coi không lặp file là bằng chứng model không lặp motif âm nhạc.

Làm rõ tiếp18/11: nhẹ hơn là âm lượng nhỏ hơn. Thư viện thử6 sắc thái chill/
buồn/vui/sôi động/kịch tính/kinh dị ở `reports/audio-c-mood-palette-20261118/`.
Mỗi mẫu40s,6 generations mất47.72s, không tải model mới. Bản nghe cuối ở
`listening/`, cùng39.32s giọng để so mức nền; không phải trình tự cảnh sản xuất.
`background.protect_narration` giảm lớp nền theo RMS/peak400ms, kiểm biên độ
trước xuất. Mẫu20ms đã bị loại vì theo hơi thở quá sát và làm nhạc quá nhỏ.
Tổng hợp tài nguyên, receipt và HTML của lượt thử nằm cùng report.
