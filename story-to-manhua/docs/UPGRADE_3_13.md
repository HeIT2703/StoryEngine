# Visual 3.13 — hợp đồng rõ ràng, phục hồi đúng nguồn

## Schema và hướng dẫn trong mỗi request

Mỗi request chữ có toàn bộ `RESPONSE_SCHEMA_JSON`, `FIELD_FILLING_GUIDE_JSON` và
`RESPONSE_EXAMPLE_JSON`. Schema gửi qua native `--output-schema` và bản trong prompt
là một. Mẫu dùng ID hợp lệ của registry, biến thể thuộc đúng người và chỉ số nguồn
toàn cục. Mẫu được JSON Schema kiểm trước dispatch, gồm cả task repair lồng nhau và
nhánh task-file. Đây là mẫu cấu trúc, không phải đáp án; AI phải đọc nguồn thực.

Schema được sao chép thành cây JSON không dùng chung node. Trước đây `deepcopy`
vẫn giữ alias: enum biến thể ghi đè enum nhân vật, enum địa điểm ghi đè scene/timeline.
Đó là lỗi engine; đổi model đơn thuần không sửa được. Bản mới ràng buộc đúng registry
cho director, reviewer, shot và patch. Domain checks vẫn kiểm biến thể thuộc người,
phạm vi nguồn và coverage. Không đổi tên trường, ép kiểu hoặc tự bịa nội dung để qua.

## Model và resume

Profile mới `sol-workers-v1` chọn `gpt-6.1-sol/medium` cho mọi shot/row-patch role.
Profile chỉ chọn model, không chọn provider. Routing Docker `sol-visual-medium-v3`
chọn NTT route `paid` cho toàn bộ B, kể cả project cũ ghim Luna. Routing A không đổi.
Lựa chọn provider tường minh có ưu tiên trên profile. Cache và historical recovery
so sánh provider/model/effort thực sau routing; không tráo câu trả lời giữa hai model.

Hai cơ hội giải quyết kế hoạch được giữ theo từng vấn đề nguồn, không theo toàn bộ
batch lưu trữ. Cùng range nhưng đổi câu chữ vẫn cùng ngân sách; range mới có ngân
sách riêng. Journal cũ được đọc và suy ra identity từ challenge gốc. Không reset
journal cũ hoặc tự động resume vô hạn khi không có tiến triển.

Task được giới hạn bởi cảnh và segment nhưng giữ ID nguồn toàn cục. Chỉ triển khai
moment/cut thuộc task. Góc phụ có bằng chứng nguồn được phép dùng
`screen_moment_ids=[]`; chỉ challenge mâu thuẫn thật về cast/tuổi/thời gian/đạo cụ/
trạng thái. Hai hình cùng đoạn `[1499,1502]`, `[1499,1502]` hợp lệ khi là hai góc/
moment khác nhau; overlap một phần `[1499,1502]`, `[1502,1502]` không hợp lệ.

Khi giữ phần tốt sau sửa, kiểm nguyên nhóm range giống hệt nhau. Kiểm từng hình
tách rời có thể kết luận thiếu moment của hình đồng hành và loại cả nhóm đúng.
Board/ảnh đã commit không bị viết lại khi cập nhật; tác vụ còn thiếu dùng code mới.

## MOSS và receipt

Mọi nhánh caption/Layout có rendering full-color anime và frozen instant. Trong
đoạn của mỗi actor, hành động/biểu cảm hiện tại đứng trước thuộc tính ngoại hình.
Immutable identity khi thiết kế mới chỉ mô tả hình học cơ thể, giới tính/tuổi, tóc,
nét mặt; quan hệ gia đình/tiểu sử không được viết thành chỉ dẫn vẽ người thứ hai.
Trang phục đầy đủ và thay đổi cảnh vẫn có trong packet đúng người.

Reference chỉ là semantic guidance toàn ảnh của MOSS. Crop đầu/tóc giảm mang nền/
dáng toàn thân vào ảnh chính nhưng không tắt pose conditioning của backend. Không
đổi preset, không thêm kiểm ảnh hay reroll, không hứa khóa mặt tuyệt đối.

Tái dùng ảnh chỉ khi prompt **thực gửi**, model, kích thước, preset và hash pixel
reference theo đúng thứ tự khớp. Chỉ dùng PNG có SHA khớp receipt đã lưu trong cùng
project. Seed/metadata/request ID/reference import ID của ảnh gốc được giữ. Thay
đổi lý do biên tập hoặc key staging không tự tạo thêm lượt GPU. Receipt ghi rõ
`image_content_reuse`; báo cáo đếm reuse riêng với generation/thời gian GPU.
Không tái gửi một generation có kết quả chưa rõ, không dùng ảnh thiếu hoặc PNG sai SHA.

## Giới hạn xác nhận

Regression kiểm schema, nguồn, phục hồi và provenance; không chứng minh chất lượng
hình ảnh. API vẫn có thể trả lỗi mạng hoặc JSON sai. Khi không thể phục hồi hợp lệ,
engine giữ checkpoint và nêu đúng lỗi, không giả thành đã hoàn tất. A/C, lịch sử,
auth Docker và cấu hình preset MCP không bị thay đổi bởi bản nâng cấp B.
