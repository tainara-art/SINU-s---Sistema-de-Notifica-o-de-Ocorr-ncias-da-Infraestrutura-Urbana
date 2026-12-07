# SINUs

Execute o `manage.py` da raiz. Ele carrega `app.settings`, os templates de `frontend`, as rotas REST em `/api/` e o Django Admin em `/admin/`. A árvore `SINUs_final/` contém uma cópia versionada com seu próprio `manage.py` e suas próprias configurações.

## Configuração do ambiente Django

Use um Python compatível com as dependências de `requirements.txt`, incluindo `psycopg[binary]`. Exporte no processo as variáveis de `.env.example`. O Django lê o ambiente do processo. Caso use um arquivo `.env` local, carregue-o no ambiente antes de iniciar.

- `DJANGO_SECRET_KEY` deve conter a chave da instalação. A troca dessa chave pode invalidar sessões e tokens existentes.
- `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD` são obrigatórias. `POSTGRES_HOST` e `POSTGRES_PORT` assumem `localhost` e `5432`. Use um banco e um usuário dedicados ao SINUs. `db.sqlite3` permanece como arquivo legado.
- `GEMINI_API_KEY` habilita a análise automática no envio da foto. `GEMINI_MODEL` permite selecionar o modelo configurado no serviço. O formulário continua disponível para preenchimento manual quando a análise falha. A rota de análise é usada também pelo formulário anônimo.
- `Integrations/ia/` contém os adaptadores, cliente, factories e validação usados pela API. Guarde experimentos privados em `Integrations/ia/local/` ou em arquivos `*.local.py`.

Com o ambiente configurado, `python manage.py check` verifica a inicialização e as rotas. Para `makemigrations --check --dry-run`, use um ambiente isolado, pois o comando pode consultar o histórico no banco configurado. Os testes em `frontend.tests` usam dados simulados e exercitam templates, estáticos, restrições de acesso e o contrato da API de análise com mock.

## Revisão de arquivos locais já versionados

O `.gitignore` cobre ambientes virtuais, caches, uploads, saída de arquivos estáticos e SQLite local. Para revisar o que ainda está no índice e simular a retirada, use estes comandos da raiz:

```powershell
git ls-files -ci --exclude-standard
git diff --cached --stat -- media SINUs_final/media ':(glob)**/__pycache__/**'
git rm -n --cached -- db.sqlite3
git rm -n -r --cached -- SINUs_final/media
```
