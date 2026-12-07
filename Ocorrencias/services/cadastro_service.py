from django.db import transaction
from Ocorrencias.notificacoes.eventos import publicar

from Ocorrencias.models import HistoricoStatus, RegistroProtocolo
from Secretaria.models import Secretaria
from .gestao import prazo, prioridade_inicial
from .protocolo_service import ProtocoloService


class CadastroOcorrenciaService:
    """
    Executa as ações obrigatórias após o cadastro:
    protocolo inicial, histórico e encaminhamento.
    """

    @staticmethod
    def secretaria_responsavel(prefeitura, categoria):
        responsaveis = [
            secretaria for secretaria in Secretaria.objects.filter(prefeitura=prefeitura)
            if categoria in secretaria.categorias_atendidas
        ]
        # Sem responsável (ou configuração ambígua): triagem pela prefeitura.
        return responsaveis[0] if len(responsaveis) == 1 else None

    @staticmethod
    @transaction.atomic
    def registrar(ocorrencia):
        if not ocorrencia.pk:
            raise ValueError("A ocorrência ainda não foi salva.")

        # Evita cadastrar duas vezes o histórico inicial.
        if ocorrencia.protocolo or ocorrencia.historico.exists():
            raise ValueError("A ocorrência já possui protocolo.")

        responsavel = (
            None if ocorrencia.anonima else ocorrencia.usuario
        )

        # 1. Gera o protocolo inicial.
        if ocorrencia.anonima:
            if ocorrencia.usuario_id:
                ocorrencia.usuario = None
                ocorrencia.save(update_fields=['usuario'])
        else:
            ProtocoloService.registrar_criacao(ocorrencia, responsavel=responsavel)

        ocorrencia.prioridade = prioridade_inicial(ocorrencia.categoria)
        ocorrencia.prazo_atendimento = prazo(ocorrencia, ocorrencia.prioridade)
        ocorrencia.save(update_fields=['prioridade', 'prazo_atendimento'])

        # 2. Registra a abertura no histórico existente.
        HistoricoStatus.objects.create(
            ocorrencia=ocorrencia,
            status_anterior="",
            status_novo=ocorrencia.status,
            observacao="Ocorrência registrada.",
            responsavel=responsavel
        )

        # 3. Se houver secretaria responsável,
        # registra também o encaminhamento.
        if ocorrencia.secretaria_id:
            ProtocoloService.registrar_movimentacao(
                ocorrencia=ocorrencia,
                tipo_acao=RegistroProtocolo.TipoAcao.ENCAMINHAMENTO,
                responsavel=responsavel,
                observacao=(
                    f"Ocorrência encaminhada à secretaria "
                    f"{ocorrencia.secretaria.name}."
                )
            )

        publicar(ocorrencia, 'Ocorrência registrada.' if ocorrencia.anonima else 'Ocorrência registrada e protocolo gerado.',
                 instituicoes=(ocorrencia.secretaria or ocorrencia.prefeitura,))
        return ocorrencia