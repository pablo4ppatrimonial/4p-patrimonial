# Regras de compliance antes de discar (etapa 2.6)

Toda ligação passa por `sdr_core.compliance.evaluate` antes de sair. A função não acessa nada externo: recebe os fatos e a política e devolve **todos** os bloqueios, não só o primeiro. Quando o único impedimento é o horário, ela também devolve o próximo instante em que a ligação seria permitida.

> **Revisão jurídica obrigatória antes de produção.** As regras abaixo são um ponto de partida conservador, não um parecer.

## Bloqueios

| Código | Quando bloqueia | Quem resolve |
|---|---|---|
| `invalid_phone` | O telefone não é válido. | Corrigir o cadastro. |
| `foreign_phone` | O número não é do Brasil (+55). | Fora do escopo do produto. |
| `suppressed` | O número está na lista de bloqueio, global ou da empresa (opt-out, cadastro de bloqueio, reclamação, manual, inválido). | Permanente. |
| `lead_status` | O status do lead não é `new`, `queued` nem `contacted`. Exemplos: `opted_out`, `calling` (já em ligação), `qualified`, `handed_off`, `scheduled`, `unreachable`. | O fluxo do lead. |
| `no_legal_basis` | Não há base legal (consentimento, legítimo interesse ou contrato) registrada, ou ela foi revogada. | Registrar a base legal. |
| `no_subscription` | A assinatura não está `active` nem `trialing`. | Cobrança. |
| `no_minutes` | Resta menos de 1 minuto no período. | Comprar créditos ou mudar de plano. |
| `concurrency` | A empresa já está no limite de ligações simultâneas do plano. | Esperar uma ligação terminar. |
| `max_attempts` | O lead atingiu o total de tentativas da política (padrão 4). | Permanente para o lead. |
| `daily_attempts` | O lead atingiu as tentativas do dia, contadas no dia local dele (padrão 2). | O relógio: libera no dia seguinte. |
| `min_interval` | A última tentativa foi há menos que o intervalo mínimo (padrão 120 min; nunca menos de 30). | O relógio. |
| `holiday` | É feriado nacional no fuso do lead. | O relógio. |
| `outside_window` | Está fora da janela de horário no fuso do lead, ou faltam menos de 10 min para a janela fechar. | O relógio. |

O próximo horário permitido (`next_allowed_at`) só é calculado quando **todos** os bloqueios são de relógio (os quatro últimos). Se houver qualquer outro, a resposta não sugere horário.

## Horário

- **Política padrão** (quando a empresa ainda não configurou a sua):
  - dias úteis das 09:00 às 20:00;
  - sábado das 10:00 às 14:00;
  - sem domingos nem feriados.
- **Política da empresa** (`sdr.calling_policies.windows`, formato `{"mon": [["09:00","20:00"]], ...}`):
  - toda janela precisa ficar entre **08:00 e 21:00**;
  - uma política fora disso é recusada e a ligação não sai (falha fechada).
- **Fuso:** é o do **lead**, deduzido do DDD.
  - Acre, Rondônia, Roraima, Amazonas, Mato Grosso e Mato Grosso do Sul têm fusos próprios.
  - DDDs que cobrem dois fusos exigem estar dentro da janela **nos dois**. São o 97 (Manaus e Eirunepé) e o 81 (Recife e Fernando de Noronha).
- **Margem de fim de janela:** nenhuma ligação começa nos últimos 10 minutos da janela, para não avançar no horário proibido.

## Feriados

Calculados no próprio código (`sdr_core.holidays_br`), sem serviço externo:

- **Fixos:**
  - 1º/1, 21/4, 1º/5, 7/9, 12/10, 2/11, 15/11;
  - 20/11, feriado nacional desde a Lei 14.759/2023;
  - 25/12.
- **Móveis:** Sexta-feira Santa.
- **Por cautela:** Carnaval (segunda e terça) e Corpus Christi. Oficialmente são ponto facultativo.

**Limitação:** feriados estaduais e municipais ainda não entram. Isso fica registrado como pendência para a política por empresa.

## Onde as regras são aplicadas hoje

Hoje o único caminho que origina ligação é a ligação de teste da Fase 2 (`make voice-dial`). As regras são conferidas em dois pontos:

1. **No comando**, antes de pedir a ligação ao LiveKit.
2. **No worker**, de novo, na hora de discar, porque o job pode ter ficado na fila.

A ligação de teste não tem lead, assinatura nem histórico. Por isso, nela valem o país do número, o horário e os feriados, além da lista de números autorizados do time. Os fatos de lead real são lista de bloqueio, base legal, status, tentativas, assinatura, minutos e chamadas em curso. Eles serão lidos do banco pela fila de discagem, que é construída junto com a entrada de leads. O motor já os recebe e testa todos.

## Testes

- `packages/sdr_core/tests/test_compliance.py`: cada bloqueio isolado, combinações e cálculo do próximo horário. Também cobre fusos, DDDs com dois fusos, feriados e validação da política vinda do banco.
- `packages/sdr_core/tests/test_holidays_br.py`: Páscoa e feriados móveis.
- `services/voice/tests/`: a ligação de teste é recusada fora do horário e em feriado, e o comando não chama o LiveKit quando bloqueado.
