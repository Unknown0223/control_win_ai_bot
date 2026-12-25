import base64
import time

from controlwin.config import Settings
from controlwin.engine_live import LiveEngine
from controlwin.prompt import system_prompt
from controlwin.speech_local import speak, synthesize_uzbek


class _Mapper:
    mode = ""


class _Executor:
    mapper = _Mapper()
    request = ""


class _Session:
    def __init__(self):
        self.settings = Settings()
        self.executor = _Executor()
        self.speaker = None
        self.messages = []

    def message(self, text, partial=False):
        self.messages.append(text)

    def heard(self, text):
        pass

    def error(self, text):
        pass

    def state(self, name):
        pass

    def status(self, text):
        pass


def _wait(predicate, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("ovoz chiqmadi")


def test_local_reply_is_spoken_with_uzbek_neural_voice(monkeypatch):
    """Mahalliy javob Windows rus/ingliz ovozi bilan emas, o'zbek neural ovoz bilan aytiladi."""
    asked, played = [], []

    def synth(text):
        asked.append(text)
        return b"\x10\x00" * 480

    monkeypatch.setattr("controlwin.speech_local.synthesize_uzbek", synth)
    monkeypatch.setattr("controlwin.speech_local.play_pcm", lambda pcm: played.append(pcm))
    speak("Eshitaman")
    _wait(lambda: asked)
    assert asked == ["Eshitaman"]
    assert played and played[0]


def test_windowed_build_can_print_progress_without_a_console(monkeypatch):
    """Oynali dasturda konsol yo'q: ovoz modeli progress yozayotganda yiqilmasin."""
    import sys
    from controlwin.speech_local import ensure_stdio
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    ensure_stdio()
    sys.stdout.write("ok")
    sys.stderr.write("ok")


def test_uzbek_synthesis_prefers_local_gapiring_voice(monkeypatch):
    """Javob internetdagi Madina emas, kompyuterdagi o'zbek ovoz bilan chiqadi."""
    local = b"\x30\x00" * 240
    asked, madina = [], []

    class FakeEngine:
        def stream(self, text, voice=None, role="assistant", manner=None):
            asked.append(text)
            import numpy as np
            yield np.frombuffer(local, dtype=np.int16).astype("float32") / 32767.0

    monkeypatch.setattr("controlwin.speech_local._engine", lambda: FakeEngine())
    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3",
                        lambda text, voice="uz-UZ-MadinaNeural": madina.append(voice) or b"ID3fake-mp3")
    pcm = synthesize_uzbek("YouTube ochildi")
    assert asked and "YouTube" in asked[0]
    assert madina == []
    assert pcm[3840:-3840] == local
    assert pcm.startswith(b"\0\0") and pcm.endswith(b"\0\0")


def test_uzbek_synthesis_falls_back_to_madina_when_local_voice_fails(monkeypatch):
    """Mahalliy ovoz ishlamasa, javob Madina bilan aytiladi."""
    seen = {}

    def fetch(text, voice):
        seen["text"] = text
        seen["voice"] = voice
        return b"ID3fake-mp3"

    monkeypatch.setattr("controlwin.speech_local._engine",
                        lambda: (_ for _ in ()).throw(RuntimeError("model yo'q")))
    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3", fetch)
    monkeypatch.setattr("controlwin.speech_local.mp3_to_pcm", lambda mp3: b"\x20\x00" * 240)
    pcm = synthesize_uzbek("YouTube ochildi")
    assert seen["voice"] == "uz-UZ-MadinaNeural"
    assert "Yutub" in seen["text"]
    assert pcm[3840:-3840] == b"\x20\x00" * 240


def test_uzbek_synthesis_uses_madina_neural_voice(monkeypatch):
    """Sintez o'zbek Madina ovozini so'raydi va ijro uchun PCM qaytaradi."""
    seen = {}

    def fetch(text, voice):
        seen["text"] = text
        seen["voice"] = voice
        return b"ID3fake-mp3"

    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3", fetch)
    monkeypatch.setattr("controlwin.speech_local.mp3_to_pcm", lambda mp3: b"\x20\x00" * 240)
    pcm = synthesize_uzbek("YouTube ochildi")
    assert seen["voice"] == "uz-UZ-MadinaNeural"
    assert "Yutub" in seen["text"]
    assert "YouTube" not in seen["text"]
    assert pcm[3840:-3840] == b"\x20\x00" * 240
    assert pcm.startswith(b"\0\0") and pcm.endswith(b"\0\0")


def test_uzbek_tts_reads_o_and_g_as_whole_letters(monkeypatch):
    """Oddiy apostrof o'rniga o'zbek o'/g' harfi beriladi, aks holda ovoz bo'g'inlab o'qiydi."""
    seen = {}

    def fetch(text, voice="uz-UZ-MadinaNeural"):
        seen["text"] = text
        seen["voice"] = voice
        return b"ID3fake-mp3"

    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3", fetch)
    monkeypatch.setattr("controlwin.speech_local.mp3_to_pcm", lambda mp3: b"\x20\x00" * 240)
    synthesize_uzbek("Qo'shiq o'rtacha qo'yildi, tog' yonida.")
    assert "o'" not in seen["text"]
    assert "g'" not in seen["text"]
    assert "oʻ" in seen["text"]
    assert "gʻ" in seen["text"]
    assert seen["voice"] == "uz-UZ-MadinaNeural"


def test_spoken_uzbek_drops_written_notice_words():
    """TTS ga yozma ibora emas, og'zaki o'zbekcha boradi."""
    from controlwin.speech_local import prepare_uzbek_speech
    spoken = prepare_uzbek_speech("Ushbu videoni topdim va uni qo'ymoqchiman.")
    assert "ushbu" not in spoken.casefold()
    assert "qoʻyaman" in spoken
    assert "qoʻymoqchiman" not in spoken


def test_uzbek_tts_converts_cyrillic_and_curly_apostrophes(monkeypatch):
    """Kirillcha va egri apostrof ham Madina o'qiydigan lotin o'zbekchaga o'tadi."""
    seen = []

    def fetch(text, voice="uz-UZ-MadinaNeural"):
        seen.append(text)
        return b"ID3fake-mp3"

    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3", fetch)
    monkeypatch.setattr("controlwin.speech_local.mp3_to_pcm", lambda mp3: b"\x20\x00" * 240)
    synthesize_uzbek("Қўшиқ қўйилди")
    synthesize_uzbek("Ma'lumot bor.")
    synthesize_uzbek("Qo‘shiq ochildi")
    assert seen[0] == "qoʻshiq qoʻyildi."
    assert "Maʼlumot" in seen[1]
    assert "oʻ" in seen[2]
    assert "o‘" not in seen[2]


def test_live_setup_asks_for_uzbek_speech():
    """Gemini Live ovozi inglizcha urg'u bilan emas, o'zbekcha sozlanadi."""
    engine = LiveEngine(_Session(), Settings().preset())
    speech = engine.setup()["setup"]["generationConfig"]["speechConfig"]
    assert speech["languageCode"] == "uz"


def test_live_setup_hears_uzbek_instead_of_guessing_the_language():
    """Ovoz avtomatik til taxminida turkcha yoki portugalcha bo'lib qolmasin."""
    heard = LiveEngine(_Session(), Settings().preset()).setup()["setup"]["inputAudioTranscription"]
    assert "uz-UZ" in heard.get("languageCodes", [])
    words = " ".join(heard.get("customVocabulary") or []).casefold()
    assert "yordamchi" in words
    assert "qo'yib ber" in words or "qoyib ber" in words


def test_live_reply_is_spoken_with_uzbek_voice(monkeypatch):
    """Jonli javob Gemini chet el ovozi bilan emas, o'zbek neural ovoz bilan chiqadi."""
    gemini = b"\x11\x00" * 120
    uzbek = b"\x22\x00" * 80
    played, spoken = [], []
    engine = LiveEngine(_Session(), Settings().preset())
    engine.speaker.play = lambda pcm: played.append(pcm)
    monkeypatch.setattr("controlwin.engine_live.iter_uzbek_pcm",
                        lambda text: spoken.append(text) or iter([uzbek]))
    engine._content({"modelTurn": {"parts": [{"inlineData": {"data": base64.b64encode(gemini).decode()}}]}})
    engine._content({"outputTranscription": {"text": "YouTube ochildi"}, "turnComplete": True})
    _wait(lambda: spoken)
    assert spoken == ["YouTube ochildi"]
    assert gemini not in played
    assert uzbek in played


def test_prompt_asks_for_native_uzbek_pronunciation():
    """Model o'zbekcha javobni mahalliy talaffuz va so'zlar bilan yozadi."""
    text = system_prompt(Settings(), live=True, coords="norm")
    assert "Uzbek" in text
    assert "native Uzbek pronunciation" in text
    assert "screen" in text.casefold()
    assert "retry" in text.casefold() or "again" in text.casefold() or "not finished" in text.casefold()


def test_prompt_keeps_uzbek_when_the_transcript_looks_foreign():
    """Eshitilgan matn turkcha yoki portugalcha chiqsa ham javob o'zbekcha qoladi."""
    text = system_prompt(Settings(), live=True, coords="norm").casefold()
    assert "always answer in uzbek" in text or "always reply in uzbek" in text
    assert "turkish" in text or "portuguese" in text
    assert "do not switch to english" in text or "never switch to english" in text


def test_prompt_does_not_treat_a_blocked_action_as_done():
    """Sinov yoki ko'rsatish rejimida amal bajarilmaganini aytadi, qo'ydim demaydi."""
    text = system_prompt(Settings(), live=True, coords="norm").casefold()
    assert "dry_run" in text or "dry run" in text
    assert "guide" in text
    assert "not performed" in text or "was not performed" in text
    assert "do not say" in text or "never say" in text


def test_prompt_asks_to_read_marked_text_aloud():
    """Belgilangan joydagi matnni o'qish so'ralsa, yordamchi shu matnni ovoz chiqarib o'qiydi."""
    text = system_prompt(Settings(), live=True, coords="norm").casefold()
    assert "marked" in text or "close-up" in text
    assert "read" in text
    assert "aloud" in text or "speak the text" in text or "ovoz" in text
    assert "longer" in text


def test_live_marked_read_sends_a_closeup_of_the_region(monkeypatch):
    """Belgilab o'qib ber deyilganda modelga belgilangan joyning yaqin rasmi ham boradi."""
    import asyncio
    from controlwin.select import selection_task

    sent = []
    full = type("F", (), {"signature": b"full", "b64": lambda self: "FULL"})()
    close = type("F", (), {"signature": b"close", "b64": lambda self: "CLOSE"})()
    engine = LiveEngine(_Session(), Settings().preset())
    engine.executor.look = lambda: full
    engine.executor.look_marked = lambda request: close
    engine.executor.elements_text = lambda: ""
    engine._send = lambda payload: sent.append(
        payload["realtimeInput"]["video"]["data"] if "video" in payload.get("realtimeInput", {}) else payload
    ) or asyncio.sleep(0)
    engine._stop_speech = lambda: None
    task = selection_task("shu matnni o'qib ber", "box", 238, 393, 923, 450)
    asyncio.run(engine.send_text(task))
    assert "FULL" in sent
    assert "CLOSE" in sent
    assert sent.index("FULL") < sent.index("CLOSE")
    assert engine.last_signature == b"full"


def test_live_reply_starts_speaking_before_the_whole_sentence_is_ready(monkeypatch):
    """Uzun o'qib berish javobi butun gap tayyor bo'lishini kutmasdan ovoz chiqara boshlaydi."""
    played = []
    engine = LiveEngine(_Session(), Settings().preset())
    engine.speaker.play = lambda pcm: played.append(pcm)

    def chunks(text):
        yield b"\x01\x00" * 40
        yield b"\x02\x00" * 40

    monkeypatch.setattr("controlwin.engine_live.iter_uzbek_pcm", chunks, raising=False)
    monkeypatch.setattr("controlwin.engine_live.synthesize_uzbek",
                        lambda text: (_ for _ in ()).throw(AssertionError("butun gap kutilmasin")))
    engine._content({"outputTranscription": {"text": "Plan and Usage"}, "turnComplete": True})
    _wait(lambda: played)
    assert played[0] != b""
    _wait(lambda: len(played) >= 2)


def test_silent_pad_does_not_block_uzbek_voice_fallback(monkeypatch):
    """Faqat jimlik bo'lagi chiqsa, javob zaxira ovozga o'tadi."""
    fallback = b"\x33\x00" * 80
    played = []
    engine = LiveEngine(_Session(), Settings().preset())
    engine.speaker.play = lambda pcm: played.append(pcm)

    def chunks(text):
        yield b"\0\0" * 1920
        raise RuntimeError("mahalliy ovoz uzildi")

    monkeypatch.setattr("controlwin.engine_live.iter_uzbek_pcm", chunks, raising=False)
    monkeypatch.setattr("controlwin.engine_live.synthesize_uzbek", lambda text: fallback)
    engine._content({"outputTranscription": {"text": "Plan and Usage"}, "turnComplete": True})
    _wait(lambda: fallback in played)
    assert fallback in played


def test_long_text_is_spoken_in_full(monkeypatch):
    """Uzun matn 500 belgidan kesilmasdan o'qiladi."""
    asked = []
    long_text = ("Plan and Usage " * 40).strip()
    monkeypatch.setattr("controlwin.speech_local.synthesize_uzbek",
                        lambda text: asked.append(text) or b"\x10\x00" * 48)
    monkeypatch.setattr("controlwin.speech_local.play_pcm", lambda pcm: None)
    speak(long_text)
    _wait(lambda: asked)
    assert asked == [long_text]


def test_prompt_asks_for_everyday_spoken_uzbek():
    """Javob yozma e'lon emas, odam gapirgandek qisqa va to'liq gap bo'ladi."""
    text = system_prompt(Settings(), live=True, coords="norm").casefold()
    assert "everyday" in text or "spoken" in text
    assert "complete sentence" in text or "finish the sentence" in text
    assert "ushbu" in text or "written" in text or "notice" in text


def test_uzbek_voice_uses_natural_speaking_rate(monkeypatch):
    """Ovoz sekinlashtirilgan sun'iy ohangda emas, Madinaning tabiiy tezligida chiqadi."""
    seen = {}

    class FakeCommunicate:
        def __init__(self, text, voice, rate="+0%", pitch="+0Hz", volume="+0%"):
            seen["rate"] = rate
            seen["pitch"] = pitch
            seen["voice"] = voice

        async def stream(self):
            yield {"type": "audio", "data": b"ID3fake"}

    import sys
    import types
    fake = types.ModuleType("edge_tts")
    fake.Communicate = FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    import asyncio
    from controlwin.speech_local import _fetch_uzbek_mp3
    asyncio.run(_fetch_uzbek_mp3("Qo'shiq qo'yildi", "uz-UZ-MadinaNeural"))
    assert seen["voice"] == "uz-UZ-MadinaNeural"
    assert seen["rate"] == "+0%"
    assert seen["pitch"] == "+0Hz"


def test_live_falls_back_when_uzbek_voice_is_unavailable(monkeypatch):
    """O'zbek ovoz kelmasa, javob butunlay jim qolmaydi."""
    gemini = b"\x11\x00" * 120
    played = []
    engine = LiveEngine(_Session(), Settings().preset())
    engine.speaker.play = lambda pcm: played.append(pcm)

    def boom(text):
        raise RuntimeError("ovoz yo'q")

    monkeypatch.setattr("controlwin.engine_live.iter_uzbek_pcm", boom)
    monkeypatch.setattr("controlwin.engine_live.synthesize_uzbek", boom)
    engine._content({"modelTurn": {"parts": [{"inlineData": {"data": base64.b64encode(gemini).decode()}}]}})
    engine._content({"outputTranscription": {"text": "YouTube ochildi"}, "turnComplete": True})
    _wait(lambda: played)
    assert gemini in played
