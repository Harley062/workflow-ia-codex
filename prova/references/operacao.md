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