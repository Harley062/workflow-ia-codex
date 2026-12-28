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


def _selecionar(proj, base):
    # Em uma tarefa, examine as alterações e as travas correspondentes.
    # A consulta sem ID inclui todos os arquivos conhecidos pelo Git.
    commits, index, work = escopo(proj, proj.head if base is None else base)
    alterados = set(commits) | set(index) | work
    fontes = set(proj.paths())
    elegiveis = {n for n in fontes | alterados if "dependências" in temas(n) and fonte(n)}
    pedidos = elegiveis if base is None else elegiveis & alterados
    disponiveis = {}
    for n in sorted(elegiveis & fontes):
        lock = formato(n)
        if lock and os.path.lexists(proj.root / n):
            disponiveis.setdefault((PurePosixPath(n).parent, lock[0]), set()).add(n)
    # Se só a trava mudar ou desaparecer, confira o manifesto relacionado.
    pastas = {(PurePosixPath(n).parent, formato(n)[0]) for n in pedidos if formato(n)}
    pedidos = pedidos | {
        n
        for n in elegiveis & fontes
        if (PurePosixPath(n).parent, MANIFESTOS.get(PurePosixPath(n).name.lower())) in pastas
    }
    vinculos = {}
    conferir_indice = set()
    alvos = set()
    faltam = 0
    for n in sorted(pedidos):
        if n not in fontes and not index.get(n):
            continue
        if formato(n):
            alvos.add(n)
            continue
        caminho = PurePosixPath(n)
        arquivo = caminho.name.lower()
        eco = MANIFESTOS.get(arquivo)
        if arquivo.endswith((".csproj", ".fsproj", ".vbproj")):
            eco = "NuGet"
        if not os.path.lexists(proj.root / n) and not index.get(n):
            continue
        # Suporte a workspaces com uma trava no diretório superior.
        pais = caminho.parents if eco in {"npm", "crates.io", "PyPI", "Pub"} else [caminho.parent]
        locks = next((disponiveis[(d, eco)] for d in pais if (d, eco) in disponiveis), set())
        if locks:
            alvos.update(locks)
            if index.get(n):
                conferir_indice.update(locks)
            if arquivo == "package.json":
                for lock in locks:
                    vinculos.setdefault(lock, set()).add(n)
        else:
            faltam += 1
    # Se só o manifesto foi preparado, a trava no índice pode ser a antiga
    # do HEAD, mesmo quando a cópia de trabalho já foi atualizada.
    if len(alvos) > MAX_ARQUIVOS:
        return sorted(alvos), index, faltam, 0, vinculos
    for nome in sorted(conferir_indice):
        if not index.get(nome):
            registro = _entrada_indice(proj, nome)
            if registro is None:
                faltam += 1
            else:
                index[nome] = registro
    excluidos = sum(
        "dependências" in temas(n) and not fonte(n) for n in (fontes if base is None else alterados)
    )
    return sorted(alvos), index, faltam, excluidos, vinculos


def _indice(proj, entry):
    mode, oid = entry
    if mode not in (b"100644", b"100755"):
        raise ValueError
    [(_, conteudo)] = objetos(proj.root, {oid})
    return conteudo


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


def _entrada_indice(proj, nome):
    registro = git(proj.root, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", nome)
    if not registro:
        return None
    meta, _, arquivo = registro.partition(b"\t")
    if not meta or os.fsdecode(arquivo) != nome + "\0":
        raise ValueError
    mode, oid, stage = meta.split()
    if stage != b"0":
        raise ValueError
    return (mode, oid)


def _confere_npm(proj, nome, manifestos, packages, divergentes, origem, index):
    if packages is None:
        return True
    pasta = PurePosixPath(nome).parent
    for manifesto in manifestos:
        chave = PurePosixPath(manifesto).parent.relative_to(pasta).as_posix()
        resolvido = packages.get("" if chave == "." else chave)
        if not isinstance(resolvido, dict):
            return False
        # Uma troca só no package.json preparado também precisa ser verificada.
        entradas = []
        if origem == "disco":
            entradas.append(ler_fonte(proj.root, manifesto)[1])
        if origem == "índice" or (not divergentes and (index.get(manifesto) or index.get(nome))):
            registro = _entrada_indice(proj, manifesto)
            if not registro:
                return False
            entradas.append(_indice(proj, registro))
        for raw in entradas:
            declaracao = json.loads(raw)
            for campo in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                declarado = declaracao.get(campo, {})
                travado = resolvido.get(campo, {})
                if (
                    not isinstance(declarado, dict)
                    or not isinstance(travado, dict)
                    or declarado != travado
                ):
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
            versoes.append(("disco", atual))
        if index.get(nome):
            try:
                salvo = _indice(proj, index[nome])
            except ValueError:
                erros.append(f"arquivo {numero} não é regular no índice")
                continue
            if atual is None or salvo.replace(b"\r\n", b"\n") != atual.replace(b"\r\n", b"\n"):
                versoes.append(("índice", salvo))
        for origem, dados in versoes:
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
            if form == "package-lock.json":
                try:
                    packages, pares = _npm(texto)
                    outra_versao = len(versoes) > 1
                    if not _confere_npm(
                        proj, nome, vinculos.get(nome, ()), packages, outra_versao, origem, index
                    ):
                        erros.append(
                            f"arquivo {numero} · package.json diverge do arquivo de versões no {origem} ou no índice"
                        )
                except (OSError, ValueError, TypeError, AttributeError, RecursionError):
                    erros.append(f"arquivo {numero} · inventário npm não validado. Confira as versões.")
                    continue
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
            entradas.append(Entrada(numero, nome, origem, eco, form, dados, pares))
    return entradas, erros
