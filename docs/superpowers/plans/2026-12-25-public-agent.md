# Control Win public agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Control Win ga Guide, run_plan, MCP, nishon yonidagi tasdiq va lokal nutq tekshiruvini qo‘shish.

**Architecture:** Mavjud `Executor.run` barcha yangi rejimlarning yagona darvozasi. Guide va dry run shu yerda to‘xtaydi. MCP xuddi shu Executor ni chaqiradi. UI faqat sozlama va tasdiq joyini o‘zgartiradi.

**Tech Stack:** Python 3.12, pytest, PySide6, mavjud UIA.

**Spec:** `docs/superpowers/specs/2026-12-25-public-agent-design.md`

## Global Constraints

- Tauri/Rust yo‘q. Boshqa GitHub agent o‘rnatilmaydi.
- O‘zbek orol, wake, ovoz egasi, Madina, musiqa, fayl, brauzer kengaytmasi saqlanadi.
- TDD: avval qizil test.
- MCP xavfli amalni tasdiqsiz bajarmaydi.
- Guide va dry run ekran amalini bajarmaydi.

## Review Focus

- Guide yoqilganda click sichqonchani qimirlatmasin.
- `run_plan` dagi `check` topilmasa keyingi qadam o‘tmasin.
- MCP `click` xavfli oynada orol tasdig‘isiz o‘tmasin.
- Tasdiq nuqtasi berilsa orol shu nuqtaga yaqinlashsin.
- Lokal `transcribe_wav` matn qaytarsa tarmoq chaqirilmasin.

## File Structure

- Create: `controlwin/plan.py` — `run_plan` qadamlari va check.
- Create: `controlwin/mcp_server.py` — stdio MCP.
- Create: `tests/test_guide.py`, `tests/test_plan.py`, `tests/test_mcp.py`, `tests/test_confirm_point.py`
- Modify: `tools.py`, `config.py`, `settings_ui.py`, `i18n.py`, `prompt.py`, `app.py`, `island.py`, `providers.py` (faqat test), `__main__.py`, `OQI_MENI.md`, version files.

## Seams

- `Executor.run` — guide, dry run, confirm nuqtasi, run_plan.
- `plan.run_steps` — check muvaffaqiyati va to‘xtash.
- `mcp_server.handle` — initialize, tools/list, tools/call.
- `providers.transcribe` — lokal matn tarmoqsiz.
- `Island.ask` — ixtiyoriy nishon nuqtasi.

---

### Task 1: Guide mode

**Files:** `config.py`, `tools.py`, `tests/test_guide.py`

**Interfaces:**
- Produces: `Settings.guide_mode: bool = False`
- Produces: `Executor.run` guide da `{"status":"ok","guide":True}` va click yo‘q

- [ ] Test: guide_mode click qilmaydi, annotate chaqiriladi
- [ ] Implement
- [ ] pytest `tests/test_guide.py`

### Task 2: run_plan

**Files:** `plan.py`, `tools.py`, `tests/test_plan.py`

**Interfaces:**
- Produces: `run_steps(executor, steps) -> dict`
- Produces: tool `run_plan` with `steps` list, max 8
- Each step: `tool`, `args`, optional `check` string that must appear in `elements_text()` after the step

- [ ] Test: check yo‘qolsa keyingi click bo‘lmaydi
- [ ] Implement
- [ ] pytest `tests/test_plan.py`

### Task 3: Confirm near target

**Files:** `tools.py`, `app.py`, `island.py`, `tests/test_confirm_point.py`

**Interfaces:**
- `Hooks.confirm(reason, x=None, y=None)`
- `Island.ask(reason, answer, x=None, y=None)` — nuqta bo‘lsa orol yaqinlashadi

- [ ] Test: confirm click nuqtasini oladi
- [ ] Implement

### Task 4: MCP server

**Files:** `mcp_server.py`, `__main__.py`, `tests/test_mcp.py`

**Interfaces:**
- `handle(message: dict, executor: Executor) -> dict`
- CLI: `python -m controlwin mcp`

- [ ] Test: tools/list da observe va click bor; xavfli click bajarilmaydi
- [ ] Implement

### Task 5: Local STT, UI, docs, version

**Files:** `tests/test_speech.py`, `settings_ui.py`, `i18n.py`, `prompt.py`, `OQI_MENI.md`, version 2.3.0

- [ ] Test: lokal transcribe tarmoqsiz
- [ ] Guide checkbox uz/ru/en
- [ ] Full pytest

### Task 6: Audit and commit

- [ ] code-review
- [ ] Fix Critical/Important
- [ ] Commit
