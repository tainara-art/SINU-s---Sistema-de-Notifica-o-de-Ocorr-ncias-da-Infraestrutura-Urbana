import re
from hashlib import sha256

from django.core.cache import cache
from django.shortcuts import render
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from Ocorrencias.models import Ocorrencia
from Ocorrencias.services.protocolo_service import ProtocoloService


@never_cache
@require_http_methods(["GET", "POST"])
def consulta_publica_protocolo_view(request):
    ocorrencia = None
    mensagem = ""
    status = 200
    if request.method == "POST":
        codigo = request.POST.get("codigo", "")[:64].strip().upper()
        chave = request.POST.get("chave", "")[:25].strip().upper()
        ip = request.META.get("REMOTE_ADDR", "anonimo")
        limite_ip = "sinus:protocolo:limite:" + sha256(ip.encode()).hexdigest()
        cache.add(limite_ip, 0, timeout=60)
        try:
            tentativas = cache.incr(limite_ip)
        except (ValueError, NotImplementedError):
            tentativas = 16

        if tentativas > 15:
            mensagem = "Limite de consultas atingido. Tente novamente mais tarde."
            status = 429
        elif (
            re.fullmatch(r"[0-9]{6}-[A-Z]{3}-[0-9]{3,}", codigo)
            and len(codigo) <= 30
            and constant_time_compare(chave, ProtocoloService.chave_consulta(codigo))
        ):
            ocorrencia = (Ocorrencia.objects.only("protocolo", "status", "categoria")
                          .filter(protocolo=codigo, anonima=False).first())
        if not mensagem and ocorrencia is None:
            mensagem = "Não foi possível consultar. Confira o protocolo e a chave."

    response = render(request, "frontend/consulta_publica_protocolo.html", {
        "oc": ocorrencia, "mensagem": mensagem,
    }, status=status)
    response["X-Robots-Tag"] = "noindex, nofollow"
    if status == 429:
        response["Retry-After"] = "60"
    return response
