from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from core.choices import CategoriaOcorrencia
from core.management.commands.inicializar_operacional import criar_cadastros, PERFIS, DOMINIO
from Ocorrencias.models import Ocorrencia
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
from Prefeitura.models import Prefeitura
from Secretaria.models import Secretaria
from Usuario.models import Usuario

class CadastroOperacionalTests(TestCase):
    def test_carga_limpa_cobre_todas_categorias_e_nao_sobrescreve(self):
        senhas = {nome: f'Zq8!vL5-rN{n}xY7' for n, nome in enumerate(PERFIS)}
        emails = {nome: nome + DOMINIO for nome in PERFIS}
        contas = criar_cadastros(senhas, emails)
        self.assertEqual(Usuario.objects.count(), 5)
        self.assertEqual(Ocorrencia.objects.count(), 0)
        self.assertTrue(contas['admin'].is_superuser)
        self.assertFalse(contas['obras'].is_staff)
        self.assertTrue(contas['obras'].check_password(senhas['obras']))
        municipio = Prefeitura.objects.get()
        self.assertEqual(Secretaria.objects.count(), 3)
        for categoria in CategoriaOcorrencia.values:
            self.assertIsNotNone(CadastroOcorrenciaService.secretaria_responsavel(municipio, categoria))
        self.assertEqual(CadastroOcorrenciaService.secretaria_responsavel(municipio, 'OS').usuario, contas['obras'])
        with self.assertRaises(CommandError):
            criar_cadastros(senhas, emails)
        self.assertEqual(Usuario.objects.count(), 5)

    def test_comando_rejeita_banco_de_testes(self):
        with self.assertRaises(CommandError):
            call_command('inicializar_operacional')

class CadastroModalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser(email='admin@example.test')
        cls.cidadao = Usuario.objects.create_user(email='cidadao@example.test')
        cls.municipio = Prefeitura.objects.create(name='Município A', company_name='Teste', trade_name='Teste',
            cnpj='44215846000114', email='cidade@example.test', cep='13600-790')

    def dados_secretaria(self, **extra):
        return {'cadastro_institucional': 'secretaria', 'sec-name': 'Obras', 'sec-email': 'obras@example.test',
                'sec-phone': '+551935473000', 'sec-cep': '13600-790', 'sec-prefeitura': self.municipio.pk,
                'sec-categoria': 'PV', 'sec-categorias_adicionais': ['OS'], **extra}

    def test_admin_acessa_modal_e_cria_secretaria_com_categorias(self):
        self.client.force_login(self.admin)
        url = reverse('frontend:dashboard')
        self.assertContains(self.client.get(url), 'id="sinus-modal-secretaria"')
        resposta = self.client.post(url, self.dados_secretaria())
        self.assertContains(resposta, 'Cadastro realizado')
        self.assertIn('no-store', resposta['Cache-Control'])
        sec = Secretaria.objects.get()
        self.assertEqual(set(sec.categorias_atendidas), {'PV', 'OS'})
        self.assertEqual(sec.usuario.tipo_usuario, 'SECRETARIA')
        self.assertTrue(sec.usuario.must_change_password)

    def test_modal_rejeita_categoria_conflitante(self):
        Secretaria.objects.create(name='Existente', email='existente@example.test', phone='+551935473000',
            cep='13600-790', prefeitura=self.municipio, categoria='OS')
        self.client.force_login(self.admin)
        resposta = self.client.post(reverse('frontend:dashboard'), self.dados_secretaria())
        self.assertEqual(resposta.context['cadastro_modal_aberto'], 'secretaria')
        self.assertTrue(resposta.context['form_cadastro_secretaria'].errors)
        self.assertEqual(Secretaria.objects.count(), 1)
        self.assertFalse(Usuario.objects.filter(email='obras@example.test').exists())

    def test_cidadao_nao_pode_usar_modal_admin(self):
        self.client.force_login(self.cidadao)
        self.assertEqual(self.client.post(reverse('frontend:dashboard'), self.dados_secretaria()).status_code, 403)
        self.assertFalse(Secretaria.objects.exists())

    def test_admin_cria_prefeitura_pelo_modal(self):
        self.client.force_login(self.admin)
        self.municipio.delete()
        resposta = self.client.post(reverse('frontend:dashboard'), {'cadastro_institucional': 'prefeitura',
            'pref-name': 'Araras', 'pref-company_name': 'Município de Araras', 'pref-trade_name': 'Araras',
            'pref-cnpj': '44.215.846/0001-14', 'pref-email': 'nova@example.test', 'pref-cep': '13600-790'})
        self.assertContains(resposta, 'Cadastro realizado')
        self.assertEqual(Prefeitura.objects.get().usuario.tipo_usuario, 'PREFEITURA')
