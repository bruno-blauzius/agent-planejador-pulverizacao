# ADR 0025: Indicação do método de aplicação pelo planejador

- **Status:** proposto (2026-11-29); implementado no `spray-planner` com o terreno vindo do catálogo em memória
- **Data:** 2026-11-29

## Contexto

O usuário quer que o agente indique o equipamento (método de aplicação) de um talhão conforme as condições. O doc de domínio (`docs/dominio/condicoes-pulverizacao.md`, seções 6.7 a 6.9 e 10.3) dá o roteiro: bula, área sensível, solo, declividade, porte da cultura, capacidade na janela e, entre os que restam, o menos sensível ao tempo. Os ADRs 0021 e 0022 já repartiram parte disso: a **API** calcula a compatibilidade do relevo por método (`MethodFit`) e o veredito diário do terreno por método (`MethodEligibility`: `apt`, `attention`, `unfit`, juntando declividade e solo). A tela "Equipamentos para este relevo" mostra a parte do relevo e avisa que "bula, solo, porte e zona tampão o planejador avalia".

Faltam: quem combina tudo, como o clima entra por método, o que fazer sem cadastro de equipamentos e sem acesso do agente à API.

## Opções

1. **Recalcular relevo e solo no `spray-planner`.** Rejeitada: duplica regra que é da API e pode divergir da tela (ADR 0021, decisão "quem decide a compatibilidade").
2. **O agente lê o veredito do terreno da API e combina com cultura, clima por método e capacidade** (escolhida).
3. **Só tipo de método, sem capacidade.** Rejeitada depois de testada: com tudo apto, o costal (menos sensível ao vento) ficava em primeiro num talhão de 55 ha.

## Decisão

- Caso de uso `RecommendApplicationMethod` e ferramenta `recommend_application_method`. Avalia os seis `SprayMethod` da API, como a API faz enquanto não há cadastro de equipamentos (ADR 0022, decisão 7).
- **Terreno (relevo e solo): lido pronto**, pela porta `GroundConditionsReader`, no formato do `TrafficabilityDay` da API. Dia `unfit` tira as janelas do método naquele dia; `attention` as mantém e deixa o método, no máximo, marginal; dia sem dado conta como atenção, nunca como apto. Até o agente acessar a API (pendência no ADR 0023), o veredito vem do `seed.json` do catálogo em memória, gravado no mesmo formato e repetido em todos os dias.
- **Cultura × método** no domínio (`CropMethodRule`): barra (trator e autopropelido) não serve a perenes; turbopulverizador não serve a anuais. Quais culturas são perenes é configuração (`SPRAY_PLANNER_PERENNIAL_CROP_CODES`).
- **Clima por método:** as janelas de cada método usam as regras gerais com limites próprios (`SPRAY_PLANNER_METHOD_WEATHER_LIMITS`). Valores iniciais **[Heurística, a validar com agrônomo]**: avião e drone com vento até 8 km/h e rajada até 20 km/h (gerais: 10 e 25), por voarem mais alto e usarem gota fina (seções 6.5, 6.6 e 6.7). A previsão é buscada uma vez por pedido (`CachedForecastReader`).
- **Capacidade × janela** (seção 6.8): horas para cobrir a área e se ela cabe nas janelas usáveis, por uma capacidade **de referência** por tipo de método (`SPRAY_PLANNER_METHOD_REFERENCE_CAPACITY_HA_PER_HOUR`, ha/h efetivos **[Heurística]**: costal 0,3; barra 12; autopropelido 30; turbo 2,5; avião 80; drone 8). A saída marca `capacity_source = reference`.
- **Ordem:** nível (apto, marginal, inapto); depois quem cobre a área nas janelas; entre os que cobrem, o menos sensível ao tempo (seção 6.7); entre os que não cobrem, o que cobre mais área.
- **Fora desta versão, e dito ao usuário** (`not_evaluated`): bula (modalidade permitida), zona tampão e equipamentos que a fazenda realmente tem.

## Consequências

**Positivas**
- A tela e o agente usam o mesmo veredito de relevo e solo; o agente nunca indica trator para um solo encharcado em janela de clima ótima.
- Todas as regras são do domínio e testadas sem LLM; o agente só explica.

**Negativas / custos**
- Limites de clima por método e capacidades de referência são heurísticos; uma escolha ruim muda a ordem. Precisam de validação agronômica.
- Sem cadastro de equipamentos, pode indicar um método que a fazenda não tem; a resposta avisa.
- O terreno do catálogo em memória é estático (não projeta a secagem do solo dia a dia como a API).

## Pendências

1. Cliente HTTP do `GroundConditionsReader` sobre `GET /farms/{farmId}/fields/{fieldId}/trafficability` quando a autenticação do agente na API existir (ADR 0023).
2. Cadastro de equipamentos da fazenda (API): filtra os métodos e troca a capacidade de referência e o limite de declividade de referência pelos do equipamento (ADR 0021, decisão 7).
3. Bula (modalidade aérea permitida) pelo `label-advisor` e zona tampão por áreas sensíveis cadastradas.
4. Porte da cultura (estádio), quando o talhão tiver data de plantio confiável.
