# Quy trình sản xuất và cải tiến StoryEngine

Quyết định của người dùng ngày **16/11/2026**, múi giờ Asia/Saigon. Đây là quy tắc
điều phối hiện hành; hướng dẫn engine của từng plugin vẫn áp dụng cho việc chạy
nội bộ. Tài liệu này không đổi schema, state engine, routing hay preset.

Phân vai hiện hành: **A nội dung, B hình ảnh, C âm thanh, D video**.
C có launcher riêng theo `designs/storyengine-audio/SPEC.vi.md`.
D dựng trên Windows qua `storyengine-render/Run-StoryEngineRender.ps1`.
Mã D 0.7.1 nằm ở kho lịch sử. Các báo cáo/job lịch sử giữ cách gọi theo thời điểm tạo.

## 1. Trách nhiệm

| Bên | Trách nhiệm |
|---|---|
| Người dùng | Giao mục tiêu/kênh/seed; chọn và trao đổi với reviewer Web; cung cấp nhận xét hoặc bản đã sửa; định hướng sáng tạo |
| Gemini Web hoặc Claude Web | Thẩm định đầy đủ sản phẩm A trước B; nêu bằng chứng và đề xuất/chỉnh sửa sản phẩm. Thẩm định đầy đủ sản phẩm B sau khi có ảnh |
| Codex Desktop, thường là Luna | Điều phối nhiều kênh, khởi động đúng Docker/entry point, theo dõi, resume trong phạm vi được phép, ghi usage và báo cáo; tổ chức nhận/xuất hồ sơ thẩm định |
| Codex trong nhiệm vụ biên tập | Tiếp nhận bản sửa hoặc áp dụng các chỉnh sửa sản phẩm đã được giao, đối chiếu và xuất revision bàn giao nhất quán |
| Codex trong đợt cải tiến | Sau khi kết thúc phạm vi sản xuất, kiểm chứng nhận xét, điều tra toàn bộ quy trình, nghiên cứu/thử nghiệm, sửa lỗi và nâng cấp plugin |
| Codex CLI Docker / plugin | Tự thực hiện các bước tạo sản phẩm đúng nhiệm vụ, model và policy đã được giao |

Một reviewer Web là đủ theo lựa chọn người dùng. Nếu dùng cả Gemini và Claude,
cho họ thẩm định độc lập trước khi tổng hợp. Codex không tự gửi/upload sang dịch
vụ bên ngoài nếu chưa được giao việc đó. Người đánh giá phải ghi rõ phần thực sự
đã đọc/xem; phần chưa tiếp cận không được coi là đã thẩm định.

Model Luna ở Desktop do người dùng chọn trong cuộc trò chuyện. Nó không có nghĩa
tự đổi model viết truyện/thiết kế/worker Docker thành Luna. Giữ route đã duyệt;
usage Desktop và từng run Docker/provider/model/effort được báo riêng.

## 2. Luồng một sản phẩm

1. **A chạy riêng và hoàn tất sản phẩm.** Trước mỗi lượt chạy, launcher đối chiếu
   phiên bản và SHA-256 Plugin A của Docker với bản phát hành hiện hành trong kho.
   Giữ nguyên toàn bộ bản gốc, revision,
   trạng thái nội bộ, findings, token/time và receipts. Chưa tự khởi động B.
2. **Thẩm định A bên ngoài.** Xuất toàn bộ truyện gồm intro/body/outro, hồ sơ cần
   thiết, tiêu chí chất lượng và các mốc chương/đoạn để Gemini hoặc Claude nhận xét.
   Reviewer có thể trả bản chỉnh sửa và danh sách thay đổi.
3. **Biên tập sản phẩm A.** Nhập bản chỉnh sửa hoặc thực hiện phần biên tập được
   giao theo nhận xét; đối chiếu bằng chứng, lưu revision mới và changelog.
   Giữ bản gốc để so sánh. Không âm thầm biến ý kiến thẩm mỹ thành sự thật canon.
4. **Chốt đúng nguồn bàn giao B/C.** Chỉ bản đã thẩm định và hoàn tất biên tập mới vào
   hàng đợi B/C. Script, canon, timeline/boundary, handoff, audio manifest, revision,
   hash/offset phải trỏ cùng một bản. Nếu sửa tên/sự kiện/tuổi/địa điểm thì cập nhật
   dữ liệu phụ thuộc tương ứng; nếu không đổi một dữ kiện thì vẫn xác minh liên kết.
   C một giọng không cần phân vai/speech_map. Hướng mở rộng speaker ID chưa được
   triển khai, không dùng làm điều kiện chặn C. Nếu có sidecar thì exporter phải
   tính lại offsets/hash sau biên tập; TXT đọc sạch không có tag kỹ thuật.
5. **B chạy trên snapshot đó.** Launcher đối chiếu bản phát hành hiện hành của
   Plugin B với các tệp trong image trước khi chạy hoặc resume. Tạo hồ sơ/ảnh tham chiếu/cảnh theo policy đã duyệt;
   giữ nguồn B bất biến, một generation/asset. Xuất HTML có ảnh thực, lời kể,
   reference và prompt thực gửi để thẩm định toàn bộ B.
6. **B hoàn tất rồi C tạo âm thanh theo phạm vi được giao.** Dùng đúng nguồn A đã
   chốt. Toàn bộ lời kể và lời thoại dùng Ngọc Huyền Best. Khởi động MCP theo
   mặc định, kiểm đúng giọng, dùng `timestamps: true` và giữ cấu hình MCP.
   Giữ MP3 gốc, phối ở gain giọng 1.0 và chỉ chỉnh lớp nhạc khi cần.
   Tiếng động quan trọng là lời truyện do A viết, được đọc và căn phụ đề như
   phần lời khác. C bỏ lớp SFX riêng. **A → B → C tuần tự**, không có B/C song song.
   Khi có yêu cầu chạy C, dùng `storyengine-audio/Run-StoryEngineAudio.ps1`.
7. **D dựng video khi được giao.** Ghép ảnh B, master C và timeline ảnh đã
   căn theo mốc lời của cùng revision. Có thể dựng trích đoạn để duyệt trước.
   MP4, SRT, mốc chương và receipt là đầu ra của D. Phát hành là phạm vi riêng.
8. **Sau lượt mới cải tiến plugin.** Tổng hợp bằng chứng ở mọi bước, kiểm chứng
   nhận xét, thử thay đổi trên bộ kiểm chuẩn, đo chất lượng/thời gian và phát hành
   bản đã được xác minh cho lượt sản xuất sau.

Gate nằm ở việc **đã nhận thẩm định + hoàn tất biên tập sản phẩm + đồng bộ bàn giao**,
không ở một điểm số code chấm nội dung. A báo COMPLETED hoặc PASS nội bộ chưa đủ
để chuyển B trong quy trình này. Khi đã được giao biên tập/chốt theo nhận xét,
không tự thêm một vòng hỏi duyệt cho các chỉnh sửa thường lệ trong phạm vi đó.

Nếu đang chờ nhận xét của một kênh, tiếp tục theo dõi/làm việc đã được giao cho các
kênh khác. Thiếu nhận xét không được tự xem là đã duyệt chỉ vì đã chờ lâu.

## 3. Bản gốc, bản biên tập và nguồn B

Mỗi lần bàn giao cần nhận diện tối thiểu: channel, run ID, phiên bản A, revision
gốc, revision biên tập được chọn, hash script cuối, các tài liệu reviewer và
changelog. Đây là yêu cầu hồ sơ điều phối; không tự ghi các trường mới vào config
bất biến hoặc sửa state engine để ép hợp lệ.

Không sửa trực tiếp TXT rồi đưa B một handoff/canon/hash cũ. Dùng cơ chế revision/
export hiện có đã xác minh; nếu công cụ chưa hỗ trợ một loại nhập sửa thì ghi rõ
khoảng thiếu, không bịa lệnh hoặc nới validator. Không khởi động B trên bộ bàn giao
lệch nhau. Chỉnh sửa sản phẩm không đồng nghĩa được đổi source của một project B
đã tạo: bản nguồn mới cần một revision/project B phù hợp, giữ ảnh/receipts cũ.

## 4. Nhiều kênh và tài nguyên dùng chung

- Desktop có thể điều phối **2–3 kênh A độc lập song song**. Mỗi kênh có workspace,
  project, run ID, container/process và log/checkpoint riêng. Không dùng chung
  project đầu ra hoặc copy state giữa các kênh.
- Đây là độ rộng vận hành, không phải giới hạn độ dài truyện, context, prompt,
  bộ nhớ hay số shot. Worker nội bộ A giữ cấu hình đã duyệt; theo dõi cả tải API
  của các kênh để giải thích chờ/retry, không tự đổi model hoặc effort.
- **B theo một hàng đợi chung giữa các kênh; mỗi thời điểm chỉ một project B hoạt
  động trên MCP/GPU local.** Kiểm cả B đang chạy ngoài chat hiện tại và tình trạng
  MCP trước khi nhận việc mới; MCP idle riêng lẻ không chứng minh không có B khác.
- Kênh nào đã sẵn sàng có thể chạy B trong khi A kênh khác còn chạy hoặc đang chờ
  reviewer. Không cần chờ tất cả A hoàn tất. Không chặn đầu hàng đợi bởi kênh còn
  thiếu thẩm định; ghi rõ thứ tự và lý do chọn kênh đã đủ điều kiện.
- B vẫn giữ các worker chữ nội bộ và GPU queue tuần tự đã có; không đồng thời
  launch nhiều project B để tận dụng GPU. Không tự đổi preset MOSS/TTS hoặc thêm
  kiểm ảnh/reroll nhằm xử lý lịch điều phối.
- Trong từng lượt sản phẩm, A → B → C tuần tự. C không chạy cùng B, kể cả khi có
  thể dùng CPU. Kết thúc tác vụ B và xác nhận trạng thái trước khi tới C; việc
  dừng backend do lượt đó khởi động dùng lifecycle chính thức khi cần giải phóng
  tài nguyên. Không dừng tác vụ/service của lượt khác hoặc tự thay thiết bị TTS.
- Home volume/auth/history Docker được giữ nguyên. Không cài/gỡ hay đổi plugin/
  routing/config chung trong khi các run đang dùng chúng. Kiểm tránh chạy trùng
  trước launch/resume. Nếu mất mạng, dùng cơ chế chờ/checkpoint/resume phù hợp,
  không reset source/repair budget để gọi lại từ đầu.

Ví dụ: A kênh 1/2/3 chạy song song → A kênh 2 được reviewer sửa xong trước → B
kênh 2 chạy → các bản A đã chốt khác vào hàng đợi → B nhận từng kênh tiếp theo.

## 5. Ranh giới sản xuất và cải tiến

Trong chế độ chỉ theo dõi, Desktop không tự viết lại truyện, storyboard, prompt
hoặc sinh ảnh thay plugin. Việc nhập/biên tập sản phẩm A là một bước riêng sau
review theo phạm vi người dùng giao; giữ provenance của mọi thay đổi.

Ghi nhận ngay lỗi/nhận xét về Plugin A vào backlog, nhưng việc A vừa hoàn tất không
phải thời điểm tự nâng cấp Plugin A. Đợi xong toàn bộ quy trình của lượt đã giao
rồi mới nghiên cứu và phát hành thay đổi plugin. Cùng nguyên tắc ổn định phiên bản
áp dụng cho B/C. Chỉ đạo sửa khẩn cấp rõ ràng của người dùng có ưu tiên: giữ
checkpoint, ghi thay đổi phiên bản, kiểm tương thích rồi mới resume; không sửa
âm thầm giữa run hoặc gọi dữ liệu sửa tay là output nguyên bản của engine.

Đợt cải tiến phải tách lỗi kỹ thuật, lỗi chất lượng và sở thích; đối chiếu nhận xét
AI với nguồn/PNG thật. Lần ngược A canon → hồ sơ B → biến thể/reference → prompt
thực → PNG. Sửa ở đúng lớp và kiểm lại các trường hợp đang tốt. Code kiểm format,
ID, hash, phạm vi và mapping; đánh giá nội dung/nghệ thuật thuộc người và AI.

## 6. Áp dụng vào công cụ hiện có

Quyết định này hiện được ghi ở AGENTS và tài liệu vận hành. **Nó chưa thêm một
approval gate tự động vào runtime.** Launcher A+B cũ có thể nối thẳng A sang B;
Desktop phải chọn A-only rồi B-only theo quy trình trên, trừ ngoại lệ được người
dùng chỉ đạo rõ. Không khẳng định một file note tự thay đổi hành vi launcher.

AGENTS ở kho mã nguồn áp dụng cho agent làm việc trong kho đó. File ở
`D:\My Job\Youtube\New_2\codex-novel\AGENTS.md` áp dụng cho Desktop mở các kênh
bên dưới. Khi mở workspace khác, thêm chỉ dẫn đọc tài liệu này vào prompt bàn giao:

```text
Đọc và tuân thủ:
D:\Develop\skill-plugin\codex-novel\StoryEngine\docs\PRODUCTION_AND_IMPROVEMENT.vi.md
Bạn là Codex Desktop điều phối/theo dõi; model Desktop tách khỏi model Docker.
Chạy A riêng, giữ bản gốc, chờ thẩm định ngoài và biên tập sản phẩm trước B.
Các kênh A có thể song song; các project B theo hàng đợi tuần tự.
```

File Windows nằm ngoài mount không tự xuất hiện trong Docker. Desktop phải giao
đúng phạm vi cho CLI/entry point; không dựa vào một đường dẫn AGENTS không tồn tại
trong container. Lượt note này không thay code/plugin, không deploy Docker và
không khởi động tác vụ sản xuất.
