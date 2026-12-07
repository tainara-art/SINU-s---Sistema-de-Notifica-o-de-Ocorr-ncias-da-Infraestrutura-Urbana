from django.db import models, transaction
from django.core.exceptions import ValidationError
from phonenumber_field.modelfields import PhoneNumberField
from localflavor.br.models import BRPostalCodeField
from core.choices import CategoriaOcorrencia as CategoriaSecretaria

class Secretaria(models.Model):
    name       = models.CharField(max_length=100)
    email      = models.EmailField(max_length=100, unique=True)
    phone      = PhoneNumberField(region='BR')
    cep        = BRPostalCodeField()
    usuario    = models.OneToOneField(
        'Usuario.Usuario',
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='secretaria_vinculada'
    )
    # Sigla utilizada na identificação dos protocolos.
    # Exemplo: OBR = Secretaria de Obras.
    sigla = models.CharField(
    max_length=3,
    null=True,
    blank=True
    )
    categoria  = models.CharField(
        max_length=2,
        choices=CategoriaSecretaria.choices,
        null=True, blank=True
    )
    prefeitura = models.ForeignKey(
        'Prefeitura.Prefeitura',
        on_delete=models.CASCADE,
        related_name='secretarias'
    )

    class Meta:
        unique_together = [['prefeitura', 'categoria']]  # RN03

    categorias_adicionais = models.JSONField(default=list, blank=True)

    @property
    def categorias_atendidas(self):
        return tuple(dict.fromkeys(([self.categoria] if self.categoria else []) + list(self.categorias_adicionais or [])))

    def get_categorias_display(self):
        rotulos = dict(CategoriaSecretaria.choices)
        return ', '.join(rotulos.get(c, c) for c in self.categorias_atendidas)

    @classmethod
    def validar_categorias(cls, prefeitura_id, categoria, adicionais, pk=None):
        if not isinstance(adicionais, list) or any(
            not isinstance(c, str) or c not in CategoriaSecretaria.values for c in adicionais
        ):
            raise ValidationError('Informe apenas categorias complementares válidas.')
        if len(set(adicionais)) != len(adicionais) or categoria in adicionais:
            raise ValidationError('Não repita a categoria principal ou categorias complementares.')
        if categoria and categoria not in CategoriaSecretaria.values:
            raise ValidationError('Categoria principal inválida.')
        categorias = set(adicionais)
        if categoria:
            categorias.add(categoria)
        if prefeitura_id and categorias:
            for outra in cls.objects.filter(prefeitura_id=prefeitura_id).exclude(pk=pk):
                if categorias.intersection(outra.categorias_atendidas):
                    raise ValidationError('Já existe secretaria responsável por uma das categorias neste município.')

    def clean(self):
        super().clean()
        self.validar_categorias(self.prefeitura_id, self.categoria, self.categorias_adicionais, self.pk)

    @transaction.atomic
    def save(self, *args, **kwargs):
        # Serializa alterações de responsabilidade no mesmo município.
        # A categoria principal e a restrição legada permanecem intactas.
        campos = kwargs.get('update_fields')
        if campos is not None and not set(campos).intersection(
            {'categoria', 'categorias_adicionais', 'prefeitura', 'prefeitura_id'}
        ):
            return super().save(*args, **kwargs)
        from Prefeitura.models import Prefeitura
        ids = {self.prefeitura_id}
        if self.pk:
            ids.add(type(self).objects.filter(pk=self.pk).values_list('prefeitura_id', flat=True).first())
        list(Prefeitura.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
        municipio, categoria, adicionais = self.prefeitura_id, self.categoria, self.categorias_adicionais
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values('prefeitura_id', 'categoria', 'categorias_adicionais').first()
            if anterior:
                if anterior['prefeitura_id'] not in ids:
                    raise ValidationError('A secretaria foi alterada por outra operação. Recarregue o cadastro.')
                if campos is not None:
                    if not {'prefeitura', 'prefeitura_id'}.intersection(campos):
                        municipio = anterior['prefeitura_id']
                    if 'categoria' not in campos:
                        categoria = anterior['categoria']
                    if 'categorias_adicionais' not in campos:
                        adicionais = anterior['categorias_adicionais']
        self.validar_categorias(municipio, categoria, adicionais, self.pk)
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name
