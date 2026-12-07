# frontend/urls.py
from django.urls import path
from . import views
from . import atendimento
from .consulta_publica_protocolo import consulta_publica_protocolo_view

app_name = 'frontend'

urlpatterns = [
    path('painel/ocorrencias/<int:pk>/', atendimento.detalhe, name='ocorrencia_administrativa'),
    path('painel/transferencias/<int:pk>/decidir/', atendimento.decidir, name='decidir_transferencia'),
    path('painel/evidencias/<int:pk>/', atendimento.evidencia, name='evidencia_atendimento'),
    # Páginas públicas
    path('',                        views.landing_page,            name='landing'),
    path('entrar/',                 views.login_view,              name='login'),
    path('sair/',                   views.logout_view,             name='logout'),
    path('cadastro/',               views.cadastro_usuario_view,   name='cadastro_usuario'),
    path('ocorrencia-anonima/',     views.ocorrencia_anonima_view, name='ocorrencia_anonima'),
    path('consulta-protocolo/', consulta_publica_protocolo_view, name='consulta_publica_protocolo'),

    # Dashboard (roteado por perfil)
    path('painel/',                 views.dashboard_view,          name='dashboard'),

    # Alterar senha obrigatória (prefeitura/secretaria)
    path('alterar-senha/',          views.alterar_senha_view,      name='alterar_senha'),

    # CRUD Prefeituras
    path('painel/prefeituras/',                          views.prefeituras_view,         name='prefeituras'),
    path('painel/prefeituras/<int:pk>/editar/',          views.prefeitura_editar_view,   name='prefeitura_editar'),
    path('painel/prefeituras/<int:pk>/excluir/',         views.prefeitura_excluir_view,  name='prefeitura_excluir'),

    # CRUD Secretarias
    path('painel/secretarias/',                          views.secretarias_view,         name='secretarias'),
    path('painel/secretarias/<int:pk>/editar/',          views.secretaria_editar_view,   name='secretaria_editar'),
    path('painel/secretarias/<int:pk>/excluir/',         views.secretaria_excluir_view,  name='secretaria_excluir'),

    # US4/US5 - Painel de protocolos e timeline do cidadão
    path('painel/protocolos/', views.meus_protocolos_view, name='meus_protocolos'),
    path('painel/protocolos/<str:protocolo>/', views.protocolo_detalhe_view, name='protocolo_detalhe'),
]
