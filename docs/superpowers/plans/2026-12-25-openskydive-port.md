# Control Win: openSkydive optimizatsiyalarini ko'chirish

> **For agentic workers:** TDD. Har bir vazifa: avval qizil test, keyin minimal kod.

**Goal:** openSkydive'dagi arzon va aniqroq boshqaruv usullarini Control Win'ga ko'chirish. Tauri/Rust qayta yozilmaydi.

**Keep:** o'zbek orol, wake word, ovoz egasi, Madina TTS, brauzer kengaytmasi, Gemini Live, musiqa/fayl.

**Skip:** butun openJiuwen driver, mahalliy GUI-Actor, MCP, Tauri.

## Ustuvorlik

1. Raqamlangan UIA daraxti
2. Element raqami bilan bosish va bosishdan oldin qayta o'qish
3. Daraxt yetarli bo'lsa skrinshot yubormaslik; `look` so'ralganda yuborish
4. Eski rasmlarni kesish (allaqachon `keep_images = 2`)
5. Kalitlarni Windows Credential Manager'da saqlash
6. Dry run

## Fayllar

- Create: `controlwin/tree.py` — raqamlash, format, qayta topish
- Create: `controlwin/vault.py` — kalit ombori
- Create: `tests/test_tree.py`, `tests/test_vault.py`, `tests/test_observe_policy.py`
- Modify: `tools.py`, `engine_step.py`, `prompt.py`, `config.py`, `settings_ui.py`, `i18n.py`, `OQI_MENI.md`

## Test choklari

- `Executor.elements_text` — modelga ketadigan raqamlangan ro'yxat
- `Executor.run("click", {element, intent})` — haqiqiy bosish nuqtasi va eskirgan element xatosi
- `observe.attach_screenshot` — qachon rasm yuboriladi
- `Settings.save` / `Settings.load` — kalit config.json da yo'q, load qaytaradi
- `Executor.run` dry_run — sichqoncha chaqirilmaydi

## Vazifalar

### 1. Raqamlangan daraxt
`elements_text` qatorlari `1 tugma "Saqlash" (x,y)` ko'rinishida.

### 2. Element bilan bosish
`click` `element` qabul qiladi. Bosishdan oldin daraxt qayta o'qiladi. Rol/nom o'zgargan yoki yo'qolgan bo'lsa, bosilmaydi.

### 3. Skrinshot siyosati
Birinchi kadr yuboriladi. Keyin daraxt bo'sh emas va `look`/`zoom` yo'q bo'lsa, rasm yuborilmaydi. Mapper yangilanishi uchun kadr mahalliy olinadi.

### 4. Kalit ombori
`save` kalitlarni omborga yozadi, `config.json` dan olib tashlaydi. Eski ochiq kalitlar birinchi `load` da ko'chiriladi. Testlarda `CONTROLWIN_HOME` fayl omborini ishlatadi.

### 5. Dry run
Sozlamada yoqilsa, ekran amallari bajarilmaydi, natija `dry_run: true`.

### 6. Prompt, UI, hujjat, to'liq pytest, review, commit
