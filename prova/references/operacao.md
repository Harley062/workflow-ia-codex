# Operação local

No PowerShell, dentro do repositório, defina o caminho uma vez na sessão. Se a skill estiver em outra pasta, use o caminho informado pelo Codex.

```powershell
$baseCodex = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$fluxo = Join-Path $baseCodex 'skills/prova/scripts/fluxo.py'
python -I -B $fluxo diagnostico
python -I -B $fluxo decisoes
python -I -B $fluxo listar
```

Opções globais antes do comando. Use `--projeto PASTA` para outra raiz, `--json` para saída estruturada, `--estado PASTA` para um diário isolado fora do Git. O diagnóstico é local e não grava no repositório.

## Painel e resultado da entrega

Use `painel` em uma conversa nova. Com mais de uma entrega ativa, escolha o ID ou solicite `painel --todas`. Esta segunda opção consulta as revisões locais de cada entrega. O resumo aponta o que já passou, a decisão necessária, as validações humanas, as partes disponíveis e o próximo passo. Para conferir as provas e os motivos, use `retomar ID`.

O plano e o painel deixam em espera as frentes que só dependem de revisão ou validação de uso, têm aceite recusado ou perderam acesso à pasta de trabalho. Um pedido de ajustes volta a exigir trabalho. O rascunho identifica a revisão Git e a cópia local conferida. Se houver alterações locais, confirme o que entrou no commit antes de compartilhar a evidência.

```powershell
python -I -B $fluxo painel busca
python -I -B $fluxo --json painel busca
python -I -B $fluxo painel busca --rascunho
```

O rascunho é um texto local. O resumo pode conter texto de objetivos, decisões e critérios. Revise a confidencialidade, a precisão e o destino antes de compartilhar. Ele não envia mensagens nem cria revisões remotas.

### Medir o efeito

Registre a meta, a amostra, a fonte e o valor observado antes da mudança. Defina a regra de comparação com `menor` para valores até a meta ou `maior` para valores a partir da meta. Os exemplos abaixo são fictícios e pressupõem uma entrega ativa chamada `busca`.

```powershell
python -I -B $fluxo resultado busca --indicador "Tempo até a lista aparecer" --unidade ms --meta 1000 --direcao menor --amostra lote-a --ambiente sintetico --antes 1450 --fonte "Ensaio inicial"
```

Após medir a mesma operação sobre a revisão verificada, preencha `$serie` com o número retornado pela base. Indique a mesma amostra, unidade e ambiente. A unidade e a meta já estão fixadas na série.

```powershell
python -I -B $fluxo resultado busca --serie $serie --amostra lote-a --ambiente sintetico --depois 980 --fonte "Ensaio final"
python -I -B $fluxo resultado busca --historico
python -I -B $fluxo painel busca
```

- Os valores admitem vírgula ou ponto decimal, até 12 dígitos inteiros e 8 casas. O cálculo decimal usa o valor final menos o inicial. A meta e a diferença são informações distintas.
- O ambiente identifica a origem declarada do número. As opções são `sintetico`, `local`, `homologacao` e `producao`. O comando não executa o ensaio, acessa servidores ou comprova a qualidade da medição. Só registre valores efetivamente obtidos no escopo autorizado, sem dados pessoais, caminhos privados ou segredos.
- A série considera a última base registrada. Uma nova decisão exige outra base. O valor final só pode ser registrado após a verificação técnica. Se as revisões ou a composição da entrega mudarem, o painel deixa de usar o resultado antigo como atual. O histórico permanece disponível.
- A meta não substitui aprovação ou revisão. É possível demonstrar um resultado técnico sem ter uma medição de efeito. Se não houver dados comparáveis, explicite essa limitação.

## Planejar antes de editar

Crie uma entrega com `entrega exportar --objetivo "Exportar pedidos"`. `plano exportar` sugere uma pergunta quando reconhecer um pedido genérico de exportação, melhoria ou desempenho. A sugestão é uma heurística. Verifique o contexto e registre apenas uma questão que de fato muda o resultado. `entrega ID --decisao` guarda a decisão confirmada e encerra a pergunta pendente.

```powershell
python -I -B $fluxo plano exportar --pergunta "Quais pedidos entram no arquivo?"
python -I -B $fluxo entrega exportar --decisao "Incluir todas as páginas filtradas"
python -I -B $fluxo plano exportar --frente api --responsavel dados --missao "Gerar o arquivo" --criterio "Uma linha por pedido" --editar docs/exportacao.md --editar src/exportar.py
python -I -B $fluxo plano exportar --frente tela --responsavel interface --missao "Oferecer download" --criterio "Baixar os pedidos filtrados" --ler docs/exportacao.md --editar src/tela.ts
python -I -B $fluxo --json plano exportar --locais
python -I -B $fluxo nova gerar --entrega exportar --frente api --do-plano
```

- Uma atribuição declara missão, papel técnico, critérios, arquivos para editar ou consultar e dependências `--depende NOME`. Repita as opções de arquivo, dependência e critério conforme necessário. Usar o mesmo nome de frente substitui a atribuição inteira. `plano ID --retirar NOME` remove apenas a atribuição. A tarefa continua vinculada.
- Os caminhos relativos ficam no diário local e aparecem na consulta com `--locais`. Não use dados privados nem nomes de pessoas. Dois editores do mesmo arquivo ficam em disputa. Quem lê espera por quem edita. A comparação é por caminho declarado, sem distinguir maiúsculas. Arquivos ainda não criados também podem ser declarados. O plano não bloqueia o editor nem reserva arquivos no Git.
- O campo `disponiveis` orienta a divisão das frentes. A pergunta formal pausa a distribuição. Disputas e ciclos impedem as frentes envolvidas e seus dependentes de avançar. Outras frentes independentes continuam disponíveis. O comando não inicia processos de agentes.
- `nova TAREFA --entrega ID --frente NOME --do-plano` recupera a missão e os critérios da frente disponível. Para uma tarefa já existente use `vincular`. Os critérios declarados no plano precisam constar literalmente na tarefa vinculada. Se mudar um critério, reveja o vínculo e teste novamente. Uma nova atribuição também exige novas evidências da frente e nova conferência da integração.

## Aprendizado com a revisão

O fluxo guarda práticas por repositório e por versão. O caso e a sugestão são resumos técnicos. Não copie comentários brutos, links privados, credenciais ou identificadores pessoais.

```powershell
python -I -B $fluxo pratica resposta-recente --propor --tema busca --entrega catalogo --frente tela --suite ordem --caso "A resposta anterior cobriu o termo mais novo" --sugestao "Testar respostas em ordem inversa"
python -I -B $fluxo praticas --pendentes
python -I -B $fluxo pratica resposta-recente
```

1. A proposta exige uma frente verificável, teste aprovado e uma execução anterior com falha na mesma suíte, com o mesmo comando e ao menos um critério comum. Ambas as execuções devem começar após a decisão e a atribuição vigentes. Interrupção, bloqueio e checagem simples não servem. Confira a causa da falha e as asserções. O vínculo técnico sozinho não prova a interpretação do comentário.
2. Leia o caso, a sugestão e a origem. A versão é o número da proposta. Somente após uma decisão real, use `pratica ID --aprovar --versao N --fonte TEXTO` ou `--recusar` com a versão e a referência sanitizada. Antes da aprovação, o workflow confere novamente a prova. Se ela mudou, prepare outra proposta e obtenha uma nova decisão.
3. Consulte `praticas` ou `praticas --tema busca`. `nova` e `retomar` sugerem até cinco práticas aprovadas cujo tema aparece por palavras inteiras no texto do trabalho. Use um tema curto, sem acentos, com hífen entre palavras. As sugestões não alteram critérios nem executam ações.
4. Para desativar uma prática aprovada, registre a decisão com `pratica ID --retirar --versao N --fonte TEXTO`. Para substituí-la, faça outra proposta com o mesmo ID após a retirada. `pratica ID --historico` mantém o histórico. A decisão é declaratória e local. Não há autenticação de revisor, treinamento do modelo ou sincronização entre computadores.

## Antecipar impacto

Use o mapa antes de mexer em código compartilhado. O modo padrão mostra totais e limites. No terminal privado, use `--locais` para ver nomes de arquivos, com até 100 em cada lista e dez na lista dos mais utilizados.

```powershell
python -I -B $fluxo impacto --mapa --locais
python -I -B $fluxo impacto --arquivo src/regra.py --locais
python -I -B $fluxo impacto --entrega exportar --locais
python -I -B $fluxo impacto --tarefa dados --locais
```

Sem seletor, os alvos vêm das mudanças locais. `--tarefa` inclui mudanças desde a base da tarefa nesta pasta. `--entrega` usa os arquivos de edição declarados no plano. Repita `--arquivo` para escolher vários arquivos. O grafo é sempre calculado sobre as fontes disponíveis na pasta Git atual. Consulte cada outra frente em sua própria pasta quando necessário.

O mapa procura importações Python com análise sintática, referências relativas usuais em JavaScript e TypeScript, além de formas simples em Dart, PHP com `__DIR__` e Ruby com `require_relative`. Ele percorre consumidores diretos e indiretos e sugere arquivos de teste pelo nome. Não executa o código, instala dependências ou considera um teste aprovado. Revise as sugestões antes de selecionar a suíte.

A análise é parcial. O leitor aceita fontes elegíveis em UTF-8, até 1 MiB por arquivo, 32 MiB e 2.500 arquivos por consulta. Prioriza alvos e testes pelo nome. Pode perder dependências dinâmicas, aliases, importações externas, rotas, injeção de dependências e arquivos ignorados pelo Git. As heurísticas podem incluir falsos positivos, inclusive texto em comentários. Um resultado vazio não garante ausência de impacto. Verifique manualmente contratos, dados persistidos, limites de acesso e integrações.

Quando não resolve uma importação simples de Python pelos caminhos conhecidos e há um único módulo com aquele nome, o mapa inclui a ligação como estimativa. O campo `por_nome` informa quantas ligações do mapa inteiro foram inferidas dessa forma. Módulos ambíguos ficam de fora.

## Continuar entre sessões

A entrega reúne tarefas que pertencem ao mesmo pedido no repositório local. Para um ajuste isolado, os comandos de tarefa continuam suficientes. Para trabalho em várias conversas, crie a entrega uma vez e vincule cada tarefa na própria pasta Git.

```powershell
python -I -B $fluxo entrega exportar --objetivo "Entregar o CSV de pedidos filtrados"
python -I -B $fluxo entrega exportar --decisao "Incluir todas as páginas filtradas"
python -I -B $fluxo nova dados --entrega exportar --frente api --objetivo "Montar o arquivo" --criterio "Gerar uma linha por pedido filtrado"
```

Na pasta em que a tarefa `botao` já foi registrada, use o primeiro comando abaixo. O segundo consulta a entrega em outra sessão, em qualquer worktree do mesmo repositório.

```powershell
python -I -B $fluxo vincular botao --entrega exportar --frente tela
python -I -B $fluxo retomar exportar
```

Com duas ou mais frentes, reserve uma tarefa diferente para o teste conjunto na pasta de integração. Vincule antes de executar o teste integrado. Use uma suíte que exerça de fato a interação e confira o que ela prova.

```powershell
python -I -B $fluxo nova juntar --entrega exportar --integracao --objetivo "Conferir a exportação completa" --criterio "Baixar pela tela o arquivo que a API produziu"
python -I -B $fluxo --json retomar exportar --exigir
```

- `retomar` mostra a única entrega ativa ou lista as opções se houver ambiguidade. Sem entrega ativa, consulte `listar` e `status ID` na pasta. `retomar --listar` inclui as arquivadas. `--locais` inclui nomes de branches disponíveis no terminal privado. Cada frente mostra o contexto de `diagnostico`, objetivo, nota, revisão e provas. O JSON acrescenta os critérios e a cobertura.
- `--exigir` retorna 2 com pendências, sem seleção ou em entrega arquivada. Sem a opção, a consulta informativa retorna 0. Falha operacional retorna 1. A consulta não dispara testes, downloads do OSV, troca de branch, merge ou publicação. Para atualizar evidências use os comandos da tarefa na pasta de origem.
- A associação usa o contexto da pasta e da branch. Nenhuma conversa inteira, caminho absoluto ou URL é copiada para o vínculo. Uma pasta removida, trocada de branch ou fora do repositório fica indisponível. Para substituir, confira a identidade, use `entrega exportar --retirar tela` e vincule a tarefa correta. O histórico da anterior permanece. Clones independentes e máquinas diferentes têm diários próprios.
- Uma decisão nova invalida na entrega os testes e pareceres anteriores, mesmo se o código permanecer igual. O aceite antigo deixa de valer para a entrega. Isso não obriga quem executa os testes a obter um novo aceite humano para relatar a verificação técnica. O histórico e o estado da tarefa isolada continuam disponíveis.
- O nome da frente assume o ID da tarefa se omitido. `integracao` é reservado à opção `--integracao`. Um nome ou uma tarefa não pode ocupar duas posições na mesma entrega. Criar a tarefa e vinculá-la é uma operação única.
- Uma nova `--decisao` registra o resumo vigente completo e pede nova verificação das provas anteriores. Repetir o mesmo texto preserva o resultado. Use `entrega exportar --historico` para consultar mudanças e `--arquivar` ou `--reabrir` para trocar a situação sem apagar nada nem declarar aceite.
- O teste executa sobre o disco. Alterações no índice combinadas com diferenças locais elegíveis deixam o conjunto pendente. Entre pastas distintas, a frente deve estar sem alterações locais e o commit de cada frente deve integrar a história Git da pasta de integração. Se o histórico foi reescrito ou condensado, refaça a vinculação e os testes sobre as revisões efetivas. Na mesma pasta, a conferência usa a mesma foto do código. O Git confirma ancestralidade. Confira também o comportamento depois de conflitos e reversões.
- Os limites de leitura de fontes, segurança e revisão de cada tarefa continuam valendo. Sem revisão disponível ou com alteração observada durante a consulta, investigue a pendência ou repita a leitura. O diário local não sincroniza autorizações, identidades nem publicação.

## Segurança antes dos testes

Consulte [segurança](seguranca.md) para ver as formas aceitas pelo executor, os limites da triagem e a configuração opcional de comandos diretos no Codex. Rode `seguranca` para alterações locais ou `seguranca ID` para a base da tarefa. Veja os nomes das fontes elegíveis só em terminal privado com `--locais`. Resolva bloqueios antes de rodar as provas.

## Alertas de dependências

`conferir ID` consulta automaticamente o OSV quando uma dependência muda. Use `vulnerabilidades` para o repositório inteiro ou `vulnerabilidades ID --tudo` para registrar a consulta completa na tarefa. Sem `--tudo`, a consulta com ID considera o escopo da mudança. Ambos os comandos aceitam `--offline` ou `--atualizar`. Veja [formatos, acesso à rede e tratamento de alertas](vulnerabilidades.md) antes de usar `vulnerabilidades --locais` em terminal privado.

## Exemplo fictício de regra de limite

```powershell
python -I -B $fluxo nova limite --objetivo "Aceitar a quantidade disponível" --criterio "Igual ao limite passa e acima falha" --risco normal --mutacao
python -I -B $fluxo seguranca limite
python -I -B $fluxo provar limite --suite unidade -- python -m unittest discover -s tests
python -I -B $fluxo mutar limite --alvo regra.py --linha 2 --antes '<=' --depois '<' --arquivo caso.py --espera LIMITE -- python caso.py
python -I -B $fluxo status limite
python -I -B $fluxo --json historico limite
python -I -B $fluxo conferir limite
```

Em `regra.py` a linha 2 deve conter uma única ocorrência do operador. O teste direto em `caso.py` deve conter uma asserção como `assert aceita(5,5), 'LIMITE'`. A mutação compara duas cópias temporárias, exige sucesso original e uma única falha de asserção com mensagem literal prevista. Inclua todos os módulos necessários com `--arquivo` repetido. Use Python ou Node diretos e arquivos UTF-8 relativos de código e teste. Arquivos ocultos, privados e links são recusados. Evite dependências do projeto que não cabem na cópia. Se faltar suporte, faça prova equivalente em ambiente de teste e declare o limite.

## Comandos e decisões

- `nova ID --objetivo TEXTO --criterio TEXTO` aceita repetir o critério. ID em minúsculas, dígitos e hífens. Use `--risco rapida|normal|critica`, `--mutacao` e `--uso` conforme necessário. Para aumentar risco use `elevar ID critica --resumo MOTIVO`.
- `provar ID --tipo checagem -- git diff --check` valida uma checagem simples. Só a trilha rápida pode terminar apenas com checagem. Quando houver vários critérios, indique os números cobertos pela suíte com `--cobre 1 --cobre 2` antes de `--`. O vínculo é declarado e precisa de revisão. Para testes, o padrão exige código zero e resumo positivo reconhecido, como unittest, pytest, Node test, Jest ou Vitest em inglês. Reconhecer um formato de saída não libera seu comando. Resultado ambíguo pede inspeção. Use nomes diferentes em `--suite` para verificações distintas. Repita o mesmo nome ao corrigir a suíte. `--tempo` vale de 1 a 7200 segundos por execução e o padrão é 300. Arquivos .bat e .cmd são recusados no Windows. Use o executável real, como node.
- `revisao ID aprovada|ajustes`, `uso ID validado|reprovado` e `aceite ID aceito|recusado` exigem `--codigo HASH --fonte REFERENCIA --resumo TEXTO`. Obtenha o prefixo atual em `status`, confirme com a revisão efetivamente avaliada e use referência técnica sem dados pessoais. O registro é declaratório. Aceite humano não é necessário para relatar uma prova técnica, nem implica autorização operacional.
- `nota ID --resumo TEXTO` registra pendências e próximas ações. `decisoes --registrar TEXTO` registra uma decisão técnica confirmada para este repositório. Para substituir uma orientação, identifique a anterior no novo registro. `metricas` resume tentativas e duração da branch. Interprete com a cobertura de testes e a avaliação de uso.
- `conferir ID` retorna 0 para critérios mecânicos satisfeitos, 2 para pendências e 1 em falhas operacionais. `status` permite consultar pendências sem código 2. Use `conferir ID --commit HASH --referencia arquivo.py:12` para validar o HEAD e a existência de linhas citadas. Repita `--referencia` para outros arquivos. Confira os critérios de negócio separadamente. O histórico mantém os eventos antigos após mudanças.

## Referências e documentação

Execute no repositório com `$fluxo` definido conforme o início deste guia.

```powershell
python -I -B $fluxo conferir limite --referencia "tela inicial\ação.ts:2-8" --referencia regra.py:2
python -I -B $fluxo conferir limite --documento README.md
python -I -B $fluxo docs
python -I -B $fluxo docs README.md "docs/primeiros passos.md"
```

- As linhas começam em 1 e os dois extremos contam. Um arquivo vazio não tem linha 1. Use o caminho relativo completo, com barras normais ou invertidas. Cada referência é verificada por conta própria.
- `listar`, `status` e `conferir` revisam as páginas elegíveis `.md` e `.mdx` diferentes do commit inicial da tarefa, inclusive arquivos novos fora do índice. Se faltar o commit de base, todas as páginas elegíveis entram. Use `--documento` para incluir outra página nessa conferência. A lista explícita de referências e páginas vale só para aquela execução.
- `docs` é uma consulta sem criação de diário. Sem argumentos, lê todas as páginas elegíveis. Com caminhos, restringe a leitura à seleção. Retorna 2 se encontrar pendências. Em caso de mudança de nome ou remoção, faça uma verificação completa para localizar links antigos em páginas inalteradas.
- O leitor reconhece links e imagens Markdown diretos, inclusive nomes com espaços entre sinais de menor e maior, parênteses simples, acentos, porcentagem literal e `%23`. Resolve os caminhos a partir da página e trata uma barra inicial como raiz do projeto. Não abre a rede, não altera arquivos nem lê o conteúdo do destino para validar um link.
- Exemplos em linha entre crases, blocos cercados por crases ou tis e linhas com quatro espaços ou tabulação ficam de fora. Links externos, âncoras e parâmetros não são validados. HTML, referências indiretas, estruturas aninhadas ou multilinha e links gerados pela aplicação precisam de revisão manual. Destinos ignorados pelo Git ou fora da raiz podem exigir conferência à parte.

## Limites

A impressão cobre HEAD, índice do Git e conteúdo local das fontes, testes, documentos e manifestos elegíveis conhecidos pelo Git, inclusive arquivos novos não ignorados. O filtro está em `scripts/contexto.py`. Revise separadamente arquivos ignorados, dados, binários, configurações privadas, submódulos e formatos fora do filtro. Uma edição desfeita entre leituras pode passar despercebida. Repetir a prova na revisão final. O diário não guarda o comando ou sua saída bruta, apenas resumos, códigos e hashes. Para diagnosticar falha, obtenha a saída sanitizada no ambiente isolado do projeto.

Este executor reduz variáveis herdadas e usa uma pasta de usuário temporária. Ele **não é uma sandbox**. O comando de prova roda no repositório e pode carregar configurações locais, acessar rede e alterar arquivos. Inspecione antes e siga o isolamento previsto pelo projeto. Não use comandos produtivos, arquivos privados ou serviços reais. Não considere o reconhecimento textual ou o diário local uma assinatura confiável. O hook opcional cobre somente comandos e patches suportados no escopo selecionado após revisão pelo usuário.
