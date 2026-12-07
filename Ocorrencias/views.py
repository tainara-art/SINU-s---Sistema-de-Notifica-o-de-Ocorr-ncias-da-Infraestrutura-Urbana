# Ocorrencias/views.py
from datetime import timedelta

from django.http import JsonResponse
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils import timezone
from .models import Ocorrencia
from .escopo import ocorrencias_institucionais
from .serializers import OcorrenciaSerializer
from .services.protocolo_service import ProtocoloService

from django.core.exceptions import ValidationError
from Fotos.validators import validate_image_file
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from Ocorrencias.services.preenchimento_automatico_facade import (
    PreenchimentoAutomaticoFacade
)
CORES_CATEGORIA = {
    'SB': '#1E90FF', 'PV': '#FF8C00', 'IP': '#FFD700', 'LU': '#32CD32',
    'AS': '#FF69B4', 'AP': '#228B22', 'ST': '#DC143C', 'OS': '#8B4513',
}
ICONES_CATEGORIA = {
    'SB': '💧', 'PV': '🚧', 'IP': '💡', 'LU': '🗑️',
    'AS': '🐾', 'AP': '🌳', 'ST': '🚦', 'OS': '🏗️',
}


def buscar_ocorrencia_duplicada(dados, janela_segundos=10):
    """
    Evita duplicidade causada por duplo clique, reenvio do formulário
    ou duas chamadas de API muito próximas com o mesmo conteúdo.

    A validação é curta de propósito: o cidadão ainda pode registrar
    a mesma ocorrência novamente em outro momento, se fizer sentido.
    """
    descricao = (dados.get('descricao') or '').strip()
    categoria = dados.get('categoria')
    prefeitura = dados.get('prefeitura')
    latitude = dados.get('latitude')
    longitude = dados.get('longitude')

    if not descricao or not categoria or not prefeitura or latitude is None or longitude is None:
        return None

    anonima_raw = dados.get('anonima')
    if isinstance(anonima_raw, str):
        anonima = anonima_raw.strip().lower() in {'1', 'true', 'sim', 'yes', 'on'}
    else:
        anonima = bool(anonima_raw)

    limite = timezone.now() - timedelta(seconds=janela_segundos)
    qs = Ocorrencia.objects.filter(
        descricao=descricao,
        categoria=categoria,
        prefeitura=prefeitura,
        latitude=latitude,
        longitude=longitude,
        cep=dados.get('cep') or '',
        anonima=anonima,
        date_created__gte=limite,
    )

    usuario = dados.get('usuario')
    if anonima or usuario is None:
        return None
    qs = qs.filter(usuario=usuario)

    return qs.order_by('-date_created').first()


from .serializers import OcorrenciaConsultaSerializer



def _ocorrencias_autorizadas_api(usuario):
    """Escopo do endpoint de consulta; nunca aceitar perfil a partir do request."""
    qs = Ocorrencia.objects.all()
    if not usuario.is_authenticated or not usuario.is_active:
        return qs.none()

    if usuario.is_staff or usuario.is_superuser:
        return qs
    if hasattr(usuario, 'prefeitura') or hasattr(usuario, 'secretaria_vinculada'):
        return ocorrencias_institucionais(usuario)
    return qs.filter(usuario=usuario, anonima=False)

class OcorrenciaCreateList(generics.ListCreateAPIView):
    def get_queryset(self):
        return _ocorrencias_autorizadas_api(self.request.user).select_related(
            'prefeitura', 'secretaria', 'usuario'
        ).prefetch_related('fotos_da_ocorrencia')

    def get_serializer_class(self):
        if self.request.method == 'GET':
            return OcorrenciaConsultaSerializer
        return OcorrenciaSerializer

    queryset = Ocorrencia.objects.all().select_related(
        'prefeitura', 'secretaria', 'usuario'
    ).prefetch_related('fotos_da_ocorrencia')
    serializer_class   = OcorrenciaSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if 'usuario' in request.data:
            return Response(
                {'usuario': ['Este campo e definido pelo servidor.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if 'status' in request.data and str(request.data.get('status')) != 'AB':
            return Response(
                {'status': ['O status inicial deve ser Aberta (AB).']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        dados = dict(serializer.validated_data)
        if not dados.get('anonima') and request.user.is_authenticated and not dados.get('usuario'):
            dados['usuario'] = request.user

        duplicada = buscar_ocorrencia_duplicada(dados)
        if duplicada:
            return Response(
                {
                    'ok': True,
                    'duplicada': True,
                    'id': duplicada.id,
                    'mensagem': 'Ocorrência já registrada. A duplicidade foi evitada.',
                },
                status=status.HTTP_200_OK,
            )

        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        if (
            not serializer.validated_data.get('anonima')
            and self.request.user.is_authenticated
            and not serializer.validated_data.get('usuario')
        ):
            serializer.save(usuario=self.request.user)
        else:
            serializer.save()


class OcorrenciaRetrieveUpdateDestroy(generics.RetrieveAPIView):
    """Consulta restrita; alteracoes devem passar pelos servicos de negocio."""
    serializer_class = OcorrenciaConsultaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return _ocorrencias_autorizadas_api(self.request.user)


class OcorrenciasGeoJSONView(APIView):
    """GeoJSON para o mapa Leaflet — suporta filtros via query params."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _ocorrencias_autorizadas_api(request.user).select_related('prefeitura', 'secretaria')

        categoria  = request.GET.get('categoria')
        status_val = request.GET.get('status')
        prefeitura = request.GET.get('prefeitura')
        secretaria = request.GET.get('secretaria')

        if categoria:  qs = qs.filter(categoria=categoria)
        if status_val: qs = qs.filter(status=status_val)
        for campo, valor in [('prefeitura_id', prefeitura), ('secretaria_id', secretaria)]:
            if valor:
                if not valor.isascii() or not valor.isdecimal() or len(valor) > 18:
                    return Response({'erro': 'Filtro institucional inválido.'}, status=400)
                qs = qs.filter(**{campo: valor})

        features = []
        for oc in qs:
            if oc.latitude is None or oc.longitude is None:
                continue
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [float(oc.longitude), float(oc.latitude)],
                },
                'properties': {
                    'id':            oc.id,
                    'descricao':     oc.descricao,
                    'categoria':     oc.get_categoria_display(),
                    'categoria_cod': oc.categoria,
                    'status':        oc.get_status_display(),
                    'status_cod':    oc.status,
                    'prioridade':    oc.get_prioridade_display(),
                    'anonima':       oc.anonima,
                    'prefeitura':    oc.prefeitura.name if oc.prefeitura else None,
                    'secretaria':    oc.secretaria.name if oc.secretaria else None,
                    'criado_em':     oc.date_created.strftime('%d/%m/%Y %H:%M'),
                    'cor':           CORES_CATEGORIA.get(oc.categoria, '#888888'),
                    'icone':         ICONES_CATEGORIA.get(oc.categoria, '📍'),
                },
            })

        return JsonResponse({
            'type':     'FeatureCollection',
            'total':    len(features),
            'features': features,
        })


class RegistrarOcorrenciaMapaView(APIView):
    """Recebe clique no mapa, salva a ocorrência e cria o histórico inicial."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = OcorrenciaSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response({'ok': False, 'erros': serializer.errors}, status=400)
        dados = serializer.validated_data
        if not (-33.8 <= dados['latitude'] <= 5.3 and -73.9 <= dados['longitude'] <= -28.8):
            return Response({'erro': 'Coordenadas fora do território brasileiro.'}, status=400)
        usuario = None if dados.get('anonima') else request.user
        duplicada = buscar_ocorrencia_duplicada({**dados, 'usuario': usuario})
        if duplicada:
            return Response({
                'ok': True, 'duplicada': True, 'id': duplicada.id,
                'mensagem': 'Ocorrência já registrada. A duplicidade foi evitada.',
            })
        oc = serializer.save(usuario=usuario)
        return Response({
            'ok': True, 'id': oc.id, 'protocolo': oc.protocolo,
            'chave_consulta': ProtocoloService.chave_consulta(oc.protocolo),
        }, status=201)


class PreenchimentoAnonThrottle(AnonRateThrottle):
    rate = '10/min'
    scope = 'preenchimento_anonimo'


class PreenchimentoUserThrottle(UserRateThrottle):
    rate = '20/min'
    scope = 'preenchimento_usuario'


class PreenchimentoAutomaticoView(APIView):
    """Extrai a localização e, quando solicitado, sugere campos para o cadastro."""
    throttle_classes = [PreenchimentoAnonThrottle, PreenchimentoUserThrottle]

    def post(self, request):
        arquivo = request.FILES.get("foto")
        if not arquivo:
            return Response({"erro": "Imagem não enviada."}, status=400)
        try:
            validate_image_file(arquivo)
        except ValidationError as erro:
            return Response({"erro": erro.messages[0]}, status=400)

        sugerir = request.data.get("sugerir", "1") == "1"
        return Response(PreenchimentoAutomaticoFacade().processar(arquivo, sugerir=sugerir))
