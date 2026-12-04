# StoryEngine

A/B và engine video cũ có mã nguồn. C âm thanh mới đang được đặc tả riêng.

| Thành phần | Thư mục | Bản hiện hành | Nhiệm vụ |
|---|---|---|---|
| A · Novel | `seed-to-novel-engine/` | 4.9.3 | Truyện theo cảnh, preset 4 giờ và sửa bản thảo theo nhận xét gắn với nguồn |
| B · Visual | `story-to-manhua/` | 3.15.1 | Minh hoạ MOSS và trang duyệt theo mã khung, ảnh thiếu và prompt |
| C · Audio | `storyengine-audio/` | 0.2.1 | Ngọc Huyền Best, SRT, nhạc theo cảnh, master và timeline |
| D · Video legacy | `storyengine-video/` | 0.7.1 | Engine dựng video cũ; chưa tích hợp đầu vào C mới |

Giọng Leda giữ cho cấu hình intro Gemini legacy của D. C mới dùng MCP TTS
`D:\Develop\MCP\tts`, kế thừa một giọng và toàn bộ thiết lập mặc định của MCP;
không đổi giọng theo nhân vật hoặc thêm xử lý làm thay đổi giọng. Xem
[thiết kế âm thanh](designs/storyengine-audio/SPEC.vi.md). C 0.2.1 chạy bằng
launcher Windows và dùng Codex Docker cho các lượt Luna.

Luồng sản xuất đã chốt ngày 16/11/2026: A hoàn tất và giữ bản gốc → Gemini hoặc
Claude thẩm định → biên tập sản phẩm A và chốt nguồn → B tạo ảnh → C tạo âm thanh
theo phạm vi được giao → D dựng video khi importer C được triển khai. **A → B → C
chạy tuần tự trong một lượt**, không ép TTS dùng CPU để chạy cùng MOSS. Sau khi kết
thúc cả lượt mới nghiên cứu/nâng cấp plugin. Codex Desktop/Luna điều phối 2–3 kênh
A độc lập song song; các project B theo hàng đợi tuần tự trên MCP/GPU local.

Đọc [quy trình sản xuất và cải tiến](docs/PRODUCTION_AND_IMPROVEMENT.vi.md) và
[AGENTS.md](AGENTS.md). Launcher A+B lịch sử chưa có gate thẩm định ngoài: theo
quy trình này dùng A-only rồi B-only. Project cũ giữ dữ liệu/hợp đồng đã ghim.
Chi tiết nâng cấp A: [MICRO_PIPELINE.md](seed-to-novel-engine/docs/MICRO_PIPELINE.md).
Các hợp đồng dữ liệu cần giữ khi gộp nằm trong [MERGE_READINESS.vi.md](docs/MERGE_READINESS.vi.md).

## Kiểm tra và đóng gói

Một môi trường Python dùng chung cho cả ba thành phần:

```powershell
& 'D:\Developer\Python313\python.exe' -m venv .venv-dev
& .\.venv-dev\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\Check.ps1
.\scripts\Build.ps1
```

`Check.ps1` chạy lint và bộ kiểm tra có sẵn của từng thành phần. `Build.ps1` tạo ZIP
và SHA256 trong `dist/`. Thư mục này chỉ giữ ba bản phát hành hiện hành.
Các lệnh trên kiểm tra/đóng gói cục bộ; gọi AI và quản lý plugin vẫn chạy trong
Codex Docker cô lập với home volume, auth và lịch sử hiện có.

## Tài liệu và sản phẩm

- Hướng dẫn từng thành phần nằm trong thư mục `docs/` và `skills/` của nó.
- `reports/cleanup-20261110/REPORT.vi.md`: kết quả kiểm tra và dọn dẹp.
- `reports/history-20261110.zip`: báo cáo, số liệu và media thử nghiệm cũ đã giữ lại.
  Đường dẫn trong các báo cáo này là trạng thái lịch sử, không phải cấu hình hiện hành.
- `output/imagegen/`: giữ các ảnh mẫu người dùng đã yêu cầu và thông tin tạo ảnh.
- `docs/archive/original-novel-engine-design.md`: bản thiết kế ban đầu, giữ để tham khảo.

Project truyện, ảnh và video của người dùng tiếp tục ở các workspace YouTube riêng;
không chuyển dữ liệu sản xuất vào kho mã nguồn này.
`reports/`, `output/` và môi trường phát triển là dữ liệu cục bộ, không đưa vào gói plugin.
