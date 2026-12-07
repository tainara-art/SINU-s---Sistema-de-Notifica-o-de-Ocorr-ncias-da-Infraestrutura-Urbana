from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('Administracao', '0001_initial'),
        ('Ocorrencias', '0002_registroprotocolo_sequenciaprotocolo_and_more'),
        ('Secretaria', '0002_secretaria_sigla'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Atendimento',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('descricao', models.CharField(max_length=450)),
                ('observacao', models.TextField(blank=True, max_length=2000)),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
                ('foto', models.BinaryField(editable=False, null=True)),
                ('nome_foto', models.CharField(blank=True, max_length=255)),
                ('ocorrencia', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='atendimentos', to='Ocorrencias.ocorrencia')),
                ('responsavel', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-criado_em', '-pk']},
        ),
        migrations.CreateModel(
            name='Transferencia',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('justificativa', models.CharField(max_length=2000)),
                ('solicitado_em', models.DateTimeField(auto_now_add=True)),
                ('situacao', models.CharField(choices=[('PE', 'Pendente'), ('AC', 'Aceita'), ('RE', 'Recusada')], default='PE', max_length=2)),
                ('decidido_em', models.DateTimeField(null=True)),
                ('ocorrencia', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='transferencias', to='Ocorrencias.ocorrencia')),
                ('origem', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='transferencias_enviadas', to='Secretaria.secretaria')),
                ('destino', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='transferencias_recebidas', to='Secretaria.secretaria')),
                ('solicitante', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='transferencias_solicitadas', to=settings.AUTH_USER_MODEL)),
                ('decisor', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='transferencias_decididas', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-solicitado_em', '-pk']},
        ),
        migrations.AddConstraint(
            model_name='transferencia',
            constraint=models.UniqueConstraint(
                fields=['ocorrencia'], condition=models.Q(situacao='PE'), name='transferencia_pendente_unica'
            ),
        ),
    ]
