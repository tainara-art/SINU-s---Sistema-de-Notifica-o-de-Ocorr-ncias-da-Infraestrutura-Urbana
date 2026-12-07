from django.db import models
from django.conf import settings
from django.db.models import Q

class AdminPrefeitura(models.Model):
    usuario    = models.OneToOneField(
                     'Usuario.Usuario',
                     on_delete=models.CASCADE,
                     related_name='admin_prefeitura')
    prefeitura = models.ForeignKey(
                     'Prefeitura.Prefeitura',
                     on_delete=models.CASCADE,
                     related_name='admins')
    cidade     = models.CharField(max_length=100)
    estado     = models.CharField(max_length=2)

    def __str__(self):
        return f'Admin Prefeitura: {self.usuario.name}'


class AdminSecretaria(models.Model):
    usuario    = models.OneToOneField(
                     'Usuario.Usuario',
                     on_delete=models.CASCADE,
                     related_name='admin_secretaria')
    secretaria = models.ForeignKey(
                     'Secretaria.Secretaria',
                     on_delete=models.CASCADE,
                     related_name='admins')
    nome       = models.CharField(max_length=100)

    def __str__(self):
        return f'Admin Secretaria: {self.usuario.name}'


class Atendimento(models.Model):
    ocorrencia = models.ForeignKey(
        'Ocorrencias.Ocorrencia', on_delete=models.PROTECT, related_name='atendimentos'
    )
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    descricao = models.CharField(max_length=450)
    observacao = models.TextField(blank=True, max_length=2000)
    criado_em = models.DateTimeField(auto_now_add=True)
    foto = models.BinaryField(null=True, editable=False)
    nome_foto = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-criado_em', '-pk']


class Transferencia(models.Model):
    class Situacao(models.TextChoices):
        PENDENTE = 'PE', 'Pendente'
        ACEITA = 'AC', 'Aceita'
        RECUSADA = 'RE', 'Recusada'

    ocorrencia = models.ForeignKey(
        'Ocorrencias.Ocorrencia', on_delete=models.PROTECT, related_name='transferencias'
    )
    origem = models.ForeignKey(
        'Secretaria.Secretaria', on_delete=models.PROTECT, related_name='transferencias_enviadas'
    )
    destino = models.ForeignKey(
        'Secretaria.Secretaria', on_delete=models.PROTECT, related_name='transferencias_recebidas'
    )
    justificativa = models.CharField(max_length=2000)
    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='transferencias_solicitadas'
    )
    solicitado_em = models.DateTimeField(auto_now_add=True)
    situacao = models.CharField(max_length=2, choices=Situacao.choices, default=Situacao.PENDENTE)
    decisor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='transferencias_decididas'
    )
    decidido_em = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-solicitado_em', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['ocorrencia'], condition=Q(situacao='PE'), name='transferencia_pendente_unica'
            ),
        ]
