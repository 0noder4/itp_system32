import companies.media_naming
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('companies', '0039_company_extra_cost_company_extra_cost_description_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='description',
            name='logo_file',
            field=models.FileField(
                blank=True,
                upload_to=companies.media_naming.upload_catalogue_logo,
                verbose_name='Logotyp do katalogu',
            ),
        ),
        migrations.AlterField(
            model_name='standdetails',
            name='fire_cert',
            field=models.FileField(
                blank=True,
                upload_to=companies.media_naming.upload_fire_cert,
                verbose_name='certyfikat o niepalności',
            ),
        ),
        migrations.AlterField(
            model_name='standdetails',
            name='logo_sign_file',
            field=models.FileField(
                blank=True,
                upload_to=companies.media_naming.upload_logo_sign,
                verbose_name='Logotyp na fryz',
            ),
        ),
        migrations.AlterField(
            model_name='standdetails',
            name='stand_visualization',
            field=models.FileField(
                blank=True,
                upload_to=companies.media_naming.upload_stand_visualization,
                verbose_name='wizualizacja stoiska',
            ),
        ),
    ]
