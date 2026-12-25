# Control Win: ochiq chiqarish uchun agent yaxshilashlari

## Intent

Control Win Windows 10/11 da boshqa odamlar ham o‘rnatib ishlata oladigan o‘zbekcha desktop agent bo‘lib qoladi. GitHub dagi localdive, openSkydive, Mikuda, UI-TARS va iCode Dive dagi foydali g‘oyalar Control Win ichiga qo‘shiladi. Boshqa dasturni yonma-yon o‘rnatish, Tauri/Rust ga ko‘chirish va og‘ir vizual model yuklash yo‘q.

## Goals

- Show me / Guide: bosmasdan ko‘rsatish.
- `run_plan`: bitta oynada bir necha qadam va har qadamdan keyin tekshiruv.
- MCP: Cursor va boshqa agentlar Control Win orqali ekranni ko‘radi va xavfsiz amal qiladi.
- Tasdiq kartasi nishon yaqinida chiqadi.
- Lokal nutq avval ishlaydi; Windows tili yo‘q bo‘lsa zaxira AI qoladi.
- UIA daraxti bo‘sh bo‘lsa skrinshot yuboriladi (mavjud qoida saqlanadi).
- O‘zbek orol, wake word, ovoz egasi, Madina TTS, musiqa, fayl, brauzer kengaytmasi, Gemini Live saqlanadi.

## Non-goals

- localdive, openSkydive, Mikuda, UI-TARS yoki iCode Dive ni o‘rnatish.
- Deixis / UI-TARS og‘irliklarini o‘rnatuvchiga qo‘shish.
- MiniMax yoki boshqa majburiy bulut ovoz.
- macOS / Linux birinchi chiqarish.

## Constraints

- Python / Qt. TDD.
- MCP xavfli amalni orol tasdig‘isiz bajarmaydi.
- Guide va dry run sichqoncha/klaviaturani ishlatmaydi.
- Kalitlar Credential Manager da qoladi.

## Approaches

1. Boshqa agentni asos qilish — o‘zbekcha ovoz va orol yo‘qoladi. Rad.
2. Hammasini yonma-yon o‘rnatish — ikkita sichqoncha boshqaruvi. Rad.
3. G‘oyalarni Control Win ichiga qo‘shish — tanlangan yo‘l. Foydalanuvchi `/implement` bilan barcha afzal tomonlarni qo‘shishni so‘radi.
