"""Agenda e envia atualizacoes de ocorrencia sem afetar a transacao."""
import logging
import os

from django.db import transaction

from Ocorrencias.models import Ocorrencia, StatusOcorrencia
from .factory import FabricaEmailDjango

logger = logging.getLogger(__name__)


class NotificacaoStatusEmailService:
    @staticmethod
    def habilitado() -> bool:
        # Opt-in: instalar a funcionalidade nao dispara e-mails existentes.
        return os.getenv("SINUS_EMAIL_NOTIFICACOES_ATIVAS", "0").strip().lower() in (
            "1", "true", "sim", "yes", "on"
        )

    @classmethod
    def agendar(cls, ocorrencia_id: int, status_anterior: str, novo_status: str) -> bool:
        if not cls.habilitado() or status_anterior == novo_status:
            return False

        def enviar_apos_commit():
            try:
                cls._enviar(ocorrencia_id, status_anterior, novo_status)
            except Exception:
                # Envio falhou APOS commit: nao desfazer mudanca de status.
                logger.warning(
                    "SINUs: falha ao notificar alteracao de status da ocorrencia %s",
                    ocorrencia_id,
                )

        # Nao envia se houver rollback da operacao.
        transaction.on_commit(enviar_apos_commit)
        return True

    @classmethod
    def _enviar(cls, ocorrencia_id: int, status_anterior: str, novo_status: str) -> bool:
        oc = (
            Ocorrencia.objects.select_related("usuario")
            .filter(pk=ocorrencia_id)
            .first()
        )
        # Ocorrencia anonima e usuario sem e-mail nao recebem notificacao.
        if not oc or oc.anonima or not oc.usuario_id or not oc.usuario.email:
            return False
        if not oc.protocolo:
            return False

        anterior = StatusOcorrencia(status_anterior).label
        atual = StatusOcorrencia(novo_status).label
        assunto = f"SINUs | Atualizacao do protocolo {oc.protocolo}"
        corpo = (
            "O status de sua ocorrencia foi atualizado.\n\n"
            f"Protocolo: {oc.protocolo}\n"
            f"Status anterior: {anterior}\n"
            f"Novo status: {atual}\n\n"
            "Acesse o SINUs para acompanhar o historico completo.\n"
            "Esta e uma mensagem automatica."
        )
        FabricaEmailDjango().criar_adaptador().enviar(
            destinatario=oc.usuario.email,
            assunto=assunto,
            corpo=corpo,
        )
        logger.info("SINUs: notificacao de status enviada para ocorrencia %s", oc.pk)
        return True
