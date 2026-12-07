from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from Ocorrencias.notificacoes.eventos import publicar
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from Fotos.validators import validate_image_file
from Ocorrencias.escopo import ocorrencias_institucionais
from Ocorrencias.models import Ocorrencia, RegistroProtocolo, StatusOcorrencia
from Ocorrencias.services.protocolo_service import ProtocoloService
from Ocorrencias.services.gestao import prazo
from Ocorrencias.services.gestao import registrar_revisao
from Ocorrencias.services.status_service import StatusOcorrenciaService
from Secretaria.models import Secretaria

from .models import Atendimento, Transferencia


def exigir_operador(usuario):
    if (
        not usuario.is_authenticated or not usuario.is_active
        or usuario.is_staff or usuario.is_superuser or usuario.must_change_password
        or not (hasattr(usuario, 'prefeitura') or hasattr(usuario, 'secretaria_vinculada'))
    ):
        raise PermissionDenied


def ocorrencia_bloqueada(usuario, pk):
    exigir_operador(usuario)
    escopo = ocorrencias_institucionais(usuario)
    get_object_or_404(escopo, pk=pk)
    ocorrencia = get_object_or_404(Ocorrencia.objects.select_for_update(), pk=pk)
    get_object_or_404(escopo, pk=pk)
    return ocorrencia


def validar_secretarias(ocorrencia, destino_id):
    ids = {ocorrencia.secretaria_id, destino_id}
    secretarias = set(
        Secretaria.objects.select_for_update()
        .filter(pk__in=ids, prefeitura_id=ocorrencia.prefeitura_id)
        .order_by('pk').values_list('pk', flat=True)
    )
    if secretarias != ids:
        raise ValidationError('As secretarias devem pertencer ao município da ocorrência.')


@transaction.atomic
def revisar_prioridade(usuario, pk, prioridade):
    registrar_revisao(ocorrencia_bloqueada(usuario, pk), prioridade, usuario)


@transaction.atomic
def definir_prazo(usuario, pk, novo_prazo):
    oc = ocorrencia_bloqueada(usuario, pk)
    if (not oc.anonima and not oc.protocolo) or oc.status == 'RE':
        raise ValidationError('O prazo só pode ser definido para uma ocorrência não resolvida e regularizada.')
    if novo_prazo is None or novo_prazo < oc.date_created:
        raise ValidationError('O prazo não pode ser anterior ao registro da ocorrência.')
    anterior = oc.prazo_atendimento or prazo(oc, oc.prioridade)
    if anterior == novo_prazo:
        return
    oc.prazo_atendimento = novo_prazo
    oc.save(update_fields=['prazo_atendimento', 'date_update'])
    ProtocoloService.registrar_movimentacao(
        oc, RegistroProtocolo.TipoAcao.OBSERVACAO, responsavel=usuario,
        visibilidade=RegistroProtocolo.Visibilidade.INTERNA,
        observacao=f'Prazo de {anterior.isoformat()} para {novo_prazo.isoformat()}.',
    )


@transaction.atomic
def atualizar_status(usuario, pk, status):
    ocorrencia_bloqueada(usuario, pk)
    return StatusOcorrenciaService.atualizar(pk, status, responsavel=usuario)


@transaction.atomic
def registrar_atendimento(usuario, pk, descricao, observacao='', foto=None, status=''):
    ocorrencia = ocorrencia_bloqueada(usuario, pk)
    descricao = descricao.strip()
    if not descricao or len(descricao) > 450 or len(observacao) > 2000:
        raise ValidationError('Informe uma descrição válida e verifique o tamanho da observação.')
    if foto:
        validate_image_file(foto)
        foto.seek(0)
    primeiro = not ocorrencia.atendimentos.exists() and not ocorrencia.historico.filter(status_novo='AT').exists()
    if status:
        StatusOcorrenciaService.atualizar(pk, status, responsavel=usuario)
    atendimento = Atendimento.objects.create(
        ocorrencia=ocorrencia, responsavel=usuario, descricao=descricao, observacao=observacao,
        foto=foto.read() if foto else None, nome_foto=foto.name if foto else '',
    )
    if primeiro and status != 'RE' and not (status == 'AT' and ocorrencia.status != 'AT'):
        publicar(ocorrencia, 'Atendimento iniciado.')
    return atendimento


@transaction.atomic
def registrar_atendimento_em_aberto(usuario, pk, descricao, observacao='', foto=None, status=''):
    oc = ocorrencia_bloqueada(usuario, pk)
    if oc.status == StatusOcorrencia.RESOLVIDA:
        raise ValidationError('Reabra a ocorrência antes de registrar outro atendimento.')
    if status == StatusOcorrencia.RESOLVIDA:
        raise ValidationError('Use a ação Resolver ocorrência para concluir o atendimento.')
    return registrar_atendimento(usuario, pk, descricao, observacao, foto, status)


@transaction.atomic
def concluir_ou_reabrir(usuario, pk, acao, descricao, foto=None):
    oc = ocorrencia_bloqueada(usuario, pk)
    if not oc.anonima and not oc.protocolo:
        raise ValidationError('A ocorrência precisa de protocolo antes desta operação.')
    if acao == 'resolver':
        if oc.status not in (StatusOcorrencia.EM_ANALISE, StatusOcorrencia.EM_ATENDIMENTO):
            raise ValidationError('Inicie a análise ou o atendimento antes de resolver a ocorrência.')
        novo = StatusOcorrencia.RESOLVIDA
    elif acao == 'reabrir':
        if oc.status != StatusOcorrencia.RESOLVIDA:
            raise ValidationError('Apenas uma ocorrência resolvida pode ser reaberta.')
        novo = StatusOcorrencia.EM_ATENDIMENTO
    else:
        raise ValidationError('Ação inválida.')
    # Mesma transação: status, histórico, atendimento e notificações existentes.
    atendimento = registrar_atendimento(usuario, pk, descricao, foto=foto, status=novo)
    if acao == 'resolver':
        ProtocoloService.registrar_movimentacao(
            oc, RegistroProtocolo.TipoAcao.OBSERVACAO, responsavel=usuario,
            visibilidade=RegistroProtocolo.Visibilidade.PUBLICA,
            observacao='Solução informada pela secretaria: ' + descricao.strip(),
        )
    return atendimento


@transaction.atomic
def encaminhar_sem_secretaria(usuario, pk):
    oc = ocorrencia_bloqueada(usuario, pk)
    municipio = getattr(usuario, 'prefeitura', None)
    if municipio is None or municipio.pk != oc.prefeitura_id:
        raise PermissionDenied
    if oc.secretaria_id or oc.status == StatusOcorrencia.RESOLVIDA or (not oc.anonima and not oc.protocolo):
        raise ValidationError('O encaminhamento exige ocorrência aberta, sem secretaria e regularizada.')
    from Prefeitura.models import Prefeitura
    from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
    Prefeitura.objects.select_for_update().get(pk=municipio.pk)
    destino = CadastroOcorrenciaService.secretaria_responsavel(municipio, oc.categoria)
    if destino is None:
        raise ValidationError('Configure uma secretaria responsável por esta categoria antes de encaminhar.')
    oc.secretaria = destino
    oc.save(update_fields=['secretaria', 'date_update'])
    ProtocoloService.registrar_movimentacao(
        oc, RegistroProtocolo.TipoAcao.ENCAMINHAMENTO, responsavel=usuario,
        observacao=f'Ocorrência encaminhada à secretaria {destino.name}.',
    )
    publicar(oc, 'Ocorrência encaminhada à secretaria responsável.', instituicoes=(destino,))
    return oc


@transaction.atomic
def solicitar_transferencia(usuario, pk, destino_id, justificativa):
    ocorrencia = ocorrencia_bloqueada(usuario, pk)
    if ocorrencia.status == StatusOcorrencia.RESOLVIDA:
        raise ValidationError('Reabra a ocorrência finalizada antes de transferir.')
    if not ocorrencia.secretaria_id or destino_id == ocorrencia.secretaria_id:
        raise ValidationError('Escolha uma secretaria diferente da origem.')
    validar_secretarias(ocorrencia, destino_id)
    justificativa = justificativa.strip()
    if not justificativa or len(justificativa) > 2000:
        raise ValidationError('Informe a justificativa da transferência.')
    if ocorrencia.transferencias.filter(situacao=Transferencia.Situacao.PENDENTE).exists():
        raise ValidationError('Já existe uma transferência pendente para esta ocorrência.')
    pedido = Transferencia.objects.create(
        ocorrencia=ocorrencia, origem_id=ocorrencia.secretaria_id, destino_id=destino_id,
        justificativa=justificativa, solicitante=usuario,
    )
    publicar(ocorrencia, 'Transferência solicitada.', instituicoes=(pedido.origem, pedido.destino))
    return pedido


def transferencias_recebidas(usuario):
    exigir_operador(usuario)
    secretaria = getattr(usuario, 'secretaria_vinculada', None)
    if not secretaria or hasattr(usuario, 'prefeitura'):
        return Transferencia.objects.none()
    return Transferencia.objects.filter(
        destino=secretaria, ocorrencia__prefeitura_id=secretaria.prefeitura_id,
        origem__prefeitura_id=secretaria.prefeitura_id,
    )


def historico_transferencias_secretaria(secretaria):
    return Transferencia.objects.filter(
        Q(origem=secretaria) | Q(destino=secretaria),
        ocorrencia__prefeitura_id=secretaria.prefeitura_id,
        origem__prefeitura_id=secretaria.prefeitura_id,
        destino__prefeitura_id=secretaria.prefeitura_id,
    ).exclude(situacao=Transferencia.Situacao.PENDENTE)


@transaction.atomic
def decidir_transferencia(usuario, pk, situacao):
    recebidas = transferencias_recebidas(usuario)
    pedido = get_object_or_404(recebidas, pk=pk)
    ocorrencia = Ocorrencia.objects.select_for_update().get(pk=pedido.ocorrencia_id)
    pedido = get_object_or_404(recebidas.select_for_update(of=('self',)), pk=pk)
    if situacao not in (Transferencia.Situacao.ACEITA, Transferencia.Situacao.RECUSADA):
        raise ValidationError('Decisão inválida.')
    if pedido.situacao != Transferencia.Situacao.PENDENTE:
        raise ValidationError('Esta transferência já foi decidida.')
    if ocorrencia.secretaria_id != pedido.origem_id:
        raise ValidationError('A ocorrência mudou de escopo desde a solicitação.')
    validar_secretarias(ocorrencia, pedido.destino_id)
    if situacao == Transferencia.Situacao.ACEITA:
        if ocorrencia.status == StatusOcorrencia.RESOLVIDA:
            raise ValidationError('Reabra a ocorrência finalizada antes de aceitar a transferência.')
        ocorrencia.secretaria_id = pedido.destino_id
        ocorrencia.save(update_fields=['secretaria', 'date_update'])
    pedido.situacao = situacao
    pedido.decisor = usuario
    pedido.decidido_em = timezone.now()
    pedido.save(update_fields=['situacao', 'decisor', 'decidido_em'])
    publicar(ocorrencia, f'Transferência {pedido.get_situacao_display().lower()}.',
             instituicoes=(pedido.origem, pedido.destino))
    return pedido
