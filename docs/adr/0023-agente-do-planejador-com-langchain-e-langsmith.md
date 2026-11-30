# ADR 0023: Agente do planejador com LangChain 1.x, LangGraph e LangSmith

- **Status:** proposto (2026-11-29); fases 0, 2 e 3 implementadas (agente com `create_agent`, 4 ferramentas, prompt versionado e conversa com memória na CLI; 16/17 nas avaliações)
- **Data:** 2026-11-29

## Contexto

O `spray-planner` precisa de um agente que responda "quando posso pulverizar?" chamando ferramentas determinísticas (Projeto 2, fases 0 e 2). O README previa LangSmith **ou** Langfuse como observabilidade e o CLAUDE.md já restringe LangChain e LangGraph a `adapters/` (ADR 0003 do README, ainda sem arquivo). Faltava fixar as bibliotecas, a observabilidade e a fronteira entre o agente e o resto do serviço, já que o agente e as camadas internas são desenvolvidos por pessoas diferentes.

## Opções

**Bibliotecas do agente**

1. LangChain 1.x (`create_agent`) sobre LangGraph (escolhida): o agente pronto do LangChain roda num grafo do LangGraph, que dá checkpointer (conversa por `thread_id`) e `interrupt` para a aprovação humana da fase 4.
2. Grafo LangGraph montado à mão desde o início: mais controle, mais código antes de ter o primeiro agente rodando.
3. SDK do provedor direto, sem framework: menos dependências, mas sem interrupt, checkpointer e rastreamento prontos.

**Observabilidade**

1. LangSmith (escolhida): integra sem código com LangChain (`LANGSMITH_TRACING=true`), e o `.env.example` e o `docker-compose.yml` já têm as variáveis.
2. Langfuse: código aberto e auto-hospedável, mas exige callback explícito e um serviço a mais no compose.

## Decisão

- Dependências do serviço: `langchain` (1.x), `langgraph` (1.x) e `langchain-openai`; o `langsmith` vem com elas.
- Provedor **OpenAI**. O modelo é configuração, no formato do `init_chat_model` (`SPRAY_PLANNER_LLM_MODEL`, padrão `openai:gpt-4.1-mini`), e a chave vem de `OPENAI_API_KEY`. Trocar de modelo ou de provedor é mudar a variável (e adicionar o pacote `langchain-<provedor>`), sem tocar no código.
- O modelo é criado na raiz de composição (`build_chat_model` em `main.py`) e entregue a `build_graph(model)` em `adapters/inbound/agent/graph.py`; a CLI e, depois, a API usam as duas funções.
- Observabilidade com LangSmith, ligada só por variável de ambiente (`LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT`). Nenhuma chave no código.
- **Fronteira:** o agente é um adaptador de entrada em `src/spray_planner/adapters/inbound/agent/` (ferramentas, schemas Pydantic dos argumentos, grafo, prompts em `prompts/`) e a CLI de conversa em `adapters/inbound/cli/`. As ferramentas recebem casos de uso já montados (`FindSprayWindows` e os próximos) pela raiz de composição (`main.py`, funções `build_*`), validam a entrada, chamam `execute` e serializam a saída. Nenhuma regra de aptidão, conta ou chamada HTTP mora no agente.
- Erros de aplicação chegam ao agente como exceções tipadas (`WeatherUnavailableError`, `PlanningRequestError`); a ferramenta os traduz para uma saída que o prompt manda comunicar com honestidade.
- O ruff já proíbe `langchain`, `langchain_core` e `langgraph` fora de `adapters/`; `langsmith` entra na mesma lista.

## Consequências

**Positivas**
- O primeiro agente sai com pouco código, e a aprovação humana da fase 4 usa o `interrupt` nativo.
- O domínio e os casos de uso continuam testáveis sem LLM; o agente pode ser trocado sem tocar neles.
- Rastro de cada chamada de ferramenta no LangSmith, o que permite conferir que o modelo não calcula de cabeça.

**Negativas / custos**
- LangChain muda rápido; versões ficam fixadas no `uv.lock` e a atualização é deliberada.
- LangSmith é um serviço externo: rastros com dados de talhão saem do ambiente. Em produção, revisar o que vai no rastro.

## Pendências

- **Autenticação do agente na API** (o ADR 0015, D6, deixa "agentes, em ADR futuro"). Até lá, talhões e histórico vêm do catálogo em memória (`adapters/outbound/fields/in_memory.py`, atrás das portas `FieldReader` e `ApplicationHistoryReader`). Opções a decidir: (a) a API, que orquestra o agente (ADR 0016), emite um token curto e somente leitura, preso ao usuário, à empresa e ao escopo de fazendas, e o agente o devolve nas chamadas; (b) *token exchange* do Keycloak; (c) a API envia os talhões no próprio pedido e o agente não chama a API. O `Field` da API também precisa expor um ponto representativo do talhão (hoje só tem o polígono).
- Checkpointer da conversa: em memória na fase 2; persistente quando a API orquestrar conversas (ADR 0016, decisão em aberto 1).
