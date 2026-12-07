from django.test import TestCase
from django.urls import reverse
from Administracao.test_fluxo_administrativo import DadosFluxoAdministrativo
from Administracao import services
from Ocorrencias.models import RegistroProtocolo, Avaliacao


class EncerramentoInterfaceTests(DadosFluxoAdministrativo, TestCase):
    def dados_resolucao(self):
        return {'acao': 'resolver', 'resolver-descricao': 'Via recuperada', 'resolver-confirmar': 'on'}

    def test_resolucao_explicita_e_avaliacao_do_cidadao(self):
        self.client.force_login(self.origem.usuario)
        self.assertContains(self.client.get(self.detalhe), 'Iniciar atendimento')
        self.assertEqual(self.client.post(self.detalhe, self.dados_resolucao()).status_code, 400)
        self.assertRedirects(self.client.post(self.detalhe, {'acao': 'atendimento', 'descricao': 'Vistoria', 'status': 'AT'}), self.detalhe)
        self.assertContains(self.client.get(self.detalhe), 'Confirmar resolução')
        self.assertRedirects(self.client.post(self.detalhe, self.dados_resolucao()), self.detalhe)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.status, 'RE')
        self.assertEqual(self.oc.historico.filter(status_novo='RE').count(), 1)
        self.assertTrue(self.oc.registros_protocolo.filter(visibilidade=RegistroProtocolo.Visibilidade.PUBLICA, observacao__contains='Via recuperada').exists())
        self.assertEqual(self.client.post(self.detalhe, self.dados_resolucao()).status_code, 400)
        detalhe = reverse('frontend:protocolo_detalhe', args=[self.oc.protocolo])
        self.assertEqual(self.client.post(detalhe, {'estrelas': 5}).status_code, 403)
        self.client.force_login(self.cidadao)
        self.assertContains(self.client.get(detalhe), 'Via recuperada')
        self.assertRedirects(self.client.post(detalhe, {'estrelas': 5, 'comentario': 'Bom atendimento'}), detalhe)
        self.assertTrue(Avaliacao.objects.filter(ocorrencia=self.oc, estrelas=5).exists())

    def test_reabrir_exige_acao_explicita(self):
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'AT')
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'RE')
        self.client.force_login(self.origem.usuario)
        self.assertEqual(self.client.post(self.detalhe, {'acao': 'atendimento', 'descricao': 'Vistoria', 'status': 'AT'}).status_code, 400)
        self.assertRedirects(self.client.post(self.detalhe, {'acao': 'reabrir', 'reabrir-descricao': 'Nova vistoria necessária', 'reabrir-confirmar': 'on'}), self.detalhe)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.status, 'AT')
        self.assertEqual(self.oc.historico.filter(status_novo='RE').count(), 1)

    def test_resolucao_exige_escopo_e_confirmacao(self):
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'AT')
        self.client.force_login(self.externa.usuario)
        self.assertEqual(self.client.post(self.detalhe, self.dados_resolucao()).status_code, 404)
        self.client.force_login(self.origem.usuario)
        dados = self.dados_resolucao(); dados.pop('resolver-confirmar')
        self.assertEqual(self.client.post(self.detalhe, dados).status_code, 400)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.status, 'AT')

    def test_protocolos_compartilham_layout_de_filtros(self):
        for usuario in (self.cidadao, self.origem.usuario, self.municipio.usuario):
            self.client.force_login(usuario)
            resposta = self.client.get(reverse('frontend:meus_protocolos'))
            self.assertContains(resposta, 'protocol-filter-grid')
            self.assertContains(resposta, 'gestao_interface.css')
            self.assertContains(resposta, 'Voltar ao painel')

    def test_reabertura_exclusiva_de_finalizadas_nas_interfaces(self):
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'AT')
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'RE')
        for usuario in (self.origem.usuario, self.municipio.usuario):
            self.client.force_login(usuario)
            detalhe = self.client.get(self.detalhe)
            self.assertContains(detalhe, 'href="#reabrir"', count=1)
            self.assertContains(detalhe, 'id="dialog-reabrir"', count=1)
            self.assertNotContains(detalhe, 'href="#transferencias"')
            self.assertNotContains(detalhe, 'dialog-resolver')
            self.assertContains(detalhe, 'Ocorrência finalizada')
        self.client.force_login(self.origem.usuario)
        self.assertContains(self.client.get(self.painel), '#reabrir')
        self.assertNotContains(self.client.get(self.painel), '#transferencias')

    def test_resolucao_tem_acao_unica_e_painel_organizado(self):
        services.atualizar_status(self.origem.usuario, self.oc.pk, 'AT')
        self.client.force_login(self.origem.usuario)
        detalhe = self.client.get(self.detalhe)
        self.assertContains(detalhe, 'href="#resolver"', count=1)
        self.assertContains(detalhe, 'id="dialog-resolver"', count=1)
        self.assertNotContains(detalhe, 'Abrir confirmação')
        painel = self.client.get(self.painel)
        self.assertContains(painel, 'sinus-secretaria-filtros')
        self.assertContains(painel, 'sinus-transferencias')
        self.assertContains(painel, 'gestao_interface.css')
