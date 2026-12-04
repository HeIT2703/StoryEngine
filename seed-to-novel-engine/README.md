# StoryEngine Novel · 4.11.10

4.11.10 ghi phản hồi và usage vào receipt bền, đối soát lượt bị ngắt khi resume
và kiểm hợp đồng của tác vụ trước khi dùng cache. Project ghim routing ở lượt
gọi đầu tiên. Bản vá giữ mốc nghỉ theo đoạn văn còn khớp, tránh rà lại bản văn
giữ nguyên và báo tình trạng ký tự hỏng trong bản đọc lịch sử.

4.11.9 tổng hợp audit theo ID finding, sửa các ID lỗi bằng gói nhỏ và đọc thêm
theo đoạn nguồn có tọa độ. Chế độ focused v2 ưu tiên vá đoạn hoặc cặp cảnh trước
khi viết lại. Profile NTT dành Sol High cho quyết định khó và chương cuối.
Xem [NTT_ADAPTIVE.md](docs/NTT_ADAPTIVE.md).

4.11.8 phát hiện ký tự thay thế, surrogate lẻ và ký tự điều khiển không hợp lệ
trong phản hồi trước khi lưu cache. Lượt tiếp tục kiểm lại cảnh đang viết dở.
Lỗi giữ vị trí trường và nguyên nhân trong ledger. Prompt QA và tổng hợp bổ sung
ví dụ JSON, trường bắt buộc và quy tắc nối finding.

4.11.7 kiểm từng phản hồi theo schema của tác vụ và chỉ đọc lớp `source_memory`
khi yêu cầu đã dùng lớp đó. Lỗi runtime sau một lượt gọi giữ lại usage đã nhận
trong ledger và cập nhật báo cáo gián đoạn của lượt hiện tại.

4.11.6 cho agent chọn mã ứng viên và mã bằng chứng đã có trong dữ liệu nguồn.
Engine tự ánh xạ lựa chọn về vị trí, ID và bản ghi bằng chứng. Lượt vá sau chỉ nhận
các mục chưa qua kiểm tra. Resume dùng checkpoint cũ và lịch sử vá đã lưu.

4.11.5 kiểm dữ kiện và tham chiếu của thế giới trước khi lập dàn chương.
Schema dàn chương giới hạn nhân vật và địa điểm theo danh mục đã kiểm.
Lượt vá dùng hợp đồng riêng, sửa từng vị trí bị báo lỗi và trích dẫn nguồn.
Checkpoint ghi rõ bản vá được chấp nhận hay bị bác để resume đúng bước.

4.11.4 bổ sung bằng chứng cho agent rà cảnh kể lại, kiểm ID nguồn
ngay khi dựng lại chương đã chỉnh sửa và dùng lại kết quả đọc các nhóm
chương có cùng nội dung và mốc nghỉ khi thay intro hoặc outro.

Hai tùy chọn thử cho dự án mới là `--request-memory focused` và
`--pilot-pair-beats`. Chế độ focused gửi canon, các tóm tắt, chương liền trước
và đoạn văn có tọa độ nguồn cho các tác vụ theo cảnh. Agent có thể yêu cầu
đọc lại toàn văn. QA và trích canon giữ phạm vi riêng. Canon của một chương
có thể được tái dùng khi input trích xuất khớp và delta còn hợp lệ.
Chế độ gộp cảnh thử với hai cảnh liền nhau có cùng bối cảnh và dàn nhân vật.
Xem [hướng dẫn thử](docs/FOCUSED_SOURCES.md).

Vòng biên tập đối chiếu ID có dẫn chứng trong chương nguyên văn với các chương
sau còn dùng chúng. Nếu bản trích canon bỏ sót ID, dùng lượt sửa dữ liệu hiện có
để kiểm lại khai báo và các tham chiếu liên quan. Checkpoint cũ được tiếp tục từ
trước chương lệch đầu tiên, giữ văn bản và lịch sử bản biên tập đã lưu.

Nếu vòng sửa vẫn vướng, engine giữ bản biên tập và có thể xuất bản đọc từ revision
đã xác minh. Báo cáo ghi lỗi còn mở và phân biệt bản đọc đủ phần với biên tập
đã hoàn tất. Sau khi chọn bản mới, engine khôi phục biên nhận từ checkpoint nếu
bị gián đoạn đúng lúc chuyển revision.

4.10.0 dùng các lượt lập cung, viết và duyệt hiện có để kiểm chuyển biến giữa các
cảnh, nguồn lực và phản ứng ở cao trào, giọng nhân vật và nhịp đọc một giọng.
Request trỏ rõ đến cảnh cần xử lý cùng văn đã commit và canon liên quan.
Nguyên văn lịch sử vẫn có trong ngữ cảnh của writer. Chọn bản sửa theo từng chương
có thay đổi với kết luận và phát hiện liên quan từ hai audit toàn truyện.
Khi bước chọn bản bị gián đoạn, engine vẫn
bàn giao bản đọc cùng báo cáo lỗi và giữ checkpoint cho lần chạy tiếp.
Xem [hướng dẫn biên tập](docs/DRAMATIC_CRAFT.md).

Dự án mới viết tiếng động quan trọng ngay trong lời kể, để cùng một giọng đọc
được cả truyện lẫn những tiếng như “Ting!” hoặc “Cốc, cốc.” Xem [hướng dẫn audio](docs/AUDIO.md).

4.9.1 chỉ tự resume lỗi hạ tầng có thể thử lại; giữ nguyên lỗi nội dung/contract để sửa đúng nguyên nhân. Không chạy lại phần A đã hoàn tất khi tiếp tục B.

4.9.0 phân provider theo vai trò: Sol medium viết/duyệt, ProxyPal Luna high cho trạng thái/outro qua profile tường minh. Thêm patch trạng thái từng trường và hướng dẫn nhịp truyện. Xem docs/HYBRID_RUNTIME.md.

4.8.6 phân loại HTTP 524 thành lỗi timeout upstream, tránh nhầm chữ số trong
Cloudflare Ray ID thành mã 403/xác thực. Giữ checkpoint để resume sau khi dịch vụ hồi
phục; không biến lỗi mạng thành lỗi nội dung hay format.

4.8.5 tăng hướng dẫn cold open: chọn điểm vào có xung đột từ toàn bản thảo đã chốt,
đưa mất mát/nghịch lý/cái giá lên câu đầu và tạo mốc hình ảnh rõ cho B. Reviewer đọc
riêng câu đầu và sửa framing qua nhánh hiện có nếu đoạn mở chỉ là sinh hoạt yên tĩnh.
Giữ đúng nguồn, lớp thời gian, hai lượt sửa và bản framing đã hoàn tất của project cũ.
Xem [OPENING.md](docs/OPENING.md).

4.8.3 chuyển đúng lỗi gốc của B qua job A→B.
Nếu B báo một đơn vị nguồn chưa thể sửa, runner lưu nguyên nguyên nhân và điều kiện
phục hồi, thay vì chỉ yêu cầu resume lại một checkpoint đã hết lượt sửa.

4.8.2 đưa bản sắc truyện, lời hứa/tiến triển/đền đáp, phục bút, phản ứng sau lựa chọn
và nhịp nghỉ vào các vai trò thiết kế/viết/duyệt/sửa hiện có. Dùng history nếu có để
tránh lặp cấu trúc; không ép lịch twist, ba chương mở màn hoặc kết bỏ lửng cho truyện
ngắn. Memory giữ bằng chứng đã viết, không biến kế hoạch thành sự kiện. Không thêm
call, schema, cổng chấm nội dung hoặc vòng sửa. Xem `docs/DRAMATIC_CRAFT.md`.

4.8.1 giữ vòng sửa còn lại khi editor loại candidate, chuyển audit/lý do loại sang
vòng sau và phục hồi đúng trạng thái cũ khi resume. Có runner A→B chờ bằng code,
xác minh hash kịch bản trước B và lưu log/checkpoint chung. Không thêm deadline hoặc
đổi ngân sách hai vòng. Xem `docs/RECOVERY_AND_AB_JOB.md`.

4.8.0 đưa kiểm tra đối kháng và cơ hội hành động vào khâu lập kế hoạch/viết/duyệt:
phản ứng của đối thủ, nguồn cứu viện/tài nguyên, thực lực thực thi và vai trò năng lực
đặc thù phải thuyết phục trong cảnh. Gộp thủ tục lặp, dành chỗ cho cao trào và cảm xúc;
TTS rõ nguồn giọng, lời kết bám truyện. Không thêm lane AI, tỷ lệ hoặc trần nội dung.
Nguồn/checkpoint/schema cũ giữ nguyên. Xem `docs/DRAMATIC_CRAFT.md`.

4.7.2 cải thiện opening theo lần nghe đầu: rõ nhân vật/tiền đề, một xung đột trung tâm,
sức ép có nguồn và bỏ lửng trước lời giải. AI duyệt cả sức hút lẫn tính đúng nguồn
trong luồng đang có. Sửa framing nhận đủ chương một lần, không bỏ mất phần giữa.
Không thêm request riêng, trần chữ hoặc tự viết lại sản phẩm cũ. Xem `docs/OPENING.md`.

4.7 chạy hai reviewer audio/nhân quả đồng thời trên cùng snapshot. Bản sửa cuối dùng
ID đoạn văn để chỉ xuất các thay đổi do AI quyết định; vẫn đọc đủ chương và lịch sử,
kiểm tra bản đã ghép, trích canon từ văn thật và so sánh hai edition trước khi chọn.
Hai vòng sửa, đọc toàn truyện và checkpoint cũ tiếp tục được hỗ trợ. Usage ledger và
thông tin lỗi mỗi request được cô lập theo thread. Xem `docs/SPEED_WORKFLOW.md`.

4.6 bỏ trần prose, intro/outro/bridge, summary và running memory. Không giữ một cửa sổ
ba summary hoặc cắt văn nối khi gửi model: full_history_v1 dựng lại đủ nguyên văn và
summary các chương đã commit, đúng edition/candidate. Source-context chia sẻ phần lặp
bằng tham chiếu nội bộ. Dấu vết context rút gọn cũ chỉ dùng để giữ hash checkpoint,
không giới hạn nguồn trong request mới. Hai vòng sửa và các kiểm tra canon/ID vẫn giữ.

4.5 bỏ các trần dung lượng context, seed/rules/history và mọi fallback bỏ nguyên văn
theo số ký tự. Review/edit/framing nhận đủ nguồn của nhiệm vụ. `source_context_v1`
đóng gói riêng khi gửi request: world/findings/seed/cảnh kế tiếp không gửi trùng,
extractor không nhận chỉ dẫn craft hoặc kế hoạch tương lai. Logical context, config,
hash checkpoint và lịch sử cũ giữ nguyên; trường cap cũ không còn được sử dụng.
Mỗi request mới có `context_receipt.json`; không thêm lượt AI để nén context.

Visual handoff được bổ sung metadata tương thíchv1: trích đoạn nguyên văn và tọa độ
nhân vật, ID địa điểm/đạo cụ đã có, narration_rate và cảnh báo tên dạng viết hoa có
thể bị sót. Export không gọi AI, không tự bịa ngoại hình hoặc thêm nhân vật bằng regex.
Prompt viết intro ưu tiên hành động/phản ứng nhìn thấy nhưng vẫn là văn xuôi audio;
AI trích xuất trạng thái đăng ký cả nhân vật phụ có tên trong luồng sẵn có.

4.2 adds `output/visual_handoff.json`: the verified canonical character profiles,
chapter-boundary states and exact final script/revision binding for StoryEngine Visual.
Exporting this handoff makes no extra AI call and does not rewrite prose. Visual may
also read complete older projects through this version's read-only snapshot helper.

Dự án mới ghim **audio_release_v1**: writer đọc toàn bộ phần chương đã viết, AI
truy vết thời gian/địa điểm/vật chứng/tri thức, rồi đọc bản lời nói đã ghép trước khi
xác nhận sẵn sàng biên tập. Xem [RELEASE_QUALITY.md](docs/RELEASE_QUALITY.md).

Từ4.0.1, mọi call AI chờ không có idle timeout hay giới hạn tổng thời gian do plugin
áp đặt, gồm cả resume dự án cũ và doctor --live. Người dùng vẫn có thể pause/interrupt;
thời gian và usage tiếp tục được ghi. Lỗi do CLI/provider trả về vẫn được báo trung thực.

**Dự án mới dùng micro_scene_v1 và audio_script_3part_v1.** Quy trình mới tách thiết kế
world/cast và roadmap; viết3–5 beat/chương; QA văn học; tối đa hai vòng sửa đúng beat;
trích trạng thái một lần sau khi văn chốt. Hai vòng sửa cuối có tái dùng prefix đủ điều
kiện và AI so sánh edition trước khi promote. A viết cả intro/body/outro, có chuẩn hóa
số tiếng Việt, chunk/nhịp nghỉ ngoài văn, source map và gói metadata YouTube.

Đọc [MICRO_PIPELINE.md](docs/MICRO_PIPELINE.md) cho role/effort/cách chờ/cache/ledger;
[AUDIO.md](docs/AUDIO.md) cho hợp đồng bàn giao3 phần. `run --stop-after-plan` xuất
preview trước văn; `--profile`, `--channel-history`, `--next-video-teaser` ghim tùy chọn.
`--force-uniform-effort` giữ effort cùng mức cho mọi role. Mặc định vai trò viết medium,
thiết kế high, trích state low; không đổi model/provider/auth của Docker.

Project cũ giữ nguyên nhánh đã ghim. Chỉ `export --upgrade-3part-audio` mới tạo thêm
framing cho body cũ. `body_complete`/`script_complete` tách biệt; thiếu intro/outro là
AUDIO_SCRIPT_PENDING. `cost_ledger.json` ghi cả thất bại/cache và usage chưa biết.

## Nền tảng và chính sách tương thích

Plugin cho Codex CLI Docker, viết truyện hoàn chỉnh từ seed để chuyển thành audio.
AI thiết kế, viết, kiểm tra nội dung và sửa; code quản lý schema, tham chiếu, checksum,
checkpoint và xuất tệp. Dùng provider/model/effort đã cấu hình, không nhập auth Windows.

## Quy trình

1. Thiết kế kết cục, nhân quả, lời hứa của seed, nguồn lực và các nút gieo–trả.
2. AI độc lập duyệt thiết kế, tối đa hai lần sửa nếu có vấn đề thực chất.
3. Viết từng chương; AI QA và ghi canon từ bản văn, tối đa hai lần sửa/chương.
4. Xuất bản đầy đủ đầu tiên, gồm kết truyện, trước khi biên tập toàn bản.
5. AI đọc toàn truyện, đối chiếu xuyên chương và trải nghiệm nghe. Truyện dài được đọc
   đủ theo phần rồi tổng hợp bằng chứng, không âm thầm cắt chương.
6. Nếu cần, tối đa hai vòng sửa toàn truyện: plan chung, sửa chương liên quan, QA/canon
   mới, đọc lại. Mỗi bản nằm trên nhánh bất biến, đủ chương rồi mới chuyển CURRENT.
7. Giao bản đầy đủ và nhận xét trung thực. Còn lỗi là COMPLETED_WITH_FINDINGS,
   complete=true, editorial_ready=false; không giả PASS, không lặp vô hạn.

Project mới ghim completion_policy=deliver_draft_v1, reader_quality_policy=reader_experience_v1,
final_revision_scope=all_findings_v1 và audio_policy=audio_script_3part_v1. Các policy của project
cũ được giữ. resume --complete-draft nâng riêng policy hoàn thành/ngân sách, không đổi seed,
model, lịch sử hay ngân sách đã dùng. Xem [DELIVERY.md](docs/DELIVERY.md).

## Điểm mới cho truyện nghe

Ngoài [năm nhóm trải nghiệm độc giả](docs/READER_QUALITY.md), AI đối chiếu bảy nhóm:
thang kinh tế, quy tắc/lựa chọn năng lực, thời gian/số lượng, gieo–trả, chuyển cảnh/lực cản,
không gian cao trào/giải tỏa và khả năng theo dõi bằng tai. Từ4.1, có thêm AI truy vết nhân quả độc lập và lượt đọc bản audio đã ghép.
Ngân sách sửa toàn truyện vẫn tối đa hai vòng; xem [RELEASE_QUALITY.md](docs/RELEASE_QUALITY.md).

Có nguồn tiền đúng chưa đủ để giải thích một buổi làm việc đáng giá hơn nhiều năm tích lũy.
Năng lực xuất hiện đúng lúc chưa đủ nếu trái quyền tự chọn đã hứa. Một dòng trống không
cho người nghe biết đã qua mười một tháng. AI phải xử lý những quan hệ này trong cảnh,
và sửa cả setup lẫn hậu quả. Không áp lỗi của một seed thành công thức cho mọi thể loại.

Truyện phải hiểu được với một giọng kể thông thường; hiệu ứng và giọng hệ thống riêng là
tùy chọn. Chương được xuất với câu xướng số/tên chương, cùng bản nguyên văn giữ riêng.
Xem [AUDIO.md](docs/AUDIO.md) cho thiết kế và gói xuất.

## Dùng trong Codex Docker

Gọi $seed-to-novel-engine:novel-setup để kiểm tra cài đặt. Gọi
$seed-to-novel-engine:novel kèm seed, hai thể loại, thời lượng và sở thích để viết.
Các mốc 30m, 1h, 3h, 4h, 10h tương ứng 2, 4, 12, 16, 40 chương. Độ dài/thời lượng nghe
là ước tính, không phải thời gian máy chạy hay cổng chấp nhận văn chương.

    /opt/novel-venv/bin/python <plugin-root>/scripts/engine.py run --project /workspace/projects/truyen-moi --seed-file /workspace/seed.txt --lang vi --genres "Kỳ ảo,Bí ẩn" --duration 1h
    /opt/novel-venv/bin/python <plugin-root>/scripts/engine.py status --project <path>
    /opt/novel-venv/bin/python <plugin-root>/scripts/engine.py resume --project <path>

Quản lý plugin bằng codex plugin bên trong đúng Docker và đúng CODEX_HOME volume.
Không dùng Codex Windows để cài/gỡ nhầm bản. doctor chỉ đọc cấu hình/capabilities;
doctor --live là một yêu cầu kỹ thuật nhỏ nếu được yêu cầu, không tạo truyện.
Python >=3.11, dependency chạy là jsonschema; transport dùng custom provider responses
với env_key hiện có, child Codex không có shell, plugin, hook hay subagent.

## Sản phẩm

- output/full_novel_audio.txt: bản đọc liền, có câu xướng chương.
- output/audio/chapters/: bản chia chương để render riêng; chọn cách này hoặc bản liền.
- output/full_novel.txt, output/chapters/: văn chương đã commit, giữ nguyên.
- output/audio_manifest.json, output/narration_guide.md: thứ tự, hash và hướng dẫn dựng.
- output/story_overview.md, output/export.json, output/delivery_report.json.
- output/editorial_review.md/json: kết luận AI, bằng chứng, lỗi và đề nghị sửa.

Engine không tổng hợp TTS. Chưa đo hay nghe thử audio; nên kiểm tra một mẫu phát âm trước
khi dựng toàn truyện. Các đánh giá là nhận định AI, không cam kết văn chương hoàn hảo.

## Phục hồi và kiểm thử

Canon bất biến có checksum; CURRENT chuyển nguyên tử. Khóa hệ điều hành chặn hai runner
cùng ghi. Export dẫn xuất có thể dựng lại mà không gọi model. Lỗi kỹ thuật phù hợp có
tối đa hai lần phục hồi; nếu API/storage vẫn không dùng được, giữ bản văn thật, checkpoint
và báo cáo gián đoạn, không bịa chương thiếu. Tôn trọng pause.

    python -m unittest discover -s tests -v
    python scripts/build_release.py --output ../dist

Fixture kiểm tra luồng, định dạng, giao dịch, giới hạn và tương thích; chất lượng văn học
phải được kiểm chứng bằng truyện thật và phản hồi người nghe. Vận hành:
[OPERATIONS.md](docs/OPERATIONS.md). Kiến trúc trước đây: [DESIGN.md](docs/DESIGN.md).

Legacy3.9 projects retain audio_first_v2 and their C-owned introduction workflow. New4.0 projects use the A-owned three-part script; C directs and voices that exact introduction once.

Responses provider compatibility: [PROVIDER_COMPATIBILITY.md](docs/PROVIDER_COMPATIBILITY.md). Native and explicit prompt schemas share one validated output contract.
