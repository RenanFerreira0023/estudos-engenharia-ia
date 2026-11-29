# Desafio 2 · Registrar um pagamento só com aprovação

Código: [pagamento_aprovacao.py](pagamento_aprovacao.py)

No grupo, o Bruno escreveu “o Alfa pagou a 2ª parcela, R$ 3.000”. A Secretária
propõe o registro, mas pela política da equipe **pagamentos acima de R$ 1.000
só entram com aprovação humana**; os menores entram direto.

Padrão da aula: `interrupt()` **condicional** dentro do nó e a decisão humana
voltando por `Command(resume=...)`. Tudo em Python puro, sem LLM.

## Desenho do grafo

```mermaid
graph TD;
    __start__([START]) --> verificar
    verificar --> aprovar
    aprovar -.valor > R$ 1.000: interrupt e espera resume.-> aprovar
    aprovar --> registrar
    registrar --> __end__([END])
```

O grafo é linear. A pausa acontece **dentro** de `aprovar`, só quando a regra
pede; por isso não aparece como aresta no `draw_mermaid()` (a seta tracejada
acima é só ilustrativa).

## Estado e nós

| Chave | Quem grava | Para quê |
| --- | --- | --- |
| `mensagem_id`, `projeto`, `valor` | entrada | O pagamento proposto. |
| `verificado` | `verificar` | A mensagem existe, é do projeto e há parcela em aberto com esse valor. |
| `decisao` | `aprovar` | `auto_approved`, `approved`, `rejected` ou `bloqueado`. |
| `resultado` | `registrar` | Texto final. |

| Nó | O que faz |
| --- | --- |
| `verificar` | Só leitura, como o `audit_agent` da aula. Confere `MENSAGENS` e `PARCELAS_ABERTAS`. |
| `aprovar` | Não verificado → `bloqueado`. Valor > 1.000 → `interrupt(payload)` com pergunta, mensagem, projeto e valor; o retorno do `interrupt` é a decisão. Senão → `auto_approved`. |
| `registrar` | Grava em `PAGAMENTOS` só se `approved` ou `auto_approved`; senão registra a rejeição no `resultado`. |

Compilado com `MemorySaver()`; cada caso usa um `thread_id` próprio e roda com
`stream_mode="updates"` para mostrar o caminho.

## Decisões

| Decisão | Por quê |
| --- | --- |
| `interrupt()` e não `interrupt_before` | `interrupt_before=["aprovar"]` pararia **sempre**, até para R$ 500. O `interrupt()` fica dentro do nó e só pausa quando `valor > 1000`, que é exatamente a política. Ele também leva um payload (o que a pessoa precisa ver) e recebe a decisão como valor de retorno. |
| Verificação falha → `bloqueado`, sem pausa | Não faz sentido pedir aprovação humana para uma mensagem que não existe. (Caso extra, além do enunciado.) |
| A gravação fica só em `registrar` | `aprovar` é re-executado do início quando o grafo retoma; se gravasse ali, haveria risco de gravar duas vezes. |
| `PAGAMENTOS` com chave `thread_id` | Para provar, caso a caso, o que foi e o que não foi gravado. |

## Como rodar

```powershell
.venv\Scripts\python "Arquiteturas Multiagentes com LangGraph\aula 25-11\Desafio 2 - Registrar um pagamento so com aprovacao\pagamento_aprovacao.py"
```

Para pausar com R$ 3.000 e retomar com a decisão que você escolher:
acrescente `--decisao approved` (ou `rejected`, ou qualquer texto, que vira
rejeição).

## Evidências (29/11/2026)

```text
CASO 1 · R$ 3.000 com Command(resume='approved')
  [pag-approved] caminho: verificar -> __interrupt__
  payload de __interrupt__: {'pergunta': 'Aprovar registro de pagamento acima de R$ 1.000?', 'mensagem_id': 'M0010',
    'mensagem': 'o Alfa pagou a 2ª parcela, R$ 3.000', 'projeto': 'projeto Alfa', 'valor': 3000.0}
  get_state -> next: ('aprovar',)
  get_state -> estado salvo: {'mensagem_id': 'M0010', 'projeto': 'projeto Alfa', 'valor': 3000.0, 'verificado': True,
    'decisao': '', 'resultado': ''}
  PAGAMENTOS antes do resume: {}
  [pag-approved] caminho: aprovar -> registrar
  resultado: Pagamento de R$ 3000.00 (projeto Alfa) REGISTRADO (approved).

CASO 2 · R$ 3.000 com Command(resume='rejected') em outra thread
  [pag-rejected] caminho: verificar -> __interrupt__
  get_state -> next: ('aprovar',)
  [pag-rejected] caminho: aprovar -> registrar
  resultado: Pagamento de R$ 3000.00 (projeto Alfa) REJEITADO pelo operador.

CASO 3 · R$ 500 (abaixo do limite)
  [pag-500] caminho: verificar -> aprovar -> registrar
  resultado: Pagamento de R$ 500.00 (projeto Beta) REGISTRADO (auto_approved). | next: ()

CASO 4 · mensagem inexistente M9999 (R$ 3.000)
  [pag-invalido] caminho: verificar -> aprovar -> registrar
  resultado: Pagamento NÃO registrado: mensagem ou parcela em aberto não conferem.

PAGAMENTOS no fim: {'pag-approved': {... 'valor': 3000.0, 'decisao': 'approved'},
                    'pag-500': {... 'valor': 500.0, 'decisao': 'auto_approved'}}

Verificações:
  [OK] R$ 3.000: pausa com payload (mensagem, projeto, valor)
  [OK] R$ 3.000: nada gravado antes do resume
  [OK] R$ 3.000: next aponta para 'aprovar'
  [OK] Pausa não perde o estado (verificado=True salvo)
  [OK] Retomada roda só aprovar -> registrar (verificar não repete)
  [OK] 'approved' grava
  [OK] 'rejected' não grava
  [OK] R$ 500: auto_approved, sem pausa, direto ao fim
  [OK] Mensagem inexistente: bloqueado sem pausa e sem gravar
```

**Como ler a prova de que a pausa não perde o estado:** depois do
`__interrupt__`, o `get_state` mostra `verificado=True` salvo e `next=('aprovar',)`.
Na retomada, o caminho é `aprovar -> registrar`: o `verificar` **não** roda de
novo, porque o resultado dele já estava no checkpoint.

## Governança: quem responde por um pagamento errado aprovado

O `interrupt()` transfere a decisão para uma pessoa identificada. Se um
pagamento errado for aprovado, a responsabilidade é de **quem aprovou** (o
operador que enviou `approved`), dentro da política definida pela **equipe
dona do processo** (que fixou o limite de R$ 1.000). O sistema responde pela
parte dele: verificar a mensagem e a parcela e mostrar no payload tudo o que a
pessoa precisa para decidir. Para isso valer na prática, faltaria registrar
**quem** aprovou e **quando** (hoje o resume só carrega a palavra `approved`).

## Limites

- **Sem identidade do aprovador:** o resume traz só a decisão; não há usuário
  nem horário da aprovação.
- **`MemorySaver` em RAM:** se o processo cair durante a pausa, a aprovação
  pendente se perde. Em produção, um checkpointer persistente (SQLite/Postgres).
- **Pagamentos abaixo do limite entram sem ninguém ver:** é a política pedida,
  mas um erro de R$ 500 passa direto se a verificação aceitar.
- **Verificação simples:** compara o valor exato com a parcela em aberto; não
  lê o texto da mensagem nem trata pagamento parcial.
