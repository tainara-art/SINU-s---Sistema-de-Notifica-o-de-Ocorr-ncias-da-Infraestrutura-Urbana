from unittest.mock import patch
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from core.cep_ocorrencia import validar_cep_ocorrencia

class CepOcorrenciaTests(SimpleTestCase):
    def test_formato_invalido(self):
        for valor in ('', '123', '00000000', 'abc12345'):
            with self.assertRaises(ValidationError):
                validar_cep_ocorrencia(valor)

    @patch('core.cep_ocorrencia.requests.get')
    def test_cep_existente_e_inexistente(self, get):
        cache.delete_many(['sinus:cep:13600790', 'sinus:cep:99999999'])
        self.addCleanup(cache.delete_many, ['sinus:cep:13600790', 'sinus:cep:99999999'])
        get.return_value.json.return_value = {'cep': '13600-790'}
        self.assertEqual(validar_cep_ocorrencia('13600790'), '13600-790')
        get.return_value.json.return_value = {'erro': True}
        with self.assertRaises(ValidationError):
            validar_cep_ocorrencia('99999999')
