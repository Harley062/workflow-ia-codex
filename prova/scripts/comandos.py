"""Admissão por forma de comando, antes de abrir um processo local.

Use somente com executáveis, repositório, testes e configurações revisados.
Testes ainda podem carregar plugins ou ler configurações. Não são aceitos
scripts via npm, inclusive "npm test", por causa do ciclo de vida implícito.
Esta lista restringe enganos na CLI. Não isola processos, rede ou arquivos,
não valida o conteúdo de binários e não detecta todo segredo em texto livre.
"""

import re
import sys
from pathlib import PureWindowsPath

_NEGADO = "Comando não permitido nesta etapa. Confira o programa, as opções e os caminhos relativos."
_RESTRITO = "Comando recusado por possível dado sensível, ação operacional ou sintaxe de shell."
_PERIGO = re.compile(
    r"[\x00-\x1f\x7f;&|<>\x60$%\"']|://|"
    r"(?:^|[./\\\s:_-])(?:deploy|publish|prod(?:uction|u[cç][aã]o)?|release|migrate|migrar)"
    r"(?=$|[./\\\s:_=-])|"
    r"(?:^|[/\\])\.env(?:$|\.)|"
    r"(?:^|[\s._-])(?:token|secret|senha|password|passwd|api[_-]?key|authorization|bearer)"
    r"(?:$|[:=\s])",
    re.I,
)
_PYTHON = re.compile(
    r"(?:(?:\.[/\\])?\.venv[/\\](?:Scripts|bin)[/\\])?python(?:3(?:\.\d+)?)?(?:\.exe)?", re.I
)
_SCRIPT = re.compile(
    r"(?:(?:test|teste|caso)(?:_[\w-]+)?|[\w-]+_test)\.py|[\w.-]+\.(?:test|spec)\.[cm]?js"
)
_UNIT = {"-q", "-v", "-f", "-b", "--quiet", "--verbose", "--failfast", "--buffer"}
_PYTEST = {"-q", "-qq", "-v", "-vv", "-x", "-s", "-ra", "--quiet", "--verbose", "--disable-warnings"}


def _alvo(s: str) -> bool:
    """Separa o seletor do pytest antes de rejeitar caminhos externos ou ocultos."""
    return bool(
        re.fullmatch(r"[\w.*][\w .*/\\-]*(?:::[\w.-]+)*", s)
        and all(not p.startswith(".") for p in PureWindowsPath(s.partition("::")[0]).parts)
    )


def _argumentos(args: list[str], opcoes: set[str], com_valor: set[str]) -> bool:
    itens = iter(args)
    for s in itens:
        if s in com_valor:
            if not _alvo(next(itens, "")):
                return False
        elif s not in opcoes and not _alvo(s):
            return False
    return True


def _admitido(programa: str, args: list[str], tipo: str) -> bool:
    if programa == sys.executable or _PYTHON.fullmatch(programa):
        inicio = 0
        while inicio < len(args) and args[inicio] in {"-I", "-B", "-u", "-s"}:
            inicio += 1
        args = args[inicio:]
        if len(args) >= 2 and args[0] == "-m" and args[1] in {"unittest", "pytest", "ruff"}:
            programa, args = args[1], args[2:]
            if programa == "unittest":
                return _argumentos(
                    args, _UNIT, {"-s", "-p", "-t", "-k", "--start-directory", "--pattern"}
                )
        else:
            return _script(args, python=True)
    else:
        programa = programa.removesuffix(".exe")

    if programa == "pytest":
        limites = {s for s in args if re.fullmatch(r"--maxfail=\d+", s)}
        return _argumentos(args, _PYTEST | limites, {"-k", "-m"})
    if programa == "node":
        if args[:1] == ["--test"]:
            return _argumentos(args[1:], {"--test-reporter=spec", "--test-reporter=tap"}, set())
        if tipo == "checagem" and len(args) == 2 and args[0] == "--check":
            return _alvo(args[1])
        return _script(args, python=False)
    if tipo == "mutacao":
        return False
    if programa == "jest":
        return _argumentos(args, {"--runInBand", "--ci"}, set())
    if programa == "vitest":
        return args[:1] == ["run"] and all(map(_alvo, args[1:]))
    if tipo == "checagem":
        if programa == "git" and args[:1] == ["diff"] and "--check" in args:
            return all(s in {"--check", "--staged", "--cached", "HEAD"} for s in args[1:])
        if programa == "ruff":
            if args[:1] == ["check"]:
                return _argumentos(args[1:], {"--no-cache", "--no-fix", "--quiet"}, set())
            return args[:2] == ["format", "--check"] and all(map(_alvo, args[2:]))
    return False


def _script(args: list[str], python: bool) -> bool:
    if len(args) != 1 or not _alvo(args[0]):
        return False
    nome = PureWindowsPath(args[0]).name
    return bool(_SCRIPT.fullmatch(nome)) and nome.endswith(".py") == python


def conferir_comando(argv: list[str], tipo: str) -> str | None:
    """Devolve None para argv admitido e motivo sem ecoar argumentos nos demais casos."""
    if tipo not in ("teste", "checagem", "mutacao") or not isinstance(argv, list) or not argv:
        return _NEGADO
    if any(not isinstance(s, str) or not s or s != s.strip() or _PERIGO.search(s) for s in argv):
        return _RESTRITO
    return None if _admitido(argv[0], argv[1:], tipo) else _NEGADO
