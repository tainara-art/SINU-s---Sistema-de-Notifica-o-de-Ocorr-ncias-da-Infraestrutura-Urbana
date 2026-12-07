from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('Secretaria', '0002_secretaria_sigla')]

    operations = [
        migrations.AddField(
            model_name='secretaria',
            name='categorias_adicionais',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
