from PIL import Image, UnidentifiedImageError
from django.contrib import messages
from django.shortcuts import redirect, render
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response

from Fotos.services.exif_service import ExifService
from Fotos.models import Fotos
from Fotos.validators import validate_image_file
from Ocorrencias.views import _ocorrencias_autorizadas_api
from Ocorrencias.forms import FotoUploadForm


@require_http_methods(['GET', 'POST'])
def upload_foto(request):
    form = FotoUploadForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        # View utilitaria mantida para compatibilidade com o prototipo.
        # O fluxo principal de fotos ocorre pelo OcorrenciaSerializer.
        messages.success(request, 'Foto recebida com sucesso!')
        return redirect(request.path)

    return render(request, 'ocorrencias/upload.html', {'form': form})

class LocalizacaoFotoView(APIView):
    """
    Recebe uma imagem enviada pelo frontend e tenta extrair
    sua localização GPS através dos metadados EXIF.

    A leitura e conversão dos metadados ficam sob responsabilidade
    do ExifService; a view apenas trata HTTP e devolve o resultado.
    """
    def post(self, request):
        arquivo = request.FILES.get("foto")

        if not arquivo:
            return Response(
                {"erro": "Imagem não enviada"},
                status=400
            )
        try:
            validate_image_file(arquivo)
        except ValidationError as erro:
            return Response({"erro": erro.messages[0]}, status=400)
        localizacao = ExifService.obter_localizacao(arquivo)

        if not localizacao:
            return Response (
                {"erro": "Imagem sem localização GPS"},
                status=400
            )
        return Response(localizacao)


@never_cache
@api_view(["GET", "HEAD"])
@permission_classes([AllowAny])
def foto_ocorrencia(request, caminho):
    if not request.user.is_authenticated:
        raise Http404
    foto = Fotos.objects.filter(
        ocorrencia__in=_ocorrencias_autorizadas_api(request.user),
        arquivo=f"ocorrencias/fotos/{caminho}",
    ).order_by("pk").first()
    if foto is None:
        raise Http404
    try:
        arquivo = foto.arquivo.open("rb")
    except FileNotFoundError as erro:
        raise Http404 from erro
    if request.GET.get('visualizar') == '1':
        # Only allow actual raster images in the inline response; keep original access checks.
        tipos = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'GIF': 'image/gif', 'WEBP': 'image/webp'}
        try:
            with Image.open(arquivo) as imagem:
                tipo = tipos.get(imagem.format)
                imagem.verify()
            if not tipo:
                raise ValueError('Formato não suportado')
            arquivo.seek(0)
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as erro:
            arquivo.close()
            raise Http404 from erro
        response = FileResponse(arquivo, as_attachment=False, content_type=tipo)
    else:
        response = FileResponse(arquivo, as_attachment=True)
    response["X-Content-Type-Options"] = "nosniff"
    return response
