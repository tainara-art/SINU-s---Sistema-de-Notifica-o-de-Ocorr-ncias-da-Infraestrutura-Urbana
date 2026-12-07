"""Eventos de negócio com entrega somente após confirmação da transação."""
import logging
import os

from django.db import transaction
from django.dispatch import Signal, receiver

from .factory import FabricaEmailDjango
from .service import NotificacaoStatusEmailService

evento_confirmado = Signal()
logger = logging.getLogger(__name__)


def publicar(ocorrencia, mensagem, *, instituicoes=(), cidadao=True):
    if not NotificacaoStatusEmailService.habilitado():
        return
    destinatarios = {instituicao.email for instituicao in instituicoes if instituicao and instituicao.email}
    if cidadao and not ocorrencia.anonima and ocorrencia.usuario_id and ocorrencia.usuario.email:
        destinatarios.add(ocorrencia.usuario.email)
    protocolo = None if ocorrencia.anonima else ocorrencia.protocolo
    referencia = f'Ocorrência interna #{ocorrencia.pk}' if ocorrencia.anonima else protocolo
    if referencia and destinatarios:
        transaction.on_commit(lambda: evento_confirmado.send_robust(
            sender=type(ocorrencia), protocolo=protocolo, mensagem=mensagem, referencia=referencia,
            destinatarios=tuple(sorted(destinatarios)),
        ))


@receiver(evento_confirmado)
def notificar_por_email(sender, protocolo, mensagem, destinatarios, referencia=None, **kwargs):
    adaptador = FabricaEmailDjango().criar_adaptador()
    for endereco in destinatarios:
        # Identificadores internos de implantação não são caixas postais reais.
        if os.getenv('SINUS_EMAIL_MODO', 'console').strip().lower() == 'smtp' and endereco.lower().endswith('.invalid'):
            continue
        try:
            titulo = referencia or protocolo
            corpo = f'{mensagem}\nProtocolo: {protocolo}' if protocolo else f'{mensagem}\n{titulo}'
            adaptador.enviar(endereco, f'SINUs | {titulo}', corpo)
        except Exception:
            logger.warning('Falha de entrega de notificação da ocorrência %s.', referencia or protocolo)
