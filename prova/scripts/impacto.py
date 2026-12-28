"""Mapa estático local. Nunca importa o projeto ou executa seus testes."""

import ast
import posixpath
import re
from collections import Counter, defaultdict, deque
from pathlib import PurePosixPath

from contexto import fonte, ler, ler_fonte, local, resumo
from planejamento import validar_caminho
from seguranca import escopo

PY = (".py", ".pyi")
WEB = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte")
OUTRAS = (".php", ".dart", ".rb")
EXT = PY + WEB + OUTRAS
MAX_ARQUIVOS = 2500
MAX_BYTES = 32 * 1024 * 1024
MAX_UNIDADE = 1024 * 1024
JS = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\s*\(\s*)['"](\.{1,2}/[^'"\r\n]{1,400})['"]"""
)
DART = re.compile(r"""\b(?:import|export|part)\s+['"]([^'"\r\n:]{1,400})['"]""")
PHP = re.compile(
    r"""\b(?:require|include)(?:_once)?\s*\(?\s*__DIR__\s*\.\s*['"]/([^'"\r\n]{1,400})['"]"""
)
RUBY = re.compile(r"""\brequire_relative\s*\(?\s*['"]([^'"\r\n]{1,400})['"]""")
TESTE = re.compile(
    r"(?:^|/)(?:__tests__|tests?|testes?|spec)/|(?:^|/)(?:test_|teste_)|[._-](?:test|spec)\.[^./]+$",
    re.I,
)


def comandos(choices, identificador):
    cmd = choices.add_parser(
        "impacto", help="mapear consumidores e sugerir testes sem executar o projeto"
    )
    origem = cmd.add_mutually_exclusive_group()
    origem.add_argument("--mapa", action="store_true", help="resumir a estrutura local")
    origem.add_argument("--arquivo", action="append", type=validar_caminho, metavar="CAMINHO")
    origem.add_argument("--tarefa", type=identificador)
    origem.add_argument(
        "--entrega", type=identificador, help="usar arquivos de edição declarados no plano"
    )
    cmd.add_argument("--locais", action="store_true", help="incluir nomes relativos no terminal privado")


def alvos(p, db, a):
    if a.mapa:
        return set()
    if a.arquivo:
        return set(a.arquivo)
    if a.entrega:
        from entregas import GRUPO, estado

        e = estado(ler(db, GRUPO, a.entrega))
        return {n for item in e["plano"].values() for n in item["editar"]}
    base = p.head
    if a.tarefa:
        events = ler(db, p.scope, a.tarefa)
        if not events:
            raise ValueError("Tarefa ausente nesta branch e pasta.")
        base = events[0]["commit"]
    commits, indice, disco = escopo(p, base)
    return {n for n in set(commits) | set(indice) | disco if fonte(n)}


def modulos(texto, pasta):
    """Candidatos absolutos, relativos e pacotes Python. Não carrega módulos."""
    arvore = ast.parse(texto)
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                yield ("", alias.name.replace(".", "/"))
        elif isinstance(no, ast.ImportFrom):
            raiz = ""
            if no.level:
                raiz = pasta or "."
                for _ in range(no.level - 1):
                    raiz = posixpath.dirname(raiz) if raiz != "." else ".."
                raiz = raiz or "."
            modulo = (no.module or "").replace(".", "/")
            if modulo:
                yield (raiz, modulo)
            elif no.level:
                yield (raiz, "__init__")
            for alias in no.names:
                if alias.name != "*":
                    yield (raiz, posixpath.join(modulo, alias.name))


def indice_python(arquivos):
    unicos = {}
    for arquivo in arquivos:
        if arquivo.endswith(PY):
            p = PurePosixPath(arquivo)
            nome = p.parent.name if p.stem == "__init__" else p.stem
            unicos[nome] = arquivo if nome not in unicos else None
    return unicos


def referencias(nome, texto, arquivos, unicos=None, estimadas=None):
    ext = PurePosixPath(nome).suffix.lower()
    pasta = posixpath.dirname(nome)
    if ext in PY:
        for raiz, modulo in modulos(texto, pasta):
            encontrado = False
            for base in (raiz,) if raiz else ("", "src", pasta):
                alvo = posixpath.normpath(posixpath.join(base, modulo))
                pai = posixpath.dirname(alvo)
                while pai and pai not in (".", "..", "/"):
                    init = pai + "/__init__.py"
                    if init in arquivos:
                        yield init
                    pai = posixpath.dirname(pai)
                for sufixo in (".py", "/__init__.py", ".pyi", "/__init__.pyi"):
                    if alvo + sufixo in arquivos:
                        encontrado = True
                        yield alvo + sufixo
            if not encontrado and not raiz and unicos and unicos.get(modulo):
                destino = unicos[modulo]
                if estimadas is not None and destino != nome:
                    estimadas.add((nome, destino))
                yield destino
        return
    padrao = {".dart": DART, ".php": PHP, ".rb": RUBY}.get(ext, JS)
    for spec in padrao.findall(texto):
        alvo = posixpath.normpath(posixpath.join(pasta, spec))
        if alvo in arquivos:
            yield alvo
        elif ext in WEB:
            equivalentes = {".mjs": ".mts", ".cjs": ".cts"}
            extensao = posixpath.splitext(alvo)[1]
            if extensao in equivalentes:
                candidato = alvo[: -len(extensao)] + equivalentes[extensao]
                if candidato in arquivos:
                    yield candidato
                continue
            base = alvo[:-3] if alvo.endswith(".js") else alvo
            for prefixo in (base, base + "/index"):
                for sufixo in WEB:
                    if prefixo + sufixo in arquivos:
                        yield prefixo + sufixo
        elif ext == ".rb" and alvo + ".rb" in arquivos:
            yield alvo + ".rb"


def propagar(inverso, iniciais):
    vistos = set(iniciais)
    fila = deque(sorted(vistos))
    while fila:
        item = fila.popleft()
        for consumidor in sorted(inverso.get(item, ())):
            if consumidor not in vistos:
                vistos.add(consumidor)
                fila.append(consumidor)
    return vistos - iniciais


def rotulo(valor):
    try:
        return resumo(valor)
    except ValueError:
        return "(nome omitido)"


def mapear(p, entradas, locais=False, mapa=False):
    caminhos = set(p.paths())
    arquivos = {n for n in caminhos if n.lower().endswith(EXT) and fonte(n)}
    conhecidos = arquivos | entradas
    unicos = indice_python(conhecidos)
    estimadas = set()
    inverso = defaultdict(set)
    ignorados = 0
    vistos = 0
    usados = 0
    linguagens = Counter()
    for nome in sorted(arquivos, key=lambda x: (x not in entradas, not bool(TESTE.search(x)), x)):
        if vistos >= MAX_ARQUIVOS:
            break
        vistos += 1
        try:
            tamanho = local(p.root, nome).st_size
            if tamanho > MAX_UNIDADE or usados + tamanho > MAX_BYTES:
                ignorados += 1
                continue
            _, conteudo = ler_fonte(p.root, nome)
            usados += len(conteudo)
            refs = set(referencias(nome, conteudo.decode("utf-8-sig"), conhecidos, unicos, estimadas))
        except (OSError, ValueError, RuntimeError, SyntaxError, OverflowError):
            ignorados += 1
            continue
        linguagens[PurePosixPath(nome).suffix.lower()] += 1
        for alvo in refs - {nome}:
            inverso[alvo].add(nome)
    omitidos = len(arquivos) - vistos + ignorados
    impactos = propagar(inverso, entradas)
    diretos = {n for origem in entradas for n in inverso.get(origem, ())} - entradas
    testes = {n for n in (impactos | entradas) & arquivos if TESTE.search(n)}
    pendencias = []
    if estimadas:
        pendencias.append(f"{len(estimadas)} ligação(ões) Python estimada(s) por nome único no mapa")
    if omitidos:
        pendencias.append("parte das fontes ficou fora da leitura. Confira os limites e a sintaxe")
    if not mapa and not entradas:
        pendencias.append("nenhum alvo elegível. Informe um arquivo ou declare o plano")
    if entradas - arquivos:
        pendencias.append(
            "há alvos ausentes ou sem leitor compatível. Confirme as referências manualmente"
        )
    resumo_mapa = dict(
        mapa=mapa,
        lidos=sum(linguagens.values()),
        linguagens=dict(sorted(linguagens.items())),
        fora_da_leitura=omitidos,
        outros_caminhos=len(caminhos) - len(arquivos),
        ligacoes=sum(len(v) for v in inverso.values()),
        por_nome=len(estimadas),
        alvos=len(entradas),
        diretos=len(diretos),
        indiretos=len(impactos - diretos),
        testes_sugeridos=len(testes),
        observacoes=pendencias,
    )
    if locais:

        def nomes(lista):
            return [rotulo(n) for n in sorted(lista)[:100]]

        resumo_mapa["locais"] = dict(
            alvos=nomes(entradas),
            diretos=nomes(diretos),
            indiretos=nomes(impactos - diretos),
            testes=nomes(testes),
            mais_usados=[
                dict(arquivo=rotulo(k), consumidores=len(inverso[k]))
                for k in sorted(inverso, key=lambda x: (-len(inverso[x]), x))[:10]
            ],
        )
    return resumo_mapa


def exibir(r):
    print(
        "Mapa local ·",
        r["lidos"],
        "fonte(s) ·",
        r["ligacoes"],
        "ligação(ões) ·",
        r["fora_da_leitura"],
        "sem leitura ·",
        r["outros_caminhos"],
        "outro(s) caminho(s)",
    )
    if r["linguagens"]:
        print("Formatos ·", ", ".join(f"{k} ({v})" for k, v in r["linguagens"].items()))
    dados = r.get("locais", {})
    if r["mapa"]:
        for central in dados.get("mais_usados", []):
            print(central["arquivo"], "·", central["consumidores"], "consumidor(es)")
    else:
        print(
            "Impacto estimado ·",
            r["alvos"],
            "alvo(s) ·",
            r["diretos"],
            "direto(s) ·",
            r["indiretos"],
            "indireto(s) ·",
            r["testes_sugeridos"],
            "teste(s) sugerido(s)",
        )
        for chave in ("alvos", "diretos", "indiretos", "testes"):
            if dados.get(chave):
                print(chave.capitalize(), "·", ", ".join(dados[chave]))
    for obs in r["observacoes"]:
        print("Conferir ·", obs)
    print(
        "Estimativa estática e parcial. Confira vínculos dinâmicos, aliases, rotas e contratos externos."
    )
