# Minh hoạ dễ hiểu và nhịp hình — Visual 3.8.1

Project semantic mới ghim `screen_coverage_policy=cinematic_readability_v1`.
Project cũ giữ policy, board, source hash và ảnh đã tạo. Cập nhật plugin không tự
viết lại một sản phẩm đã hoàn tất hoặc gọi MOSS để thay ảnh.

## Đạo diễn và kiểm tra

`scene_director_v6` lập `screen_moments` trong từng cảnh chính: các thay đổi quan
trọng mà người xem phải nhìn thấy để hiểu diễn biến. Mỗi mục có `moment_id`,
`source_unit`, `frozen_instant_en`, `viewer_takeaway_en`. Một lần phản chấn và quyết
định trả giá sau đó thường cần hai hình, dù cùng một câu. Thoại cùng trạng thái có
thể dùng chung hình. Không liệt kê mỗi tính từ hoặc viết toàn bộ prompt ở bước này.

Opening dùng `opening_cuts`, `screen_moments=[]`: các góc có chức năng thể hiện người
chịu mất mát, vật gây nguy hiểm, phản ứng, cái giá và sức ép chưa giải đáp. Nhịp 2–3
giây là gợi ý dựng. Một câu dài có thể cần vài góc; câu ngắn không bị ép thêm hình.
Thể hiện cảm xúc qua mắt, miệng, cơ thể, cỡ cảnh và tương phản ánh sáng. Hồi tưởng
hoặc báo trước cần nguồn và lớp thời gian đúng; không biến hiểm họa tương lai thành
vết thương hay nước đã nhiễm độc trong hiện tại. Giữ tuổi nhân vật đúng nguồn.

`scene_plan_review_v2` dùng lượt đọc AI trước GPU đã có. Nhận thêm `rhythm_diagnostics`
về giây opening, số cut, giây/cut và nhịp tham khảo. Reviewer sửa kế hoạch nếu bỏ mất
bước chuyển hoặc opening quá tĩnh. `screen_readback` ghi tác động/nhịp opening,
chuyển biến thân truyện và rủi ro còn lại. Code không chấm chất lượng văn học.

`scene_shots_v7` chạy trong task cùng cảnh/segment, mặc định Sol/medium. AI tự đọc lại
nhóm câu và viết các khung cuối trong cùng response. Mỗi khoảnh khắc **đã được AI
tách riêng** được gán một frame, đúng anchor và thứ tự. Frame phụ, opening hoặc thoại
giữ chung có thể dùng `screen_moment_ids=[]`. Một góc hữu ích chưa được liệt kê có
thể thêm với `[]` nếu nguồn hỗ trợ. Chỉ gửi `plan_challenge` có bằng chứng khi kế
hoạch mâu thuẫn sự thật nguồn về tuổi, thời gian, nhân vật, đạo cụ hoặc trạng thái.
`scene_shot_patch_v3` có thể thay một hàng
bằng nhiều frame và giữ coverage. Journal bền qua resume; không reset hai lượt sửa.
Các schema/role cũ tiếp tục phục vụ project cũ.

## Prompt và dựng

Trường mới `scene_caption_en` tách mô tả tiếng Anh khỏi lý do biên tập tiếng Việt.
`frozen_instant_en` chốt một trạng thái nhìn thấy; `viewer_takeaway_en` nêu người xem
hiểu được gì; `hold_rationale` giải thích vì sao cả nhóm câu giữ chung hình. Tác giả
tự dịch staging sang English và kiểm tra lại trong lượt đang soạn. Code không đoán
ngôn ngữ bằng regex. Tên riêng và chữ cố ý vẽ vẫn giữ ngôn ngữ gốc.

Compiler đưa khoảnh khắc lên đầu prompt MOSS, giữ nguyên caption, chữ và mapping
tham chiếu. Mỗi người xuất hiện một lần trong bố cục vật lý; một người không thể
đứng cả trong lẫn ngoài cửa. Cận tay/chốt không cần ép thêm mặt. Ảnh tham chiếu hướng
dẫn ngoại hình; bối cảnh, tư thế và diễn xuất thuộc cảnh đang kể. MOSS vẫn có thể
không tuân thủ; không cam kết khóa mặt hoặc bố cục tuyệt đối.

`editing_cue` đề xuất motion, transition, visual_effect, sound_effect cho C; dùng
`none` khi không cần. Chưa phải hiệu ứng đã render. Nhịp thân truyện 8–12 giây cho
thoại/sinh hoạt, 3–6 giây cho hành động/phát hiện là điểm khởi đầu biên tập; đoạn
lắng có thể dài hơn. Không có hạn mức ảnh hay giới hạn độ dài mới. Giây ước tính
không làm phát sinh vòng sửa. Camera motion không bù được ảnh sai sự kiện.

## Bàn giao

`video_manifest.json` giữ các trường mới và nhận xét của reviewer.
Các góc có mốc câu khác nhau bắt đầu tại window của câu đó; góc cùng một câu chia
window theo trọng số. B xuất `screen_anchor_character_start`/`screen_duration_weight`
để C0.6.1 giữ cùng ý nghĩa khi ghép audio thật, thay vì chia đều cả nhóm văn bản.
Đây vẫn là nội suy trong audio chunk, không phải nhận dạng hay forced alignment.
`screen_coverage_report.json` ghi mật độ từng segment, giây trung bình/lâu nhất và
khung trên 20 giây kèm lý do giữ. Mốc 20 giây là bộ lọc đọc lại, không đánh trượt.
`manual_review.html` có thời gian, nguồn, prompt thực, khoảnh khắc, mục đích, lý do
gộp và cue dựng. `image_content_verified=false`: đủ liên kết chưa chứng nhận đúng ảnh.

Giữ một lượt sinh/ảnh, không image QA, không tự reroll, không thêm model viết prompt
riêng. B không tạo TTS, chuyển động, phối âm hoặc MP4. C cần ánh xạ cue theo năng lực
renderer. Kế hoạch/prompt do AI và ảnh do MOSS quyết định; vẫn cần nhìn ảnh để đánh
giá nội dung. Bản sửa giảm lỗi quy trình đã chứng minh, không bảo đảm mọi PNG đều đúng.
