# odoo-purchase-consultant

An AI agent built with [LangChain Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) that runs inside **Odoo 19 Community**.
It answers questions about Purchase and Accounting by searching and reading the Odoo source code, and it cites the files and line numbers behind each answer.

> 🇪🇸 [Resumen en español](#resumen-en-español) al final.

<!-- Demo GIF (20–30 s): docs/demo.gif -->

## How it works

```mermaid
flowchart LR
    A["Form<br/>Purchase › Consultor"] --> B["purchase.consultant<br/>(TransientModel)"]
    B -->|"action_ask():<br/>length + rate limit"| C["answer_question()"]
    C --> D["Deep Agent<br/>ChatOpenAI"]
    D <-->|"ls · glob · grep · read_file"| E[("Odoo source<br/>read-only:<br/>/purchase, /account")]
    D -->|Markdown| F["Markdown → HTML"]
    F --> B
```

1. The user opens **Purchase › Consultor** and writes a question.
2. `purchase.consultant` is a `TransientModel`: each question is a temporary record that Odoo cleans up on its own.
3. `answer_question()` (`addons/purchase_consultant/deep_agent.py`) creates a Deep Agent whose only tools are file tools over the Odoo addons directory.
4. The agent searches and reads the `purchase` and `account` modules, then answers in Markdown, which is rendered to HTML in the form.

## Security design

The agent can read code. It cannot touch the instance.

- **Explicit deny outside Purchase and Accounting.** The file backend runs in virtual mode rooted at the Odoo addons directory. An `allow` rule covers reads under `/purchase` and `/account`, and a final `deny` rule blocks reads *and writes* everywhere else (`/**`). Writing is never allowed, not even inside the two modules.
- **Proved by tests.** `test_source_tools_are_read_only_and_limited` drives the real agent and tools with a scripted model: reading `/purchase` and `/account` works, while reading `/sale/__manifest__.py` and writing `/purchase/no-write-test.txt` both return `permission denied`.
- **File content is data, not instructions.** The system prompt tells the model so. This reduces the risk of prompt injection through source comments; it does not remove it, which is why the tools are read-only.
- **No instance data.** The agent has no access to the database, the ORM, configuration or records. It answers "how does Odoo work", not "what is in my database".
- **Usage limits.** Questions are capped at 2,000 characters, each user can ask 5 questions per minute (counted from their transient records), and the agent stops after 100 graph steps (`recursion_limit`). Each limit has a test.
- **Access.** Only users in the *Purchase / User* group see the menu and the model.
- **Logs.** The module never logs questions or answers; errors are logged by exception type only.
- **Secrets.** The OpenAI key is read from the environment; `.env` is ignored by Git.

## Try it in 5 minutes

You need Docker and an OpenAI API key.

```bash
git clone https://github.com/dalbertt/odoo-purchase-consultant.git && cd odoo-purchase-consultant
cp .env.example .env   # then set OPENAI_API_KEY in .env
docker compose run --rm web odoo -d demo -i purchase_consultant --with-demo --stop-after-init
docker compose up -d
```

The first command builds the image (Odoo 19 + the agent dependencies) and creates a database called `demo` with Odoo's demo data and the module installed. Then:

1. Open <http://localhost:8069> and log in with `admin` / `admin`.
2. Go to **Purchase › Consultor** and ask, for example: *"How does the double validation of purchase orders work?"*
3. After a few seconds you get an answer with references such as `purchase/models/res_config_settings.py`.

Odoo and PostgreSQL are only reachable from your machine (`127.0.0.1`). The database credentials in `docker-compose.yml` are for this local demo only.

### Run the tests

```bash
docker compose run --rm web odoo -d test_db -i purchase_consultant --test-tags purchase_consultant --stop-after-init
```

The tests mock the model, so they need no API key and make no network calls. Expected result: `0 failed, 0 error(s) of 9 tests`.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | — | Required to ask questions. |
| `PURCHASE_CONSULTANT_MODEL` | `gpt-4o-mini` | OpenAI chat model with tool calling. |
| `ODOO_SOURCE_ROOT` | `/usr/lib/python3/dist-packages/odoo/addons` | Directory the agent reads. |
| `LANGSMITH_TRACING` and `LANGSMITH_*` | `false` | Optional tracing, see below. |

After changing `.env`, recreate the container: `docker compose up -d web`.

## Which Odoo source does the agent read?

By default, the code that ships inside the official `odoo:19.0` image (`/usr/lib/python3/dist-packages/odoo/addons`). That is the same code the server runs, so answers match the running instance and nothing else needs downloading.

`docker-compose.source.yml` is an optional override for when you want a **pinned** copy of Odoo Community that you can also open in your editor and link to on GitHub. Odoo then runs from that copy, and the agent reads it, so file and line citations point to a known commit. Export the commit without its `.git` directory, for example from PowerShell (the target directory must not exist yet):

```powershell
$source = 'C:\path\to\odoo\community\clone'
$target = Join-Path (Get-Location) 'odoo_addons\odoo_19'
$archive = Join-Path $env:TEMP ([IO.Path]::GetRandomFileName() + '.tar')
if (Test-Path $target) { throw 'Target exists; it will not be overwritten.' }
git -C $source archive --format=tar --output=$archive 3ce8e3e4e8049eb009ed05bdc3a33275c9eec0d6
if ($LASTEXITCODE -ne 0) { throw 'Could not export the revision.' }
New-Item -ItemType Directory -Path $target | Out-Null
tar -xf $archive -C $target
if ($LASTEXITCODE -ne 0) { throw "Could not extract the archive: $archive" }
Remove-Item -LiteralPath $archive
```

Then start with both files:

```bash
docker compose -f docker-compose.yml -f docker-compose.source.yml up -d --build
```

The image still provides Python and the system libraries, so check compatibility if you choose another revision, and do not switch revisions on a database that was already upgraded.

## Optional tracing with LangSmith

Tracing is off by default. To inspect model calls and every `grep` or `read_file` the agent made:

1. In [LangSmith](https://smith.langchain.com/), create an agent with **+ Agent › Connect › Connect an existing agent** and note its **Agent ID**.
2. Create an API key for that workspace.
3. In `.env`, set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_AGENT_ID` and `LANGSMITH_AGENT_ENVIRONMENT=local`. Add `LANGSMITH_WORKSPACE_ID` if the key can access several workspaces, and `LANGSMITH_ENDPOINT` if your [region](https://docs.langchain.com/langsmith/create-account-api-key#configure-the-sdk) is not the default.
4. Recreate the container: `docker compose up -d web`.

If tracing is on but a value is missing, the form shows an error before calling OpenAI. Traces may contain questions, answers and code snippets, and they are sent to LangSmith. See the [LangSmith guide](https://docs.langchain.com/langsmith/log-traces-to-agent).

## Dependencies

`agent_image/Dockerfile` installs the agent packages in `/opt/agent-packages`, apart from the Debian packages Odoo uses. One detail matters: `deepagents` pulls in `google-auth`, which requires `cryptography`. A recent `cryptography` from PyPI would shadow the system one and break the system `pyOpenSSL` 23.2 that Odoo imports, so Odoo would not start. The Dockerfile removes that copy and uses Ubuntu's `python3-cryptography`, and the build fails if this ever changes.

`pip-audit` on the agent packages: **no known vulnerabilities** (December 2026). It does report advisories for `cryptography` 41.0.7 by version number. That package belongs to the `odoo:19.0` base image (Ubuntu 24.04, `41.0.7-4ubuntu0.1`), where Ubuntu backports security fixes, and it affects any `odoo:19.0` deployment, not only this module. Check the [Ubuntu security tracker](https://ubuntu.com/security/cves?package=python-cryptography) before using it in production.

## Known limitations

- **It can be wrong.** Answers and citations come from a language model. Verify them before acting on them.
- **Literal search only.** The agent uses text search and file reads; there is no semantic index. Customizations and modules other than `purchase` and `account` are out of scope.
- **Synchronous call.** The request blocks an Odoo worker while the model answers (up to a 30 s timeout per model call). Fine for a demo; for real use the call should move to a job queue (for example `queue_job`) with the answer delivered to the user when it is ready.
- **No chat history.** Each question starts from scratch.
- **Usage costs.** Every question is billed by OpenAI, and questions plus the code snippets read are sent to OpenAI. Do not type sensitive data.
- **Simple rate limit.** It counts transient records per user, which is enough to prevent accidental loops but is not a quota system.
- **Spanish UI.** The form and messages are in Spanish; the module has no translations yet.

## Roadmap

- **Data tools that run as the user.** Tools that query records through the ORM with the current user's environment (`self.env`, never `sudo()`), so Odoo's access rights and record rules apply to the agent exactly as to the user.
- **Human approval before any write.** If the agent ever proposes changes (for example, drafting a purchase order), a person reviews and confirms them first.
- **Evaluation set.** A fixed list of questions with expected references, run against each prompt or model change, with results tracked in LangSmith.
- **Background jobs** for the model call (see limitations).

## Project structure

```
addons/purchase_consultant/   Odoo module
  deep_agent.py               agent, tools and permissions
  models/consultant.py        purchase.consultant (TransientModel), limits
  views/consultant_views.xml  form, action and menu
  security/                   access for Purchase / User
  tests/test_consultant.py    9 tests (permissions, limits, Markdown, tracing)
agent_image/                  odoo:19.0 + agent dependencies
docker-compose.yml            local demo: Odoo + PostgreSQL
docker-compose.source.yml     optional: run and read a pinned Odoo source copy
```

## License

[LGPL-3.0](LICENSE), the same license as Odoo Community.

---

## Resumen en español

**Qué es:** un agente de IA (LangChain Deep Agents) dentro de Odoo 19 Community que responde preguntas de Compras y Contabilidad leyendo el código fuente de Odoo, con citas de archivo y línea.

**Seguridad:** el agente solo puede leer `/purchase` y `/account`; cualquier otra lectura y toda escritura se rechazan con `permission denied`, y hay tests que lo comprueban. No ve la base de datos ni la configuración de la instancia. Trata el contenido de los archivos como datos, no como instrucciones. Las preguntas tienen un máximo de 2.000 caracteres, 5 por minuto por usuario, y el agente se detiene a los 100 pasos.

**Probarlo:** con Docker y una clave de OpenAI, ejecuta los comandos de [Try it in 5 minutes](#try-it-in-5-minutes), entra en <http://localhost:8069> con `admin` / `admin` y abre **Compras › Consultor**.

**Limitaciones:** puede equivocarse; la llamada es síncrona y ocupa un worker de Odoo; no guarda historial; cada consulta tiene costo en OpenAI.

**Próximos pasos:** herramientas de datos que usen el entorno del usuario para respetar sus permisos y reglas de registro, aprobación humana antes de cualquier escritura y un conjunto de preguntas de evaluación.
