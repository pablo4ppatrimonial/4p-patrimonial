# AI SDR — Arquitetura, viabilidade e plano de implementação

> Documento da **Primeira Tarefa** (análise antes de código).
> Data da análise: 14/12/2026. Preços e regras de terceiros mudam com frequência:
> todo valor marcado com **[verificar]** precisa ser confirmado na página oficial antes de virar orçamento.
> Câmbio de referência usado nas contas: **US$ 1 = R$ 5,50** (hipótese, ajuste conforme o dia).

---

## 1. Análise do ambiente atual

### 1.1 O que existe no repositório `4p-patrimonial`

| Item | Situação |
|---|---|
| Stack | Sites estáticos em HTML/CSS/JS puro (sem framework, sem build) servidos pela Vercel (`vercel.json`) |
| Backend | Supabase (Postgres 17, Auth, RLS) + Edge Functions em Deno/TypeScript (`kiwify-webhook`, `pesquisar-cidade`, `atualizar-cub`) |
| IA | Gemini via Edge Functions |
| Automação | GitHub Actions (scraper diário de leilões em Node 22) |
| Domínio | Mentoria/infoproduto imobiliário, CRM simples (`crm/`), calculadora de viabilidade (`viabilizion/`) |
| Testes / Docker / TypeScript de front | Não existem |

### 1.2 Conclusões

1. **Nada do código atual é reaproveitável diretamente** para o AI SDR: é outro produto, com outra natureza (tempo real, telefonia, multiempresa, cobrança). O que se aproveita é **experiência com Supabase** (Auth + Postgres + RLS) — que eu recomendo manter.
2. **O AI SDR deve nascer isolado**: diretório próprio (`ai-sdr/`) agora e, idealmente, **repositório próprio** quando sair do protótipo. Também deve usar um **projeto Supabase separado** do 4P (dados de clientes SaaS não podem conviver com dados da mentoria).
3. **Alerta de segurança encontrado (corrigir independentemente deste projeto):** `supabase/functions/kiwify-webhook/index.ts` contém a chave **`service_role`** do Supabase em texto puro, versionada no Git. Essa chave ignora todo o RLS. Recomendação: **rotacionar a chave no painel do Supabase imediatamente** e passar a lê-la de `Deno.env.get(...)`. Como está no histórico do Git, apagar do arquivo não basta: a rotação é obrigatória.

---

## 2. Arquitetura recomendada

### 2.1 Visão geral

```
            ┌──────────────────────────────────────────────────────────────────┐
            │                         Next.js (apps/web)                       │
            │  Dashboard · Leads · Chamadas · Agentes · Editor SPIN · Config   │
            └───────────────┬──────────────────────────────────────────────────┘
                            │ HTTPS + JWT (Supabase Auth)
            ┌───────────────▼───────────────┐        ┌─────────────────────────┐
 Meta Lead  │     API (FastAPI, Python)     │◄──────►│ PostgreSQL (Supabase)   │
 Ads/Webhook├──►  ingestão · CRUD · regras   │        │ RLS por org_id          │
 WhatsApp   │     de compliance · webhooks  │        └─────────────────────────┘
            └───────┬───────────────▲───────┘                    ▲
                    │ enfileira     │ eventos                    │
            ┌───────▼───────┐       │                            │
            │ Redis (filas, │       │                            │
            │ rate limit)   │       │                            │
            └───────┬───────┘       │                            │
            ┌───────▼───────────────┴───────┐                    │
            │ Workers (arq, Python)         │────────────────────┘
            │ Discador/agenda · pós-chamada │
            │ (qualificação, resumo, QA) ·  │
            │ follow-up · entregas webhook  │
            └───────┬───────────────────────┘
                    │ cria sala + chamada SIP de saída
            ┌───────▼───────────────────────┐   SIP    ┌───────────────────────┐
            │ LiveKit Server + LiveKit SIP  │◄────────►│ Operadora SIP (Twilio │
            │ (self-hosted, Docker)         │          │ Elastic SIP Trunk ou  │──► Telefone
            └───────┬───────────────────────┘          │ operadora nacional)   │    do lead
                    │ áudio em tempo real              └───────────────────────┘
            ┌───────▼───────────────────────┐
            │ Voice Agent worker (Python,   │──► STT · LLM (OpenAI) · TTS
            │ LiveKit Agents) = Agente SDR  │    (ou OpenAI Realtime speech-to-speech)
            │ + Rastreador SPIN + ferramentas│
            └───────────────────────────────┘
```

### 2.2 Decisões e justificativas

| Camada | Escolha | Por quê | Alternativa descartada (e motivo) |
|---|---|---|---|
| Frontend | **Next.js (App Router) + TypeScript + Tailwind + shadcn/ui** | Pedido no briefing; ecossistema maduro para painel premium | — |
| Backend | **Python + FastAPI** | O ecossistema de agentes de voz é Python-first (LiveKit Agents, Pipecat, SDKs de STT/TTS). Uma única linguagem para API, workers e agente de voz reduz duplicação de lógica (SPIN, pontuação, compliance) | Node.js: bom para a API, mas forçaria duas linguagens no back |
| Banco | **PostgreSQL via Supabase** (projeto novo) | Já é conhecido pelo time; Postgres puro, portável; RLS nativo | — |
| Auth | **Supabase Auth** | Já usado; JWT validado na API; e-mail/senha, magic link, Google | Auth0/Clerk: custo extra sem ganho relevante agora |
| Filas | **Redis + arq** | Discador precisa de agendamento, retentativas, controle de concorrência e rate limit por empresa | Celery: mais pesado; fila só em Postgres: possível, mas pior para rate limit em tempo real |
| Mídia em tempo real | **LiveKit Server + LiveKit SIP (self-hosted)** | Open source (Apache-2.0), SIP de entrada/saída, transferência, DTMF, *barge-in* (interrupção) nativo; sem taxa por minuto de plataforma | Retell/Vapi: mais rápidos de começar, mas cobram ~US$ 0,05/min só de plataforma e prendem o produto a terceiros (ver §3) |
| Orquestração de voz | **LiveKit Agents (Python)** atrás de uma interface `VoiceEngine` própria | Permite trocar STT/LLM/TTS/provedor sem reescrever o produto | Pipecat: ótimo, mas a integração SIP é menos integrada |
| Telefonia | **Twilio Elastic SIP Trunking** no início; **cotar operadora SIP nacional** em paralelo | Twilio tem números brasileiros, documentação e regras BR claras; a operadora nacional tende a ser mais barata para celular | Twilio Programmable Voice (via TwiML/Media Streams): funciona, mas é um pouco mais caro e adiciona latência de WebSocket |
| IA | **OpenAI** (modelo de conversa + modelo para análise pós-chamada) | Pedido no briefing; saída estruturada (JSON Schema) confiável para qualificação | — |
| Automação | **n8n opcional**, só para integrações de cliente “cauda longa” | Integrações centrais (Meta, Calendar, WhatsApp, webhooks) ficam no código, testadas | Tudo via n8n: difícil de testar, versionar e isolar por empresa |
| Infra | **Docker Compose** (dev) → contêineres em nuvem na **região São Paulo** (AWS sa-east-1 ou GCP southamerica-east1) | Latência: mídia e operadora próximas do lead | Vercel para o back: não suporta processos de voz de longa duração (o front pode ficar na Vercel) |
| Observabilidade | **OpenTelemetry + logs JSON estruturados + Sentry**; métricas de latência por turno | Precisamos medir “tempo até a primeira palavra” e latência por turno de cada chamada | — |

### 2.3 Orçamento de latência (alvo: resposta em < 800 ms após o lead parar de falar)

| Etapa | Pipeline em cascata (STT → LLM → TTS) | Speech-to-speech (OpenAI Realtime) |
|---|---|---|
| Detecção de fim de fala (VAD/turn detection) | 200–400 ms | 200–400 ms (no servidor) |
| STT final | 50–150 ms | — |
| LLM até o 1º token | 200–400 ms | 250–500 ms (já sai áudio) |
| TTS até o 1º áudio | 75–200 ms | — |
| Rede SP ↔ EUA (APIs OpenAI/STT/TTS) | +100–150 ms por ida e volta | +100–150 ms |
| **Total típico** | **~700–1.100 ms** | **~500–900 ms** |

Os números são estimativas de mercado, não medições nossas. **A Fase 2 começa medindo isso em chamadas reais** (ver §8).

### 2.4 Sistema de agentes (como módulos, não 7 LLMs)

| Agente | Implementação | Quando roda | Usa LLM? |
|---|---|---|---|
| 1. **SDR** | Loop de voz no LiveKit Agents. Prompt de sistema = persona + contexto da empresa + roteiro SPIN + regras de compliance. Ferramentas (*function calling*): `registrar_resposta_spin`, `registrar_objecao`, `agendar_reuniao`, `transferir_para_humano`, `registrar_optout`, `encerrar_chamada` | Durante a chamada | Sim (o único em tempo real) |
| 2. **SPIN** | **Rastreador determinístico em código**: mantém quais objetivos de S, P, I e N já foram cobertos (preenchidos pelas ferramentas do SDR) e injeta no contexto “o que falta descobrir” e as perguntas sugeridas da etapa. A IA escolhe a pergunta; o código garante que o método é seguido | A cada turno | Não (zero latência extra) |
| 3. **Qualificador** | Pós-chamada: LLM extrai **sinais** com JSON Schema (interesse, urgência, necessidade, capacidade de compra, aderência ao ICP, disponibilidade, objeções) com evidência citada da transcrição; **a nota 0–100 é calculada em código** com pesos configuráveis por empresa | Fim da chamada | Sim (extração) + código (nota) |
| 4. **Resumo** | Mesma chamada do Qualificador (uma só ida ao LLM): resumo, respostas SPIN, intenção de compra, próxima ação | Fim da chamada | Sim |
| 5. **Agendamento** | Ferramenta do SDR consulta disponibilidade (Google Calendar free/busy) do vendedor e cria o evento | Durante a chamada | Não (API) |
| 6. **Follow-up** | Motor de regras: janelas de horário, limite de tentativas, intervalo mínimo, lista de bloqueio, feriados; LLM só sugere o *motivo/abordagem* da próxima tentativa | Após cada tentativa | Opcional |
| 7. **Supervisor** | Revisão assíncrona por amostragem (ou 100% no início) com rubrica: disse que é IA? avisou gravação? respeitou “não quero”? fez perguntas SPIN de forma natural? inventou informação? Gera alertas | Minutos depois | Sim (modelo barato) |

Por que a nota é calculada em código: é **auditável e explicável** (“60 pontos porque: interesse alto +25, urgência média +10…”), estável entre versões de modelo e fácil de recalibrar por empresa.

### 2.5 Fluxo de uma ligação

1. Lead chega (Meta Lead Ads / webhook / CSV / manual) → normalização do telefone (E.164) → deduplicação → registro da **base legal/consentimento**.
2. Verificação de **compliance pré-discagem**: lista de bloqueio global e da empresa, opt-out, janela de horário (fuso do lead), limite de tentativas, créditos/plano, limite de chamadas simultâneas.
3. Worker cria a sala LiveKit, despacha o agente e origina a chamada SIP com o número da empresa.
4. Detecção de **caixa postal** (padrões de áudio/frases típicas de operadoras nos primeiros segundos). Se caixa postal: deixa recado curto (se configurado) ou encerra, e agenda nova tentativa.
5. Atendeu humano → **abertura obrigatória**: nome do agente, empresa, **“sou uma assistente virtual com inteligência artificial”**, motivo do contato (o lead pediu informações no anúncio X), **aviso de gravação** (se gravação ativa) → pede permissão para continuar.
6. Conversa SPIN dinâmica, com interrupção natural (*barge-in*) e controle de silêncio (ex.: após 6 s pergunta “ainda está aí?”, após 15 s encerra com educação).
7. Desfecho: agendar reunião, transferir para humano (SIP REFER / transferência), combinar retorno, ou encerrar. Pedido de “não me ligue mais” → **opt-out imediato e permanente**.
8. Pós-chamada: transcrição consolidada → Qualificador + Resumo → nota, temperatura, próxima ação → notificação ao vendedor (lead quente) → webhooks/CRM → Supervisor (QA).
9. Consumo registrado no *ledger* (minutos, custo) para cobrança.

---

## 3. Comparativo: telefonia e agentes de voz

> **Atualização (15/dez/2026):** os preços desta seção foram verificados e recalculados em [`fase2-provedores-voz.md`](fase2-provedores-voz.md). Os valores abaixo ficam como registro da análise inicial.

### 3.1 Plataformas de agente de voz

| Critério | **Retell AI** | **Vapi** | **LiveKit Agents (self-hosted)** | **Pipecat (self-hosted)** | **OpenAI Realtime direto (via Twilio Media Streams)** |
|---|---|---|---|---|---|
| Modelo | SaaS gerenciado | SaaS gerenciado | Framework open source (Apache-2.0) + servidor de mídia | Framework open source (BSD-2) | API de modelo; você orquestra |
| Taxa de plataforma | ~US$ 0,055/min de infraestrutura de voz + componentes **[verificar]** | ~US$ 0,05/min + componentes **[verificar]** | Zero (custo do servidor) | Zero (custo do servidor) | Zero |
| Números brasileiros | Via SIP próprio (BYOC) | Via importação de Twilio/Vonage/SIP | Qualquer operadora SIP | Twilio/Telnyx/etc. por *serializer* | Twilio |
| PT-BR | Depende do STT/TTS escolhido (bom) | Idem | Idem (liberdade total) | Idem | Bom; vozes limitadas ao catálogo OpenAI |
| Interrupção / turnos | Pronto | Pronto | Pronto (detecção de turno por modelo) | Pronto | VAD no servidor; você trata o resto |
| Transferência humana | Pronto | Pronto | Pronto (SIP REFER) | Possível, mais trabalho | Via API Twilio |
| Tempo para 1ª chamada | Horas | Horas | Dias | Dias | Dias |
| Controle de dados (LGPD) | Áudio e transcrição passam por terceiro nos EUA | Idem | Fica na sua infraestrutura (exceto chamadas às APIs de IA) | Idem | Idem |
| Dependência / risco | Alta (preço e roadmap de terceiro) | Alta | Baixa | Baixa | Média |

### 3.2 Telefonia para o Brasil

| Provedor | Números BR | Saída p/ celular BR | Observações |
|---|---|---|---|
| **Twilio** (Programmable Voice) | Sim, locais; ~US$ 4,25/mês por número | **~US$ 0,0663/min** (celular); ~US$ 0,031/min (fixo); números 0303 ~US$ 0,062/min **[verificar]** | Exige documentação (Regulatory Bundle) da empresa; documenta regras BR |
| **Twilio Elastic SIP Trunking** | Sim | **~US$ 0,0623/min** (celular) **[verificar]** | Preferido com LiveKit; menos latência que Media Streams |
| **Telnyx** | Sim, a partir de US$ 1–3/mês; exige CPF/CNPJ e documento | Tarifa BR não publicada nas fontes encontradas **[cotar]** | Rede própria; bom para SIP |
| **Plivo** | Sim | US$ 0,020–0,033/min (páginas divergentes) **[verificar]** | Vale cotar |
| **Operadoras SIP nacionais** | Sim (números nacionais, CNPJ) | Tende a ser o menor custo para celular **[cotar]** | Faturamento em reais, nota fiscal, suporte local; integração SIP padrão |

**Recomendação:** começar com **Twilio Elastic SIP Trunk** (documentado, rápido de habilitar) e **cotar uma operadora SIP nacional** em paralelo. Como a telefonia representa ~60% do custo por minuto (ver §5), ela é a maior alavanca de custo. Com LiveKit SIP, trocar de operadora é configuração, não reescrita.

### 3.3 STT / TTS em português (para pipeline em cascata)

| Função | Opção principal | Custo aproximado | Alternativas |
|---|---|---|---|
| STT (streaming) | Deepgram Nova-3 multilíngue | ~US$ 0,0092/min **[verificar]** | OpenAI gpt-realtime-whisper (~US$ 0,017/min), AssemblyAI, Soniox |
| TTS | ElevenLabs Flash (melhor naturalidade PT-BR em testes de mercado) | ~US$ 0,04–0,05 por 1.000 caracteres **[verificar]** | OpenAI TTS, Cartesia, Azure Neural (vozes pt-BR “Francisca/Antonio”) |
| LLM da conversa | Modelo “mini” atual da OpenAI | ~US$ 0,003–0,01/min de conversa | Modelo maior só se a qualidade exigir |

### 3.4 Recomendação

1. **Arquitetura-alvo: LiveKit Agents self-hosted + SIP trunk + OpenAI**, atrás de uma interface `VoiceEngine` nossa. Motivos: menor custo por minuto (sem taxa de plataforma), menor latência possível (servidor em São Paulo), controle dos dados (LGPD) e nenhuma dependência estrutural de terceiros.
2. **Dois modos de voz no mesmo framework, escolhidos por agente:**
   - **Cascata** (Deepgram + LLM mini + ElevenLabs/Cartesia): mais barato, voz mais natural em PT-BR, mais controle.
   - **Speech-to-speech** (OpenAI gpt-realtime-mini / gpt-realtime): menor latência e entonação mais fluida, custo maior.
3. **Spike de validação na Fase 2 (≈1 semana):** fazer as **mesmas chamadas reais autorizadas** (para números do próprio time) com (a) LiveKit cascata, (b) LiveKit + Realtime e (c) Retell como referência de mercado. Decidimos o padrão com base em latência medida, naturalidade avaliada por pessoas e custo real faturado — não em material de marketing.

---

## 4. Viabilidade de chamadas para números brasileiros

### 4.1 Técnica — **viável**
- Twilio (e outros) vendem números locais brasileiros e terminam chamadas para fixo e celular no Brasil; Elastic SIP Trunk funciona com LiveKit SIP.
- Requisitos: **CNPJ + documentação** da empresa (Regulatory Bundle na Twilio; CPF/CNPJ e documento na Telnyx). Cada empresa-cliente do SaaS pode usar números próprios (sub-conta) ou números do SaaS — isso tem implicação regulatória (quem é o “originador” da chamada) e deve ser decidido com o jurídico.
- Identificador de chamada: deve ser um número válido e de propriedade da conta que origina; não é permitido falsificar o número.

### 4.2 Regulatória — **viável com cuidados** (revisão jurídica obrigatória antes de produção)

| Tema | Situação conhecida | Implicação no produto |
|---|---|---|
| **Prefixo 0303** (telemarketing ativo) | Obrigatório desde 2022; a Anatel **revogou a obrigatoriedade em ago/2025**; o **MPF recomendou a volta em jan/2026**. Não encontrei desfecho até dez/2026 **[verificar]** | Suportar números 0303 como opção por empresa (`phone_numbers.is_0303`) |
| **Origem Verificada (STIR/SHAKEN)** | Obrigatório hoje para quem faz **> 500 mil chamadas/mês**; meta de 100% das chamadas até **2028**. Exibe nome/logo/motivo e, segundo relato do Banco do Brasil, aumentou a taxa de atendimento em ~30% | Planejar adesão (via operadora) por empresa; armazenar status no número |
| **Chamadas curtas em massa** | A Anatel já bloqueou chamadores que geram grande volume de chamadas com duração muito curta (padrão de robocall) | O detector de caixa postal **não pode** derrubar chamadas em massa em 1–3 s; limitar volume e concorrência por número |
| **Não Me Perturbe / bloqueios estaduais** | Cadastros de bloqueio (ex.: Procon-SP) e regras estaduais de horário de telemarketing | Lista de bloqueio global + por empresa; importação de listas; janelas de horário configuráveis, com padrão conservador |
| **LGPD** | Exige base legal (consentimento ou legítimo interesse documentado), transparência, direitos do titular, segurança | Ver §6 do plano e tabela `lead_consents` |
| **Identificação como IA** | O PL 2338/2023 (marco da IA) prevê transparência; independentemente do status, é exigência do briefing e boa prática | Abertura obrigatória, não editável pelo cliente, e verificada pelo Supervisor |
| **Gravação** | Aviso no início da chamada; finalidade e retenção definidas | Gravação desligada por padrão; quando ligada, aviso automático e retenção configurável |

**Ponto a favor do modelo de negócio:** o produto liga para **pessoas que pediram contato** (preencheram um formulário de anúncio), não para listas frias. Isso fortalece a base legal e reduz risco — **desde que o formulário informe claramente** que o contato pode ser feito por telefone, inclusive por assistente de IA. O produto deve **recusar campanhas de listas compradas/frias** por padrão.

---

## 5. Estimativa de custo por minuto

> **Atualização (15/dez/2026):** os preços desta seção foram verificados e recalculados em [`fase2-provedores-voz.md`](fase2-provedores-voz.md). Os valores abaixo ficam como registro da análise inicial.

Valores em US$ por **minuto de conversa atendida**, mercado público de dez/2026, sem impostos nem descontos por volume. **[verificar todos]**

| Componente | A. Retell + Twilio SIP | B. Vapi + Twilio SIP | **C. LiveKit cascata + Twilio SIP** | D. LiveKit + gpt-realtime-mini | E. LiveKit + gpt-realtime |
|---|---|---|---|---|---|
| Plataforma de voz | 0,055 | 0,050 | 0,003–0,006 (servidor próprio) | 0,003–0,006 | 0,003–0,006 |
| STT | incluso | ~0,010 | ~0,009 | — | — |
| LLM | 0,006–0,02 | 0,005–0,02 | 0,003–0,010 | 0,03–0,06 (áudio, estimativa) | 0,10–0,20 (estimativa) |
| TTS | ~0,015 | 0,02–0,04 | 0,015–0,025 | — | — |
| Telefonia (celular BR) | 0,062 | 0,062–0,066 | 0,062 | 0,062 | 0,062 |
| **Total US$/min** | **~0,14–0,15** | **~0,15–0,19** | **~0,09–0,11** | **~0,10–0,13** | **~0,17–0,27** |
| **Total R$/min** | **~R$ 0,77–0,83** | **~R$ 0,83–1,05** | **~R$ 0,50–0,61** | **~R$ 0,55–0,72** | **~R$ 0,94–1,49** |

Custos fixos adicionais: números (~US$ 4,25/mês cada na Twilio), servidor LiveKit + workers (a partir de ~US$ 50–150/mês no início), banco (plano Supabase Pro ~US$ 25/mês), armazenamento de gravações.

Pontos importantes:
- **A telefonia é ~60% do custo na opção C.** Uma operadora nacional mais barata é a maior economia possível.
- Chamadas **não atendidas não são cobradas** pela operadora; caixa postal atendida **é cobrada** (por isso encerrar rápido, mas sem violar o padrão de “chamada curta em massa”).
- A análise pós-chamada (qualificação + resumo + QA) custa ~US$ 0,003–0,01 por chamada com modelo mini.

### 5.1 Exemplo de custo por lead qualificado (modelo hipotético — será substituído por dados reais na Fase 2)

Premissas: 100 leads de anúncio · até 4 tentativas · 55% atendem em alguma tentativa · conversa média de 4 min · ~60 caixas postais de 0,5 min · 30% dos leads viram “morno ou quente” · opção C a US$ 0,10/min.

- Minutos: 55 × 4 + 60 × 0,5 = **250 min** → US$ 25 + análise ~US$ 0,50 → **~US$ 25,50 (~R$ 140)**
- Custo por lead contatado: ~R$ 2,55 · **custo por lead qualificado (30 leads): ~R$ 4,70**

---

## 6. Estrutura de diretórios

Monorepo dentro de `ai-sdr/` (pode ser movido para um repositório próprio sem mudanças internas):

```
ai-sdr/
├── apps/
│   └── web/                      # Next.js (App Router) + TS + Tailwind + shadcn/ui
│       ├── app/(auth)/           # login, cadastro, convite
│       ├── app/(app)/[org]/      # dashboard, leads, chamadas, agentes, roteiros,
│       │                         # campanhas, integrações, relatórios, usuários, plano
│       ├── components/
│       ├── lib/                  # cliente da API (tipos gerados do OpenAPI), supabase client
│       └── tests/                # Vitest + Playwright
├── services/
│   ├── api/                      # FastAPI
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── core/             # config, segurança, logging, tenancy (org context)
│   │   │   ├── db/               # sessão SQLAlchemy, set_config('app.org_id')
│   │   │   ├── modules/          # leads, campaigns, agents, scripts, calls, billing,
│   │   │   │                     # integrations, compliance, reports, users, audit
│   │   │   └── webhooks/         # entrada: meta, twilio/livekit, whatsapp, genérico
│   │   └── tests/
│   ├── worker/                   # arq: discador, pós-chamada, follow-up, webhooks de saída
│   │   ├── worker/jobs/
│   │   └── tests/
│   └── voice-agent/              # LiveKit Agents: Agente SDR + ferramentas
│       ├── agent/
│       │   ├── engine/           # interface VoiceEngine (cascata | realtime)
│       │   ├── tools/            # spin, objeção, agenda, transferência, opt-out
│       │   └── voicemail.py      # detecção de caixa postal
│       └── tests/
├── packages/
│   └── sdr_core/                 # Python compartilhado (sem I/O): rastreador SPIN,
│                                 # motor de pontuação, regras de compliance/horário,
│                                 # prompts versionados, schemas Pydantic
├── supabase/                     # projeto da Supabase CLI (Postgres 17 + Auth locais)
│   ├── config.jsonc
│   ├── migrations/               # SQL versionado
│   ├── seed.sql                  # somente dados de desenvolvimento, marcados como tal
│   └── tests/                    # testes de RLS (pgTAP, `supabase test db`)
├── infra/
│   ├── docker/                   # Dockerfiles
│   ├── livekit/                  # livekit.yaml, sip.yaml
│   └── docker-compose.yml        # postgres/supabase local, redis, livekit, api, worker, agent
├── docs/
│   ├── 00-arquitetura-e-plano.md # este documento
│   ├── env.md                    # todas as variáveis de ambiente
│   ├── compliance.md             # LGPD, gravação, IA, horários, opt-out
│   └── adr/                      # registros de decisão de arquitetura
├── .env.example
└── README.md
```

---

## 7. Banco de dados inicial

### 7.1 Princípios
- **Toda tabela de negócio tem `org_id`** e **RLS ativo**. A API conecta com um papel **sem `BYPASSRLS`** e executa `set_config('app.org_id', ..., true)` no início de cada transação, depois de validar o JWT e a associação do usuário à empresa. Mesmo que um bug na API esqueça um `WHERE org_id = ...`, o banco não devolve dados de outra empresa. Testes automatizados (pgTAP) provam isso.
- **Credenciais de terceiros nunca em texto puro**: criptografia de envelope (AES-GCM) com chave mestra fora do banco; a tabela guarda só o texto cifrado.
- **Tabelas *append-only*** para auditoria e consumo (`audit_logs`, `usage_ledger`).
- Tabelas de alto volume (`call_events`, `transcript_segments`) prontas para particionamento por mês quando necessário.

### 7.2 Esquema (rascunho original da análise)

> **Implementado na Etapa 1.2** em `supabase/migrations/`, com estas mudanças em relação ao rascunho abaixo: tabelas no schema `sdr` (fora do alcance das chaves públicas do Supabase), `text` + `check` no lugar de tipos `enum` (mais fácil de evoluir), chaves estrangeiras compostas `(org_id, id)` entre tabelas de empresa e responsáveis validados contra `memberships`. Detalhes em [`database.md`](database.md).

```sql
create extension if not exists pgcrypto;
create extension if not exists citext;
create schema if not exists app;

create function app.current_org_id() returns uuid language sql stable as $$
  select nullif(current_setting('app.org_id', true), '')::uuid
$$;

-- ───────────── Multiempresa e usuários ─────────────
create table organizations (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  slug        citext not null unique,
  cnpj        text,
  timezone    text not null default 'America/Sao_Paulo',
  status      text not null default 'active' check (status in ('active','suspended','canceled')),
  created_at  timestamptz not null default now()
);

create table profiles (               -- espelha auth.users
  id         uuid primary key references auth.users(id) on delete cascade,
  full_name  text,
  created_at timestamptz not null default now()
);

create type member_role as enum ('owner','admin','manager','seller','viewer');
create table memberships (
  org_id     uuid not null references organizations(id) on delete cascade,
  user_id    uuid not null references profiles(id) on delete cascade,
  role       member_role not null,
  created_at timestamptz not null default now(),
  primary key (org_id, user_id)
);

-- ───────────── Planos, créditos e consumo ─────────────
create table plans (
  id                   uuid primary key default gen_random_uuid(),
  code                 text not null unique,
  name                 text not null,
  monthly_price_cents  int not null,
  included_minutes     int not null,
  max_agents           int not null,
  max_concurrent_calls int not null,
  features             jsonb not null default '{}'
);

create table subscriptions (
  id                   uuid primary key default gen_random_uuid(),
  org_id               uuid not null references organizations(id),
  plan_id              uuid not null references plans(id),
  status               text not null check (status in ('trialing','active','past_due','canceled')),
  current_period_start timestamptz not null,
  current_period_end   timestamptz not null,
  billing_provider     text,           -- ex.: stripe, asaas, iugu (decisão na Fase 6)
  billing_ref          text
);

create table usage_ledger (            -- append-only
  id          bigint generated always as identity primary key,
  org_id      uuid not null references organizations(id),
  kind        text not null check (kind in ('call_seconds','ai_analysis','phone_number','credit_purchase','adjustment')),
  quantity    numeric not null,
  cost_cents  int,                       -- nosso custo real
  price_cents int,                       -- o que cobramos
  call_id     uuid,
  created_at  timestamptz not null default now()
);

-- ───────────── Segredos e telefonia ─────────────
create table secrets (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references organizations(id),
  kind        text not null,             -- twilio, meta, google, whatsapp, crm...
  ciphertext  bytea not null,
  key_version int not null,
  created_at  timestamptz not null default now(),
  rotated_at  timestamptz
);

create table telephony_accounts (
  id        uuid primary key default gen_random_uuid(),
  org_id    uuid not null references organizations(id),
  provider  text not null,               -- twilio_sip, telnyx, operadora_x
  secret_id uuid references secrets(id),
  sip_trunk jsonb not null default '{}', -- endereços, sem senhas
  status    text not null default 'pending'
);

create table phone_numbers (
  id                   uuid primary key default gen_random_uuid(),
  org_id               uuid not null references organizations(id),
  telephony_account_id uuid not null references telephony_accounts(id),
  e164                 text not null unique,
  is_0303              boolean not null default false,
  verified_origin      boolean not null default false,   -- Origem Verificada
  max_concurrent_calls int not null default 2,
  status               text not null default 'active'
);

-- ───────────── Agentes, roteiros e regras ─────────────
create table spin_scripts (
  id                 uuid primary key default gen_random_uuid(),
  org_id             uuid not null references organizations(id),
  name               text not null,
  version            int not null default 1,
  company_context    text not null,      -- o que a empresa vende
  icp                text,               -- perfil de cliente ideal
  stages             jsonb not null,     -- {situation:{objectives:[], questions:[]}, problem:..., implication:..., need_payoff:...}
  objection_handlers jsonb not null default '[]',
  forbidden_topics   jsonb not null default '[]',
  is_published       boolean not null default false,
  created_by         uuid references profiles(id),
  created_at         timestamptz not null default now(),
  unique (org_id, name, version)
);

create table qualification_configs (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references organizations(id),
  name           text not null,
  weights        jsonb not null,  -- {interest:25, urgency:15, need:20, budget:10, icp_fit:15, availability:15, objections:-?}
  hot_threshold  smallint not null default 80,
  warm_threshold smallint not null default 50,
  check (0 <= warm_threshold and warm_threshold < hot_threshold and hot_threshold <= 100)
);

create table calling_policies (
  id                   uuid primary key default gen_random_uuid(),
  org_id               uuid not null references organizations(id),
  name                 text not null,
  windows              jsonb not null,  -- {"mon":[["09:00","20:00"]], ...} no fuso do lead
  skip_holidays        boolean not null default true,
  max_attempts         smallint not null default 4 check (max_attempts between 1 and 10),
  min_interval_minutes int not null default 120,
  max_attempts_per_day smallint not null default 2,
  record_calls         boolean not null default false,
  recording_retention_days int not null default 90
);

create table agents (
  id                      uuid primary key default gen_random_uuid(),
  org_id                  uuid not null references organizations(id),
  name                    text not null,          -- nome falado pelo agente
  persona                 text,
  voice_mode              text not null default 'cascade' check (voice_mode in ('cascade','realtime')),
  voice_settings          jsonb not null default '{}', -- provedor, voice_id, velocidade
  llm_model               text not null,
  spin_script_id          uuid references spin_scripts(id),
  qualification_config_id uuid references qualification_configs(id),
  calling_policy_id       uuid references calling_policies(id),
  transfer_target         text,                   -- número/ramal do vendedor
  leave_voicemail         boolean not null default false,
  status                  text not null default 'draft' check (status in ('draft','active','paused'))
);

-- ───────────── Campanhas e leads ─────────────
create table campaigns (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizations(id),
  name         text not null,
  source       text not null,            -- meta_lead_ads, webhook, csv, manual
  external_ref text,                     -- id do formulário/campanha no Meta
  agent_id     uuid references agents(id),
  status       text not null default 'active',
  created_at   timestamptz not null default now()
);

create type lead_status as enum ('new','queued','calling','contacted','qualified','disqualified',
                                 'handed_off','scheduled','opted_out','unreachable');
create type lead_temperature as enum ('hot','warm','cold');

create table leads (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null references organizations(id),
  campaign_id     uuid references campaigns(id),
  full_name       text,
  phone_e164      text not null,
  email           citext,
  source          text not null,
  source_ref      text,                  -- leadgen_id do Meta etc.
  raw_payload     jsonb,
  status          lead_status not null default 'new',
  score           smallint check (score between 0 and 100),
  temperature     lead_temperature,
  next_action     text,
  next_attempt_at timestamptz,
  attempts_count  smallint not null default 0,
  owner_user_id   uuid references profiles(id),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (org_id, source, source_ref)
);
create index on leads (org_id, status, next_attempt_at);
create index on leads (org_id, phone_e164);

create table lead_consents (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references organizations(id),
  lead_id      uuid not null references leads(id) on delete cascade,
  legal_basis  text not null check (legal_basis in ('consent','legitimate_interest','contract')),
  channel      text not null,            -- form_meta, site, whatsapp
  notice_text  text,                     -- texto exibido ao titular
  evidence     jsonb,
  collected_at timestamptz not null,
  revoked_at   timestamptz
);

create table suppression_list (          -- org_id NULL = bloqueio global da plataforma
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid references organizations(id),
  phone_e164 text not null,
  reason     text not null check (reason in ('opt_out','registry','manual','invalid','complaint')),
  source     text,
  created_at timestamptz not null default now()
);
create unique index on suppression_list (coalesce(org_id,'00000000-0000-0000-0000-000000000000'), phone_e164);

-- ───────────── Chamadas ─────────────
create type call_status as enum ('queued','dialing','ringing','in_progress','completed',
                                 'no_answer','busy','failed','voicemail','canceled');
create table calls (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null references organizations(id),
  lead_id          uuid not null references leads(id),
  agent_id         uuid references agents(id),
  campaign_id      uuid references campaigns(id),
  phone_number_id  uuid references phone_numbers(id),
  direction        text not null check (direction in ('outbound','inbound')),
  attempt_number   smallint not null,
  provider         text not null,
  provider_call_id text,
  status           call_status not null default 'queued',
  answered_by      text check (answered_by in ('human','machine','unknown')),
  end_reason       text,
  recording_enabled boolean not null default false,
  started_at       timestamptz,
  answered_at      timestamptz,
  ended_at         timestamptz,
  billable_seconds int,
  cost_cents       int,
  latency_stats    jsonb,                 -- p50/p95 por turno, tempo até 1ª fala
  created_at       timestamptz not null default now()
);
create index on calls (org_id, created_at desc);
create index on calls (org_id, lead_id);

create table call_events (                -- ciclo de vida, ferramentas usadas, erros
  id          bigint generated always as identity primary key,
  org_id      uuid not null,
  call_id     uuid not null references calls(id) on delete cascade,
  type        text not null,
  payload     jsonb not null default '{}',
  occurred_at timestamptz not null default now()
);

create table transcript_segments (
  id         bigint generated always as identity primary key,
  org_id     uuid not null,
  call_id    uuid not null references calls(id) on delete cascade,
  speaker    text not null check (speaker in ('agent','lead','system')),
  text       text not null,
  start_ms   int not null,
  end_ms     int,
  confidence real
);
create index on transcript_segments (call_id, start_ms);

create table call_recordings (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null,
  call_id         uuid not null references calls(id) on delete cascade,
  storage_path    text not null,
  duration_s      int,
  retention_until date not null,
  deleted_at      timestamptz
);

create table call_analyses (
  id              uuid primary key default gen_random_uuid(),
  org_id          uuid not null,
  call_id         uuid not null unique references calls(id) on delete cascade,
  summary         text not null,
  spin            jsonb not null,   -- {situation:[{answer, evidence}], problem:[...], implication:[...], need_payoff:[...]}
  objections      jsonb not null default '[]',
  buying_intent   text check (buying_intent in ('none','low','medium','high')),
  signals         jsonb not null,   -- sinais extraídos com evidência
  score           smallint not null check (score between 0 and 100),
  score_breakdown jsonb not null,   -- contribuição de cada critério
  temperature     lead_temperature not null,
  next_action     text not null,
  model           text not null,
  prompt_version  text not null,
  created_at      timestamptz not null default now()
);

create table qa_reviews (
  id               uuid primary key default gen_random_uuid(),
  org_id           uuid not null,
  call_id          uuid not null references calls(id) on delete cascade,
  reviewer_type    text not null check (reviewer_type in ('ai','human')),
  reviewer_user_id uuid references profiles(id),
  rubric           jsonb not null,
  compliance_flags text[] not null default '{}',  -- ex.: ai_not_disclosed, ignored_opt_out
  quality_score    smallint,
  notes            text,
  created_at       timestamptz not null default now()
);

-- ───────────── Encaminhamento, agenda, follow-up ─────────────
create table handoffs (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null,
  lead_id    uuid not null references leads(id),
  call_id    uuid references calls(id),
  to_user_id uuid references profiles(id),
  channel    text not null check (channel in ('live_transfer','notification','crm')),
  status     text not null default 'pending',
  created_at timestamptz not null default now()
);

create table meetings (
  id                uuid primary key default gen_random_uuid(),
  org_id            uuid not null,
  lead_id           uuid not null references leads(id),
  call_id           uuid references calls(id),
  owner_user_id     uuid references profiles(id),
  starts_at         timestamptz not null,
  ends_at           timestamptz not null,
  calendar_provider text,
  external_event_id text,
  status            text not null default 'scheduled'
);

create table follow_up_tasks (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null,
  lead_id    uuid not null references leads(id),
  kind       text not null check (kind in ('call','whatsapp','email','human_task')),
  due_at     timestamptz not null,
  status     text not null default 'pending',
  reason     text,
  created_by text not null check (created_by in ('system','ai','user'))
);

-- ───────────── Integrações e webhooks ─────────────
create table integrations (
  id        uuid primary key default gen_random_uuid(),
  org_id    uuid not null references organizations(id),
  kind      text not null,     -- meta_lead_ads, inbound_webhook, whatsapp_cloud, google_calendar, crm_*
  config    jsonb not null default '{}',
  secret_id uuid references secrets(id),
  status    text not null default 'pending',
  last_error text,
  updated_at timestamptz not null default now()
);

create table outbound_webhooks (
  id        uuid primary key default gen_random_uuid(),
  org_id    uuid not null,
  url       text not null,
  events    text[] not null,   -- lead.qualified, call.completed, meeting.scheduled...
  secret_id uuid references secrets(id),   -- assinatura HMAC
  active    boolean not null default true
);

create table webhook_deliveries (
  id           bigint generated always as identity primary key,
  org_id       uuid not null,
  webhook_id   uuid not null references outbound_webhooks(id) on delete cascade,
  event        text not null,
  payload      jsonb not null,
  status       text not null default 'pending',
  attempts     smallint not null default 0,
  last_error   text,
  next_retry_at timestamptz,
  created_at   timestamptz not null default now()
);

-- ───────────── Auditoria (append-only) ─────────────
create table audit_logs (
  id            bigint generated always as identity primary key,
  org_id        uuid,
  actor_type    text not null check (actor_type in ('user','system','ai','integration')),
  actor_user_id uuid,
  action        text not null,      -- lead.exported, agent.updated, recording.played, optout.created...
  entity_type   text,
  entity_id     text,
  diff          jsonb,
  ip            inet,
  created_at    timestamptz not null default now()
);

-- ───────────── RLS (mesmo padrão em todas as tabelas com org_id) ─────────────
alter table leads enable row level security;
alter table leads force row level security;
create policy tenant_isolation on leads
  using (org_id = app.current_org_id())
  with check (org_id = app.current_org_id());
-- ... repetido via migration para cada tabela de negócio; testes pgTAP garantem cobertura.
```

---

## 8. Plano de implementação por etapas

Cada etapa termina com **critérios de aceite** que você valida antes de seguirmos.

### Fase 1 — Fundação (≈1–2 semanas)
| Etapa | Entrega | Critério de aceite |
|---|---|---|
| 1.1 | Esqueleto do monorepo, Docker Compose (Postgres/Supabase local, Redis, API, web), `.env.example`, `docs/env.md`, CI (lint + testes) | `docker compose up` sobe tudo; CI verde |
| 1.2 | Migrations do esquema §7 + RLS em todas as tabelas + testes pgTAP de isolamento | Teste prova que usuário da empresa A não lê/escreve nada da empresa B |
| 1.3 | Auth (Supabase) + criação de empresa + convites + papéis + middleware de tenancy na API | Cadastro → cria empresa → convida usuário → papéis respeitados (testes de API) |
| 1.4 | Front: login, seleção de empresa, layout premium, páginas vazias navegáveis ligadas à API real | Navegação funcional com dados reais do banco (sem dados fictícios) |
| 1.5 | Auditoria + criptografia de segredos + logs estruturados | Ações sensíveis aparecem em `audit_logs`; segredos ilegíveis no banco |

### Fase 2 — Primeiro SDR funcional (≈2–3 semanas)
| Etapa | Entrega | Critério de aceite |
|---|---|---|
| 2.1 | LiveKit + SIP trunk (Twilio) configurados; 1 número BR | Chamada de saída real para um celular **do time** com áudio bidirecional |
| 2.2 | **Spike comparativo** (cascata × realtime × Retell) em ≥ 20 chamadas autorizadas | Relatório com latência p50/p95, avaliação de naturalidade e custo faturado → decisão registrada em ADR |
| 2.3 | Agente SDR em PT-BR: abertura obrigatória (IA + gravação), *barge-in*, silêncio, encerramento | Script de testes de conversa passa; opt-out falado funciona |
| 2.4 | Rastreador SPIN + editor de roteiro (versão simples) | Conversas cobrem S/P/I/N sem ordem rígida; testes unitários do rastreador |
| 2.5 | Detecção de caixa postal + transferência para humano | Casos reais testados com operadoras diferentes |
| 2.6 | Pré-checagens de compliance (bloqueio, horário, tentativas, créditos) | Testes cobrem cada bloqueio; nenhuma chamada sai fora das regras |

### Fase 3 — Qualificação (≈1–2 semanas)
Transcrição consolidada, Qualificador + Resumo (saída estruturada), nota em código com pesos por empresa, limites configuráveis, ficha do lead, histórico de tentativas, notificação/transferência de leads quentes, Supervisor (QA) com alertas de compliance. **Aceite:** em um conjunto de chamadas reais anotadas manualmente, a classificação concorda com a avaliação humana em ≥ 80% dos casos.

### Fase 4 — Dashboard (≈2 semanas)
KPIs do briefing (recebidos, ligações, atendidas, taxa de atendimento, quentes/mornos/frios, agendamentos, conversão, tempo médio, custo por lead qualificado, por campanha, por agente), relatórios exportáveis, gestão de agentes, voz, horários. **Aceite:** cada número do painel bate com consulta SQL de conferência.

### Fase 5 — Automações (≈2–3 semanas)
Meta Lead Ads (webhook `leadgen` + Graph API, assinatura verificada), webhook genérico de entrada, webhooks de saída com HMAC e retentativa, Google Calendar, WhatsApp Cloud API (follow-up com templates aprovados), CRM (primeiro: o que você usar). **Aceite:** lead real de formulário de teste do Meta é ligado em < 1 minuto dentro da janela permitida.

### Fase 6 — SaaS (≈2–3 semanas)
Planos, créditos, cobrança recorrente (comparar Stripe × gateways nacionais com Pix/boleto), limites por plano, painel administrativo da plataforma, onboarding self-service de números, preparação para escala (autoscaling de workers de voz, particionamento, backups, testes de carga).

---

## 9. Variáveis de ambiente previstas (detalhadas em `docs/env.md` na Fase 1)

`DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_SERVICE_ROLE_KEY` (só backend), `REDIS_URL`, `SECRETS_MASTER_KEY`, `OPENAI_API_KEY`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `META_APP_SECRET`, `META_VERIFY_TOKEN`, `GOOGLE_OAUTH_CLIENT_ID/SECRET`, `SENTRY_DSN`, `APP_BASE_URL`.

## 10. O que preciso de você para avançar

1. **Aprovar (ou ajustar) as decisões da §2.2**, em especial: Python/FastAPI no backend e LiveKit self-hosted como alvo, com spike comparativo na Fase 2.
2. **Onde o código vive:** diretório `ai-sdr/` neste repositório (como agora) ou um repositório novo dedicado (recomendado).
3. **Contas** (podem vir na Fase 2, não bloqueiam a Fase 1): novo projeto Supabase, conta Twilio com CNPJ para número BR, chave OpenAI.
4. **Revisão jurídica** do texto de abertura da chamada, do aviso no formulário de anúncio e da política de horários.
5. **Rotacionar a chave `service_role`** exposta no `kiwify-webhook` (ver §1.2).

---

## Fontes consultadas (dez/2026)
- Twilio — preços de voz Brasil: https://www.twilio.com/en-us/voice/pricing/br · SIP Trunking Brasil: https://www.twilio.com/en-us/sip-trunking/pricing/br · Regras BR: https://www.twilio.com/en-us/guidelines/br/regulatory
- Retell — modelo de preço por uso: https://www.retellai.com/learn/how-usage-based-pricing-works-for-ai-voice-agent-platforms · https://quiq.com/blog/retell-ai-pricing/
- Vapi — preço: https://www.zeeg.me/en/blog/post/vapi-ai-pricing · https://telnyx.com/resources/vapi-pricing
- OpenAI Realtime — modelos e custos: https://developers.openai.com/api/docs/models/gpt-realtime · https://developers.openai.com/api/docs/models/gpt-realtime-mini · https://developers.openai.com/api/docs/guides/realtime-costs
- Deepgram — preços: https://deepgram.com/pricing
- Telnyx Brasil: https://telnyx.com/phone-numbers/brazil · https://support.telnyx.com/en/articles/5464041-brazil-did-requirements
- Plivo Brasil: https://www.plivo.com/sip-trunking/pricing/br/
- LiveKit × Pipecat: https://livekit.io/field-guides/guide/livekit-vs-pipecat · https://www.forasoft.com/blog/article/pipecat-vs-livekit-agents
- 0303: https://exame.com/brasil/anatel-deixa-de-exigir-uso-do-prefixo-0303-em-ligacoes-de-telemarketing/ · https://teletime.com.br/16/01/2026/mpf-recomenda-volta-do-prefixo-0303-obrigatorio-para-telemarketing/
- Origem Verificada (STIR/SHAKEN): https://www.mobiletime.com.br/noticias/07/08/2026/anatel-6-bi-stir-shaken/ · https://www.mobiletime.com.br/noticias/02/09/2026/banco-do-brasil-origem-v/
