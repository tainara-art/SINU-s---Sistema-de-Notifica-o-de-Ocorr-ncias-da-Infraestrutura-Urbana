"""Testes sem banco para regras das transicoes do SINUs."""
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from Ocorrencias.models import StatusOcorrencia
from Ocorrencias.services.transicoes_status import TransicaoStatusService


class TransicoesStatusTests(SimpleTestCase):
    def test_todas_as_transicoes_permitidas(self):
        for anterior, destinos in TransicaoStatusService.PERMITIDAS.items():
            for novo in destinos:
                with self.subTest(anterior=anterior, novo=novo):
                    TransicaoStatusService.validar(anterior, novo)

    def test_todas_as_transicoes_proibidas(self):
        for anterior in StatusOcorrencia.values:
            for novo in StatusOcorrencia.values:
                if anterior == novo or novo in TransicaoStatusService.PERMITIDAS[anterior]:
                    continue
                with self.subTest(anterior=anterior, novo=novo):
                    with self.assertRaises(ValidationError):
                        TransicaoStatusService.validar(anterior, novo)

    def test_status_invalido(self):
        with self.assertRaises(ValidationError):
            TransicaoStatusService.validar('AB', 'XX')
        with self.assertRaises(ValidationError):
            TransicaoStatusService.validar('XX', 'EA')

    def test_mesmo_status_sem_movimentacao(self):
        TransicaoStatusService.validar('EA', 'EA')

    def test_reabertura_de_resolvida(self):
        TransicaoStatusService.validar('RE', 'AT')
