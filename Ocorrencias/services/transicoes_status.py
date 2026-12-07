"""Politica inicial de transicoes de status do SINUs.

Estado resolvido pode ser reaberto em atendimento, como no fluxo
existente. Alteracoes aqui devem ser aprovadas pela equipe do projeto.
"""
from django.core.exceptions import ValidationError
from Ocorrencias.models import StatusOcorrencia


class TransicaoStatusService:
    PERMITIDAS = {
        StatusOcorrencia.ABERTA: frozenset((
            StatusOcorrencia.EM_ANALISE,
            StatusOcorrencia.EM_ATENDIMENTO,
        )),
        StatusOcorrencia.EM_ANALISE: frozenset((
            StatusOcorrencia.EM_ATENDIMENTO,
            StatusOcorrencia.RESOLVIDA,
        )),
        StatusOcorrencia.EM_ATENDIMENTO: frozenset((
            StatusOcorrencia.EM_ANALISE,
            StatusOcorrencia.RESOLVIDA,
        )),
        StatusOcorrencia.RESOLVIDA: frozenset((
            StatusOcorrencia.EM_ATENDIMENTO,  # reabertura
        )),
    }

    @classmethod
    def validar(cls, anterior: str, novo: str) -> None:
        """Lanca ValidationError para transicao proibida; nao altera dados."""
        if anterior not in StatusOcorrencia.values:
            raise ValidationError("O status atual da ocorrencia e invalido.")
        if novo not in StatusOcorrencia.values:
            raise ValidationError("O novo status informado e invalido.")
        if anterior == novo:
            return
        if novo not in cls.PERMITIDAS.get(anterior, frozenset()):
            origem = StatusOcorrencia(anterior).label
            destino = StatusOcorrencia(novo).label
            raise ValidationError(
                f"Transicao nao permitida: {origem} -> {destino}."
            )

    @classmethod
    def proximos_status(cls, atual: str):
        """Disponivel para restringir selects da interface futuramente."""
        return cls.PERMITIDAS.get(atual, frozenset())
