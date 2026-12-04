# Prompt dành cho MOSS

Project A-linked mới từ 3.15 dùng scene_shots_v8 và visible_crop_scene_v1:
AI khai báo people_scene/partial_body_insert/object_insert/environment_insert và
số người vô danh thật thấy. Compiler dùng đúng face/bust/full do cast agent viết,
không nối quần/giày vào crop mặt; inserts không có đuôi mỹ thuật nhấn tóc/mắt/người.
Đọc [UPGRADE_3_15.md](UPGRADE_3_15.md) trước các mô tả legacy bên dưới. Vẫn một
generation/asset, không thêm QA/reroll hoặc thay preset để che lỗi prompt.

Visual 3.11 ghim `coherent_cast_caption_v2` cho dự án semantic mới: caption một cảnh
liền mạch, mỗi đoạn nhân vật có một `@actor(id)`, nhận dạng/quần áo/cue được compiler
đưa vào ngay đoạn đó; toàn bộ mặt nhìn thấy có reference được xếp theo thứ tự cảnh.
Layout dành cho UI hoặc vị trí riêng có ích, không bắt buộc cho cảnh nhiều người.
Xem [COHERENT_CAST.md](COHERENT_CAST.md) để đọc hợp đồng mới và giới hạn đã đo.

Với dự án cũ từ Visual 3.10, tác vụ cinematic `scene_shots_v7` có
`reference_composition_policy=actor_regions_v1` dùng Layout cho mọi frame. Mỗi nhân
vật được khai báo có đúng một object caption mở đầu bằng `@actor(exact_id)` và một
bbox theo bố cục cảnh hiện tại; cả nhân vật chỉ lộ tay/lưng cũng có vùng riêng.
Đạo cụ/chữ không gắn marker. Code bỏ marker và ghép cue ảnh tham chiếu đúng vào vùng
của người đó, không đặt cue toàn cục có thể khiến MOSS vẽ thêm chân dung. Xem
[RELIABLE_DELIVERY.md](RELIABLE_DELIVERY.md). Các lựa chọn caption/Layout bên dưới
vẫn áp dụng cho tác vụ legacy không có policy này; không đổi board/PNG đã lưu.

Dự án semantic mới ghim `drawing_prompt_policy=moss_caption_layout_v1`, worker
`scene_shots_v5` và v7 hiện dùng Sol/medium theo profile/routing đã chọn. Quyết định gộp câu, bám nguồn, diễn xuất opening
và hồ sơ A giữ nguyên. Worker viết nội dung vẽ trong chính lượt triển khai khung;
không có lượt AI viết lại prompt hay kiểm ảnh bổ sung.

## Tách ý đồ khỏi nội dung vẽ

`grouping_reason`, `performance_direction`, `cut_reason`, trạng thái continuity, ID,
trích dẫn nguồn và `text_elements[].purpose` là metadata cho AI lập cảnh/HTML.
Worker phải thể hiện trạng thái hiện tại và diễn xuất cần thiết ngay trong mô tả vẽ.
Code không nối lại những đoạn này, mô tả cả cảnh hoặc khối phong cách dài vào prompt.
Với policy 3.11, hồ sơ cố định được mở rộng đúng một lần tại marker của người đó,
không thành chân dung phụ ở cuối prompt. Bộ phận không hiện trong crop không cần lặp.

Caption bắt đầu bằng chủ thể/hành động và bố cục, rồi thêm nhận dạng cần nhìn thấy,
quần áo hiện tại, nét mặt/tư thế/tương tác, bối cảnh và ánh sáng. Mô tả cụ thể những
gì cần hiện; tránh nhãn chất lượng lặp, tên checkpoint/sampler và ghi chú sản xuất.
Chi tiết theo nhu cầu cảnh, không có trần từ/token, bộ tóm tắt hay cắt chuỗi tự động.
Phủ định ngắn có thể cần cho một cảnh; một danh sách dài không bảo đảm loại được lỗi.

Ví dụ phản chiếu: định rõ mặt chỉ xuất hiện trên mặt nước, phần người thật ngoài
mặt nước chỉ có bàn tay/tay áo nếu đó là crop đã chọn. Cảnh suy nghĩ phải nối được
người suy nghĩ với hình dung cần thiết, tránh thêm bóng người/biểu tượng phụ không
giúp hiểu câu nguồn. Opening vẫn giữ diễn xuất và nhịp cắt cao theo mạch truyện.

## Hai định dạng

`prompt_format=caption`: dùng cho phần lớn minh họa thông thường. `prompt` chứa mô
tả hoàn chỉnh bằng tiếng Anh, `layout_items=[]`. Chữ hiện trong ảnh được trích đúng
ngôn ngữ trong caption và ghi trong `text_elements`. Nếu chuỗi bị thiếu, compiler
chỉ bổ sung chuỗi đó cùng vị trí; không nối lại lý do, không sửa hoặc dịch chữ.

`prompt_format=layout`: dùng khi vị trí chữ, cửa sổ hệ thống hoặc quan hệ nhiều chủ
thể có lợi từ bố cục rõ. AI quyết định có cần hay không, không bắt mọi cảnh dùng
Layout. `prompt` mô tả tổng thể; `layout_items` mô tả từng nhóm cần đặt riêng:

- `label`: `object` hoặc `text`.
- `caption`: đặc điểm nhìn thấy của thành phần đó.
- `text`: chuỗi chữ chính xác với phần tử text, chuỗi rỗng với object.
- `bbox`: `[left, top, right, bottom]`, pixel thật từ góc trên trái, trong kích thước
  `image_spec.width/height`. Không dùng phần trăm hoặc tự đổi sang tọa độ giữa ảnh.

Các thành phần có thể chồng lấn tự nhiên. Hộp vị trí không mặc nhiên là khung viền,
bong bóng hoặc ô truyện. Gộp các chi tiết có cùng vai trò thị giác; không tạo hộp
riêng cho từng mắt/ngón tay/tính từ. Chữ thuộc phần tử text, giữ dấu và xuống dòng;
không lặp nguyên chữ đó trong phần tổng thể và các object.

Caption của text mô tả font, màu, cỡ và căn lề; không dùng nhãn vai trò như
"System name" hoặc "Activation notice" vì model có thể vẽ cả các từ tiếng Anh này.
Ý nghĩa/role nằm trong metadata purpose. Caption object chỉ mô tả vùng chứa thật.

Compiler kiểm dữ liệu và hình học, không chấm nghĩa: số tọa độ, số hữu hạn, vùng nằm
trong canvas, diện tích dương, chuỗi chữ khớp metadata và số lần xuất hiện. Nó đổi
sang MOSS `summary.caption` + `items`, `bbox_format=yxyx`,
`bbox_coord_space=abs_centralized`. Cạnh lẻ được bao ra pixel nguyên trước khi trừ
nửa chiều rộng/cao. JSON đầu ra giữ trên một dòng; không nối văn xuôi ở ngoài JSON.
Giữ nguyên bản nháp để HTML/manifest hiển thị và sửa sau; không đổi khung hình cũ.

## Tham chiếu và giới hạn

Worker dùng tên nhân vật; không nhét số ảnh/cell tham chiếu của batch vào caption.
Code chỉ thêm một ánh xạ ngắn theo đúng PNG/cell thực tế đưa cho generator sau khi
crop/ghép. Với Layout, ánh xạ nằm trong `summary.caption`; JSON vẫn hợp lệ.
Không thêm lại đuôi prompt chung hoặc khối rendering ở bước dispatch.

MCP 0.7 ghép hai input PNG cạnh nhau thành một ảnh; node VLM nhận một `Picture 1`.
Vì vậy hai slot API phải được mô tả là bên trái/phải của Picture 1, không phải
Picture 1/Picture 2. Nhiều người nằm trong một contact sheet dùng đúng cell của
Picture 1. Số thứ tự reference gốc của worker không phải số ảnh VLM.

MOSS đọc tham chiếu toàn ảnh qua VLM, không khóa riêng danh tính. Chỉ dẫn mới không
bảo đảm loại hết tư thế/nền hoặc tránh được nhân đôi. Chữ ngắn vẫn có thể sai dấu.
Giữ nguyên checkpoint, 4 steps, CFG 1, res_multistep/simple và image_strength=1;
không tự đổi preset, thêm kiểm ảnh hoặc sinh lại khi thấy ảnh chưa đẹp.

Dự án cũ thiếu policy này tiếp tục v3/v4 và prompt đã ghim. Dự án/board/PNG cũ
không được tự di trú. Dự án mới dùng policy mới; giữ đủ nguồn, trạng thái unreviewed
và một generation cho mỗi ảnh.

Nguồn thiết kế:
[model card bản Anime Turbo](https://huggingface.co/Langzaigg/moss-image-anime-turbo?not-for-all-audiences=true),
[hướng dẫn prompt chính thức](https://github.com/OpenMOSS/MOSS-Image/blob/main/skills/moss-image-prompt-enhancer/SKILL.md),
[tọa độ Layout chính thức](https://github.com/OpenMOSS/MOSS-Image/blob/main/USERGUIDE.md#layout-prompts-experimental).
