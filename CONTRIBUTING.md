# Como contribuir

Para relatar um problema, descreva o comportamento esperado, o resultado observado, o sistema operacional e as versões de Python e Git. Prefira um exemplo mínimo com dados inventados. Não anexe o diário, segredos, caminhos privados ou material de terceiros.

Para propor uma correção, reproduza a falha com um teste antes de alterar o comportamento. Use Python 3.10 ou superior, Git e Node.js para cobrir os casos de JavaScript. Rode os comandos na raiz do repositório.

```sh
python -B -m unittest discover -s tests -v
python -I -B demo.py
git diff --check
```

Na proposta, indique o caso corrigido, as verificações executadas e os limites que restaram. Se mudar um comando, atualize o [guia](prova/references/operacao.md). Para problemas que envolvam credenciais ou dados pessoais, evite publicar detalhes em issues abertas.
