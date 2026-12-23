from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0043_seed_business_breakfast_notification'),
    ]

    operations = [
        migrations.AddField(
            model_name='company',
            name='planned_days',
            field=models.CharField(
                blank=True,
                choices=[('day1', 'Pierwszy dzień'), ('day2', 'Drugi dzień'), ('both', 'Oba dni')],
                default='',
                max_length=10,
                verbose_name='planowane dni',
            ),
        ),
        migrations.AddField(
            model_name='companyinvitation',
            name='planned_days',
            field=models.CharField(
                blank=True,
                choices=[('day1', 'Pierwszy dzień'), ('day2', 'Drugi dzień'), ('both', 'Oba dni')],
                default='',
                max_length=10,
                verbose_name='planowane dni',
            ),
        ),
    ]
