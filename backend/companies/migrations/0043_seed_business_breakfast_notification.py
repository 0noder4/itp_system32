from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0042_company_notifications_and_settings"),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, migrations.RunPython.noop),
    ]
