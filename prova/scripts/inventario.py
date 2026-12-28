"""Seleção defensiva de arquivos para o OSV. Nenhum resolvedor de pacotes é executado."""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from contexto import fonte, git, ler_fonte
from seguranca import escopo, objetos
from sinais import configuracao, credencial, temas

# Os nomes usados na cópia são constantes. O scanner nunca recebe caminhos do projeto.
FORMATOS = {
    "npm": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock"),
    "PyPI": ("requirements.txt", "Pipfile.lock", "poetry.lock", "pdm.lock", "pylock.toml", "uv.lock"),
    "Go": ("go.mod",),
    "Packagist": ("composer.lock",),
    "Maven": ("gradle.lockfile", "buildscript-gradle.lockfile"),
    "crates.io": ("Cargo.lock",),
    "Pub": ("pubspec.lock",),
    "RubyGems": ("Gemfile.lock", "gems.locked"),
    "NuGet": ("packages.lock.json",),
}
LOCKS = {n.lower(): (eco, n) for eco, files in FORMATOS.items() for n in files}
LOCKS["npm-shrinkwrap.json"] = LOCKS["package-lock.json"]
MANIFESTOS = {
    "package.json": "npm",
    "pyproject.toml": "PyPI",
    "pipfile": "PyPI",
    "setup.py": "PyPI",
    "setup.cfg": "PyPI",
    "go.sum": "Go",
    "composer.json": "Packagist",
    "cargo.toml": "crates.io",
    "pubspec.yaml": "Pub",
    "gemfile": "RubyGems",
    "build.gradle": "Maven",
    "build.gradle.kts": "Maven",
    "directory.packages.props": "NuGet",
}
PINO = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[\w., -]+\])?\s*==\s*([a-zA-Z0-9][\w.!+-]*)")
MAX_BYTES = 48 * 1024 * 1024
MAX_ARQUIVOS = 128


@dataclass
class Entrada:
    numero: int
    nome: str = field(repr=False)
    origem: str
    eco: str
    formato: str
    dados: bytes = field(repr=False)
    esperados: set = field(default_factory=set, repr=False)
    declarados: set = field(default_factory=set, repr=False)


def formato(nome):
    arquivo = PurePosixPath(nome.lower()).name
    if arquivo in LOCKS:
        return LOCKS[arquivo]
    if arquivo.endswith((".txt", ".in")) and "dependências" in temas(nome):
        return LOCKS["requirements.txt"]
    return None


def normalizar_pypi(nome):
    return re.sub(r"[-_.]+", "-", nome).lower()


def fixados(texto):
    # Não abrir -r/-c, índices, URLs nem arquivos apontados pelo conteúdo.
    linhas = []
    pares = set()
    pendentes = 0
    for linha in re.sub(r"\\\r?\n", " ", texto).splitlines():
        trecho = linha.split("#", 1)[0].strip()
        if not trecho:
            continue
        item = trecho.split(";", 1)[0].strip()
        item = re.sub(r"(?:\s+--hash=sha(?:256|384|512):[a-fA-F0-9]+)+$", "", item)
        m = PINO.fullmatch(item)
        if not m:
            pendentes += 1
            continue
        nome, versao = m.groups()
        pares.add((normalizar_pypi(nome), versao))
        linhas.append(f"{nome}=={versao}\n")
    return "".join(linhas).encode(), pares, pendentes


def _indice_completo(proj, candidatos):
    # O diff --cached só mostra diferenças para HEAD. O índice inteiro pode
    # continuar em uma versão anterior quando só a cópia de trabalho mudou.
    index = {}
    for item in git(proj.root, "ls-files", "--stage", "-z").split(b"\0"):
        if not item:
            continue
        meta, arquivo = item.split(b"\t", 1)
        nome = os.fsdecode(arquivo)
        if nome in candidatos:
            mode, oid, stage = meta.split()
            if stage != b"0" or nome in index:
                raise ValueError
            index[nome] = (mode, oid)
    return index


def _ecossistema(caminho):
    arquivo = caminho.name.lower()
    if arquivo.endswith((".csproj", ".fsproj", ".vbproj")):
        return "NuGet"
    return MANIFESTOS.get(arquivo)


def _compativeis(caminho, disponiveis):
    eco = _ecossistema(caminho)
    pais = caminho.parents if eco in {"npm", "crates.io", "PyPI", "Pub"} else [caminho.parent]
    for pasta in pais:
        candidatos = disponiveis.get((pasta, eco), set())
        if eco == "PyPI":
            # Um arquivo de testes, restrições ou desenvolvimento não comprova
            # o conjunto de dependências da aplicação.
            if caminho.name.lower() == "pipfile":
                permitidos = {"pipfile.lock"} if pasta == caminho.parent else set()
            elif pasta == caminho.parent:
                permitidos = {"poetry.lock", "uv.lock", "pdm.lock", "pylock.toml", "requirements.txt"}
            else:
                permitidos = {"uv.lock"}
            candidatos = {n for n in candidatos if PurePosixPath(n).name.lower() in permitidos}
            if len(candidatos) > 1:
                candidatos = {
                    n for n in candidatos if PurePosixPath(n).name.lower() != "requirements.txt"
                }
        if candidatos:
            return candidatos
    return set()


def _selecionar(proj, base):
    commits, staged, work = escopo(proj, proj.head if base is None else base)
    alterados = set(commits) | set(staged) | work
    fontes = set(proj.paths())
    elegiveis = {n for n in fontes | alterados if "dependências" in temas(n) and fonte(n)}
    pedidos = elegiveis if base is None else elegiveis & alterados
    index = _indice_completo(proj, elegiveis)
    disco = {n for n in elegiveis & fontes if os.path.lexists(proj.root / n)}
    # Se só a trava mudar ou desaparecer, confira o manifesto relacionado.
    pastas = {(PurePosixPath(n).parent, formato(n)[0]) for n in pedidos if formato(n)}
    pedidos |= {
        n
        for n in elegiveis & fontes
        if (PurePosixPath(n).parent, _ecossistema(PurePosixPath(n))) in pastas
    }
    vinculos = {}
    alvos = set()
    faltam = set()
    for origem, presentes in (("disco", disco), ("índice", set(index))):
        disponiveis = {}
        for n in presentes:
            lock = formato(n)
            if lock:
                disponiveis.setdefault((PurePosixPath(n).parent, lock[0]), set()).add(n)
        for n in pedidos & presentes:
            if formato(n):
                alvos.add(n)
                continue
            caminho = PurePosixPath(n)
            locks = _compativeis(caminho, disponiveis)
            if not locks:
                faltam.add(n)
            for lock in locks:
                alvos.add(lock)
                if caminho.name.lower() == "pyproject.toml" or (
                    caminho.name.lower() == "package.json" and formato(lock)[1] == "package-lock.json"
                ):
                    vinculos.setdefault((lock, origem), set()).add(n)
    excluidos = sum(
        "dependências" in temas(n) and not fonte(n) for n in (fontes if base is None else alterados)
    )
    return sorted(alvos), index, len(faltam), excluidos, vinculos


def _carregar_indice(proj, alvos, index, vinculos):
    nomes = set(alvos) & index.keys()
    for (_, origem), manifestos in vinculos.items():
        if origem == "índice":
            nomes.update(manifestos)
    ids = {}
    for nome in nomes:
        mode, oid = index[nome]
        if mode not in (b"100644", b"100755"):
            raise ValueError
        ids[nome] = oid
    # Git confere tipo e tamanho previamente. Limite a memória do lote,
    # sem iniciar outro processo por manifesto ou ler blobs fora da seleção.
    total = 0
    conteudos = {}
    for oid, dados in objetos(proj.root, set(ids.values())):
        total += len(dados)
        if total > MAX_BYTES:
            raise ValueError
        conteudos[oid] = dados
    return {nome: conteudos[oid] for nome, oid in ids.items()}


def _npm(texto):
    lock = json.loads(texto)
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        # Travas v1 não registram os descritores da raiz.
        if lock.get("lockfileVersion") != 1 or not isinstance(lock.get("dependencies"), dict):
            raise ValueError
        return None, set()
    pares = set()
    for key, value in packages.items():
        if not isinstance(value, dict):
            raise ValueError
        if "node_modules/" not in key or value.get("link") is True:
            continue
        nome = value.get("name") or key.rsplit("node_modules/", 1)[-1]
        versao = value.get("version")
        if (
            not isinstance(nome, str)
            or not isinstance(versao, str)
            or not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.+-]+)?", versao)
        ):
            raise ValueError
        pares.add((nome, versao))
    return packages, pares


def _confere_npm(nome, manifesto, packages, raw):
    if packages is None:
        return False
    chave = PurePosixPath(manifesto).parent.relative_to(PurePosixPath(nome).parent).as_posix()
    resolvido = packages.get("" if chave == "." else chave)
    if not isinstance(resolvido, dict):
        return False
    declaracao = json.loads(raw)
    for campo in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        declarado = declaracao.get(campo, {})
        travado = resolvido.get(campo, {})
        if not isinstance(declarado, dict) or not isinstance(travado, dict) or declarado != travado:
            return False
        if campo in ("dependencies", "devDependencies"):
            for nome_pacote, pedido in declarado.items():
                if nome_pacote in declaracao.get("optionalDependencies", {}):
                    continue
                pacote = _pacote_direto(packages, chave, nome_pacote)
                if pacote is None or not isinstance(pedido, str):
                    return False
                if (
                    not pacote.get("link")
                    and re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.+-]+)?", pedido)
                    and pacote.get("version") != pedido
                ):
                    return False
    return True


def _pyproject(raw):
    # Use o parser padrão sem carregar código, plugins ou backends de build.
    try:
        import tomllib
    except ImportError:
        raise ValueError from None
    dados = tomllib.loads(raw.decode("utf-8-sig"))
    projeto = dados.get("project", {})
    deps = projeto.get("dependencies", [])
    if "dependencies" in projeto.get("dynamic", []) or not isinstance(deps, list):
        raise ValueError
    nomes = set()
    pares = set()
    for dep in deps:
        item = dep.split(";", 1)[0].strip()
        m = re.match(r"([A-Za-z0-9][\w.-]*)(?:\[[\w., -]+\])?\s*(.*)$", item)
        if not m or "@" in item:
            raise ValueError
        nome = normalizar_pypi(m[1])
        nomes.add(nome)
        pedido = m[2].strip(" ()")
        if pedido.startswith("==") and not pedido.endswith(".*"):
            fixo = PINO.fullmatch(f"{nome}{pedido}")
            if not fixo:
                raise ValueError
            pares.add((nome, fixo[2]))
        elif pedido and not pedido.startswith((">", "<", "~=", "!=")):
            raise ValueError
    poetry = dados.get("tool", {}).get("poetry", {}).get("dependencies", {})
    for nome, valor in poetry.items():
        if nome.lower() == "python":
            continue
        if isinstance(valor, dict):
            if {"git", "path", "url"} & valor.keys():
                raise ValueError
            valor = valor.get("version", "*")
        if not isinstance(valor, str):
            raise ValueError
        nome = normalizar_pypi(nome)
        nomes.add(nome)
        if re.fullmatch(r"\d[\w.!+-]*", valor):
            pares.add((nome, valor))
    return nomes, pares


def _manifestos(proj, nome, origem, index, vinculos):
    for manifesto in sorted(vinculos.get((nome, origem), ())):
        raw = ler_fonte(proj.root, manifesto)[1] if origem == "disco" else index[manifesto]
        if len(raw) > 2 * 1024 * 1024 or b"\0" in raw:
            raise ValueError
        yield manifesto, raw


def _pacote_direto(packages, chave, nome):
    pasta = PurePosixPath(chave)
    for local in (pasta, *pasta.parents):
        pacote = packages.get((local / "node_modules" / nome).as_posix())
        if pacote is not None:
            return pacote
    return None


def inventario(proj, base=None):
    alvos, index, faltam, excluidos, vinculos = _selecionar(proj, base)
    erros = []
    entradas = []
    if faltam:
        erros.append(f"{faltam} manifesto(s) sem arquivo de versões compatível. Confira a resolução.")
    if excluidos:
        erros.append(f"{excluidos} arquivo(s) de dependências fora do filtro. Confira separadamente.")
    if len(alvos) > MAX_ARQUIVOS:
        return [], ["Inventário excede o limite de arquivos. Revise o escopo."]
    try:
        index = _carregar_indice(proj, alvos, index, vinculos)
    except ValueError:
        return [], ["Índice indisponível, vinculado ou fora do limite. Confira as versões preparadas."]
    total = 0
    for numero, nome in enumerate(alvos, 1):
        eco, form = formato(nome)
        try:
            atual = ler_fonte(proj.root, nome)[1]
        except FileNotFoundError:
            atual = None
        except OSError:
            erros.append(f"arquivo {numero} indisponível ou vinculado")
            continue
        versoes = []
        if atual is not None:
            versoes.append((["disco"], atual))
        if nome in index:
            salvo = index[nome]
            if atual is None or salvo.replace(b"\r\n", b"\n") != atual.replace(b"\r\n", b"\n"):
                versoes.append((["índice"], salvo))
            else:
                versoes[0][0].append("índice")
        for lados, dados in versoes:
            origem = lados[0]
            total += len(dados)
            if total > MAX_BYTES or len(entradas) >= MAX_ARQUIVOS:
                return [], ["Inventário grande demais para uma consulta. Revise o escopo."]
            try:
                texto = dados.decode("utf-8-sig")
            except UnicodeError:
                erros.append(f"arquivo {numero} fora de UTF-8")
                continue
            if "\0" in texto or credencial(texto, campos=configuracao(nome)):
                erros.append(f"arquivo {numero} binário ou com possível credencial. Confira a triagem.")
                continue
            pares = set()
            declarados = set()
            if form == "requirements.txt":
                dados, pares, nao_resolvidos = fixados(texto)
                if nao_resolvidos:
                    erros.append(
                        f"arquivo {numero} · {nao_resolvidos} linha(s) sem versão exata ou com diretiva externa"
                    )
                if not pares:
                    if not nao_resolvidos:
                        erros.append(f"arquivo {numero} sem versões fixadas")
                    continue
            try:
                if form == "package-lock.json":
                    packages, pares = _npm(texto)
                for lado in lados:
                    for manifesto, raw in _manifestos(proj, nome, lado, index, vinculos):
                        if form == "package-lock.json" and not _confere_npm(
                            nome, manifesto, packages, raw
                        ):
                            erros.append(
                                f"arquivo {numero} · package.json diverge do arquivo de versões no {lado}"
                            )
                        elif eco == "PyPI":
                            nomes, fixos = _pyproject(raw)
                            declarados.update(nomes)
                            if form == "requirements.txt":
                                if not fixos.issubset(pares) or not nomes.issubset(
                                    {p[0] for p in pares}
                                ):
                                    erros.append(
                                        f"arquivo {numero} · pyproject.toml diverge das versões no {lado}"
                                    )
                            else:
                                pares.update(fixos)
            except (OSError, ValueError, TypeError, AttributeError, RecursionError):
                erros.append(
                    f"arquivo {numero} · inventário {eco} não validado. Confira o manifesto e as versões."
                )
                continue
            entradas.append(Entrada(numero, nome, origem, eco, form, dados, pares, declarados))
    return entradas, erros
