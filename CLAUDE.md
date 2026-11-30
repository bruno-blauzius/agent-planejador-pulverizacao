# CLAUDE.md

Guia para o Claude Code trabalhar neste repositório. Leia este arquivo inteiro antes de qualquer tarefa. Visão geral, diagramas e roadmap estão no [README.md](./README.md).

## Contexto

Monorepo de estudo de agentes de IA para o agro, mantido por um arquiteto de software que trabalha com Clean Architecture, SOLID, padrões de projeto e Clean Code. Arquitetura não é opcional aqui: uma solução que funciona mas viola as regras abaixo não está pronta.

- `services/spray-planner` — agente Python (LangGraph) que planeja janelas de pulverização
- `services/label-advisor` — agente RAG Python que responde sobre bulas e boletins técnicos
- `services/api` — API em Go: BFF do front, dona dos dados de talhões e aplicações
- `web` — front-end em Nuxt + Vue
- `infra/` — Postgres local (`infra/docker/postgres/`: `postgresql.conf` e scripts de init), a parte do produto no Keycloak (`infra/keycloak/`: clients, roles e grupos do `agentes-agro` no realm `inceres`, com o script que os aplica) e Terraform (`infra/terraform/`: bucket S3 dos documentos de proprietário, ADR 0020; `apply` só manual, com credenciais do time)
- `docs/projetos/` — o problema, as fases e a definição de pronto de cada agente
- `docs/adr/` — decisões arquiteturais (ADRs 0007–0026 cobrem pre-commit, API Go, Docker/Postgres, contrato-primeiro no front, Vuetify, MapLibre, empresas/papéis, PostGIS+pgvector, identidade de usuários com o SSO Inceres (Keycloak), protocolo do planejador, busca sem acento (`unaccent`), Shapefile, malha municipal do IBGE, documentos de proprietário no S3 relevo do talhão por modelo de elevação — aceito e implementado — e chuva, solo e trafegabilidade do talhão — proposto; fases 0 a 2 implementadas: domínio, contrato, front com mock e a API com pluviômetros, leituras, vistorias, perfil de solo e Open-Meteo; da fase 4, o histórico diário `soil_state_history` e os logs `weather.unavailable` e `soil_history.run`; 0023 a 0026, propostos: agente do planejador com LangChain, LangGraph e LangSmith, calculadora de aptidão com janelas agrupadas, indicação do método de aplicação e a conversa de ponta a ponta, em que a API envia ao agente o retrato dos talhões da tela)
- `docs/arquitetura/` — probes de Kubernetes e o DER da API (`der-api.md`)
- **Infra compartilhada fora deste repositório:** `C:\Projetos\Inceres\infra-docker` (não é git; sobe com `./up.sh`) hospeda Kafka, RabbitMQ, Redis, o **Kong** (API gateway, `http://localhost:8100`, `http://kong:8000` na rede; rotas deste produto em `kong/kong.yml` de lá: `/agro/api`, `/agro/spray-planner` e `/agro/label-advisor`; o front não passa pelo gateway) e o **Keycloak** (SSO Inceres, realm `inceres`, `http://localhost:8180`; `http://keycloak:8080` na rede `inceres-infra`) com o banco dedicado `db-keycloak`. Este repositório não sobe Keycloak nem banco dele.
- `docs/dominio/` — regras do domínio (ex.: condições de pulverização)
- `.claude/` — skills, subagentes e comandos do projeto (ver "Skills, agentes e comandos do projeto")

## Idioma

- Converse, explique e escreva documentação em **português do Brasil**.
- Código, identificadores, nomes de arquivos e mensagens de log em **inglês**. Use o glossário no final deste arquivo para traduzir termos do domínio de forma consistente.
- Commits: Conventional Commits, descrição em português, escopo do serviço. Ex.: `feat(spray-planner): adiciona regra de rajada de vento`.

---

## Regras de arquitetura (obrigatórias)

### Todos os serviços

- **Regra de dependência:** dependências apontam sempre para dentro (`adapters` → `application` → `domain`). Nunca o contrário.
- **Composição em um único lugar:** dependências são montadas apenas na raiz de composição (`main.py` no Python, `cmd/api/main.go` no Go). Nada de instanciar adaptadores dentro de casos de uso.
- **Injeção pelo construtor.** Sem singletons, sem estado global, sem service locator.
- **Cada dado tem um único dono.** Serviços conversam por HTTP com contrato; nunca acessam o banco de outro serviço.
- **Valores de negócio são configuração**, não números mágicos (limites de Delta T, vento, chuva, top-k da busca, etc.).

### Serviços Python (`spray-planner`, `label-advisor`)

Camadas em `src/<pacote>/`:

| Camada | Permitido importar | Proibido importar |
|---|---|---|
| `domain/` | biblioteca padrão (`dataclasses`, `enum`, `datetime`, `decimal`) | qualquer framework ou biblioteca externa, incluindo Pydantic |
| `application/` | `domain`, biblioteca padrão | LangChain, LangGraph, FastAPI, httpx, SQLAlchemy, Pydantic |
| `adapters/` | tudo acima e bibliotecas externas | — |

- Entidades e objetos de valor do domínio são `@dataclass(frozen=True)` sempre que possível; objetos de valor validam a si mesmos no construtor.
- Portas são `typing.Protocol`, pequenas e específicas (ISP). Prefira `FieldReader` e `ApplicationWriter` a um `FieldRepository` genérico.
- Um caso de uso por classe, com um único método público `execute`. Entrada e saída por DTOs (`dataclass`) da camada `application`.
- Pydantic é usado apenas na borda: schemas do FastAPI, configurações (`pydantic-settings`) e validação de saída do LLM.

### Regras específicas de agentes

Estas regras existem porque agentes falham de forma silenciosa. Siga à risca:

1. **LangChain e LangGraph vivem apenas em `adapters/`.** O agente é um adaptador de entrada (`adapters/inbound/agent/`); o LLM usado para gerar respostas no RAG é um adaptador de saída (`adapters/outbound/llm/`).
2. **Regra determinística nunca vai para o prompt.** Delta T, vento, chuva, intervalo entre aplicações e capacidade operacional são calculados no `domain` e testados sem LLM. O prompt não deve pedir ao modelo para fazer contas.
3. **Ferramentas são finas:** validam a entrada, chamam um caso de uso, serializam a saída. Nenhuma regra de negócio dentro da função da ferramenta.
4. **Saída de ferramenta é compacta.** Devolva janelas agrupadas e resumos, nunca a previsão horária crua de vários dias.
5. **Nenhuma ferramenta executa SQL ou código livre** gerado pelo modelo.
6. **Ferramentas que escrevem dados exigem interrupção para aprovação humana** (interrupt do LangGraph).
7. **Prompts e descrições de ferramentas ficam em arquivos versionados** em `adapters/inbound/agent/prompts/`, não em strings espalhadas pelo código.
8. **Toda resposta do `label-advisor` cita documento e página.** Se os trechos recuperados não sustentam a resposta, o agente recusa. Nunca relaxe essa regra para melhorar o placar.
9. **Falhas externas geram resposta honesta.** API de clima ou serviço fora do ar resulta em erro tratado e informado ao usuário, nunca em resposta inventada.

### Serviço Go (`services/api`)

- Layout: `cmd/api` (composição), `internal/domain`, `internal/usecase`, `internal/adapter/{http,postgres,agentclient}`, `internal/platform`.
- **Interfaces são declaradas no pacote que as consome** (em `usecase`), não no pacote que as implementa.
- `context.Context` é sempre o primeiro parâmetro de funções que fazem I/O.
- Erros são retornados e embrulhados com `fmt.Errorf("...: %w", err)`; erros de domínio são valores sentinela ou tipos próprios, checados com `errors.Is`/`errors.As`. Sem `panic` fora da inicialização.
- Roteamento com `net/http` da biblioteca padrão. Acesso a dados com pgx + sqlc; migrações com golang-migrate.
- Logs estruturados com `log/slog`.
- Probes de Kubernetes ficam em /health/live, /health/startup e /health/ready; liveness nunca consulta dependências.
- O contrato em `api/openapi.yaml` é atualizado **junto** com qualquer mudança de endpoint.
- Endpoints consumidos pelos agentes são somente leitura, exceto o de registro de aplicação, que só é chamado após aprovação humana.
- **Empresa é o tenant (ADR 0013).** Todo dado de negócio pertence a uma `Company`; todo endpoint e toda consulta filtram pela empresa do usuário e aplicam papel e escopo de fazendas. A API **aplica a autorização em toda requisição**: `GET /auth/me` devolve `role`, `company`, `farm_scope` e `permissions`, e ações proibidas respondem `403`.
- **Identidade e papéis vêm do Keycloak (ADR 0015).** Login e conta são do SSO Inceres (realm `inceres`, client `agentes-agro`). O papel e as permissões vêm do token (*client roles* `resource_access.agentes-agro.roles`); `users.role` é só projeção. Empresa, escopo de fazendas e status no produto são da API. A tabela papel → permissões mora no `openapi.yaml` (`Permission`) **e** em `infra/keycloak/agentes-agro.json`; `make keycloak-test` falha se divergirem, e `make keycloak` aplica a mudança no Keycloak.

### Banco de dados (PostgreSQL)

Vale para `services/api` e `services/label-advisor`. Detalhes e justificativas no ADR 0009; a skill `dba-postgres-senior` aprofunda.

- **Um banco por serviço** (`api`, `label_advisor`), com dois papéis cada: `<svc>_migrator` (dono; só DDL/migrações) e `<svc>_app` (runtime; só DML). O serviço nunca executa DDL em runtime nem usa o papel `migrator` ou superusuário.
- **Migrações** com golang-migrate (`services/api/migrations/`) e Alembic (`services/label-advisor/alembic/`). Imutáveis depois de aplicadas, com `up` e `down` testados, compatíveis com a versão anterior da aplicação (expand/contract para mudança incompatível) e com índices em tabelas existentes criados com `CONCURRENTLY`.
- **Extensões exigem superusuário** e são criadas em `infra/docker/postgres/init/`, não em migrações. A imagem (`infra/docker/postgres/Dockerfile`) traz pgvector e PostGIS (ADR 0014): `vector` fica em `label_advisor` e `postgis` em `api`. Extensão nova exige ADR.
- **Tenant no schema:** tabela de negócio da `api` tem `company_id NOT NULL`, índices compostos começam por `company_id`, e consultas sempre filtram por ele, com teste de isolamento entre empresas.
- **SQL só parametrizado.** Nunca concatene valores em SQL; nenhuma ferramenta de agente executa SQL gerado pelo modelo.
- **Integridade no banco** (`NOT NULL`, `CHECK`, `UNIQUE`, FK, tipos corretos: `timestamptz`, `numeric` para dose e área). **Regra de negócio e política agronômica não ficam em trigger, view ou função SQL.**
- No `label-advisor`, todo chunk guarda documento e página (`NOT NULL`), para que a resposta sempre possa citá-los.
- Mudança de schema que altera a resposta da API atualiza o `openapi.yaml` na mesma entrega.

### Front-end (`web`)

- Nuxt 4, Vue 3 com `<script setup lang="ts">` e Composition API. TypeScript em modo strict.
- Componentes não fazem chamadas HTTP. Chamadas ficam em `app/services/`, consumidas por composables ou stores Pinia.
- Componentes de apresentação recebem props e emitem eventos; lógica reutilizável vai para `composables/`.
- O front fala **apenas** com `services/api`. Nunca chame os serviços Python diretamente.
- Biblioteca de componentes: **Vuetify**, tematizada para o design do Figma (ADR 0011). Mapas: **MapLibre GL JS** (ADR 0012).
- Contrato primeiro (ADR 0010): enquanto a API não implementa um endpoint, o front usa serviços em memória que seguem o `openapi.yaml` (`NUXT_PUBLIC_API_MOCK=true` troca tudo; `NUXT_PUBLIC_API_MOCK_PENDING=true` usa a API real e o mock só nos endpoints ainda `planned`; ambos só em build de desenvolvimento). Endpoint que falta no contrato é apontado, não inventado.
- **Sessão e login (ADR 0015):** o login é um redirecionamento do navegador para `GET {apiBase}/auth/login?return_to=<rota>` (Keycloak); a sessão é o cookie `HttpOnly` `agro_session` da API, que o JavaScript nunca lê. O front não guarda token nem manda `Authorization`: as chamadas usam `credentials: 'include'` e o SSR repassa o `cookie` da requisição. `GET /auth/me` restaura o usuário (401 vai para `/login`; 403 `user_not_provisioned`, `no_access_to_product`, `ambiguous_role` ou `forbidden` vai para `/login?error=<código>`, sem laço de redirecionamento). Logout é `POST /auth/logout`. A senha é do Keycloak: não há tela de senha nem troca de senha no front (o Perfil aponta para a conta do SSO). O formulário de senha e o token só existem no mock (`useAuthToken`, só `NUXT_PUBLIC_API_MOCK=true`). Abra o front em `http://localhost:3000` (não `127.0.0.1`): o cookie é do host da API e só viaja same-site.
- **Autorização é da API; o front só apresenta (ADR 0013).** Menus, botões e rotas verificam **capacidades** (`can('users.manage')`, via composable único), nunca o nome do papel. Esconder um botão não é segurança.

---

## Clean Code e padrões de projeto

- Nomes revelam intenção; nada de abreviações obscuras (`fld`, `wthr`, `tmp2`).
- Funções pequenas, com um nível de abstração e retorno antecipado em vez de `if` aninhado.
- Composição em vez de herança para reutilizar comportamento.
- Comentários explicam **por quê**, não **o quê**. Docstrings em APIs públicas de cada camada.
- Não crie abstração para um único uso futuro hipotético. Uma interface existe quando há uma porta real ou quando ela permite testar.

Padrões já adotados, use-os em vez de inventar alternativas:

| Padrão | Onde |
|---|---|
| Ports & Adapters | Fronteira aplicação/infraestrutura em todos os serviços |
| Specification | Regras de aptidão do `spray-planner` (`DeltaTRule`, `WindRule`, `RainRule`), combináveis |
| Strategy | Chunking e extração de PDF no `label-advisor` |
| Repository | Persistência de talhões e aplicações na `api` |
| Composition Root | `main.py` / `cmd/api/main.go` |

---

## Testes e avaliação

- **Domain:** testes unitários puros, sem mocks, cobrindo casos de borda (ex.: Delta T no limite exato da faixa).
- **Application:** testes com **fakes** das portas (classes simples em memória), não com `unittest.mock`. Fakes ficam em `tests/fakes/`.
- **Adapters:** testes de integração em `tests/integration/`. Chamadas HTTP externas usam respostas gravadas, nunca a rede real.
- **Testes unitários nunca chamam um LLM real.**
- **Evals** (`evals/`) usam LLM real, têm custo e rodam separadamente com `make eval`. Rode-os ao alterar prompts, ferramentas, chunking ou recuperação, e reporte o placar antes e depois.
- **Nunca altere um dataset de avaliação para fazer o agente passar.** Se um caso parecer errado, aponte e pergunte.
- Go: testes orientados a tabela (`table-driven`), com `t.Run` por caso.
- Front: Vitest para composables e stores.

---

## Comandos

Na raiz:

```bash
make up       # docker-compose com Postgres (pgvector) e serviços (exige a network externa inceres-infra)
make dev      # como o up, com hot reload do web (docker compose watch; primeiro plano, Ctrl+C para sair)
make down     # derruba os containers e mantém o volume do banco
make logs     # logs de todos os serviços
make ps       # estado e saúde dos containers
make test     # testes de todos os serviços
make lint     # lint e checagem de tipos de todos os serviços
make eval     # avaliações dos agentes (LLM real)
make hooks    # instala pre-commit e pre-push (rode uma vez após clonar)
make security # gitleaks, bandit, pip-audit, govulncheck em todo o repositório
make audit    # CVEs no uv.lock de cada serviço Python
make keycloak        # aplica no Keycloak do infra-docker (realm inceres) o client, as roles e os grupos do produto; gera os segredos que faltarem no .env
make keycloak-check  # só compara com infra/keycloak/agentes-agro.json; sai com 1 se divergir
make keycloak-test   # testes do script de aplicação (sem rede)
make api-test-keycloak  # integração do adaptador Keycloak da API contra o Keycloak local (conta .test criada e apagada; lê o .env; exige make keycloak)
```

Serviços Python (dentro de `services/spray-planner` ou `services/label-advisor`):

```bash
uv sync
uv run pytest tests/unit
uv run pytest tests/integration
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run --env-file ../../.env python -m evals.run_evals [--local]   # LLM real; --local só imprime o placar, sem experimento no LangSmith (spray-planner: ver evals/README.md)
uv run --env-file ../../.env python -m spray_planner.adapters.inbound.cli.cli "pergunta"   # apenas spray-planner: conversa com o agente (modelo real e rastro no LangSmith)
uv run alembic upgrade head          # apenas label-advisor
uv run alembic revision -m "descricao"   # nova migração (revise o SQL; não confie cegamente em --autogenerate)
```

API Go (`services/api`):

```bash
go test ./...
go test -tags integration ./internal/adapter/postgres/...   # exige banco; use make api-test-integration
golangci-lint run
go run github.com/sqlc-dev/sqlc/cmd/sqlc@v1.30.0 generate   # ou make api-sqlc
go run ./cmd/api
```

Migrações da API (golang-migrate roda em container `migrate/migrate`, sem dependência no `go.mod`):

```bash
make migrate-up        # aplica no banco api do Postgres local, com api_migrator (senha do .env)
make migrate-down      # desfaz UMA migração (nunca -all por make)
make migrate-version
make api-load-municipalities   # baixa a malha municipal do IBGE e carrega no banco api local (papel api_migrator; ADR 0019)
make db-test           # Postgres descartável: up, down, up, constraints, tenant e privilégios do api_app
```

Adaptador Postgres da API (`internal/adapter/postgres`: pgx v5 + sqlc; SQL em `queries/*.sql`, código gerado em `sqlcgen/` é versionado):

```bash
make api-test               # testes unitários da API (sem banco)
make api-test-integration   # adaptador Postgres em banco descartável, com o papel api_app (build tag `integration`)
make api-sqlc               # regera o sqlcgen (sqlc fixado em SQLC_VERSION no Makefile); rode após mexer em queries/ ou migrações
make api-sqlc-check         # falha se o sqlcgen divergir (útil no CI)
```

`api-test-integration` (`services/api/scripts/integration-test.sh`) sobe um container temporário com nome e porta únicos (biblioteca `scripts/lib/disposable-db.sh`, a mesma do `db-test`), aplica as migrações, roda `go test -tags integration` e remove o container ao final, mesmo em falha; nunca toca no `agro-postgres` nem no `db-keycloak`. Os testes pedem `API_TEST_DATABASE_URL` (o script define). Conexão do serviço: `API_DATABASE_URL` (papel `api_app`; a senha nunca vai para log) e `API_DB_MAX_CONNS`, `API_DB_MIN_CONNS`, `API_DB_MAX_CONN_LIFETIME`, `API_DB_MAX_CONN_IDLE_TIME`, `API_DB_HEALTH_CHECK_PERIOD`, `API_DB_CONNECT_TIMEOUT`, `API_DB_STATEMENT_TIMEOUT`, `API_SESSION_TOUCH_INTERVAL` (`platform.LoadDatabaseConfig`).

> O PostGIS precisa existir no banco `api` antes da migração `000004`, e o `unaccent` antes da `000016` (ADR 0017); em volume criado antes desses ADRs o init não roda, então crie como superusuário: `CREATE EXTENSION postgis;` e `CREATE EXTENSION unaccent;`.
>
> O `postgis_raster` e o driver GDAL GTiff precisam existir antes da migração `000019` (relevo do talhão, ADR 0021). Em volume antigo, como superusuário: `CREATE EXTENSION postgis_raster;` no banco `api` e `ALTER DATABASE api SET postgis.gdal_enabled_drivers = 'GTiff';` (vale para novas conexões; reinicie as do pool). Se a imagem local for anterior, reconstrua-a (`docker compose build agro-postgres`), pois o pacote `postgresql-17-postgis-3` é o que traz o raster; a `000019` falha com mensagem clara se faltar a extensão ou o driver.
>
> Documentos de proprietário (ADR 0020) precisam de `API_DOCUMENTS_BUCKET` e `API_DOCUMENTS_REGION` (saídas do `terraform output` em `infra/terraform/envs/dev`) e de credenciais AWS na cadeia padrão. Sem bucket, a API sobe e só as rotas de documentos respondem `503`. Limites de área e upload: `API_FARM_MIN_AREA_HA`, `API_FIELD_MIN_AREA_HA`, `API_FIELD_GEOMETRY_TOLERANCE_M2`, `API_OWNER_DOCUMENT_MAX_BYTES`.
>
> Relevo do talhão (ADR 0021), todas opcionais e documentadas no `.env.example`: regras `API_TERRAIN_CLASS_LIMITS_PCT`, `API_TERRAIN_FLAT_ASPECT_BELOW_PCT`, `API_TERRAIN_POSITION_RADIUS_M`, `API_TERRAIN_POSITION_TOLERANCE_M`, `API_TERRAIN_PROFILE_POINTS`, `API_TERRAIN_MIN_VALID_CELLS`, `API_TERRAIN_ADJUSTMENT_DIVERGENCE_PCT`, `API_TERRAIN_METHOD_SLOPE_LIMITS`, `API_TERRAIN_RESTRICTED_FROM_PCT`, `API_TERRAIN_UNSUITABLE_FROM_PCT`; executor `API_TERRAIN_WORKER_ENABLED`, `API_TERRAIN_WORKER_CONCURRENCY`, `API_TERRAIN_WORKER_SWEEP_INTERVAL`, `API_TERRAIN_WORKER_TILE_TIMEOUT`, `API_TERRAIN_WORKER_FIELD_TIMEOUT`, `API_TERRAIN_WORKER_LEASE_SLACK` (talhão "calculando" além de TILE + FIELD + LEASE_SLACK volta para a fila; `TILE` deve cobrir `API_ELEVATION_REQUEST_TIMEOUT` x (1 + `API_ELEVATION_RETRIES`)); fonte de elevação `API_ELEVATION_BASE_URL`, `API_ELEVATION_REQUEST_TIMEOUT`, `API_ELEVATION_MAX_BYTES`, `API_ELEVATION_RETRIES`, `API_ELEVATION_MODEL_VERSION` (`platform.LoadTerrainConfig`).
>
> Chuva, solo e trafegabilidade (ADR 0022, fase 2; migrações `000022`, índice único `CONCURRENTLY` em `fields`, e `000023`), todas opcionais e documentadas no `.env.example`: modelo Open-Meteo `API_WEATHER_BASE_URL`, `API_WEATHER_REQUEST_TIMEOUT` (no máximo 1m), `API_WEATHER_MAX_BYTES`, `API_WEATHER_CACHE_TTL` (cache em memória por célula de 0,01° e dia); `API_SOIL_GAUGE_MAX_STALENESS` (36h: pluviômetro sem leitura mais recente cai no modelo) e `API_SOIL_INSPECTION_VALIDITY` (12h) (`platform.LoadTrafficabilityConfig`). Os limites por textura ficam na tabela `trafficability_thresholds` (heurísticos; calibrar é nova migração). A nova capacidade `field_conditions.record` (lançar leitura e vistoria) exige `make keycloak` para chegar ao realm.
>
> Histórico diário do estado do solo (ADR 0022, fase 4; migração `000024`, `soil_state_history`): executor dentro da API, no padrão do executor de relevo, que grava uma vez por dia local (America/Sao_Paulo) o veredito de cada talhão de cada empresa ativa, com o mesmo núcleo do `GET .../trafficability` (`usecase.TrafficabilityEvaluator`). Variáveis opcionais: `API_SOIL_HISTORY_ENABLED` (true), `API_SOIL_HISTORY_HOUR` (7, de 0 a 23), `API_SOIL_HISTORY_CONCURRENCY` (4, de 1 a 32), `API_SOIL_HISTORY_SWEEP_INTERVAL` (5m), `API_SOIL_HISTORY_FIELD_TIMEOUT` (30s). Eventos de log estáveis: `weather.unavailable` (só a causa) e `soil_history.run` (`fields_total`, `recorded`, `already_recorded`, `no_rain_source`, `no_soil_texture`, `weather_unavailable`, `failed`, `duration_ms`); falha de um talhão sai em `soil_history.field_failed`.
>
> Chat do Planejador (ADR 0026): `POST /planner/messages` chama a rota interna `POST /v1/conversations/{id}/messages` do `spray-planner` pela rede `agro` (não pelo Kong), mandando junto o retrato dos talhões da tela (cultura, área, ponto interno e trafegabilidade). Variáveis: `API_PLANNER_AGENT_URL` (`http://spray-planner:8000`), `API_PLANNER_AGENT_TOKEN` e `API_PLANNER_AGENT_TIMEOUT` (60s) na API; `SPRAY_PLANNER_INTERNAL_TOKEN` no agente. No compose, as duas recebem `PLANNER_AGENT_TOKEN` do `.env`. Sem o segredo, o `spray-planner` não monta a rota e o chat responde `502 agent_unavailable`. A conversa fica em memória no `spray-planner`: reiniciar o container a perde.

Banco local (o `agro-postgres` do compose, acessível só em `127.0.0.1`):

```bash
docker compose exec agro-postgres psql -U <papel> -d <banco>   # papéis e senhas: .env
docker compose down -v   # DESTRUTIVO: apaga o volume; é a única forma de reaplicar o init (papéis, bancos, extensões)
```

Front (`web`):

```bash
pnpm install
pnpm dev
NUXT_PUBLIC_API_MOCK_PENDING=true pnpm dev   # sessão, usuários, convites, empresas, perfil, fazendas, talhões, culturas, proprietários, relevo, trafegabilidade do talhão e o chat do Planejador (POST /planner/messages, ADR 0026) na API real; o resto (planned) no mock (ADR 0010, 0015)
NUXT_PUBLIC_API_MOCK=true pnpm dev   # tudo em memória, com formulário de senha, para trabalhar sem a API
pnpm test
pnpm lint
pnpm typecheck
```

> Se um comando listado ainda não existir no repositório, crie o alvo correspondente (no `Makefile`, `pyproject.toml` ou `package.json`) em vez de improvisar um comando diferente, e atualize este arquivo.

---

## Fluxo de trabalho esperado

1. **Antes de implementar,** leia o documento do projeto em `docs/projetos/` e identifique em que fase a tarefa se encaixa. Não adiante trabalho de fases futuras sem pedido explícito.
2. **Proponha um plano curto** (arquivos a criar/alterar, camada de cada um) e aguarde confirmação em tarefas que toquem mais de uma camada ou mais de um serviço.
3. **Decisão arquitetural nova** (dependência nova, mudança de contrato, nova camada, troca de biblioteca) exige um ADR proposto em `docs/adr/NNNN-titulo.md` com contexto, opções, decisão e consequências. Pergunte antes de seguir.
4. **Implemente de dentro para fora:** domínio e testes primeiro, depois caso de uso, depois adaptadores.
5. **Antes de concluir,** rode lint, checagem de tipos e testes do serviço afetado. Informe o resultado.
6. Mudanças pequenas e focadas. Não reformate nem refatore arquivos fora do escopo da tarefa; se notar um problema, aponte-o.

## Skills, agentes e comandos do projeto

Ficam em `.claude/` e devem ser usados quando a tarefa casar com eles:

| Item | Quando usar |
|---|---|
| Skill `nuxt-vue-senior` | Qualquer trabalho em `web/` (Nuxt, Vue, composables, testes do front) |
| Skill `dba-postgres-senior` | Schema, migrações, SQL, índices, desempenho de query, papéis do Postgres, pgvector e RAG, backup |
| Comandos `/implementar-tela`, `/implementar-todas` | Implementar telas do Figma em etapas, com contrato por tela em `.claude/contratos/` e andamento em `.claude/progresso-telas.md` |
| Subagentes `figma-ui-implementer`, `logic-implementer`, `code-reviewer` | UI, lógica e revisão independente (o revisor só lê e reporta) |

Quando mudar a skill de um domínio, mantenha-a coerente com este arquivo: em caso de divergência, o `CLAUDE.md` prevalece.

## Nunca faça

- Importar framework no `domain` ou na `application`
- Colocar regra de negócio em prompt, ferramenta, handler HTTP, componente Vue ou trigger/função SQL
- Acessar o banco de outro serviço
- Executar DDL em runtime, rodar o serviço com o papel `migrator` ou superusuário, ou editar uma migração já aplicada
- Concatenar valores em SQL, ou consultar dado de negócio sem filtrar pela empresa (tenant)
- Rodar `docker compose down -v` ou apagar dados sem confirmação explícita do usuário
- Commitar `.env`, chaves de API ou PDFs de `data/raw/`
- Adicionar dependência sem justificar no plano
- Silenciar erro (`except: pass`, `_ = err`) ou capturar exceção genérica sem relançar com contexto
- Desabilitar regras de lint ou de tipo para fazer o código passar
- Usar `git commit --no-verify` ou remover um hook do pre-commit para fazer o commit passar

## Definição de pronto de uma tarefa

- [ ] Respeita a regra de dependência e as regras da camada
- [ ] Testes novos ou ajustados, passando
- [ ] Lint e checagem de tipos sem erros
- [ ] Evals rodados, se a mudança afeta o comportamento do agente
- [ ] ADR criado, se houve decisão arquitetural
- [ ] Contrato OpenAPI atualizado, se mudou endpoint
- [ ] Migração com `up` e `down` testados em banco descartável, sem lock longo, e teste de isolamento entre empresas, se mudou schema
- [ ] Documentação atualizada, se mudou comportamento ou comando

---

## Glossário do domínio

| Português | Código (inglês) | Observação |
|---|---|---|
| Talhão | `Field` | Unidade de área de manejo dentro da fazenda |
| Cultura | `Crop` | Soja, milho, café… |
| Safrinha | `SecondSeason` | Segunda safra, geralmente milho após soja |
| Defensivo | `CropProtectionProduct` | Inseticida, fungicida, herbicida |
| Princípio ativo | `ActiveIngredient` | |
| Nome comercial | `TradeName` | Vários nomes comerciais podem ter o mesmo princípio ativo |
| Bula | `ProductLabel` | Documento oficial do defensivo |
| Alvo / praga | `Target` / `Pest` | |
| Dose | `Dosage` | Sempre com unidade explícita |
| Carência | `PreHarvestInterval` | Dias entre a última aplicação e a colheita |
| Intervalo de reentrada | `ReEntryInterval` | Tempo até pessoas poderem entrar na área |
| Pulverização / aplicação | `Application` | Registro de uma aplicação em um talhão |
| Janela de pulverização | `SprayWindow` | Período contínuo apto para aplicar |
| Delta T | `DeltaT` | Diferença entre temperatura de bulbo seco e úmido, em °C |
| Calda | `SprayMix` | |
| Deriva | `Drift` | |
| Rendimento operacional | `OperationalCapacity` | Hectares por hora do equipamento |
| Boletim técnico | `TechnicalBulletin` | Publicações da Embrapa e fundações de pesquisa |
| Empresa | `Company` | Tenant: dona das próprias fazendas, talhões, proprietários e aplicações (ADR 0013) |
| Fazenda | `Farm` | Agrupa talhões; pertence a uma empresa |
| Proprietário | `Owner` | Pessoa ou entidade dona de fazenda |
| Papel / permissão | `Role` / `Permission` | Papéis: `super_admin`, `admin`, `planning_operator`; a API devolve as permissões |
| Convite | `Invitation` | Convite por e-mail para um usuário entrar em uma empresa |
