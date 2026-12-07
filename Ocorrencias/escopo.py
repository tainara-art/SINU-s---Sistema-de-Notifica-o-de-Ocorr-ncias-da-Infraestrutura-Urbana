from django.db.models import F, Q

from .models import Ocorrencia


def ocorrencias_institucionais(usuario):
    qs = Ocorrencia.objects.all()
    if not usuario.is_authenticated or not usuario.is_active:
        return qs.none()
    prefeitura = getattr(usuario, 'prefeitura', None)
    if prefeitura:
        return qs.filter(prefeitura=prefeitura).filter(
            Q(secretaria__isnull=True) | Q(secretaria__prefeitura=prefeitura)
        )
    secretaria = getattr(usuario, 'secretaria_vinculada', None)
    if secretaria:
        return qs.filter(secretaria=secretaria, prefeitura_id=F('secretaria__prefeitura_id'))
    return qs.none()
