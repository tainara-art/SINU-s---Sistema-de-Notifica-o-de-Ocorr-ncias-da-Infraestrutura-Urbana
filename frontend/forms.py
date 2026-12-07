# frontend/forms.py
from django import forms
from django.db import transaction
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.utils.crypto import get_random_string

from Usuario.models     import Usuario
from Prefeitura.models  import Prefeitura
from Secretaria.models  import Secretaria
from Ocorrencias.models import Ocorrencia, PrioridadeOcorrencia, StatusOcorrencia
from Fotos.models       import Fotos
from Fotos.validators   import MAX_FOTOS_POR_OCORRENCIA, validate_image_file
from core.choices       import CategoriaOcorrencia


# ---------------------------------------------------------------------------
# Mixin Bootstrap
# ---------------------------------------------------------------------------

class BaseStyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            current = field.widget.attrs.get('class', '')
            field.widget.attrs['class'] = f'{current} form-control'.strip()


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

class LoginForm(forms.Form):
    email = forms.EmailField(
        label='E-mail',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'voce@email.com'}),
    )
    password = forms.CharField(
        label='Senha',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Sua senha'}),
    )

    def clean(self):
        cleaned_data = super().clean()
        email    = cleaned_data.get('email')
        password = cleaned_data.get('password')
        if not (email and password):
            return cleaned_data

        try:
            usuario_db = Usuario.objects.get(email=email)
            if not usuario_db.is_active:
                if Prefeitura.objects.filter(usuario=usuario_db).exists():
                    raise forms.ValidationError('Prefeitura não encontrada. O acesso foi removido.')
                elif Secretaria.objects.filter(usuario=usuario_db).exists():
                    raise forms.ValidationError('Secretaria não encontrada. O acesso foi removido.')
                else:
                    raise forms.ValidationError('Esta conta foi desativada.')
        except Usuario.DoesNotExist:
            raise forms.ValidationError('E-mail ou senha inválidos.')

        user = authenticate(username=email, password=password)
        if not user:
            raise forms.ValidationError('E-mail ou senha inválidos.')

        cleaned_data['user'] = user
        return cleaned_data


# ---------------------------------------------------------------------------
# Alterar senha
# ---------------------------------------------------------------------------

class AlterarSenhaForm(forms.Form):
    nova_senha = forms.CharField(
        label='Nova senha',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Mínimo 8 caracteres', 'autofocus': True}),
        min_length=8, validators=[validate_password],
    )
    confirmar_senha = forms.CharField(
        label='Confirmar nova senha',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Repita a nova senha'}),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('nova_senha') != cleaned.get('confirmar_senha'):
            self.add_error('confirmar_senha', 'As senhas não conferem.')
        return cleaned


# ---------------------------------------------------------------------------
# Cadastro de cidadão
# ---------------------------------------------------------------------------

class UsuarioCadastroForm(BaseStyledForm):
    password         = forms.CharField(label='Senha', validators=[validate_password],           widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    password_confirm = forms.CharField(label='Confirmar senha', widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    class Meta:
        model  = Usuario
        fields = ['name', 'email', 'phone', 'cep']
        labels = {'name': 'Nome completo', 'email': 'E-mail', 'phone': 'Telefone', 'cep': 'CEP'}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') != cleaned.get('password_confirm'):
            self.add_error('password_confirm', 'As senhas não conferem.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        user.tipo_usuario = 'USUARIO'
        if commit:
            user.save()
        return user


# ---------------------------------------------------------------------------
# Upload múltiplo de imagens
# ---------------------------------------------------------------------------

class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            if self.required:
                raise forms.ValidationError(self.error_messages['required'], code='required')
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        if len(data) > MAX_FOTOS_POR_OCORRENCIA:
            raise forms.ValidationError(f'Envie no máximo {MAX_FOTOS_POR_OCORRENCIA} fotos.')
        for item in data:
            validate_image_file(item)
        return [super(MultipleImageField, self).clean(item, initial) for item in data]


# ---------------------------------------------------------------------------
# Ocorrência — BUG 3 CORRIGIDO: 'fotos' removido de Meta.fields
# ---------------------------------------------------------------------------

class OcorrenciaForm(BaseStyledForm):
    # Campo extra — NÃO vai em Meta.fields pois não é coluna do model
    fotos = MultipleImageField(
        label='Fotos da ocorrência',
        required=True,
        help_text=f'Envie até {MAX_FOTOS_POR_OCORRENCIA} fotos de até 10 MB cada (JPG, JPEG, PNG, WEBP, GIF, JFIF).',
        widget=MultipleFileInput(attrs={
            'accept': '.jpg,.jpeg,.png,.webp,.gif,.jfif',
            'multiple': True,
        }),
    )

    confirmar_localizacao = forms.BooleanField(label="Confirmo as coordenadas da ocorrência")

    class Meta:
        model  = Ocorrencia
        # 'fotos' não está aqui — é campo extra acima
        fields = ['descricao', 'categoria', 'prefeitura', 'cep', 'latitude', 'longitude']
        labels = {
            'descricao':  'Descrição',
            'categoria':  'Categoria',
            'prefeitura': 'Prefeitura (cidade)',
            'cep':        'CEP do local',
            'latitude':   'Latitude',
            'longitude':  'Longitude',
        }
        widgets = {
            'descricao': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Descreva o problema com detalhes...'}),
            'cep': forms.TextInput(attrs={'class': 'js-map-cep', 'placeholder': '00000-000'}),
            'latitude': forms.NumberInput(attrs={'step': '0.000001', 'min': -90, 'max': 90}),
            'longitude': forms.NumberInput(attrs={'step': '0.000001', 'min': -180, 'max': 180}),
        }

    def __init__(self, *args, anonimo=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(['fotos', 'descricao', 'categoria', 'prefeitura', 'cep',
                           'latitude', 'longitude', 'confirmar_localizacao'])
        self.fields['cep'].required = True
        self.fields['cep'].widget.attrs.update({'inputmode': 'numeric', 'maxlength': '9', 'autocomplete': 'postal-code'})

    def clean_cep(self):
        from core.cep_ocorrencia import validar_cep_ocorrencia
        return validar_cep_ocorrencia(self.cleaned_data['cep'])

    def clean_latitude(self):
        latitude = self.cleaned_data['latitude']
        if not -90 <= latitude <= 90:
            raise forms.ValidationError('Informe uma latitude entre -90 e 90.')
        return latitude

    def clean_longitude(self):
        longitude = self.cleaned_data['longitude']
        if not -180 <= longitude <= 180:
            raise forms.ValidationError('Informe uma longitude entre -180 e 180.')
        return longitude

    def save_fotos(self, ocorrencia):
        for foto in self.cleaned_data.get('fotos') or []:
            Fotos.objects.create(ocorrencia=ocorrencia, arquivo=foto)


# ---------------------------------------------------------------------------
# Helper — BUG 4 CORRIGIDO: parâmetro tipo= agora funciona corretamente
# ---------------------------------------------------------------------------

def _criar_usuario_automatico(name, email, phone='+5511000000000', cep='01310100', tipo='USUARIO'):
    """Cria um Usuario com senha temporária. Retorna (usuario, senha_temporaria)."""
    senha = get_random_string(12)
    user  = Usuario(
        email=email,
        name=name,
        phone=phone,
        cep=cep,
        tipo_usuario=tipo,          # usa o tipo passado, sem sobrescrever depois
        must_change_password=True,
    )
    user.set_password(senha)
    user.save()
    return user, senha


# ---------------------------------------------------------------------------
# Prefeitura
# ---------------------------------------------------------------------------

class PrefeituraForm(BaseStyledForm):
    class Meta:
        model  = Prefeitura
        fields = ['name', 'company_name', 'trade_name', 'cnpj', 'email', 'cep']
        labels = {
            'name':         'Nome da prefeitura',
            'company_name': 'Razão social',
            'trade_name':   'Nome fantasia',
            'cnpj':         'CNPJ',
            'email':        'E-mail institucional',
            'cep':          'CEP',
        }

    def clean_email(self):
        email = self.cleaned_data['email']
        if not self.instance.usuario_id and Usuario.objects.filter(email=email).exists():
            raise forms.ValidationError('O e-mail já está associado a uma conta.')
        return email

    @transaction.atomic
    def save(self, commit=True):
        prefeitura = super().save(commit=False)
        self._senha_temporaria = None
        if not prefeitura.usuario_id and not Usuario.objects.filter(email=prefeitura.email).exists():
            user, senha = _criar_usuario_automatico(
                name=prefeitura.name,
                email=prefeitura.email,
                cep=str(prefeitura.cep),
                tipo='PREFEITURA',
            )
            prefeitura.usuario     = user
            self._senha_temporaria = senha
        if commit:
            prefeitura.save()
        return prefeitura


# ---------------------------------------------------------------------------
# Secretaria
# ---------------------------------------------------------------------------

class SecretariaForm(BaseStyledForm):
    categorias_adicionais = forms.MultipleChoiceField(
        choices=CategoriaOcorrencia.choices, required=False,
        label='Categorias complementares',
        widget=forms.SelectMultiple(attrs={'size': 5}),
        help_text='Selecione as categorias extras com Ctrl ou Cmd. Não repita a principal.',
    )
    categoria = forms.ChoiceField(
        choices=[('', '— Selecione uma categoria —')] + list(CategoriaOcorrencia.choices),
        label='Categoria principal',
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    def __init__(self, *args, prefeitura=None, **kwargs):
        super().__init__(*args, **kwargs)
        if prefeitura is not None:
            self.fields.pop('prefeitura', None)
            self.instance.prefeitura = prefeitura

    class Meta:
        model  = Secretaria
        fields = ['name', 'email', 'phone', 'cep', 'categoria', 'categorias_adicionais', 'prefeitura']
        labels = {
            'name':       'Nome da secretaria',
            'email':      'E-mail institucional',
            'phone':      'Telefone',
            'cep':        'CEP',
            'prefeitura': 'Prefeitura vinculada',
        }

    def clean(self):
        dados = super().clean()
        municipio = dados.get('prefeitura') or getattr(self.instance, 'prefeitura', None)
        if municipio and dados.get('categoria') and Secretaria.objects.filter(
            prefeitura=municipio, categoria=dados['categoria']
        ).exclude(pk=self.instance.pk).exists():
            self.add_error('categoria', 'Já existe secretaria para esta categoria no município.')
        if not self.instance.usuario_id and Usuario.objects.filter(email=dados.get('email')).exists():
            self.add_error('email', 'O e-mail já está associado a uma conta.')
        return dados

    @transaction.atomic
    def save(self, commit=True):
        secretaria = super().save(commit=False)
        self._senha_temporaria = None
        if not secretaria.usuario_id and not Usuario.objects.filter(email=secretaria.email).exists():
            user, senha = _criar_usuario_automatico(
                name=secretaria.name,
                email=secretaria.email,
                phone=str(secretaria.phone),
                cep=str(secretaria.cep),
                tipo='SECRETARIA',
            )
            secretaria.usuario     = user
            self._senha_temporaria = senha
        if commit:
            secretaria.save()
        return secretaria

class AvaliacaoForm(forms.Form):
    estrelas = forms.TypedChoiceField(label='Nota', coerce=int, choices=[
        (n, '★' * n) for n in range(1, 6)
    ])
    comentario = forms.CharField(label='Comentário (opcional)', required=False, max_length=500,
                                 widget=forms.Textarea(attrs={'rows': 2}))


class OcorrenciaFiltroForm(forms.Form):
    categoria = forms.ChoiceField(required=False, choices=[('', 'Todas'), *CategoriaOcorrencia.choices])
    status = forms.ChoiceField(required=False, choices=[('', 'Todos'), *StatusOcorrencia.choices])
    prioridade = forms.ChoiceField(required=False, choices=[('', 'Todas'), *PrioridadeOcorrencia.choices])
    inicio = forms.DateField(label='De', required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    fim = forms.DateField(label='Até', required=False, widget=forms.DateInput(attrs={'type': 'date'}))

    def clean(self):
        dados = super().clean()
        if dados.get('inicio') and dados.get('fim') and dados['inicio'] > dados['fim']:
            self.add_error('fim', 'A data final deve ser igual ou posterior à data inicial.')
        return dados

    def aplicar(self, ocorrencias):
        campos = {
            'categoria': 'categoria', 'status': 'status', 'prioridade': 'prioridade',
            'inicio': 'date_created__date__gte', 'fim': 'date_created__date__lte',
        }
        return ocorrencias.filter(**{
            destino: self.cleaned_data[origem]
            for origem, destino in campos.items() if self.cleaned_data.get(origem)
        })
