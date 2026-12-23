from django.conf import settings
import django.core.validators
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0041_update_faq_entry_and_sync_en'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='settings',
            name='company_notification_lock_seconds',
            field=models.PositiveSmallIntegerField(
                default=10,
                help_text='Czas w sekundach, przez który firma nie może zamknąć powiadomienia przy pierwszym wyświetleniu (0 wyłącza blokadę).',
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(120),
                ],
                verbose_name='Czas blokady nowego powiadomienia (sekundy)',
            ),
        ),
        migrations.AddField(
            model_name='settings',
            name='company_notification_popup_enabled',
            field=models.BooleanField(
                default=True,
                help_text='Gdy wyłączone, nowe powiadomienia nie otwierają się automatycznie po zalogowaniu (dzwonek nadal działa).',
                verbose_name='Okno powiadomień po zalogowaniu firmy',
            ),
        ),
        migrations.CreateModel(
            name='CompanyNotification',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=200, verbose_name='tytuł powiadomienia')),
                ('heading', models.CharField(blank=True, default='', max_length=300, verbose_name='nagłówek treści')),
                ('body', models.TextField(verbose_name='treść')),
                ('actions', models.JSONField(blank=True, default=list, help_text='Lista obiektów: [{"label": "Zapisz się", "url": "https://..."}]. Wartość "#" oznacza tymczasowy link do uzupełnienia.', verbose_name='przyciski z linkami')),
                ('title_en', models.CharField(blank=True, default='', max_length=200, verbose_name='tytuł powiadomienia (EN, opcjonalnie)')),
                ('heading_en', models.CharField(blank=True, default='', max_length=300, verbose_name='nagłówek treści (EN, opcjonalnie)')),
                ('body_en', models.TextField(blank=True, default='', verbose_name='treść (EN, opcjonalnie)')),
                ('actions_en', models.JSONField(blank=True, default=list, help_text='Opcjonalna lista obiektów EN: [{"label": "Sign up", "url": "https://..."}]. Gdy pusta, używane są przyciski główne.', verbose_name='przyciski z linkami (EN, opcjonalnie)')),
                ('target_mode', models.CharField(choices=[('all', 'Wszystkie firmy (również nowo zarejestrowane)'), ('statuses', 'Wybrane pakiety'), ('companies', 'Wybrane firmy')], default='all', max_length=20, verbose_name='odbiorcy')),
                ('target_statuses', models.JSONField(blank=True, default=list, help_text='Lista kodów pakietów dla trybu "Wybrane pakiety", np. ["main", "partner"].', verbose_name='docelowe pakiety')),
                ('is_active', models.BooleanField(default=True, help_text='Odznaczenie ukrywa powiadomienie przed firmami bez usuwania z bazy.', verbose_name='aktywne')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='utworzono')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='zmodyfikowano')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_company_notifications', to=settings.AUTH_USER_MODEL, verbose_name='utworzone przez')),
                ('target_companies', models.ManyToManyField(blank=True, related_name='targeted_notifications', to='companies.company', verbose_name='wybrane firmy')),
            ],
            options={
                'verbose_name': 'powiadomienie dla firm',
                'verbose_name_plural': 'powiadomienia dla firm',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='CompanyNotificationState',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('lock_completed_at', models.DateTimeField(blank=True, null=True, verbose_name='ukończono blokadę czasową')),
                ('dismissed_at', models.DateTimeField(blank=True, null=True, verbose_name='oznaczono jako Nie przypominaj')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='zmodyfikowano')),
                ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='notification_states', to='companies.company', verbose_name='firma')),
                ('notification', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='company_states', to='companies.companynotification', verbose_name='powiadomienie')),
            ],
            options={
                'verbose_name': 'stan powiadomienia firmy',
                'verbose_name_plural': 'stany powiadomień firm',
            },
        ),
        migrations.AddConstraint(
            model_name='companynotificationstate',
            constraint=models.UniqueConstraint(fields=('notification', 'company'), name='uniq_company_notification_state'),
        ),
    ]
