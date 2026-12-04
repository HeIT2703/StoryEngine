# Visual 3.16 — thiết kế hồ sơ cho truyện dài

Các request thiết kế hồ sơ dùng ngân sách 200.000 token. Engine tính bảo thủ từ
số byte UTF-8 của prompt và schema native, cộng 16.000 cho chỉ dẫn và phần đóng
gói của CLI/provider. Đây là ước lượng cục bộ, không phải số token NTT tính.
Bảng nguồn dài dùng hàng với tên cột chung, giữ nguyên chữ, ID và offset.

Khi vượt ngân sách hoặc provider từ chối ngữ cảnh, từng hạng mục đọc nguồn theo
phạm vi dựa trên chương/intro/outro. Engine kiểm đủ phạm vi và xác minh trích
dẫn nguyên văn theo ID. Các phần được chấp nhận có biên nhận riêng. Tác vụ còn
quá lớn được chia nhỏ. Agent tổng hợp bằng chứng xuyên phần để thiết kế toàn bộ
hạng mục trong một bộ hồ sơ. Nếu dữ liệu tổng hợp quá lớn, agent đối chiếu và
gom bằng chứng theo nhóm trước khi thử lại. Code giữ nguyên nguồn, ID và nhiệm
vụ sáng tạo của từng vai. Schema native, mẫu và hướng dẫn điền vẫn có trong
request. Project đang dở tiếp tục đúng nguồn và tái dùng hạng mục đã hoàn thành.

3.15 bổ sung gốc reference do AI chọn, gói ngoại hình theo crop, phân loại khung
v8, progress nhỏ và chuẩn bị director/editor của partition kế trong slot rảnh.
Xem [UPGRADE_3_15.md](UPGRADE_3_15.md). Các số đo 3.12 dưới đây là lịch sử.

3.14 bổ sung khoanh lỗi/dependency, snapshot render, shared repair case và supervisor.
Xem [OPERATIONS.md](OPERATIONS.md). Các số đo 3.12 bên dưới là lịch sử, không phải
bằng chứng full-run 3.14 nhanh hơn một tỷ lệ cố định.

Mục tiêu là chất lượng trước, rồi giảm thời gian chờ và việc phải làm lại. Output
miễn phí không có nghĩa là output không tốn thời gian. Không đặt trần văn bản, số
biến thể, shot hay prompt. Không cắt nguồn để giảm input.

## Thiết kế từ hồ sơ A

Project semantic mới có `novel_source` ghim
`visual_design_policy=parallel_visual_categories_v2`:

1. Dùng rendering đã duyệt trong visual_profile. Không gọi AI thêm một lượt để
   lập kế hoạch phong cách hoặc chia nhóm đạo cụ.
2. Chạy ba công việc trong worker pool hiện có, mặc định bốn slot:
   `visual_cast_design_v2`, `visual_world_design_v1`, `visual_prop_design_v1`.
   Cả ba dùng **toàn bộ** nguồn cùng registry A liên quan. Với nguồn dài, mỗi
   hạng mục đọc theo phạm vi và tổng hợp bằng chứng trước khi thiết kế.
3. Cast được thiết kế cùng nhau trong một lượt để giữ nét gia đình, phân biệt gương
   mặt và trang phục. Giữ chính xác ID/tên của A, giới tính/tuổi có nguồn, đầy đủ
   các lớp áo, quần, đai và giày. Nét chưa có trong nguồn phải ghi là lựa chọn thiết kế.
   Tuổi hoặc trang phục dài hạn khác biệt có reference riêng. Vết bầm, nẹp tay,
   mồ hôi, xắn tay hoặc thay áo sạch cùng kiểu là trạng thái cảnh; không tự nhân
   thành reference mới. Không có trần số biến thể.
4. Địa điểm giữ tuyến đường/cửa/mốc nhận dạng. Đạo cụ giữ hình học/chất liệu và
   phân biệt tài sản thật với suy nghĩ, bản gốc với bản sao, bạc kim loại với đá.
5. Kiểm schema, ID/tên, phạm vi dẫn chứng và registry trước khi ghép Bible. AI
   quyết định chi tiết nội dung; code không chấm vẻ đẹp. Chỉ commit Bible hoàn chỉnh.

Ba receipt `visual-design/{cast,locations,props}.json` ràng buộc config, nguồn và
provider/model/effort. Lượt đã chấp nhận được tái dùng khi resume. Khi một lượt lỗi,
các lượt đã khởi động vẫn được lưu kết quả; không xóa cả ba để chạy lại. Mỗi task
giữ nguyên initial + hai cơ hội sửa định dạng, có trạng thái repair_exhausted bền vững.
Lỗi mạng vẫn dùng chính sách retry riêng hiện có, không thêm timeout.

## Prompt nhân vật và context đúng vai

`canonical_prompt_policy=agent_anchor_crop_identity_v2` ghép ngoại hình/trang phục do
cast agent đã viết với template một người, toàn thân, nền trắng, tay thả tự nhiên,
không đạo cụ hay diễn cảnh. Không gọi prompt_compose thêm cho mỗi reference. Biến
thể khác tham chiếu thẳng anchor_variant_id do AI chọn, không theo tuổi/thứ tự mảng.
Gói face/bust/full không chứa bộ phận nằm ngoài crop. MOSS chỉ nhận một lần sinh cho mỗi asset.

`planning_context_policy=planning_registry_view_v1` giữ đầy đủ immutable_identity,
mọi biến thể, locations và props cho director/editor. Chỉ bỏ appearance_sources và
design_choices khỏi góc nhìn lập cảnh vì đó là bằng chứng/quyết định tạo hồ sơ,
không phải trạng thái cảnh. Nguồn đúng phạm vi, hồ sơ A và boundary context vẫn đủ.
Worker triển khai shot và renderer luôn có Bible đầy đủ. Không dùng bản tóm tắt
thay cho nguồn, không cắt chuỗi theo số ký tự.

Caption, @actor marker và thứ tự reference của 3.11 giữ nguyên. Bộ biên dịch 3.15
đặt crop/chủ thể/hành động trước thuộc tính nhìn thấy; rendering của đồ vật/môi trường
không chứa đuôi chung nhấn mặt/mắt/tóc/trang phục.
MOSS vẫn moss_anime_turbo_aio, 4 steps, CFG1, image_strength1, res_multistep/simple,
1536×864 cho cảnh và 1024×1536 cho canonical reference. Một GPU queue, không QA/reroll.

## Provider và cách tính giá

Profile hybrid được người dùng chọn định tuyến cả ba design role, director và plan
editor sang NTT gpt-6.1-sol/medium. Theo lựa chọn mới, shot/row workers cũng dùng
NTT gpt-6.1-sol/medium; routing hiện tại định tuyến toàn bộ B sang cùng route paid.
Không tự thêm fallback trả phí. Không có routing file thì dùng model profile đã ghim.

Trường `billing` tùy chọn trong routing file dùng policy `input_only_user_rates_v1`:

```json
{
  "policy": "input_only_user_rates_v1",
  "providers": {
    "nttcodex": {
      "input_vnd_per_million_min": 200,
      "input_vnd_per_million_max": 500,
      "output_vnd_per_million": 0,
      "cached_input": "standard_input"
    }
  }
}
```

Đây là giá người dùng cung cấp, không phải hóa đơn được xác minh. Chi phí ước tính
= input_tokens / 1.000.000 × đơn giá. Cached input đã nằm trong input_tokens:
không trừ giảm giá và không cộng lần nữa. Output/reasoning không tính phí theo policy
này, nhưng vẫn đo token và thời gian. Usage thiếu là chưa rõ, không phải miễn phí.
Không áp giá NTT cho provider khác. Usage của desktop không nằm trong ledger B.

Local reuse/checkpoint vẫn cần để tránh gọi lại API và mất thời gian. 3.13 bổ sung
tái dùng PNG có cùng prompt thực gửi, hash pixel reference theo thứ tự, model,
kích thước và preset MOSS. Seed của ảnh gốc được giữ trong receipt; việc tái dùng
được báo riêng, không tính thêm generation hay thời gian GPU. Nó khác với
provider cached_input được tính giá bình thường. Không thêm prompt padding để tạo cache.

## Tương thích và phép đo

Chỉ project semantic mới ghim các policy này. Project cũ không bị đổi Bible, prompt,
reference, cảnh, config hoặc ảnh khi cài bản mới. Standalone story giữ nhánh thiết kế
trước đó; các protocol cũ vẫn đọc được. Production A/C không đổi trong bản 3.12.

Phép đo ngày 15-11-2026 dùng cùng bản A 3 giờ, 166.981 ký tự, cùng NTT Sol/medium:

| Cách thiết kế | Wall time | Dispatch | Input | Output | Sửa format |
|---|---:|---:|---:|---:|---:|
| Gộp toàn bộ (control) | 434,989 s | 2 | 340.336 | 31.435 | 1 |
| Tách quá nhỏ (đã loại) | 505,639 s | 21 | 3.031.094 | 69.042 | 0 |
| Ba trách nhiệm song song | 202,380 s | 3 | 448.493 | 24.599 | 0 |

Control phải sửa art_direction vượt maxLength schema cũ. Các schema thiết kế mới
không có trần prose/array. Hai yếu tố song song và tránh lần sửa đều góp phần vào
kết quả; không suy diễn mức giảm 53% thành cam kết cho mọi truyện/toàn pipeline.
Ba request mới đều trên 120 giây nhưng không có 524/reconnect được ghi nhận.
Input tăng khoảng 32%; theo giá trên tăng khoảng 22–54 đồng trong phép đo này.
Đây chỉ là thiết kế hồ sơ, không gồm storyboard, sinh ảnh hay chạy lại A.
