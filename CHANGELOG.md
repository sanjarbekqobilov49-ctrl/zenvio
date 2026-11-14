# Changelog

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