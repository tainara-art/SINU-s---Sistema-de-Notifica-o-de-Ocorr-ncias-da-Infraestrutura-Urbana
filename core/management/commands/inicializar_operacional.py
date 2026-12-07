"""Cadastro inicial sem ocorrências, contas de cidadãos ou históricos fictícios."""
from getpass import getpass
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import connection, transaction
from core.choices import CategoriaOcorrencia
from Prefeitura.models import Prefeitura
from Secretaria.models import Secretaria
from Usuario.models import Usuario
from Ocorrencias.models import Ocorrencia
from Ocorrencias.services.cadastro_service import CadastroOcorrenciaService

DOMINIO = '@sinus.example.invalid'
CEP = '13600-790'
TELEFONE = '+551935473000'  # contato geral do Paço Municipal; confirmar os contatos por unidade
# Mapeamento inicial proposto, a ser aprovado pelo município.
UNIDADES = (
    ('obras', 'Secretaria de Obras', 'PV', ['OS', 'IP', 'SB']),
    ('ambiente', 'Secretaria de Meio Ambiente', 'AP', ['LU', 'AS']),
    ('transito', 'Secretaria de Trânsito', 'ST', []),
)
PERFIS = ('admin', 'cidade', 'obras', 'ambiente', 'transito')

@transaction.atomic
def criar_cadastros(senhas, emails):
    if Usuario.objects.exists() or Prefeitura.objects.exists() or Secretaria.objects.exists() or Ocorrencia.objects.exists():
        raise CommandError('Banco não vazio. Inicialização cancelada; nenhum registro será sobrescrito.')
    if set(senhas) != set(PERFIS) or set(emails) != set(PERFIS):
        raise CommandError('Perfis iniciais incompletos.')
    if len(set(senhas.values())) != len(PERFIS) or len({x.lower() for x in emails.values()}) != len(PERFIS):
        raise CommandError('Cada perfil deve possuir senha e e-mail distintos.')
    nomes = {'admin': 'Administração SINUs', 'cidade': 'Prefeitura de Araras',
             **{chave: nome for chave, nome, _, _ in UNIDADES}}
    contas = {}
    for chave in PERFIS:
        email = emails[chave].strip().lower()
        validate_email(email)
        tipo = 'ADMIN' if chave == 'admin' else 'PREFEITURA' if chave == 'cidade' else 'SECRETARIA'
        candidato = Usuario(email=email, name=nomes[chave], phone=TELEFONE, cep=CEP, tipo_usuario=tipo)
        validate_password(senhas[chave], user=candidato)
        criar = Usuario.objects.create_superuser if chave == 'admin' else Usuario.objects.create_user
        contas[chave] = criar(email=email, password=senhas[chave], name=nomes[chave],
                               phone=TELEFONE, cep=CEP, tipo_usuario=tipo, must_change_password=False)
    prefeitura = Prefeitura.objects.create(name='Prefeitura de Araras', company_name='Município de Araras',
        trade_name='Prefeitura de Araras', cnpj='44215846000114', cep=CEP,
        email=contas['cidade'].email, usuario=contas['cidade'])
    for chave, nome, principal, extras in UNIDADES:
        Secretaria.objects.create(name=nome, email=contas[chave].email, usuario=contas[chave],
            phone=TELEFONE, cep=CEP, prefeitura=prefeitura, categoria=principal, categorias_adicionais=extras)
    for categoria in CategoriaOcorrencia.values:
        esperada = next((chave for chave, _, principal, extras in UNIDADES if categoria in [principal, *extras]), None)
        destino = CadastroOcorrenciaService.secretaria_responsavel(prefeitura, categoria)
        if not esperada or not destino or destino.usuario_id != contas[esperada].pk:
            raise CommandError('Falha na cobertura das categorias. Inicialização revertida.')
    return contas

class Command(BaseCommand):
    help = 'Inicializa somente sinus_producao vazio, com senhas interativas e 8 categorias.'

    def add_arguments(self, parser):
        parser.add_argument('--contatos-reais', action='store_true', help='Solicita e-mails distintos e autorizados; sem a opção usa logins internos .invalid.')

    def handle(self, *args, **options):
        if connection.settings_dict['NAME'] != 'sinus_producao' or connection.vendor != 'postgresql':
            raise CommandError('Este comando só pode ser executado no PostgreSQL sinus_producao.')
        with connection.cursor() as cursor:
            cursor.execute('SELECT current_database()')
            if cursor.fetchone()[0] != 'sinus_producao':
                raise CommandError('Conexão aponta para outro banco.')
        if Usuario.objects.exists() or Prefeitura.objects.exists() or Secretaria.objects.exists() or Ocorrencia.objects.exists():
            raise CommandError('Banco não vazio. Nada foi sobrescrito.')
        self.stdout.write('Inicialização: Prefeitura de Araras e três secretarias, sem ocorrências fictícias.')
        self.stdout.write('A distribuição das categorias e os contatos devem ser homologados pelo município antes do uso público.')
        emails = {nome: nome + DOMINIO for nome in PERFIS}
        if options['contatos_reais']:
            for nome in PERFIS:
                email = input(f'E-mail autorizado de {nome}: ').strip().lower()
                try:
                    validate_email(email)
                except ValidationError as exc:
                    raise CommandError('E-mail inválido; nada foi cadastrado.') from exc
                if email.endswith(('.invalid', '.test', '.example', '.localhost')):
                    raise CommandError('Use endereços reais e autorizados.')
                emails[nome] = email
        senhas = {}
        for nome in PERFIS:
            senha = getpass(f'Senha de {emails[nome]}: ')
            if senha != getpass('Confirme a senha: '):
                raise CommandError('Senhas não conferem; nada foi cadastrado.')
            senhas[nome] = senha
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_xact_lock(%s)', (71834002,))
                contas = criar_cadastros(senhas, emails)
        except ValidationError as exc:
            raise CommandError('Senha ou cadastro inválido: ' + '; '.join(exc.messages)) from exc
        self.stdout.write(self.style.SUCCESS('Cadastros criados; 0 ocorrências; 8/8 categorias encaminhadas.'))
        for nome in PERFIS:
            self.stdout.write(f'{nome}: {contas[nome].email}')
        if not options['contatos_reais']:
            self.stdout.write('Logins .invalid são locais e não recebem mensagens. Não abra o sistema ao público antes de confirmar contatos e responsabilidades.')
