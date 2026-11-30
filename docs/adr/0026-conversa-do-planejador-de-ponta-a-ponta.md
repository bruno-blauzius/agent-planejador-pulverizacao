# ADR 0026: Conversa do planejador de ponta a ponta (front → API → agente)

- **Status:** proposto (2026-11-29); implementado para `POST /planner/messages`
- **Data:** 2026-11-29

## Contexto

O front já tem o chat do Planejador (ADR 0016), ligado ao mock. O agente do `spray-planner` existe (ADRs 0023 a 0025), mas só roda pela CLI e pelas avaliações, com os talhões de um `seed.json`. Falta o caminho real: o front chama `POST /planner/messages` na API (o BFF), e a API chama o agente.

Dois problemas precisam de decisão:

1. **Como o agente conhece os talhões do usuário.** Eles são da API (empresa, escopo de fazendas, cultura, área, trafegabilidade). A autenticação do agente na API não existe (ADR 0015 deixa para "ADR futuro"; pendência no ADR 0023).
2. **Como a API e o agente conversam:** rota, autenticação entre os dois, memória da conversa e como os erros honestos chegam ao front.

## Opções

**Talhões**

1. **O agente chama a API com um token de serviço.** Desacopla, mas exige antes o fluxo de serviço a serviço no Keycloak e a propagação do escopo do usuário em cada chamada.
2. **A API envia, junto com a mensagem, um retrato dos talhões do contexto** (escolhida). A API já aplica empresa e `farm_scope` na requisição do usuário; o retrato só contém o que ele pode ver. O agente o usa naquele pedido e o descarta.

**Memória da conversa**

1. Persistir na API. Rejeitada por ora: o ADR 0016 aceita perder a conversa ao recarregar nesta fase.
2. **Checkpointer em memória no `spray-planner`, indexado pela conversa** (escolhida).

## Decisão

- **Rota interna do `spray-planner`:** `POST /v1/conversations/{conversation_id}/messages`, só na rede interna (não passa pelo Kong), com `Authorization: Bearer <SPRAY_PLANNER_INTERNAL_TOKEN>`, um segredo compartilhado com a API (`API_PLANNER_AGENT_TOKEN`), comparado em tempo constante. Sem o segredo configurado, a rota não é montada.
- **Corpo:** `user_id` (opaco), `text`, `product_kind` e `fields[]`. Cada talhão leva `id`, `farm_id`, `farm_name`, `name`, `block`, `variety`, `crop { code, name }`, `area_ha` (texto decimal), `latitude` e `longitude` (ponto dentro do talhão), `last_application` (ou nulo) e `trafficability[]` (os `TrafficabilityDay` da API: `date`, `soil_state`, `methods[]`). O formato segue o `openapi.yaml`, como o `seed.json` já seguia.
- **Agente por pedido:** a raiz de composição monta os casos de uso sobre o retrato (adaptador `RequestFieldSnapshot`, que implementa `FieldReader`, `ApplicationHistoryReader` e `GroundConditionsReader`) e um prompt com o contexto da tela. Modelo, cliente HTTP do Open-Meteo e checkpointer são criados uma vez. Dia sem veredito de terreno no retrato conta como atenção, como antes (ADR 0025).
- **Memória:** `thread_id = "<user_id>:<conversation_id>"`. A API gera o `conversation_id` (UUID) na primeira mensagem; prefixar pelo usuário impede continuar a conversa de outra pessoa com um id conhecido. Reiniciar o `spray-planner` perde as conversas (aceito nesta fase).
- **Resposta:** `message.text` e `consulted[]`. O `consulted` vem das ferramentas que **de fato rodaram**, por um mapeamento fixo ferramenta → fonte (`weather`, `conditions`, `operational_capacity`), nunca do texto do modelo. A API completa `conversation_id`, `message.id`, `created_at`, `plan: null` e `suggestions: []`.
- **Erros honestos:** se alguma ferramenta recebeu a previsão indisponível, a rota responde `502 {"code": "weather_unavailable"}`; se o modelo falhar, `502 {"code": "agent_unavailable"}`. A API repassa os dois como os erros do ADR 0016. Agente fora do ar ou estouro do tempo (`API_PLANNER_AGENT_TIMEOUT`, 60 s) também viram `agent_unavailable`.
- **Na API:** caso de uso `SendPlannerMessage` (exige `planner.use`; a fazenda é da empresa, senão `404`; fora do `farm_scope`, `403 out_of_scope`; talhões precisam ser da fazenda, senão `422`), porta `PlannerAgent` declarada no `usecase` e adaptador `agentclient`. A trafegabilidade sai do mesmo `TrafficabilityEvaluator` da tela (ADR 0022); talhão sem dado de solo vai sem veredito, não com veredito inventado. O horizonte enviado é o máximo do núcleo de trafegabilidade (hoje mais 7 dias), para nenhum dia planejado ficar sem veredito. O ponto do talhão é o `ST_PointOnSurface` que a API já calcula; `last_application` vai nulo enquanto as aplicações não existem na API.
- **No front:** no modo `NUXT_PUBLIC_API_MOCK_PENDING=true`, o `sendMessage` do Planejador passa a usar a API real; mapa de janelas e condições continuam no mock até seus endpoints existirem.

## Consequências

**Positivas**
- O agente nunca vê talhão fora do escopo do usuário: o filtro é o mesmo da tela, aplicado pela API.
- Nenhum fluxo de autenticação novo no Keycloak.
- O agente da CLI e das avaliações não muda: só troca a origem dos talhões na composição.

**Negativas / custos**
- O retrato é recalculado a cada mensagem (trafegabilidade de todos os talhões do contexto); com muitos talhões, pesa na latência.
- O retrato é o do momento da mensagem: o agente não enxerga talhões fora do contexto da tela.
- Conversa em memória num único processo: mais de uma réplica do `spray-planner` exige afinidade ou checkpointer persistente.
- Segredo compartilhado é mais fraco que um token de serviço com rotação; troca quando a autenticação de serviço existir.

## Pendências

1. Plano estruturado (`SprayPlan`) e sugestões na resposta (fase 4: `ProposeApplication` com interrupção).
2. Checkpointer persistente e histórico de conversas (decisão em aberto 1 do ADR 0016).
3. Token de serviço no lugar do segredo compartilhado, junto com o ADR de autenticação do agente.
