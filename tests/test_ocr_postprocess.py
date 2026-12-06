from trsm.ocr_postprocess import cut_repetition


def test_text_without_loop_is_unchanged_including_newlines():
    text = "Sertralin 50 mg\nGünde bir kez\n\nKontrol 3 ay sonra"
    assert cut_repetition(text) == text


def test_single_word_loop_is_cut_after_first_copy():
    assert cut_repetition("ilaç başladı " + "tamam " * 8) == "ilaç başladı tamam"


def test_block_loop_is_cut_after_first_copy():
    assert cut_repetition("not: " + "şikayet yok " * 5) == "not: şikayet yok"


def test_two_copies_of_a_block_are_kept():
    text = "evet hayır evet hayır devam"
    assert cut_repetition(text) == text


def test_newlines_before_loop_are_preserved():
    cut = cut_repetition("Tarih: 12.03.2020\nİlaç: Lustral 50 mg\n" + "x " * 10)
    assert cut == "Tarih: 12.03.2020\nİlaç: Lustral 50 mg\nx"


def test_empty_text():
    assert cut_repetition("") == ""
