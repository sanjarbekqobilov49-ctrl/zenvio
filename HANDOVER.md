# Zenvio — platforma egasiga topshirish hujjati

Ushbu hujjat Zenvio platformasini production serverda ishga tushirish, tekshirish va keyingi xizmat ko'rsatish uchun tayyorlangan.

## 1. Loyiha qisqacha tavsifi va texnologiyalar

Zenvio — Telegram va Instagram orqali kelgan xabarlarga AI yordamida javob berish, mijozlar (CRM), buyurtmalar va Click/Payme to'lovlarini boshqarish uchun ko'p ijarali (multi-tenant) SaaS platforma. Har bir biznes alohida ish maydonida (workspace) ishlaydi. Superadminlar uchun alohida `/studio/` paneli mavjud.

Asosiy texnologiyalar:

- Python 3.11, Django 5.2
- Django REST Framework (API)
- Celery, Redis (fon vazifalari va rejalashtirilgan ishlar)
- PostgreSQL 16 (asosiy ma'lumotlar bazasi), SQLite (lokal sinov uchun zaxira variant)
- Gunicorn, Nginx, WhiteNoise (statik fayllar)
- Docker va Docker Compose
- OpenAI API (AI javoblar), Telegram Bot API, Meta Graph API (Instagram)
- Click va Payme to'lov provayderlari
- Sentry (xatoliklarni kuzatish, ixtiyoriy)
- Eskiz.uz SMS provayderi (telefon tasdiqlash uchun)

## 2. Production uchun majburiy sozlamalar jadvali

Barcha qiymatlar `.env` faylida beriladi. `.env` faylini hech qachon gitga yoki uchinchi shaxslarga bermang. `POSTGRES_PASSWORD` uchun kuchli parol belgilang; qiymat bo'sh bo'lsa Docker Compose ishga tushmaydi.

| Variable | Nima uchun | Qayerdan olinadi |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django sessiyasi, CSRF va imzolangan tokenlar xavfsizligi | README'dagi `secrets.token_urlsafe(64)` buyrug'i bilan generatsiya qilinadi |
| `DJANGO_DEBUG` | Productionda albatta `False` bo'lishi kerak | Qo'lda o'rnatiladi |
| `DJANGO_ALLOWED_HOSTS` | Faqat ruxsat etilgan domenlarga xizmat ko'rsatish | Domen nomi (vergul bilan bir nechta) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | HTTPS domen uchun CSRF himoyasi | `https://<domen>` ko'rinishida |
| `DJANGO_SECURE_SSL_REDIRECT` | HTTP so'rovlarni HTTPS ga yo'naltirish | HTTPS yoqilgandan keyin `True` |
| `POSTGRES_DB` | PostgreSQL ma'lumotlar bazasi nomi | Server administratori belgilaydi |
| `POSTGRES_USER` | PostgreSQL foydalanuvchisi | Server administratori belgilaydi |
| `POSTGRES_PASSWORD` | PostgreSQL paroli | Kuchli tasodifiy qiymat |
| `POSTGRES_HOST` | Ma'lumotlar bazasi manzili | Docker Compose ichida `db` |
| `POSTGRES_PORT` | Ma'lumotlar bazasi porti | Odatda `5432` |
| `REDIS_URL` | Redis kesh va Celery brokeri | Docker Compose ichida `redis://redis:6379/0` |
| `CELERY_TASK_ALWAYS_EAGER` | Productionda `False` bo'lishi kerak | Qo'lda o'rnatiladi |
| `TOKEN_ENCRYPTION_KEY` | Telegram/Instagram tokenlarini shifrlash | README'dagi Fernet generatsiya buyrug'i |
| `PAYMENT_WEBHOOK_SECRET` | Qo'lda to'lov webhook imzosini tekshirish | Kuchli tasodifiy qiymat |
| `APP_BASE_URL` | Absolute havolalar, webhook va qaytish manzillari | `https://<domen>` |
| `AI_PROVIDER` | AI provayderi tanlovi | Production uchun `openai` |
| `AI_TEST_MODE` | Mock AI rejimini boshqarish | Productionda `False` |
| `AI_MODEL` | Ishlatiladigan AI model nomi | OpenAI hisobidagi mavjud model |
| `OPENAI_API_KEY` | OpenAI API ga kirish | OpenAI platformasi |
| `AI_MODEL_PRICING` | Token narxlarini hisoblash | OpenAI narxlari asosida |
| `USD_TO_UZS` | AI xarajatini so'mda ko'rsatish | Joriy kursga yangilanadi |
| `EMAIL_BACKEND` | Email yuborish usuli | SMTP uchun `django.core.mail.backends.smtp.EmailBackend` |
| `DEFAULT_FROM_EMAIL` | Yuboruvchi manzil | Platforma egasining pochta domeni |
| `EMAIL_HOST`, `EMAIL_PORT` | SMTP server manzili va porti | Platforma egasining SMTP xizmati |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | SMTP autentifikatsiyasi | Platforma egasining SMTP xizmati |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | SMTP xavfsiz ulanishi | SMTP xizmati talabiga mos |
| `META_APP_ID`, `META_APP_SECRET` | Instagram OAuth va webhook tekshiruvi | Meta for Developers paneli |
| `META_WEBHOOK_VERIFY_TOKEN` | Instagram webhook tasdiqlash tokeni | O'zingiz yaratgan tasodifiy qiymat |
| `META_REDIRECT_URI` | Instagram OAuth qaytish manzili | Meta App sozlamalari |
| `CLICK_SECRET_KEY`, `CLICK_SERVICE_ID`, `CLICK_MERCHANT_ID` | Click to'lovlarini qabul qilish | Click merchant paneli |
| `PAYME_MERCHANT_KEY`, `PAYME_MERCHANT_ID` | Payme to'lovlarini qabul qilish | Payme merchant paneli |
| `SENTRY_DSN` | Xatoliklarni kuzatish (ixtiyoriy) | Sentry loyihasi |

Qo'shimcha ravishda saytda kompaniya va aloqa ma'lumotlari ko'rinishi uchun `COMPANY_NAME`, `COMPANY_ADDRESS`, `SUPPORT_EMAIL`, `SUPPORT_PHONE`, `SUPPORT_TELEGRAM` qiymatlarini platforma egasi bergan ma'lumotlar bilan to'ldiring. Bo'sh qiymatlar saytda ko'rsatilmaydi.

## 3. Birinchi ishga tushirish qadamlari

1. Serverda Docker va Docker Compose o'rnatilgan bo'lishi kerak. Domenni server IP manziliga yo'naltiring.
2. `.env.example` faylidan `.env` yarating va yuqoridagi jadvaldagi qiymatlarni kiriting.
3. Loyihani serverga joylashtirib, konteynerlarni ishga tushiring:

   ```bash
   docker compose up -d --build
   ```

   `web` konteyneri ishga tushganda migratsiyalar, standart tariflar (`seed_plans`) va statik fayllar (`collectstatic`) avtomatik bajariladi.

4. Birinchi superadmin foydalanuvchisini yarating:

   ```bash
   docker compose exec web python manage.py createsuperuser
   ```

5. HTTPS ni yoqing. Sertifikat olish, Nginx configini almashtirish va `DJANGO_SECURE_SSL_REDIRECT=True` qilish bo'yicha batafsil qadamlar `README.md` faylidagi "HTTPS yoqish" bo'limida keltirilgan.
6. Superadmin bilan `/studio/` paneliga kirib, tariflar, foydalanuvchilar va ish maydonlarini tekshiring.

## 4. Birinchi ishga tushgandan keyingi tekshiruv ro'yxati

Quyidagi smoke-testlarni production muhitida bajarish tavsiya etiladi:

- [ ] Ro'yxatdan o'tish va email tasdiqlash: yangi hisob yaratib, tasdiqlash havolasi kelishini va havola ishlashini tekshiring.
- [ ] Workspace yaratish: ro'yxatdan o'tgandan keyin ish maydoni yaratilishini va unga kirishni tekshiring.
- [ ] Tarif tanlash: tariflar sahifasidan tarif tanlash va obuna boshlash oqimini tekshiring.
- [ ] Telegram bot ulash va AI javobni ko'rish: bot tokenini kiritib ulang, webhook o'rnatilishini va kelgan xabarga AI javob berishini tekshiring.
- [ ] Xabarni tahrirlash: Telegramda yuborilgan xabarni tahrirlanganda tizimdagi matn yangilanishini tekshiring.
- [ ] Buyurtma yaratish: mahsulot tanlab, buyurtma yaratish va uning holatini o'zgartirishni tekshiring.
- [ ] Click/Payme sandbox to'lov: sandbox muhitida to'lov yaratib, webhook orqali obuna faollashishini tekshiring.
- [ ] Jamoa rollari: owner/admin/manager/operator/viewer rollari va ularning ruxsatlarini tekshiring.
- [ ] `/studio` paneli: superadmin panelida foydalanuvchilar, ish maydonlari, tariflar, to'lovlar va audit bo'limlarini tekshiring.
- [ ] Zaxira nusxa: `backup` servisi ishlab, `/backups/` ichida `.sql.gz` fayl paydo bo'lishini tekshiring.

## 5. Ma'lum cheklovlar

- Instagram integratsiyasi uchun Meta App Review jarayoni kerak; bu bir necha kun davom etishi mumkin.
- Telegram, Click/Payme, OpenAI va SMTP kabi tashqi xizmatlar bilan jonli (real) sinov hali o'tkazilmagan.
- Gmail SMTP faqat sinov uchun ishlatilgan; platforma egasi o'z SMTP xizmatini ulashi kerak.
- `backup` servisi faqat ma'lumotlar bazasini zaxiralaydi; `media_data` volume alohida zaxiralanishi kerak.

## 6. Webhook manzillari

`<domen>` o'rniga production domenini yozing:

- Telegram: `https://<domen>/webhooks/telegram/<channel_id>/` (kanal ulanganda `APP_BASE_URL` asosida avtomatik yuboriladi)
- Instagram: `https://<domen>/webhooks/instagram/`
- Meta deauthorize: `https://<domen>/webhooks/meta/deauthorize/`
- Meta data deletion: `https://<domen>/webhooks/meta/data-deletion/`
- Click: `https://<domen>/billing/webhooks/click/`
- Payme: `https://<domen>/billing/webhooks/payme/`
