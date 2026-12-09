# Changelog

## 2026-12-09 — Cloudflare'ga joylash va kodni tozalash
- Cloudflare Tunnel rejimi qo'shildi: `compose.cloudflare.yaml`, `deploy/nginx.cloudflare.conf`, `.env` da `CLOUDFLARE_TUNNEL_TOKEN`. Serverda 80/443 portlarini ochish va SSL sertifikati olish shart emas; mijozning haqiqiy IP manzili `CF-Connecting-IP` orqali olinadi (login/so'rov limitlari to'g'ri ishlaydi).
- `scripts/server_setup.sh --cloudflare`: firewall faqat SSH'ni ochiq qoldiradi.
- `DEPLOY_CLOUDFLARE.md`: VPS, domen, Tunnel va Cloudflare sozlamalari bo'yicha qo'llanma.
- GitHub Actions: har bir push va PR'da migratsiyalar va testlar avtomatik tekshiriladi.
- Ishlatilmagan importlar tozalandi, `automation/services.py` dagi BOM belgisi olib tashlandi.

## 2026-12-09 — Kod tekshiruvi va tuzatishlar
- Testlar `.env` faylisiz ham o'tadi (test paytida HTTPS yo'naltirish o'chiriladi).
- To'lovlar: Click orqali bekor qilingan to'lovni qayta tasdiqlab bo'lmaydi (-9); takroriy Payme `CancelTransaction` bir xil `cancel_time` qaytaradi; `GetStatement` Payme yaratilgan vaqti bo'yicha filtrlanadi; JSON obyekt bo'lmagan so'rovlar 500 bermaydi.
- AI: provayder/model endi ish maydoni yaratilgan paytda muzlatilmaydi — global `AI_PROVIDER`/`AI_MODEL` ishlatiladi (migratsiya `ai.0002`). Provayder sozlama xatosi operatorga topshirish bilan yakunlanadi.
- AI limiti: obuna muddatidan oldin uzaytirilganda limit davri kelajakdan boshlanib qolmaydi.
- Xavfsizlik: Meta xatolarida `client_secret`/`code` yashiriladi; mijoz yuborgan HTML/SVG fayllar operator brauzerida ochilmaydi, yuklab olinadi (XSS himoyasi).
- SMS: productionda `SMS_PROVIDER` bo'sh bo'lsa kod logga yozilmaydi, xato qaytariladi.
- Hisob: pochta katta-kichik harfidan qat'i nazar kirish ishlaydi; telefon o'zgarsa tasdiq bekor qilinadi.
- Noto'g'ri ID parametrlari (inbox filtrlari, buyurtma, studio) 500 o'rniga to'g'ri ishlanadi; buyurtma summasi chegarasi tekshiriladi.
- Boshqa: dashboard "bugun" mahalliy vaqt bo'yicha; o'chirilgan a'zo taklif bilan qayta faollashadi; operator javobi yuborilmasa xato ko'rsatiladi.

## 2026-11-02 — Topshirishga tayyorlash
Kompaniya/aloqa ma'lumotlari `.env` orqali sozlanadigan qilindi, `.env.example` to'ldirildi, HTTPS Nginx namunasi va deploy/backup hujjatlari qo'shildi, `HANDOVER.md` yaratildi.

## Task 1 — Remove unused translations
Removed `locale/` (ru/en) and `{% translate %}`/`{% load i18n %}` usage; kept Uzbek only.

## Task 2 — Payme GetStatement
GetStatement transactions now include id, time, amount (tiyin), account, create_time, perform_time, cancel_time, transaction, state, reason. Payme transaction time and amount stored in Payment payload at CreateTransaction.

## Task 3 — Telegram edited_message
Edited messages update the stored message text; no new message and no AI reply triggered.

## Task 4 — AI quota period
AI usage counted from subscription billing period start; otherwise Asia/Tashkent calendar month.

## Task 5 — Admin role protection
Admins cannot change role of or remove other admins/owner; only owner can.

## Task 6 — Outbound usage
Record `OUTBOUND_MESSAGE` UsageRecord for each successfully delivered message (idempotent). Shown on reports page.