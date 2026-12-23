import companies.models
from django.conf import settings
import django.core.validators
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0045_company_notification_enhancements'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='company',
            name='early_bird_discount',
            field=models.BooleanField(default=False, verbose_name='rabat za wczesne zgłoszenie'),
        ),
        migrations.AddField(
            model_name='companyinvitation',
            name='early_bird_discount',
            field=models.BooleanField(default=False, verbose_name='rabat za wczesne zgłoszenie'),
        ),
        migrations.AddField(
            model_name='companynotificationstate',
            name='clicked_actions',
            field=models.JSONField(blank=True, default=list, verbose_name='kliknięte przyciski z linkami'),
        ),
        migrations.AddField(
            model_name='companynotificationstate',
            name='remind_later_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='kliknięto Przypomnij później'),
        ),
        migrations.AddField(
            model_name='settings',
            name='early_bird_discount_deadline',
            field=models.DateField(
                default=companies.models._default_jobwall_early_deadline,
                help_text='Włącznie z tym dniem rabat przy tworzeniu zaproszenia jest domyślnie zaznaczony (FR może go zawsze zmienić ręcznie).',
                verbose_name='Termin rabatu za wczesne zgłoszenie',
            ),
        ),
        migrations.AddField(
            model_name='settings',
            name='early_bird_discount_percent',
            field=models.PositiveSmallIntegerField(
                default=10,
                help_text='Procent rabatu na pakiet podstawowy (stoisko lub pakiet partnerski, bez dodatkowego wyposażenia i opcji).',
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(100),
                ],
                verbose_name='Rabat za wczesne zgłoszenie (%)',
            ),
        ),
        migrations.CreateModel(
            name='CompanyNotificationStaffRead',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('read_at', models.DateTimeField(auto_now_add=True, verbose_name='przeczytano')),
                ('notification', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='staff_reads', to='companies.companynotification', verbose_name='powiadomienie')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='company_notification_reads', to=settings.AUTH_USER_MODEL, verbose_name='pracownik')),
            ],
            options={
                'verbose_name': 'odczyt powiadomienia firmy przez staff',
                'verbose_name_plural': 'odczyty powiadomień firm przez staff',
            },
        ),
        migrations.AddConstraint(
            model_name='companynotificationstaffread',
            constraint=models.UniqueConstraint(fields=('notification', 'user'), name='uniq_company_notif_staff_read'),
        ),
    ]
