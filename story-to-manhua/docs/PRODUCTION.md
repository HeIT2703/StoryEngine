# Nguồn A, trạng thái hình và bàn giao C

## Nguồn nhân vật

A4.2+ xuất output/visual_handoff.json từ lịch sử canon đã kiểm checksum. Gói gồm
source_revision, source_sha256 của bản lời đọc, characters, world, source_segments
và các trạng thái ở ranh giới chương. A không cần gọi AI thêm để xuất dữ liệu này.
A4.3 giữ nguyên policy/version v1, thêm extension v1.1_visual_metadata: visual_cues
gồm tối đa3 trích đoạn nguyên văn/nhân vật, tọa độ nguồn và thuộc tính đã có (nếu có),
entity_registry với ID địa điểm/đạo cụ; không bịa tóc/mắt/giới tính khi nguồn không nêu.
cast_diagnostics là gợi ý regex chưa xác minh, không tự sửa canon hay chặn xuất.
Prompt AI của A đồng bộ nhân vật phụ có tên trong luồng trích xuất trạng thái sẵn có.

B nhập gói qua --novel-project, kiểm hash bản lời đọc và revision CURRENT, marker
export cùng characters.json của revision. Với A cũ chưa có gói, B dùng hàm đọc của
Novel4.2+ trong cùng runtime để lấy snapshot từ canon bất biến mà không sửa A.
B lưu novel_source.json có hash trong cấu hình. Resume dùng bản đã ghim; không đổi
nguồn giữa chừng. output/source_character_profile.json giữ dữ liệu gốc từ A;
output/character_bible.json là phần ngoại hình do AI của B xây dựng dựa trên dữ liệu đó.

--story-file <txt> --handoff-file <json> hỗ trợ gói rời không cần ssot. Kiểm đúng SHA
nguồn và phạm vi ký tự; đánh dấu portable_source_bound, không nhận là đã xác thực cây
revision vốn không có trên máy. Snapshot sau nhập vẫn ghim hash để resume.

Mọi ID/tên nhân vật A được giữ nguyên. Voice-only/abstract identity có thể drawable=false
và không có ảnh chuẩn, thay vì bị bịa thành người. Hồ sơ mới có appearance_sources và
design_choices. Code kiểm các ID/mốc nguồn; nội dung ngoại hình vẫn do AI diễn giải.

Chapter 0 là trạng thái ban đầu. Các chapter_boundaries khác là CUỐI chương, không phải
ngoại hình suốt chương đó. Storyboard chỉ nhận checkpoint trước chương hiện tại và
đọc nguồn câu cụ thể. Mỗi timeline (hiện tại/hồi tưởng) có continuity_state riêng.
AI ghi tuổi/trang phục/vết thương/ai giữ đồ vật/cửa/ánh sáng theo nguồn; hồi tưởng không
ghi đè trạng thái hiện tại. Xuất output/continuity_ledger.json.

## Câu, ý và thời gian

Policy sentence_idea_v1 giữ source_units cùng offset chữ nguyên bản. Mỗi ảnh có
source_start=source_end, idea_index 1..N theo từng câu và idea_summary của khoảnh khắc
đang minh họa. Không gộp nhiều câu vào một ảnh. Các ảnh chung một câu chia thời gian
qua duration_weight ở dự án cũ. Dự án2.1 dùng70% tỷ lệ từ trong quote và30% trọng số
đạo diễn, không lặp lời kể; fallback về trọng số nếu đọc board cũ không có span hợp lệ.
Đây là nội suy, không phải word-level forced alignment. Không kéo dài câu ngắn để ép
mỗi ảnh đủ1,2 giây. Intro dùng mốc ước tính2,5 giây/ảnh; phần chính
4 giây/ảnh. Đây là ước tính, không phải phép chấm nội dung bằng code.

--intro-brief nhập chỉ dẫn intro của C nếu có; mọi request ID phải liên kết với nguồn.
Không có C, B vẫn phân cảnh intro của A theo từng câu/ý. Outro/CTA không tạo người dẫn
lên hình hoặc thêm sự kiện mới vào truyện. Hash và offset nguồn giữ thống nhất A/B/C.

--audio-timing hoặc attach-timing nhận JSON source-unit, SRT hoặc VTT từ audio thật.
Không tự nhận dạng giọng nói từ MP3/WAV. JSON gồm source_sha256, duration_seconds và
units [{source_unit,start_seconds,end_seconds}], đủ các câu, đúng thứ tự, không chồng.
SRT/VTT phải khớp thứ tự từ của nguồn, cho phép khác hoa/thường và dấu câu. Vị trí từ
bên trong cue chỉ được ước tính đều; timing_precision ghi rõ độ chính xác.

video_manifest.json có frames và clips; dựng bằng clips hoặc timeline.csv với một
đường audio liên tục. Khoảng nghỉ giữ hình gần đó. narration của từng frame chỉ để
tra nguồn, không nối lại thành lời đọc. B không tạo TTS, lip sync, hiệu ứng hoặc MP4.

## MCP và một lần tạo

MCP0.7 có anime và moss; B chọn moss/model_id=moss_anime_turbo_aio. Preset 4 bước,
CFG1, res_multistep/simple, image_strength1, reference_mode=semantic_whole_image.
Kiểm alias lẫn model_id/preset/mode thật; không tự rơi sang backend khác. Không sửa
MCP, tải/xóa weights hoặc gắn một adapter chưa được duyệt.

Ảnh chuẩn mới nền trắng 1024×1536, ảnh cảnh 1536×864. Nhập PNG từ Docker bằng base64,
không truyền đường dẫn /workspace thành đường dẫn Windows. Import không tạo GPU job.
Một/hai ảnh chuẩn dùng riêng hoặc dẫn xuất CPU full/bust theo khung; lọc ảnh mặt ở
góc giấu mặt. Từ2.4 nhiều người dùng lưới có số hàng/cột thích ứng, không chặn bốn người,
sinh thêm ảnh AI. MOSS hiểu tham chiếu toàn ảnh; không khẳng định khóa đúng mặt tuyệt đối.
Agent soạn prompt và MOSS nhận cùng PNG đã ghép; prompt_reference_layout chỉ rõ từng
source reference nằm ở ảnh/ô nào. reference_hashes giữ nguồn canonical; prompt_reference_hashes
và conditioning_reference_ids/hashes/layout ghi đúng bytes agent/model nhận.
Metadata phải xác nhận reference_conditioning
đúng theo input và reference_mode thật. Ảnh đầu tiên hoặc cảnh không người có thể không
có reference; báo đúng thay vì khẳng định mọi ảnh đều có tham chiếu.

Mỗi asset chỉ một lần generate_image. Lưu request_id trước khi gửi. Resume dùng
get_generation để lấy ảnh đã có, không đổi ID/tham số hoặc gửi lượt vẽ thứ hai nếu
request đã bắt đầu. Ảnh thiếu báo MISSING/COMPLETED_WITH_MISSING_IMAGES. Có thể gợi ý
fallback từ ảnh đã tạo để C dựng tạm nhưng không tính thành ảnh mới. Không có vòng QA ảnh.

Giữ nguyên config/PNG/QA lịch sử. Dự án Anima hoặc MOSS cũ khác backend không được đổi
model trong cùng dự án; status/export vẫn đọc được. Chuyển backend dùng dự án mới.

## Usage và tiếp tục

Từ2.4, prompt cảnh dùng moss_visual_detail_v4 và không có trần ký tự. Storyboard không
chặn số shot hoặc named actors trên mỗi shot. Các kiểm tra nguồn/ID/framing vẫn có.
Kiểm định dạng prompt hoàn tất nằm trong vòng sửa chữ có giới hạn. Nếu
gói compose nhiều cảnh vẫn sai sau hai lượt sửa, engine tách một lần thành tác vụ
chữ độc lập theo asset. Asset còn lỗi định dạng được ghi preparation_error, chưa tiêu
lượt vẽ; các asset khác tiếp tục. Không bỏ qua lỗi provider/mạng để gọi vô hạn.
Lỗi metadata tham chiếu của một ảnh được ghi là thiếu ảnh, không làm mất ảnh khác
và không tạo lại. Nếu PNG đã lưu bị thiếu, chỉ lấy lại bằng request_id và đúng hash
gốc. Gallery phân biệt chưa dùng trong mẫu, chưa bắt đầu, lỗi chuẩn bị và thiếu kết quả.

AI chữ dùng provider/model/effort của Docker. calls/attempts lưu dispatch/cache/lỗi/usage
đã trả; thiếu usage ghi unknown, không kết luận bằng không. Cached input nằm trong input,
reasoning nằm trong output. Số HTTP thực không được suy từ số lượt agent nếu không đo mạng.
JSON/ID có tối đa hai phục hồi định dạng. Dự án mới gửi request_max_retries=5 và
stream_max_retries=5 cho Codex text; đây là retry hữu hạn bên trong một logical call,
không phải năm lần cho MOSS. Provider có thể tính token cho các lần gửi lại; engine
không đếm được chính xác số HTTP bên trong. Hết retry khi mạng chưa hồi phục vẫn có
thể dừng và giữ checkpoint. `resume --network-retries 5` áp dụng cho project cũ,
lưu override vào state mà không sửa cấu hình/canon gốc. Output limit không tự retry.
Thông báo `Reconnecting...` được ghi lại; chỉ chấp nhận khi có `turn.completed` theo
sau và phản hồi hợp lệ. Những lỗi thực hoặc luồng không hoàn tất vẫn được báo lỗi.
Deadline chữ mới mặc định0 (tắt), tùy chọn30–1800s; config cũ giữ nguyên. MCP không đặt deadline transport/read.
Preflight get_status trước dispatch không phải cam kết mạng luôn còn; sau marker
generation_started chỉ được lookup request gốc. Khi pause/lỗi giữ checkpoint.
production_estimate.json dùng số liệu đã đo nếu có, không đoán tốc độ GPU hoặc giá chưa biết.
Thống kê tách portrait/scene, kích thước và nhóm0/1/2/3–4 reference; generation/server/
total_seconds ghi riêng. Không suy cold-start từ ảnh đầu hoặc coi total_seconds là GPU
warm time. Chạy mẫu chưa phân cảnh hết thì phần còn lại chưa thể ước lượng đầy đủ.
