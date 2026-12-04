# Visual 3.15 — ngoại hình theo khung hình, reference đúng gốc, giảm việc chờ

Bản nâng cấp xuất phát từ kiểm định toàn bộ 1.591 cảnh của lượt B 3.14. Các receipt
MOSS khớp prompt, reference, seed và PNG; một số ảnh vẫn sai vì prompt có chi tiết
ngoài crop hoặc ảnh tham chiếu truyền cả tuổi/tóc/bố cục. Các sửa dưới đây không
coi đúng mapping là đã đạt chất lượng mỹ thuật.

## Project mới

Chỉ project semantic **mới có nguồn A** ghim các policy mới. Project cũ giữ schema,
Bible, config, prompt, reference, receipt và PNG cũ. Không sửa config để ép di trú;
muốn áp dụng thiết kế mới cần project mới từ bản A đã thẩm định và biên tập.

| Phần | Hợp đồng mới | Trách nhiệm |
|---|---|---|
| Thiết kế | parallel_visual_categories_v2 / visual_cast_design_v2 | AI thiết kế toàn cast, địa điểm/đạo cụ vẫn là hai job song song |
| Gốc tham chiếu | agent_anchor_crop_identity_v2 | AI chọn anchor_variant_id của mỗi người; các biến thể khác tham chiếu thẳng gốc đó |
| Khung/caption | visible_crop_scene_v1 / scene_shots_v8 / scene_shot_patch_v4 | AI chọn chủ thể, crop, số người vô danh và diễn xuất; compiler ghép đúng gói nhìn thấy |
| Tiến độ | durable_status_periodic_exports_v1 | Receipt bền vững trước/sau dispatch; progress nhỏ; bản xuất đầy đủ theo mốc |
| Chuẩn bị tiếp | reviewed_prefix_prefetch_v1 | Director/editor chương kế dùng slot chữ đã rảnh trong lúc GPU xử lý phần hiện tại |

Mọi request vẫn mang toàn bộ schema native và inline giống nhau, mẫu JSON kiểm
schema và chỉ dẫn từng trường. Không cắt nguồn/context, giới hạn số shot/biến thể
hay độ dài prompt. Vẫn initial + hai cơ hội sửa định dạng theo case bền vững.

## Nhân vật: tuổi gốc và ba gói ngoại hình

Cast agent chọn biến thể đại diện chính trên màn hình làm anchor, thay vì để thứ
tự liệt kê quyết định. Truyện trọng sinh mà nhân vật sống chủ yếu ở tuổi chín thì
thường chọn tuổi chín. Ảnh chín tuổi được sinh độc lập, bản mười tuổi và bảy mươi
tuổi dẫn trực tiếp từ ảnh gốc chín tuổi. Không lấy bản bảy mươi tuổi làm gốc chỉ vì
nó xuất hiện trước. Code chỉ kiểm anchor là ID thuộc đúng người; AI chọn tuổi phù hợp.

Mỗi biến thể có age_identity (tuổi/loài/giới tính) và appearance_by_crop:

- face: tuổi/giới tính, hình học mặt, da, mắt và tóc hiện tại.
- bust: cùng nhận dạng, tỉ lệ phần thân trên, cổ áo và áo thực sự thấy.
- full: ngoại hình cơ thể và toàn bộ trang phục hiện tại.

Không đưa quần/giày vào cận mặt, không đặt tư thế đứng trung tính vào cảnh đau đớn,
không nhắc khuôn mặt người thân/tuổi khác như một chủ thể để vẽ. Với tay/chân/lưng
không thấy mặt, compiler chỉ thêm age_identity; worker phải mô tả tay áo, phần đồ
thật thấy và hình học tiếp xúc. Gói này được viết trong chính lượt thiết kế cast,
không tạo một API riêng cho từng crop/shot.

Reference vẫn là crop đầu/tóc từ PNG canonical nguyên vẹn, ghép đúng thứ tự actor
thực vào Picture 1. Đó là semantic whole-image guidance của MOSS, **không phải cơ
chế khóa danh tính tuyệt đối**. Nó vẫn có thể kéo theo nét mặt, cổ áo, nền hoặc
bố cục; không cam kết hết lỗi giải phẫu/nhân bản chỉ nhờ văn bản.

## Bốn loại khung do AI khai báo

people_scene có người có tên trong character_refs và/hoặc người vô danh trong
anonymous_visible_count. partial_body_insert có phần cơ thể nhìn thấy nhưng đầu
ngoài khung. object_insert chỉ có đồ vật; environment_insert là khung môi trường
không có người. Hai loại sau có cast rỗng và số vô danh bằng 0.

Compiler đặt chủ thể/crop trước, diễn biến do worker viết, rồi rendering anime
phù hợp. Cảnh đồ vật/mái nhà không còn nhận đuôi chung nhấn khuôn mặt, mắt, tóc,
trang phục. Không suy ra “cast canonical rỗng = cảnh không có người”: người khiêng
cáng/lính/người làm nền có nguồn phải được worker khai báo là vô danh và mô tả rõ.

Worker giữ một khoảnh khắc, một người một cơ thể trong cảnh; biểu cảm cụ thể qua
mắt/hàm/vai/tay. Opening cần đọc được đe dọa hoặc chuyển biến cảm xúc ngay khi nhìn,
không thêm người/bạo lực/sự kiện để tạo kịch tính. Đồ vật phải có hình dạng vật lý
đúng thời đại: tiền bạc kim loại, dụng cụ, đường nước, con dấu; “payment/money”
không đủ xác định hình dạng. Code không tự biến tiền thành bạc khi nguồn không nói.

continuity_updates có đúng một trạng thái tổng hợp cuối cùng cho mỗi cặp loại/ID
trong một khung; không lặp entity cho từng thuộc tính. moment_id là ASCII snake_case
không dấu/không khoảng trắng. Chỉ dẫn và mẫu nhắc rõ hai lỗi đã gây repair ở lượt cũ.

## Thời gian và khả năng theo dõi

output/progress.json là view nhỏ, gồm phase, số cảnh, số ảnh còn thiếu, tiến độ
worker/GPU và lỗi hiện hành/lịch sử. Nó không thay state, asset receipt hoặc hash.
Mỗi dispatch vẫn ghi intent bền vững trước khi gửi MCP; mỗi PNG vẫn ghi receipt.

Không re-export cả HTML/timeline/usage sau mỗi PIPELINING hoặc RENDERING_SCENES.
Xuất đầy đủ tối thiểu theo mốc 300 giây khi engine có checkpoint, khi xong partition
và khi kết thúc/gián đoạn. Đây là khoảng cập nhật view, **không phải timeout request**.
Đang chờ một request dài thì không có timer hủy hoặc cưỡng ép export giữa request.

Khi tất cả job chữ của wave hiện tại đã được giao và có slot rảnh, shadow planner
chuẩn bị đúng partition tiếp theo. Shadow chỉ ghi call/receipt input-bound; không
publish plan live, boards hoặc assets. Owner nhận receipt sau khi wave hiện tại
drain xong, kiểm đúng nguồn/Bible/prefix rồi mới ghép. Receipt khác input được giữ
làm bằng chứng và bỏ áp dụng; không dừng công việc hợp lệ vì một tối ưu đã cũ.
Lỗi API giữ phần director/review đã có và ngân sách sửa hiện có để tiếp tục.

Không tăng quá số slot chữ đã cấu hình, không chạy hai B/GPU song song, không đọc
trước một plan chưa qua reviewer để vẽ. Mức tiết kiệm thực phụ thuộc thời gian GPU
còn lại và độ dài bước planning; chưa có full-run mới thì không hứa giảm X phần trăm.

## Báo cáo đúng phạm vi

Lỗi chờ cũ của asset đã có PNG được chọn nằm trong image_error_history; image_errors
chỉ báo phần còn chặn. Không xóa log gốc hoặc đổi thiếu ảnh thành COMPLETE.
scene_plan_reviews giữ riêng mọi partition/range/kind/readback/call: nhận xét outro
không còn bị hiểu thành thẩm định toàn opening và toàn truyện.

Giữ Sol/medium theo routing đã duyệt; usage Docker/provider/model/effort tách Desktop.
HTTP wire count chưa đo được vẫn để unknown. Cached input thuộc input; theo đơn giá
người dùng, 200–500đ/triệu input, output miễn phí, không cộng cache thêm lần nữa.
Giữ MOSS 4 steps/CFG1/image_strength1/res_multistep/simple, cảnh 1536×864, reference
1024×1536; mỗi asset một generation, không thêm QA ảnh/reroll vào production.
