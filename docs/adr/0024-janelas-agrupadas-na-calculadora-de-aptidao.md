# ADR 0024: Calculadora de aptidão devolve janelas agrupadas e motivos de descarte

- **Status:** proposto (2026-11-29)
- **Data:** 2026-11-29

## Contexto

A fase 1 do Projeto 2 deixa uma decisão: a calculadora de aptidão devolve o resultado hora a hora ou já agrupa as horas em janelas contínuas? O CLAUDE.md exige saída de ferramenta compacta e explicações sem o modelo fazer contas. O doc de domínio (`docs/dominio/condicoes-pulverizacao.md`, seções 10.4, 10.5 e 13) descreve o caminho do horário à janela e deixa em aberto alguns valores heurísticos (rajada, probabilidade de chuva).

## Opções

1. **Série hora a hora** para o agente: dá todo o detalhe, mas cinco dias são 120 linhas por talhão no contexto, e o modelo tende a agrupar e resumir sozinho, ou seja, a fazer contas.
2. **Só as janelas aptas:** compacto, mas o agente não sabe explicar por que descartou um horário sem nova chamada.
3. **Janelas agrupadas e períodos descartados com motivo dominante** (escolhida).

## Decisão

**Saída do caso de uso `FindSprayWindows`**
- `windows`: períodos contínuos aptos ou marginais, ordenados (aptos antes de marginais, depois os mais próximos) e limitados por `SPRAY_PLANNER_MAX_WINDOWS` (8), com `windows_omitted` dizendo quantos ficaram de fora. Cada janela traz início, fim, nível, **um motivo por código** (o mais distante do limite) e as mitigações (gota mais grossa, mais calda, confirmar vento no local).
- Janelas e períodos **quebram na virada do dia local**: três dias de chuva viram três períodos, cada um com o seu motivo, e não um bloco de 72 h com um motivo só (visto com a previsão real de Cascavel em 29/11/2026).
- `discarded`: períodos contínuos inaptos, em ordem cronológica, com o **motivo dominante** (o código inapto mais frequente, representado pela hora mais distante do limite: valor medido, limite, unidade e hora) e os demais códigos.
- Os motivos são **códigos com números**, não texto. O texto ao usuário é do agente, o que mantém o domínio sem idioma e o prompt sem contas.

**Regras da fase 1 e valores iniciais (todos configuráveis, prefixo `SPRAY_PLANNER_`)**

| Regra | Comportamento | Valor inicial | Peso |
|---|---|---|---|
| `DeltaTRule` | < 2 inapto; 2 a 8 apto; até 10 marginal; até 12 marginal restrito; > 12 inapto. Limites inclusivos do lado mais apto | 2 / 8 / 10 / 12 °C | Referência (GRDC) |
| `WindRule` | > máximo inapto; < mínimo marginal (ar parado, confirmar no local) | 3 a 10 km/h | Referência |
| `GustRule` | Rajada da hora acima do limite: inapto | 25 km/h | **Heurística** |
| `RainDuringRule` | Volume ≥ limite inapto; senão probabilidade ≥ 60% inapto, ≥ 30% marginal | 0,2 mm / 60% / 30% | **Heurística** |
| `RainAfterRule` | O mesmo critério sobre a chuva **somada** e a maior probabilidade nas horas do período sem chuva seguintes a cada hora. Previsão que acaba antes do período: marginal, não seco | 4 h se o produto não informar | Referência (Embrapa) |
| `DaylightRule` | Hora noturna inapta, até existir a regra de risco de inversão | — | Referência (seção 3.8) |

- O período sem chuva é avaliado **por hora** (como se a aplicação terminasse no fim daquela hora), e não só a partir do fim do bloco, como sugere a seção 10.4 do doc de domínio. Assim a chuva corta o fim da janela em vez de descartá-la inteira.
- A rajada de 25 km/h é um ponto de partida: na resposta gravada de Cascavel (29/11/2026), rajadas de 23 a 29 km/h acompanham vento médio de 10 a 12 km/h. Com 20 km/h, quase toda manhã ventilada seria descartada. Calibrar com o uso.
- Temperatura máxima e UR mínima (seção 3.2) ficam fora por ora: o Delta T já resume as duas, e o conflito entre os critérios é a decisão em aberto 1 do doc de domínio.

**Previsão (adaptador Open-Meteo)**
- A hora `[T, T+1h)` usa os valores instantâneos da linha `T` e os acumulados (chuva, rajada, probabilidade) da linha `T+1`, porque o Open-Meteo informa os acumulados da hora anterior.
- Valor obrigatório ausente encerra a série naquela hora; a resposta informa até quando avaliou (`evaluated_until`). Falha do provedor vira `WeatherUnavailableError`.

## Consequências

**Positivas**
- A saída de cinco dias cabe em poucas linhas, e o agente explica descartes ("rajada de 47 km/h às 14h, acima de 25") sem nova chamada nem contas.
- As regras são especificações independentes, testadas sem LLM nos limites exatos.

**Negativas / custos**
- O agente não vê a hora a hora: perguntas como "e às 15h?" pedem outra ferramenta (ex.: as condições de um dia, como `GET /planner/conditions` do ADR 0016).
- Valores heurísticos (rajada, probabilidades) ainda sem calibração.

## Pendências

- Regras de risco de inversão, folha molhada por orvalho e confiança pelo horizonte (seção 10.2), que substituem a `DaylightRule`.
- Limites por método de aplicação (avião e drone mais rígidos, seção 10.3).
- Período sem chuva por produto (hoje vem no pedido; depois, do cadastro ou do `label-advisor`).
