from django.core.management.base import BaseCommand

from apps.billing.models import Plan

PLANS = [
    {
        "slug": "free",
        "name": "Free",
        "description": "Mahsulotni sinash uchun boshlang'ich tarif.",
        "price_monthly": 0,
        "price_yearly": 0,
        "max_channels": 1,
        "max_staff": 1,
        "max_contacts": 100,
        "monthly_ai_replies": 100,
        "max_ai_cost": 5000,
        "max_knowledge_docs": 20,
        "trial_days": 14,
        "sort_order": 1,
        "features": [
            "1 kanal ulanishi",
            "Oyda 100 AI javobi",
            "100 kontakt",
            "Asosiy CRM va inbox",
        ],
    },
    {
        "slug": "start",
        "name": "Start",
        "description": "Yangi yoki kichik do'kon uchun.",
        "price_monthly": 99000,
        "price_yearly": 990000,
        "max_channels": 2,
        "max_staff": 2,
        "max_contacts": 1000,
        "monthly_ai_replies": 1000,
        "max_ai_cost": 50000,
        "max_knowledge_docs": 100,
        "trial_days": 14,
        "sort_order": 2,
        "features": [
            "2 kanal",
            "2 xodim",
            "Oyda 1000 AI javobi",
            "Buyurtmalar va avtomatlashtirish",
        ],
    },
    {
        "slug": "pro",
        "name": "Pro",
        "description": "Faol internet-do'kon va operatorlar uchun.",
        "price_monthly": 199000,
        "price_yearly": 1990000,
        "max_channels": 5,
        "max_staff": 5,
        "max_contacts": 10000,
        "monthly_ai_replies": 5000,
        "max_ai_cost": 250000,
        "max_knowledge_docs": 500,
        "trial_days": 14,
        "sort_order": 3,
        "features": [
            "5 kanal",
            "5 xodim",
            "Oyda 5000 AI javobi",
            "Kengaytirilgan hisobotlar",
            "Avtomatlashtirish qoidalari",
        ],
    },
    {
        "slug": "business",
        "name": "Business",
        "description": "Kengroq foydalanish va jamoa uchun.",
        "price_monthly": 499000,
        "price_yearly": 4990000,
        "max_channels": 15,
        "max_staff": 20,
        "max_contacts": 50000,
        "monthly_ai_replies": 20000,
        "max_ai_cost": 1000000,
        "max_knowledge_docs": 2000,
        "trial_days": 14,
        "sort_order": 4,
        "features": [
            "15 kanal",
            "20 xodim",
            "Oyda 20000 AI javobi",
            "Ustuvor qo'llab-quvvatlash",
            "Barcha CRM imkoniyatlari",
        ],
    },
]


class Command(BaseCommand):
    help = "Zenvio boshlang'ich tariflarini yaratadi yoki yangilaydi."

    def handle(self, *args, **options):
        for item in PLANS:
            data = dict(item)
            slug = data.pop("slug")
            plan, created = Plan.objects.update_or_create(slug=slug, defaults=data)
            state = "yaratildi" if created else "yangilandi"
            self.stdout.write(self.style.SUCCESS(f"{plan.name} {state}."))
