"""Local, escaped manual review of semantic frames and their actual prompts."""

import html
import json
import re

from .util import atomic_write


def write_review(root, frames, units, config, delivery=None):
    cards = []
    packed_references = {file.stem for file in (root / "conditioning").glob("*.png")}
    for frame in frames:
        first, last = frame["source_start"], frame["source_end"]
        aliases = config.get("review_source_aliases", {})
        original = f" · Gốc {aliases[str(first)]}–{aliases[str(last)]}" if str(first) in aliases and str(last) in aliases else ""
        candidates = frame.get("candidates", [])
        selected = next((c for c in candidates if c.get("path") == frame.get("image")), None)
        prompt = selected.get("prompt", "") if selected else ""
        thumbnails = []
        for index, sha in enumerate((selected or {}).get("conditioning_reference_hashes", []), 1):
            if isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{64}", sha) and sha in packed_references:
                path = f"../conditioning/{sha}.png"
                thumbnails.append(f'<a href="{path}"><img loading="lazy" src="{path}" alt="Tham chiếu MOSS {index}"></a>')
            else:
                thumbnails.append(f'<p>Thiếu tệp tham chiếu cục bộ số {index}.</p>')
        reference_panel = ('<details class="references"><summary>Ảnh tham chiếu đã gửi MOSS</summary>'
                           + ''.join(thumbnails) + '</details>') if thumbnails else ''
        image = '<p class="pending">Chưa có ảnh — đây là kế hoạch.</p>'
        if frame.get("image"):
            image = f'<img loading="lazy" src="../{html.escape(frame["image"], quote=True)}" alt="Khung {frame["shot"]}">'
        source = frame["narration"]
        data = {k: frame.get(k) for k in ("representation", "depicted_source_unit", "grouping_reason", "performance_direction", "text_elements", "character_refs", "prompt_format", "layout_items")}
        if "conditioning_focus" in frame:
            data.update(opening_cut_ids=frame.get("opening_cut_ids"), conditioning_focus=frame["conditioning_focus"],
                        actual_reference_selection=selected.get("reference_selection") if selected else None)
        for key in ("screen_moment_ids", "frozen_instant_en", "viewer_takeaway_en", "hold_rationale", "editing_cue"):
            if key in frame:
                data[key] = frame[key]
        shot = html.escape(str(frame["shot"]), quote=True)
        search = html.escape((str(frame["shot"]) + " " + source + " " + prompt + " " + json.dumps(data, ensure_ascii=False)).casefold(), quote=True)
        has_image = "yes" if frame.get("image") else "no"
        cards.append(
            f'<article id="shot-{shot}" data-image="{has_image}" data-search="{search}">'
            f'<h2><a href="#shot-{shot}">Khung {shot}</a> · Nguồn {first}–{last}{html.escape(original)}</h2>'
            f'<p>{html.escape(frame["status"])} · {last-first+1} đơn vị nguồn dùng chung ảnh'
            f' · {frame["duration_seconds"]:.1f}s ({"audio timing" if frame.get("duration_seconds_estimate") is None else "ước tính"})</p>{image}'
            f'<blockquote>{html.escape(source)}</blockquote>'
            f'{reference_panel}'
            '<details><summary>Ý đồ phân cảnh và chữ trên ảnh</summary><pre>'
            + html.escape(json.dumps(data, ensure_ascii=False, indent=2)) + '</pre></details>'
            '<details><summary>Prompt MOSS thực tế của ảnh này</summary><pre>'
            + html.escape(prompt or "Chưa dispatch. Chỉ dẫn AI đã soạn:\n" + frame.get("draw_prompt", "")) + '</pre></details></article>'
        )
    page = '''<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>StoryEngine — kiểm tra phân cảnh</title><style>
body{background:#10151c;color:#e8edf4;font:16px/1.6 system-ui;margin:24px}header{max-width:1100px;margin:auto}
input,select{padding:12px;background:#202b39;color:white;border:1px solid #53677f;border-radius:8px}
input{width:min(90%,620px)}a{color:#a3dcff}article:target{outline:2px solid #83d7ff}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:22px;margin-top:24px}
article{background:#1d2734;padding:20px;border-radius:10px}img{width:100%;height:auto;border-radius:6px}
.references img{width:auto;max-width:100%;max-height:240px;margin:8px 8px 0 0}
h2{font-size:20px}blockquote{border-left:3px solid #6bc2ec;padding-left:16px;margin-left:0;white-space:pre-wrap}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 monospace}details{margin-top:12px}summary{cursor:pointer;color:#83d7ff}
.pending{padding:50px 10px;text-align:center;background:#283344;color:#f4d584}[hidden]{display:none!important}
</style><header><h1>Kiểm tra minh họa theo ý nghĩa</h1><p>Đọc lời kể, xem ảnh và mở prompt để đánh giá thủ công.
GENERATED_UNREVIEWED chỉ có nghĩa ảnh đã được tạo. Các mốc thời gian vẫn là ước tính nếu chưa gắn audio thật.</p>'''
    page += f'<p>{len(units)} đơn vị nguồn · {len(frames)} khung · {html.escape(config["shot_policy"])}</p>'
    if delivery is not None:
        from .delivery import readiness

        status = readiness(delivery)
        error = delivery.get("pipeline_error")
        page += ('<aside role="status" style="border:2px solid #e9b85d;padding:16px">'
                 + ('<strong>Đủ dữ liệu bàn giao video · ảnh chưa được duyệt nội dung.</strong>' if status["ready_for_video"] else
                    '<strong>KẾT QUẢ CHƯA HOÀN TẤT — không phải toàn bộ truyện.</strong>')
                 + f'<p>Trạng thái: {html.escape(delivery.get("phase", "unknown"))}. '
                 + f'Đã phủ {delivery.get("source_units_planned", 0)}/{len(units)} đơn vị nguồn.</p>')
        if error:
            page += '<pre>' + html.escape(json.dumps(error, ensure_ascii=False, indent=2)) + '</pre>'
        page += '</aside>'
    page += '<p><a href="screen_coverage_report.json">Mật độ theo phần và các khung giữ lâu</a> · Cần nhìn ảnh để xác nhận minh hoạ đúng. editing_cue là đề xuất cho bước dựng video.</p>'
    if config.get("review_note"):
        page += '<p>' + html.escape(config["review_note"]) + '</p>'
    page += ('<input id="search" aria-label="Tìm khung, lời kể hoặc prompt" placeholder="Tìm mã khung, lời kể hoặc prompt…">'
             '<select id="image-filter" aria-label="Lọc theo tình trạng ảnh">'
             '<option value="">Tất cả khung</option><option value="yes">Có ảnh</option>'
             '<option value="no">Thiếu ảnh</option></select><p id="visible-count" role="status"></p></header><main>')
    page += "".join(cards) + '''</main><script>
const search = document.getElementById('search');
const filter = document.getElementById('image-filter');
const cards = Array.from(document.querySelectorAll('article'));
function updateReview() {
    const query = search.value.trim().toLocaleLowerCase();
    let visible = 0;
    for (const card of cards) {
        card.hidden = !card.dataset.search.includes(query) || (filter.value && card.dataset.image !== filter.value);
        if (!card.hidden) visible++;
    }
    document.getElementById('visible-count').textContent = `${visible} / ${cards.length} khung`;
}
search.addEventListener('input', updateReview);
filter.addEventListener('change', updateReview);
updateReview();
</script></html>'''
    atomic_write(root / "output/manual_review.html", page)
