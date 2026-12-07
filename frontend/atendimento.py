from io import BytesIO

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from Administracao import services
from Administracao.models import Atendimento, Transferencia
from Ocorrencias.escopo import ocorrencias_institucionais
from Ocorrencias.models import PrioridadeOcorrencia, StatusOcorrencia
from Ocorrencias.services.gestao import com_prazo, situacao_prazo as gestao_sla
from Ocorrencias.services.transicoes_status import TransicaoStatusService
from Secretaria.models import Secretaria


class AtendimentoForm(forms.Form):
    descricao = forms.CharField(label='Descrição do atendimento', max_length=450, widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Descreva as providências tomadas.'}))
    observacao = forms.CharField(
        label='Observação interna', required=False, max_length=2000, widget=forms.Textarea(attrs={'rows': 3})
    )
    foto = forms.FileField(label='Evidência fotográfica', required=False)
    status = forms.ChoiceField(label='Novo status', required=False)


class TransferenciaForm(forms.Form):
    destino = forms.ModelChoiceField(label='Secretaria de destino', queryset=Secretaria.objects.none())
    justificativa = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={'rows': 4}))


class DecisaoAtendimentoForm(forms.Form):
    descricao = forms.CharField(label='Descrição da solução', max_length=450,
        widget=forms.Textarea(attrs={'rows': 4}))
    foto = forms.FileField(label='Evidência fotográfica (opcional)', required=False)
    confirmar = forms.BooleanField(label='Confirmo esta alteração de status')

    def __init__(self, *args, reabertura=False, **kwargs):
        super().__init__(*args, **kwargs)
        if reabertura:
            self.fields['descricao'].label = 'Motivo da reabertura (interno)'
        else:
            self.fields['descricao'].help_text = 'A descrição ficará disponível no histórico do cidadão. Não inclua dados pessoais ou observações internas.'


class PrazoForm(forms.Form):
    prazo = forms.DateTimeField(label='Definir prazo de atendimento',
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local', 'class': 'form-control'}))


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def detalhe(request, pk):
    services.exigir_operador(request.user)
    oc = get_object_or_404(
        com_prazo(ocorrencias_institucionais(request.user)).select_related('prefeitura', 'secretaria'), pk=pk
    )
    acao = request.POST.get('acao')
    if request.method == 'POST' and acao not in ('atendimento', 'transferencia', 'prioridade', 'prazo', 'resolver', 'reabrir', 'encaminhar'):
        raise Http404
    erro_encaminhamento = None
    if acao == 'encaminhar':
        try:
            services.encaminhar_sem_secretaria(request.user, pk)
        except ValidationError as erro:
            erro_encaminhamento = ' '.join(erro.messages)
        else:
            messages.success(request, 'Ocorrência encaminhada à secretaria responsável.')
            return redirect('frontend:ocorrencia_administrativa', pk=pk)
    erro_prioridade = None
    if acao == 'prioridade':
        try:
            services.revisar_prioridade(request.user, pk, request.POST.get('prioridade'))
        except ValidationError as erro:
            erro_prioridade = ' '.join(erro.messages)
        else:
            return redirect('frontend:ocorrencia_administrativa', pk=pk)
    prazo_form = PrazoForm(
        request.POST if acao == 'prazo' else None,
        initial={'prazo': timezone.localtime(oc.data_limite) if oc.data_limite else None},
    )
    if acao == 'prazo' and prazo_form.is_valid():
        try:
            services.definir_prazo(request.user, pk, prazo_form.cleaned_data['prazo'])
        except ValidationError as erro:
            prazo_form.add_error('prazo', erro)
        else:
            messages.success(request, 'Prazo atualizado.')
            return redirect('frontend:ocorrencia_administrativa', pk=pk)
    atendimento = AtendimentoForm(
        request.POST if acao == 'atendimento' else None,
        request.FILES if acao == 'atendimento' else None,
    )
    proximos = TransicaoStatusService.proximos_status(oc.status) if (oc.anonima or oc.protocolo) else ()
    atendimento.fields['status'].choices = [('', 'Manter status')] + [
        (status, label) for status, label in StatusOcorrencia.choices
        if status in proximos and status != StatusOcorrencia.RESOLVIDA and oc.status != StatusOcorrencia.RESOLVIDA
    ]
    resolver_form = DecisaoAtendimentoForm(request.POST if acao == 'resolver' else None,
        request.FILES if acao == 'resolver' else None, prefix='resolver')
    reabrir_form = DecisaoAtendimentoForm(request.POST if acao == 'reabrir' else None,
        request.FILES if acao == 'reabrir' else None, prefix='reabrir', reabertura=True)
    if acao in ('resolver', 'reabrir'):
        decisao = resolver_form if acao == 'resolver' else reabrir_form
        if decisao.is_valid():
            try:
                services.concluir_ou_reabrir(request.user, pk, acao,
                    decisao.cleaned_data['descricao'], decisao.cleaned_data['foto'])
            except ValidationError as erro:
                decisao.add_error(None, erro)
            else:
                messages.success(request, 'Ocorrência resolvida.' if acao == 'resolver' else 'Ocorrência reaberta.')
                return redirect('frontend:ocorrencia_administrativa', pk=pk)
    transferencia = TransferenciaForm(request.POST if acao == 'transferencia' else None)
    transferencia.fields['destino'].queryset = Secretaria.objects.filter(
        prefeitura_id=oc.prefeitura_id
    ).exclude(pk=oc.secretaria_id).order_by('name')
    if acao == 'atendimento' and atendimento.is_valid():
        try:
            services.registrar_atendimento_em_aberto(request.user, pk, **atendimento.cleaned_data)
        except ValidationError as erro:
            atendimento.add_error(None, erro)
        else:
            messages.success(request, 'Atendimento registrado.')
            return redirect('frontend:ocorrencia_administrativa', pk=pk)
    if acao == 'transferencia' and transferencia.is_valid():
        try:
            services.solicitar_transferencia(
                request.user, pk, transferencia.cleaned_data['destino'].pk,
                transferencia.cleaned_data['justificativa'],
            )
        except ValidationError as erro:
            transferencia.add_error(None, erro)
        else:
            messages.success(request, 'Transferência solicitada.')
            return redirect('frontend:ocorrencia_administrativa', pk=pk)

    pedidos = oc.transferencias.filter(
        origem__prefeitura_id=oc.prefeitura_id, destino__prefeitura_id=oc.prefeitura_id,
    ).select_related('origem', 'destino', 'solicitante', 'decisor')
    return render(request, 'frontend/ocorrencia_administrativa.html', {
        'oc': oc, 'situacao_prazo': gestao_sla(oc),
        'prioridades': PrioridadeOcorrencia.choices, 'erro_prioridade': erro_prioridade,
        'atendimento': atendimento, 'prazo_form': prazo_form,
        'resolver_form': resolver_form, 'reabrir_form': reabrir_form,
        'pode_resolver': StatusOcorrencia.RESOLVIDA in proximos,
        'pode_reabrir': bool(oc.anonima or oc.protocolo) and oc.status == StatusOcorrencia.RESOLVIDA,
        'transferencia': transferencia,
        'erro_encaminhamento': erro_encaminhamento,
        'pode_encaminhar': hasattr(request.user, 'prefeitura') and not oc.secretaria_id
            and bool(oc.anonima or oc.protocolo) and oc.status != StatusOcorrencia.RESOLVIDA,
        'historico': oc.historico.select_related('responsavel'),
        'atendimentos': oc.atendimentos.select_related('responsavel').defer('foto'),
        'transferencias': pedidos,
        'pode_solicitar': oc.status != StatusOcorrencia.RESOLVIDA and bool(oc.secretaria_id) and not oc.transferencias.filter(
            situacao=Transferencia.Situacao.PENDENTE
        ).exists(),
    }, status=400 if request.method == 'POST' else 200)


@never_cache
@login_required
@require_POST
def decidir(request, pk):
    try:
        services.decidir_transferencia(request.user, pk, request.POST.get('situacao'))
    except ValidationError as erro:
        messages.error(request, ' '.join(erro.messages))
    else:
        messages.success(request, 'Decisão registrada.')
    return redirect('frontend:dashboard')


@never_cache
@login_required
@require_safe
def evidencia(request, pk):
    services.exigir_operador(request.user)
    atendimento = get_object_or_404(
        Atendimento.objects.filter(ocorrencia__in=ocorrencias_institucionais(request.user)), pk=pk,
    )
    if not atendimento.foto:
        raise Http404
    response = FileResponse(
        BytesIO(atendimento.foto), as_attachment=True, filename=atendimento.nome_foto,
        content_type='application/octet-stream',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response
