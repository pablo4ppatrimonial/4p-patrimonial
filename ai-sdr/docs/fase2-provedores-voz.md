# Fase 2: comparativo de provedores de voz e telefonia

> Situação: **proposta, aguardando sua escolha.** Nenhuma linha de código de voz foi escrita e nenhuma chamada foi feita.
> Data da pesquisa: 15/dez/2026. Preços em US$, de tabela pública, sem impostos, IOF ou descontos por volume.
> Esta página substitui os valores marcados **[verificar]** nas seções 3 e 5 de `00-arquitetura-e-plano.md`.

Cada número traz o tipo de fonte:

- **(oficial)**: lido na página de preços do próprio fornecedor.
- **(terceiros)**: só encontrado em blogs ou agregadores; trate como estimativa.
- **(cálculo)**: conta nossa, com as premissas da seção 2.

Os custos e a latência reais serão medidos no spike da etapa 2.2. A decisão final vem daí, não desta tabela.

---

## 1. Preços por componente

### 1.1 Telefonia (Brasil)

| Item | Preço | Fonte |
|---|---|---|
| Twilio Elastic SIP Trunking: saída para **celular BR** | US$ 0,0623/min | (oficial) [Twilio SIP BR](https://www.twilio.com/en-us/sip-trunking/pricing/br), página "atual em out/2026" |
| Twilio SIP: saída para fixo BR / capitais | US$ 0,0270/min | (oficial), mesma página |
| Twilio SIP: saída a partir de número **0303** | US$ 0,0580/min | (oficial), mesma página |
| Twilio SIP: entrada (número local) | US$ 0,0060/min | (oficial), mesma página |
| Twilio: número local BR | US$ 4,25/mês | (oficial), mesma página |
| Twilio: gravação | US$ 0,0025/min | (oficial) [página em PT](https://www.twilio.com/pt-br/sip-trunking/pricing/br) |
| Twilio Programmable Voice (sem SIP): celular BR | US$ 0,0663/min | (oficial) [Twilio Voice BR](https://twilio.com/voice/pricing/br). Mais caro e com mais latência; não recomendado |
| Operadora SIP nacional | **cotar** | Sem tabela pública. É a maior alavanca de custo (ver seção 3) |

### 1.2 Infraestrutura de mídia (LiveKit)

| Item | Preço | Fonte |
|---|---|---|
| LiveKit **self-hosted** (open source) | US$ 0 de licença; paga só o servidor | Apache-2.0 |
| LiveKit Cloud: minutos de sessão de agente | 1.000 min/mês grátis (Build); depois US$ 0,01/min (Ship/Scale) | (oficial) [livekit.com/pricing](https://livekit.com/pricing), [docs de cobrança](https://docs.livekit.io/deploy/admin/billing/) |
| LiveKit Cloud: minutos SIP de terceiros | 1.000 grátis; depois US$ 0,004 (Ship) ou US$ 0,003/min (Scale) | (oficial), mesma página |
| LiveKit Cloud Build: concorrência | até 5 sessões de agente simultâneas | (oficial) [quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/) |

### 1.3 STT (fala para texto, streaming)

| Item | Preço | Fonte |
|---|---|---|
| Deepgram Nova-3 multilíngue (inclui PT-BR) | US$ 0,0058/min | (oficial) [deepgram.com/pricing](https://deepgram.com/pricing) |
| Deepgram Flux multilíngue (detecção de turno integrada) | US$ 0,0078/min | (oficial), mesma página |
| Ressalva | Terceiros dizem que parte desses valores é **promocional** (regular ~US$ 0,0077–0,0092/min) | (terceiros) [smallest.ai](https://smallest.ai/blog/deepgram-pricing-plans-cost-what-you-get-in-2026), [diyai.io](https://diyai.io/ai-tools/speech-to-text/deepgram-pricing-2026/) |

Usamos a faixa **US$ 0,006–0,009/min** nas contas.

### 1.4 TTS (texto para fala)

| Item | Preço | Fonte |
|---|---|---|
| ElevenLabs Flash / Turbo (baixa latência) | US$ 0,05 por 1.000 caracteres | (oficial) [elevenlabs.io/pricing/api](https://elevenlabs.io/pricing/api) |
| ElevenLabs Multilingual v2 / v3 (mais natural, mais lento) | US$ 0,10 por 1.000 caracteres | (oficial), mesma página |
| Cartesia Sonic | ~1 crédito por caractere, vendido em pacotes; **~US$ 0,037–0,05 por 1.000 caracteres** | Unidade (oficial) [docs.cartesia.ai/pricing](https://docs.cartesia.ai/pricing); valor em US$ (cálculo) a partir de [cartesia.ai/pricing](https://cartesia.ai/pricing) |

### 1.5 LLM da conversa

| Modelo | Entrada / saída por 1M tokens | Fonte |
|---|---|---|
| **Claude Haiku 5.5** (`claude-haiku-5-5`) | US$ 0,10 / US$ 0,50 (prompts até 100K tokens) | (oficial) tabela de preços da Anthropic |
| Claude Sonnet 5.5 (`claude-sonnet-5-5`) | US$ 2 / US$ 10; leitura de cache US$ 0,10 | (oficial) tabela de preços da Anthropic |

Notas técnicas para voz:

- O **Haiku 5.5 vem com raciocínio ligado e esforço `medium` por padrão**. Para voz, ele deve rodar com `thinking: {type: "disabled"}` e esforço `low` ou `medium`, senão o tempo até a primeira palavra sobe.
- O **Sonnet 5.5 não aceita `disabled`**; desliga o raciocínio com `thinking: {type: "between_tools"}`.

### 1.6 Speech-to-speech (um modelo faz ouvir, pensar e falar)

| Item | Preço | Fonte |
|---|---|---|
| OpenAI **gpt-realtime-2.1-mini**: áudio | US$ 10 por 1M tokens de entrada, US$ 20 por 1M de saída, US$ 0,30 por 1M de entrada em cache | (oficial) [página do modelo](https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini) |
| Conversão para minuto | ~600 tokens/min de áudio de entrada, ~1.200 tokens/min de áudio de saída | (terceiros) [cekura.ai](https://www.cekura.ai/blogs/openai-realtime-api-pricing) |
| Custo médio de uma ligação de 5 min | **~US$ 0,021/min com cache; ~US$ 0,052/min sem cache** | (terceiros), mesma fonte |
| Ressalva | O modelo antigo `gpt-realtime-mini` aparece como descontinuado | (oficial) [página do modelo antigo](https://developers.openai.com/api/docs/models/gpt-realtime-mini) |

O custo por minuto cresce com a duração, porque cada turno reprocessa o histórico de áudio.

### 1.7 Plataformas gerenciadas (referência de mercado)

| Item | Preço | Fonte |
|---|---|---|
| Retell AI: infraestrutura de voz | US$ 0,055/min | (oficial) [retellai.com/pricing](https://retellai.com/pricing) |
| Retell AI: TTS das vozes da plataforma | US$ 0,015/min | (oficial), mesma página |
| Retell AI: LLM | variável, conforme o modelo | (oficial), mesma página |
| Vapi: taxa de hospedagem | US$ 0,05/min; STT, LLM, TTS e telefonia são cobrados à parte | (terceiros) [cloudtalk.io](https://cloudtalk.io/blog/vapi-ai-pricing), [telnyx.com](https://telnyx.com/resources/vapi-pricing); página oficial [vapi.ai/pricing](https://vapi.ai/pricing) não confirmada |

---

## 2. Premissas do custo por minuto (cálculo)

O minuto é de conversa **atendida**. Chamada não atendida não é cobrada pela operadora; caixa postal atendida é cobrada.

- **Fala do agente:** ~45% do tempo. Em PT-BR são ~15 caracteres/s, o que dá **~400 caracteres por minuto de ligação**.
- **STT:** fica ligado o tempo todo e cobra o minuto inteiro.
- **LLM em cascata:** ~6 turnos por minuto. Cada turno envia ~4.000 tokens (roteiro, contexto do lead e histórico) e gera ~60 tokens.
  - Haiku 5.5 sem cache: 24K × 0,10/M + 360 × 0,50/M ≈ **US$ 0,003/min**.
  - Sonnet 5.5 com o prefixo em cache: ≈ **US$ 0,005–0,01/min**.
- **Servidor próprio (LiveKit + workers):** ~US$ 0,003–0,006/min com ocupação razoável. No início, com pouco volume, o custo fixo pesa mais (ver seção 4).
- **Câmbio de referência:** R$ 5,50 por US$. Os valores em reais não incluem IOF nem impostos.

---

## 3. Custo por minuto de cada opção

| Componente (US$/min) | A. Retell + Twilio SIP | B. Vapi + Twilio SIP | **C. LiveKit próprio, cascata** | C2. LiveKit Cloud, cascata | D. LiveKit próprio + gpt-realtime-2.1-mini |
|---|---|---|---|---|---|
| Plataforma / mídia | 0,055 | 0,050 | 0,003–0,006 | 0,014 (0,01 agente + 0,004 SIP) | 0,003–0,006 |
| STT (Deepgram) | incluso | 0,006–0,009 | 0,006–0,009 | 0,006–0,009 | — |
| LLM (Haiku 5.5) | 0,003 | 0,003 | 0,003 | 0,003 | 0,021–0,052 (áudio) |
| TTS | 0,015 | 0,015–0,020 | 0,015–0,020 (Cartesia ou ElevenLabs Flash) | 0,015–0,020 | — |
| Telefonia (celular BR, Twilio) | 0,0623 | 0,0623 | 0,0623 | 0,0623 | 0,0623 |
| **Total US$/min** | **~0,135** | **~0,136–0,144** | **~0,089–0,100** | **~0,100–0,108** | **~0,086–0,120** |
| **Total R$/min** | ~0,74 | ~0,75–0,79 | **~0,49–0,55** | ~0,55–0,60 | ~0,47–0,66 |

Leitura:

1. **A telefonia é 62–70% do custo nas opções C e D.** A troca de STT, TTS ou LLM muda poucos centavos. Uma operadora nacional mais barata (ou o fixo a US$ 0,027 quando o lead informar fixo) muda muito mais.
2. **As plataformas gerenciadas (A e B) custam ~40% a mais** por minuto, por causa da taxa de plataforma. Em troca, a primeira ligação sai em horas, não em dias.
3. **D (speech-to-speech) empata com C em ligações curtas** e fica mais cara nas longas. É a de menor latência, mas a voz é do catálogo OpenAI, e o controle de roteiro e as regras de compliance falados são mais difíceis de garantir.
4. **Trocar Haiku 5.5 por Sonnet 5.5** acrescenta ~US$ 0,003–0,008/min com cache bem feito. Fica como opção se a qualidade do SPIN exigir.

---

## 4. Custos fixos mensais (fase inicial)

| Item | Valor | Observação |
|---|---|---|
| Número BR Twilio | US$ 4,25/número | (oficial) Exige CNPJ e Regulatory Bundle |
| Servidor LiveKit + worker do agente (São Paulo) | ~US$ 40–120 | (cálculo) 1 VM de 4 vCPU para mídia e workers aguenta dezenas de chamadas simultâneas; medir no spike |
| LiveKit Cloud (alternativa ao servidor próprio) | US$ 0 no Build (1.000 min de agente, 5 simultâneas) | (oficial) Bom para o spike; em produção paga por minuto |
| Supabase Pro | ~US$ 25 | Já previsto no plano |

---

## 5. Latência esperada (a medir no spike)

O alvo é a resposta começar em **até 800 ms** depois que o lead para de falar. Os valores abaixo são orçamento de engenharia, não medição.

| Etapa | Cascata (C) | Speech-to-speech (D) |
|---|---|---|
| Fim de turno (VAD / detector de turno) | 200–400 ms | 200–400 ms (VAD do servidor) |
| STT final | 50–150 ms | — |
| LLM até o 1º token (raciocínio desligado) | 200–500 ms | 300–600 ms até o 1º áudio |
| TTS até o 1º áudio | 75–200 ms | (incluso acima) |
| Rede: telefonia + servidor em SP + APIs nos EUA | 100–200 ms | 100–200 ms |
| **Total** | **~650–1.450 ms** | **~600–1.200 ms** |

Para ficar abaixo de 800 ms na cascata:

- usar o detector de turno do LiveKit ou o Flux, que fecha o turno mais cedo;
- tocar o TTS em streaming a partir da primeira frase;
- manter o prompt em cache;
- hospedar mídia e worker em São Paulo, perto da operadora.

O spike mede p50 e p95 de cada opção com chamadas reais.

---

## 6. Recomendação

**Opção C: LiveKit self-hosted, cascata Deepgram + Claude Haiku 5.5 + Cartesia ou ElevenLabs Flash, com Twilio Elastic SIP.**

Motivos:

- É a mais barata (~R$ 0,50/min) e não tem taxa de plataforma.
- Mídia e dados ficam em infraestrutura nossa, o que ajuda na LGPD.
- Cada peça fica atrás de uma interface nossa. Trocar STT, TTS, LLM ou operadora é configuração, não reescrita.

Plano do spike (etapa 2.2), sempre para **números do próprio time, com autorização**:

1. **2.1:** subir a infraestrutura no **LiveKit Cloud Build** (grátis até 1.000 min) e fazer a primeira chamada real com Twilio SIP. Isso evita configurar servidor antes de provar o áudio. A migração para self-hosted vem depois, na mesma base de código.
2. **2.2:** comparar C (cascata) com D (gpt-realtime-2.1-mini) em ≥ 20 chamadas. Retell (A) entra só como referência opcional de latência e naturalidade, com créditos de teste.
3. **Decisão:** registrar a escolha em ADR com latência p50/p95, nota de naturalidade dada por pessoas do time e custo **faturado** nas contas de cada fornecedor.

Em paralelo, **cotar uma operadora SIP nacional**, que é a maior economia possível (seção 3).

---

## 7. O que preciso de você

Contas para criar, ou dizer qual já existe:

| Conta | Para quê | Custo para começar |
|---|---|---|
| **Twilio** (com CNPJ e Regulatory Bundle BR) | Número BR e SIP trunk | Número ~US$ 4,25/mês + ~US$ 0,06/min de teste; aprovação do bundle pode levar dias |
| **LiveKit Cloud** | Mídia e SIP durante o spike | US$ 0 no Build |
| **Deepgram** | STT | Crédito de boas-vindas costuma cobrir o spike |
| **Anthropic (Claude API)** | LLM da conversa | Centavos no spike |
| **Cartesia e/ou ElevenLabs** | TTS | Plano de entrada (alguns dólares) |
| **OpenAI** (opcional) | Comparar com speech-to-speech (opção D) | Centavos a poucos dólares |

Custo total estimado do spike: ~20–40 chamadas de 2–4 min ≈ 100 min × US$ 0,10 ≈ **US$ 10**, mais o número e os planos de entrada.

As chaves **não** devem ser coladas no chat. Elas entram no `.env` local e, em produção, no cofre de segredos da Fase 1 (`secrets`, cifrado por empresa).
