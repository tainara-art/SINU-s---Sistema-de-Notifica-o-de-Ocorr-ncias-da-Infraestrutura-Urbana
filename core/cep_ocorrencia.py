"""Validação do CEP de ocorrências, compartilhada pelo formulário e API."""
import re
import requests
from django.core.cache import cache
from django.core.exceptions import ValidationError


def validar_cep_ocorrencia(valor):
    valor = str(valor or '').strip()
    if not re.fullmatch(r'[0-9]{5}-?[0-9]{3}', valor):
        raise ValidationError('Informe um CEP válido, com oito dígitos.')
    digitos = valor.replace('-', '')
    if digitos == '00000000':
        raise ValidationError('CEP inválido.')
    chave = 'sinus:cep:' + digitos
    existe = cache.get(chave)
    if existe is None:
        try:
            resposta = requests.get(f'https://viacep.com.br/ws/{digitos}/json/', timeout=(3, 5))
            resposta.raise_for_status()
            dados = resposta.json()
            if not isinstance(dados, dict):
                raise ValueError('Resposta inválida')
            if dados.get('erro') in (True, 'true', 'True'):
                existe = False
            elif str(dados.get('cep', '')).replace('-', '') == digitos:
                existe = True
            else:
                raise ValueError('Resposta inválida')
        except (requests.RequestException, ValueError):
            raise ValidationError('Não foi possível validar o CEP agora. Confira e tente novamente.')
        cache.set(chave, existe, timeout=86400 if existe else 300)
    if not existe:
        raise ValidationError('CEP não encontrado. Confira o endereço informado.')
    return digitos[:5] + '-' + digitos[5:]
