# Vận hành hiện hành — Visual 3.18.0

Các policy mới, khả năng đọc trạng thái và chuẩn bị partition kế được mô tả tại
[UPGRADE_3_15.md](UPGRADE_3_15.md). Project cũ giữ nguyên hợp đồng đã ghim; các
cơ chế supervisor, repair và bảo toàn receipt bên dưới vẫn áp dụng.

Đọc tài liệu này trước các mô tả lịch sử. Runtime: Codex CLI Linux0.166.0, image
codex-proxypal-local:0.166.0, node/uid1000, CODEX_HOME=/home/node/.codex, volume
codex-proxypal-7964d6b385d0-home. Project B mới của Kênh A chọn profile
`ntt-sol-tiered-v1`, còn project đang dở tiếp tục theo profile đã lưu.
MOSS giữ preset và một generation/asset.

## Khởi động và gián đoạn dịch vụ

Lệnh `run` mới khởi tạo project đúng một lần rồi supervise. `resume` cũng được
supervise mặc định. Lệnh `supervise` dùng cho project đã có; chỉ bỏ pause ban đầu
khi người dùng tường minh chọn --resume-paused. Resume tường minh cho phép tiếp
tục một pause trước đó; pause mới trong lúc chạy/chờ luôn được tôn trọng.

```sh
/opt/novel-venv/bin/python <plugin>/scripts/illustrate.py run --project <B> --novel-project <A>
/opt/novel-venv/bin/python <plugin>/scripts/illustrate.py supervise --project <B>
/opt/novel-venv/bin/python <plugin>/scripts/illustrate.py doctor --project <B>
```

Không dùng --max-shots cho production đầy đủ. --single-attempt là chẩn đoán tường
minh, trả lỗi dịch vụ ngay thay vì supervise. Không reset project để retry.

Supervisor có lock riêng và lưu episode trong supervision/attempts, trạng thái ở
supervision/status.json. Mất mạng/provider/MCP tạm thời chuyển WAITING_PROVIDER hoặc
WAITING_MCP, chờ có backoff rồi tiếp tục cùng checkpoint. Khoảng giữa các lần thử
không phải deadline; active request không bị hủy vì CLI im lặng. Không tự retry auth
sai, dữ liệu hỏng, nguồn đổi hoặc lỗi nội dung không thể phục hồi. User pause kết
thúc vòng tự chờ; episode crash thiếu số đo được giữ unknown khi resume.

Engine luôn truyền model timeout0, dù config cũ thiếu field hay từng ghi300. Cờ
--model-timeout-seconds còn được đọc để tương thích nhưng không bật deadline.
Không sửa preset, cấu hình TTS hoặc API/auth toàn cục.

## Cảnh lỗi và công việc độc lập

PLAN_CHALLENGE/STORYBOARD_BLOCKED là vấn đề theo task. Pool tiếp tục công việc
độc lập. Các scene cùng timeline dùng chung actor/prop/location sau vùng tranh
chấp được xem là dependency bảo thủ và giữ khỏi dispatch ảnh mới. Editor đọc cả
phạm vi liên quan, không chỉ câu gây tranh chấp.

Plan không thay trong khi wave cũ còn worker/GPU in-flight. Các việc độc lập được
drain và lưu receipt trước khi chốt revision của editor. Đây là lựa chọn nhất
quán, không phải hứa editor và mọi job cùng sửa một plan live. Render queue giữ
snapshot plan lúc nhận job; adopt kiểm lại fingerprint của plan hiện hành. Prefix
đã commit không bị relink. Job sau lỗ hổng chỉ ở cache/staging, chưa được ghép sai
thứ tự. Dependency không xác định chắc được giữ bảo thủ, không tự suy luận nội dung.

Lỗi toàn run như source/hash hỏng, pause hoặc dịch vụ gián đoạn vẫn ngừng dispatch
mới phù hợp; lỗi fatal trong lúc drain được ưu tiên chuyển đúng ra supervisor.

## Ngân sách sửa và danh tính

Stable task identity bỏ global plan stamp, feedback giải thích KEEP và metadata
case; vẫn giữ toàn bộ local source/scene facts, config, model/provider/effort và
reference hashes. Journal cũ chỉ được kế thừa khi filename chứng minh những dữ
liệu đó; history cũ không bị ghi đè. Accepted results luôn được kiểm nguồn lại.

Task bị chia nhỏ mang cùng repair_case. Có tối đa hai cơ hội sửa định dạng được
reserve bền vững trong calls/recovery-cases. Child không tự nhận thêm hai lượt.
Reservation pending do mất mạng được dùng lại khi resume, không tiêu slot lần hai.
Lỗi root shape/syntax không chẻ nguồn để thử lại cùng lỗi. Những lỗi coverage có
thể giữ phần đúng và tạo task nguồn nhỏ hơn; một task con mới có thể cần initial
authoring, nhưng không được tự cấp lại cơ hội sửa. Số dispatch và số cơ hội sửa
được báo riêng, không coi nhiều request là một request.

Hai resolution biên tập nguồn vẫn là ngân sách semantic riêng theo issue, được
liên kết vào cùng case khi có scope. Không đặt lại cả hai ngân sách khi thêm lời
giải thích. Sau KEEP, journal challenged được mở lại với feedback mới và ngân sách
giữ nguyên; không trả lại challenge cũ mãi. Sau REVISE, local facts thay đổi thật
tạo tác vụ revision mới có provenance. Không tự gộp tranh chấp khác nhau chỉ vì
các range giao nhau. Hết khả năng phục hồi thì giữ phần độc lập đã xong và bằng
chứng; chưa báo production complete khi còn thiếu nguồn/ảnh.

## Model và chất lượng

Mỗi request có OPERATION_BRIEF_JSON, toàn bộ schema native trùng bản inline, mẫu
JSON được kiểm schema, field guide và nguồn/hồ sơ thực. Brief giải thích A→B→C,
phạm vi, thẩm quyền dữ liệu, phần engine dẫn xuất, cách escalation và ví dụ khó.
Lượt sửa cuối yêu cầu đọc lại từ nguồn và sửa đúng nguyên nhân, không lặp grouping
cũ. Các ví dụ nghiệp vụ không phải đáp án để copy. Không cắt nguồn hoặc đặt trần
prompt để giảm chi phí. Project A-linked mới dùng raw frame v8 với loại chủ thể/crop;
project cũ giữ v7 hoặc schema đã ghim, không viết lại storyboard cũ.

Code kiểm format, ID, scope, anchors, coverage, hash và mapping. Agent đánh giá ý
nghĩa/kế hoạch. Không tự sửa văn A, đoán diễn biến hoặc nới kiểm tra để ép PASS.

## Receipt MOSS và bàn giao C

Mất phản hồi sau dispatch: query request_id gốc. started/pending/queued/running/rendering
là MCP_PENDING, supervisor chờ rồi lookup. not_found là chưa có claim, không phải
GPU đang chạy. Chỉ khi MCP quảng bá durable_claim_v1, engine gửi lại đúng ID và
tham số gốc (kể cả seed trước khi adopt staged asset), server claim một lần.
MCP cũ không có bảo đảm này trả NEEDS_ATTENTION thay vì chờ vô hạn. Lỗi đầu vào
MCP_INPUT không tự retry. failed_or_interrupted là lỗi đã biết, không được tự sinh lại. PNG được phục
hồi phải đúng SHA, reference/preset và request. Một kết quả không tìm được hoặc
lỗi vĩnh viễn vẫn là thiếu asset, không giả thành đã có ảnh.

Thực thi complete, sẵn sàng cho C và ảnh đã được kiểm nội dung là ba khái niệm.
Supervisor không ghi completed production khi còn missing assets. Sample/preview
giữ phase partial/preview. C tiếp tục kiểm đủ source và ảnh. MOSS vẫn dùng semantic
whole-image conditioning, không bảo đảm khóa mặt/giải phẫu tuyệt đối; không thêm
image QA/reroll hay đổi sampler.

## Doctor, usage và xác nhận

doctor chỉ đọc project và capability MCP; không gọi model hay sinh ảnh. Nó báo
route thực từng role và availability của biến môi trường mà không in key, cùng
checksum release nếu chạy từ package đã build. Môi trường dev thiếu manifest được
ghi chưa xác minh, không đoán thành pass.

usage_report tách logical dispatch/token theo provider/model/effort, reuse, repair
reservations, editorial resolutions và supervisor episodes. Reserved chưa trả
response khác với đã trả. Cached input thuộc input, reasoning thuộc output. HTTP
wire count/first-byte chưa đo được thì để unknown; call trên120s không tự là524.
User rates NTT:200–500đ/triệu input, cached cùng giá, output miễn phí; desktop quota
không nằm trong ledger Docker.

Kiểm thử có fault injection: độc lập tiếp tục, dependency giữ chờ, KEEP không
reset, crash trong repair, pending image qua restart, auth/pause không blind retry,
và config timeout legacy. Kết quả fixture không chứng minh mọi ảnh đẹp hay đạt
mục tiêu video3h/pipeline6h; cần lượt production có số đo riêng.

## Bàn giao đã xác minh trong Visual 3.18

Launcher resume dùng profile trong checkpoint. Cờ `--text-model-profile` của
CLI chỉ dành cho trường hợp chủ động đổi tuyến của project. Cờ
`--network-retries` ghi đè số retry HTTP và stream của tuyến hiệu lực, kể cả
khi bằng 0. Mỗi receipt trong `calls/attempts` ghi policy thực tế và mốc sự
kiện CLI quan sát được. Các mốc này dùng để chẩn đoán lượt chờ. Đo HTTP first
byte và số request HTTP cần log ở lớp transport.

Chạy kiểm bàn giao với manifest B đã duyệt. Lệnh chỉ đọc các PNG và receipt
tham chiếu, kiểm đủ slot và SHA-256, rồi trả trạng thái tệp và trạng thái căn
audio riêng.

```text
illustrate.py verify-delivery --project B --manifest-sha256 B_SHA256
```

Khi C xong, dùng WAV lời kể gốc của C và timing từ ONNX để xuất timeline ghép
riêng. Các mốc giữa câu chia theo trọng số đã duyệt trong B. Chữ do B yêu cầu
hiện trong ảnh được xuất thành `text_overlay_cues` để biên tập khi dựng.

```text
illustrate.py align-audio --project B --manifest-sha256 B_SHA256
  --timings C/voice/audio/subtitle_timing.json --narration C/voice/audio/narration.wav
  --output C/visual-timeline.json
```

Kênh A thực hiện hai lệnh này trước và sau C. Timeline chứa hash nguồn A,
manifest B, báo cáo timing và WAV C. D legacy chưa nạp timeline này để render.

