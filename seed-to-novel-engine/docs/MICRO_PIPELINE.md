# Chính sách 4.0

Áp dụng `micro_scene_v1` / `audio_script_3part_v1`. Format lưu vẫn V3: revision bất biến,
CURRENT nguyên tử, hash cấu hình gốc. Nâng package không tự chuyển policy dự án cũ.

## Thiết kế và viết

`world_and_cast` thiết kế hợp đồng kết truyện, thế giới, nhân vật và trạng thái ban đầu.
`chapter_roadmap` lập lộ trình/thread/3–5 beat mỗi chương; truyện 40 chương ghim spine
rồi `micro_arc` chi tiết nhóm tối đa 10 chương. `plan_review` kiểm tra seed, nhân quả,
khả năng trả lời hứa. `plan_patch` upsert theo ID/số chương, tối đa hai lần. Nhân vật mới
phải có trạng thái/tri thức khởi tạo rõ ràng, không tự suy ra.

Từ4.0.2, foundation kiểm tra roadmap như lộ trình, không đòi nó đã chi tiết hoàn toàn.
Nếu chương hiện tại có dưới3beat, gọi micro_arc để mở thành3–5beat trước khi viết.
Chỉ chi tiết các chương chưa viết; không thay roadmap của chương đã commit. Đầu ra arc
được kiểm tra số chương/beat và ID trong recovery định dạng có sẵn, không phát sinh
vòng sửa văn học thứ ba hoặc đặt lại ngân sách sửa kế hoạch.

Từ 4.11.5, engine kiểm dữ kiện thế giới trước `chapter_roadmap`. Schema dàn chương
dùng đúng danh mục nhân vật và địa điểm đã kiểm. ID tuyến truyện được kiểm với
danh mục tuyến trong cùng response. Engine vẫn bổ sung danh sách ID cấp chương
từ beat bằng các ID đã đăng ký. Bản ứng viên phải qua schema và canon trước
`plan_review`.

Từ 4.11.6, `plan_reference_patch_v2` nhận các vị trí sai, mã ứng viên theo đúng loại
danh mục và mã của các bản ghi nguồn. Agent so nghĩa các bản ghi, chọn một ứng viên
hoặc báo thiếu bằng chứng. Với tham chiếu kiến thức có thể bỏ, agent phải chỉ ra
bản ghi giải thích vì sao việc bỏ liên kết giữ được tri thức đã thiết lập. Engine
tự lấy ID cũ, vị trí, ID thay thế và bản ghi bằng chứng từ đúng dữ liệu của lượt gọi.
Schema cố định tập mã hợp lệ theo từng vị trí. Lượt hai chỉ hỏi những mục còn vướng.
Engine kiểm lại toàn bộ canon trước khi chốt. Khi hết hai lượt vá dữ liệu, engine
giữ plan hợp lệ gần nhất nếu có. Biên nhận, checkpoint và ngân sách biên tập được
ghi riêng. Xem `OPERATIONS.md`.

`beat_writer` viết từng beat, mục tiêu mềm chapter_target/K. `literary_qa` đọc cả chương,
chọn failed_beat_indices và ranh giới cần nghỉ chuyển cảnh. Hai vòng `beat_repair` sửa
các beat đó, gồm hàng xóm nếu agent chỉ định. Nhận xét chung không chỉ beat thì sửa cả
nhóm. Hết lượt sửa vẫn giữ và giao văn thật cùng nhận xét trung thực.

Chỉ sau khi văn chốt mới gọi `state_extractor` lấy summary/memory/delta. Tối đa hai
`state_repair_v2` sửa dữ liệu; không sửa văn ở bước này. Fact lưu vào archived_facts;
archived_knowledge giữ lại ai đã biết, không biến lưu trữ thành mất trí nhớ. Context vẫn
cung cấp canon đã lưu; quá giới hạn thì báo rõ, không âm thầm xóa sự thật.

Sức chứa mới: quantity ≤ 1 tỷ; 200 fact đang hoạt động/người; 400 fact hoạt động. Mỗi
delta lưu trữ tối đa 25 fact do agent chọn. Không tự lưu trữ theo tuổi/số lượng. ID gần
đúng chỉ là gợi ý trong lỗi, không tự thay ID. Không tự bịa vị trí/tình trạng nhân vật.

## Cache, effort và giám sát

Prompt ba tầng: hướng dẫn + seed/thế giới cố định; canon/kế hoạch đầu chương; role/văn
đã viết ở đuôi. Hai tầng đầu giữ nguyên byte giữa các beat và QA cùng chương. Provider
cache tùy tuyến upstream. Cache nội bộ giữ prompt/schema/provider gồm endpoint/model/
effort/epoch/transport compatibility. CLI version là provenance cho policy mới; identity
cache legacy vẫn giữ phiên bản cũ.

| Role | Effort |
|---|---|
| world_and_cast, chapter_roadmap, plan_review, manuscript_edit_plan | high |
| plan_patch, micro_arc | medium |
| beat_writer, beat_repair | medium |
| literary_qa | medium |
| state_extractor, state_repair_v2 | low |
| intro_hook, outro_cta | medium |
| whole-story audit, edition_selection | high |
| final_chapter_repair | medium |

Từ4.0.1 không có idle timeout hay giới hạn tổng thời gian chờ model do plugin đặt,
cho mọi vai trò, dự án mới/cũ và doctor --live. CLI im lặng không phải lý do hủy call.
Vòng giám sát chỉ kiểm tra pause/interrupt và báo thời gian đã chờ; mốc120giây chỉ để
thống kê. CLI/provider tự kết thúc hoặc trả lỗi thì engine xử lý kết quả thật. Giới
hạn của dịch vụ bên ngoài không được plugin biến thành lời hứa chờ vô hạn ở upstream.
`--force-uniform-effort` giữ effort đã chọn. Không đổi model/auth toàn cục.
30–70s/call và cache75–85% là mục tiêu chưa đo, không phải cam kết.

`output/cost_ledger.json` ghi start trước call, kết quả/failure/pause/cache_hit/thời gian
và usage nếu có. Lượt dang dở sau crash hoặc thiếu usage vẫn unknown, không biến thành
0. Cache nội bộ không cộng tiền/token lần hai. Giá chỉ từ profile:
`pricing={currency,input_per_million,cached_input_per_million,output_per_million}`.
Có unknown thì tiền là ước tính một phần, không phải hóa đơn. Ledger gồm call trên
nhánh bị từ chối. Năm lỗi liên tiếp mở circuit; `resume --retry-failed` reset chuỗi lỗi.
Call thành công cũng xóa đếm lỗi liên tiếp.

## Sửa cuối và chọn edition

Đọc đủ toàn truyện, không có trần context hoặc nhánh bỏ raw prose vì dung lượng.
`manuscript_edit_plan` đánh dấu mọi chương chịu ảnh hưởng bởi thay đổi chung, kể
cả setup ở trước lỗi. Nhánh ứng viên giữ provenance/cấu hình gốc. Chương không sửa chỉ
tái sử dụng khi toàn prior state và văn liền trước giống nguồn đã kiểm tra. Sau thay
đổi phải kiểm tra lại văn và trích state, dù ID còn hợp lệ.

AI `edition_selection` so sánh mọi cặp chương gốc/sửa cùng hai audit, không cắt theo ký tự.
Mỗi nhóm cần agent chấp thuận; regression quan trọng/thiếu bằng chứng giữ bản gốc.
Không có DefectPenalty hay ngưỡng điểm Python. Bản bị từ chối vẫn lưu; CURRENT không
đổi, các vòng sau dừng để tránh lặp một bản sửa kém hơn. Tối đa hai vòng sửa toàn truyện.

## Profile, preview, migration

Profile JSON chụp vào project, không đọc lại trên resume: name, channel_name,
narration_rate, intro_voice (Leda), cta_style, intro_tone, next_video_teaser,
pronunciation_notes, pricing. `--narration-rate` ưu tiên hơn profile. Mặc định tiếng Việt
195 âm tiết cách trắng/phút, chưa hiệu chuẩn. `--channel-history` nhận list JSON đầy đủ
để tránh lặp thiết kế. `--stop-after-plan` trả PLAN_READY trước
văn; resume giữ nguyên thiết kế.

Project cũ giữ policy/hash cấu hình khi status/validate/export/resume thường.
`export --upgrade-3part-audio` opt-in gọi AI tạo framing, ghim temp/audio-policy.json,
giữ prose/canon/config gốc. Lỗi API giữ body, resume hoàn tất framing. Không dùng lệnh
nâng này trên sản phẩm cũ chỉ để kiểm tra phiên bản.

Điều chỉnh so với đề xuất: không tự đặt status; không công thức chấm văn; không thay
từ nhạy cảm bằng code; không bỏ QA sau đổi canon; timestamp chưa đo vẫn là ước tính.

## Bổ sung4.1: chuẩn sản phẩm audio

Project mới ghim release_review_policy=audio_release_v1. Writer dùng toàn phần chương
đã viết; whole-story audit có lane causality_audit/high độc lập. Sau framing,
script_review/high đọc đúng bản lời nói; framing_repair/medium sửa tối đa hai lượt.
Lỗi body phát hiện muộn dùng ngân sách sửa cuối còn lại, không tạo vòng thứ ba.
Chi tiết, phân biệt lỗi thật và tương thích: [RELEASE_QUALITY.md](RELEASE_QUALITY.md).
Từ4.6, prose và spoken framing không có maxLength. Summary/running memory không có
quota ký tự; danh sách summary không bị cắt theo số chương. Engine dựng full_history_v1
từ đúng history đã commit trước chương hiện tại và chia sẻ các đoạn lặp qua $ref.
Văn các beat trước và văn nối chương kế khi sửa đều được giữ đầy đủ. Knowledge vẫn
thuộc từng nhân vật; toàn bộ lịch sử tác giả thấy không tự thành tri thức nhân vật.

