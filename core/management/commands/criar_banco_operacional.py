"""Cria apenas um banco novo, sem apagar ou modificar bancos existentes."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
import psycopg
from psycopg import sql

class Command(BaseCommand):
    help = 'Cria sinus_producao vazio; nunca apaga ou reutiliza banco existente.'
    requires_system_checks = []

    def handle(self, *args, **options):
        cfg = settings.DATABASES['default']
        if cfg['NAME'] != 'sinus_producao' or cfg['ENGINE'] != 'django.db.backends.postgresql':
            raise CommandError('Defina POSTGRES_DB=sinus_producao antes de executar.')
        try:
            with psycopg.connect(dbname='postgres', user=cfg['USER'], password=cfg['PASSWORD'],
                                 host=cfg['HOST'], port=cfg['PORT'], connect_timeout=10, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute('SELECT 1 FROM pg_database WHERE datname = %s', (cfg['NAME'],))
                    if cur.fetchone():
                        raise CommandError('sinus_producao já existe. Nenhum dado foi alterado; não será zerado automaticamente.')
                    cur.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(cfg['NAME'])))
        except psycopg.Error as exc:
            raise CommandError('Não foi possível criar o banco. Confira conexão e permissão CREATEDB.') from exc
        self.stdout.write(self.style.SUCCESS('Banco sinus_producao criado. Execute migrate antes de inicializar os cadastros.'))
