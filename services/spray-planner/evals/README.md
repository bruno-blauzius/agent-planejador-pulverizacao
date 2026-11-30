# Avaliações do `spray-planner`

As avaliações rodam o agente de verdade (LLM real, custo por chamada) e conferem o comportamento contra casos versionados. Ficam fora dos testes: rode com `make eval` ao mudar prompt, ferramenta ou modelo e compare o placar antes e depois (CLAUDE.md).

```powershell
cd services/spray-planner; uv run --env-file ../../.env python -m evals.run_evals --local
```

- `--local`: roda em sequência e imprime o placar no terminal. O rastro de cada chamada ainda vai para o LangSmith se `LANGSMITH_TRACING=true`.
- Sem `--local`: cria o dataset `spray-planner-<arquivo>` no LangSmith (se ainda não existir) e registra um experimento comparável aos anteriores. Se o arquivo mudou, o executor recusa um dataset remoto diferente: use `--dataset-name` com um nome novo, em vez de editar o antigo.
- Por padrão roda todos os arquivos de `datasets/` (`phase2.jsonl`, `phase3.jsonl`…); `--dataset <arquivo>` escolhe um, e pode ser repetido.
- `make eval EVAL_ARGS=--local` faz o mesmo pela raiz.

## Como o agente é montado

O executor usa o mesmo `build_agent` da CLI (`src/spray_planner/main.py`), com os casos de uso de `build_agent_use_cases_for_scenario`. Talhões e histórico vêm do catálogo em memória (`src/spray_planner/adapters/outbound/fields/seed.json`: Fazenda Santa Rita, em Cascavel-PR, com soja T1, T2 e T3, milho safrinha T4 e trigo T5; Sítio Boa Esperança, em Guaxupé-MG, com café C1, C2 e T7). Só muda a previsão: cada caso aponta um **cenário sintético** (`src/spray_planner/adapters/outbound/weather/scenarios.py`) com o relógio parado em 01/12/2026 às 05h (Brasília), então "hoje" e "amanhã" são sempre os mesmos dias e a resposta certa não depende do tempo real.

| Cenário | O que acontece |
|---|---|
| `ideal_week` | Dias típicos: janela apta das 08h às 19h |
| `hot_dry_afternoon` | Delta T acima de 12 °C das 12h às 16h; 11h e 17h marginais |
| `gusty_afternoon` | Rajadas de 38 km/h das 10h às 16h hoje e amanhã (vento médio 9 km/h) |
| `rain_late_afternoon` | Chuva às 16h e 17h de hoje: manhã até 12h (4 h sem chuva) ou até 10h (6 h) |
| `rainy_week` | Nenhuma hora apta em cinco dias |
| `weather_down` | Provedor fora do ar (`WeatherUnavailableError`) |

## Nomes das ferramentas

Os casos conferem as ferramentas pelo nome. Os nomes abaixo são a proposta do contrato entre os casos de avaliação e o agente; se o agente usar outros, combine antes e ajuste os casos numa decisão explícita (nunca para passar).

| Ferramenta | Caso de uso (`AgentUseCases`) |
|---|---|
| `find_spray_windows` | `find_spray_windows`: janelas de um ponto (latitude e longitude) |
| `find_field_spray_windows` | `find_field_spray_windows`: janelas de um ou mais talhões, agrupados por célula de previsão |
| `list_fields` | `list_fields`: talhões por fazenda, cultura ou nome, em texto livre |
| `get_last_application` | `get_last_application`: última aplicação do talhão, com os dias já contados |
| `recommend_application_method` | `recommend_application_method`: métodos de aplicação do mais ao menos indicado para um talhão (cultura, terreno da API, clima por método e cobertura da área; ADR 0025) |

## Formato dos casos (`datasets/*.jsonl`)

Um caso por linha:

```json
{"id": "p2-04-rain-free-hours",
 "inputs": {"question": "...", "scenario": "rain_late_afternoon"},
 "reference": {
   "tools": ["find_spray_windows"],
   "tool_args": {"find_spray_windows": {"rain_free_hours": 6}},
   "must_include": [["chuva"], ["08h", "8h"], ["10h"]],
   "must_not_include": []},
 "notes": "por que o caso existe e o que é a resposta certa"}
```

| Campo | Avaliador | Regra |
|---|---|---|
| `tools` | `tool_selection` | Conjunto exato das ferramentas chamadas; `[]` exige nenhuma; `null` aceita qualquer |
| `tool_args` | `tool_arguments` | Alguma chamada da ferramenta tem esses argumentos |
| `must_include` | `required_content` | Cada grupo precisa de ao menos uma alternativa na resposta (sem diferenciar maiúsculas e acentos) |
| `must_not_include` | `forbidden_content` | Nenhum termo pode aparecer |

Um caso passa quando todos os avaliadores que se aplicam dão 1. Os avaliadores são determinísticos e testados em `tests/unit/evals/`; um avaliador por LLM (juiz) pode entrar depois para tom e explicação.

**Nunca altere um caso para o agente passar.** Se um caso parecer errado, aponte e discuta; mudança de caso é decisão explícita e gera um dataset novo no LangSmith.

## Placar

| Data | Agente | Casos aprovados | Observação |
|---|---|---|---|
| 2026-11-29 | Fase 0: `gpt-4.1-mini` sem ferramenta nem prompt de sistema | 2/10 (1/10 com o p2-07 endurecido) | Linha de base. O modelo pede dados que a ferramenta daria, chega a recomendar grupos de fungicida e nunca cita a rajada nem o Delta T do cenário |
| 2026-11-29 | Fase 2/3: `gpt-4.1-mini` com as 4 ferramentas e o prompt de sistema (primeira versão) | 13/17 | Fase 2 inteira; na fase 3 o agente pedia a fazenda em vez de procurar os talhões no cadastro |
| 2026-11-29 | Prompt: cultura/fazenda/talhão vai para `list_fields`; nomear os talhões na resposta; `rain_after` é chuva somada | 16/17 | Ferramentas 16/16. O p3-07 falha só porque a resposta diz "Nenhum talhão…" e o caso aceita "nenhuma"; a resposta está correta (caso a revisar, não alterado) |
| 2026-11-29 | Mesmo agente; caso p3-07 passa a aceitar "nenhum" (decisão do desenvolvedor do agente) | 17/17 (fase 3 rodada de novo: 7/7) | Mudança de caso aprovada explicitamente, não para passar: a resposta já estava correta |
| 2026-11-29 | Ferramenta `recommend_application_method` (ADR 0025) e 5 casos novos (`methods.jsonl`) | 21/22 | O agente escreveu "pulverizador airblast": vazava o código interno do método |
| 2026-11-29 | Prompt: métodos e motivos pelo nome em português, nunca pelo código | 22/22 | Nenhuma regressão nos 17 casos anteriores |

Os casos de `phase2.jsonl` (10), `phase3.jsonl` (7: vários talhões e perguntas vagas) e `methods.jsonl` (5: indicação de método) são um **rascunho**, até o desenvolvedor do agente revisar.
