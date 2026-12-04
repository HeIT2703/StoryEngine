# StoryEngine Visual · 3.18.0

3.17 lên kế hoạch phân đoạn sau ngay khi phân đoạn hiện tại đang chạy, trong
cùng ngân sách worker chữ. Profile `ntt-sol-tiered-v1` chia việc giữa GPT-6 Sol
và GPT-6.1 Sol, giảm reconnect trong CLI và nén gói chữ giữ nguyên dữ kiện.
HTML hiển thị ảnh tham chiếu đã gửi MOSS khi tệp cục bộ còn sẵn.

3.16 dùng ngân sách 200.000 token cho request thiết kế hồ sơ và lưu bằng chứng
theo phạm vi nguồn để phục hồi khi provider từ chối ngữ cảnh.

3.15 chọn gốc reference theo nhân vật chính trên màn hình, có gói ngoại hình
face/bust/full và caption v8 phân biệt người, phần cơ thể, đồ vật, môi trường.
Giảm export lặp, giữ progress nhỏ và chuẩn bị chương kế trong slot chữ rảnh.
Project cũ giữ nguyên dữ liệu/policy. Xem [UPGRADE_3_15.md](docs/UPGRADE_3_15.md).

3.14.1 phân biệt request chưa được nhận với job GPU đang chạy; phục hồi đúng ID/tham
số gốc qua durable_claim_v1, giữ seed của asset staging và fail rõ lỗi input. MCP
0.7.1 bỏ trần ký tự prompt; không cắt nội dung hoặc đổi preset.

3.14.0 cô lập vấn đề nguồn, hoàn thành chuẩn bị/render độc lập trên snapshot bất
biến trước khi sửa plan. Các cảnh phụ thuộc được giữ chờ; commit vẫn đúng thứ tự.
Lỗi root JSON không còn bị chẻ nguồn để lặp sửa. Hai cơ hội sửa được chia sẻ giữa
task gốc và con; KEEP không đặt lại journal. run/resume tự chờ dịch vụ rồi tiếp tục
cùng checkpoint, tôn trọng pause và không sinh lại request ảnh chưa rõ kết quả.
Mọi model deadline do engine đặt được bỏ, kể cả config legacy. Prompt có brief
vai trò, ví dụ nghiệp vụ và nguyên schema/mẫu/hướng dẫn. Xem
[OPERATIONS.md](docs/OPERATIONS.md) cho vận hành, đo lường và giới hạn kiểm chứng.

## Lịch sử nâng cấp

Các đoạn dưới mô tả thay đổi tại từng phiên bản. Quy định vận hành hiện hành ở
OPERATIONS.md và routing thực có ưu tiên khi khác với một mốc lịch sử.

3.13.0 sửa schema bị dùng chung node ID nhân vật/biến thể/địa điểm; prompt có toàn bộ
schema thực gửi API, mẫu JSON được kiểm hợp lệ và hướng dẫn điền từng trường. Worker
mới mặc định `gpt-6.1-sol/medium`; routing Docker hiện chọn NTT cho mọi vai trò B.
Hai lần giải quyết kế hoạch được tính theo vấn đề nguồn thay vì cả batch lưu trữ.
Phục hồi giữ nguyên nhóm nhiều góc dùng chung một đoạn nguồn hợp lệ. Prompt MOSS luôn
có rendering anime và khoảnh khắc hiện tại, diễn xuất đứng trước thuộc tính ngoại hình.
Đầu vào MOSS giống hệt có thể tái dùng PNG/receipt gốc, không đếm thêm generation.
Xem [UPGRADE_3_13.md](docs/UPGRADE_3_13.md). A và C không đổi.

3.12.0 chia thiết kế hồ sơ A thành ba công việc song song: toàn bộ nhân vật trong
cùng một lượt, địa điểm và đạo cụ trong hai lượt riêng. Mỗi lượt đọc đủ nguồn và
lưu checkpoint độc lập. AI thiết kế ngoại hình/trang phục; code ghép định dạng
chân dung nền trắng trực tiếp, không gọi AI viết lại từng prompt reference. Director
nhận đầy đủ danh tính/biến thể/không gian nhưng không lặp lý do thiết kế và dẫn chứng
ngoại hình; worker vẫn nhận toàn bộ hồ sơ. Báo cáo giá NTT tùy chọn tính toàn bộ input
một lần, cache cùng giá và output miễn phí theo giá người dùng cung cấp. Chỉ ghim
policy mới ở project mới; giữ dữ liệu cũ khi resume. Xem [EFFICIENCY.md](docs/EFFICIENCY.md).

3.11.0 ưu tiên caption một cảnh liền mạch để giảm nhân bản, mỗi actor có một marker
nhận dạng được mở rộng tại chỗ với đúng tuổi/tóc/trang phục và cue thật. Giữ toàn bộ
mặt nhìn thấy có reference, ghép theo thứ tự cảnh thay vì giới hạn hai danh tính.
Layout vẫn có cho UI/vị trí đặc biệt. Không thêm API, kiểm ảnh, reroll hay đổi preset;
dự án cũ giữ policy/ảnh. Xem [COHERENT_CAST.md](docs/COHERENT_CAST.md).

3.10.0 thêm chẩn đoán đúng đường dẫn trường, Sol sửa plan bằng patch có journal bền vững, tái dùng cache sau feedback không đổi cảnh, ảnh tham chiếu đầu/tóc và Layout riêng từng nhân vật. Batch sẵn sàng có thể render trước, nhưng gắn ảnh vào truyện theo đúng thứ tự nguồn. HTML/manifest báo rõ phần còn thiếu; giữ nguyên toàn bộ context và ảnh production cũ. Xem [RELIABLE_DELIVERY.md](docs/RELIABLE_DELIVERY.md).

3.9.0 lập kế hoạch và render theo từng phần nguồn có checkpoint; giữ ID toàn cục, canon và một lượt sinh ảnh. Thêm routing nhiều provider và MCP đọc task-file khi vượt giới hạn khởi tạo CLI. Xem docs/HYBRID_AND_PARTITIONS.md.

3.8.4 phân biệt HTTP 524 với lỗi xác thực bằng HTTP status có ranh giới, không dò
chuỗi số tùy ý trong Cloudflare Ray ID. Trace của lượt gọi vẫn giữ response/status
thật để resume và báo cáo lỗi upstream đúng loại.

3.8.3 đóng gói lossless bảng hướng dẫn thị giác dài thành các hàng có schema cột
chung, giảm payload director trên truyện dài để không chạm giới hạn khởi tạo turn của
Codex CLI. Không cắt câu nguồn, không bỏ unit guidance, không đổi thời lượng ước tính.
Thêm kiểm tra khôi phục đúng toàn bộ dữ liệu trước khi phát hành.

3.8.2 thêm `cinematic_readability_v1`: AI đánh dấu các khoảnh khắc quan trọng cần nhìn
thấy; engine kiểm liên kết, thứ tự và việc triển khai từng khoảnh khắc. Opening có
kế hoạch cắt riêng và AI đọc lại nhịp ước tính; truyện chính giữ chung câu cùng trạng
thái, tách hành động/phát hiện/phản ứng khi cần. Prompt mới chốt một thời điểm bằng
tiếng Anh, xuất lý do giữ hình, cue dựng cho C và báo cáo mật độ trong HTML. Một lượt
sinh, không thêm image QA/rewrite, không trần nội dung. Project cũ giữ dữ liệu đã ghim.
Xem [CINEMATIC_COVERAGE.md](docs/CINEMATIC_COVERAGE.md).

3.7.1 tái sử dụng cache hợp lệ từ 3.6 khi chỉ mã plan toàn truyện thay đổi.
Nguồn, contract cảnh, cấu hình và hash ảnh tham chiếu phải khớp; toàn bộ kết quả được
kiểm tra lại dưới plan hiện tại. Thay đổi trong chính cảnh đó sẽ không dùng cache này.

3.7.0 chia việc mới theo cảnh và phần audio bên trong số board cũ. Patch có thể tách
một dòng lỗi thành nhiều frame, giữ nguyên dòng hợp lệ và phủ đủ câu nguồn. Khi một
task hết hai lượt sửa, engine giữ các dòng đã xác thực rồi thu hẹp phần nguồn chưa
giải quyết thành task nhỏ hơn; resume giữ nguyên lịch sử và budget của từng task.
Cache dựa vào cảnh liên quan, nên sửa cảnh khác không làm mất việc đã hoàn thành.
Lỗi storyboard được báo đúng mã, phạm vi nguồn và điều kiện phục hồi qua CLI/Docker.
Xem [SOURCE_CONTRACTS.md](docs/SOURCE_CONTRACTS.md) cho việc phục hồi từ bản 3.6.

3.6.0 ghim `source_resolved_v1` cho dự án semantic mới: AI đọc và sửa kế hoạch trước
khi vẽ; worker phản biện bằng nguồn, owner giải quyết trong cùng tiến trình. Engine
lấy quote/ID/tọa độ từ nguồn, sửa row lỗi và giữ prompt hợp lệ; journal không reset
hai lần sửa khi resume. Opening có cut plan cụ thể. Agent xem đủ gallery, còn MOSS
nhận ảnh khuôn mặt trọng tâm thay lưới hồ sơ nhiều hàng. Giữ nguyên MOSS 4 bước,
một lần sinh và không kiểm ảnh; dự án cũ không bị đổi hợp đồng. Xem `docs/SOURCE_CONTRACTS.md`.

3.5 tối ưu đầu vào MOSS: AI viết caption hoặc Layout trong cùng lượt triển khai
khung. Metadata/lý do gộp câu lưu riêng, không nối khối trạng thái/phong cách/hồ sơ
lặp vào prompt. Layout đặt chữ và vật thể theo pixel rồi compile đúng tọa độ MOSS.
Không thêm trần độ dài, lượt rewrite, kiểm ảnh hoặc sinh lại. Chỉ dự án mới ghim
chính sách này; ảnh cũ giữ nguyên. Xem `docs/MOSS_PROMPTS.md`.

3.4 mặc định minh họa theo ý nghĩa: một ảnh có thể phủ nhiều câu tương thích, không
tách vế hoặc tính từ thành ảnh riêng. Opening có chỉ đạo cảm xúc từ director; cảnh
hệ thống được phép cửa sổ/chữ có nguồn và suy nghĩ được hình dung rõ là suy nghĩ.
Không ghép cả scene setup vào prompt từng khung. Timeline giữ chung ảnh qua các câu,
xuất manual_review.html để xem lời kể, ý đồ và prompt. Xem `docs/SEMANTIC_SHOTS.md`.

3.3 dùng gpt-6-luna/high cho bốn worker triển khai khung hình. Director và hồ sơ nhân
vật giữ model nền; config dự án ghim profile, resume cũ cần lựa chọn rõ ràng. Cache
và usage phân biệt model thực, không tái tạo board/ảnh đã có. Xem `docs/MODELS.md`.

3.1 mặc định dùng bốn worker Codex chữ độc lập. Worker hoàn tất sẽ nhận lô mới ngay,
kể cả khi lô trước trả chậm hoặc MOSS đang vẽ; bộ điều phối vẫn commit đúng thứ tự
và chỉ gửi một tác vụ GPU tại một thời điểm. Tiến trình hiển thị worker đang làm lô nào,
lô sẵn sàng/chờ và mức đồng thời cao nhất. Dự án cũ giữ cấu hình gốc; dùng
`resume --pipeline-workers 4` để lưu override lịch chạy trong state, giữ ảnh đã có.

3.0 dùng scene_pipeline_v3: AI khóa kế hoạch cảnh/canon trước, tạo reference nhân vật,
rồi các worker chữ triển khai những lô độc lập đồng thời. Board được commit đúng thứ tự;
MOSS vẽ lô sẵn sàng trong lúc model chuẩn bị lô sau. Mô tả vẽ chi tiết được AI viết một
lần, kết hợp cơ học với hồ sơ/scene setup/reference mapping; không gọi AI viết lại từng
prompt cảnh. Từ3.3, model/effort theo profile ở `docs/MODELS.md`; provider/auth giữ nguyên.
`--uniform-effort` giữ effort cấu hình cho mọi role. Không giới hạn độ dài
prompt, số shot hoặc actor. Xem `docs/PIPELINE.md` để chạy/resume và hiểu bảo đảm.

2.4 bỏ trần ký tự prompt và giới hạn số shot/nhân vật/mô tả trong output storyboard.
Lưới reference thích ứng theo số người, không còn chặn bốn người. Agent soạn prompt
và MOSS nhận cùng PNG đã ghép với ánh xạ đầy đủ từng người/ô. Giới hạn số ảnh input
của backend được đáp ứng bằng đóng gói và chia batch; không bỏ người hoặc sinh lại ảnh.

2.3 bỏ các chặn dung lượng context/story/handoff và nhánh cast rút gọn theo số ký tự.
Cast thiết kế cả nhóm dựa trên toàn nguồn, đọc trực tiếp hoặc qua các phạm vi có biên nhận.
`source_context_v1` chia sẻ hồ sơ/variant/địa điểm trùng
trong request bằng tham chiếu nội bộ, giữ riêng hành động/timeline/reference từng shot.
Scene prompt dùng dữ liệu cấu trúc đủ chi tiết, không lặp scaffold đã dựng từ chính nó.
Mỗi request mới có context_receipt.json. Config/checkpoint và ảnh đã tạo giữ nguyên.

B nhận bản truyện và hồ sơ nhân vật đã chốt từ StoryEngine Novel A. AI chuyển hồ sơ
nhân vật thành hồ sơ hình ảnh, tạo ảnh chuẩn từng người trên nền trắng rồi minh họa
từng khoảnh khắc/nhóm câu tương thích bằng MOSS Anime Turbo AIO (INT8 ConvRot).

- Model MCP: moss, model_id=moss_anime_turbo_aio; 4 steps, CFG 1,
  res_multistep/simple, image_strength=1. Không đổi preset hoặc weights MCP.
- Ảnh cảnh: anime màu 1536×864, ngang 16:9. Ảnh nhân vật: 1024×1536,
  một người, trọn thân, nền trắng, tay trống, không bối cảnh hoặc đạo cụ cầm tay.
- Mỗi ảnh tạo đúng một lần. Không AI kiểm ảnh, tự tạo lại hay đổi ID để né giới hạn.
- MOSS tham chiếu toàn ảnh qua semantic_whole_image; đây không phải adapter khóa
  danh tính. Ảnh sạch và prompt có ràng buộc giúp đồng bộ, không bảo đảm giống tuyệt đối.

## Nối A → B

Dùng --novel-project để lấy output/full_novel_audio.txt cùng output/visual_handoff.json.
Launcher trong workspace codex-novel-image/<kênh> tự mở workspace codex-novel/<kênh>
ở /novel chỉ đọc nếu có; có thể chỉ định -NovelRoot rõ ràng. Trong trường hợp đó dùng
--novel-project /novel/projects/<tên>. Nếu chạy ngay workspace truyện, dùng /workspace.
A4.2+ xuất ID/tên/vai trò/tính cách nhân vật, bối cảnh và trạng thái theo chương, gắn
với revision và hash bản lời đọc. B giữ nguyên các nhân vật này, phân biệt mô tả có
nguồn với lựa chọn thiết kế ngoại hình chưa được truyện quy định.

Dự án A cũ đã hoàn chỉnh có thể được đọc qua lịch sử canon bất biến bởi A4.2+ trong
cùng runtime, không viết lại hay sửa dự án A. Handoff lệch nguồn/revision bị từ chối.
Dùng --story-file vẫn hỗ trợ truyện độc lập; nguồn đó không được ghi là hồ sơ từ A.
Cặp --story-file <txt> --handoff-file <json> nhập được bản xuất rời của A. Chế độ
này xác thực nguồn bằng SHA, không nhận là đã xác thực cây ssot không có trên máy.
A4.3 bổ sung trích đoạn nguyên văn, tọa độ nguồn và registry ID địa điểm/đạo cụ.

## Mật độ hình

Dự án mới dùng semantic_beat_v2: mọi câu vẫn được phủ, nhưng nhiều câu cùng ý/khoảnh
khắc có thể giữ chung một ảnh. Một câu ưu tiên một ảnh, chỉ tách khi có thay đổi
thực sự cần góc nhìn mới. Intro gợi ý2,5 giây/ảnh và phần chính8 giây/ảnh; không ép
số ảnh theo phép đếm thời lượng. Batch mặc định24 câu cho worker, không phải trần
nội dung. sentence_idea_v1 cũ vẫn giữ hợp đồng và ảnh cũ. Brief C là tùy chọn.

Trong Docker, gọi $story-to-manhua:illustrate hoặc scripts/illustrate.py:

    /opt/novel-venv/bin/python <plugin>/scripts/illustrate.py run --project /workspace/illustrations/<name> --novel-project /workspace/projects/<novel> --max-shots 6

--max-shots là trần số ảnh cảnh tích lũy để thử mẫu, không giới hạn ảnh chuẩn nhân vật.
Ở2.1, chỉ phân cảnh đủ batch để đạt trần, tạo các biến thể dùng trong phần mẫu và
biến thể gốc cùng người; không phải chờ cả bộ truyện. Resume mở rộng checkpoint cũ.
Ảnh mặt được lọc khỏi cảnh cận tay/chân, sau lưng và bóng người. Bản conditioning
CPU cắt bust/làm dịu viền trắng được lưu riêng, không sửa PNG gốc; đây là heuristic
chưa bảo đảm chất lượng ảnh. --reference-matte preserve tắt đổi màu viền khi init.
Mỗi ý có quote nguyên văn/char span, hướng nhìn, tương tác tay và xử lý bề mặt không chữ.
Mốc đổi hình trong câu được nội suy70% độ dài lời/30% trọng số, không phải forced alignment.
Prompt AI giữ đủ mô tả, không áp trần ký tự hoặc cắt cụt khi thêm câu bố cục. Mỗi nhóm
tối đa6 prompt cùng bộ reference trong cửa sổ24 shots. Text deadline mặc định0 (tắt);
plan không cần MCP ảnh. Dự án2.0 giữ contract/config/ảnh cũ khi resume.
Request và stream chữ mặc định tối đa5 retry. Với project cũ, dùng
`resume --network-retries 5` để lưu override trong state, giữ config và checkpoint.
Đây là retry hữu hạn, không chờ internet mãi; lượt text gửi lại có thể phát sinh token.
Giới hạn một lần sinh của mỗi ảnh MOSS tiếp tục được thực thi riêng.
B không tạo giọng đọc hoặc MP4. Đầu ra gồm gallery, ảnh, source_character_profile.json,
character_bible.json, character_manifest.json, video_manifest.json, timeline.csv,
continuity_ledger.json, production_estimate.json và usage_report.json.

Dự án cũ giữ config/ảnh/QA để status/export. Không sinh thêm bằng backend mới trong
dự án ghim Anima hoặc MOSS cũ khác model_id; tạo dự án MOSS mới khi chuyển backend.
Giữ Docker auth/history/provider/model/effort. Không dùng Windows Codex để cài/gỡ.

Chi tiết: docs/WORKFLOW.md, docs/PROMPT_GUIDE.md, docs/PRODUCTION.md.

Responses provider compatibility: [PROVIDER_COMPATIBILITY.md](docs/PROVIDER_COMPATIBILITY.md). Native and explicit prompt schemas share one validated output contract.
