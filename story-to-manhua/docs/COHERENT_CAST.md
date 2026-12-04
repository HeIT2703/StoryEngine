# Visual 3.11 — một cảnh liền mạch và đủ danh tính tham chiếu

Dự án semantic mới ghim `reference_composition_policy=coherent_cast_caption_v2`.
Hợp đồng `moss_caption_layout_v1`, scene/source/canon và các role model hiện có giữ
nguyên. Không thêm lượt viết prompt, kiểm ảnh, reroll, deadline hay trần nội dung.
Dự án cũ không tự đổi config, board, ảnh hay pending request đã gửi.

## Đường tạo ảnh mới

1. Worker nhận toàn bộ đoạn nguồn liên quan, scene contract, hồ sơ A/B và trạng thái.
   AI chọn ai thực sự xuất hiện; cast của scene chỉ là tập người có thể xuất hiện.
2. Ưu tiên caption một cảnh/một khoảnh khắc cho cảnh thông thường, kể cả nhiều người.
   Mỗi nhân vật có một đoạn mở bằng `@actor(exact_id)`, theo thứ tự chiếu trái–phải.
   Đoạn đó mô tả vị trí, tư thế, tay/vật, hướng nhìn và nét mặt hiện tại. Không mở
   thêm nhóm gia đình hậu cảnh rồi thêm chân dung người cũ ở tiền cảnh.
3. Compiler thay marker bằng đúng immutable identity, biến thể tuổi, tóc, trang phục
   nền và cue face/hair của người đó, một lần ngay trong đoạn. AI mô tả thay đổi
   trang phục hiện tại theo nguồn. Với tay/lưng/khuất mặt, AI viết rõ bộ phận/áo hiện
   ra; compiler không chèn danh sách mặt/tóc/giày để cạnh tranh crop.
4. Chọn toàn bộ reference mặt có sẵn và thật sự nhìn thấy, không giảm nhóm ba người
   xuống hai danh tính ảnh. Xếp theo thứ tự marker. Hồ sơ/PNG gốc không bị thay đổi.
5. Crop CPU đầu/tóc được ghép một atlas: nhóm nhỏ thành hàng ngang, nhóm lớn dùng
   grid thích ứng. Pixel được điều chỉnh cho hợp đồng import 16 MP của MCP, không
   bỏ người hoặc giới hạn số actor. Mỗi ô có vị trí/hash/ID tương ứng trong receipt.
6. MOSS nhận đúng một caption đã compile cùng atlas thực. Nền/tư thế/biểu cảm của
   canonical sheet không phải cảnh mới. Một queue GPU, một generation/asset.

Ví dụ dữ liệu agent trả:

```text
One continuous full-color anime scene at a low bed. A child presses his palm onto
the silver while his parents watch the same action from either side.

@actor(mother) Seated on the left, leans toward the child's hand, lips parted and
inner brows raised. Her hands remain away from the silver.

@actor(child) Seated in the middle, a small palm flat on the silver and the other
hand on the bedding, eyes lowered and jaw set. His head stays below both adults.

@actor(father) Seated on the right, broad hands on his knees, a tense jaw and a
worried gaze directed toward his son's hand.

Warm window light, worn cotton bedding, solid hammered silver and timber walls.
```

ID ở ví dụ phải được thay bằng đúng registry thực. Marker là metadata, không gửi
nguyên ra MOSS và không phải chữ để vẽ. Code chỉ kiểm ID thiếu/lặp/sai và hình thức
tọa độ/chữ; AI quyết định diễn xuất và mức bám nguồn.

## Layout và chữ

UI hoặc quan hệ vị trí đặc biệt vẫn có thể dùng Layout. Mỗi actor có một object item
với marker ở đầu caption; compiler xuất native `character`. Summary chỉ mô tả phần
cảnh chung, không lặp chân dung. Props/text không gắn marker. Tọa độ vẫn do AI chọn,
compiler chuyển top-left xyxy sang centered yxyx. Chữ nguyên văn được bảo toàn trong
request, nhưng hình kết quả vẫn có thể sai chữ/dấu hoặc mở rộng tên.

Tên ngắn trên đầu, SFX nhỏ, nét rung, giọt mồ hôi, nước mắt hoặc đỏ mặt là tùy cảnh.
Chúng không thay cho đúng số người/diễn biến và không cho phép bịa thêm hành động.

## Bằng chứng và giới hạn

Nghiên cứu ngày15/11/2026 trên shot221/222/320:21 ảnh gồm15 ứng viên và6 xác nhận.
Caption liền mạch + đủ ba face ref theo thứ tự cảnh cho9/9 ảnh đúng số người trên
ba seed mỗi shot. Đổi thứ tự atlas hoặc đặt mặt theo vị trí mà giữ Layout cũ vẫn
có nhân bản/trộn áo. Đây là bằng chứng cho phương án đã thử, không phải chứng minh
JSON/Layout luôn gây lỗi hoặc bảo đảm không bao giờ nhân bản.

MOSS ở MCP0.7 vẫn là `semantic_whole_image`, không có mask/adapter khóa từng mặt.
Mắt/mặt, tay trái/phải, tỷ lệ, crop, tư thế và chất liệu còn có thể sai. Chín ảnh
đúng cast chưa đồng nghĩa chín ảnh đạt mọi tiêu chí. Cấu hình4 steps/CFG1/strength1
res_multistep/simple giữ nguyên. Không thêm vòng image QA hoặc tự sinh lại.

Checkpoint cũ giữ nguyên policy. Muốn áp dụng hợp đồng này, tạo project mới bằng
Visual3.11; cài phiên bản mới không tự viết lại project cũ. Handoff vẫn có HTML,
prompt thực gửi, reference_selection và policy để đối chiếu.
