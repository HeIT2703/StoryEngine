# Viết cho người nghe — 4.0

Project mới ghim `audio_script_3part_v1`. A viết **intro → các chương → outro** bằng
văn bản. Intro từ bản truyện cuối: 30–60s ước tính, cú móc ngay đầu, nguy cơ/cái giá thật,
không tiết lộ lời giải; outro20–40s lắng lại, câu hỏi gắn truyện, CTA ngắn. Chúng không
đổi canon. Tạo framing sau khi chọn edition cuối để tránh trả tiền viết lại framing
cho mỗi nhánh sửa. Framing gắn hash toàn thân truyện và profile, không tái dùng nhầm.

Từ4.7.2, xem [OPENING.md](OPENING.md) cho chuẩn nghe hiểu ngay và giữ tò mò: một xung
đột trung tâm, sức ép có nguồn, bỏ lửng trước lời giải. AI duyệt cả tính đúng nguồn
lẫn sức hút trong lượt review đang có. Không thêm trần chữ hoặc vòng gọi model riêng.

Gói xuất mới:

- `full_novel.txt`/`chapters/`: nguyên văn các chương đã commit.
- `full_novel_audio.txt`: intro + câu xướng/chương + outro, chuẩn hóa lời đọc riêng.
- `audio/00_intro.txt`, `audio/chapters/`, `audio/99_outro.txt`: đọc một lần theo manifest.
- `audio_manifest.json` v3.1: root chapters giữ tên field cũ; thêm segments/framing_segments,
  offset theo Unicode của toàn bản lời đọc, hash file, voice_role, thời gian ước tính.
- `audio/audio_chunks.jsonl`: chunk nhịp thở, mục tiêu mềm120–250 âm tiết, không cắt mất
  từ; pause metadata nằm ngoài lời đọc. Các ranh giới chuyển cảnh được QA agent chọn.
- `audio/source_map.json`: hash và offset đoạn raw → đoạn lời đọc sau chuẩn hóa.
- `youtube_packaging.json`:5 tiêu đề,3 câu thumbnail, mô tả/mốc chương ước tính, bình luận
  ghim, nhận xét suitability. Mốc midroll là đề xuất cần nghe lại/căn audio thật.

Chuẩn hóa tiếng Việt xử lý ngày đủ năm hợp lệ, tiền đồng, phần trăm, số nguyên và số
La Mã ở tiêu đề chương/hồi/quyển/tập. Giữ ID, phiên bản, phân số, ngày thiếu năm hoặc
ngữ cảnh mơ hồ. Bỏ dòng phân cảnh thuần ký tự, không thay sự kiện/từ nhạy cảm. Không
biến `;`/`...` thành nhịp nghỉ giả. Bản raw giữ nguyên, bản audio có hash riêng.

`body_complete` tách `script_complete`; thiếu framing trả AUDIO_SCRIPT_PENDING, không
gọi kịch bản đủ ba phần là xong. Export thường không gọi AI. Project cũ chỉ nâng bằng
`export --upgrade-3part-audio`; config/canon/prose gốc giữ nguyên.

B1.8.1 kiểm tra source mới đầy đủ/hash đúng, tạo ảnh theo toàn bộ offset lời đọc.
Ở nhánh dựng video cũ (nay là D legacy), bản 0.6.0 giữ intro A và dùng Gemini
Leda cho đoạn này. Dữ liệu/audio cũ giữ nhánh đã chạy. A xuất bản lời đọc.

Không có quy tắc thay vài từ là bảo đảm bật kiếm tiền. YouTube xét cả nội dung và ngữ
cảnh: [advertiser guidelines](https://support.google.com/youtube/answer/6162278),
[channel monetization](https://support.google.com/youtube/answer/1311392). Vị trí quảng
cáo cần điểm ngắt tự nhiên và còn do YouTube quyết định:
[midroll guidance](https://support.google.com/youtube/answer/6175006).

## Tương thích các project 3.9

Các project 3.9 ghim `audio_policy=audio_first_v2`. Truyện luôn hướng tới audio, kể được
bằng một giọng đọc thông thường. Engine xuất văn bản, không tổng hợp hay nghe thử TTS.
Các tiêu chí bổ sung đi vào planner, writer, QA, editor và lượt đọc cuối hiện có;
không tăng số reviewer hoặc vòng sửa. Model/provider/effort giữ nguyên cấu hình Docker.

## Bảy kiểm tra do AI thực hiện

| Kiểm tra | Thay đổi quyết định viết và sửa |
|---|---|
| Thang kinh tế | So mức sống, thời gian tích lũy, tiền công, giá mua và sức mua giữa các chương. Có nguồn tiền hợp lệ chưa đủ. Khoản thưởng lớn cần cơ hội, độ hiếm, rủi ro hay điều kiện thị trường thuyết phục; giữ cái giá có trọng lượng. Không ép kinh tế vào truyện không cần. |
| Quy tắc năng lực | Nguồn gốc, quyền tự chọn, cách đổi điểm, giới hạn và chi phí được thể hiện trước khi năng lực quyết định kết quả. Không tự phát đúng kỹ năng cần nếu trái quy tắc. |
| Thời gian và số lượng | Dựng lại mốc thời gian, khoảng đã qua, hạn chót, số dư và số lượng quan trọng. Phân biệt kiếp trước với hiện tại; lời dự đoán hoặc một tập con chưa tự tạo thành mâu thuẫn. |
| Gieo và trả | Quà tặng/lời hứa, manh mối, cứu viện, vật phẩm quyết định có chuẩn bị trên trang. Theo cả nguồn gốc và người đang giữ. Tuyến lớn hơn được gợi vừa đủ, kết cục chính vẫn trọn vẹn. |
| Cảnh và lực cản | Có đường đi, đến/rời, bắt giữ, đối thủ nhận tin rồi phản ứng; đối thủ quan trọng có dấu vết trước cao trào và động cơ đáng hiểu. Không ép mọi thể loại có phản diện. |
| Cao trào và khoảng thở | Dành cảnh cho việc khó, đột nhập/đối chất nếu có, đảo chiều và hậu quả; tránh dồn tất cả thành tóm tắt cuối truyện. Giữ đoạn kết yên tĩnh khi phù hợp. |
| Theo dõi bằng tai | Người nghe hiểu ai nói, lúc nào, ở đâu, tên người/tổ chức và thông báo hệ thống khi không nhìn bố cục. Giảm dồn mã số, thuật ngữ, chứng cứ; đặt nhắc ngắn đúng chỗ, không recap liên tục. |

Planner dùng các trường hiện có: world_rules, facts ban đầu, voice, threads và beats.
Sự kiện tương lai chỉ ở kế hoạch; canon chỉ ghi điều đã có. Reviewer giữ các mốc quan
trọng trong facts/memory theo bản văn, không biến bản ghi nội bộ thành setup đã được kể.

Audit mới `audio_reader_review` thay lượt `reader_review`, trả thêm `audio_experience`:
bảy nhận xét có bằng chứng và `continuity_anchors` ghi chương nguồn. Khi chia phần,
synthesis nhận đủ các báo cáo và mốc đối chiếu để so cả đầu lẫn cuối của một vấn đề.
Đây là mô phỏng đọc bằng tai từ văn bản, không phải kiểm định âm thanh đã render.

Editor xác minh nhận xét thay vì mặc định AI đánh giá luôn đúng. Một lời hứa sách chưa
gieo khác với sách mới được tặng; số người dự đoán sẽ bệnh khác với số bệnh nhân thực tế.
Sửa nguyên nhân và mọi nơi phụ thuộc cùng lượt: mức giá/thu nhập → khoản nạp → năng lực
→ cao trào, hoặc ngày đổi lịch → thời gian di chuyển → kỷ niệm cuối truyện. Summary của
kế hoạch sửa nêu các giá trị/quy tắc chung, change_brief ghi thao tác từng chương.

Code chỉ kiểm tra định dạng, coverage, tham chiếu, checksum và xuất tệp. Nhận xét `concern`
không tự thành major, không có điểm tối thiểu, không dò nghĩa bằng regex. Giữ tối đa hai
lượt sửa thiết kế/chương và hai vòng sửa toàn truyện; còn lỗi vẫn giao bản đầy đủ và QA
trung thực theo [DELIVERY.md](DELIVERY.md). Độ dài và số phút luôn là ước tính.

## Tệp giao để dựng audio

- `output/full_novel_audio.txt`: bản đọc liền, có câu xướng số và tên mỗi chương.
- `output/audio/chapters/chapter_XX.txt`: cùng nội dung, chia chương để render riêng.
- `output/full_novel.txt` và `output/chapters/`: nguyên văn đã commit, không thêm câu xướng.
- `output/audio_manifest.json`: thứ tự chương, đường dẫn, checksum, thời lượng ước tính.
- `output/narration_guide.md`: cách dùng tệp, nhịp nghỉ và kiểm tra mẫu TTS.
- `output/editorial_review.md/json`: cả tiêu chí độc giả và bảy kiểm tra mới, không đem đọc.

Chọn đọc bản liền hoặc các chương, tránh đọc cả hai. Bản xuất chỉ thêm câu xướng chương
từ title trong outline; không thay từ trong văn chương. Thay đổi thời gian/địa điểm bên
trong vẫn phải được AI viết rõ bằng lời. Không phụ thuộc dấu ngoặc, dòng trống, giọng
hệ thống hay hiệu ứng riêng. Tên người dùng đã khóa được giữ, phân biệt bằng vai trò/cách gọi.

`export.json.manuscript_sha256` là hash tệp đọc được xuất; `source_manuscript_sha256` là
hash bản nguyên văn. Audit vẫn gắn với bản nguyên văn bất biến. Status kiểm tra cả các
tệp audio; tệp dẫn xuất hỏng được dựng lại mà không gọi model hay sửa canon.

Project cũ giữ policy/schema/hash và cách xuất cũ. Cài 3.8 không tự viết lại truyện đã
xong hay reset ngân sách sửa. Lượt viết mới tự dùng thiết kế audio; không cần chọn chế độ.

## Nhịp nghe một giọng — audio_first_v2

AI ưu tiên lời thoại liền mạch: đặt cụm dẫn lên trước khi chen giữa gây nhầm; nhắc
người nói có chọn lọc ở đoạn đáp nhanh. Không gắn tên vào mọi câu. Chuyển thời gian,
địa điểm hoặc góc nhìn cần được kể rõ, không chỉ xuống dòng. Câu ngắn/dài đan xen tự
nhiên; ví dụ 10–25 đơn vị tiếng Việt không phải chỉ tiêu đếm. Dấu chấm hoặc từ nối
thường rõ hơn dấu chấm phẩy khó đọc, nhưng không thay hàng loạt bằng code.

Không dùng dấu ba chấm, SSML hay thẻ nghỉ để điều khiển TTS trong bản truyện. C chọn
nghỉ theo ngữ cảnh tại ranh giới chunk nguồn (thường 1,2–1,5s ở chuyển cảnh thật), thêm
im lặng ngoài audio và xuất narration_pause_map.json. Ngắt trong chunk vẫn do TTS xử
lý dấu câu. Không hứa số giây nghỉ chỉ nhờ xuống dòng.

Cold open 30–60s là sản phẩm dẫn riêng của C: A hoàn tất → C prepare-intro → B tạo
ảnh theo brief → C dựng. Không thêm/lặp đoạn giới thiệu vào chương một. Gemini TTS
chưa được kết nối; script và ảnh không đồng nghĩa đã có audio hay video hoàn chỉnh.
Project audio_first_v1 giữ hướng dẫn/schema/xuất cũ khi resume; không tự sửa bản Kenh-B.

Từ4.1, dự án mới còn đọc bản ghép qua AI script_review, giữ report riêng và nhịp nghỉ
do agent chọn giữa đoạn suy ngẫm và CTA. Xem [RELEASE_QUALITY.md](RELEASE_QUALITY.md).

## Tiếng động trong lời kể — narrated_sounds_v1

Từ 4.9.2, dự án mới lưu chính sách này trong config. A biên tập tiếng động trong
văn truyện theo góc nhìn, cảm xúc và nhịp của từng cảnh. Ví dụ tiếng “Ting!”
có thể cắt ngang một ý nghĩ khi Hệ Thống báo, còn “Mưa gõ lộp bộp trên mái ngói”
có thể nằm trong câu kể ở cảnh yên. Nếu một tiếng động làm lộ manh mối, viết rõ
nhân vật thực sự nghe được gì và phản ứng ra sao. Cảnh cần khoảng lặng có thể
dùng khoảng lặng. Mỗi tình huống có cách diễn đạt riêng. Tiếng động đã viết
thành lời sẽ đi cùng bản xuất audio và phụ đề của C.

Writer, editor và reviewer dùng cùng hướng dẫn trong các lượt hiện có.
Review chỉ nêu lỗi có ảnh hưởng cụ thể. Project đã ghim trước 4.9.2 tiếp tục
theo config của nó. Bàn giao mới dùng một giọng cho cả intro, thân truyện
và coda. C tiếng Việt dùng Ngọc Huyền theo cấu hình đã chốt.
