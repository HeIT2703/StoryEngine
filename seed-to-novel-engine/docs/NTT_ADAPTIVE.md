# Chạy Plugin A với NTT Codex và Sol High theo vai trò

Dùng profile A-only [novel-nttcodex-adaptive-routing.json](novel-nttcodex-adaptive-routing.json) trong Docker.
Sao chép profile vào hồ sơ lượt mới, lưu SHA-256 và mount chỉ đọc. Đặt
`STORYENGINE_ROUTING_FILE` trỏ vào snapshot. Giữ hai khóa từ cơ chế env của Docker.
Dùng entry point A và thêm `--request-memory focused` cho lượt mới.

Từ 4.11.10, lúc có tác vụ model đầu tiên, engine lưu route đã kiểm (phần dùng bởi A)
và checksum vào `temp/provider-routing.snapshot.json`. Resume đọc bản ghim này.
Project cũ chỉ ghim được config dùng lúc tiếp tục lần đầu bằng bản mới, vì vậy
launcher vẫn phải cung cấp đúng snapshot lịch sử ở lượt đó. Ledger ghi checksum
route cho dispatch mới, kèm chương, cảnh hoặc nhóm nếu tác vụ cung cấp.

Mỗi lượt model có receipt `attempts/<id>/received.json` liên kết ledger. Khi
resume, lượt bị ngắt sau lúc receipt đã ghi được hạch toán một lần. Engine có
thể dùng lại phản hồi đã nhận nếu qua schema, kiểm ký tự và kiểm của tác vụ.
Lượt đứt trước khi có receipt giữ usage ở trạng thái chưa xác định.

## Tuyến model

- NTT GPT-6.1 Sol Medium mặc định, gồm viết cảnh thường, QA từng chương,
  audit từng nhóm và sửa các ID reconcile.
- NTT GPT-6.1 Sol High cho duyệt dàn ý, cold open, tổng hợp audit nhân quả,
  lập kế hoạch biên tập toàn truyện và chọn edition. Các vai trò viết/sửa
  cảnh chỉ dùng High ở chương cuối qua `closing_roles`.
- ProxyPal GPT-6 Luna High cho trích canon, sửa canon và outro.
- Profile giữ Responses, schema native và bản schema đầy đủ trong prompt.
  Code giữ kiểm tra theo cấu trúc và ID. Kết luận văn chương thuộc reviewer.

## Nguồn và vòng sửa

`--request-memory focused` ghim `focused_sources_v2` cho lượt mới. Writer và
QA có canon đầy đủ, các tóm tắt, chương liền trước và đoạn nguyên văn theo
thực thể hoặc trích dẫn. Khi reviewer nêu khoảng đoạn còn thiếu, engine xác
minh tọa độ trong chapter catalog, bổ sung nguyên văn cùng hash và offset.
Nếu các đoạn cụ thể vẫn thiếu hoặc reviewer không thể khoanh vị trí, lượt
tiếp theo có thể yêu cầu lịch sử đầy đủ bằng lý do rõ. Lịch sử vẫn lưu nguyên.

Policy focused v2 thử bản vá theo đoạn trước khi viết lại cả cảnh. Hai cảnh
có ranh giới bị kể lặp được giao cùng nhau. Khi QA báo lỗi cả chương nhưng
thiếu số cảnh, một tác vụ nhận nhóm cảnh của chương để chỉ ra đoạn cần vá.
Reviewer có thể yêu cầu viết lại riêng cảnh có vấn đề lớn. Engine giữ QA
toàn chương sau mỗi vòng sửa và ngân sách đã ghim.

## Audit và phục hồi

Hai nhánh audit vẫn đọc đủ thân truyện theo nhóm. Kết quả từng nhóm có thể tái
dùng theo hash. Tổng hợp v2 sử dụng source issue ID có sẵn trên từng finding.
Model có thể yêu cầu đọc thêm đúng một lượt theo các khoảng đoạn cụ thể. Nếu
tổng hợp hợp lệ về nội dung nhưng bị thiếu, trùng, hoặc trỏ một finding major
vào minor, engine giữ báo cáo tổng hợp và chỉ gửi các finding chưa được xử
lý cho vai trò `audit_finding_reconcile`. Nếu lượt đó trả tiếp lỗi kỹ thuật
về cấu trúc hoặc tham chiếu, finding gốc giữ nguyên và còn là việc cần sửa.
Các sự cố mạng và hủy vẫn qua cơ chế resume của engine.

Checkpoint cũ giữ seed/routing, phạm vi bộ nhớ đã ghim và edition đã commit.
Các nhóm audit đã đọc có thể tiếp tục sử dụng. Khi audit còn dang dở, bước tổng
hợp tạo mới theo hợp đồng v2, tách khỏi cache tổng hợp v1. Phase có thể là
`COMPLETED_WITH_FINDINGS` nếu cấu trúc tổng hợp vẫn không thể phục hồi.
Nếu một nhánh chưa xong ở tầng đọc nhóm hoặc chưa có report hợp lệ, chạy
resume theo checkpoint hiện có sau khi điều kiện gây lỗi đã được xử lý.

## Chỉ số cần giữ khi chạy dài

So với baseline cùng truyện/role: input cả các lượt mở rộng, dispatch trên
mỗi chương, số cảnh phải viết lại toàn bộ, finding giữ nguyên do reconcile
thất bại, số lượt trên 120 giây và thời gian thực. Chấm mù đoạn nối, đấu trí
và cao trào, xác minh bằng nguyên văn các lỗi canon bị bỏ sót và lỗi mới.
`--request-memory full` là cách chạy đối chứng với lịch sử đầy đủ.
