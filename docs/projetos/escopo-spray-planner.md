# Escopo do agente `spray-planner`

> Documento de uma página da fase 0 do [Projeto 2](./projeto-2-planejador-pulverizacao.md). Regras do domínio em [condições de pulverização](../dominio/condicoes-pulverizacao.md).

## O que o agente faz

- Responde **quando** é possível pulverizar em um ponto ou talhão nos próximos dias (até 5), com janelas aptas e marginais.
- Explica por que descartou horários: nomeia o dado e o limite ("rajada de 47 km/h às 14h, acima de 25 km/h; risco de deriva").
- Em janela marginal, lista as mitigações possíveis (gota mais grossa, mais calda, confirmar o vento no local), lembrando que a bula decide.
- Informa o horizonte e que a previsão é modelo, não medição.
- A partir da fase 3, trabalha com os talhões do cadastro (via API, somente leitura): talhões por cultura, última aplicação.
- Na fase 4, considera o intervalo desde a última aplicação e a capacidade operacional, e **propõe** a aplicação para o usuário revisar e confirmar.

## O que o agente não faz

- Não recomenda produto, dose, calda nem mistura de tanque (encaminha ao responsável técnico ou, no futuro, ao `label-advisor`).
- Não calcula Delta T, janelas, capacidade nem distâncias: usa sempre as ferramentas.
- Não afirma que não há inversão térmica; no máximo, que o risco estimado é baixo.
- Não inventa previsão: se o clima falhar, diz que falhou.
- Não grava nada: o registro da aplicação é do usuário, depois da revisão e da confirmação humana (ADR 0016).
- Não sugere aplicação noturna nem método não cadastrado ou não permitido pela bula.

## Ferramentas e onde vivem

| Ferramenta | Caso de uso | Fase |
|---|---|---|
| `find_spray_windows`: janelas de um ponto | `FindSprayWindows` | 1–2 |
| `find_field_spray_windows`: janelas de vários talhões | `FindFieldSprayWindows` | 3 |
| `list_fields`: talhões por fazenda, cultura ou nome | `ListFields` | 3 |
| `get_last_application`: última aplicação do talhão | `GetLastApplication` | 3 |
| `recommend_application_method`: indicação do método de aplicação | `RecommendApplicationMethod` | ADR 0025 |
| Proposta de aplicação (com interrupt) | `ProposeApplication` | 4 |

Regras no `domain`, casos de uso na `application`, ferramentas finas em `adapters/inbound/agent/` (ADR 0023), que recebem os casos de uso prontos em `AgentUseCases`. Na fase 3, talhões e histórico vêm de um catálogo em memória (`adapters/outbound/fields/`); o cliente HTTP da API entra quando a API orquestrar o agente, depois do ADR de autenticação entre o agente e a API. Formato da saída e valores iniciais no ADR 0024.

## Parâmetros

Configuráveis por ambiente (`SPRAY_PLANNER_*`, ver `services/spray-planner/src/spray_planner/config.py`): Delta T 2 a 8 °C (marginal até 10, restrito até 12), vento 3 a 10 km/h, rajada até 25 km/h, chuva a partir de 0,2 mm ou 60% de probabilidade (30% rebaixa), 4 h sem chuva após aplicar quando o produto não informa, horizonte de 5 dias.
