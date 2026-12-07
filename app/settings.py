"""
Django settings for PI_SINUS_MERGED
Backend (API REST) + Frontend (Django Templates) unificados.
"""

from pathlib import Path
import os

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

def carregar_configuracao_local(arquivo):
    if arquivo.is_file():
        for numero, linha in enumerate(arquivo.read_text(encoding='utf-8-sig').splitlines(), 1):
            linha = linha.strip()
            if not linha or linha.startswith('#'):
                continue
            chave, separador, valor = linha.partition('=')
            chave = chave.strip()
            if not separador or not chave.isidentifier():
                raise ImproperlyConfigured(f'Formato inválido em .env, linha {numero}.')
            valor = valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ('"', "'"):
                valor = valor[1:-1]
            os.environ.setdefault(chave, valor)


carregar_configuracao_local(BASE_DIR / '.env')
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('Configure a variável DJANGO_SECRET_KEY.')

DEBUG = os.getenv('DJANGO_DEBUG', '0').lower() in ('1', 'true', 'sim')
ALLOWED_HOSTS = [host.strip() for host in os.getenv(
    'DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1]'
).split(',') if host.strip()]

SINUS_SLA_HORAS = {}
for nivel, horas in {'B': 168, 'M': 72, 'A': 24, 'U': 8}.items():
    try:
        valor = int(os.getenv(f'SINUS_SLA_HORAS_{nivel}', horas))
        if not 1 <= valor <= 87600:
            raise ValueError
    except ValueError as exc:
        raise ImproperlyConfigured(f'Prazo inválido para prioridade {nivel}.') from exc
    SINUS_SLA_HORAS[nivel] = valor

AUTH_USER_MODEL = 'Usuario.Usuario'

# ---------------------------------------------------------------------------
# Apps
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Terceiros
    'rest_framework',
    'rest_framework.authtoken',
    'rest_framework_simplejwt',
    'localflavor',
    'phonenumber_field',

    # ── Backend (API) ──────────────────────────────────────────────────────
    'core',           # choices globais (CategoriaOcorrencia)
    'authentication', # config de autenticação JWT
    'Usuario',
    'Prefeitura',
    'Secretaria',
    'Ocorrencias',
    'Fotos',
    'Administracao',

    # ── Frontend (Templates Django) ────────────────────────────────────────
    'frontend',
]

# ---------------------------------------------------------------------------
# REST Framework / JWT
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'authentication.primeiro_acesso.JwtInstitucional',
        # TokenAuthentication mantida porque /api/login/ retorna token DRF.
        'authentication.primeiro_acesso.TokenInstitucional',
        # Session auth mantida para o frontend Django Templates.
        'authentication.primeiro_acesso.SessaoInstitucional',
    ),
}

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'authentication.primeiro_acesso.PrimeiroAcessoMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'app.urls'

# ---------------------------------------------------------------------------
# Templates — busca em todos os apps (APP_DIRS=True)
# ---------------------------------------------------------------------------

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'app.wsgi.application'

# ---------------------------------------------------------------------------
# Banco de dados
# ---------------------------------------------------------------------------

def database_from_environment():
    required = ('POSTGRES_DB', 'POSTGRES_USER', 'POSTGRES_PASSWORD')
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise ImproperlyConfigured(f"Configure as variáveis PostgreSQL: {', '.join(missing)}")

    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ['POSTGRES_DB'],
        'USER': os.environ['POSTGRES_USER'],
        'PASSWORD': os.environ['POSTGRES_PASSWORD'],
        'HOST': os.getenv('POSTGRES_HOST', 'localhost'),
        'PORT': os.getenv('POSTGRES_PORT', '5433'),
    }


DATABASES = {'default': database_from_environment()}

# ---------------------------------------------------------------------------
# Validadores de senha
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# ---------------------------------------------------------------------------
# Internacionalização
# ---------------------------------------------------------------------------

LANGUAGE_CODE = 'pt-br'
TIME_ZONE     = 'America/Sao_Paulo'
USE_I18N      = True
USE_TZ        = True

# ---------------------------------------------------------------------------
# Arquivos estáticos e de mídia
# ---------------------------------------------------------------------------

STATIC_URL  = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_ROOT = BASE_DIR / 'media'
if DATABASES['default']['NAME'] == 'sinus_producao':
    MEDIA_ROOT = MEDIA_ROOT / 'operacional'
MEDIA_URL  = '/media/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# Redirecionamentos do frontend (sessão Django)
# ---------------------------------------------------------------------------

LOGIN_URL           = 'frontend:login'
LOGIN_REDIRECT_URL  = 'frontend:dashboard'
LOGOUT_REDIRECT_URL = 'frontend:landing'
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

#Isso é para a API com o gemini funcionar
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.1-flash-lite"
)
