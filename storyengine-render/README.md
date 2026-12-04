# StoryEngine Video 1.2.0 · Plugin D

D nhận thư mục Plugin B, `visual-timeline.json` đã căn B/C và thư mục
`delivery` của bản C được chọn. D đối chiếu SHA-256 và mốc lời, dựng ảnh
trên lưới 24 khung hình/giây, rồi ghép master C. Đầu ra gồm MP4 1920×1080
SDR BT.709, H.264, AAC stereo 48 kHz, SRT, mốc chương, trang xem và receipt.
StoryEngine Video 0.7.1 thuộc kho lịch sử.

## Chạy trên Windows

Cần `ffmpeg` và `ffprobe` trong PATH, FFmpeg có libass và một bộ mã hóa H.264.
Khởi tạo Python 3.11 cho host một lần ở root StoryEngine.

```powershell
py -3.11 -m venv .runtime/render-d/.venv
& '.\.runtime\render-d\.venv\Scripts\python.exe' -m pip install ./storyengine-render
```

Dùng launcher `Run-StoryEngineRender.ps1` với các tham số dưới đây.

| Tham số | Dữ liệu |
| --- | --- |
| `-BProject` | Thư mục B đã hoàn tất |
| `-CDelivery` | Thư mục chứa master WAV và timeline của C |
| `-Alignment` | Tệp `visual-timeline.json` tương ứng |
| `-Project` | Thư mục riêng của D |
| `-Brand`, `-Logo` | Tiêu đề hoặc logo PNG do kênh cung cấp |
| `-Watermark` | Chữ watermark một dòng. D luân chuyển trên viền hình |
| `-WatermarkPeriod` | Số giây giữa các vị trí neo. Mặc định 12 |
| `-EditStyle` | `cinematic` mặc định, hoặc `restrained` nếu cần tiết chế |
| `-EditGuide` | JSON ghi đè camera, chuyển cảnh và hiệu ứng theo shot. Ghim hash A và manifest B |
| `-NoChapterCards` | Tắt thẻ tên chương |
| `-Avatar intro` | Mẫu người kể hoạt hình trong intro. Các chế độ khác là `off` và `always` |
| `-Duration`, `-Start` | Dựng một trích đoạn theo giây. Bỏ `-Duration` để dựng hết |
| `-SoftOnly` | Xuất SRT rời và bản hình sạch phụ đề |
| `-SubtitleSize` | Cỡ chữ ASS trên khung 1080p. Mặc định 55 cho project mới, có thể đặt từ 44 đến 64 |
| `-Encoder auto` | Kiểm NVENC, dùng x264 khi NVENC không khả dụng |

Lặp lại đúng lệnh trên cùng thư mục để dùng lại các đoạn đã có checksum.
Đổi nguồn, phạm vi, logo hoặc cách dựng thì tạo thư mục D mới. Chunks
dùng số khung hình tuyệt đối, nên phép lia và chuyển cảnh tiếp tục qua
ranh giới ghi file. D có logo ở intro, thẻ tên chương và watermark di
chuyển theo biên trên, hai bên và phần dưới của hình. Hành trình nằm trên
vùng phụ đề và tránh vị trí avatar. D xuất cả SRT khi phụ đề đã được ghi vào hình.

## Chất lượng chuyển động

Camera tính vị trí và zoom số thực, nội suy bicubic từ ảnh gốc ở mỗi
khung hình. Đường cong của project mới giữ chuyển động nhẹ ở đầu và cuối
shot, kể cả phần chồng hình. D đọc gợi ý dựng B cho tiến, lùi, lia ngang,
lia dọc, lia chéo và mở khung. Ảnh cận cảnh hoặc có chữ dùng đường trôi
nhẹ. Shot dài có thêm chuyển động chậm để tránh cảm giác giữ khung.
Các project cũ tiếp tục dùng công thức đã lưu để khớp các đoạn đã render.

D chọn chuyển cảnh theo hành động, không gian, ánh sáng và cỡ khung.
Bản 1.2 bổ sung hòa hình theo ánh sáng tuyến tính, quét chéo mềm, mở mống
kính, mở theo độ sáng, zoom chéo và lia nối nhanh có nhòe hướng. Chuyển
cảnh chồng quanh mốc cắt và điều chỉnh độ dài theo hai shot. Vầng đèn,
màn mây, viền nét, bóng và mưa trên kính là lớp hiệu ứng theo từng shot.
[Thư viện chuyển cảnh Premiere](https://helpx.adobe.com/in/premiere/desktop/add-video-effects/effects-and-transitions-library/list-of-video-transitions.html)
[Các chế độ xfade của FFmpeg](https://www.ffmpeg.org/doxygen/trunk/vf__xfade_8c_source.html)

Sprite người kể có chớp mắt, nhún nhẹ và các dáng miệng xấp xỉ theo
mốc từ TTS. Dùng HTML để xem trước. Camera, sprite và xuất MP4 chạy ở host.

Trang xem có danh sách quyết định dựng theo shot và nút nhảy tới từng mốc.
Ví dụ edit guide gắn với bản A và B của Kênh A nằm ở
`reports/render-d-20261121/THANH_PHO_INTRO_EDITS_V12.vi.json`.

## Quyền, biên tập và YouTube

- Lưu bản thảo đã duyệt, manifest ảnh, biên nhận TTS/nhạc và receipt D.
  Xác minh quyền sử dụng các đầu vào, logo và nhạc trước khi phát hành.
- Duyệt giá trị kể chuyện và độ khác biệt giữa các video ở cấp kênh.
  Chuyển cảnh, avatar và watermark là lựa chọn dựng.
  [Chính sách kiếm tiền](https://support.google.com/youtube/answer/1311392?hl=en)
- Khi dùng master có nhạc AI, đối chiếu mục AI use trong YouTube Studio.
  Trang trợ giúp hiện liệt kê nhạc AI trong nhóm cần khai báo.
  [Hướng dẫn khai báo AI](https://support.google.com/youtube/answer/14328491?hl=en)
- Tự duyệt các cảnh nhạy cảm, thumbnail và phần mở đầu theo tiêu chí quảng cáo.
  [Nguyên tắc nội dung phù hợp quảng cáo](https://support.google.com/youtube/answer/6162278?hl=en)

[Định dạng tải video lên YouTube](https://support.google.com/youtube/answer/1722171)
