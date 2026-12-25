from pathlib import Path

from controlwin.config import Settings
from controlwin.files import read_user_file
from controlwin.music import equalizer_bars, find_song
from controlwin.select import selection_task
from controlwin.style import shell_fill


def test_island_takes_dropped_files_instead_of_the_text_box():
    """Fayl orolga tashlanadi. Yozish maydoni faylni o'g'irlamaydi."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from controlwin.island import Island
    app = QApplication.instance() or QApplication([])
    island = Island(Settings())
    assert island.acceptDrops()
    assert island.input.acceptDrops() is False
    assert island.clip.acceptDrops()
    assert island.attach_button is not None
    island.close()
    assert app is not None


def test_pdf_file_text_is_read(tmp_path):
    """PDF ichidagi matn o'qiladi."""
    path = tmp_path / "hisobot.pdf"
    path.write_bytes(
        b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        b"4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 20 100 Td (Salom fayl) Tj ET\nendstream\nendobj\n"
        b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF\n"
    )
    text = read_user_file(path)
    assert "Salom fayl" in text


def test_dropped_text_file_is_read(tmp_path):
    """Foydalanuvchi yuborgan matn fayli o'qiladi."""
    path = tmp_path / "eslatma.txt"
    path.write_text("Ertaga soat 9 da uchrashuv.", "utf-8")
    text = read_user_file(path)
    assert "Ertaga soat 9 da uchrashuv." in text
    assert path.name in text


def test_song_is_found_by_name(tmp_path):
    """Qo'shiq nomi bo'yicha mahalliy fayl topiladi."""
    song = tmp_path / "Hamdam Sobirov - Yor.mp3"
    song.write_bytes(b"ID3fake")
    found = find_song("Hamdam Sobirov", [tmp_path])
    assert found == song
    spoken = find_song("Hamdam Sobirov ijrosida qo'shiqni qo'yib ber", [tmp_path])
    assert spoken == song


def test_song_request_is_recognized():
    """Qo'shiq so'rovi YouTube'dan oldin mahalliy ijroga ajratiladi."""
    from controlwin.music import wants_song
    assert wants_song("Hamdam Sobirov ijrosida qo'shiqni qo'yib ber")
    assert wants_song("Hamdam Sobirov qo'y")
    assert not wants_song("bloknotni och")


def test_wav_song_starts_playing(tmp_path):
    """Mahalliy wav fayl ijro etila boshlaydi."""
    import time
    import wave
    from controlwin.music import MusicPlayer
    path = tmp_path / "sinov.wav"
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x10" * 24000)
    player = MusicPlayer()
    player.play(path)
    time.sleep(0.25)
    started = player.playing or player.title == "sinov"
    player.stop()
    assert started


def test_marked_region_becomes_a_task():
    """Belgilangan doira yoki to'rtburchak keyingi buyruqqa qo'shiladi."""
    text = selection_task("shu yerni o'qi", "box", 10, 20, 110, 80)
    assert "shu yerni o'qi" in text
    assert "box" in text or "to'rtburchak" in text
    assert "10" in text and "110" in text
    circle = selection_task("shu yerni o'qi", "circle", 100, 100, 130, 140)
    assert "left=50" in circle and "right=150" in circle
    from controlwin.select import region_box
    assert region_box(text) == (10, 20, 100, 60)
    assert "close-up" in text.casefold() or "yaqin" in text.casefold()


def test_shell_skin_changes_the_island_fill():
    """Qobiq rangi va turi almashtiriladi."""
    assert shell_fill("qora") != shell_fill("oq")
    assert Settings().island_skin == "qora"
    assert Settings().show_clock is True
    assert Settings().show_equalizer is True


def test_equalizer_has_more_bars_while_a_song_plays():
    """Qo'shiq ketayotganda ekvalayzer ustunlari ko'payadi va balandlik oladi."""
    idle = equalizer_bars(playing=False, level=0.0)
    live = equalizer_bars(playing=True, level=0.8)
    assert len(live) > len(idle)
    assert max(live) > max(idle)
