# frontend/views.py
#
# Views Django (sessão/templates) do SINUS.
# Adaptado para usar CategoriaOcorrencia (choices) em vez do model Categoria.

from datetime import timedelta
from functools import wraps
from django.db import transaction, IntegrityError
from Ocorrencias.services import gestao
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.views.decorators.cache import never_cache

from core.choices       import CategoriaOcorrencia
from Ocorrencias.models import Ocorrencia, RegistroProtocolo, StatusOcorrencia
from Prefeitura.models  import Prefeitura
from Prefeitura.services import excluir_prefeitura
from django.db.models.deletion import RestrictedError
from Secretaria.models  import Secretaria
from Secretaria.gestao import excluir_secretaria, secretarias_gerenciaveis
from django.db.models.deletion import ProtectedError

from Ocorrencias.services.protocolo_service import ProtocoloService
from .forms import (
    AvaliacaoForm,
    OcorrenciaFiltroForm,
    AlterarSenhaForm,
    LoginForm,
    OcorrenciaForm,
    PrefeituraForm,
    SecretariaForm,
    UsuarioCadastroForm,
)
from django.core.exceptions import PermissionDenied, ValidationError
from Administracao.services import (
    atualizar_status, historico_transferencias_secretaria, transferencias_recebidas,
)
from Administracao.models import Transferencia
from Ocorrencias.escopo import ocorrencias_institucionais


# ---------------------------------------------------------------------------
# Helper: detectar perfil do usuário logado
# ---------------------------------------------------------------------------

def _perfil(user):
    """Retorna 'admin', 'prefeitura', 'secretaria' ou 'usuario'."""
    if user.is_staff or user.is_superuser:
        return 'admin'
    if hasattr(user, 'prefeitura'):
        return 'prefeitura'
    if hasattr(user, 'secretaria_vinculada'):
        return 'secretaria'
    return 'usuario'


def _admin_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if _perfil(request.user) != 'admin':
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped



def _ocorrencias_mapa_payload(ocorrencias):
    """Monta dados seguros para exibição das ocorrências nos mapas dos painéis."""
    pontos = []
    for oc in ocorrencias:
        if oc.latitude is None or oc.longitude is None:
            continue
        try:
            lat = float(oc.latitude)
            lng = float(oc.longitude)
        except (TypeError, ValueError):
            continue
        pontos.append({
            'id': oc.id,
            'descricao': oc.descricao or '',
            'categoria': oc.categoria or '',
            'categoria_label': oc.get_categoria_display(),
            'status': oc.status or '',
            'status_label': oc.get_status_display(),
            'prefeitura': str(oc.prefeitura) if getattr(oc, 'prefeitura_id', None) else '',
            'secretaria': str(oc.secretaria) if getattr(oc, 'secretaria_id', None) else '',
            'cep': oc.cep or '',
            'data': oc.date_created.strftime('%d/%m/%Y') if oc.date_created else '',
            'latitude': lat,
            'longitude': lng,
        })
    return pontos

def _salvar_ocorrencia_frontend(request, form, ocorrencia):
    with transaction.atomic():
        ocorrencia.save()
        CadastroOcorrenciaService.registrar(ocorrencia)
        form.save_fotos(ocorrencia)
    if ocorrencia.anonima:
        return
    chave = ProtocoloService.chave_consulta(ocorrencia.protocolo)
    messages.success(
        request,
        f'Ocorrência registrada! Protocolo: {ocorrencia.protocolo}. '
        f'Chave de consulta: {chave}. Guarde os dois códigos.'
    )


def _ocorrencia_duplicada(ocorrencia, janela_segundos=10):
    """Impede duplicidade por duplo clique ou refresh/reenvio do POST."""
    if ocorrencia.anonima or ocorrencia.usuario_id is None:
        return False
    limite = timezone.now() - timedelta(seconds=janela_segundos)
    qs = Ocorrencia.objects.filter(
        descricao=(ocorrencia.descricao or '').strip(),
        categoria=ocorrencia.categoria,
        prefeitura=ocorrencia.prefeitura,
        cep=ocorrencia.cep or '',
        latitude=ocorrencia.latitude,
        longitude=ocorrencia.longitude,
        anonima=ocorrencia.anonima,
        date_created__gte=limite,
    )
    return qs.filter(usuario=ocorrencia.usuario).exists()


# ---------------------------------------------------------------------------
# Páginas públicas
# ---------------------------------------------------------------------------

def landing_page(request):
    stats = {
        'prefeituras': Prefeitura.objects.count(),
        'secretarias': Secretaria.objects.count(),
        'ocorrencias': Ocorrencia.objects.count(),
        'categorias':  len(CategoriaOcorrencia.choices),
    }
    return render(request, 'frontend/landing.html', {'stats': stats})


@require_http_methods(['GET', 'POST'])
def login_view(request):
    form = LoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user   = form.cleaned_data['user']
        perfil = _perfil(user)
        login(request, user)
        if perfil in ('prefeitura', 'secretaria') and getattr(user, 'must_change_password', False):
            messages.warning(request, 'Por segurança, você precisa criar uma nova senha antes de continuar.')
            return redirect('frontend:alterar_senha')
        messages.success(request, 'Login realizado com sucesso.')
        return redirect('frontend:dashboard')
    return render(request, 'frontend/login.html', {
        'form':       form,
        'titulo':     'Bem-vindo de volta',
        'subtitulo':  'Acesse sua conta',
        'botao':      'Entrar',
        'extra_url':  'frontend:cadastro_usuario',
        'extra_link': 'Não tem conta? Cadastre-se',
    })


def logout_view(request):
    logout(request)
    messages.info(request, 'Você saiu do sistema.')
    return redirect('frontend:landing')


@require_http_methods(['GET', 'POST'])
def cadastro_usuario_view(request):
    form = UsuarioCadastroForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Usuário cadastrado com sucesso. Faça login para continuar.')
        return redirect('frontend:login')
    return render(request, 'frontend/cadastro_usuario.html', {
        'form':       form,
        'titulo':     'Criar sua conta',
        'subtitulo':  'Cadastro de cidadão',
        'botao':      'Cadastrar',
        'extra_url':  'frontend:login',
        'extra_link': 'Já tem conta? Faça login',
    })


@never_cache
@require_http_methods(['GET', 'POST'])
def ocorrencia_anonima_view(request):
    if request.user.is_authenticated:
        return redirect('frontend:dashboard')
    form    = OcorrenciaForm(request.POST or None, request.FILES or None, anonimo=True)
    enviado = request.method == 'GET' and request.session.pop('ocorrencia_anonima_enviada', False)
    if request.method == 'POST' and form.is_valid():
        oc          = form.save(commit=False)
        oc.anonima  = True
        oc.usuario  = None

        oc.secretaria = CadastroOcorrenciaService.secretaria_responsavel(oc.prefeitura, oc.categoria)

        _salvar_ocorrencia_frontend(request, form, oc)


        request.session['ocorrencia_anonima_enviada'] = True
        return redirect('frontend:ocorrencia_anonima')

    return render(request, 'frontend/ocorrencia_anonima.html', {'form': form, 'enviado': enviado})


# ---------------------------------------------------------------------------
# Dashboard — roteador de perfil
# ---------------------------------------------------------------------------

@never_cache
@login_required
def dashboard_view(request):
    perfil = _perfil(request.user)
    if request.method == 'POST' and 'cadastro_institucional' in request.POST:
        if perfil != 'admin' or not request.user.is_active or request.user.must_change_password:
            raise PermissionDenied
        return _dashboard_admin(request)
    if perfil in ('prefeitura', 'secretaria') and request.user.must_change_password:
        return redirect('frontend:alterar_senha')
    if perfil == 'admin':
        return _dashboard_admin(request)
    if perfil == 'prefeitura':
        return _dashboard_prefeitura(request)
    if perfil == 'secretaria':
        return _dashboard_secretaria(request)
    return _dashboard_usuario(request)


# ---------------------------------------------------------------------------
# Dashboard Admin
# ---------------------------------------------------------------------------

def _dashboard_admin(request):
    # Reutiliza os mesmos formulários e validações dos cadastros existentes.
    tipo = request.POST.get('cadastro_institucional') if request.method == 'POST' else None
    if tipo is not None and tipo not in ('prefeitura', 'secretaria'):
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest('Tipo de cadastro inválido.')
    form_pref = PrefeituraForm(request.POST if tipo == 'prefeitura' else None, prefix='pref')
    form_sec = SecretariaForm(request.POST if tipo == 'secretaria' else None, prefix='sec')
    form = {'prefeitura': form_pref, 'secretaria': form_sec}.get(tipo)
    credencial = None
    if form is not None and form.is_valid():
        try:
            with transaction.atomic():
                instituicao = form.save()
                if not instituicao.usuario_id or not form._senha_temporaria:
                    raise ValidationError('Não foi possível criar uma conta institucional exclusiva.')
                credencial = {'email': instituicao.usuario.email, 'senha': form._senha_temporaria}
        except (ValidationError, IntegrityError):
            form.add_error(None, 'Não foi possível cadastrar. Confira os dados, e-mail e categorias já utilizados.')
        else:
            form_pref = PrefeituraForm(prefix='pref')
            form_sec = SecretariaForm(prefix='sec')
            tipo = None
    STATUS_CHOICES = StatusOcorrencia.choices

    ocorrencias = Ocorrencia.objects.select_related('prefeitura', 'secretaria').order_by('-date_created')

    status_filtro = request.GET.get('status')
    pref_filtro   = request.GET.get('prefeitura')
    if status_filtro:
        ocorrencias = ocorrencias.filter(status=status_filtro)
    if pref_filtro:
        if pref_filtro.isascii() and pref_filtro.isdecimal() and len(pref_filtro) <= 18:
            ocorrencias = ocorrencias.filter(prefeitura_id=pref_filtro)
        else:
            ocorrencias = ocorrencias.none()

    context = {
        'perfil':         'admin',
        'form_cadastro_prefeitura': form_pref,
        'form_cadastro_secretaria': form_sec,
        'cadastro_modal_aberto': tipo,
        'credencial_institucional': credencial,
        'ocorrencias':    ocorrencias[:100],
        'total':          Ocorrencia.objects.count(),
        'abertas':        Ocorrencia.objects.filter(status='AB').count(),
        'em_andamento':   Ocorrencia.objects.filter(status__in=['EA', 'AT']).count(),
        'finalizadas':    Ocorrencia.objects.filter(status='RE').count(),
        'prefeituras':    Prefeitura.objects.all(),
        'status_choices': STATUS_CHOICES,
        'status_filtro':  status_filtro,
        'pref_filtro':    pref_filtro,
    }
    return render(request, 'frontend/dashboard_admin.html', context)


# ---------------------------------------------------------------------------
# Dashboard Cidadão
# ---------------------------------------------------------------------------

def _dashboard_usuario(request):
    user = request.user
    form = OcorrenciaForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        oc = form.save(commit=False)
        oc.anonima = False
        oc.usuario = user

        oc.secretaria = CadastroOcorrenciaService.secretaria_responsavel(oc.prefeitura, oc.categoria)

        if _ocorrencia_duplicada(oc):
            messages.warning(request, 'Essa ocorrência já foi registrada. A duplicidade foi evitada.')
        else:
            _salvar_ocorrencia_frontend(request, form, oc)

        return redirect('frontend:dashboard')

    minhas = Ocorrencia.objects.filter(usuario=user, anonima=False).select_related(
        'prefeitura', 'secretaria'
    ).order_by('-date_created')

    context = {
        'perfil':            'usuario',
        'form':              form,
        'minhas_ocorrencias': minhas,
        'ocorrencias_mapa':  _ocorrencias_mapa_payload(minhas.filter(status='AB')),
        'total':             minhas.count(),
        'abertas':           minhas.filter(status='AB').count(),
        'em_andamento':      minhas.filter(status__in=['EA', 'AT']).count(),
        'finalizadas':       minhas.filter(status='RE').count(),
    }
    return render(request, 'frontend/dashboard_usuario.html', context)


# ---------------------------------------------------------------------------
# Dashboard Prefeitura
# ---------------------------------------------------------------------------

def _paginacao_ocorrencias(request, ocorrencias):
    filtros = request.GET.copy()
    filtros.pop('pagina', None)
    pagina = Paginator(ocorrencias, 50).get_page(request.GET.get('pagina'))
    return {'ocorrencias': pagina, 'pagina': pagina, 'filtros_paginacao': filtros.urlencode()}


def _filtros_dashboard(request, ocorrencias):
    # Applies only to the queryset already restricted to the logged-in institution.
    dados = request.GET.copy()
    dados['inicio'] = request.GET.get('data_inicio', '')
    dados['fim'] = request.GET.get('data_fim', '')
    filtros = OcorrenciaFiltroForm(dados)
    if filtros.is_valid():
        ocorrencias = filtros.aplicar(ocorrencias)
    else:
        messages.error(request, 'Confira os filtros e o intervalo de datas.')
        return ocorrencias.none()
    codigo = request.GET.get('codigo', '').strip().lstrip('#')
    if codigo:
        if codigo.isascii() and codigo.isdecimal() and len(codigo) <= 18:
            ocorrencias = ocorrencias.filter(pk=int(codigo))
        else:
            ocorrencias = ocorrencias.filter(protocolo__iexact=codigo, anonima=False)
    return ocorrencias


def _dashboard_prefeitura(request):
    user      = request.user
    prefeitura = user.prefeitura

    form_sec = SecretariaForm(
        request.POST if 'cadastrar_secretaria' in request.POST else None,
        prefeitura=prefeitura,
    )
    if request.method == 'POST' and 'cadastrar_secretaria' in request.POST and form_sec.is_valid():
        try:
            sec = form_sec.save()
        except ValidationError as erro:
            form_sec.add_error(None, erro)
        else:
            return render(request, 'frontend/secretarias.html', {
                'form': SecretariaForm(prefeitura=prefeitura),
                'items': secretarias_gerenciaveis(user),
                'senha_gerada': form_sec._senha_temporaria, 'email_gerado': sec.email,
            })

    secretarias = Secretaria.objects.filter(prefeitura=prefeitura).annotate(
        total_atribuido=Count('ocorrencias', filter=Q(ocorrencias__prefeitura=prefeitura))
    ).order_by('name')
    base = ocorrencias_institucionais(user)
    base = gestao.com_prazo(base)
    ocorrencias = base.select_related(
        'secretaria'
    ).order_by('-date_created', '-pk')

    sec_filtro    = request.GET.get('secretaria')
    status_filtro = request.GET.get('status')
    if sec_filtro:
        if sec_filtro.isascii() and sec_filtro.isdecimal() and len(sec_filtro) <= 18:
            ocorrencias = ocorrencias.filter(secretaria__in=secretarias.filter(pk=sec_filtro))
        else:
            ocorrencias = ocorrencias.none()
    if status_filtro:
        ocorrencias = ocorrencias.filter(status=status_filtro)
    ocorrencias = _filtros_dashboard(request, ocorrencias)
    if request.GET.get('prazo') == 'atrasadas':
        ocorrencias = ocorrencias.exclude(status='RE').filter(data_limite__lt=timezone.now())

    # Resumo por categoria usando os choices (sem FK para Categoria)
    cat_map = dict(CategoriaOcorrencia.choices)
    por_categoria = (
        base
        .values('categoria')
        .annotate(total=Count('id'))
        .order_by('-total')
    )
    categorias_resumo = [
        {'nome': cat_map.get(c['categoria'], c['categoria']), 'total': c['total']}
        for c in por_categoria
    ]

    context = {
        'perfil':            'prefeitura',
        'prefeitura':        prefeitura,
        'secretarias':       secretarias,
        'form_sec':          form_sec,
        **gestao.indicadores(base),
        **_paginacao_ocorrencias(request, ocorrencias),
        'ocorrencias_mapa':  _ocorrencias_mapa_payload(ocorrencias if any(request.GET.get(c) for c in ('status','prazo','codigo','categoria','secretaria','data_inicio','data_fim')) else ocorrencias.filter(status='AB')),
        'total':             base.count(),
        'abertas':           base.filter(status='AB').count(),
        'em_andamento':      base.filter(status__in=['EA', 'AT']).count(),
        'finalizadas':       base.filter(status='RE').count(),
        'categorias_resumo': categorias_resumo,
        'categorias_choices': CategoriaOcorrencia.choices,
        'sec_filtro':        sec_filtro,
        'status_filtro':     status_filtro,
        'status_choices':    StatusOcorrencia.choices,
    }
    return render(request, 'frontend/dashboard_prefeitura.html', context)


# ---------------------------------------------------------------------------
# Dashboard Secretaria
# ---------------------------------------------------------------------------

def _dashboard_secretaria(request):
    secretaria  = request.user.secretaria_vinculada
    base = ocorrencias_institucionais(request.user)
    base = gestao.com_prazo(base)
    ocorrencias = base.select_related(
        'prefeitura'
    ).order_by('-date_created', '-pk')

    status_filtro = request.GET.get('status')
    if status_filtro:
        ocorrencias = ocorrencias.filter(status=status_filtro)
    ocorrencias = _filtros_dashboard(request, ocorrencias)
    if request.GET.get('prazo') == 'atrasadas':
        ocorrencias = ocorrencias.exclude(status='RE').filter(data_limite__lt=timezone.now())

    if request.method == 'POST' and 'ocorrencia_id' in request.POST:
        oc_id = request.POST.get('ocorrencia_id', '')
        if not oc_id.isascii() or not oc_id.isdecimal() or len(oc_id) > 18:
            raise Http404
        try:
            _, alterado = atualizar_status(request.user, int(oc_id), request.POST.get('novo_status'))
        except ValidationError as erro:
            messages.error(request, ' '.join(erro.messages))
        else:
            if alterado:
                messages.success(request, 'Status atualizado e registrado no histórico.')
            else:
                messages.info(request, 'A ocorrência já possui esse status.')
        return redirect('frontend:dashboard')

    por_status = {
        row['status']: row['total']
        for row in base
        .values('status').annotate(total=Count('id'))
    }

    # Exibe label da categoria a partir dos choices
    categoria_display = secretaria.get_categorias_display() or '—'

    context = {
        'perfil':             'secretaria',
        'secretaria':         secretaria,
        **gestao.indicadores(base),
        **_paginacao_ocorrencias(request, ocorrencias),
        'transferencias_recebidas': transferencias_recebidas(request.user).filter(
            situacao=Transferencia.Situacao.PENDENTE
        ).select_related('origem', 'solicitante'),
        'transferencias_decididas': historico_transferencias_secretaria(secretaria).select_related(
            'origem', 'destino', 'decisor',
        )[:50],
        'ocorrencias_mapa':   _ocorrencias_mapa_payload(ocorrencias if any(request.GET.get(c) for c in ('status','prazo','codigo','categoria','secretaria','data_inicio','data_fim')) else ocorrencias.filter(status='AB')),
        'total':              base.count(),
        'abertas':            por_status.get('AB', 0),
        'em_andamento':       por_status.get('EA', 0) + por_status.get('AT', 0),
        'finalizadas':        por_status.get('RE', 0),
        'status_filtro':      status_filtro,
        'status_choices':     StatusOcorrencia.choices,
        'categoria_display':  categoria_display,
    }
    return render(request, 'frontend/dashboard_secretaria.html', context)


# ---------------------------------------------------------------------------
# Troca de senha obrigatória (primeiro login de prefeitura/secretaria)
# ---------------------------------------------------------------------------

@login_required
@require_http_methods(['GET', 'POST'])
def alterar_senha_view(request):
    user   = request.user
    perfil = _perfil(user)

    if perfil not in ('prefeitura', 'secretaria'):
        return redirect('frontend:dashboard')
    if not getattr(user, 'must_change_password', False):
        return redirect('frontend:dashboard')

    form = AlterarSenhaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user.set_password(form.cleaned_data['nova_senha'])
        user.must_change_password = False
        user.save()
        update_session_auth_hash(request, user)
        messages.success(request, 'Senha alterada com sucesso! Bem-vindo(a).')
        return redirect('frontend:dashboard')

    return render(request, 'frontend/alterar_senha.html', {'form': form, 'perfil': perfil})


# ---------------------------------------------------------------------------
# CRUD de Prefeituras (admin)
# ---------------------------------------------------------------------------

@never_cache
@_admin_required
def prefeituras_view(request):
    form           = PrefeituraForm(request.POST or None)
    senha_gerada   = None
    email_gerado   = None
    if request.method == 'POST' and form.is_valid():
        form.save()
        if form._senha_temporaria:
            senha_gerada = form._senha_temporaria
            email_gerado = form.instance.email
        else:
            messages.success(request, 'Prefeitura salva com sucesso.')
            return redirect('frontend:prefeituras')
    return render(request, 'frontend/prefeituras.html', {
        'form':          PrefeituraForm() if senha_gerada else form,
        'items':         Prefeitura.objects.prefetch_related('secretarias').all(),
        'senha_gerada':  senha_gerada,
        'email_gerado':  email_gerado,
    })


@_admin_required
def prefeitura_editar_view(request, pk):
    prefeitura = get_object_or_404(Prefeitura, pk=pk)
    form       = PrefeituraForm(request.POST or None, instance=prefeitura)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Prefeitura atualizada com sucesso.')
        return redirect('frontend:prefeituras')
    return render(request, 'frontend/prefeituras.html', {
        'form':     form,
        'items':    Prefeitura.objects.prefetch_related('secretarias').all(),
        'editando': prefeitura,
    })


@_admin_required
def prefeitura_excluir_view(request, pk):
    prefeitura = get_object_or_404(Prefeitura, pk=pk)
    if request.method == 'POST':
        try:
            excluir_prefeitura(prefeitura)
        except (ProtectedError, RestrictedError):
            messages.error(request, 'O município possui ocorrências ou transferências vinculadas.')
            return redirect('frontend:prefeituras')
        messages.success(request, 'Prefeitura e secretarias vinculadas excluídas com sucesso.')
    return redirect('frontend:prefeituras')


# ---------------------------------------------------------------------------
# CRUD de Secretarias (admin / prefeitura)
# ---------------------------------------------------------------------------

@never_cache
@login_required
def secretarias_view(request):
    items = secretarias_gerenciaveis(request.user)
    prefeitura = None if _perfil(request.user) == 'admin' else request.user.prefeitura
    form = SecretariaForm(request.POST or None, prefeitura=prefeitura)
    senha_gerada   = None
    email_gerado   = None
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            if form._senha_temporaria:
                senha_gerada = form._senha_temporaria
                email_gerado = form.instance.email
            else:
                messages.success(request, 'Secretaria salva com sucesso.')
                return redirect('frontend:secretarias')
    return render(request, 'frontend/secretarias.html', {
        'form':         SecretariaForm(prefeitura=prefeitura) if senha_gerada else form,
        'items':        items.select_related('prefeitura'),
        'senha_gerada': senha_gerada,
        'email_gerado': email_gerado,
    })


@login_required
def secretaria_editar_view(request, pk):
    items = secretarias_gerenciaveis(request.user)
    secretaria = get_object_or_404(items, pk=pk)
    prefeitura = None if _perfil(request.user) == 'admin' else request.user.prefeitura
    form = SecretariaForm(request.POST or None, instance=secretaria, prefeitura=prefeitura)
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            messages.success(request, 'Secretaria atualizada com sucesso.')
            return redirect('frontend:secretarias')
    return render(request, 'frontend/secretarias.html', {
        'form':     form,
        'items':    items.select_related('prefeitura'),
        'editando': secretaria,
    })


@login_required
def secretaria_excluir_view(request, pk):
    secretaria = get_object_or_404(secretarias_gerenciaveis(request.user), pk=pk)
    if request.method == 'POST':
        try:
            excluir_secretaria(secretaria)
        except ProtectedError:
            messages.error(request, 'Há ocorrências ou transferências vinculadas à secretaria.')
            return redirect('frontend:secretarias')
        messages.success(request, 'Secretaria excluída com sucesso.')
    return redirect('frontend:secretarias')

# ---------------------------------------------------------------------------
# US4/US5 - Protocolos para cidadão, secretaria, prefeitura e admin
# ---------------------------------------------------------------------------



def _ocorrencias_visiveis_protocolos(user):
    """Regra de acesso central: usada na listagem E nos detalhes."""
    perfil = _perfil(user)
    qs = (Ocorrencia.objects.filter(anonima=False)
          .exclude(protocolo__isnull=True)
          .exclude(protocolo=""))

    if perfil == "admin":
        return qs, perfil
    if perfil in ("prefeitura", "secretaria"):
        return ocorrencias_institucionais(user).filter(anonima=False).exclude(protocolo__isnull=True).exclude(protocolo=""), perfil
    return qs.filter(usuario_id=user.pk, anonima=False), "usuario"


def _rotulo_perfil_protocolos(perfil):
    return {"usuario": "Cidadão", "secretaria": "Secretaria",
            "prefeitura": "Prefeitura", "admin": "Administração"}.get(perfil, "SINUs")


@login_required
def meus_protocolos_view(request):
    ocorrencias, perfil = _ocorrencias_visiveis_protocolos(request.user)
    ocorrencias = ocorrencias.select_related("prefeitura", "secretaria").order_by("-date_created", "-id")

    filtros = OcorrenciaFiltroForm(request.GET)
    if filtros.is_valid():
        ocorrencias = filtros.aplicar(ocorrencias)

    itens = []
    paginacao = _paginacao_ocorrencias(request, ocorrencias)
    for oc in paginacao["pagina"]:
        resolvido_em = None
        if oc.status == "RE":
            h = oc.historico.filter(status_novo="RE").order_by("-alterado_em", "-id").first()
            resolvido_em = h.alterado_em if h else None
        itens.append({"oc": oc, "resolvido_em": resolvido_em})

    return render(request, "frontend/protocolos.html", {
        **paginacao,
        "itens": itens,
        "filtros": filtros,
        "perfil": perfil,
        "titulo_perfil": _rotulo_perfil_protocolos(perfil),
        "titulo_lista": "Meus Protocolos" if perfil == "usuario" else "Protocolos de Ocorrências",
    })


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def protocolo_detalhe_view(request, protocolo):
    # O detalhe usa exatamente o mesmo escopo da listagem, evitando IDOR.
    qs, perfil = _ocorrencias_visiveis_protocolos(request.user)
    oc = get_object_or_404(qs, protocolo=protocolo)

    form = AvaliacaoForm(request.POST if request.method == 'POST' else None)
    pode_avaliar = perfil == 'usuario' and not oc.anonima and oc.usuario_id == request.user.pk and oc.status == 'RE'
    if request.method == 'POST':
        if not pode_avaliar:
            raise PermissionDenied
        if form.is_valid():
            try:
                gestao.avaliar(request.user, protocolo, **form.cleaned_data)
            except ValidationError as erro:
                form.add_error(None, erro)
            else:
                return redirect('frontend:protocolo_detalhe', protocolo=protocolo)

    movimentacoes = RegistroProtocolo.objects.filter(ocorrencia=oc)
    # Cidadão nunca recebe registros internos.
    if perfil == "usuario":
        movimentacoes = movimentacoes.filter(
            visibilidade=RegistroProtocolo.Visibilidade.PUBLICA
        )

    movimentacoes = movimentacoes.select_related("responsavel").order_by("-criado_em", "-id")
    return render(request, "frontend/protocolo_detalhe.html", {
        "oc": oc,
        "perfil": perfil,
        "titulo_perfil": _rotulo_perfil_protocolos(perfil),
        "movimentacoes": movimentacoes,
        "form_avaliacao": form, "pode_avaliar": pode_avaliar,
        "chave_consulta": ProtocoloService.chave_consulta(oc.protocolo),
    }, status=400 if request.method == "POST" else 200)
