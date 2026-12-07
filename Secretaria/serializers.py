from rest_framework import serializers
from django.core.exceptions import ValidationError
from core.choices import CategoriaOcorrencia
from .models import Secretaria

class SecretariaSerializer(serializers.ModelSerializer):
    categorias_adicionais = serializers.ListField(
        child=serializers.ChoiceField(choices=CategoriaOcorrencia.choices),
        required=False,
    )

    def validate(self, attrs):
        municipio = attrs.get('prefeitura', getattr(self.instance, 'prefeitura', None))
        categoria = attrs.get('categoria', getattr(self.instance, 'categoria', None))
        adicionais = attrs.get('categorias_adicionais', getattr(self.instance, 'categorias_adicionais', []))
        try:
            Secretaria.validar_categorias(getattr(municipio, 'pk', None), categoria, adicionais,
                                          getattr(self.instance, 'pk', None))
        except ValidationError as erro:
            raise serializers.ValidationError({'categorias_adicionais': erro.messages})
        return attrs

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except ValidationError as erro:
            raise serializers.ValidationError(erro.messages)

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except ValidationError as erro:
            raise serializers.ValidationError(erro.messages)

    def to_internal_value(self, data):
        usuario = self.context['request'].user
        if not (usuario.is_staff or usuario.is_superuser):
            municipio = usuario.prefeitura
            if 'usuario' in data or str(data.get('prefeitura', municipio.pk)) != str(municipio.pk):
                raise serializers.ValidationError({'prefeitura': 'Vínculo institucional inválido.'})
            data = data.copy()
            data['prefeitura'] = municipio.pk
        return super().to_internal_value(data)

    def validate_sigla(self, valor):
        if valor and (len(valor) != 3 or not valor.isascii() or not valor.isalpha()):
            raise serializers.ValidationError('Use três letras de A a Z.')
        return valor.upper() if valor else valor

    class Meta:
        model = Secretaria
        fields = '__all__'