# Control Win

Kompyuterni siz uchun boshqaradigan shaxsiy yordamchi: ekranni ko'radi, yozma yoki ovozli buyruqni bajaradi, sichqoncha va klaviaturani o'zi ishlatadi. Kichik avatar orolda turadi; orolni istalgan joyga surish mumkin. Bir nechta monitor bo'lsa, faol oyna qaysi ekranda bo'lsa, orol ham, surat ham o'sha ekranga o'tadi.

## O'rnatish (Windows 10/11, 64-bit)

1. `ControlWin-Setup.exe` faylini oching. Administrator huquqi va Python kerak emas.
2. Dastur raqamli imzolanmagan, shuning uchun Windows ogohlantirishi mumkin: **Batafsil (More info)**, so'ng **Baribir ishga tushirish (Run anyway)**.
3. Birinchi ochilganda sozlamalar oynasi chiqadi. **Kalit olish** tugmasini bosing, Google hisobingiz bilan kirib bepul API kalit yarating, uni maydonga qo'ying, **Tekshirish**, so'ng **Saqlash**.

O'chirish: Windows sozlamalari, "Ilovalar" ro'yxatida **Control Win**.

## Orol

| Ko'rinish | Ma'nosi |
|---|---|
| Kichik qora orol, avatar kursoringizga qaraydi | Bo'sh, buyruq kutmoqda |
| To'lqinlar qimirlaydi | Tinglayapti yoki gapiryapti |
| Yozuv va chetida yugurayotgan nur | Ishlayapti, yozuvda aynan nima qilayotgani turadi |
| "Boshqaruv sizda" | Siz sichqoncha yoki klaviaturaga tegdingiz, u to'xtab turibdi |
| Sariq karta | Ruxsatingiz kerak |
| Qizil karta | Xato, sababi yozilgan |

| Amal | Qanday |
|---|---|
| Orolni ochish yoki yig'ish | Ustiga bosing yoki `Ctrl+Shift+Space` (sozlamada o'zgaradi) |
| Buyruq berish | Yozib `Enter`, gapirish, yoki ism (standart: Yordamchi). Mikrofon tugmasi shart emas. Uxlaganda faqat ism ochadi |
| Fayl o'qish | Kartadagi fayl tugmasi, soat yonidagi belgidan «Fayl yuborish», yoki faylni orol ustiga tashlang |
| Belgilash | Kartadagi belgilash tugmasi. Sudrab to'rtburchak, o'ng tugma doira. Keyin shu joy bo'yicha buyruq bering |
| Qo'shiq | «Hamdam Sobirov qo'y» deng. Musiqa papkasidagi fayl o'zi ijro etiladi |
| Pauza / uxlash | Pauza tugmasi yoki «uxla», «pauza». Ikonka uxlaydi. Keyin faqat chaqirish ismi ishni ochadi |
| **Darhol to'xtatish** | `Esc` ikki marta yoki qizil tugma |
| Boshqaruvni olish | Sichqonchani qimirlating yoki yozishni boshlang; davom ettirish uchun ▶ |
| Joyini o'zgartirish | Orolni istalgan joyga suring; ish paytida o'zi chetga chiqadi |
| Yashirish, chiqish | Soat yonidagi belgini o'ng tugma bilan bosing |

Birinchi sinov uchun: *"Bloknotni och va salom deb yoz"*, *"Bu sahifada qidiruv qayerda, ko'rsat"*, *"Yozuving rangini sariq qil"*.

## Modellar

| Tanlov | Narx | Rejim | Limit (2026-yil dekabr) |
|---|---|---|---|
| Gemini Live | bepul | jonli video va ovoz | daqiqasiga 65 000 token |
| Gemini Flash-Lite | bepul | skrinshot | kuniga taxminan 500 so'rov |
| Gemini 4 Hydrogen | bepul | skrinshot | kuniga taxminan 20 so'rov |
| OpenRouter | bepul | skrinshot | kuniga 50 so'rov |
| OpenAI GPT-6.1 Terra | pullik | skrinshot | 1M token: $1 kirish, $5 chiqish |
| Boshqa | - | skrinshot | OpenAI formatidagi istalgan API yoki Ollama |

Kuchliroq kalitga o'tish uchun sozlamalarda modelni tanlab, yangi kalitni qo'yasiz. Limitlar o'zgarishi mumkin, aniq qiymat AI Studio'da ko'rinadi.

## Himoya

- Xabar yuborish, o'chirish, to'lash va terminal buyruqlaridan oldin sizdan so'raydi. Diskni formatlash kabi buyruqlar doim bloklanadi. Bu tekshiruv kodda, AI'ga bog'liq emas.
- Tekshiruv so'z va oyna nomlariga qaraydi, shuning uchun 100% kafolat emas. Bank, parol va muhim hujjatlar ochiq turganda ishlatmang.
- Ish paytida ekraningiz tasviri (mikrofon yoqilsa ovozingiz ham) siz tanlagan AI xizmatiga ketadi. **Gemini'ning bepul tarifida Google bu ma'lumotdan foydalanishi va uni odamlar ko'rib chiqishi mumkin** (Yevropa Ittifoqi, Britaniya va Shveytsariyada qoidalar boshqacha).
- Kalit, sozlama va amallar jurnali faqat kompyuteringizda. API kalit Windows kalit omborida (Credential Manager) saqlanadi, `config.json` ichida ochiq turmaydi. Eski ochiq kalit birinchi ochilishda omborga ko'chiriladi.
- Faol oynadagi tugmalar raqamlanadi. Yordamchi imkon qadar shu raqam bilan bosadi va bosishdan oldin tugmani qayta o'qiydi. Daraxt yetarli bo'lsa, har qadamda skrinshot yuborilmaydi. Rasm kerak bo'lsa `look` chaqiriladi.
- Sozlamalar, Boshqaruv: **Sinov rejimi** yoqilsa, sichqoncha va klaviatura ishlatilmaydi, faqat reja qaytadi.
- Sozlamalar, Boshqaruv: **Ko'rsatish rejimi** yoqilsa, yordamchi bosmaydi, faqat joyni belgilab ko'rsatadi.
- Bir oynadagi bir necha qadam `run_plan` bilan bajariladi. Qadamdan keyin `check` so'zi ro'yxatda bo'lmasa, keyingi qadam o'tmaydi.
- Cursor yoki boshqa MCP mijoz: `python -m controlwin mcp`. Xavfli amal orol tasdig'isiz bajarilmaydi.

## Muammo bo'lsa

- Sozlamalar, **Shaxsiy** bo'limi, **Tizimni tekshirish**: ekran, mikrofon va internetni sinab, natijani matn faylida ko'rsatadi. Unda kalitingiz yo'q.
- **"Bepul limit tugadi"**: bir daqiqa kuting yoki boshqa modelni tanlang.
- **Noto'g'ri joyni bosyapti**: ilova oynasini kattalashtiring yoki kuchliroq model tanlang.
- **Administrator huquqi bilan ochilgan oynani boshqara olmaydi**: Windows bunga ruxsat bermaydi.
- **Dastur yopilib qoldi**: `.control-win/xato.log` faylini oching.
- **Ikkinchi monitordagi oyna**: yordamchi faol oyna turgan monitorni oladi va ochiq oynalar ro'yxatini matn qilib yuboradi. Ilova boshqa ekranda ochilsa, qayta ochmaydi.
- **Ism bilan chaqirish**: sozlamalar, Ovoz. Ism va nutqni matnga o'girish avval kompyuterda. Windows'da nutq tili yo'q bo'lsa, zaxira AI ishlatiladi.
- **Mikrofon**: o'rnatishda Windows mikrofon ruxsati so'raladi. Sozlamalar, Ovoz. Yo'riqnoma Windows tilida.
- **Sozlamalar tili**: sozlamalar, Ko'rinish. Windows tili, o'zbek, rus yoki ingliz. Suhbat tili avtomatik qoladi.
- **Sozlamalar oynasi**: kichraytirish tugmasi bor.
- **Ovoz egasi**: sozlamalar, Ovoz, «Ovozimni yozib olish». Ilova uchta gap chiqaradi. Har birini ovoz chiqarib o'qing. Gap tugaguncha kutadi, progress ko'rinadi. Keyin faqat shu ovoz buyruq beradi. Bu kompyuterda, AI tokensiz.
- **Kamera**: avatar kameradagi yuzga qaraydi. Bu ham mahalliy, AI ga ketmaydi.
- **Suhbat xotirasi**: oxirgi gaplar `.control-win/suhbat.jsonl` da saqlanadi va keyingi buyruqqa qo'shiladi. YouTube yoki brauzer ovozi brauzerning o'zidan sozlanadi; Windows karnayi faqat Windows ovozi so'ralganda o'zgaradi.
- **Belgilab o'qish**: ekranda joyni belgilab «o'qib ber» deng. Yordamchi shu joyning yaqin rasmini oladi va matnni ovoz chiqarib o'qiydi.
- **Ovoz**: javoblar kompyuterdagi Gapiring o'zbek ovozi bilan aytiladi. Birinchi marta model (~346 MB) yuklanadi, keyin internetsiz ishlaydi. Gapiring ishlamasa Microsoft Madina ishlatiladi; u uchun internet kerak. Ikkalasi ham bo'lmasa Windows o'zidagi ovoz chiqadi. Gapiring by Gapi (https://gapi.uz), Kyutai Pocket TTS asosida, CC BY 4.0.
- **Brauzer kengaytmasi**: soat yonidagi belgi, «Brauzer kengaytmasi». Chrome yoki Yandex kengaytmalar sahifasida dasturchi rejimini yoqing, «Yuklanmagan» ni bosing va ochilgan papkani tanlang. Shundan keyin sahifa tugmalari aniqroq bosiladi.

## Manba kodi

- Koddan ishga tushirish: Windows'da `ISHGA_TUSHIRISH.bat`, macOS va Linux (X11) da `./ishga_tushirish.sh`.
- `.exe` yig'ish (Windows'da): `pip install -r requirements.txt pyinstaller`, so'ng `python -m PyInstaller --noconfirm exe/control_win.spec`. O'rnatuvchi `exe/ornatuvchi.nsi` faylidan NSIS bilan yig'iladi.
- Sinovlar: `pip install pytest`, so'ng `python -m pytest tests`. Haqiqiy ekrandagi sinovlar sichqonchani o'zi boshqaradi va faqat Linux/X11 uchun: `CONTROLWIN_DESKTOP_TEST=1 python -m pytest tests`.
