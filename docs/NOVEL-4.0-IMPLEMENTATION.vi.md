# StoryEngine Novel 4.0 — quyết định triển khai

Nguồn yêu cầu: đặc tả người dùng gửi ngày 11/11/2026, nền 3.9.0.

Cập nhật4.0.1 theo yêu cầu sau lượt chạy thật: gỡ toàn bộ idle/total timeout do Plugin A
áp khi chờ model, gồm cả legacy resume và doctor --live. Giữ pause, log thời gian/usage
và quy trình xử lý lỗi do CLI/provider trả về.

- Dự án mới: `micro_scene_v1`, `audio_script_3part_v1`. Dự án cũ giữ cấu hình và nhánh chạy đã ghim; nâng audio phải có cờ riêng.
- AI thiết kế thế giới → lộ trình → phản biện → patch có giới hạn; viết 3–5 beat/chương, phản biện văn học rồi mới trích trạng thái. Hai lượt sửa cục bộ, hai vòng sửa toàn truyện.
- Python kiểm tra schema, ID, hash, trạng thái và lưu trữ. Không chấm văn, không tự đặt tình trạng/vị trí nhân vật, không thay từ để né chính sách quảng cáo.
- AI chọn bản sửa tốt hơn. Không dùng công thức điểm phạt để quyết định chất lượng. Bản không được chọn vẫn được giữ để kiểm toán.
- Chỉ tái sử dụng QA/trạng thái khi đầu vào phụ thuộc thực sự giống nhau; thay đổi canon phải kiểm tra lại nội dung các chương phía sau.
- Intro/outro tạo từ bản truyện đã hoàn tất và gắn hash toàn thân truyện. Không thay canon. Audio có offset, hash, chunk và nhịp nghỉ ngoài lời đọc; thời gian chỉ ước tính.
- Cache giữ đủ fingerprint nhà cung cấp, model, effort, prompt, schema và phiên bản giao thức. Có ledger thất bại/timeout/cache, token thiếu được ghi unknown.
- Không hứa tốc độ API, tỷ lệ cache hoặc được bật kiếm tiền YouTube. Không tự chạy lại truyện thật, TTS hay tạo ảnh khi kiểm thử nâng cấp.

Phạm vi phát hành gồm bộ chạy A và điều chỉnh hợp đồng bàn giao cần thiết cho B/C; không hợp nhất ba plugin ở lượt này.
