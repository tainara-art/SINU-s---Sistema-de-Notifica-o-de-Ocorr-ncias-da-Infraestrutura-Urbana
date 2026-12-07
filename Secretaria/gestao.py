from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import Secretaria


def secretarias_gerenciaveis(usuario):
    if usuario.is_authenticated and usuario.is_active and not usuario.must_change_password:
        if usuario.is_staff or usuario.is_superuser:
            return Secretaria.objects.all()
        if hasattr(usuario, 'prefeitura'):
            return Secretaria.objects.filter(prefeitura=usuario.prefeitura)
    raise PermissionDenied


@transaction.atomic
def excluir_secretaria(secretaria):
    if secretaria.ocorrencias.exists():
        from django.db.models.deletion import ProtectedError
        raise ProtectedError('Há ocorrências atribuídas à secretaria.', [secretaria])
    usuario = secretaria.usuario
    secretaria.delete()
    if usuario:
        usuario.is_active = False
        usuario.save(update_fields=['is_active'])
