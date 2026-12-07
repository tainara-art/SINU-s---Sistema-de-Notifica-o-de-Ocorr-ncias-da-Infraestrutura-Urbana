"""Adapter: integra notificacoes ao e-mail do Django.

Padrao = console (sem envio real), inclusive em producao.
SMTP exige opt-in explicito com credenciais em variaveis de ambiente.
"""
import os
from abc import ABC, abstractmethod

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMessage, get_connection


class AdaptadorEmail(ABC):
    @abstractmethod
    def enviar(self, destinatario: str, assunto: str, corpo: str) -> None:
        """Entrega mensagem pelo backend selecionado."""


class AdaptadorEmailDjango(AdaptadorEmail):
    @staticmethod
    def _configurar_conexao():
        modo = os.getenv("SINUS_EMAIL_MODO", "console").strip().lower()
        if modo == "console":
            return (
                get_connection(backend="django.core.mail.backends.console.EmailBackend"),
                getattr(settings, "DEFAULT_FROM_EMAIL", "webmaster@localhost"),
            )
        if modo != "smtp":
            raise ImproperlyConfigured("SINUS_EMAIL_MODO deve ser console ou smtp.")

        host = os.getenv("SINUS_SMTP_HOST", "").strip()
        usuario = os.getenv("SINUS_SMTP_USER", "").strip()
        senha = os.getenv("SINUS_SMTP_PASSWORD", "")
        remetente = os.getenv("SINUS_SMTP_FROM", "").strip()
        seguranca = os.getenv("SINUS_SMTP_SECURITY", "tls").strip().lower()
        porta = os.getenv("SINUS_SMTP_PORT", "587").strip()
        if not all((host, usuario, senha, remetente)):
            raise ImproperlyConfigured(
                "SMTP incompleto: configure HOST, USER, PASSWORD e FROM."
            )
        if seguranca not in ("tls", "ssl"):
            raise ImproperlyConfigured("SINUS_SMTP_SECURITY deve ser tls ou ssl.")
        try:
            porta_numero = int(porta)
            if not 1 <= porta_numero <= 65535:
                raise ValueError
        except ValueError:
            raise ImproperlyConfigured("SINUS_SMTP_PORT invalida.")
        conexao = get_connection(
            backend="django.core.mail.backends.smtp.EmailBackend",
            host=host,
            port=porta_numero,
            username=usuario,
            password=senha,
            use_tls=seguranca == "tls",
            use_ssl=seguranca == "ssl",
            timeout=15,
            fail_silently=False,
        )
        return conexao, remetente

    def enviar(self, destinatario: str, assunto: str, corpo: str) -> None:
        conexao, remetente = self._configurar_conexao()
        EmailMessage(
            subject=assunto,
            body=corpo,
            from_email=remetente,
            to=[destinatario],
            connection=conexao,
        ).send(fail_silently=False)
