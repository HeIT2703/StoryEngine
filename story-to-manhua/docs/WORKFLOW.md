# Quy trình Visual 2.1

1. Ghim bản lời đọc hoàn chỉnh. Với --novel-project, nhập canon A và kiểm tra revision,
   hash nguồn, hash manifest và danh sách nhân vật trong revision đã commit.
2. AI lập hồ sơ hình ảnh từ nhân vật A và bản truyện. Giữ ID/tên/vai trò/các sự thật
   đã có; ghi nguồn ngoại hình và tách riêng những lựa chọn thiết kế chưa được truyện nói.
3. Phân cảnh cuốn chiếu theo cửa sổ --max-shots (nếu có), rồi tạo các biến thể cần dùng
   và biến thể gốc cùng người. Mỗi ảnh nhân vật một lần: một người trên nền trắng,
   trọn thân, tay trống. Thực thể chỉ là tiếng nói, không có thân thể trong truyện,
   vẫn giữ hồ sơ A nhưng không bị biến thành một người để vẽ.
4. Bảng phân cảnh theo từng câu/ý. Một ảnh chỉ thuộc một câu; câu nhiều hành động có nhiều
   ảnh. Mỗi ảnh có idea_index, idea_summary, vai trò cảnh, góc máy và trạng thái liên tục.
   Intro yêu cầu số nhịp dựa trên ước tính2,5 giây/ảnh, tối thiểu một ảnh/câu. Batch
   intro tối đa6 units, phần chính theo batch_units (mặc định12); chia nhỏ khi tổng
   gợi ý vượt40 shots. Từng ý có quote nguyên văn và char span được xác thực.
5. AI xem PNG reference đã đóng gói, soạn đủ prompt không có quota ký tự; code thêm
   câu bố cục/bề mặt không chữ, không cắt cụt. Gom6 prompt/batch trong cửa sổ24 shots.
   CPU cắt bust/làm dịu viền trắng cho conditioning; ảnh gốc giữ nguyên. Cận tay/chân,
   sau lưng/bóng người không gửi ảnh mặt; nhiều người dùng lưới bust thích ứng số ô.
6. MOSS tạo một PNG mỗi asset. Không duyệt ảnh hay tự sinh lại. Lỗi ảnh được ghi rõ;
   resume chỉ lấy lại kết quả bằng request_id đã gửi, không tạo GPU job thứ hai.
7. Xuất ảnh, gallery, hồ sơ, timeline và usage để C dựng. JSON/SRT/VTT từ audio thực
   có thể được gắn sau mà không gọi AI/GPU hoặc lặp lời kể.

Lệnh: init, run, resume, plan, status, export, pause và attach-timing.
plan chỉ lập hồ sơ/phân cảnh, không cần MCP ảnh. --max-shots N giới hạn mẫu cảnh tích lũy
và số batch phân cảnh cần lập; resume mở rộng từ checkpoint, không sinh trùng.
--intro-brief nhận output/intro_visual_requests.json của C và giữ liên kết request ID.
Không có brief C vẫn phân cảnh theo câu/ý cho toàn bộ phần intro của A.

Trạng thái: PLANNED, BATCH_COMPLETE (đạt trần mẫu), COMPLETED_UNREVIEWED (đủ ảnh),
COMPLETED_WITH_MISSING_IMAGES (có ảnh thiếu), INTERRUPTED hoặc PAUSED.
Không gán PASS cho ảnh chưa kiểm. Code chỉ kiểm schema/ID/nguồn/hash/PNG và bố cục
mỗi ảnh thuộc một câu; AI chịu trách nhiệm về ý nghĩa, cảm xúc và tính đúng cảnh.

JSON/ID lỗi được phục hồi định dạng tối đa hai lần. Các request và stream chữ có
tối đa5 retry bên trong Codex; hết lượt vẫn báo lỗi, không có vòng chờ internet vô hạn.
Project cũ có thể dùng `resume --network-retries 5`, lưu override trong state.
Deadline chữ mặc định0 (tắt) cho dự án mới; có thể cấu hình
--model-timeout-seconds (0 hoặc30–1800). Dự án cũ giữ config. MCP không đặt deadline transport/read.
get_status preflight trước generation_started; lỗi lúc này chưa tiêu lượt sinh.
Giữ checkpoint và trạng thái thật khi có lỗi, không bịa ảnh hoặc lặp vô hạn.

MCP Windows: D:/Develop/MCP/image, phiên bản hiện được đối chiếu 0.7.0.
Endpoint Docker: http://host.docker.internal:8777/mcp. Model moss, model_id
moss_anime_turbo_aio, semantic_whole_image. Dự án khác backend chỉ status/export;
không đổi model âm thầm trong một dự án đã ghim.

Dự án2.0 giữ schema/nhánh chạy cũ; không tự đổi config hay bảng phân cảnh đã lưu.
Từ2.3 không có trần dung lượng input/context/story/handoff do plugin áp đặt. Cast đọc
toàn bộ nguồn một lần; không đổi sang notes vì số ký tự. source_context_v1 dùng JSON
gọn riêng cho transport, chia sẻ profile/variant/location giống hệt qua $ref nội bộ.
Các bảng unit_visual_guidance lớn được tuần tự hóa lossless thành hàng và một danh sách
tên cột; mọi ước tính/segment/rhythm vẫn được giữ và ánh xạ lại bởi prompt transport.
Scene target có art_direction, cast, source, shot, props và continuity; scaffold suy ra
từ các trường đó không được gửi lặp. Biên nhận context ghi logical/packed hash và phép
đóng gói. $ref không chia sẻ pose, biểu cảm, timeline hay reference order giữa các shot.
Các ràng buộc prompt đầu ra của MCP và quy tắc một lần sinh ảnh vẫn áp dụng.

