from rest_framework import serializers

from .models import Ocorrencia, HistoricoStatus
from Fotos.models import Fotos
from .services.protocolo_service import ProtocoloService
from django.core.exceptions import ValidationError
from Fotos.validators import MAX_FOTOS_POR_OCORRENCIA, validate_image_file
from django.db import transaction
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService

class FotosSerializer(serializers.ModelSerializer):
    class Meta:
        model = Fotos
        fields = ['id', 'arquivo', 'date_send']


class HistoricoStatusSerializer(serializers.ModelSerializer):
    responsavel_nome = serializers.SerializerMethodField()

    class Meta:
        model = HistoricoStatus
        fields = ['id', 'status_anterior', 'status_novo', 'observacao',
                  'responsavel', 'responsavel_nome', 'alterado_em']
        read_only_fields = ['id', 'alterado_em']

    def get_responsavel_nome(self, obj):
        return obj.responsavel.name if obj.responsavel else None


class OcorrenciaSerializer(serializers.ModelSerializer):
    chave_consulta = serializers.SerializerMethodField()
    cep = serializers.CharField(required=True, allow_blank=False, max_length=9)
    fotos_upload = serializers.ListField(
        child=serializers.FileField(),
        write_only=True,
        required=False,
        help_text='Envie até 5 fotos nos formatos JPG, JPEG, PNG, WEBP, GIF ou JFIF.',
    )
    fotos      = FotosSerializer(source='fotos_da_ocorrencia', many=True, read_only=True)
    historico  = HistoricoStatusSerializer(many=True, read_only=True)

    class Meta:
        model = Ocorrencia
        fields = ["id", "descricao", "cep", "latitude", "longitude",
                  "status", "prioridade", "categoria", "anonima",
                  "usuario", "prefeitura", "secretaria",
                  "date_created", "date_update",
                  "fotos", "fotos_upload", "historico", "protocolo", "chave_consulta"]
        read_only_fields = ['id', 'date_created', 'date_update', 'status', 'prioridade', 'usuario', 'protocolo']

    def get_chave_consulta(self, obj):
        return ProtocoloService.chave_consulta(obj.protocolo) if obj.protocolo and not obj.anonima else None

    def validate_cep(self, valor):
        from core.cep_ocorrencia import validar_cep_ocorrencia
        try:
            return validar_cep_ocorrencia(valor)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_latitude(self, latitude):
        if not -90 <= latitude <= 90:
            raise serializers.ValidationError("Latitude fora do intervalo.")
        return latitude

    def validate_longitude(self, longitude):
        if not -180 <= longitude <= 180:
            raise serializers.ValidationError("Longitude fora do intervalo.")
        return longitude

    def validate(self, dados):
        prefeitura = dados.get('prefeitura', getattr(self.instance, 'prefeitura', None))
        categoria = dados.get('categoria', getattr(self.instance, 'categoria', None))
        secretaria = dados.get('secretaria', getattr(self.instance, 'secretaria', None))
        if secretaria and (secretaria.prefeitura_id != prefeitura.pk or categoria not in secretaria.categorias_atendidas):
            raise serializers.ValidationError({'secretaria': 'Secretaria fora da prefeitura ou categoria informada.'})

        request = self.context.get('request')
        if request and request.user.is_authenticated and dados.get('anonima'):
            raise serializers.ValidationError({'anonima': 'Usuários autenticados devem registrar ocorrências identificadas.'})
        if request and not (request.user.is_staff or request.user.is_superuser):
            municipio = getattr(request.user, 'prefeitura', None)
            unidade = getattr(request.user, 'secretaria_vinculada', None)
            if municipio and municipio.pk != prefeitura.pk:
                raise serializers.ValidationError({'prefeitura': 'Prefeitura fora do seu escopo.'})
            if unidade:
                if (unidade.prefeitura_id != prefeitura.pk or categoria not in unidade.categorias_atendidas
                        or (secretaria and secretaria.pk != unidade.pk)):
                    raise serializers.ValidationError({'secretaria': 'Ocorrência fora do escopo da sua secretaria.'})
                dados['secretaria'] = unidade
        return dados

    def validate_fotos_upload(self, arquivos):
        if len(arquivos) > MAX_FOTOS_POR_OCORRENCIA:
            raise serializers.ValidationError(
                f'Máximo de {MAX_FOTOS_POR_OCORRENCIA} fotos por ocorrência.'
            )

        for arquivo in arquivos:
            try:
                validate_image_file(arquivo)
            except ValidationError as exc:
                raise serializers.ValidationError(exc.messages)

        return arquivos

    def create(self, validated_data):
        fotos_data = validated_data.pop('fotos_upload', [])

        if validated_data.get('anonima'):
            validated_data['usuario'] = None
        if not validated_data.get('secretaria'):
            validated_data['secretaria'] = CadastroOcorrenciaService.secretaria_responsavel(
                validated_data['prefeitura'], validated_data['categoria'],
            )

        with transaction.atomic():
            ocorrencia = Ocorrencia.objects.create(**validated_data)

            CadastroOcorrenciaService.registrar(ocorrencia)

            for imagem in fotos_data:
                Fotos.objects.create(
                    ocorrencia=ocorrencia,
                    arquivo=imagem
                )

        return ocorrencia

    def update(self, instance, validated_data):
        fotos_data = validated_data.pop('fotos_upload', [])
        if fotos_data:
            total = instance.fotos_da_ocorrencia.count() + len(fotos_data)
            if total > MAX_FOTOS_POR_OCORRENCIA:
                raise serializers.ValidationError(
                    f'Adicionar essas fotos excederia o limite de {MAX_FOTOS_POR_OCORRENCIA}.'
                )

        instance = super().update(instance, validated_data)
        for imagem in fotos_data:
            Fotos.objects.create(ocorrencia=instance, arquivo=imagem)
        return instance

class OcorrenciaConsultaSerializer(serializers.ModelSerializer):
    """Leitura de ocorrencias autorizadas, sem dados do historico interno."""

    protocolo = serializers.SerializerMethodField()

    def get_protocolo(self, obj):
        return None if obj.anonima else obj.protocolo

    class Meta:
        model = Ocorrencia
        fields = [
            'id', 'protocolo', 'descricao', 'cep', 'latitude', 'longitude',
            'status', 'prioridade', 'categoria', 'date_created', 'date_update',
        ]
        read_only_fields = fields
