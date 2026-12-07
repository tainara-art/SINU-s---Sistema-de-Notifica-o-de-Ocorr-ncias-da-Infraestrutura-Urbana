from io import BytesIO
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from Administracao import services
from Administracao.models import Atendimento, Transferencia
from Ocorrencias.models import Ocorrencia
from Prefeitura.models import Prefeitura
from Secretaria.models import Secretaria
from Usuario.models import Usuario


class DadosFluxoAdministrativo:
    @classmethod
    def setUpTestData(cls):
        def conta(nome):
            return Usuario.objects.create_user(email=f'{nome}@example.test')

        def municipio(numero):
            return Prefeitura.objects.create(
                name=f'Município {numero}', company_name='Teste', trade_name='Teste',
                cnpj=str(numero).zfill(14), email=f'municipio{numero}@example.test',
                cep='00000-000', usuario=conta(f'prefeitura{numero}'),
            )

        def secretaria(nome, prefeitura):
            return Secretaria.objects.create(
                name=nome, email=f'{nome}@example.test', phone='+5511000000000',
                cep='00000-000', usuario=conta(nome), prefeitura=prefeitura,
            )

        cls.municipio = municipio(1)
        cls.outro = municipio(2)
        cls.origem = secretaria('origem', cls.municipio)
        cls.destino = secretaria('destino', cls.municipio)
        cls.externa = secretaria('externa', cls.outro)
        cls.cidadao = conta('cidadao')
        cls.oc = Ocorrencia.objects.create(
            prefeitura=cls.municipio, secretaria=cls.origem, categoria='PV',
            descricao='Ocorrência de teste', latitude=0, longitude=0,
            protocolo='202610-PAV-999', usuario=cls.cidadao,
        )
        cls.detalhe = reverse('frontend:ocorrencia_administrativa', args=[cls.oc.pk])
        cls.painel = reverse('frontend:dashboard')



class FluxoAdministrativoTests(DadosFluxoAdministrativo, TestCase):
    def test_escopo_no_painel_detalhe_e_api(self):
        for usuario, status in (
            (self.origem.usuario, 200), (self.municipio.usuario, 200),
            (self.destino.usuario, 404), (self.externa.usuario, 404),
            (self.outro.usuario, 404), (self.cidadao, 403),
        ):
            with self.subTest(usuario=usuario.pk):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.detalhe).status_code, status)
                if usuario != self.cidadao:
                    url = reverse('api-ocorrencia-detail', args=[self.oc.pk])
                    self.assertEqual(self.client.get(url).status_code, status)
                    self.assertEqual(self.client.get(self.painel).context['total'], int(status == 200))
        self.client.force_login(self.municipio.usuario)
        resposta = self.client.get(self.painel, {'secretaria': self.externa.pk})
        self.assertEqual(list(resposta.context['ocorrencias']), [])

    @patch('Ocorrencias.services.status_service.NotificacaoStatusEmailService.agendar')
    def test_atendimento_historico_e_evidencia_interna(self, agendar):
        self.client.force_login(self.origem.usuario)
        imagem = BytesIO()
        Image.new('RGB', (2, 2)).save(imagem, format='PNG')
        resposta = self.client.post(self.detalhe, {
            'acao': 'atendimento', 'descricao': 'Vistoria', 'observacao': 'Nota interna',
            'status': 'AT', 'foto': SimpleUploadedFile('teste.png', imagem.getvalue(), 'image/png'),
        })
        self.assertRedirects(resposta, self.detalhe)
        atendimento = Atendimento.objects.get(ocorrencia=self.oc)
        self.assertEqual(atendimento.responsavel, self.origem.usuario)
        self.assertEqual(atendimento.observacao, 'Nota interna')
        evento = self.oc.historico.get(status_novo='AT')
        self.assertEqual(evento.responsavel, self.origem.usuario)
        with self.assertRaises(ValidationError):
            evento.save()
        with self.assertRaises(ValidationError):
            evento.delete()
        agendar.assert_called_once()
        url = reverse('frontend:evidencia_atendimento', args=[atendimento.pk])
        resposta = self.client.get(url)
        self.assertEqual(b''.join(resposta.streaming_content), imagem.getvalue())
        for usuario, status in ((self.destino.usuario, 404), (self.cidadao, 403)):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, status)

    def test_transicao_invalida_e_post_cruzado(self):
        self.client.force_login(self.origem.usuario)
        dados = {'acao': 'atendimento', 'descricao': 'Vistoria', 'status': 'RE'}
        self.assertEqual(self.client.post(self.detalhe, dados).status_code, 400)
        with self.assertRaises(ValidationError):
            services.registrar_atendimento(self.origem.usuario, self.oc.pk, 'Vistoria', status='RE')
        self.client.force_login(self.destino.usuario)
        self.assertEqual(self.client.post(self.detalhe, dados).status_code, 404)
        self.assertEqual(self.client.post(self.painel, {
            'ocorrencia_id': self.oc.pk, 'novo_status': 'AT',
        }).status_code, 404)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.status, 'AB')
        self.assertFalse(self.oc.historico.exists())
        self.assertFalse(Atendimento.objects.exists())

    def test_transferencia_autorizacao_duplicidade_e_aceite(self):
        self.client.force_login(self.origem.usuario)
        dados = {'acao': 'transferencia', 'justificativa': 'Revisão técnica'}
        self.assertEqual(self.client.post(self.detalhe, {**dados, 'destino': self.externa.pk}).status_code, 400)
        dados['destino'] = self.destino.pk
        self.assertRedirects(self.client.post(self.detalhe, dados), self.detalhe)
        self.assertContains(self.client.post(self.detalhe, dados), 'Já existe', status_code=400)
        pedido = Transferencia.objects.get(ocorrencia=self.oc)
        self.assertEqual(pedido.solicitante, self.origem.usuario)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Transferencia.objects.create(
                ocorrencia=self.oc, origem=self.origem, destino=self.destino,
                solicitante=self.origem.usuario, justificativa='Outro pedido',
            )
        decidir = reverse('frontend:decidir_transferencia', args=[pedido.pk])
        for usuario in (self.origem.usuario, self.externa.usuario, self.municipio.usuario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.post(decidir, {'situacao': 'AC'}).status_code, 404)
        self.client.force_login(self.destino.usuario)
        self.assertContains(self.client.get(self.painel), dados['justificativa'])
        self.assertEqual(self.client.get(self.detalhe).status_code, 404)
        self.assertEqual(self.client.get(decidir).status_code, 405)
        self.assertRedirects(self.client.post(decidir, {'situacao': 'AC'}), self.painel)
        self.oc.refresh_from_db()
        pedido.refresh_from_db()
        self.assertEqual(self.oc.secretaria, self.destino)
        self.assertEqual(pedido.situacao, Transferencia.Situacao.ACEITA)
        self.assertEqual(pedido.decisor, self.destino.usuario)
        self.assertGreaterEqual(pedido.decidido_em, pedido.solicitado_em)
        self.assertEqual(self.client.get(self.detalhe).status_code, 200)
        with self.assertRaises(ValidationError):
            services.decidir_transferencia(self.destino.usuario, pedido.pk, 'RE')
        self.client.force_login(self.origem.usuario)
        self.assertEqual(self.client.get(self.detalhe).status_code, 404)

    def test_recusa_preserva_origem_e_libera_novo_pedido(self):
        pedido = services.solicitar_transferencia(self.municipio.usuario, self.oc.pk, self.destino.pk, 'Revisar')
        services.decidir_transferencia(self.destino.usuario, pedido.pk, 'RE')
        self.oc.refresh_from_db()
        pedido.refresh_from_db()
        self.assertEqual(self.oc.secretaria, self.origem)
        self.assertEqual(pedido.situacao, Transferencia.Situacao.RECUSADA)
        novo = services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Reavaliar')
        self.assertNotEqual(novo.pk, pedido.pk)

    def test_falha_ao_salvar_decisao_reverte_a_atribuicao(self):
        pedido = services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Revisar')
        with patch.object(Transferencia, 'save', side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                services.decidir_transferencia(self.destino.usuario, pedido.pk, 'AC')
        self.oc.refresh_from_db()
        pedido.refresh_from_db()
        self.assertEqual(self.oc.secretaria, self.origem)
        self.assertEqual(pedido.situacao, Transferencia.Situacao.PENDENTE)
