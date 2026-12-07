from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Avg, Case, Count, DateTimeField, F, Q, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone

from Ocorrencias.models import Avaliacao, Ocorrencia, PrioridadeOcorrencia, RegistroProtocolo
from .protocolo_service import ProtocoloService


def prioridade_inicial(categoria):
    # Triagem demonstrativa por categoria, sujeita a revisão institucional.
    return {'AS': 'A', 'ST': 'A', 'SB': 'M', 'IP': 'M'}.get(categoria, 'B')


def prazo(ocorrencia, prioridade):
    return ocorrencia.date_created + timedelta(hours=settings.SINUS_SLA_HORAS[prioridade])


def com_prazo(queryset):
    # Ocorrências legadas mantêm os dados originais e recebem prazo calculado na consulta.
    legado = Case(*[
        When(prioridade=nivel, then=F('date_created') + timedelta(hours=horas))
        for nivel, horas in settings.SINUS_SLA_HORAS.items()
    ], output_field=DateTimeField())
    return queryset.annotate(data_limite=Coalesce('prazo_atendimento', legado))


def situacao_prazo(oc):
    if oc.status == 'RE':
        resolucao = oc.historico.filter(status_novo='RE').order_by('-alterado_em').first()
        if resolucao is None:
            return 'Resolvida · data de conclusão indisponível'
        return 'Resolvida dentro do prazo' if resolucao.alterado_em <= oc.data_limite else 'Resolvida com atraso'
    return 'Em atraso' if timezone.now() > oc.data_limite else 'Dentro do prazo'


def indicadores(queryset):
    return queryset.aggregate(
        atrasadas=Count('pk', filter=Q(data_limite__lt=timezone.now()) & ~Q(status='RE')),
        satisfacao=Avg('avaliacao__estrelas'), avaliacoes=Count('avaliacao'),
    )


@transaction.atomic
def avaliar(usuario, protocolo, estrelas, comentario):
    oc = get_object_or_404(Ocorrencia.objects.select_for_update(), protocolo=protocolo,
                           usuario=usuario, anonima=False)
    if oc.status != 'RE':
        raise PermissionDenied
    if estrelas not in range(1, 6) or len(comentario) > 500:
        raise ValidationError('Informe de 1 a 5 estrelas e até 500 caracteres.')
    if Avaliacao.objects.filter(ocorrencia=oc).exists():
        raise ValidationError('Esta ocorrência já foi avaliada.')
    return Avaliacao.objects.create(ocorrencia=oc, estrelas=estrelas, comentario=comentario)


def registrar_revisao(oc, prioridade, responsavel):
    """Chamado com a ocorrência bloqueada pelo serviço administrativo."""
    if prioridade not in PrioridadeOcorrencia.values or (not oc.anonima and not oc.protocolo) or oc.status == 'RE':
        raise ValidationError('A revisão exige prioridade válida e ocorrência em aberto.')
    if oc.prioridade == prioridade:
        return
    anterior = oc.get_prioridade_display()
    prazo_anterior = oc.prazo_atendimento or prazo(oc, oc.prioridade)
    oc.prioridade = prioridade
    oc.prazo_atendimento = prazo(oc, prioridade)
    oc.save(update_fields=['prioridade', 'prazo_atendimento', 'date_update'])
    ProtocoloService.registrar_movimentacao(
        oc, RegistroProtocolo.TipoAcao.OBSERVACAO, responsavel=responsavel,
        visibilidade=RegistroProtocolo.Visibilidade.INTERNA,
        observacao=(f'Prioridade de {anterior} para {oc.get_prioridade_display()}. '
                    f'Prazo de {prazo_anterior.isoformat()} para {oc.prazo_atendimento.isoformat()}.'),
    )
