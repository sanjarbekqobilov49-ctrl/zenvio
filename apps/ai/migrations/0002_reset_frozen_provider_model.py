from django.db import migrations


def reset_frozen_values(apps, schema_editor):
    """Avval avtomatik yozilgan provider/model qiymatlarini tozalaydi.

    Bu maydonlar foydalanuvchi formasida yo'q edi va faqat yaratilish paytidagi
    global sozlamadan nusxa olinardi. Bo'sh qiymat endi global AI_PROVIDER va
    AI_MODEL ni bildiradi.
    """
    AISettings = apps.get_model("ai", "AISettings")
    AISettings.objects.update(provider="", model="")


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(reset_frozen_values, migrations.RunPython.noop),
    ]
