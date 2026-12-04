> Bản V3 gốc được giữ để đối chiếu. Thiết kế đã hoàn thiện và mã nguồn V3.1 nằm tại
> [seed-to-novel-engine/docs/DESIGN.md](seed-to-novel-engine/docs/DESIGN.md).
> Các tuyên bố bảo đảm tuyệt đối dưới đây đã được thay bằng cơ chế kiểm tra và giới hạn cụ thể trong V3.1.

# SEED-TO-NOVEL ENGINE V3 (LEAN & HIGH-IMPACT EDITION)
## Đặc tả kỹ thuật & Quy trình Sáng tác Tiểu thuyết Tự động cho Codex CLI

**Phiên bản:** 3.0-production  
**Mục tiêu cốt lõi:** Nhanh, tiêu thụ token tỷ lệ thuận với độ dài, tuyệt đối không có "mùi AI", logic chặt chẽ (không bịa đặt mâu thuẫn), mở đầu luôn giới thiệu rõ nhân vật và thế giới, và **mọi mốc thời lượng đều là một bộ truyện hoàn chỉnh từ đầu đến kết**.  
**Hệ điều hành mục tiêu:** Đa nền tảng (ưu tiên Windows, Python 3.11+, lưu trữ UTF-8).  
**Kiến trúc lưu trữ:** JSON-based SSOT (Single Source of Truth) + File-system Staging (`ssot/`, `temp/`, `output/`). Loại bỏ hoàn toàn SQLite, content-addressed blobs và span-offset gây nghẽn cổ chai ở bản V2.

---

# 1. NGUYÊN TẮC BẤT DI BẤT DỊCH (CORE MANDATES)

1. **Mỗi mốc thời lượng là một truyện trọn vẹn (Complete Story Guarantee):**
   - Dù người dùng chọn `30m` (mì ăn liền), `1h`, `3h` hay `10h`, tác phẩm sinh ra **bắt buộc phải có Mở – Thân – Cao trào – Kết thúc hoàn chỉnh** trong đúng thời lượng đó.
   - AI được quyền tự chọn kiểu kết phù hợp nhất với cốt truyện (Kết đóng viên mãn, Kết mở gợi suy ngẫm, Kết bi tráng, hoặc Kết lật kèo/Twist), miễn là giải quyết trọn vẹn xung đột chính đã nêu ở đầu truyện.
2. **Mở đầu bắt buộc phải định hướng người nghe (Mandatory Opening Grounding):**
   - Tuyệt đối cấm kiểu mở đầu đánh đố, mập mờ, tả cảnh sáo rỗng hoặc ném người nghe vào giữa một trận chiến mà không biết ai là ai.
   - Trong **300 đến 500 chữ đầu tiên của Chương 1**, truyện bắt buộc phải giải thích rõ ràng, tự nhiên và cuốn hút 3 yếu tố:
     1. **Nhân vật chính là ai?** (Tên, thân phận, tính cách cốt lõi, hoàn cảnh hiện tại).
     2. **Thế giới này vận hành thế nào?** (Bối cảnh xã hội, quy tắc sức mạnh/nghề nghiệp/luật lệ đặc trưng liên quan trực tiếp đến hạt giống).
     3. **Biến cố / Mục tiêu trước mắt là gì?** (Tại sao người nghe phải quan tâm ngay lúc này?).
3. **Chi phí & Tốc độ tỷ lệ thuận với Thời lượng (Proportional Scaling):**
   - Truyện 30 phút phải dùng ít lệnh gọi model nhất (gộp bước lập dàn ý), chạy xong trong vài phút. Truyện 10 tiếng mới dùng cơ chế lập dàn ý cuốn chiếu theo từng Hồi (Arc).
4. **Cấm bịa đặt ngoài SSOT (Zero Unregistered Hallucination):**
   - Nhân vật không được tự dưng rút ra một vật phẩm, chiêu thức, mối quan hệ hay thông tin bí mật chưa từng được khai báo trong `ssot/` hoặc chưa được cài cắm ở đoạn trước.
5. **Triệt tiêu văn phong AI (Strict Anti-AI Prose):**
   - Văn phong phải rành mạch, giàu hình ảnh cụ thể, câu chữ tự nhiên như tiểu thuyết gia thực thụ viết cho người nghe đài/audio.

---

# 2. ĐẦU VÀO & QUY ĐỔI THỜI LƯỢNG (INPUT & SCALING MATRIX)

## 2.1. Cấu trúc Đầu vào (5 Tham số End-to-End)
Khi người dùng gọi lệnh khởi tạo và chạy, hệ thống nhận 5 tham số:
1. `seed`: Hạt giống cốt truyện (văn bản trực tiếp hoặc đường dẫn file `.txt`).
2. `language`: Ngôn ngữ đích (`vi`, `en`, `ja`, `ko`, `de` — mặc định `vi`).
3. `base_genres`: 2 thể loại chính do người dùng cung cấp (ví dụ: `["Tu tiên", "Trinh thám"]` hoặc `["Đô thị", "Báo thù"]`). **Engine tự động phân tích `seed` để bổ sung thêm 3 đến 4 thể loại phụ / tropes** (ví dụ: `["Đấu trí", "Nhịp độ nhanh", "Phản diện thông minh", "Hệ thống ẩn"]`) nhằm tạo bản sắc riêng.
4. `duration`: Mốc thời lượng ước tính, chỉ nhận 1 trong 4 giá trị: `30m`, `1h`, `3h`, `10h`.
5. `custom_rules` *(Tùy chọn)*: Yêu cầu riêng của người dùng (ví dụ: "Ngôi kể thứ nhất, kết buồn, không có hậu cung").

## 2.2. Bảng Quy đổi Thời lượng & Ngân sách Chữ (Chuẩn đọc 160 chữ/phút)

Mỗi chương (Chapter) được chuẩn hóa ở mức **$2.400 \pm 200$ chữ** (tương đương $\approx 15$ phút nghe audio).

| Mốc thời lượng | Tổng số chữ mục tiêu | Số chương | Cấu trúc cốt truyện | Chế độ vận hành (Tối ưu tốc độ) |
| :--- | :--- | :--- | :--- | :--- |
| **`30m`** *(Mì ăn liền)* | $\approx 4.800$ chữ | **2 Chương** | **1 Hồi duy nhất:** Chương 1 (Giới thiệu nhân vật/thế giới + Biến cố + Đẩy lên đỉnh điểm) $\rightarrow$ Chương 2 (Cao trào giải quyết + Lật kèo + Kết thúc). | **Fast-Track:** Gộp Bước 2, 3, 4 thành 1 lần gọi Architect duy nhất. Toàn truyện chỉ tốn $\approx 5$ lệnh gọi AI. |
| **`1h`** *(Truyện vừa)* | $\approx 9.600$ chữ | **4 Chương** | **2 Hồi:** Ch.1 (Định hình & Biến cố) $\rightarrow$ Ch.2 (Phản kích & Mở rộng) $\rightarrow$ Ch.3 (Bế tắc & Cú Twist) $\rightarrow$ Ch.4 (Cao trào & Kết cục). | **Compact-Track:** Lên kịch bản chi tiết cả 4 chương ngay từ đầu trong 1 lần gọi. Toàn truyện tốn $\approx 9$ lệnh gọi AI. |
| **`3h`** *(Tiểu thuyết ngắn)* | $\approx 28.800$ chữ | **12 Chương** | **3 Hồi hoàn chỉnh:** Hồi 1 (Ch.1–3: Khởi đầu) $\rightarrow$ Hồi 2 (Ch.4–9: Xung đột leo thang & Phát triển) $\rightarrow$ Hồi 3 (Ch.10–12: Đại chiến & Kết thúc). | **Standard-Track:** Lập SSOT + Dàn ý 12 chương từ đầu; viết và đồng bộ trạng thái từng chương. |
| **`10h`** *(Trường thiên)* | $\approx 96.000$ chữ | **40 Chương** | **4 Hồi (Arcs), mỗi Hồi 10 chương:** Khóa trước kết cục ở Chương 40, nhưng mở rộng chi tiết cuốn chiếu từng Hồi để giữ độ sâu. | **Epic Rolling-Track:** Lập khung vĩ mô 4 Hồi; chi tiết hóa 10 chương một lần trước mỗi Hồi. |

---

# 3. CẤU TRÚC THƯ MỤC DỰ ÁN (WORKSPACE ARCHITECTURE)

Không sử dụng cơ sở dữ liệu phức tạp. Toàn bộ dự án nằm trong `projects/<project_slug>/` với 3 thư mục chức năng rõ ràng:

```text
projects/<project_slug>/
├── project_config.json          # Lưu 5 tham số đầu vào + 3-4 thể loại phụ đã sinh
├── ssot/                        # SINGLE SOURCE OF TRUTH (Nguồn sự thật duy nhất)
│   ├── world_and_style.json     # Luật thế giới, hệ thống sức mạnh/xã hội, quy tắc văn phong
│   ├── characters.json          # Hồ sơ nhân vật chính/phụ, tính cách, động cơ, trạng thái sống/chết
│   ├── active_state.json        # Trạng thái động: vị trí, vật phẩm, chiêu thức, thương tích, bí mật ai biết
│   └── story_roadmap.json       # Lộ trình cốt truyện, kiểu kết thúc, dàn ý các chương & tiến độ hiện tại
├── temp/                        # THƯ MỤC TẠM (Nháp & Ngữ cảnh cắt lát cho chương đang viết)
│   ├── context_pack_ch_N.json   # Dữ liệu lọc từ SSOT chỉ dành riêng cho Chương N
│   ├── draft_ch_N.md            # Bản nháp Chương N trước khi kiểm duyệt
│   └── qa_report_ch_N.json      # Báo cáo kiểm tra logic + Bản vá trạng thái (State Delta)
└── output/                      # THƯ MỤC XUẤT BẢN (Kết quả cuối cùng sạch đẹp)
    ├── chapters/                # Chứa từng file chapter_01.txt, chapter_02.txt...
    ├── full_novel_audio.txt     # Bản ghép hoàn chỉnh từ đầu đến kết, sạch Markdown, sẵn sàng đọc TTS
    └── story_overview.md        # Tóm tắt truyện, danh sách nhân vật, thể loại & thống kê độ dài
```

---

# 4. QUY TRÌNH 7 BƯỚC THỰC THI (END-TO-END 7-STEP PIPELINE)

Hệ thống được điều phối bởi một script Python gọn nhẹ (`orchestrator.py`), thực thi tuần tự 7 bước sau:

## Bước 1: Khởi tạo Dự án & Phối trộn Thể loại (Init & Genre Fusion)
1. Nhận 5 tham số đầu vào từ người dùng.
2. Tạo cấu trúc 3 thư mục `ssot/`, `temp/`, `output/`.
3. **Genre Expansion:** Dựa trên `seed` và 2 thể loại chính của người dùng, AI tự động chọn thêm **3 đến 4 thể loại phụ / nhãn cốt truyện (sub-genres/tropes)** bổ trợ trực tiếp cho hạt giống và lưu vào `project_config.json`.

## Bước 2: Thiết lập Thế giới, Nhân vật & Khóa Kết Cục (SSOT Foundation)
Khởi tạo `ssot/world_and_style.json` và `ssot/characters.json`:
1. **Hợp đồng Cốt truyện (Story Contract):** Xác định rõ câu hỏi trung tâm của bộ truyện, xung đột chính, và **chốt ngay kiểu kết thúc** (Kết đóng, Kết mở, Kết lật kèo...) để mọi chương đều hướng về đích đến này.
2. **Giải thích Thế giới (World Rules):** Thiết lập quy tắc vận hành của thế giới (cảnh giới, luật pháp, bối cảnh xã hội, giới hạn của sức mạnh/công nghệ). Quy định rõ: muốn đạt được lợi ích gì thì phải trả cái giá tương ứng (không có sức mạnh miễn phí vô lý).
3. **Hồ sơ Nhân vật (Character Profiles):**
   - *Nhân vật chính:* Tên, tuổi/thân phận, mục tiêu rõ ràng, điểm mạnh, khuyết điểm và nguyên tắc hành xử.
   - *Nhân vật phản diện / Đối trọng:* Phải có lý tưởng hoặc động cơ hợp lý từ góc nhìn của họ, có kế hoạch bài bản. **Cấm tạo phản diện ngốc nghếch, hống hách vô cớ chỉ để làm bao cát cho nhân vật chính.**
   - *Vật phẩm / Chiêu thức / Manh mối cốt lõi:* Khai báo danh sách ban đầu vào `ssot/active_state.json`.

## Bước 3: Lập Lộ trình Thời gian & Kịch bản Chương (Roadmap & Beats)
Khởi tạo `ssot/story_roadmap.json` dựa trên tổng số chương ($N \in \{2, 4, 12, 40\}$):
1. Phân bổ cốt truyện từ `seed` vào đúng $N$ chương theo chuỗi nhân quả chặt chẽ: `Nguyên nhân -> Hành động -> Hệ quả -> Biến cố mới`.
2. **Thiết kế Chương 1 đặc biệt:** Bắt buộc gắn cờ `MANDATORY_WORLD_AND_CHARACTER_INTRO = true` ở nửa đầu Chương 1.
3. **Thiết kế Chương $N$ (Chương cuối):** Bắt buộc giải quyết xung đột trung tâm, trả hết các nút thắt chính và khép lại bộ truyện đúng theo kiểu kết đã chọn.
4. *(Tối ưu tốc độ cho mốc `30m` và `1h`)*: Gộp Bước 1 (phần sinh thể loại phụ), Bước 2 và Bước 3 vào **1 lệnh gọi AI duy nhất (`Master Blueprint Call`)** để tiết kiệm tối đa thời gian và token.

## Bước 4: Đóng gói Ngữ cảnh & Lên Khung Chương $k$ (`temp/` Context Slicing)
Trước khi viết Chương $k$ (với $1 \le k \le N$), Python script không nạp toàn bộ SSOT (tránh quá tải khi viết truyện dài) mà tạo file `temp/context_pack_ch_k.json` gồm:
1. Luật thế giới cốt lõi và Hồ sơ văn phong.
2. Trạng thái hiện tại trong `ssot/active_state.json` (chỉ lọc những nhân vật, vật phẩm, địa điểm, ân oán xuất hiện trong Chương $k$).
3. Tóm tắt các sự kiện đã xảy ra từ Chương $1$ đến $k-1$ + **300 chữ cuối cùng của Chương $k-1$** để nối mạch văn mượt mà.
4. Kịch bản 3–4 phân cảnh (Beats) của Chương $k$: mỗi phân cảnh làm rõ bối cảnh, mục tiêu nhân vật, diễn biến và sự thay đổi trạng thái.

## Bước 5: Sáng tác Bản nháp Chương $k$ (High-Clarity Drafting)
Một **Master Writer Agent** nhận `temp/context_pack_ch_k.json` và viết trọn vẹn Chương $k$ ($\approx 2.400$ chữ) lưu vào `temp/draft_ch_k.md`. Writer bắt buộc tuân thủ:
1. **Nếu $k = 1$ (Chương mở đầu):** Dành ngay đoạn mở đầu để giới thiệu mạch lạc nhân vật chính là ai, đang ở đâu, thế giới này có quy luật gì đặc biệt và tình cảnh hiện tại ra sao trước khi đẩy vào xung đột.
2. **Ranh giới Nhận thức (Epistemic Boundary):** Nhân vật chỉ nói và hành động dựa trên trường `known_by_character` trong SSOT. Những gì chỉ người nghe biết (`known_by_audience`) thì nhân vật tuyệt đối không được tự dưng đoán mò trúng phóc nếu không có manh mối.
3. **Luật Nhân quả & Không bịa đặt:** Không tự ý thêm bảo bối, kỹ năng hay nhân vật cứu viện từ trên trời rơi xuống. Nếu thắng kẻ mạnh hơn, phải dùng đúng địa hình, cái bẫy hoặc vật phẩm đã được ghi nhận trong `active_state.json`.
4. **Chuẩn Văn bản Audio:** Không dùng bảng biểu, không dùng ký hiệu hệ thống rối mắt, ngắt câu rõ ràng, khi hội thoại phải làm rõ ai đang nói bằng hành động hoặc ngữ khí.

## Bước 6: Kiểm duyệt Logic & Trích xuất Trạng thái (Combined QA & State Extractor)
Thay vì gọi nhiều Agent gây chậm trễ, **chỉ dùng 1 lệnh gọi `Verifier & State Agent` duy nhất** sau khi viết xong `temp/draft_ch_k.md`:
1. **Đối chiếu Logic (Logic Check):** Kiểm tra xem bản nháp có vi phạm SSOT không:
   - Nhân vật đã chết hoặc ở xa có tự dưng xuất hiện không?
   - Vật phẩm đã dùng hết ở chương trước có bị đem ra dùng lại không?
   - Có bị "nhảy cóc" tiến trình (chưa tới chương kết đã giải quyết xong trùm cuối, hoặc ngược lại câu giờ làm trễ lộ trình) không?
   - Mở đầu Chương 1 đã giải thích rõ nhân vật và thế giới chưa?
2. **Cơ chế Sửa lỗi Tức thời (Surgical Repair - Tối đa 1 lần):**
   - Nếu phát hiện lỗi nghiêm trọng (`verdict = "REPAIR_NEEDED"`), chỉ rõ đoạn văn sai và yêu cầu Writer viết lại đúng đoạn đó trong 1 lượt duy nhất.
3. **Trích xuất Biến đổi Trạng thái (State Delta Extraction):**
   - Ngay trong cùng lần gọi, Agent xuất ra cấu trúc JSON `state_delta` ghi nhận mọi thay đổi vừa diễn ra trong Chương $k$: nhân vật mới xuất hiện, vị trí mới, vật phẩm thu được/mất đi, vết thương, cấp độ mới, bí mật vừa lộ và tóm tắt 3 câu về sự kiện chính của chương.

## Bước 7: Đồng bộ SSOT & Xuất bản (Commit & Continuous Export)
1. **Cập nhật SSOT:** Python script lấy `state_delta` từ Bước 6 cập nhật đè vào `ssot/active_state.json`, `ssot/characters.json` và đánh dấu hoàn thành Chương $k$ trong `ssot/story_roadmap.json`.
2. **Lưu Chương:** Làm sạch định dạng văn bản của `temp/draft_ch_k.md` và xuất sang `output/chapters/chapter_k.txt`.
3. **Vòng lặp hoặc Hoàn tất:**
   - Nếu $k < N$: Quay lại **Bước 4** để viết Chương $k+1$. (Đối với mốc `10h`, cứ mỗi 10 chương sẽ gọi 1 lệnh mở rộng dàn ý cho Hồi tiếp theo).
   - Nếu $k = N$ (Đã viết xong chương kết): Ghép toàn bộ các chương thành `output/full_novel_audio.txt` liền mạch, xuất `output/story_overview.md` và báo cáo hoàn tất.

---

# 5. BỘ QUY TẮC CHỐNG VĂN PHONG AI & KỂ CHUYỆN CUỐN HÚT (ANTI-AI STYLE GUIDE)

Mọi Prompt của Writer Agent trong plugin bắt buộc phải nhúng bộ luật kiểm soát chất lượng văn chương sau đây:

## 5.1. Danh sách Cụm từ "Mùi AI" Bị Cấm Tuyệt Đối (Banned AI Clichés)
Cấm sử dụng các mẫu câu dịch máy hoặc sáo rỗng đặc trưng của LLM:
- *Cấm các cụm tả cảm xúc rập khuôn:* "Một tia lạnh lẽo/khó hiểu xẹt qua đáy mắt", "Khoé miệng nhếch lên một đường cong tự giễu/bí ẩn", "Hít sâu một hơi khí lạnh", "Không khí xung quanh như đông cứng lại", "Trái tim như bị một bàn tay vô hình bóp nghẹt".
- *Cấm các cấu trúc chuyển đoạn máy móc:* "Nhưng mà, đúng lúc này...", "Không ai biết rằng, một cơn bão lớn sắp ập đến", "Đây không chỉ là..., mà còn là...", "Thời gian thấm thoắt thoi đưa".
- *Cấm tóm tắt cảm xúc thay vì kể chuyện:* Không viết "Hắn cảm thấy vô cùng tức giận và quyết tâm trả thù". Phải viết qua hành động cụ thể, lời nói và quyết định thực tế của nhân vật.

## 5.2. Nguyên tắc Kể chuyện Rành mạch, Hợp lý (Clarity & Storytelling Rules)
1. **Luật "Định vị Rõ ràng" (Grounding First):**
   - Mỗi khi chuyển sang bối cảnh mới hoặc giới thiệu nhân vật mới, phải dùng 2–3 câu gãy gọn để người nghe hình dung ngay: *Đây là đâu? Người này trông như thế nào, có quan hệ gì với nhân vật chính?*
2. **Luật "Nhân quả Minh bạch" (Explicit Causality):**
   - Mọi kế hoạch, âm mưu hay pha lật kèo đều phải được giải thích rõ nguyên lý. Nếu nhân vật chính phát hiện ra lời nói dối của kẻ thù, phải chỉ rõ kẻ thù đã lộ sơ hở ở câu nói hay hành động nào, tuyệt đối không viết kiểu "Nhờ trực giác nhạy bén, hắn biết ngay đối phương đang nói dối".
3. **Thoại có Mục đích & Cá tính (Distinct Dialogue):**
   - Mỗi nhân vật có cách xưng hô và nhịp điệu câu nói riêng theo xuất thân (kẻ bề trên nói ngắn gọn áp đặt; kẻ buôn bán nói thực dụng; người học thức nói điềm đạm). Không để mọi nhân vật nói chuyện cùng một giọng văn triết lý giống hệt nhau.
4. **Nhịp điệu Đa dạng (Pacing Variation):**
   - Đan xen giữa câu ngắn dồn dập (khi hành động, tranh cãi, kịch tính) và câu dài vừa phải (khi giải thích bối cảnh, miêu tả nội tâm, kết nối sự kiện) để người nghe không bị mệt tai.

---

# 6. ĐẶC TẢ DỮ LIỆU SSOT (JSON SCHEMAS TINH GỌN)

Hệ thống chỉ dùng 4 cấu trúc JSON phẳng, dễ đọc và không bao giờ gây lỗi parse cho AI:

## 6.1. `ssot/world_and_style.json`
```json
{
  "title": "Tên bộ truyện",
  "language": "vi",
  "duration_tier": "30m",
  "total_chapters": 2,
  "main_genres": ["Huyền huyễn", "Trinh thám"],
  "sub_genres": ["Đấu trí", "Nhịp độ nhanh", "Bí ẩn cổ xưa", "Kết lật kèo"],
  "story_contract": {
    "central_conflict": "Mô tả rõ xung đột cốt lõi từ đầu đến cuối",
    "ending_type": "twist_ending",
    "ending_summary": "Chốt rõ kết cục ở chương cuối sẽ diễn ra như thế nào"
  },
  "world_rules": [
    "Quy tắc 1: Giải thích bối cảnh thế giới và hệ thống vận hành",
    "Quy tắc 2: Giới hạn và cái giá phải trả khi sử dụng sức mạnh/quyền lực"
  ],
  "narrative_voice": {
    "pov": "Ngôi thứ ba giới hạn (theo sát nhân vật chính)",
    "tone": "Rõ ràng, sắc sảo, cuốn hút, giải thích mạch lạc"
  }
}
```

## 6.2. `ssot/active_state.json` (Được cập nhật tự động sau mỗi chương)
```json
{
  "current_chapter_completed": 1,
  "current_time_and_location": "Đêm ngày thứ 2, tại mật thất thành Vân Lâm",
  "protagonist_status": {
    "condition": "Bị thương nhẹ ở vai trái, tinh thần tỉnh táo",
    "level_or_rank": "Cấp bậc / Địa vị hiện tại",
    "inventory": ["Lệnh bài đồng", "Bức thư mật chưa mở"],
    "abilities_or_skills": ["Kỹ năng A", "Kỹ năng B"]
  },
  "epistemic_state": {
    "known_by_protagonist": [
      "Biết kẻ ám sát dùng độc của nhà họ Lý"
    ],
    "known_only_by_audience": [
      "Người hầu thân cận thực chất là tai mắt của phản diện"
    ]
  },
  "active_relationships": [
    {
      "character_name": "Lý Thương",
      "role": "Phản diện chính",
      "status": "Đang truy tìm nhân vật chính, chưa biết mật thất bị lộ"
    }
  ],
  "chronological_event_log": [
    "Chương 1: Giới thiệu thân phận Trần Phong là thợ giải mã cổ ngữ tại thành Vân Lâm, phát hiện án mạng tại thư viện và lấy được lệnh bài đồng."
  ]
}
```

## 6.3. `temp/qa_report_ch_N.json` (Output của Bước 6)
```json
{
  "chapter": 1,
  "verdict": "PASS",
  "opening_grounding_check": "PASS - Đã giới thiệu rõ thân phận nhân vật và quy tắc thế giới trong 350 chữ đầu",
  "logic_issues": [],
  "repair_instruction": null,
  "state_delta": {
    "new_time_and_location": "Đêm ngày thứ 2, tại mật thất thành Vân Lâm",
    "protagonist_condition": "Bị thương nhẹ ở vai trái",
    "items_gained": ["Lệnh bài đồng"],
    "items_consumed": [],
    "new_facts_learned_by_protagonist": ["Kẻ ám sát dùng độc nhà họ Lý"],
    "new_facts_revealed_to_audience": ["Người hầu là nội gián"],
    "chapter_summary_log": "Chương 1: Giới thiệu thân phận Trần Phong..."
  }
}
```

---

# 7. CẤU TRÚC CODE PLUGIN & GIAO DIỆN LỆNH (IMPLEMENTATION CONTRACT)

## 7.1. Bố cục Mã nguồn Tinh gọn
Không tạo các module rỗng hoặc bài test giả lập phức tạp. Toàn bộ plugin nằm gọn trong cấu trúc:

```text
seed-to-novel-v3/
├── plugin.json
├── README.md
├── skills/
│   └── novel/
│       └── SKILL.md             # Giao diện nhận lệnh trực tiếp trong Codex CLI
└── src/novel_engine/
    ├── __init__.py
    ├── cli.py                   # Xử lý tham số dòng lệnh (run, resume, status)
    ├── orchestrator.py          # Vòng lặp 7 bước End-to-End
    ├── state_manager.py         # Đọc/ghi JSON SSOT, cắt ngữ cảnh sang temp/
    ├── llm_client.py            # Gọi model qua Codex CLI / OpenAI API với JSON Schema
    └── prompts.py               # Bộ Prompt chuẩn cho Blueprint, Writer, và QA+State
```

## 7.2. Lệnh Thực thi Duy nhất (One-Command End-to-End)
Người dùng chỉ cần gọi qua skill `$novel` trong Codex CLI hoặc chạy trực tiếp bằng lệnh Python:

```powershell
python -m novel_engine run `
  --seed "Một thợ rèn mù ở thế giới nơi vũ khí mang linh hồn phát hiện thanh kiếm gãy của vị vua phản quốc thực chất đang nói thật về lịch sử bị làm giả." `
  --lang vi `
  --genres "Kỳ ảo,Bí ẩn" `
  --duration 30m `
  --custom "Kết thúc bất ngờ, văn phong trầm ổn, giải thích thế giới thật rõ ở đầu truyện"
```

Khi lệnh được gọi:
1. Terminal hiển thị ngay tiến độ từng bước: `[Bước 1/7] Khởi tạo & Phối thể loại...` $\rightarrow$ `[Bước 2-3/7] Xây dựng SSOT & Lộ trình...` $\rightarrow$ `[Bước 4-7/7] Viết & Đồng bộ Chương 1/2...`.
2. Nếu bị ngắt quãng giữa chừng (mất mạng, tắt máy), lệnh `python -m novel_engine resume --project <slug>` sẽ đọc `ssot/active_state.json` và tiếp tục ngay từ chương đang viết dở mà không mất dữ liệu các chương trước.
3. Ngay khi hoàn tất chương cuối cùng, xuất đường dẫn file `output/full_novel_audio.txt` sẵn sàng sử dụng.

---

# 8. YÊU CẦU TRIỂN KHAI DÀNH CHO CODEX

1. **Ưu tiên Tốc độ & Thực chiến:** Viết code Python sạch, dùng thư viện chuẩn (`json`, `pathlib`, `argparse`, `subprocess`), không cài đặt thêm database hay framework nặng nề.
2. **Chất lượng Prompt là Trái tim của Engine:** Trong file `prompts.py`, phải viết chi tiết, rõ ràng các chỉ dẫn về:
   - Cách tự sinh 3–4 thể loại phụ hợp với `seed`.
   - Quy tắc **Mandatory Opening Grounding** (bắt buộc giải thích nhân vật và thế giới ở đầu Chương 1).
   - Danh sách cấm các câu văn sáo rỗng của AI.
   - Quy tắc kiểm tra logic và trích xuất `state_delta` chính xác.
3. **Sẵn sàng Chạy Thật:** Đảm bảo luồng `run` hoạt động trơn tru từ lúc nhận `seed` cho đến khi sinh ra file truyện hoàn chỉnh trong `output/`.
