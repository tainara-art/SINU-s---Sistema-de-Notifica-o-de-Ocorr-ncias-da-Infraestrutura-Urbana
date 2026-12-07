from getpass import getpass
import os

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from Administracao import services
from Ocorrencias.models import Ocorrencia
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService
from Ocorrencias.services.gestao import avaliar
from Ocorrencias.notificacoes.service import NotificacaoStatusEmailService
from Prefeitura.models import Prefeitura
from Secretaria.models import Secretaria
from Usuario.models import Usuario


class Command(BaseCommand):
    help = 'Cria os quatro perfis e ocorrências fictícias no banco dedicado sinus_demo.'

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.DATABASES['default']['NAME'] != 'sinus_demo':
            raise CommandError('Selecione o banco de apresentação sinus_demo.')
        if NotificacaoStatusEmailService.habilitado() and os.getenv('SINUS_EMAIL_MODO', 'console').lower() != 'console':
            raise CommandError('Use o modo console para os dados de demonstração.')
        dominio = '@sinus.example.invalid'
        contas = {}
        senha = None
        for nome, tipo in [('cidade', 'PREFEITURA'), ('obras', 'SECRETARIA'), ('ambiente', 'SECRETARIA'),
                           ('transito', 'SECRETARIA'), ('cidadao', 'USUARIO'), ('admin', 'ADMIN')]:
            email = nome + dominio
            usuario = Usuario.objects.filter(email=email).first()
            if usuario is None:
                if senha is None:
                    senha = os.getenv('SINUS_DEMO_SENHA') or getpass('Senha inicial dos perfis fictícios: ')
                    validate_password(senha)
                criar = Usuario.objects.create_superuser if tipo == 'ADMIN' else Usuario.objects.create_user
                usuario = criar(email=email, password=senha, tipo_usuario=tipo, name=nome.title() + ' Demo')
            if usuario.tipo_usuario != tipo:
                raise CommandError('Uma conta fictícia já existe com perfil diferente.')
            contas[nome] = usuario
        cidade, _ = Prefeitura.objects.get_or_create(email='cidade'+dominio, usuario=contas['cidade'], defaults={
            'name': 'Município de Demonstração', 'company_name': 'Prefeitura fictícia',
            'trade_name': 'Cidade Demo', 'cnpj': '00000000000000', 'cep': '00000-000',
        })
        unidades = {}
        for nome, categoria in [('obras', 'PV'), ('ambiente', 'AP'), ('transito', 'ST')]:
            unidades[nome], _ = Secretaria.objects.get_or_create(
                prefeitura=cidade, usuario=contas[nome], email=nome+dominio,
                defaults={'name': nome.title()+' Demo', 'categoria': categoria,
                          'phone': '+5511000000000', 'cep': '00000-000'},
            )
        for categoria, nome, descricao, fase in [
            ('PV', 'obras', 'Pavimento irregular na via de demonstração', 'AB'),
            ('AP', 'ambiente', 'Manutenção de praça fictícia', 'AT'),
            ('ST', 'transito', 'Sinalização reposta no cruzamento fictício', 'RE'),
        ]:
            oc, criada = Ocorrencia.objects.get_or_create(prefeitura=cidade, descricao=descricao,
                usuario=contas['cidadao'], defaults={'categoria': categoria, 'secretaria': unidades[nome],
                'latitude': '-22.35', 'longitude': '-47.38'})
            if criada:
                CadastroOcorrenciaService.registrar(oc)
                if fase == 'AB':
                    services.solicitar_transferencia(contas[nome], oc.pk, unidades['transito'].pk,
                                                     'Verificar sinalização junto ao pavimento.')
                else:
                    services.registrar_atendimento(contas[nome], oc.pk, 'Vistoria demonstrativa.', status='AT')
                if fase == 'RE':
                    services.atualizar_status(contas[nome], oc.pk, 'RE')
                    avaliar(contas['cidadao'], oc.protocolo, 5, 'Atendimento demonstrativo.')
        self.stdout.write('Demonstração disponível. Contas: '+', '.join(u.email for u in contas.values()))
