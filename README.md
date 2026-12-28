# Prova · Workflow IA para Codex

**Quais testes passaram? Que requisito cada um cobre? O código mudou depois?**

Prova é uma skill para o Codex e uma ferramenta de terminal que ajuda a responder a essas três perguntas. Cada tarefa guarda seus critérios, execuções e pendências em um diário local. Se uma alteração invalidar o resultado, o relatório avisa antes da entrega.

[Experimentar](#experimente-sem-instalar) · [Instalar](#instale-no-codex) · [Guia dos comandos](prova/references/operacao.md) · [Contribuir](CONTRIBUTING.md)

## Painel de entregas · 2.0.0

> $prova Continua de onde parei. O que já está pronto e o que falta para entregar?

O Prova confere as frentes locais, recupera a decisão vigente e sugere o próximo passo. Quando há mais de uma entrega, você pode escolher qual retomar. Peça o mapa de impacto antes de editar ou um rascunho de PR para revisar os testes. Se houver uma meta, compare a mesma amostra antes e depois. [Como usar o painel](prova/references/operacao.md).

## Planejamento de frentes · 1.5.0

> $prova Planeje a exportação em duas frentes. O que posso fazer ao mesmo tempo e que decisão falta?

O plano sugere perguntas, identifica edições concorrentes e mostra quem depende de quem. A missão e os critérios de uma frente disponível podem virar uma tarefa com `--do-plano`. Consulte o [guia de operação](prova/references/operacao.md).

## Práticas do projeto · 1.6.0

> $prova Confira o comentário do PR sobre a busca. Se a hipótese se confirmar, proponha um teste que eu possa reaproveitar.

Uma falha seguida do teste aprovado pode embasar uma prática local. Você escolhe a versão que quer reaproveitar. Pedidos relacionados passam a receber a sugestão no mesmo repositório.

## Mapa de impacto · 1.7.0

> $prova Se eu mudar essa regra, quais partes do projeto podem ser afetadas e quais testes devo conferir?

O comando `impacto` procura consumidores diretos e indiretos nas fontes locais e sugere testes. A análise tem limites por linguagem, tamanho e forma de importação.

## Continuidade entre sessões · 1.4.0

Você pode reunir as tarefas da API e da tela de um pedido mesmo quando elas estão em branches diferentes.

> $prova Retome a entrega da exportação. O que já foi testado, o que mudou e o que falta para as partes funcionarem juntas?

O Codex consulta a entrega, a decisão vigente, as notas e as revisões de cada tarefa. Se houver várias opções plausíveis, apresenta os nomes para escolher. Quando há várias frentes, separa os testes individuais do teste de integração. O [guia de operação](prova/references/operacao.md) mostra como criar uma entrega, vincular tarefas existentes e retomar pelo terminal.

## Experimente sem instalar

Com Python 3.10 ou mais recente e Git no PATH, clone o projeto e rode a demonstração. No Linux e macOS, substitua `python` por `python3` se necessário.

```sh
git clone https://github.com/Harley062/workflow-ia-codex.git
cd workflow-ia-codex
python -I -B demo.py
```

Um sistema de reservas recusa um grupo de cinco pessoas quando há exatamente cinco vagas. O exemplo cria um repositório temporário, corrige a comparação e confere se um teste detecta a volta do defeito.

```text
1/4 · Falha reproduzida. A última vaga era recusada.
2/4 · Correção verificada. 2 testes passaram.
3/4 · A asserção LIMITE detectou a regressão na cópia temporária.
4/4 · Código alterado. As duas provas venceram e precisam ser refeitas.
```

O último passo altera a regra de propósito. A demonstração termina com as provas vencidas e remove o exemplo temporário. Nenhum perfil do Codex é alterado.

## Instale no Codex

Execute o instalador na pasta do projeto.

```sh
python -I -B instalar.py
```

Abra uma nova conversa no Codex em um projeto Git e faça um pedido como este.

> $prova Corrija o cálculo de vagas. Permita reservar a quantidade exata e recuse uma pessoa a mais. Mostre qual teste verifica cada caso.

Para continuar em outra sessão, indique o que deseja retomar.

> $prova Retome a tarefa desta branch. O que foi verificado, o que mudou e qual é o próximo passo?

O instalador usa `$CODEX_HOME/skills/prova` ou `~/.codex/skills/prova`. Ele preserva as outras skills e o arquivo `AGENTS.md`. Para atualizar, rode o instalador de novo. Se houver edições locais na skill, a atualização para e avisa. Para remover, use `python -I -B instalar.py --remover`. O diário permanece no computador.

## Como funciona

| Etapa | Evidência |
| --- | --- |
| Escopo | Objetivo e critérios observáveis da tarefa |
| Teste | Resultado, quantidade reconhecida, duração e revisão verificada |
| Mutação opcional | Uma mudança no código provoca exatamente a falha esperada |
| Revisão | Parecer independente na trilha crítica e validação de uso quando prevista |
| Entrega | Pendências por critério, verificação de referências e revisão atual |

O comando `conferir` retorna 2 se houver pendências. Saída zero em uma suíte sem nenhum teste reconhecido deixa a prova inconclusiva. Uma checagem simples, como `git diff --check`, tem registro separado.

A ferramenta funciona também [direto no terminal](prova/references/operacao.md). Não há pacotes Python obrigatórios. A mutação aceita testes diretos em Python e Node.js com fontes explícitas em cópias temporárias.

## Vulnerabilidades de dependências · 1.3.0

`conferir ID` consulta os alertas do OSV automaticamente quando a tarefa altera dependências. A comparação acontece no computador com bases públicas de nove ecossistemas. Na primeira consulta, o workflow baixa e verifica o OSV-Scanner e as bases necessárias. Uma base válida pode ser reutilizada por até 24 horas.

Para verificar o projeto inteiro sem abrir uma tarefa, execute o comando na raiz Git usando o caminho da skill instalada.

```powershell
$baseCodex = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$fluxo = Join-Path $baseCodex 'skills/prova/scripts/fluxo.py'
python -I -B $fluxo vulnerabilidades
```

Use `--offline` para proibir downloads ou `--atualizar` para revalidar as bases. Alertas e verificações inconclusivas deixam a tarefa pendente. O [guia de vulnerabilidades](prova/references/vulnerabilidades.md) detalha formatos, privacidade e como localizar pacotes afetados.

## Segurança · 1.2.0

Os comandos `provar` e `mutar` agora recusam programas e argumentos fora das formas previstas para testes. A triagem local examina alterações do disco, do índice e do commit atual em relação à base da tarefa. Indícios de credenciais impedem a execução e a conclusão. Mudanças sensíveis, como acesso, dependências e publicação, exigem teste e revisão independente da versão atual. Acrescentar arquivos ao índice pode vencer provas anteriores.

```powershell
python -I -B prova/scripts/fluxo.py seguranca
python -I -B prova/scripts/fluxo.py seguranca --tudo
```

Use o primeiro comando para alterações locais e o segundo para a árvore elegível inteira. Dentro de uma tarefa use `seguranca ID` e depois `conferir ID`. A triagem de código é local. A etapa de dependências compara versões com avisos públicos. Mantenha o ambiente de testes isolado. Consulte [segurança](prova/references/seguranca.md) para interpretar os alertas, conferir casos negados e identificar o que exige revisão manual.

Para proteger também comandos diretos do Codex, configure o hook opcional no perfil. Troque a pasta do exemplo pela raiz de um projeto Git. Repita `--projeto` para incluir outros remotos.

```powershell
python -I -B configurar_hook.py --projeto "../meu-app"
```

Revise a configuração em **Configurações → Hooks** ou `/hooks`. O Codex aguarda a sua confiança antes de executar o hook. Ele avalia comandos e patches em sessões dentro da seleção e nunca aprova uma ação. Para remover só esse registro, use `python -I -B configurar_hook.py --remover`. A instalação e a remoção da skill são independentes.

## Referências e documentação · 1.1.0

O relatório aceita linhas e intervalos, inclusive em arquivos com espaços e acentos. Uma citação como `tela inicial/ação.ts:2-8` só passa se o arquivo tiver todo o trecho. Se alguém renomear o arquivo, a conferência aponta o caminho antigo e segue verificando as outras referências.

`conferir` também verifica links locais nas páginas Markdown alteradas desde a base da tarefa. Para conferir todas as páginas, use `docs`. A leitura ignora exemplos de código nos formatos descritos no [guia de operação](prova/references/operacao.md), não abre links externos e não edita os documentos.

## Privacidade e limites

- O diário SQLite em `~/.prova/workflow` separa repositórios, cópias de trabalho e branches. Decisões técnicas podem ser consultadas pelas branches do mesmo repositório. Não inclua dados privados nos resumos.
- O código registra hashes do comando e do trecho final da saída, sem gravar o comando ou a saída bruta no diário. Prova não envia o histórico para um servidor.
- A comparação usa o commit e os [arquivos elegíveis](prova/scripts/contexto.py) antes e depois da execução. Formatos não cobertos, arquivos ignorados e alterações desfeitas no intervalo exigem revisão à parte.
- O executor não é uma sandbox. Use apenas testes confiáveis em ambiente isolado. Eles podem ler arquivos, alterar o repositório e acessar a rede.
- A escolha das suítes e a associação aos critérios precisam de revisão humana. Os pareceres e aceites registrados são declarações. O programa não autentica o revisor nem autoriza publicar.

## Créditos

Criado por [Harley062](https://github.com/Harley062) com assistência do Codex. As ideias de prova, revisão independente e teste de mutação foram inspiradas pelo [Workflow IA da H.Tech para Claude Code](https://github.com/H-Tech-Consultoria-em-Tecnologia/workflow-ia-claude-code). Esta implementação em Python funciona de forma independente.
