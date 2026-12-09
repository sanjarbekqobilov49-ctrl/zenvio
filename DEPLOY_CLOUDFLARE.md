# Zenvio'ni Cloudflare orqali joylash

Bu qo'llanma Zenvio'ni VPS serverda ishga tushirib, internetga **Cloudflare Tunnel** orqali chiqarishni tushuntiradi. Serverda 80/443 portlarini ochish, SSL sertifikati olish yoki uni yangilab turish shart emas: buni Cloudflare bajaradi.

## Nega Cloudflare Pages/Workers emas?

Zenvio Django (Python) ilovasi va unga PostgreSQL, Redis hamda Celery (fon vazifalari) kerak. Cloudflare Pages faqat statik sayt uchun, Workers esa qisqa JavaScript/Python funksiyalar uchun mo'ljallangan. Ular doimiy ishlaydigan Django, Celery va PostgreSQL'ni ishga tushira olmaydi. Shuning uchun kod VPS'da ishlaydi, Cloudflare esa uning oldida turadi va quyidagilarni beradi:

- bepul HTTPS;
- DDoS himoyasi;
- statik fayllar keshi;
- server IP manzilini yashirish.

## Boshqa saytingiz (biotexeko) limitlariga ta'siri

- **Cloudflare Tunnel va DNS proksi Free tarifda bepul.** Ular Workers/Pages so'rov limitlarini ishlatmaydi. Zenvio trafigi Tunnel orqali o'tadi, Workers orqali emas. Shuning uchun biotexeko'ning Workers/Pages limitlari kamaymaydi.
- **Zenvio uchun alohida domen ishlating** (masalan, `zenvio.uz`). Cloudflare'da har bir domen alohida "zona" bo'ladi: kesh, WAF qoidalari va sozlamalar bir-biriga aralashmaydi.
- **Xohlasangiz, butunlay alohida Cloudflare akkaunti** oching. Bu ham bepul va ikki loyihani to'liq ajratadi. Majburiy emas.

## 1. Kerakli narsalar

| Nima | Tavsiya |
| --- | --- |
| VPS | Ubuntu 24.04, kamida 2 vCPU va 4 GB RAM (2 GB ham ishlaydi, lekin `server_setup.sh` qo'shadigan swap bilan). Narxlar tez o'zgaradi, buyurtma berishdan oldin provayder saytida tekshiring. |
| Domen | Zenvio uchun alohida domen (`.uz` mahalliy registratorlardan, `.com` va boshqalar Cloudflare Registrar'dan). |
| Cloudflare akkaunti | Free tarif yetarli. |

## 2. Domenni Cloudflare'ga qo'shish

1. Cloudflare dashboard'da **Add a domain** tugmasini bosib, domeningizni kiriting va **Free** tarifni tanlang.
2. Cloudflare bergan ikki NS (nameserver) manzilini domen registratori panelida o'rnating.
3. Domen holati **Active** bo'lguncha kuting (odatda bir necha daqiqadan bir necha soatgacha).

## 3. Tunnel yaratish

1. Cloudflare dashboard'da **Zero Trust → Networks → Tunnels** bo'limini oching va **Create a tunnel** tugmasini bosing.
2. Turi sifatida **Cloudflared**ni tanlang va nom bering (masalan, `zenvio`).
3. Ko'rsatilgan buyruq ichidagi **token**ni (`eyJ...` bilan boshlanadigan uzun qator) nusxalang. Uni hech kimga bermang.
4. **Public Hostname** qo'shing:
   - Subdomain: bo'sh qoldiring (yoki `app`), Domain: domeningiz;
   - Service: `HTTP`, URL: `nginx:80`.

## 4. Serverni tayyorlash

```bash
ssh root@SERVER_IP
apt-get update && apt-get install -y git
git clone https://github.com/sanjarbekqobilov49-ctrl/zenvio.git /opt/zenvio
cd /opt/zenvio
sudo bash scripts/server_setup.sh --cloudflare
```

`--cloudflare` rejimida firewall faqat SSH'ni ochiq qoldiradi.

## 5. `.env` faylini to'ldirish

```bash
cp .env.example .env
nano .env
```

Eng muhim qiymatlar (`zenvio.uz` o'rniga o'z domeningizni yozing):

```ini
DJANGO_SECRET_KEY=<python3 -c "import secrets; print(secrets.token_urlsafe(64))" natijasi>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=zenvio.uz
DJANGO_CSRF_TRUSTED_ORIGINS=https://zenvio.uz
APP_BASE_URL=https://zenvio.uz

POSTGRES_DB=zenvio
POSTGRES_PASSWORD=<kuchli tasodifiy parol>
CELERY_TASK_ALWAYS_EAGER=False

TOKEN_ENCRYPTION_KEY=<python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" natijasi>
PAYMENT_WEBHOOK_SECRET=<kuchli tasodifiy qiymat>

AI_PROVIDER=openai
AI_TEST_MODE=False
AI_MODEL=gpt-4o-mini
OPENAI_API_KEY=<OpenAI kaliti>

SMS_PROVIDER=eskiz   # yoki SMS ishlatilmasa: console

CLOUDFLARE_TUNNEL_TOKEN=<3-qadamdagi token>
```

Qolgan barcha qiymatlar `HANDOVER.md` jadvalida tushuntirilgan.

## 6. Ishga tushirish

```bash
docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --build
docker compose -f compose.yaml -f compose.cloudflare.yaml exec web python manage.py createsuperuser
```

Tekshirish:

- `https://zenvio.uz/health/` sahifasi `ok` qaytarishi kerak;
- Cloudflare'dagi Tunnels ro'yxatida tunnel holati **Healthy** bo'lishi kerak.

Yangilash:

```bash
cd /opt/zenvio && git pull
docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --build
```

## 7. Cloudflare sozlamalari (muhim)

- **Webhooklar bloklanmasin.** Telegram, Meta, Click va Payme serverlari saytga avtomatik so'rov yuboradi. **Security → Bots** bo'limidagi *Bot Fight Mode* ularni bloklab qo'yishi mumkin. Uni o'chiring yoki **Security → WAF → Custom rules** orqali `/webhooks/` va `/billing/webhooks/` yo'llari uchun *Skip* qoidasi qo'shing.
- **Kesh.** Cloudflare HTML sahifalarni sukut bo'yicha keshlamaydi, statik fayllarni (`/static/`) esa keshlaydi. Qo'shimcha sozlash kerak emas. "Cache Everything" qoidasini **yoqmang**: shaxsiy sahifalar boshqa foydalanuvchilarga ko'rinib qolishi mumkin.
- **SSL/TLS.** Tunnel rejimida server tomonida sertifikat kerak emas. Faqat **Always Use HTTPS** yoqilgan bo'lsin.

## Muammolar bo'lsa

| Belgi | Sabab va yechim |
| --- | --- |
| 502 / "Bad gateway" | `docker compose ... ps` buyrug'i bilan `nginx` va `web` holatini tekshiring. Public Hostname'dagi URL `nginx:80` ekanini tekshiring. |
| 400 Bad Request | Domen `DJANGO_ALLOWED_HOSTS` ro'yxatida yo'q. |
| Forma yuborganda 403 (CSRF) | `DJANGO_CSRF_TRUSTED_ORIGINS` qiymati `https://domen` bo'lishi kerak. |
| Telegram bot javob bermayapti | `APP_BASE_URL` `https://` bilan boshlanishi kerak; kanalni sozlamalarda qayta ulang; Bot Fight Mode'ni tekshiring. |
| Tunnel `Down` | `docker compose ... logs cloudflared` buyrug'i bilan loglarni ko'ring; token to'g'ri ekanini tekshiring. |
