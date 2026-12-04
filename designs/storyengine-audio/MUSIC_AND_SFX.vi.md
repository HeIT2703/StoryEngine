# C — thử nghiệm nhạc nền và hiệu ứng

Quyết định hiện hành nằm ở [cuối tài liệu](#quyết-định-ngày-19112026).
Phần thử nghiệm SFX bên dưới ghi lại các bản mẫu đã có.

Người dùng cho phép làm thử, ưu tiên model local nhẹ tự sinh nhạc nền đọc truyện
và hiệu ứng. “BDM” được hiểu theo ngữ cảnh là BGM. Dùng lại narration gần5phút
đã có; không tạo TTS mới, không thay giọng Ngọc Huyền hoặc cấu hình MCP.

## Backend đã kiểm trên máy

Stable Audio3 Small-Music và Small-SFX, bản INT8 LiteRT do Stability AI phát hành
công khai trong stable-audio-3-optimized. Chung T5Gemma và SAME-S decoder, chỉ tải
bốn file cần cho text-to-audio; tổng1.74GB thập phân. Code/models/lock/hashes ở
`reports/audio-c-bgm-sfx-20261117/runtime.json`. Chưa chốt làm backend production
hoặc so chất lượng nghe trực tiếp với các ứng viên khác.

Máy: RTX5070Ti16GB/CoreUltra7265K/32GBRAM; nhánh thử này CPU8threads theo runtime
gốc, không phải ép MCP TTS sang CPU. A/B/C cùng lượt vẫn tuần tự như đã thống nhất.

## Luồng thử đã thực hiện

1. Ghim WAV/reference/STT timing cùng nguồn A. AI đọc đoạn nguồn và lập palette
   cảm xúc, prompt nhạc/SFX và các mốc sự kiện; không viết lại lời truyện.
2. Sinh3 nhạc45s (gia đình, hồi ức u tối, quyết tâm) và6 SFX4–5s; mỗi asset một
   generation, lưu seed/prompt/model/hash/time/resource receipt. Tổng160s raw audio.
3. Xếp7 khối nhạc và8 SFX theo mốc chữ thật, giữ phân biệt hồi ức/hiện tại.
   Nhạc nối vòng/chuyển chéo, có offset biến đổi điểm bắt đầu; các vòng vẫn phải
   crossfade, không cắt đuôi/đầu thô ở offset bên trong asset.
4. Nhạc danh định-30dBFS RMS, hạ nền6dB khi có lời, attack20ms/release350ms.
   SFX gain theo cue, hạ nền nhẹ theo giọng; không lọc/compress/normalize lời đọc.
5. Xuất giọng gốc byte-identical, stems và hai bản phối; copy SRT hiện có vì
   không đổi sample timeline, kèm mapping về A. HTML so3 bản tại cùng thời điểm,
   nghe từng asset gốc và xem prompt/seed/receipt.

## Kết quả đo

-9/9 assets hoàn tất. Nhạc45s mất8.99–10.47s; SFX4–5s mất3.44–3.96s.
- Tổng generation50.36s; ghép/phối khoảng3.5s. Không gồm tải model26.43s, cài
  dependencies, nghiên cứu/lập trình hay các vòng kiểm tra prototype.
- Peak process-tree RSS khoảng2.02GiB, private khoảng2.10GiB; không phải RAM
  toàn hệ thống. LiteRT compilation options CPU, default8threads.
-5 WAV cuối có cùng14,126,096 samples/48kHz, duration294.293667s. Nền/SFX là
  stereo; lời gốc mono được giữ riêng. Mix peak0.723, không sample overload.
- Khi trừ stems ra khỏi mix, sai số float tối đa5.96e-8 so với lời gốc, xác
  nhận đường phối dùng gain lời1.0. Không suy chất lượng nghe từ số đo này.
-11tests pass; preview phát/tua/đổi ba bản, nghe asset riêng và prompt đã kiểm UI.

## Điều đã phát hiện và xử lý

Bản A LF, file trích/reference CRLF: cùng từ nhưng lệch130 ký tự xuống dòng.
Không cộng thẳng local offsets vào excerpt start. `source.py` xác minh nội dung
và ánh xạ riêng; toàn1232 từ và các anchor kiểm lại được với nguyên văn A.

LiteRT2.2 trên Windows có log lỗi nạp IntelOpenVINO/NPU tùy chọn. Đã kiểm default
CompiledModel.Options là CPU; cả9 process trả0, WAV hữu hạn/đúng độ dài/hash.
Giữ log, chưa cài thêm OpenVINO hoặc che lỗi thật. Lượt này không gặp lỗi job,
retry inference hoặc resubmit, nhưng cần tiếp tục theo dõi khi tích hợp production.

## Còn phải làm

- Nghe thẩm định độ hay/nhạc cụ/vocal ngoài ý muốn, SFX khớp và vòng lặp. UI
  đã kiểm không đồng nghĩa agent đã nghe/chấm nghệ thuật.
- Kiểm điều kiện giấy phép cho phát hành thương mại; weights/encoder có điều
  khoản riêng. Chưa đăng sản phẩm hoặc đảm bảo ContentID/kiếm tiền.
- Hoàn thiện runtime C từ A → biên tập dấu → TTS → STT → nền/SFX, durable resume,
  queue/library retrieval, streaming3giờ và handoff B/D.

Prototype source ở `storyengine-audio/`, artifact/HTML/báo cáo ở
`reports/audio-c-bgm-sfx-20261117/`. Giữ D legacy riêng, không gọi D thành C mới.

## Phản hồi18/11 và hướng director đã cập nhật

Người dùng nhận xét nhạc chưa hợp, lặp, đơn điệu, thiếu cảm xúc và diễn tiến.
Đây là nhận xét chất lượng nghe; các kiểm tra hash/peak/timing trước đó không
thay thế hoặc phủ nhận nhận xét này.

Director cần lập cung cảm xúc của đoạn trước khi chia cue; chuyển nhạc theo
một chặng kể đủ dài, không chạy theo từng keyword/hồi tưởng10–15s. Prompt chỉ
rõ nhạc cụ dẫn giai điệu, vai trò đệm/đáp, chuyển hòa âm và câu kết. Những từ
sparse/ambient/long spaces chỉ dùng khi chủ ý cần texture; không dùng thành
template mặc định cho mọi cảm xúc. Không hứa model sẽ bám đủ mô tả nếu chưa nghe.

Không mặc định dùng3mẫu45s loop suốt. Lần sửa này dùng5asset riêng48–82s một
lần, theo đoàn tụ → hồi ức → hy vọng → giằng co → tin tưởng. Cùng palette piano/
strings/guzheng để giữ liên hệ; crossfade equal-power4s. Narration, SFX, SRT và
mức nền danh định/duck giữ nguyên để đối chiếu nhạc, không tạo TTS/SFX mới.

Prototype0.1.0a2 có mode once kiểm độ dài trước khi dựng và báo thiếu thay vì
tự lặp. Loop cũ còn cho tương thích/tình huống phù hợp, không cấm motif hoặc
thư viện tái sử dụng giữa các video. Mục tiêu là phát triển âm nhạc, không chỉ
đổi seed hoặc loại bỏ lặp file mà vẫn không có ý đồ sáng tác.

Đã sinh5 nhạc trong61.65s, phối~2.92s,13tests và kiểm bảo toàn lời/SFX/SRT đạt.
HTML so bản cũ/mới tại cùng thời điểm ở `reports/audio-c-music-revision-20261118/`.
Chưa có đánh giá nghe của người dùng cho revision này, chưa chốt production.

## Làm rõ âm lượng và palette6mood · 18/11

“Nhẹ hơn” là âm lượng nhỏ hơn, không phải làm mất cảm xúc. Palette thử gồm
chill, buồn, vui, sôi động, kịch tính, kinh dị; director chọn theo ý nghĩa và
cung cảnh, không luân phiên6 loại máy móc. Nhạc phải nằm sau Ngọc Huyền.

Đã tạo6 mẫu40s bằng cùng Small-Music INT8/CPU8threads/8steps/CFG1, tổng47.72s;
RSS đỉnh process tree1.67GiB, private2.10GiB. CPU/RAM toàn máy và GPU nền đo
riêng, không quy toànVRAM cho model CPU. Báo cáo/số liệu/raw/prompt/HTML ở
`reports/audio-c-mood-palette-20261118/`.

Prototype0.1.0a3 thêm guard nền400ms: ở khối có lời, nền thấp hơn tối thiểu24dB
RMS/18dB peak; trần nền-38dBFS RMS/-28dBFS peak, lookahead400ms/hold1.2s và
ramp gain. Giọng gain1, nguyên sample. Loại cách20ms vì bám hơi thở quá chặt,
làm nền quá nhỏ; giữ bằng chứng. Guard là biện pháp số học, chưa chứng minh
không masking về cảm nhận hoặc đã hợp gu. Không đổi preset MCP/TTS/giọng.

Các mix thử dùng cùng39.32s giọng để so, không gán kinh dị/sôi động vào cảnh
gia đình thật chỉ vì cần thử loại nhạc đó. Chưa chốt palette/level/backend cho
production; chưa tự thêm code vào pipeline Docker. SFX không có trong phép so.
## Quyết định nhạc nền ngày 19/11/2026

Người dùng đã chọn **Stable Audio 3 Medium qua ComfyUI CUDA** sau khi nghe bản
so sánh tăng nền. Trong C, nạp Medium một lần cho lượt sinh nhạc. Bản thử
`reports/audio-c-medium-transitions-20261119/` dùng trọng số và cấu hình CUDA
từ benchmark đã kiểm trên RTX 5070 Ti.

Mốc phối **12 dB RMS dưới giọng kể** trong cửa sổ có lời 400 ms. Đo giọng để
hạ lớp nhạc khi cần. Phần nền có trần riêng vào khoảng lặng và kiểm lại sau
khi ghép. Giữ giọng Ngọc Huyền ở gain gốc. Xuất stem nhạc để D có thể dùng
cùng timeline.

Chọn điểm đổi nhạc theo chặng cảm xúc gắn với mốc lời. Mặc định chồng hai
bản nhạc **4 giây**, bản cũ giảm dần và bản mới tăng dần theo đường equal-power.
Hai đoạn cần đủ nguồn để chồng nhạc. Kiểm mức nền sau khi cộng cả hai, vì
hai bản nhạc có thể cùng cao trào tại điểm chuyển. Giữ nhịp và màu nhạc cụ
tương thích giữa các bản liền nhau khi phù hợp với câu chuyện.

## Phối SFX theo vai trò trong cảnh

SFX kể hành động nên nghe rõ hơn nhạc nền. Một tiếng ting báo Hệ Thống, tiếng
then cửa, bước chạy hoặc tiếng va chạm có thể lên gần giọng trong một nhịp ngắn.
Đặt điểm đánh vào mốc lời đã căn, ưu tiên khoảng trống tự nhiên khi vừa khớp hình
vừa giữ được chữ. Âm trường kéo dài như mưa hoặc gió vào và ra từ từ, hạ khi
có lời. Tiếng hét dùng khi truyện có sự kiện đó và đặt ở chỗ nghe rõ cả tiếng
hét lẫn lời kể. Chọn SFX theo hành động, vị trí, chất liệu và không gian của cảnh.

Bản thử `reports/audio-c-sfx-foreground-20261119/` phối lại tám mốc có sẵn.
Mỗi mốc chọn đoạn âm thanh chính và lấy mức giọng quanh đó làm chuẩn. Nhạc
giảm 4 dB trong hiệu ứng, vào và ra êm. Các tiếng túi, bước chân, gốm và bạc
có đỉnh cách đỉnh giọng quanh mốc khoảng 4–5 dB. Tiếng ting ngắn tạo bằng
tổng hợp âm chuông, RMS lớn hơn nhạc khoảng 11 dB tại mốc đó. Tiếng lá thuốc
được giữ nhỏ theo chất liệu. Bản thử xuất stem nhạc và SFX riêng.

Người dùng nghe bản này và nhận xét tiếng động thiếu rõ, thiếu nổi bật. Khi
thẩm định cần nghe cả tiếng riêng và trong cảnh. Số đo gain hoặc peak chỉ cho
biết mức tín hiệu. Chọn tiếng có động tác và chất liệu nghe phân biệt được,
rồi đặt đòn âm vào khoảng nghỉ tự nhiên gần mốc lời. Với cảnh Hệ Thống, dùng
khoảng nghỉ sau “đều và rõ” nơi truyện nói tiếng ấy vừa vang lên.

Thử nghiệm sửa ở `reports/audio-c-sfx-redesign-20261119/` dùng bốn đoạn ngắn
để nghe A/B. Một tiếng ting được tổng hợp riêng. Bước chân, gốm và bạc có
tiếng chạm được thiết kế theo vật liệu, thêm lớp chi tiết từ Small-SFX. Ba
đòn âm đặt trong khoảng nghỉ đã căn, tiếng gốm đặt gần chữ “bàn”. Nhạc hạ
8 dB quanh hiệu ứng trong thử nghiệm này. Chờ nghe các đoạn trước khi áp
phương pháp này cho toàn bộ truyện.

## Quyết định ngày 19/11/2026

Người dùng thấy các mẫu hiệu ứng thiếu chân thực và quyết định bỏ lớp SFX riêng.
C dùng giọng kể với nhạc nền, kèm SRT. Các bản phối SFX trên đây và mẫu chèn
từ “Ting!” ở `reports/audio-c-tts-ting-20261119/` là hồ sơ thử nghiệm.

A viết tiếng động vào lời kể khi phù hợp với cảnh. C đọc nguyên văn bản đã chốt
bằng giọng Ngọc Huyền Best và căn cả từ tượng thanh vào phụ đề. Xem
[hướng dẫn audio A](../../seed-to-novel-engine/docs/AUDIO.md).

