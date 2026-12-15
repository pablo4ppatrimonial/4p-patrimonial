# ADR 0001: pipeline de voz da Fase 2

- **Situação:** aceita para a etapa 2.1; será confirmada ou revista com os dados medidos no spike 2.2.
- **Data:** 15/dez/2026.

## Contexto

O produto faz ligações reais em português para leads brasileiros. Os critérios são custo por minuto, latência da resposta (alvo: até 800 ms), naturalidade da voz, controle sobre roteiro e compliance, e onde os dados ficam (LGPD). O comparativo com preços e fontes está em `docs/fase2-provedores-voz.md`.

## Decisão

Opção **C**:

- **Mídia:** LiveKit Agents (código aberto). No spike, roda no LiveKit Cloud (plano grátis). Em produção, a escolha entre Cloud e servidor próprio em São Paulo será feita com os custos medidos.
- **Telefonia:** Twilio Elastic SIP Trunking com número brasileiro.
- **Conversa em cascata:**
  - Deepgram Nova-3 (`pt-BR`) para fala em texto;
  - Claude Haiku 5.5 com raciocínio desligado e esforço `low` para a resposta;
  - Cartesia Sonic 3 ou ElevenLabs Flash para texto em fala.

O usuário aprovou essa opção em 15/dez/2026.

Cada provedor fica atrás de uma configuração do serviço (`VOICE_TTS_PROVIDER`, `VOICE_LLM_MODEL` etc.). Trocar de provedor não exige reescrever o agente.

## Consequências

- O custo estimado é ~US$ 0,09–0,10/min (~R$ 0,50). A telefonia é 62–70% desse valor, então cotar uma operadora nacional é a principal alavanca de economia.
- O áudio passa por provedores nos EUA (Deepgram, Anthropic, Cartesia/ElevenLabs). Isso precisa constar na política de privacidade e nos contratos (LGPD).
- O plugin oficial do LiveKit para Claude não desliga o raciocínio. Por isso existe um ajuste próprio (`sdr_voice/claude_llm.py`), coberto por teste.
- A gravação do LiveKit Cloud fica desligada (`record=False`). Gravar ligações será uma decisão separada, com aviso ao lead.

## Alternativas consideradas

- **Retell / Vapi:** mais rápidas para começar, mas ~40% mais caras por minuto e com o áudio e a transcrição sob controle de terceiros.
- **Speech-to-speech (gpt-realtime-2.1-mini):** latência menor e custo parecido em ligações curtas. Por outro lado, é mais caro em ligações longas, tem menos controle do roteiro e oferece só as vozes do catálogo da OpenAI. Continua como comparação no spike 2.2.
