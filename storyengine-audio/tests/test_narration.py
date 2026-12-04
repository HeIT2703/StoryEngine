from storyengine_audio.narration import plan_chunks


def test_sentence_chunks_keep_decimals_abbreviations_and_tags():
    source = (
        '\ufeffTS. Hoa nói: “Nhiệt độ là 3.5 độ.” '
        "Chờ nghe <en>Mr. Fox</en> nhé.\r\n\r\nĐi nào!"
    )
    clips = plan_chunks(source, "sentence")
    assert [clip["text"] for clip in clips] == [
        'TS. Hoa nói: “Nhiệt độ là 3.5 độ.”',
        "Chờ nghe <en>Mr. Fox</en> nhé.",
        "Đi nào!",
    ]
    assert all(source[clip["source_start"]:clip["source_end"]] == clip["text"] for clip in clips)


def test_short_chunks_keep_paragraphs_and_preserve_long_sentences():
    long = "Cậu " + "rất " * 250 + "mừng."
    source = f"Ting! Bà quay lại. Cậu reo lên. Bà bật cười.\n\n{long}\n\nĐã tối."
    clips = plan_chunks(source, "short")
    texts = [clip["text"] for clip in clips]
    assert texts == ["Ting! Bà quay lại. Cậu reo lên.", "Bà bật cười.", long, "Đã tối."]
    assert " ".join(texts) == " ".join(source.split())
    assert max(clip["source_end"] for clip in clips) == len(source)
