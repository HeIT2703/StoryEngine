# Hồ sơ và prompt MOSS

Nguồn ưu tiên là canon A và đúng bản truyện đã chốt. Hồ sơ hình ảnh không thay tên,
vai trò, mối quan hệ hoặc tính cách để hợp một mẫu nhân vật. Giữ source_character_id
và id của A. appearance_sources dẫn các câu nguồn; design_choices ghi rõ phần tóc,
mắt, khuôn mặt hay màu trang phục mà nguồn chưa xác định. Không biến lựa chọn thiết
kế thành một sự kiện mới. Không lấy trạng thái cuối chương áp cho mọi cảnh trước đó.

Ảnh chuẩn nhân vật: một người, đúng tuổi/biến thể, trọn thân, góc ba phần tư trung tính,
tay trống, nền trắng thuần, không phòng/cảnh/đạo cụ cầm tay, không nhiều góc hoặc chữ.
MCP không cung cấp alpha cutout; nền trắng là lựa chọn mặc định được hỗ trợ, không vẽ
ô caro rồi gọi đó là trong suốt. Trang phục/phụ kiện đeo theo nhận diện vẫn có thể có.

Mỗi ảnh truyện đóng băng một ý/hành động/phản ứng nhất quán. Một câu không bị gộp với
câu khác; ý trong cùng câu có thể tách theo idea_index. Không nhồi trước/sau của một
hành động vào cùng một tư thế. Intro dùng các điểm nguy hiểm, chi tiết, lựa chọn và
phản ứng đã có trong nguồn để đổi hình khoảng vài giây, không bịa cảnh cho đủ số.

Prompt cảnh tiếng Anh không có trần ký tự. Code thêm câu bố cục/bề mặt không chữ,
giữ đầy đủ mô tả nguồn/nhận diện/hành động thay vì yêu cầu rút ngắn vì quota.

1. Bối cảnh, bố cục và hành động MỚI của cảnh: góc máy, cỡ cảnh, người ở vị trí nào.
2. Đúng tuổi/biến thể và anchor nhận diện nhìn thấy: cấu trúc mặt, tóc, mắt, dáng.
3. Biểu cảm và hướng nhìn theo tình huống; không giữ nguyên nét mặt ảnh chuẩn.
4. Tay nào chạm/cầm vật gì, ai trao/nhận; hình dáng, chất liệu và trạng thái đạo cụ.
5. Ánh sáng, thời tiết và chi tiết phòng/cảnh cần thiết; chất lượng anime màu theo hồ sơ.

MOSS nhận toàn ảnh qua encoder ngữ nghĩa, image_strength=1. Nó có thể kéo theo tư thế,
trang phục hoặc nền của ảnh chuẩn. Đặt yêu cầu cảnh mới rõ ở đầu; yêu cầu người trong
ảnh tham chiếu thực hiện hành động đó, không thêm chân dung mẫu ở cạnh cảnh mới.
Nêu cách giữ nhận diện và những gì cần thay đổi. Prompt không phải bộ khóa danh tính.
Engine2.1 tự tạo bản conditioning bằng CPU, không sửa ảnh gốc: bust768×768 cho cận mặt,
full-body cho góc rộng; ghép3–4 người từ bust. Crop cố định phần trên, không nhận diện mặt.
Viền trắng gần thuần nối với biên được làm dịu #CFD4D8; có thể ảnh hưởng áo trắng chạm biên.
--reference-matte preserve tắt bước đổi màu khi khởi tạo dự án mới. Đây là giả thuyết cần
đánh giá ảnh thật, không bảo đảm hết lỗi nền/pose/mặt. Không đổi strength/steps/preset hoặc adapter.

reference_layout xác định ảnh trái/phải hoặc ô lưới thích ứng mà mỗi người thuộc về; vị trí
tham chiếu không buộc vị trí trong cảnh. Không vẽ lại bảng, viền trắng, chữ hay nhân bản
nhân vật. Với góc sau lưng hoặc cận tay, chỉ mô tả phần nhìn thấy; không ép lộ mặt hay
cả người ngoài khung. Giữ cơ chế một lần tạo, không thêm AI kiểm ảnh để bù hạn chế.

Shot mới có framing_part, face_visible_in_shot, gaze_direction, hand_interaction,
textless_surface_strategy và quote/char span từng ý. Cận tay/chân, sau lưng hoặc bóng
người không gửi PNG mặt. Prompt mở bằng môi trường/ánh sáng rồi hành động và trạng thái
đang thấy; mô tả nhận diện đúng phần nằm trong khung. Code loại cụm từ bố cục dễ gây
nhiễu và thêm câu bề mặt không chữ; không thể bảo đảm generator không vẽ chữ.

## Mô tả đủ để vẽ đúng khoảnh khắc

Hợp đồng moss_visual_detail_v4 yêu cầu prompt tự đủ nghĩa: model ảnh không có cuốn
truyện bên cạnh để đoán phần còn thiếu. Độ chi tiết đến từ quan hệ cụ thể, không phải
thêm nhiều tính từ đẹp/xịn. Không có số chữ tối thiểu; một cận cảnh bàn tay cần ít
thông tin hơn cảnh đối chất nhiều người. Bản compose phải tự đối chiếu các điểm sau
trong cùng một lần trả lời, không mở thêm vòng AI xem ảnh:

- Nguồn/cảnh: đúng timeline, nơi chốn và một thời điểm của động tác; xác định đang
  trước tiếp xúc, đang tiếp xúc hay đã buông vật. Không ghép cả chuỗi động tác vào ảnh.
- Bố cục: cỡ cảnh, độ cao/góc máy, hướng nhìn, tiền/trung/hậu cảnh, vị trí tương đối
  giữa người và vật. Những mốc trong phòng giữ quan hệ với nhau khi đổi góc máy.
- Mỗi người nhìn thấy: tuổi/dáng của biến thể hiện tại, nhận diện mặt/tóc/trang phục
  khác nhau, biểu cảm qua mi/mày/miệng/cằm/vai, ánh mắt hướng đến đúng người hoặc vật.
  Góc sau lưng/cận tay không đòi nhìn thấy mặt hoặc đưa cả người vào khung.
- Tiếp xúc: tay giải phẫu trái/phải của ai, đang cầm hay đỡ phần nào, vật quay hướng
  nào, điểm tựa ở đâu. Tay trái của nhân vật không đồng nghĩa phía trái màn hình.
- Đạo cụ: chất liệu, hình dạng, tỷ lệ so với tay/người, trạng thái đóng/mở/ướt/nứt,
  bản gốc hay bản sao. Văn bản và tiếng nói thuộc audio; bề mặt ảnh không cần chữ đọc được.
- Môi trường: vài mốc giúp định vị, hướng và độ mềm ánh sáng, màu nguồn sáng, phản
  ứng vật liệu và độ sâu. Chọn chi tiết hỗ trợ hành động, tránh che mặt/vật quan trọng.

Ví dụ kỹ thuật hư cấu dưới đây minh họa mức cụ thể; không áp ngoại hình hay bối cảnh
này làm mặc định cho các nhân vật khác.

Ảnh chuẩn: “One adult woman, approximately forty, in a relaxed three-quarter standing
pose, full body including both feet, isolated against a uniform pure white background.
An elongated oval face, softly squared chin, medium warm skin and narrow dark-brown
eyes distinguish her identity. Black hair with a few silver strands is gathered into
a low practical bun. She wears a muted moss-green cross-collar cotton jacket over an
undyed inner layer, a rust-brown work apron tied at the waist, loose charcoal trousers
and worn black cloth shoes. Show the simple seams and soft fabric folds without adding
ornaments. Her mouth rests naturally, shoulders relaxed, both empty hands hanging
comfortably beside her body. A clean, finely rendered full-color 2D anime character,
readable facial structure and consistent material colors.”

Ảnh cảnh: “A timber medicine-shop interior fills the horizontal frame. A low wooden
counter separates the woman in the first reference from the young boy in the second;
an open doorway remains behind the woman, and a shuttered window lights the counter
from screen-left. Eye-level medium framing captures the instant the woman offers a
small brown ceramic bowl while the boy has not yet taken it. She stands screen-right,
her right palm supporting the bowl's base at the boy's chest height; his visible left
hand reaches toward its near rim, leaving a small gap before contact. The bowl stays
upright above the counter, with a thin wisp of steam and no spill. Preserve the woman's
low bun and moss-green jacket, and the boy's active child proportions, dark tousled
hair and faded blue short robe. Her softened eyelids and slight forward lean show
concern as she watches his face. His brows draw together, lips gently parted, gaze
fixed on her offered bowl. Warm window light picks out their hands and the ceramic
rim; shelves behind them remain softly legible and lower in contrast. One continuous
full-color anime scene, distinct people appearing once, with no separate portrait or
readable lettering.”

A có thể bàn giao state_uncertainties. Đây là cảnh báo về ID/chỗ giữ đồ chưa xác định,
không phải bằng chứng cho một lần trao vật. Agent phải đọc câu nguồn, giữ điều chưa rõ
ở trạng thái chưa rõ, không bịa người giữ hoặc cho đạo cụ đổi chủ để vừa dữ liệu.
Context source_context_v1 có thể chứa $ref trỏ tới một profile/variant/location/đoạn
nguồn đã có trong cùng request. Đọc đúng đối tượng đó rồi kết hợp với acting, timeline,
gaze, hand contact và reference_layout của riêng shot. Target cấu trúc đã đủ dữ liệu
có thể không kèm full_prompt cơ học trùng lặp. Không đưa $ref, ID nội bộ hoặc JSON vào
prompt ảnh cuối; viết đầy đủ mô tả tự nhiên cụ thể cho MOSS.

