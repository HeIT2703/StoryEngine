# Phân công model — Visual 3.15.0

Các role mới visual_cast_design_v2, scene_shots_v8 và scene_shot_patch_v4 dùng
cùng route NTT Sol/medium đã duyệt. Chuẩn bị partition kế dùng slot chữ rảnh,
không thêm model/effort hoặc tăng concurrency vượt cấu hình.

Dự án mới ghim `text_model_profile=sol-workers-v1`: tất cả `scene_shots_v3` đến
`scene_shots_v7` và `scene_shot_patch_v1` đến `v3` dùng `gpt-6.1-sol/medium`.
Profile chọn model/effort, không chọn provider. Director, editor và thiết kế giữ
model nền nếu không có routing tường minh.

Routing Docker hiện tại `sol-visual-medium-v3` chọn NTT `gpt-6.1-sol/medium` cho
**toàn bộ B**, kể cả worker của project cũ từng ghim Luna. Provider routing có ưu
tiên trên profile và uniform-effort. A giữ nguyên phân công hiện có. MOSS/preset,
API retry=5, bốn worker chữ và một queue GPU giữ nguyên; không tự đổi provider khi lỗi.

## Dự án mới và resume

    .../scripts/illustrate.py run --project <B> --novel-project <A> --text-model-profile sol-workers-v1

    .../scripts/illustrate.py resume --project <B> --text-model-profile sol-workers-v1

Resume ghi override vào state dưới project lock, không sửa config/hash, ảnh hay
board đã commit. Không có routing file, project cũ vẫn giữ profile trước đó cho
đến khi được chọn override tường minh. `inherit` giữ model nền; `luna-workers-v1`
là profile cũ chỉ dùng khi chủ động chọn. Khi routing B đã chọn NTT paid, chọn
profile Luna riêng không thể ghi đè route này.

## Cache, schema và usage

Mỗi request sao chép settings, resolve profile rồi resolve provider route. Cache
và historical recovery đối chiếu provider/model/effort thực, exact task và reference
hash theo thứ tự. Không đưa response của Luna vào request Sol hoặc trộn provider.
Mỗi prompt có schema đầy đủ, mẫu JSON hợp lệ và hướng dẫn từng trường; xem
[PROVIDER_COMPATIBILITY.md](PROVIDER_COMPATIBILITY.md).

Attempt/receipt ghi model/provider/effort thực. usage_report.json tách theo model
và provider/model/effort, phân biệt dispatch mới với cache reuse. Cached input nằm
trong input; reasoning nằm trong output. Usage không được API báo là chưa rõ, không
phải chi phí bằng 0. Thời gian cộng các request chạy đồng thời không phải wall time.
Logical dispatch được đo; số HTTP request không thể suy ra chính xác từ số dispatch.

Giá NTT theo người dùng: 200–500 đồng/triệu input token, cache cùng giá, output miễn
phí. Đây là ước tính theo giá người dùng, không phải hóa đơn xác minh. Usage desktop
và Docker tách riêng. Việc đổi model không chứng minh model upstream đúng nhãn hay
chất lượng ảnh; vẫn cần kết quả thực và đánh giá của người dùng.
