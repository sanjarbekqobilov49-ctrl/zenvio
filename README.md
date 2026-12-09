# Zenvio

Multi-tenant SaaS for AI replies on Telegram/Instagram, CRM, and billing (Click/Payme).

## Environment

Copy `.env.example` to `.env` and fill in real values. **Never share `.env`.**

### Generating secrets

- `DJANGO_SECRET_KEY`: a long random string. Generate one with:

  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(64))"
  ```

- `TOKEN_ENCRYPTION_KEY`: a Fernet key for encrypting channel tokens:

  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```

Set `DJANGO_DEBUG=False` in any non-development environment.
## Deploy (Docker)

1. `.env.example` faylidan `.env` yarating va production qiymatlarini kiriting. `POSTGRES_PASSWORD` uchun kuchli parol belgilang; qiymat bo'sh bo'lsa Docker Compose ishga tushmaydi.
2. `docker compose up -d --build` buyrug'i bilan servislarni ishga tushiring.
3. Web konteyneri ishga tushganda `migrate`, `seed_plans` va `collectstatic` avtomatik bajariladi.
4. Birinchi administratorni yarating:

   ```bash
   docker compose exec web python manage.py createsuperuser
   ```

5. Nginx `80` portda ishlaydi va `/static/` hamda `/media/` fayllarini beradi. Domenni `APP_BASE_URL`, `DJANGO_ALLOWED_HOSTS` va `DJANGO_CSRF_TRUSTED_ORIGINS` ga qo'shing.

### Webhook manzillari

`<domen>` o'rniga production domenini yozing:

- Telegram: `https://<domen>/webhooks/telegram/<channel_id>/` (kanal ulanganda `APP_BASE_URL` asosida avtomatik yuboriladi)
- Instagram: `https://<domen>/webhooks/instagram/`
- Meta deauthorize: `https://<domen>/webhooks/meta/deauthorize/`
- Meta data deletion: `https://<domen>/webhooks/meta/data-deletion/`
- Click: `https://<domen>/billing/webhooks/click/`
- Payme: `https://<domen>/billing/webhooks/payme/`

## Cloudflare orqali joylash (tavsiya etiladi)

Serverda port ochmasdan va sertifikatsiz HTTPS uchun Cloudflare Tunnel ishlating: `docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --build`. To'liq qadamlar [DEPLOY_CLOUDFLARE.md](DEPLOY_CLOUDFLARE.md) faylida.

## HTTPS yoqish (Cloudflare'siz, nginx + certbot)

1. Domenni serverga yo'naltiring va sertifikat oling:

   ```bash
   sudo apt install certbot
   docker compose stop nginx
   sudo certbot certonly --standalone -d <domen>
   ```

2. `deploy/nginx.https.conf.example` faylidagi `example.com` qiymatlarini domeningizga almashtiring.
3. `compose.yaml` dagi nginx servisida `443:443` portini oching, `/etc/letsencrypt` va `/var/www/certbot` kataloglarini read-only ulang hamda config sifatida `deploy/nginx.https.conf.example` faylini ko'rsating.
4. `.env` faylida quyidagilarni o'rnating:

   ```bash
   DJANGO_SECURE_SSL_REDIRECT=True
   APP_BASE_URL=https://<domen>
   DJANGO_ALLOWED_HOSTS=<domen>
   DJANGO_CSRF_TRUSTED_ORIGINS=https://<domen>
   ```

   `compose.yaml` web servisida `DJANGO_SECURE_SSL_REDIRECT` alohida berilgan bo'lsa, uni ham `True` qiling yoki qatorni olib tashlang.

5. Servislarni qayta ishga tushiring:

   ```bash
   docker compose up -d
   ```

6. Sertifikatni avtomatik yangilash uchun cron yoki systemd timer orqali quyidagi buyruqni ishga tushiring:

   ```bash
   sudo certbot renew --pre-hook "docker compose stop nginx" --post-hook "docker compose start nginx"
   ```

`web` servisi faqat `127.0.0.1:8000` manzilida tinglaydi, shuning uchun tashqi trafik nginx va HTTPS orqali o'tadi.

Telegram va Instagram webhooklari HTTPS talab qiladi. `APP_BASE_URL` ham albatta `https://` bilan boshlanadigan domen bo'lishi kerak.

## Zaxira nusxa va tiklash

`compose.yaml` dagi `backup` servisi har 24 soatda ma'lumotlar bazasidan `pg_dump` oladi va uni gzip qilib `/backups/zenvio-YYYYmmdd-HHMMSS.sql.gz` nomi bilan `backup_data` volume ichiga saqlaydi. 7 kundan eski `.sql.gz` fayllar avtomatik o'chiriladi. Bu servis faqat ma'lumotlar bazasini zaxiralaydi; `media_data` volume alohida zaxiralanmaydi.

Mavjud zaxiralarni ko'rish:

```bash
docker compose exec backup ls -lh /backups
```

Zaxira faylini serverga ko'chirib olish:

```bash
docker compose cp backup:/backups/<fayl>.sql.gz ./zenvio-backup.sql.gz
```

Tiklashdan oldin yozishni to'xtating va zaxirani `db` konteyneriga ko'chiring:

```bash
docker compose stop web worker beat
docker compose cp ./zenvio-backup.sql.gz db:/tmp/zenvio-backup.sql.gz
docker compose exec db sh -c 'gunzip -c /tmp/zenvio-backup.sql.gz | psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose start web worker beat
```

Tiklashdan keyin ilovani tekshiring va vaqtinchalik faylni o'chiring.
