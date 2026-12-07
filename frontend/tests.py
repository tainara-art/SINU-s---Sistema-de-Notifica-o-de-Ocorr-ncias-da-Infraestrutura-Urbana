from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.forms.models import ModelChoiceIterator
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from PIL import Image

from Fotos.services.exif_service import ExifService
from Ocorrencias.models import Ocorrencia
from Ocorrencias.services.preenchimento_automatico_facade import PreenchimentoAutomaticoFacade
from Ocorrencias.services.protocolo_service import ProtocoloService
from Prefeitura.models import Prefeitura
from Usuario.models import Usuario


def foto_teste(nome="teste.png"):
    buffer = BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, "PNG")
    return SimpleUploadedFile(nome, buffer.getvalue(), "image/png")


class IntegracaoFrontendTests(SimpleTestCase):
    @patch('django.db.models.query.QuerySet.count', return_value=0)
    def test_paginas_publicas(self, _count):
        paginas = {
            'landing': 'landing',
            'login': 'login',
            'cadastro_usuario': 'cadastro_usuario',
            'consulta_publica_protocolo': 'consulta_publica_protocolo',
        }
        for rota, template in paginas.items():
            with self.subTest(rota=rota):
                response = self.client.get(reverse(f'frontend:{rota}'))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, f'frontend/{template}.html')

    def test_formulario_de_ocorrencia_resolve_api_e_estaticos(self):
        with patch.object(ModelChoiceIterator, '__iter__', return_value=iter(())):
            response = self.client.get(reverse('frontend:ocorrencia_anonima'))
        endpoint = reverse('preenchimento-automatico')
        self.assertContains(response, f'data-preenchimento-url="{endpoint}"')
        self.assertContains(response, 'name="confirmar_localizacao"')
        for asset in ('css/styles.css', 'js/ocorrencia_mapa.js'):
            self.assertIsNotNone(finders.find(f'frontend/{asset}'))

    @patch('Ocorrencias.views.PreenchimentoAutomaticoFacade', autospec=True)
    def test_api_de_preenchimento_sem_gemini(self, facade):
        dados = {'descricao': 'Ocorrência de teste'}
        facade.return_value.processar.return_value = dados
        response = self.client.post(reverse('preenchimento-automatico'), {
            'foto': foto_teste(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), dados)
        facade.return_value.processar.assert_called_once()

    def test_rotas_protegidas_para_visitante(self):
        for rota in ('dashboard', 'meus_protocolos', 'prefeituras', 'secretarias'):
            with self.subTest(rota=rota):
                url = reverse(f'frontend:{rota}')
                self.assertRedirects(
                    self.client.get(url),
                    f"{reverse('frontend:login')}?next={url}",
                    fetch_redirect_response=False,
                )
        for rota in ('api-prefeitura-list', 'api-secretaria-list', 'api-ocorrencias-geojson'):
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(reverse(rota)).status_code, 401)

    def test_cidadao_nao_acessa_crud_administrativo(self):
        cidadao = SimpleNamespace(is_authenticated=True, is_active=True, must_change_password=False,
                                  is_staff=False, is_superuser=False)
        api_client = APIClient()
        api_client.force_authenticate(user=cidadao)

        for entidade in ('prefeitura', 'secretaria'):
            with self.subTest(entidade=entidade):
                with patch('django.contrib.auth.get_user', return_value=cidadao):
                    resposta = self.client.get(reverse(f'frontend:{entidade}_editar', args=[1]))
                self.assertEqual(resposta.status_code, 403)
                self.assertEqual(api_client.get(reverse(f'api-{entidade}-list')).status_code, 403)


class EntradaCidadaoTests(SimpleTestCase):
    def test_rejeita_arquivo_com_extensao_incompativel(self):
        response = self.client.post(reverse('preenchimento-automatico'), {'foto': foto_teste('teste.jpg')})
        self.assertEqual(response.status_code, 400)

    @patch('Ocorrencias.services.preenchimento_automatico_facade.GeminiFactory')
    @patch.object(ExifService, 'obter_localizacao', return_value={'latitude': 0, 'longitude': -47})
    def test_preserva_exif_quando_ia_falha(self, _localizacao, factory):
        factory.return_value.criar_analisador.side_effect = ValueError('Indisponível')
        dados = PreenchimentoAutomaticoFacade().processar(foto_teste())
        self.assertEqual((dados['latitude'], dados['longitude']), (0, -47))
        self.assertIsNone(dados['descricao'])
        self.assertIn('aviso', dados)
        factory.reset_mock()
        PreenchimentoAutomaticoFacade().processar(foto_teste(), sugerir=False)
        factory.assert_not_called()

    def test_exif_valido_e_metadados_malformados(self):
        gps = {'GPSLatitude': (22, 30, 0), 'GPSLatitudeRef': 'S',
               'GPSLongitude': (47, 0, 0), 'GPSLongitudeRef': b'W'}
        self.assertEqual(ExifService.extrair_coordenadas(gps), {'latitude': -22.5, 'longitude': -47})
        gps['GPSLatitude'] = (90, 1, 0)
        with patch.object(ExifService, 'extrair_gps', return_value=gps):
            self.assertIsNone(ExifService.obter_localizacao(foto_teste()))

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                           'LOCATION': 'sinus-cidadao-teste'}})
    def test_consulta_sem_chave_e_limitada_sem_consultar_banco(self):
        url = reverse('frontend:consulta_publica_protocolo')
        with patch('frontend.consulta_publica_protocolo.Ocorrencia.objects.only') as query:
            for _ in range(15):
                self.assertContains(self.client.post(url, {'codigo': '202610-OBR-001'}), 'Confira o protocolo')
            response = self.client.post(url, {'codigo': '202610-OBR-001'})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response['Retry-After'], '60')
            query.assert_not_called()
        cache.delete('sinus:protocolo:limite:' + sha256(b'127.0.0.1').hexdigest())


class FluxoCidadaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.autor = Usuario.objects.create_user(email='autor@example.test')
        cls.terceiro = Usuario.objects.create_user(email='terceiro@example.test')
        cls.prefeitura = Prefeitura.objects.create(
            name='Prefeitura teste', company_name='Prefeitura teste', trade_name='Prefeitura teste',
            cnpj='00000000000000', email='prefeitura@example.test', cep='00000-000',
        )

    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.enterContext(override_settings(
            MEDIA_ROOT=self.media.name,
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        ))
        self.client.force_login(self.autor)
        self.cep_mock = self.enterContext(patch('core.cep_ocorrencia.requests.get'))
        self.cep_mock.return_value.json.return_value = {'cep': '12345-678'}

    def dados(self, **mudancas):
        return {
            'descricao': 'Marcador privado do teste', 'categoria': 'PV',
            'prefeitura': self.prefeitura.pk, 'cep': '12345-678',
            'latitude': '-22.500000', 'longitude': '-47.000000',
            'confirmar_localizacao': 'on', 'fotos': [foto_teste(), foto_teste('segunda.png')],
            **mudancas,
        }

    def test_cadastro_filtros_propriedade_e_consulta(self):
        dashboard = reverse('frontend:dashboard')
        response = self.client.post(dashboard, self.dados())
        self.assertRedirects(response, dashboard)
        ocorrencia = Ocorrencia.objects.get(usuario=self.autor)
        self.assertTrue(ocorrencia.protocolo)
        self.assertEqual(ocorrencia.fotos_da_ocorrencia.count(), 2)
        detalhe = reverse('frontend:protocolo_detalhe', args=[ocorrencia.protocolo])
        foto = ocorrencia.fotos_da_ocorrencia.first().arquivo.url
        self.assertContains(self.client.get(detalhe), ocorrencia.descricao)
        arquivo = self.client.get(foto)
        self.assertEqual(arquivo.status_code, 200)
        self.assertEqual(b''.join(arquivo.streaming_content), foto_teste().read())
        lista = reverse('frontend:meus_protocolos')
        self.assertContains(self.client.get(lista, {'categoria': 'PV', 'status': 'AB', 'prioridade': 'B',
                                                   'inicio': '2000-01-01'}), ocorrencia.protocolo)
        for filtros in ({'categoria': 'SB'}, {'status': 'RE'}, {'prioridade': 'U'}, {'fim': '2000-01-01'}):
            self.assertNotContains(self.client.get(lista, filtros), ocorrencia.protocolo)
        self.client.force_login(self.terceiro)
        self.assertEqual(self.client.get(detalhe).status_code, 404)
        self.assertEqual(self.client.get(foto).status_code, 404)
        self.assertNotContains(self.client.get(lista), ocorrencia.protocolo)
        self.client.logout()
        self.assertEqual(self.client.get(foto).status_code, 404)
        consulta = self.client.post(reverse('frontend:consulta_publica_protocolo'), {
            'codigo': ocorrencia.protocolo,
            'chave': ProtocoloService.chave_consulta(ocorrencia.protocolo),
        })
        self.assertContains(consulta, ocorrencia.protocolo)
        self.assertContains(consulta, 'name="chave"')
        for privado in (ocorrencia.descricao, ocorrencia.cep, self.autor.email, foto, 'Movimentações'):
            self.assertNotContains(consulta, privado)

    def test_cadastro_rejeita_sem_confirmacao_e_coordenadas_invalidas(self):
        response = self.client.post(reverse('frontend:dashboard'), self.dados(
            confirmar_localizacao='', latitude='91',
        ))
        self.assertIn('confirmar_localizacao', response.context['form'].errors)
        self.assertIn('latitude', response.context['form'].errors)
        self.assertFalse(Ocorrencia.objects.exists())

    def test_anonimato_nao_vincula_autor(self):
        self.client.logout()
        url = reverse('frontend:ocorrencia_anonima')
        response = self.client.post(url, self.dados(), follow=True)
        self.assertEqual(response.status_code, 200)
        ocorrencia = Ocorrencia.objects.get()
        self.assertTrue(ocorrencia.anonima)
        self.assertIsNone(ocorrencia.usuario_id)
        self.assertIsNone(ocorrencia.protocolo)
        self.assertFalse(ocorrencia.registros_protocolo.exists())
        self.assertEqual(ocorrencia.fotos_da_ocorrencia.count(), 2)
        self.assertNotContains(response, 'Consultar protocolo')

    def test_logado_nao_envia_anonimo(self):
        self.assertRedirects(self.client.get(reverse('frontend:ocorrencia_anonima')),
                             reverse('frontend:dashboard'))
        response = self.client.post(reverse('frontend:dashboard'), self.dados(anonima='on'))
        self.assertEqual(response.status_code, 302)
        oc = Ocorrencia.objects.get()
        self.assertFalse(oc.anonima)
        self.assertEqual(oc.usuario, self.autor)
        self.assertTrue(oc.protocolo)

    def test_cep_obrigatorio(self):
        resposta = self.client.post(reverse('frontend:dashboard'), self.dados(cep=''))
        self.assertIn('cep', resposta.context['form'].errors)
        self.assertFalse(Ocorrencia.objects.exists())

    def test_api_do_mapa_registra_um_protocolo_e_um_historico(self):
        api = APIClient()
        api.force_authenticate(user=self.autor)
        resposta = api.post(reverse('api-ocorrencia-registrar'), {
            'descricao': 'Cadastro sintético pelo mapa', 'categoria': 'PV',
            'prefeitura': self.prefeitura.pk, 'cep': '12345-678',
            'latitude': '-22.500000', 'longitude': '-47.000000',
            'fotos_upload': [foto_teste(), foto_teste('segunda.png')],
        }, format='multipart')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        ocorrencia = Ocorrencia.objects.get(usuario=self.autor)
        self.assertEqual(ocorrencia.protocolo, resposta.data['protocolo'])
        self.assertEqual(ocorrencia.historico.count(), 1)
        self.assertEqual(ocorrencia.fotos_da_ocorrencia.count(), 2)
        mapa = reverse('api-ocorrencias-geojson')
        self.assertEqual(api.get(mapa).json()['total'], 1)
        api.force_authenticate(user=self.terceiro)
        self.assertEqual(api.get(mapa).json()['total'], 0)


    def test_api_rejeita_cadastro_de_prefeitura_fora_do_escopo(self):
        self.prefeitura.usuario = self.terceiro
        self.prefeitura.save(update_fields=['usuario'])
        outra = Prefeitura.objects.create(
            name='Outra prefeitura teste', company_name='Outra prefeitura teste',
            trade_name='Outra prefeitura teste', cnpj='11111111111111',
            email='outraprefeitura@example.test', cep='00000-000',
        )
        api = APIClient()
        api.force_authenticate(user=self.terceiro)
        dados = {
            'descricao': 'Fora do escopo', 'categoria': 'PV', 'prefeitura': outra.pk,
            'latitude': '-22.5', 'longitude': '-47', 'cep': '12345-678',
        }
        for rota in ('api-ocorrencia-registrar', 'api-ocorrencia-list'):
            self.assertEqual(api.post(reverse(rota), dados, format='json').status_code, 400)
        self.assertFalse(Ocorrencia.objects.exists())
