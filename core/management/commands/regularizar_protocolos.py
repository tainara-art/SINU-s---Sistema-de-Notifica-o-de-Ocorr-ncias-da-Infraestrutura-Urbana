from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from Ocorrencias.models import Ocorrencia, RegistroProtocolo
from Ocorrencias.services.protocolo_service import ProtocoloService


class Command(BaseCommand):
    help = 'Lista ocorrências sem protocolo. --aplicar regulariza os códigos preservando o histórico.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true')

    def handle(self, *args, **options):
        pendentes = Ocorrencia.objects.filter(anonima=False).filter(Q(protocolo__isnull=True) | Q(protocolo=''))
        self.stdout.write(f'Ocorrências sem protocolo: {pendentes.count()}')
        if options['aplicar']:
            for pk in pendentes.order_by('pk').values_list('pk', flat=True).iterator():
                with transaction.atomic():
                    oc = Ocorrencia.objects.select_for_update().get(pk=pk)
                    if oc.anonima or oc.protocolo:
                        continue
                    codigos = list(oc.registros_protocolo.filter(
                        tipo_acao=RegistroProtocolo.TipoAcao.CRIACAO
                    ).values_list('codigo', flat=True)[:2])
                    if len(codigos) > 1:
                        raise CommandError(f'Ocorrência {pk} possui múltiplos registros iniciais. Revise.')
                    if codigos:
                        oc.protocolo = codigos[0]
                        oc.save(update_fields=['protocolo'])
                    else:
                        ProtocoloService.registrar_criacao(oc)
