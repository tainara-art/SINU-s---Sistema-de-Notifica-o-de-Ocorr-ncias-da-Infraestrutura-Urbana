from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from Administracao import services
from Administracao.test_fluxo_administrativo import DadosFluxoAdministrativo
from Ocorrencias.models import Avaliacao, Ocorrencia, RegistroProtocolo
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
from Ocorrencias.services.gestao import avaliar
from Secretaria.models import Secretaria


class HomologacaoCategoriasTests(DadosFluxoAdministrativo, TestCase):
    def configurar(self):
        self.origem.categoria = 'PV'
        self.origem.categorias_adicionais = ['OS']
        self.origem.save()

    def test_roteamento_multicategoria_e_municipio(self):
        self.configurar()
        self.externa.categoria = 'OS'
        self.externa.save()
        for categoria in ('PV', 'OS'):
            self.assertEqual(CadastroOcorrenciaService.secretaria_responsavel(self.municipio, categoria), self.origem)
        self.assertEqual(CadastroOcorrenciaService.secretaria_responsavel(self.outro, 'OS'), self.externa)
        self.assertIsNone(CadastroOcorrenciaService.secretaria_responsavel(self.municipio, 'IP'))
        self.client.force_login(self.origem.usuario)
        painel = self.client.get(self.painel)
        self.assertContains(painel, 'Pavimentação e Vias')
        self.assertContains(painel, 'Obras e Serviços')

    def test_conflitos_de_categoria_principal_e_complementar(self):
        self.configurar()
        self.destino.categoria = 'OS'
        with self.assertRaises(ValidationError):
            self.destino.save()
        self.destino.categoria = 'ST'
        self.destino.categorias_adicionais = ['PV']
        with self.assertRaises(ValidationError):
            self.destino.save()
        self.destino.categorias_adicionais = ['ST']
        with self.assertRaises(ValidationError):
            self.destino.save()
        self.destino.refresh_from_db()
        self.assertIsNone(self.destino.categoria)

    def test_api_secretaria_edita_categorias_e_rejeita_conflito(self):
        api = APIClient()
        api.force_authenticate(self.municipio.usuario)
        propria = reverse('api-secretaria-detail', args=[self.origem.pk])
        destino = reverse('api-secretaria-detail', args=[self.destino.pk])
        self.assertEqual(api.patch(propria, {'categoria': 'PV', 'categorias_adicionais': ['OS']}, format='json').status_code, 200)
        self.assertEqual(api.patch(destino, {'categoria': 'OS'}, format='json').status_code, 400)
        self.assertEqual(api.patch(destino, {'categorias_adicionais': ['PV']}, format='json').status_code, 400)
        self.origem.refresh_from_db()
        self.assertEqual(self.origem.categorias_adicionais, ['OS'])

    def test_formulario_salva_categoria_complementar(self):
        from frontend.forms import SecretariaForm
        dados = {'name': self.origem.name, 'email': self.origem.email,
                 'phone': '+5511987654321', 'cep': '13600-000',
                 'categoria': 'PV', 'categorias_adicionais': ['OS']}
        form = SecretariaForm(dados, instance=self.origem, prefeitura=self.municipio)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.origem.refresh_from_db()
        self.assertEqual(self.origem.categorias_adicionais, ['OS'])

    def test_encaminhamento_pendente_preserva_protocolo_e_categoria(self):
        self.configurar()
        Ocorrencia.objects.filter(pk=self.oc.pk).update(secretaria=None, categoria='OS')
        self.client.force_login(self.municipio.usuario)
        self.assertRedirects(self.client.post(self.detalhe, {'acao': 'encaminhar'}), self.detalhe)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.secretaria, self.origem)
        self.assertEqual(self.oc.categoria, 'OS')
        self.assertEqual(self.oc.protocolo, '202610-PAV-999')
        self.assertTrue(self.oc.registros_protocolo.filter(tipo_acao=RegistroProtocolo.TipoAcao.ENCAMINHAMENTO).exists())
        self.assertEqual(self.client.post(self.detalhe, {'acao': 'encaminhar'}).status_code, 400)

    def test_transferencia_finalizada_bloqueada_e_reabertura_auditada(self):
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'AT')
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'RE')
        avaliar(self.cidadao, self.oc.protocolo, 5, 'Resolvido')
        with self.assertRaises(ValidationError):
            services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Teste')
        self.client.force_login(self.origem.usuario)
        self.assertEqual(self.client.post(self.detalhe, {'acao': 'transferencia',
            'destino': self.destino.pk, 'justificativa': 'Teste'}).status_code, 400)
        self.assertEqual(self.client.post(self.detalhe, {'acao': 'reabrir', 'reabrir-confirmar': 'on'}).status_code, 400)
        with patch('Ocorrencias.notificacoes.service.NotificacaoStatusEmailService.habilitado', return_value=True), patch(
            'Ocorrencias.notificacoes.service.FabricaEmailDjango'
        ) as fabrica:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertRedirects(self.client.post(self.detalhe, {'acao': 'reabrir',
                    'reabrir-descricao': 'Nova vistoria', 'reabrir-confirmar': 'on'}), self.detalhe)
            fabrica.return_value.criar_adaptador.return_value.enviar.assert_called_once()
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.status, 'AT')
        self.assertTrue(self.oc.atendimentos.filter(descricao='Nova vistoria').exists())
        self.assertTrue(Avaliacao.objects.filter(ocorrencia=self.oc, estrelas=5).exists())
        pedido = services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Teste')
        with self.assertRaises(ValidationError):
            services.atualizar_status(self.origem.usuario, self.oc.pk, 'RE')
        services.decidir_transferencia(self.destino.usuario, pedido.pk, 'AC')
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.categoria, 'PV')
        self.assertEqual(self.oc.secretaria, self.destino)
