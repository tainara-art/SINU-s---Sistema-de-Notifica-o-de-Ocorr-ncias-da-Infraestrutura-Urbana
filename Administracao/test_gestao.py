from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from Administracao import services
from Administracao.models import Transferencia
from Administracao.test_fluxo_administrativo import DadosFluxoAdministrativo
from Ocorrencias.models import Avaliacao, Ocorrencia
from Ocorrencias.notificacoes.eventos import publicar
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
from Ocorrencias.services.gestao import com_prazo, indicadores
from core.management.commands.regularizar_protocolos import Command as Regularizar
from Usuario.models import Usuario


class GestaoTests(DadosFluxoAdministrativo, TestCase):
    def test_revisao_prazo_historico_e_indicadores(self):
        services.revisar_prioridade(self.origem.usuario, self.oc.pk, 'U')
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.prazo_atendimento, self.oc.date_created + timedelta(hours=8))
        self.assertEqual(self.oc.registros_protocolo.get().responsavel, self.origem.usuario)
        services.revisar_prioridade(self.origem.usuario, self.oc.pk, 'U')
        self.assertEqual(self.oc.registros_protocolo.count(), 1)
        Ocorrencia.objects.filter(pk=self.oc.pk).update(prazo_atendimento=timezone.now()-timedelta(hours=1))
        self.client.force_login(self.municipio.usuario)
        painel = self.client.get(self.painel, {'prazo': 'atrasadas'})
        self.assertEqual(painel.context['atrasadas'], 1)
        self.assertEqual(len(painel.context['pagina']), 1)
        Ocorrencia.objects.filter(pk=self.oc.pk).update(status='RE')
        self.assertEqual(indicadores(com_prazo(Ocorrencia.objects.all()))['atrasadas'], 0)

    def test_prazo_manual_com_escopo_e_auditoria(self):
        novo = timezone.localtime(self.oc.date_created + timedelta(days=10)).replace(second=0, microsecond=0)
        self.client.force_login(self.origem.usuario)
        dados = {'acao': 'prazo', 'prazo': novo.strftime('%Y-%m-%dT%H:%M')}
        self.assertRedirects(self.client.post(self.detalhe, dados), self.detalhe)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.prazo_atendimento, novo)
        self.assertTrue(self.oc.registros_protocolo.filter(responsavel=self.origem.usuario).exists())
        self.client.force_login(self.externa.usuario)
        self.assertEqual(self.client.post(self.detalhe, dados).status_code, 404)

    def test_filtros_codigo_data_e_categoria(self):
        self.client.force_login(self.municipio.usuario)
        resposta = self.client.get(self.painel, {'codigo': self.oc.protocolo, 'categoria': 'PV'})
        self.assertEqual(list(resposta.context['pagina']), [self.oc])
        resposta = self.client.get(self.painel, {'data_inicio': '2099-01-01'})
        self.assertEqual(list(resposta.context['pagina']), [])
        resposta = self.client.get(self.painel, {'codigo': 'inexistente'})
        self.assertEqual(list(resposta.context['pagina']), [])

    def test_avaliacao_fechada_unica_do_autor(self):
        url = reverse('frontend:protocolo_detalhe', args=[self.oc.protocolo])
        dados = {'estrelas': 5, 'comentario': 'Resolvido'}
        self.client.force_login(self.cidadao)
        self.assertEqual(self.client.post(url, dados).status_code, 403)
        Ocorrencia.objects.filter(pk=self.oc.pk).update(status='RE')
        self.assertEqual(self.client.post(url, {'estrelas': 6}).status_code, 400)
        self.assertRedirects(self.client.post(url, dados), url)
        self.assertEqual(self.client.post(url, dados).status_code, 400)
        self.assertEqual(Avaliacao.objects.get().estrelas, 5)
        self.client.force_login(Usuario.objects.create_user(email='terceiro@example.test'))
        self.assertEqual(self.client.post(url, dados).status_code, 404)
        self.client.force_login(self.municipio.usuario)
        self.assertEqual(self.client.get(self.painel).context['satisfacao'], 5)
        self.client.force_login(self.outro.usuario)
        self.assertIsNone(self.client.get(self.painel).context['satisfacao'])

    def test_permissoes_crud_secretarias(self):
        api = APIClient()
        api.force_authenticate(self.municipio.usuario)
        lista = reverse('api-secretaria-list')
        url = reverse('api-secretaria-detail', args=[self.externa.pk])
        self.assertEqual({r['id'] for r in api.get(lista).data}, {self.origem.pk, self.destino.pk})
        for metodo in ['get', 'put', 'patch', 'delete']:
            self.assertEqual(getattr(api, metodo)(url).status_code, 404)
        propria = reverse('api-secretaria-detail', args=[self.origem.pk])
        self.assertEqual(api.patch(propria, {'prefeitura': self.outro.pk}).status_code, 400)
        self.assertEqual(api.patch(propria, {'usuario': self.cidadao.pk}).status_code, 400)
        self.assertEqual(api.patch(propria, {'name': 'Setor municipal'}).status_code, 200)
        self.client.force_login(self.municipio.usuario)
        self.assertEqual(self.client.get(reverse('frontend:secretaria_editar', args=[self.externa.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse('frontend:secretarias')), 'Setor municipal')

    def test_perfil_protegido_e_troca_obrigatoria(self):
        api = APIClient()
        api.force_authenticate(self.cidadao)
        resp = api.patch(reverse('api-usuario-perfil'), {'tipo_usuario': 'ADMIN', 'is_staff': True,
                         'is_superuser': True, 'prefeitura': self.municipio.pk})
        self.assertEqual(resp.status_code, 200)
        self.cidadao.refresh_from_db()
        self.assertFalse(self.cidadao.is_staff or self.cidadao.is_superuser)
        self.assertEqual(self.cidadao.tipo_usuario, 'USUARIO')
        conta = self.origem.usuario
        conta.must_change_password = True
        conta.save(update_fields=['must_change_password'])
        self.client.force_login(conta)
        self.assertRedirects(self.client.get(self.detalhe), reverse('frontend:alterar_senha'))

    @patch('Ocorrencias.notificacoes.eventos.FabricaEmailDjango')
    @patch('Ocorrencias.notificacoes.service.NotificacaoStatusEmailService.habilitado', return_value=True)
    def test_notificacoes_somente_apos_commit_e_sem_identidade_anonima(self, _, fabrica):
        enviar = fabrica.return_value.criar_adaptador.return_value.enviar
        with self.captureOnCommitCallbacks(execute=True):
            pedido = services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Triagem')
            enviar.assert_not_called()
        self.assertEqual({c.args[0] for c in enviar.call_args_list},
                         {self.origem.email, self.destino.email, self.cidadao.email})
        enviar.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            services.decidir_transferencia(self.destino.usuario, pedido.pk, Transferencia.Situacao.ACEITA)
        self.assertEqual(enviar.call_count, 3)
        self.oc.anonima = True
        enviar.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            publicar(self.oc, 'Registro', instituicoes=(self.origem,))
            with self.assertRaises(ValueError), transaction.atomic():
                publicar(self.oc, 'Rollback', instituicoes=(self.destino,))
                raise ValueError
        self.assertEqual([c.args[0] for c in enviar.call_args_list], [self.origem.email])

    def test_exclusao_municipal_preserva_auditoria_e_contas(self):
        from Prefeitura.services import excluir_prefeitura
        from django.db.models.deletion import ProtectedError
        with self.assertRaises(ProtectedError):
            excluir_prefeitura(self.municipio)
        self.origem.usuario.refresh_from_db()
        self.assertTrue(self.origem.usuario.is_active)
        self.assertTrue(self.municipio.secretarias.filter(pk=self.origem.pk).exists())

    def test_anonima_sem_protocolo_pode_ser_atendida_e_resolvida(self):
        oc = Ocorrencia.objects.create(prefeitura=self.municipio, secretaria=self.origem,
            categoria='ST', anonima=True, descricao='Sinal anônimo', latitude=0, longitude=0)
        CadastroOcorrenciaService.registrar(oc)
        self.assertIsNone(oc.protocolo)
        services.registrar_atendimento_em_aberto(self.origem.usuario, oc.pk, 'Análise', status='AT')
        services.concluir_ou_reabrir(self.origem.usuario, oc.pk, 'resolver', 'Concluído')
        oc.refresh_from_db()
        self.assertEqual(oc.status, 'RE')
        self.assertIsNone(oc.protocolo)
        self.assertFalse(oc.registros_protocolo.exists())
        Regularizar().handle(aplicar=True)
        oc.refresh_from_db()
        self.assertIsNone(oc.protocolo)

    def test_regularizacao_idempotente(self):
        Ocorrencia.objects.filter(pk=self.oc.pk).update(protocolo=None)
        Regularizar().handle(aplicar=False)
        self.oc.refresh_from_db()
        self.assertIsNone(self.oc.protocolo)
        for _ in range(2):
            Regularizar().handle(aplicar=True)
        self.oc.refresh_from_db()
        self.assertEqual(self.oc.protocolo, self.oc.registros_protocolo.get().codigo)


    @patch('Ocorrencias.notificacoes.service.NotificacaoStatusEmailService.habilitado', return_value=True)
    @patch('Ocorrencias.notificacoes.adapters.AdaptadorEmailDjango.enviar')
    def test_eventos_criacao_atendimento_resolucao_e_falha_de_envio(self, enviar, _):
        oc = Ocorrencia.objects.create(prefeitura=self.municipio, secretaria=self.origem,
            categoria='ST', usuario=self.cidadao, descricao='Sinal', latitude=0, longitude=0)
        with self.captureOnCommitCallbacks(execute=True):
            CadastroOcorrenciaService.registrar(oc)
        self.assertEqual(enviar.call_count, 2)
        enviar.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            services.registrar_atendimento(self.origem.usuario, oc.pk, 'Inspeção')
        self.assertEqual(enviar.call_count, 1)
        enviar.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            services.atualizar_status(self.origem.usuario, oc.pk, 'AT')
            services.atualizar_status(self.origem.usuario, oc.pk, 'AT')
        self.assertEqual(enviar.call_count, 1)
        enviar.reset_mock()
        enviar.side_effect = OSError('Falha simulada')
        with self.assertLogs('Ocorrencias.notificacoes', level='WARNING'), self.captureOnCommitCallbacks(execute=True):
            services.atualizar_status(self.origem.usuario, oc.pk, 'RE')
        oc.refresh_from_db()
        self.assertEqual(oc.status, 'RE')
        self.assertEqual(enviar.call_count, 1)

    def test_anonima_sem_avaliacao_mesmo_com_vinculo_legado(self):
        Ocorrencia.objects.filter(pk=self.oc.pk).update(status='RE', anonima=True)
        self.client.force_login(self.cidadao)
        url = reverse('frontend:protocolo_detalhe', args=[self.oc.protocolo])
        self.assertEqual(self.client.post(url, {'estrelas': 5}).status_code, 404)
        self.assertFalse(Avaliacao.objects.exists())


class ConcorrenciaTests(DadosFluxoAdministrativo, TransactionTestCase):
    def setUp(self):
        self.setUpTestData()

    def executar_em_paralelo(self, operacao):
        barreira = Barrier(2, timeout=15)
        def executar():
            close_old_connections()
            try:
                barreira.wait()
                return operacao()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = [pool.submit(executar) for _ in range(2)]
            return [f.result(timeout=25) for f in resultados]

    def test_transferencias_simultaneas(self):
        def solicitar():
            try:
                services.solicitar_transferencia(self.origem.usuario, self.oc.pk, self.destino.pk, 'Triagem')
            except ValidationError:
                return False
            return True
        self.assertCountEqual(self.executar_em_paralelo(solicitar), [True, False])
        self.assertEqual(Transferencia.objects.count(), 1)

    def test_protocolos_simultaneos(self):
        def cadastrar():
            oc = Ocorrencia.objects.create(prefeitura=self.municipio, categoria='ST', descricao='Sinal',
                                           latitude=0, longitude=0)
            CadastroOcorrenciaService.registrar(oc)
            self.assertEqual(oc.historico.count(), 1)
            self.assertEqual(oc.prioridade, 'A')
            return oc.protocolo
        self.assertEqual(len(set(self.executar_em_paralelo(cadastrar))), 2)
