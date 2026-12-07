from django.db import transaction
from Secretaria.gestao import excluir_secretaria


@transaction.atomic
def excluir_prefeitura(prefeitura):
    for secretaria in prefeitura.secretarias.select_related('usuario').order_by('pk'):
        excluir_secretaria(secretaria)
    usuario = prefeitura.usuario
    prefeitura.delete()
    if usuario:
        usuario.is_active = False
        usuario.save(update_fields=['is_active'])
