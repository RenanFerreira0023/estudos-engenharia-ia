# Roteiro do vídeo (até 10 min)

> **Versão atual: [roteiro_video.html](roteiro_video.html)**, com os blocos 2:00 e 3:45 no LangGraph Studio,
> cronômetro e botões de copiar. Este .md é a primeira versão, com terminal e playground.

O vídeo precisa mostrar, segundo o enunciado e o professor:
- **delegação real:** o router ou o supervisor manda uma tarefa a um especialista, e o resultado volta composto;
- **um mecanismo de confiabilidade funcionando:** a pausa humana, o auditor, um guardrail ou o watchdog;
- **pelo menos um trace explicado** no LangSmith;
- **webcam ligada** o tempo todo.

As falas abaixo são sugestões. Fale com as suas palavras; não leia.

---

## Antes de gravar (checklist)

- [ ] Fechar abas com coisas pessoais e esconder o `.env` (não abrir o arquivo durante a gravação).
- [ ] Terminal aberto na pasta `Projeto final`, fonte grande (Ctrl + roda do mouse).
- [ ] Abas já abertas no navegador:
  1. `docs/fluxo_construido.html`;
  2. LangSmith → Datasets & Experiments → `secretaria-v1-v2-projeto-final` (comparação v1 × v2);
  3. o trace da v1 no caso "Segundo as mensagens" (o mesmo do print 3);
  4. o trace da v2 no mesmo caso (print 4);
  5. `http://localhost:8000/secretaria/decidir/playground/` (só funciona com o servidor ligado).
- [ ] Servidor da API ligado num segundo terminal: `..\..\.venv\Scripts\python.exe scripts\servidor_api.py`.
- [ ] Rodar uma vez o cenário 3 antes de gravar, para garantir que a chave e a internet estão funcionando.
- [ ] Cronômetro à vista.

---

## 0:00 – 0:45 · Abertura e problema

**Tela:** sua webcam em destaque, ou o relatório na primeira página.

> "Eu sou o Renan. Este é o projeto final de Arquiteturas Multiagentes. Continuei a Secretária IA do bloco anterior:
> ela lê a conversa de um grupo de uma pequena empresa e responde sobre agenda, clientes e pagamentos. O problema
> que justificou vários agentes é este: **a conversa e o banco discordam**. No grupo, alguém diz que o cliente pagou
> R$ 5.000, mas só R$ 3.000 foram confirmados no financeiro. Um agente só lia uma das fontes e respondia com
> segurança."

## 0:45 – 2:00 · O desenho

**Tela:** `fluxo_construido.html`, no grafo.

Aponte com o mouse, de cima para baixo:
> "Na **entrada**, um LLM lê o pedido e escolhe a rota: isso é o **Agent Router**. Mas quem decide se a pessoa
> **pode** usar a rota é uma tabela em Python. O **supervisor** executa a fila em Python e chama três especialistas,
> cada um um subgrafo ReAct embrulhado como **AgentTool**: Fontes, que lê a conversa; Registros, que cuida da agenda;
> Financeiro, que lê o banco. Quando eles divergem, o **consenso ponderado** decide pelo peso da fonte. Depois, um
> **auditor** de outro modelo confere a resposta, e se houver algo para gravar, o grafo **para e espera uma pessoa**."

Uma frase sobre as cores: azul é Python, amarelo é LLM, vermelho é pessoa.

## 2:00 – 3:45 · Delegação real (cenário 3)

**Tela:** terminal.

```powershell
..\..\.venv\Scripts\python.exe scripts\v2_cenarios.py --caso 3
```

Enquanto roda (cerca de 15 s), comente as linhas de progresso que aparecem:
> "Pedido entendido: fontes. Fontes trabalhando. Conferindo os relatos. Financeiro trabalhando. Isso é o
> **streaming**: o usuário vê o progresso, não só o texto final."

Quando terminar, aponte:
- `entrada → fontes`: o router escolheu o Fontes, porque o pedido diz "segundo as mensagens";
- `consenso → financeiro`: o consenso viu relato de pagamento e **chamou o Financeiro sozinho**;
- `CONSENSO: ... votos conversa 500000, financeiro 300000 ... motivo_parada peso_da_fonte`;
- a **RESPOSTA**: "R$ 3.000 confirmados; a conversa menciona R$ 5.000 (M0009, M0037)".

> "A coordenação mudou o resultado: sem o Financeiro, a resposta seria R$ 5.000. Os pesos são 0,8 para o
> financeiro, que é confirmado por uma pessoa, e 0,2 para a conversa. A conversa sozinha nunca vence."

## 3:45 – 5:45 · Pausa humana pela API (checkpoint)

**Tela:** navegador, no playground da API.

1. Abra `http://localhost:8000/secretaria/perguntar/playground/`.
2. Preencha `usuario: ana`, `sessao: video`, e o pedido:
   `Agende uma visita presencial ao cliente Alfa em 15/01/2027, das 14h às 15h, no CEP 01310-100, número 1000.`
3. Clique em **Start**. A saída vem com **`situacao: aguardando_decisao`** e a proposta descrita.

> "O grafo parou no `interrupt`. Nada foi gravado. A proposta mostra exatamente o que vai para o banco: dia, hora
> em Brasília, endereço."

4. Abra `http://localhost:8000/secretaria/decidir/playground/` e preencha `usuario: ana`, `sessao: video`,
   `acao: editar`, `inicio: 2027-01-15T15:00:00-03:00`, `fim: 2027-01-15T16:00:00-03:00`.
5. Clique em **Start**. A resposta diz **"Gravado: visita ... das 15:00 às 16:00"**.

> "A pessoa trocou 14h por 15h, e só então o grafo continuou e gravou. Isso é interrupt, authorize e resume. A
> conversa fica num checkpoint em SQLite: se o servidor reiniciar no meio, a pausa continua lá."

**Plano B** (se o playground der trabalho): `..\..\.venv\Scripts\python.exe scripts\v2_cenarios.py --caso 2`. Ele
mostra a pausa, a edição para 15h e a gravação, mas a decisão é feita pelo script. Diga isso em voz alta.

## 5:45 – 8:00 · O trace do erro real (LangSmith)

**Tela:** LangSmith.

1. **Comparação v1 × v2** (print 1):
   > "Avaliei a versão anterior e a nova no mesmo dataset de 7 casos, 2 vezes cada, em três granularidades: a
   > resposta, o primeiro passo e a trajetória. A v2 tirou 1,00 em tudo; a v1, entre 0,64 e 0,86."
2. **Tabela da v1 caso a caso** (print 2), na linha "Segundo as mensagens":
   > "Aqui está o mais interessante: a v1 acertou a **resposta**, mas errou o **primeiro passo** e a
   > **trajetória**. Só a nota da resposta esconderia o erro."
3. **Trace da v1** (print 3): abra o `supervisor` e mostre a saída.
   > "O supervisor da v1 é um LLM que decide a cada passo. Mesmo com uma regra no prompt dizendo 'se o pedido fala
   > das mensagens, comece pelo Fontes', ele foi direto ao Financeiro."
4. **Trace da v2** (print 4):
   > "Na v2, o LLM escolhe a rota uma vez só, na entrada, e a ordem é código. A trajetória ficou certa nas duas
   > repetições. Esse foi o erro real que guiou o redesenho."

(Se sobrar tempo: o segundo erro real, a "próxima visita" que ia para o Fontes e respondia com uma data passada,
encontrado pela API e corrigido com uma regra no router.)

## 8:00 – 9:15 · Produção e comparação de frameworks

**Tela:** relatório (seção 2.4 e 2.5) ou os prints 5 e 6.

Fale rápido, um item por frase:
> "A busca semântica do Fontes está no **Supabase com pgvector**. Lá ficam só IDs e vetores, sem o texto das
> mensagens, e com RLS ligado. A API está em **LangServe**, pronta para implantação; não deixei pública porque usaria
> a minha chave da OpenAI. E refiz o agente Fontes em **CrewAI**: os dois acertaram 10 de 10, mas o CrewAI gastou
> cerca de 60% mais tokens e o dobro do tempo, e não tem pausa humana no meio. Por isso o sistema ficou no LangGraph."

## 9:15 – 10:00 · Fechamento

**Tela:** webcam.

> "O que eu aprendi: toda vez que eu deixei o LLM decidir algo que tinha resposta certa — a ordem, a hora, o
> acesso —, ele errou em algum momento. O que funcionou foi tirar essas decisões do LLM e colocar em código ou numa
> pessoa. Os limites que ficaram: o dataset é pequeno, os pesos do consenso foram escolhidos à mão, e a API não tem
> autenticação real. Obrigado."

---

## Se der errado na hora

| Problema | O que fazer |
|---|---|
| Cenário demorou ou deu erro de API | Mostrar o log pronto em `evidencias/v2_rodada9_14-12.log` e dizer que é a execução de 14/12 |
| Playground não abre | Plano B do cenário 2 |
| Passou de 10 min | Cortar o "se sobrar tempo" do trace e encurtar o bloco 8:00 |
