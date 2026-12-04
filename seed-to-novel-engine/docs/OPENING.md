# Opening — nghe hiểu ngay, muốn nghe tiếp

Novel4.8.4 dùng `first_listen_cold_open_v2`: chọn điểm vào từ toàn bản thảo đã chốt,
đưa xung đột hoặc nghịch lý cảm xúc lên câu đầu, tạo mốc người/vật/hành động rõ để B
minh hoạ. Không lấy cảnh tỉnh giấc, mùi thuốc hay bữa sáng làm hook mặc định. Reviewer
đọc lại riêng câu đầu và dùng nhánh sửa framing hiện có nếu thiếu lý do ở lại. Vẫn
kiểm đúng nguồn và lớp thời gian, giữ hai lượt sửa, không thêm lượt đọc hoặc trần chữ.
Bản framing hoàn chỉnh đã có tiếp tục được giữ nguyên khi nâng plugin.

Từ Novel4.7.2, `first_listen_cold_open_v1` hướng dẫn cả `intro_hook`,
`script_review` và `framing_repair`. Mục tiêu là người nghe chưa biết truyện vẫn hiểu
tình thế, rồi tò mò về cách nhân vật vượt qua nó. Đây là chuẩn biên tập do AI áp dụng,
không phải bộ từ khóa hoặc công thức chấm nội dung bằng code.

## Cách chọn và viết

Chọn một góc mạnh từ bản truyện đã hoàn chỉnh: mất mát cụ thể, đối đầu chênh lệch,
lựa chọn có giá, nghịch lý hoặc mong muốn tình cảm. Model cân nhắc trong cùng lượt
`intro_hook` rồi chỉ trả một bản được chọn. Không tạo thêm request để thử nhiều bản.

Câu đầu phải có sức nặng. Các câu tiếp theo làm rõ ai đang gặp chuyện, điều gì quan
trọng với họ và vật cản chính. Sau đó tăng sức ép bằng trở ngại và giới hạn thật,
dừng trước lời giải hoặc hệ quả đang tới. Không cần mở mọi truyện bằng cái chết,
đánh nhau, đếm ngược hay một câu hỏi khuôn mẫu. Chuyện tình cảm có thể căng vì một
cuộc chia tay, một lời chưa nói hoặc một quan hệ đang rạn nứt nếu nguồn có những việc ấy.

Giấu cách giải, động cơ hoặc lựa chọn sắp tới; đừng giấu tiền đề đến mức người nghe
không hiểu. Ví dụ trọng sinh cần nói rõ nhân vật trở về quá khứ. Linh thạch bị dùng
làm tang vật vu oan phải được kể theo quan hệ đó, không diễn đạt như viên đá tự giết
cha mẹ. Chỉ đưa thuật ngữ, tên riêng và cơ chế thật sự cần cho xung đột đang chọn.

Với truyện hành động/trọng sinh, dùng động từ mạnh, nhịp nhanh có biến hóa, câu dễ lấy
hơi và cảm xúc quyết liệt. Không chất thêm tính từ hoặc dấu chấm lửng để giả kịch tính.
Nghe rõ từng ý quan trọng hơn đọc thật nhanh. Nhạc, hình và giọng diễn của Plugin C
tăng hiệu quả; chúng không phải cách cứu một tiền đề khó hiểu.

30–45 giây là hướng ưu tiên; 30–60 giây vẫn là ước tính linh hoạt. Khoảng90–130 đơn
vị tiếng Việt chỉ giúp hình dung ban đầu, phải xét nhịp đọc cấu hình. Không từ chối,
cắt cụt hoặc thêm chữ chỉ vì khác số dự kiến. Leda vẫn là giọng intro mặc định ở C.

## Đúng nguồn và đúng thời điểm

Các chương đã commit là nguồn sự kiện. Seed, đề cương, summary và hồ sơ cuối truyện
giúp định hướng nhưng không chứng minh sự kiện đã xảy ra hoặc nhân vật đã biết bí mật.
Mỗi lời hứa quan trọng của hook phải đối chiếu được với nguồn: mất ai, do việc gì,
thời hạn nào, cái giá nào và nhân vật biết gì ở thời điểm teaser.

Một năm trước bi kịch không được tự biến thành chỉ còn một buổi sáng. Không có đồng
hồ thật thì dùng thế yếu hoặc điều nhân vật có thể mất để tạo sức ép. Nếu chọn một
cảnh nguy hiểm xảy ra sau đó, phải báo rõ mốc ấy và có cầu nối quay về đầu chương một.
Không tiết lộ cách phá bẫy hoặc kết quả thắng thua. Không sáng tác thêm đạo cụ, thương
tích, năng lực hoặc hành động chưa có rồi giao cho B minh họa như canon.

`hook_text` chứa `bridge_sentence` một lần. Cầu nối không sao chép câu đầu chương một,
không kể lại cùng tiền đề hai lần và không làm cao trào tương lai thành sự kiện đang
xảy ra ở bữa sáng đầu truyện. Body có lỗi thì chuyển đúng lane sửa body, không dùng
intro để thêm một lời giải thích chữa cháy.

## Kiểm tra và sửa

AI `script_review` đọc đúng lời phát và đối chiếu toàn bộ chương. Nó kiểm tra hai
điều độc lập: nguồn có đúng không và hook có hiểu được/cuốn hút không. Văn trôi chảy
hoặc đúng sự kiện chưa đủ nếu chỉ là bản tóm tắt nhạt, tiền đề mù mờ hay câu bỏ lửng
chung chung. Findings phải có bằng chứng và cách sửa cụ thể, không dùng ngưỡng điểm.

`framing_repair` nhận đủ chương, mỗi chương một lần, kể cả phần giữa có sự kiện mà
hook nhắc đến. Sửa chỗ được chỉ ra, giữ câu mạnh và phần outro đã tốt. Có tối đa hai
lượt sửa framing như trước, không reset ngân sách toàn truyện. Hết lượt vẫn xuất
sản phẩm thật cùng nhận xét, không báo đã đạt khi còn vấn đề.

Policy mới đi vào context của các request framing mới để cache không lấy nhầm một
lượt cũ chưa hoàn tất. Bản framing đã hoàn tất vẫn giữ identity, văn bản và hash cũ;
cài plugin mới không tự viết lại sản phẩm hoặc làm sai liên kết nguồn của B. Muốn
thử một opening mới trên truyện cũ cần tạo edition riêng theo yêu cầu người dùng.
