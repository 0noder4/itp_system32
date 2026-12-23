import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0044_company_planned_days'),
    ]

    operations = [
        migrations.AddField(
            model_name='companynotification',
            name='auto_send_order',
            field=models.PositiveIntegerField(
                default=0,
                help_text='Kolejność przetwarzania powiadomień automatycznych dla nowo zarejestrowanych firm (mniejsza liczba = wcześniej).',
                verbose_name='kolejność automatycznego wysyłania',
            ),
        ),
        migrations.AddField(
            model_name='companynotification',
            name='include_future_companies',
            field=models.BooleanField(
                default=True,
                help_text='Gdy zaznaczone (dla trybów Wszystkie firmy lub Wybrane pakiety), nowo zarejestrowane firmy automatycznie otrzymają to powiadomienie.',
                verbose_name='uwzględnij nowe firmy',
            ),
        ),
        migrations.AddField(
            model_name='companynotification',
            name='lock_seconds',
            field=models.PositiveSmallIntegerField(
                blank=True,
                help_text='Indywidualny czas blokady pierwszego wyświetlenia (0-60 s). Puste oznacza wartość domyślną z Settings.',
                null=True,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(60),
                ],
                verbose_name='czas blokady (sekundy)',
            ),
        ),
        migrations.AddField(
            model_name='companynotification',
            name='send_email',
            field=models.BooleanField(
                default=False,
                help_text='Wysyła e-mail z treścią powiadomienia do odbiorców (oraz automatycznie po rejestracji nowych firm, jeśli włączono uwzględnianie nowych firm).',
                verbose_name='wyślij również e-mail',
            ),
        ),
        migrations.AddField(
            model_name='companynotificationstate',
            name='email_sent_at',
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name='wysłano e-mail',
            ),
        ),
        migrations.AlterField(
            model_name='settings',
            name='company_notification_lock_seconds',
            field=models.PositiveSmallIntegerField(
                default=10,
                help_text='Domyślny czas w sekundach (0-60 s), przez który firma nie może zamknąć powiadomienia przy pierwszym wyświetleniu (0 wyłącza blokadę).',
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(60),
                ],
                verbose_name='Czas blokady nowego powiadomienia (sekundy)',
            ),
        ),
    ]
