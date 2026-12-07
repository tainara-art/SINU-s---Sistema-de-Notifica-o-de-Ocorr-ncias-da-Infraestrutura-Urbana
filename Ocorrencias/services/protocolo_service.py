from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from Ocorrencias.models import (
    Ocorrencia,
    HistoricoStatus,
    RegistroProtocolo,
    SequenciaProtocolo,
)


class ProtocoloService:
    """
    Responsável pela geração e pelo registro dos protocolos.

    Formato:
        AAAAMM-SIGLA-SEQUENCIA

    Exemplo:
        202610-OBR-001
    """

    # Siglas sugeridas para categorias; o campo secretaria.sigla
    # tem prioridade quando preenchido. Nao reescreve codigos antigos.
    SIGLAS_POR_CATEGORIA = {
        "SB": "SAN",  # Saneamento
        "PV": "PAV",  # Pavimentacao
        "IP": "ILU",  # Iluminacao publica
        "LU": "LIM",  # Limpeza urbana
        "AS": "ANI",  # Animais em risco
        "AP": "ARB",  # Arborizacao
        "ST": "SIN",  # Sinalizacao
        "OS": "OBR",  # Obras
    }

    @staticmethod
    def chave_consulta(protocolo):
        return salted_hmac("sinus.consulta-publica", protocolo, algorithm="sha256").hexdigest()[:24].upper()

    @classmethod
    def _sigla_da_ocorrencia(cls, ocorrencia):
        secretaria = ocorrencia.secretaria if ocorrencia.secretaria_id else None
        cadastrada = (secretaria.sigla or "").strip().upper() if secretaria else ""
        if cadastrada:
            if len(cadastrada) != 3 or not all("A" <= c <= "Z" for c in cadastrada):
                raise ValueError("A sigla da secretaria deve conter 3 letras de A a Z.")
            return cadastrada
        return cls.SIGLAS_POR_CATEGORIA.get(ocorrencia.categoria, "GER")


    @classmethod
    def _gerar_codigo(cls, ocorrencia):
        """
        Gera o próximo número da competência.

        Deve ser chamado dentro de uma transação.
        """

        competencia = timezone.localdate().strftime("%Y%m")
        sigla = cls._sigla_da_ocorrencia(ocorrencia)

        # Bloqueia a sequência durante a atualização
        # em bancos que suportam SELECT FOR UPDATE.
        sequencia, _ = (
            SequenciaProtocolo.objects
            .select_for_update()
            .get_or_create(
                competencia=competencia,
                sigla=sigla,
                defaults={"ultimo_numero": 0},
            )
        )

        sequencia.ultimo_numero += 1
        sequencia.save(update_fields=["ultimo_numero"])

        # :03d garante ao menos três dígitos:
        # 001, 002, ..., 999, 1000...
        return (
            f"{competencia}-"
            f"{sigla}-"
            f"{sequencia.ultimo_numero:03d}"
        )

    @classmethod
    @transaction.atomic
    def registrar_criacao(cls, ocorrencia, responsavel=None):
        """
        Cria o protocolo inicial de uma ocorrência.

        A ocorrência precisa já ter sido salva no banco.
        """

        if not ocorrencia.pk:
            raise ValueError(
                "A ocorrência deve ser salva antes de receber um protocolo."
            )

        # Bloqueia a ocorrência para impedir duas gerações
        # simultâneas no mesmo registro.
        ocorrencia_db = (
            Ocorrencia.objects
            .select_for_update()
            .get(pk=ocorrencia.pk)
        )

        if ocorrencia_db.anonima:
            return None

        if ocorrencia_db.protocolo:
            raise ValueError(
                "Esta ocorrência já possui um protocolo."
            )

        codigo = cls._gerar_codigo(ocorrencia_db)

        # Primeiro evento da timeline.
        registro = RegistroProtocolo.objects.create(
            ocorrencia=ocorrencia_db,
            codigo=codigo,
            tipo_acao=RegistroProtocolo.TipoAcao.CRIACAO,
            visibilidade=RegistroProtocolo.Visibilidade.PUBLICA,
            responsavel=responsavel,
            observacao="Ocorrência registrada no sistema.",
        )

        # O protocolo inicial permanece vinculado à ocorrência.
        Ocorrencia.objects.filter(
            pk=ocorrencia_db.pk
        ).update(protocolo=codigo)

        # Atualiza também o objeto Python recebido.
        ocorrencia.protocolo = codigo

        return registro

    @classmethod
    @transaction.atomic
    def registrar_movimentacao(
        cls,
        ocorrencia,
        tipo_acao,
        responsavel=None,
        observacao="",
        visibilidade=RegistroProtocolo.Visibilidade.PUBLICA,
    ):
        """
        Registra uma nova movimentação sem alterar
        o protocolo inicial da ocorrência.
        """

        ocorrencia_db = (
            Ocorrencia.objects
            .select_for_update()
            .get(pk=ocorrencia.pk)
        )

        if ocorrencia_db.anonima:
            # Ocorrências anônimas só possuem histórico administrativo interno.
            # Mudanças de status já foram registradas pelo StatusOcorrenciaService.
            if tipo_acao != RegistroProtocolo.TipoAcao.STATUS:
                HistoricoStatus.objects.create(
                    ocorrencia=ocorrencia_db, status_anterior=ocorrencia_db.status,
                    status_novo=ocorrencia_db.status, observacao=observacao,
                    responsavel=responsavel,
                )
            return None

        if not ocorrencia_db.protocolo:
            raise ValueError(
                "A ocorrência ainda não possui protocolo inicial."
            )

        if tipo_acao not in (
            RegistroProtocolo.TipoAcao.ENCAMINHAMENTO,
            RegistroProtocolo.TipoAcao.STATUS,
            RegistroProtocolo.TipoAcao.OBSERVACAO,
        ):
            raise ValueError("Tipo de movimentação inválido.")

        if visibilidade not in (
            RegistroProtocolo.Visibilidade.PUBLICA,
            RegistroProtocolo.Visibilidade.INTERNA,
        ):
            raise ValueError("Visibilidade inválida.")

        codigo = cls._gerar_codigo(ocorrencia_db)

        return RegistroProtocolo.objects.create(
            ocorrencia=ocorrencia_db,
            codigo=codigo,
            tipo_acao=tipo_acao,
            visibilidade=visibilidade,
            responsavel=responsavel,
            observacao=observacao,
        )