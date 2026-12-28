# Alertas de dependências

O workflow usa o [OSV-Scanner 2.8.1](https://github.com/google/osv-scanner/releases/tag/v2.8.1). O [OSV reúne fontes públicas](https://google.github.io/osv.dev/data/) como GitHub Advisory Database, PyPI Advisory Database e Rust Advisory Database. A comparação é feita no computador com as cópias públicas por ecossistema.

## Quando a verificação acontece

Ao executar `conferir ID`, uma tarefa que mudou dependências exige uma consulta válida para a revisão atual. O workflow executa a consulta se faltar evidência, se ela vencer ou se a revisão mudar. Enquanto houver bloqueios na triagem de segurança, resolva-os primeiro. Os testes de correção continuam disponíveis quando o único problema está nos avisos OSV.

`status` e `listar` mostram o estado registrado. Eles não baixam bases. Uma consulta avulsa sem ID verifica os arquivos elegíveis do projeto inteiro e não abre diário. A verificação de uma tarefa parte do commit inicial e examina os arquivos atuais afetados e as travas relacionadas. Se quiser incluir também dependências já existentes, use `--tudo` com o ID. Esse escopo mais amplo permanece nas conferências seguintes da tarefa.

## Como usar

Defina `$fluxo` como no [guia de operação](operacao.md). Para um levantamento avulso, use o primeiro comando. O segundo força a revalidação e o terceiro impede qualquer download.

```powershell
python -I -B $fluxo vulnerabilidades
python -I -B $fluxo vulnerabilidades --atualizar
python -I -B $fluxo vulnerabilidades --offline
```

No exemplo abaixo, `limite` é o identificador de uma tarefa aberta. Use `--locais` só em terminal privado. Ele mostra também nomes elegíveis, caminhos relativos e versões dos pacotes com alerta. Para obter a saída estruturada completa, coloque `--json` antes do comando.

```powershell
python -I -B $fluxo conferir limite
python -I -B $fluxo vulnerabilidades limite --locais
python -I -B $fluxo --json vulnerabilidades limite --tudo --offline
python -I -B $fluxo conferir limite --atualizar
```

## Como interpretar

| Resultado | Próxima ação |
| --- | --- |
| `sem_alertas` | Confira se os arquivos examinados representam o que será instalado. Prossiga com testes e revisão. |
| `alertas` | Abra os avisos públicos, avalie exposição e versões corrigidas, atualize o arquivo de versões conforme o processo do projeto e repita a consulta. |
| `inconclusiva` | Corrija o acesso às bases, o formato ou a cobertura e repita. O relatório pode conter alertas válidos sobre a parte examinada. |
| `sem_arquivos` | Nenhum inventário aplicável no escopo selecionado. Nenhuma comparação foi feita. Confira se precisa de uma consulta completa. |
| `pendente`, `interrompida`, `desatualizada` ou `vencida` | Repita `conferir ID`. Em ambiente sem rede, use `--offline` com o cache válido. |

Pendências retornam código 2. Isso inclui qualquer alerta encontrado, mesmo sem pontuação, e consultas inconclusivas. Uma revisão aprovada não remove esses avisos. A quantidade de pacotes conta pares de nome e versão por inventário. O workflow consulta versões distintas no disco e no índice do Git separadamente, mesmo que o índice ainda seja igual ao último commit ou que o arquivo tenha sido removido apenas do disco. A ferramenta preserva os grupos de avisos do scanner por pacote e ordena pela maior pontuação disponível. O terminal mostra até 100 alertas, com código OSV, CVEs e correções informadas quando disponíveis. Os eventos de correção podem se referir a linhas diferentes do pacote. Antes de escolher a versão, confirme o intervalo específico e a compatibilidade. O workflow não atualiza dependências do projeto.

## Arquivos consultados

| Base | Exemplos de arquivos de versões |
| --- | --- |
| npm | `package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock` |
| PyPI | `requirements*.txt`, `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pdm.lock`, `pylock.toml` |
| Go | `go.mod` |
| Maven | `gradle.lockfile`, `buildscript-gradle.lockfile` |
| NuGet | `packages.lock.json` |
| Packagist | `composer.lock` |
| crates.io | `Cargo.lock` |
| RubyGems | `Gemfile.lock`, `gems.locked` |
| Pub | `pubspec.lock` |

A lista de formatos segue os [extratores do OSV-Scanner](https://google.github.io/osv-scanner/supported-languages-and-lockfiles/). Manifestos sem versões resolvidas podem exigir um arquivo complementar. Um `pom.xml` sozinho, por exemplo, não resolve a árvore Maven neste modo. Os inventários do Python em texto exigem versões exatas com `==`. O leitor não segue inclusões, URLs ou caminhos externos. Considera os pacotes fixados independentemente dos marcadores de ambiente. Linhas não resolvidas deixam a cobertura pendente.

Para `pyproject.toml`, use Python 3.11 ou superior para conferir as declarações pelo leitor TOML padrão. Em versões anteriores, a falta desse leitor mantém a consulta do manifesto pendente. O workflow compara nomes e versões exatas das dependências diretas de `project.dependencies` e `tool.poetry.dependencies` com os pacotes examinados. Primeiro procura uma trava compatível. Considera `requirements.txt` da mesma pasta se ela não existir. Um arquivo de desenvolvimento ou restrições sozinho não cobre o manifesto. As versões fixadas nele ainda são examinadas se o arquivo entrar no escopo. Dependências dinâmicas exigem revisão. Confira também extras, grupos opcionais e a compatibilidade dos intervalos de versão.

No npm, o leitor confronta as declarações diretas de `package.json` com os descritores presentes nas travas v2 e v3 e cobra as versões registradas em `node_modules`, exceto vínculos locais. Se um manifesto estiver preparado no Git, inclua também a versão correspondente do arquivo de trava no índice. Um manifesto acompanhado só de trava npm v1 fica pendente porque faltam os descritores da raiz. Projetos com workspaces, versões legadas e outros formatos também precisam de revisão de consistência. Não há resolução online, execução de scripts de instalação, análise de chamadas ou consulta a registros privados. Dependências ausentes dos arquivos, versões não extraídas e falhas inéditas podem escapar. O resultado vale para os arquivos examinados e para os dados disponíveis naquele momento.

## Rede e privacidade

O fluxo baixa o binário oficial fixado para o sistema e confere seu SHA-256 contra os valores da publicação. As distribuições previstas são Windows, Linux e macOS em x64 e ARM64. O download usa HTTPS com destinos restritos ao GitHub, à distribuição de artefatos do GitHub e ao bucket público do OSV no Google Cloud Storage. Só as bases necessárias são solicitadas. Um serviço de distribuição pode observar o acesso, a plataforma e o ecossistema solicitado. Não são enviados nomes de pacotes, versões do projeto, arquivos, comandos, caminhos ou identificadores de repositórios.

A primeira execução pode baixar centenas de megabytes. A pasta `~/.cache/osv-publico` contém apenas o scanner, bases públicas e recibos de integridade. As duas instalações do mesmo usuário podem reutilizar esses dados públicos. As consultas não compartilham diários nem inventários entre projetos. Cada base vale até 24 horas desde a última consulta bem-sucedida à distribuição. Esse prazo mede quando a base foi consultada, sem garantir a publicação imediata de todo aviso novo.

O scanner executa em [modo offline](https://google.github.io/osv-scanner/usage/offline-mode/) com ambiente reduzido, configuração vazia e cópias temporárias dos arquivos selecionados. O limite é de 128 inventários, 48 MiB para o conjunto de arquivos de versões, 48 MiB para o lote de objetos do índice, 2 MiB por manifesto auxiliar, 48 MiB de saída do scanner e 180 segundos por execução do scanner, além do tempo de download. O diário mantém o resumo, a validade e a revisão, sem caminhos, versões de bibliotecas, saídas brutas ou descrições externas. Use o canal privado do projeto para tratar os achados. A proteção de comandos diretos do Codex continua independente dessa consulta.
