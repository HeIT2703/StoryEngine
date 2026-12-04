Current 3.7 delivery policy: see docs/DELIVERY.md (or DELIVERY.md from docs). New projects use two repairs and continue through literary findings to a full draft. Legacy gate behavior below applies only to projects without deliver_draft_v1; resume --complete-draft upgrades them.

# Thiết kế lịch sử V3.1 — tham khảo tương thích

Thiết kế hiện hành4.0 nằm trong MICRO_PIPELINE.md và AUDIO.md. Các mô tả quota độ dài
và gate cũ bên dưới không áp dụng cho dự án mới: length_policy=estimate_only, AI đánh
giá nội dung, hai lượt sửa và xuất bản thật cùng nhận xét. Tài liệu này giữ bối cảnh
lưu trữ V3; không dùng làm hướng dẫn chạy thay cho skill hiện hành.

Trạng thái: ứng viên dùng thực tế; có kiểm thử cơ chế và transport. Chất lượng văn chương
chưa được coi là đã chứng minh chỉ từ unit test hoặc tự chấm của model.

## 1. Mục tiêu và phạm vi

Từ seed nguyên văn, ngôn ngữ, hai thể loại, thời lượng và yêu cầu riêng, tạo bản truyện
có mở đầu định hướng người nghe, xung đột có nhân quả và kết cục hoàn chỉnh. Không ép
mọi thể loại phải có đánh nhau, trả thù hoặc twist. Chỉ thêm 0–4 trope có ích.

`30m/1h/3h/10h` = 2/4/12/40 chương. Số đơn vị mục tiêu = số phút × tốc độ đọc cấu hình.
Tiếng Việt đếm âm tiết phân cách bằng khoảng trắng; EN/DE/KO đếm token khoảng trắng;
JA đếm ký tự CJK/kana và token Latin/số. Mặc định tốc độ là giả định kỹ thuật chưa hiệu
chỉnh, lưu rõ trong báo cáo. Người dùng có thể cung cấp tốc độ đo từ TTS.
Giới hạn ±9% từng có trong V3.1 đã được bỏ; hiện chỉ ước tính. Không hứa audio đúng số phút hoặc máy chạy
xong trong “vài phút”; báo độ dài thật, token và thời gian từng model call.

## 2. Hợp đồng sáng tác

Blueprint khóa câu hỏi trung tâm, xung đột, kết cục, thay đổi của nhân vật và lời hứa cảm
xúc. Nhân vật có động cơ, khuyết điểm và giọng riêng. Quy tắc thế giới quy định giới hạn,
cái giá; hồi sinh chỉ được phép nếu thế giới có cơ chế rõ từ đầu.

Chương một làm rõ ai/ở đâu/áp lực trước mắt/quy tắc liên quan trong khoảng 300–500 đơn
vị đầu, tự nhiên qua cảnh; hành động mở đầu vẫn được phép. Mỗi cảnh có mục tiêu, trở ngại,
thay đổi và chuyển động cảm xúc. Không cấm tuyệt đối kể tóm tắt hoặc cảnh yên lặng.

Luật văn phong nhắm vào hình ảnh cụ thể, quyết định có hệ quả, thoại phân biệt, nhịp đa
dạng và hạn chế lặp. Danh sách câu sáo chỉ là một phần kiểm tra bề mặt. Yêu cầu riêng của
người dùng quyết định ngôi kể/tông/kiểu kết trong giới hạn hợp đồng truyện.

## 3. Dữ liệu và nguồn sự thật

```text
project/
  project_config.json       # đầu vào + provider/model/effort đã ghim; không có key
  seed.txt                  # giữ nguyên byte UTF-8 người dùng đưa
  ssot/
    CURRENT                 # revision + SHA-256 manifest, cập nhật nguyên tử
    revisions/<id>/
      world_and_style.json
      characters.json
      active_state.json
      story_roadmap.json
      commit.json           # parent pointer + checksum từng file + hash cấu hình
      chapter.txt           # chỉ revision hoàn tất chương
      qa.json               # QA + hash đúng bản văn đã chấp nhận
    *.json                  # projection tiện đọc, có thể dựng lại
  temp/
    calls/<request-hash>/   # prompt/schema/response/usage/log đã che key
    work/<chapter-parent>/  # context, checkpoint, draft, QA, số lần sửa
    STOP                    # yêu cầu pause liên tiến trình
    run_status.json
    control.json            # epoch của lần thử mới có yêu cầu rõ ràng
  output/
    chapters/chapter_NN.txt
    full_novel_audio.txt
    story_overview.md
    export.json             # revision, checksum bản ghép, số đơn vị, ước tính phút
```

`CURRENT` và chuỗi revision là nguồn chuẩn. Các file dễ đọc ở đầu `ssot/` và `output/`
là projection; chỉnh chúng không làm đổi canon. Schema hợp đồng được định nghĩa và
kiểm định trong `src/novel_engine/schemas.py`: object đóng, trường bắt buộc, enum,
giới hạn, ID và tham chiếu. Không gọi JSON minh họa là cơ chế validation.

Nhân vật/địa điểm/vật phẩm/fact/thread có ID ổn định. `knowledge[character_id]` và
`audience_known` độc lập. Facts thể hiện sự thật trong canon; niềm tin sai chưa có mô
hình dữ liệu riêng. Roadmap là kế hoạch, không được trộn vào sự kiện đã diễn ra.

## 4. Luồng thực thi

1. `init`: kiểm tra đầu vào, lưu seed và cấu hình; không gọi model.
2. Một Blueprint call lập thế giới, nhân vật, ending, threads và spine. Truyện 2/4/12
   chương có beats đầy đủ. Truyện 40 chương có toàn bộ spine, chi tiết từng arc 10 chương.
   Project mới 3.3 có thêm developmental review độc lập so với seed: lưu lời hứa người đọc,
   kiểm tra cơ chế kết cục và setup. Tối đa một plan repair rồi review lại; checkpoint không
   lặp nội dung đã hết ngân sách và không commit foundation bị từ chối.
3. Arc agent bổ sung cảnh và giữ ý nghĩa goal/conflict/turn/consequence của spine;
   code không so khớp câu chữ. Reviewer kiểm tra hướng nhân quả theo hợp đồng truyện.
4. Lắp context hiện tại: quy tắc, cast cần dùng, registry và trạng thái, tri thức,
   threads và đủ nguyên văn/summary các chương đã commit. Từ4.6 không áp cửa sổ nhớ
   hoặc trần prose/summary; view compact cũ chỉ phục vụ fingerprint checkpoint.
5. Writer tạo chương, code chuẩn hóa định dạng trước QA và đếm độ dài thật.
6. Một Reviewer agent call quyết định logic, văn chương và trích delta có bằng chứng ngữ nghĩa.
7. Nếu cần sửa, tối đa một Repair call mặc định, sau đó Review/extract **mới hoàn toàn**.
   Hết ngân sách thì NEEDS_ATTENTION; không commit hoặc tự gọi lại vô hạn.
8. Code áp dụng quyết định reviewer và kiểm tra cấu trúc dữ liệu, dựng state ứng viên,
   commit snapshot và dựng lại export. Nếu chỉ sai tham chiếu, ngân sách sửa dùng cho
   một lượt hiệu chỉnh reviewer, không viết lại văn xuôi.
9. Project 3.3 sau đủ chương có lượt biên tập toàn truyện chỉ đánh giá nội dung, không trích
   canon và không xem điểm QA cũ. Đọc đủ nguyên văn bản thảo; mọi chương đều nằm trong
   coverage. Từ4.5 không chia/cắt nguồn bằng ngưỡng dung lượng context.
10. Audit được ghim bằng hash bản thảo và commit revision `editorial` giữ nguyên state.
    Minor cho COMPLETED. Major cho EDITORIAL_REVIEW_NEEDED với bản đầy đủ và báo cáo đã export;
    đây là checkpoint biên tập. Từ 3.4, nếu budget cuối còn một lượt, agent lập kế hoạch sửa
    toàn truyện và sửa các chương cần thiết một lần. Mọi chương được QA/trích canon lại trên
    nhánh riêng; sau một lượt đọc cuối, chỉ nhánh đủ chương/canon hợp lệ mới được chuyển
    CURRENT nguyên tử. Lịch sử gốc vẫn được giữ. Audit còn major sau sửa không mở vòng hai.

Đường chạy thuận lợi 3.3 với một context biên tập: `30m=7`, `1h=11`, `3h=27` model calls.
Tổng quát: `2N + 2 + A + E` (N chương, A lượt chi tiết arc, E lượt biên tập gồm cả tổng hợp).
Truyện dài cần nhiều context biên tập; bản cũ giữ số call và policy đã ghim. Mỗi plan/prose
repair thêm hai calls.
Sửa toàn truyện nếu cần thêm một plan call, K call sửa cho K chương, N call review/canon
và E call đọc lại (có thể thêm một hiệu chỉnh tham chiếu trên cùng prose). Đây là một vòng
biên tập có nhiều call, không phải tự lặp sửa vô hạn. Không có cam kết
số call tối đa bằng con số thuận lợi. Transport không tự retry lỗi mạng/schema; `resume`
có thể thử lại một call chưa thành công. `--retry-failed` tạo epoch mới cho nội dung bị từ chối.

## 5. Cổng chấp nhận

- Structured output phải qua JSON Schema, tiếp đến kiểm tra tham chiếu và tính toàn vẹn.
- Độ dài chỉ là số liệu ước tính: không có ngưỡng chặn, không sửa để đạt số lượng chính xác.
- Reviewer agent PASS và không có major/critical issue. Lỗi nhỏ được lưu để tham khảo.
- Reviewer đánh giá grounding, nhân quả, kết truyện, hồi sinh và payoff theo ý nghĩa.
  Các điểm số/cờ chẩn đoán không tự tạo thêm cổng số học trong code.
- Quyết định vai trò nhân vật, xử lý tên trùng và giữ ý nghĩa dàn ý thuộc về agent;
  code chỉ yêu cầu ID duy nhất và tham chiếu dữ liệu hợp lệ.
- Delta là sự kiện reviewer xác nhận có trong bản văn; evidence là trích đoạn hoặc mô tả
  cảnh. Code không so khớp nguyên văn và không tự quyết định sự thật văn học bằng heuristic.
- Tri thức không trỏ fact/nhân vật lạ; vật phẩm có owner hợp lệ, số lượng không âm;
  nhân vật mới có trạng thái. Nhiều sự kiện học hỏi cùng nhân vật được gộp theo fact ID.
- QA lưu hash văn bản và context; chỉ bản đó được commit, không làm sạch thêm sau QA.
- QA lưu effective_verdict, quyết định thô của reviewer, lý do chặn và metrics ước tính.
- Audit toàn truyện lưu trong revision có checksum cùng coverage, metadata call và hash bản văn.
  `complete=true` nghĩa đã đủ chương; `editorial_ready=true` nghĩa AI editor chấp nhận.

Model có thể quên sự kiện hoặc tự chấm cao. Người đọc/nghe vẫn là bằng chứng cho độ hay;
kiểm tra cấu trúc bằng code không được coi là biên tập nội dung.

## 6. Giao dịch, gián đoạn và khóa

Ghi bốn JSON, văn bản và QA vào staging; fsync; ghi manifest checksum; rename thành
revision bất biến; fsync thư mục; cuối cùng replace `CURRENT` nguyên tử. Mất điện trước
pointer: đọc revision cũ. Sau pointer: revision mới đầy đủ đã có trên đĩa. Staging/orphan
không được tự nhận làm canon. Tính bền cuối cùng phụ thuộc filesystem thực thi fsync/rename.

Khóa file bằng kernel (`flock`/`msvcrt`) tồn tại suốt runner, tự giải phóng khi tiến
trình chết. Không xóa lock theo PID vì PID có thể khác giữa container.
Checkpoint chứa hash context/parent, draft và số repair. Call thành công có cache theo
prompt/schema/provider/model/effort/attempt. Resume tái dùng đúng đầu vào, không tiêu
thụ lại call đã thành công. Corrupt checksum dừng trước khi gọi model tiếp.

Export là projection, không cần giao dịch cùng canon. Từng file ghi nguyên tử;
`export.json` ghi cuối và khớp hash manuscript/revision. Khi dừng giữa export, `resume`
hoặc `export` dựng lại. Không coi complete manuscript là sẵn sàng khi export còn lệch.

## 7. Tốc độ và context

Từ4.5 không có trần dung lượng context/seed/rules/history do plugin áp đặt. Các trường
cap cũ không được sử dụng. Context theo vai trò; full-story review/edit/framing nhận
đủ văn bản nguồn, scene writer nhận canon và phần chương trước đã viết. Request
compiler loại bản sao world/findings/seed/cảnh kế tiếp và dùng JSON gọn riêng cho
transport. Extractor giữ văn thật/canon/registry, bỏ craft guidance và plan tương lai.
Kho canon, storage serialization, config và fingerprint checkpoint không bị sửa.
Biên nhận context ghi nguồn và phép đóng gói; không cắt fact hay tạo thêm call nén.

## 8. Transport và Docker

`codex exec` 0.166.0, Linux node/uid1000, env-key ProxyPal hiện có. Mỗi call dùng cwd,
HOME và CODEX_HOME tạm, không copy auth.json, không nạp user config/rules/host skills;
chỉ whitelist provider/model/effort và biến env-key cần thiết. Tắt shell, agents,
plugins, hooks, apps/browser, image/computer tools, memories và retry vô hạn.
Từ4.0.1 plugin không áp idle/total timeout khi chờ model; pause/interrupt dừng process
group; log che key. Đây là cập nhật vận hành thay cho timeout hữu hạn của thiết kế cũ.

Không đổi model/provider để che lỗi upstream. Auth hiện hỗ trợ custom provider
`responses` dùng env-key/no-auth; không nhập cơ chế login của Codex Windows.
CLI phân biệt CLIENT_AUTH, UPSTREAM_AUTH, MODEL_UNSUPPORTED, RATE_LIMIT, MODEL_TIMEOUT,
MODEL_OUTPUT_LIMIT, MODEL_SCHEMA, CORRUPT, PLAN_QUALITY_GATE và QUALITY_GATE.

## 9. Tiêu chí kiểm chứng và giới hạn

Kiểm thử fixture bao phủ sửa rồi QA lại, delta cũ, crash hai phía pointer, checksum,
lock hai tiến trình, checkpoint, hết repair, payoff, tri thức và export phục hồi.
Live smoke chỉ xác nhận model thật trả JSON qua transport. Không viết truyện mẫu vào
project của người dùng để kiểm tra cài đặt. Đánh giá văn chương sau này cần nhiều seed,
chấm mù bởi người đọc/nghe và đo TTS thực; không suy ra từ fixture.

V2 SQLite không tự chuyển đổi. Giữ project cũ nguyên trạng, dùng thư mục V3 riêng.
Plugin tạo manuscript chứ không gọi dịch vụ giọng nói, xuất bản hoặc gửi nội dung đi nơi khác.
