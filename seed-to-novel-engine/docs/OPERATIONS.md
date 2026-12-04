Since4.5.0, no plugin context/input-size cap is enforced, including old projects.
Whole-source tasks retain full prose; no length-triggered summary replacement occurs.
source_context_v1 compiles a separate outgoing packet, sharing exact duplicate world,
findings, anchors and following scenes with request-local references. State extraction
receives actual prose/canon/IDs without craft or future-plan instruction packets.
Storage dumps, config bytes and logical checkpoint hashes remain unchanged. Saved
successful calls stay reusable; only unsent calls render the new packet. Each new call
writes context_receipt.json (logical/packed hashes, sizes and transformations). This
uses no extra model call. The actual provider may return UPSTREAM_CONTEXT; preserve
its error honestly instead of retrying the same data as a JSON formatting problem.

Since4.4.0, extended canon records typed item custody. The legacy owner_id field is
the current holder anchor: registered character, registered storage location, or
unowned when the prose establishes no holder. It does not establish legal ownership.
custody_ref stores the exact reference type; no clerk/transfer is invented by Python.
Reference repair receives exact paths, bad values and allowed IDs, plus the BEFORE-
chapter registry. A repair version in the task context bypasses obsolete failed
repair cache entries; saved prose, source inputs and prior revisions remain intact.
An update referencing an item declared in the previous extraction retains that exact
agent-authored declaration, rather than losing it between attempts.

After two unsuccessful item-only corrections under deliver_draft_v1, the engine may
retain unresolved holder IDs as custody_ref.kind=unresolved or retain an orphan update
in pending_item_changes with its original evidence and source chapter. These records
are explicitly uncertain, not new facts or fabricated valid IDs. Following agents
receive them; delivery_report.state_integrity and visual_handoff.state_uncertainties
report them. The complete draft can be delivered with findings; editorial_ready stays
false. Invalid named-character/status data, corrupt hashes and source outages are not
silently waived. Resume the same project after fixing the real cause.

Since4.0.1: model calls have no plugin idle/total waiting deadlines, including legacy
resumes and doctor --live. Pause/interrupt still stops the active child. Old timeout
receipts stay in the ledger; a provider-returned failure is handled normally.
See MICRO_PIPELINE.md and AUDIO.md. PLAN_READY resumes without redesign.
AUDIO_SCRIPT_PENDING means the body is preserved but framing is incomplete; resume
finishes it. CIRCUIT_OPEN follows five consecutive failures; inspect upstream, then
resume --retry-failed for an explicitly requested fresh attempt. Export alone is
read-only with respect to AI except --upgrade-3part-audio. Legacy behavior below applies
to projects pinned to older policies; resume --complete-draft upgrades completion only.

# Vận hành V3

Luôn dùng project bên ngoài thư mục plugin và cùng đường dẫn khi resume. Seed/config
được ghim; không chỉnh file để đổi model hay nội dung một project đang viết.

| Trạng thái/lỗi | Cách xử lý |
| --- | --- |
| INITIALIZED | `resume --project ...` khi người dùng muốn bắt đầu viết |
| RUNNING | `status`; runner đang giữ lock, tránh mở runner thứ hai |
| INTERRUPTED / PAUSED | `resume` dùng checkpoint và prefix đã commit |
| EXPORT_PENDING | `export` hoặc `resume`; không gọi lại model nếu đã đủ chương |
| QUALITY_GATE | Đọc `temp/work/.../qa.json`; sau yêu cầu thử mới dùng `resume --retry-failed` |
| PLAN_QUALITY_GATE | Đọc `temp/design/checkpoint.json`; kế hoạch đã dùng hết một lượt sửa. Không tự viết truyện hoặc bỏ yêu cầu seed |
| PLAN_DATA | Với 4.11.6, dùng `resume --project ...` để tiếp tục bước kiểm tham chiếu. Resume có thể mở một vòng theo hợp đồng V2 cho nguồn có hai bản vá V1 đã bị bác, giữ lịch sử V1 và các kết quả thiết kế. Xem `temp/micro_design/validated_checkpoint.json`, `reference_repairs/` và `validation/`. Sau khi đã hết vòng V2, chỉ dùng `--retry-failed` khi được giao thử lại và đã xem lý do bác. Ngân sách biên tập độc lập với lượt vá dữ liệu. |
| EDITORIAL_PENDING | Đã đủ chương; `resume` đọc checkpoint để hoàn thành lượt biên tập toàn truyện |
| EDITORIAL_REVIEW_NEEDED | Bản đầy đủ và báo cáo đã export. Nếu hết một lượt sửa cuối thì báo việc còn lại, không lặp tiếp |
| MODEL_SCHEMA / CANON / PLAN | Đọc response/QA; thử nội dung mới bằng `--retry-failed` nếu được yêu cầu; không sửa canon |
| CLIENT_AUTH | Biến env-key chưa có trong container; dùng env-file Docker hiện có |
| UPSTREAM_AUTH / MODEL_UNSUPPORTED | Báo lỗi tuyến ProxyPal; giữ nguyên model và cơ chế auth |
| MODEL_OUTPUT_LIMIT | Phản hồi bị cắt ở giới hạn token; rút gọn hướng dẫn/phạm vi đầu ra rồi resume một lần có chủ đích; không lặp request y nguyên |
| RATE_LIMIT / MODEL_TIMEOUT / MODEL_FAILED | Kiểm tra provider rồi `resume`; không tự chạy vòng retry |
| CORRUPT | Dừng ghi; giữ nguyên dữ liệu, dùng bản sao lưu hợp lệ để phục hồi thủ công có kiểm tra |
| UPSTREAM_CONTEXT | Provider từ chối context đầu vào; không có trần local, không ngụy trang lỗi thành format retry |
| LEGACY_PROJECT | Không mở project V2 bằng V3; tạo project V3 mới, giữ nguyên dữ liệu V2 |

3.3 bật `editorial_policy=agent_reviews_v1` cho project mới. Dự án cũ không bị đổi config
hay tự phát sinh call. `editorial-review --project ...` chủ động thêm audit cho bản đủ chương.
Audit được commit thành revision chỉ chứa trạng thái canon giữ nguyên và báo cáo có checksum,
ghim đúng hash bản thảo/phạm vi từng chương. Output có `complete` cho số chương và
`editorial_ready` cho kết luận agent; điểm số không phải ngưỡng code. Từ 3.4, budget mặc định
cho phép một vòng sửa toàn truyện: plan sửa, prose mỗi chương bị ảnh hưởng một lần, review
và trích canon mới, rồi audit lại toàn bộ. Nhánh ứng viên ở temp/final_revision được kiểm tra
đầy đủ trước khi CURRENT chuyển nguyên tử; nhánh gốc giữ nguyên và có pointer nguồn trong
manifest nhánh mới. Dừng giữa chừng resume không gọi lại bước đã xong. Sau vòng này vẫn
có major thì xuất bản sửa với EDITORIAL_REVIEW_NEEDED; không có vòng thứ hai tự động.
Legacy chỉ sửa khi gọi `editorial-review --revise-once`. --retry-failed không reset budget cuối.

Project từ 3.6 ghim `final_revision_scope=all_findings_v1`: gom tất cả nhận xét đã commit
của QA chương cùng các phát hiện audit cho agent lập kế hoạch. Lỗi minor cụ thể cũng có
thể được sửa trong cùng lượt cuối. Agent có thể xác nhận không còn lỗi cần xử lý và giữ
edition cũ; checkpoint lưu quyết định đó để resume không lập kế hoạch lặp lại. Project
cũ giữ scope đã ghim và không tự có thêm vòng sửa khi nâng plugin.

Lượt cuối có một hiệu chỉnh state_delta bằng agent `state_repair` nếu văn chương đã PASS
nhưng tham chiếu sai. Role này không chấm lại nội dung hay sửa prose. QA lưu cả literary_report
gốc và state_repair_call; diagnostic chỉ rõ ID/địa điểm sai. Vẫn lỗi thì giữ edition nguồn,
không tự cấp thêm lượt hiệu chỉnh hoặc viết lại.

`validate` kiểm tra toàn bộ chuỗi checksum và prefix chương. Các snapshot mồ côi hoặc
`.staging-*` không thuộc CURRENT được bỏ qua; không tự chọn snapshot có số lớn nhất.
`export` xây lại các file dễ đọc từ canon. Không dùng output bị sửa làm đầu vào canon.

Từ 3.2, reviewer agent quyết định các vấn đề văn học. Độ dài và sai khác cách trích dẫn
không chặn chương. Xem effective_verdict và gate_errors để biết kết quả cuối; xem metrics
để biết độ dài thực và thời lượng ước tính. Lỗi tham chiếu đơn thuần được chuyển lại cho
reviewer sửa dữ liệu, không yêu cầu writer viết lại chương. Dự án 3.1 giữ nguyên config,
checksum và fingerprint context cũ; trường length_range cũ được hiểu là ước tính.

`pause` ghi yêu cầu dừng và trả ngay. Runner hủy child call đang chạy, giữ bản nháp đã
checkpoint và commit trước đó. `resume` chủ động xóa yêu cầu pause. Không bảo đảm tái
sử dụng phần model chưa trả xong; bản đó chưa phải output thành công.

Muốn thử lại sau hết ngân sách sửa: giữ QA cũ, báo rõ lý do với người dùng, rồi dùng
`resume --retry-failed`. Epoch mới cho phép fresh draft/calls, không thay đổi prefix.
Các bản draft/call cũ vẫn có trong temp để điều tra; không có tự dọn lịch sử.

Docker launcher chứa plugin trong image và bootstrap cài vào volume CODEX_HOME. Khi
nâng cấp phải đồng bộ archive, Dockerfile, `.dockerignore`, phiên bản launcher và hướng
dẫn bootstrap, nếu không lần mở sau có thể cài lại bản cũ. Cài/gỡ chỉ dùng `codex plugin`
bên trong container với volume đúng; không mount HOME/config/auth Codex Windows.
Since4.6.0, narrative prose, spoken framing, chapter summaries and running memory
have no character ceiling. full_history_v1 rebuilds chapter-scoped request memory
from all committed prior prose/summaries. Legacy context tails are checkpoint identity
compatibility data only; the outbound model receives full history. Stored summaries
append without a recent-count slice. Source-local references prevent duplicate raw
prose and summaries. Final-revision writers read the candidate's actual prior chapters.

Since 4.11.3, pending release audits on the parallel workflow read all prose in
ordered groups of up to four chapters. Each independent lane checkpoints each
group against the manuscript and inputs. The synthesis gets exact cited paragraphs,
can request one additional source packet and accounts for each material finding.
The four-chapter scope is a division of reading work; every chapter is covered.
Completed audits, committed chapters and immutable config remain reusable.

During draft delivery, the five-error circuit is scoped to each role. A failed
manuscript audit can leave editorial status pending while intro/outro and the
assembled-script review advance independently. The expanded ledger records stream
reconnects where CLI evidence is available and links to redacted per-attempt traces.
Use body_complete, script_complete and editorial_ready to read delivery state.
Never infer readiness from process exit code. Resume the existing project.

Chapter QA can see paragraph IDs for literal matches between neighboring scenes.
If it requests a repair, one agent can edit the two scenes together using paragraph
ranges. The existing chapter QA and repair budget still apply. Exact matches alone
never delete prose or impose a literary gate.

