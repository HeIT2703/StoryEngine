# Minh họa theo ý nghĩa — Visual3.4

`semantic_beat_v2` là mặc định của dự án mới. AI director và worker quyết định nội
dung, cảm xúc và cách gộp cảnh. Code chỉ xác thực định dạng, ID, phạm vi, độ phủ,
hash và các ranh giới scene/timeline/segment đã chốt. Không có điểm số hay từ khóa
để code chấm văn, cảm xúc hoặc tự suy diễn hành động.

## Một ảnh kể trọn một khoảnh khắc

Ưu tiên một ảnh cho một câu. Nhiều câu liên tiếp cùng một ý, cùng khoảnh khắc hoặc
hành động tương thích có thể giữ chung ảnh. Chỉ đổi ảnh khi thay đổi có ý nghĩa về
hành động, chủ thể, góc thể hiện cần thiết, phát hiện, địa điểm, thời điểm hoặc cảm xúc.
Không tách từng vế, từng tính từ hay từng vật trong một danh sách thành ảnh riêng.

Nguyên tắc tiết kiệm này ưu tiên phần truyện chính. Opening giữ mục tiêu khác: nhịp
dày, cảm xúc mạnh, các góc nhân vật/quan hệ/đạo cụ có giá trị kể chuyện. Không giữ cả
hook trên một ảnh tĩnh chỉ để giảm số lượng; cũng không ép số ảnh theo phép ceil.

Ví dụ “Mặt nước phản chiếu một gương mặt trẻ con mà ánh mắt lại quá mỏi mệt” cần
một bố cục thể hiện cả khuôn mặt phản chiếu lẫn đôi mắt. Không bắt buộc tách mặt và
mắt thành hai ảnh. Một câu tiếp theo cùng ý có thể dùng tiếp ảnh đó.

Tất cả lời kể giữ nguyên và vẫn có ảnh phủ. Thay đổi là số ảnh và thời gian giữ ảnh,
không xóa câu. Khoảng8s/ảnh ở phần chính và2,5s ở opening là gợi ý nhịp linh hoạt.
Không dùng ceil(thời lượng/nhịp) để ép số ảnh; không có hạn mức số shot hay độ dài
prompt. Batch24 câu là đơn vị phân công worker, không phải giới hạn nội dung.

## Hình phải cho thấy ý của lời kể

- Thông báo kích hoạt hệ thống: có cửa sổ/giao diện nhận biết được, tên hệ thống và
  thông báo ngắn khi hữu ích. Hệ thống không biến thành một người hoặc một đồ vật
  mới trong kho đồ của nhân vật.
- Suy nghĩ về tiền, vàng, linh thạch: cho thấy nhân vật đang cân nhắc và các biểu
  tượng/đồ vật được hình dung rõ là ý nghĩ. Không vẽ như cậu đã sở hữu vàng thật.
- Hồi tưởng/ẩn dụ: ghi rõ representation để người dựng và prompt không nhầm với
  sự kiện vật lý hiện tại. Không đổi tuổi hoặc nhập thương tích tương lai về quá khứ.

`representation` có literal, system_interface, thought_visualization, memory hoặc
symbolic. `text_elements` lưu nội dung chữ dự định, vị trí và mục đích; [] khi không
cần. Chữ trực tiếp phục vụ nguồn được phép, không chép toàn lời kể thành phụ đề trên
ảnh hoặc bịa số dư, nhiệm vụ, phần thưởng. MOSS có thể viết sai chữ; metadata giữ
chuỗi chuẩn để người dựng dùng tiếp. Không kiểm ảnh/sinh lại chỉ để sửa chữ.

## Opening giàu biểu cảm

Director dùng hồ sơ A để nhận diện cả các quan hệ “cha”, “mẹ”, thay vì bỏ cast chỉ
vì lời mở đầu là voiceover. Mỗi scene có emotional_direction và visual_focus_strategy
do director chỉ đạo; worker triển khai thay vì tự hạ opening về biểu cảm nhẹ. Ưu tiên
điểm neo cảm xúc ở người/quan hệ khi đó là linh hồn xung đột, không chỉ một bàn đạo cụ.
Worker thể hiện rõ đau khổ, sợ hãi, khát vọng, quyết tâm
hay căng thẳng tình cảm tùy truyện, bằng mắt/mày/miệng, tư thế, tiếp xúc và ánh sáng.
Phóng đại cách diễn, không bịa biến cố hoặc thêm máu/thương tích để gây sốc.
Sự quyến rũ chỉ áp dụng nhân vật rõ ràng trưởng thành và hợp mạch truyện; trẻ em
giữ biểu cảm đúng tuổi. Mật độ cao chỉ hữu ích khi mỗi góc mới có điều cần kể.

## Hợp đồng nguồn và prompt

- source_start/end là ID câu liên tiếp, có thể bao một hoặc nhiều câu. Không dùng
  offset ký tự, không chồng một phần hai nhóm và không vượt scene/timeline/segment.
- Nhiều góc thật sự cần cho cùng nhóm lặp đúng range và đánh idea_index1,2...; nhóm
  mới bắt đầu lại1. Chỉ số view được code suy ra theo thứ tự, không đổi câu nguồn.
- depicted_source_unit nằm trong range và xác định trạng thái vật lý được vẽ.
- idea_source_quote nằm nguyên văn trong câu đầu của range. Toàn lời kể của range
  vẫn xuất riêng; quote không được dùng để cắt mất các câu còn lại.
- grouping_reason giải thích quyết định gộp/tách. performance_direction ghi cách
  diễn, text_elements ghi chữ, còn prompt là mô tả vẽ chi tiết viết một lần.

Prompt mới tự đủ bối cảnh của đúng khung. Renderer không ghép toàn scene_setup,
nhân vật ngoài khung hoặc sự kiện về sau vào ảnh. Chỉ thêm phần nhận diện/trạng thái
của người thực sự thấy được cùng mapping tham chiếu. Không đưa JSON metadata vào
MOSS như một tờ thông tin để model vẽ lại. Ảnh chuẩn vẫn một người nền trắng, tay
trống và không chữ; cảnh kể chuyện được phép chữ có chủ đích.

Timeline giữ cùng PNG xuyên những câu chung ảnh. Nếu nhóm cần hai góc thì chia cửa
sổ toàn nhóm một lần, không phát đi phát lại hai góc ở mỗi câu. Giữ tổng thời gian,
pause và mọi câu nguồn; nhịp nội bộ vẫn là ước tính nếu chưa có audio alignment thật.

## Model, thử mẫu và tương thích

scene_director_v4 dùng model nền/high, scene_shots_v4 dùng gpt-6-luna/high qua profile
sol-workers-v1 (Sol/medium). Bốn worker chữ, một queue MOSS, mỗi ảnh một generation, không thêm
AI QA hoặc lượt viết lại prompt. Profile cũ cho scene_shots_v3 tiếp tục được hỗ trợ.

Project sentence_idea_v1 và các board/PNG đã chốt giữ nguyên hợp đồng cũ. Không sửa
config/hash, gộp/reindex ảnh cũ hoặc dùng ảnh một câu để giả làm ảnh nhóm mới. Muốn
áp dụng chính sách này cho cùng truyện, tạo một project B mới trỏ đúng bản A đã chốt.
`--shot-policy sentence_idea_v1` chỉ dành cho tương thích hoặc so sánh rõ ràng.

Project mới xuất `output/manual_review.html`: ảnh, toàn lời kể được phủ, lý do gộp,
phương thức thể hiện, chữ và prompt MOSS thực tế. Chưa tạo ảnh thì đánh dấu kế hoạch;
GENERATED_UNREVIEWED không phải chứng nhận chất lượng. HTML cũ không tự bị thay.
