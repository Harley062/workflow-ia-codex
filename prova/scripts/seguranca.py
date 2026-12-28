"""Triagem local de alterações. Sem executar código do projeto ou consultar provedores."""

import os
import re
from pathlib import PurePosixPath

from contexto import LIMITE, fonte, git, ler_fonte, resumo
from sinais import CODIGO, configuracao, credencial, protegido, temas


def versoes(root, *refs):
    # Não use patch textual. Somente nomes, modos e identificadores do destino.
    raw = git(
        root,
        "diff",
        "--raw",
        "--no-abbrev",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "-z",
        *refs,
        "--",
    )
    parts = iter(raw.split(b"\0"))
    result = {}
    for item in parts:
        if not item:
            continue
        _, mode, _, oid, status = item.split()
        if status == b"U":
            raise ValueError("Resolva os conflitos do índice antes da conferência.")
        result[os.fsdecode(next(parts))] = None if status == b"D" else (mode, oid)
    return result


def arvore(root, head):
    result = {}
    for item in git(root, "ls-tree", "-r", "-z", head).split(b"\0"):
        if item:
            meta, name = item.split(b"\t", 1)
            mode, _, oid = meta.split()
            result[os.fsdecode(name)] = (mode, oid)
    return result


def objetos(root, ids):
    """Lê só blobs elegíveis, com limite por arquivo e por lote."""
    if not ids:
        return
    info = git(root, "cat-file", "--batch-check", entrada=b"\n".join(ids) + b"\n").splitlines()
    sizes = {}
    for item in info:
        fields = item.split()
        if len(fields) != 3 or fields[1] != b"blob":
            raise ValueError("Objeto Git indisponível. Confira a cópia local.")
        oid, _, size = fields
        sizes[oid] = int(size)
    if sizes.keys() != ids or any(n > LIMITE for n in sizes.values()):
        raise ValueError("Objeto Git indisponível ou maior que 32 MiB.")
    while sizes:
        batch = []
        total = 0
        while sizes and total < 4 * 1024 * 1024:
            oid, size = sizes.popitem()
            batch.append((oid, size))
            total += size
        data = git(root, "cat-file", "--batch", entrada=b"\n".join(oid for oid, _ in batch) + b"\n")
        offset = 0
        for oid, size in batch:
            header = oid + b" blob " + str(size).encode() + b"\n"
            if not data.startswith(header, offset):
                raise ValueError("Não foi possível conferir o objeto Git.")
            offset += len(header)
            yield oid, data[offset : offset + size]
            offset += size + 1
        if offset != len(data):
            raise ValueError("Leitura incompleta do objeto Git.")


def escopo(proj, base):
    root = proj.root
    head = proj.head
    if base == "inicial":
        commits = {} if head == "inicial" else arvore(root, head)
    elif base == head:
        commits = {}
    else:
        if not re.fullmatch(r"[0-9a-f]{7,64}", base) or head == "inicial":
            raise ValueError("A base deve identificar um commit local por hash.")
        commits = versoes(root, base + "^{commit}", head)
    index = versoes(root, "--cached")
    work = {
        os.fsdecode(n)
        for n in git(root, "ls-files", "--modified", "--others", "--exclude-standard", "-z").split(b"\0")
        if n
    }
    return commits, index, work


def analisar(proj, base, locais=False):
    commits, index, work = escopo(proj, base)
    nomes = sorted(set(commits) | set(index) | work)
    revisar = set()
    detalhes = set()
    caminhos = []
    erros = []
    blobs = {}
    conferidos = set()
    fora = 0

    def examinar(nome, numero, origem, data):
        # Dados do código, nomes e linhas completas nunca compõem a mensagem.
        try:
            if b"\0" in data:
                raise ValueError
            texto = data.decode("utf-8-sig")
        except ValueError:
            erros.append(f"arquivo {numero} · {origem} · fonte binária ou fora de UTF-8")
            return
        conferidos.add(numero)
        campos = configuracao(nome)
        if credencial(texto, campos=campos):
            linha = next(
                (i for i, s in enumerate(texto.splitlines(), 1) if credencial(s, campos=campos)), None
            )
            onde = f" · linha {linha}" if linha else ""
            erros.append(
                f"arquivo {numero} · {origem}{onde} · possível credencial, remova o valor e confira a exposição"
            )
        if PurePosixPath(nome).suffix.lower() not in {".md", ".mdx", ".rst"}:
            for tema, pattern in CODIGO.items():
                achado = pattern.search(texto)
                if achado:
                    revisar.add(tema)
                    linha = texto.count("\n", 0, achado.start()) + 1
                    detalhes.add(f"arquivo {numero} · {origem} · linha {linha} · {tema}")

    for numero, nome in enumerate(nomes, 1):
        for tema in temas(nome):
            revisar.add(tema)
            detalhes.add(f"arquivo {numero} · {tema}")
        versions = [
            (origem, items[nome])
            for origem, items in (("HEAD", commits), ("índice", index))
            if items.get(nome)
        ]
        if protegido(nome):
            if versions or (nome in work and os.path.lexists(proj.root / nome)):
                erros.append(
                    f"arquivo {numero} · nome sensível, retire o arquivo privado das alterações"
                )
            else:
                revisar.add("remoção de arquivo sensível")
            continue
        if not fonte(nome):
            fora += 1
            continue
        if locais:
            try:
                caminhos.append(f"arquivo {numero} · {resumo(nome)}")
            except ValueError:
                pass
        for origem, (mode, oid) in versions:
            if mode not in (b"100644", b"100755"):
                erros.append(f"arquivo {numero} · {origem} · fonte vinculada ou indisponível")
                continue
            blobs.setdefault(oid, []).append((nome, numero, origem))
        if nome in work or versions:
            try:
                data = ler_fonte(proj.root, nome)[1]
            except FileNotFoundError:
                continue
            except (OSError, RuntimeError):
                erros.append(f"arquivo {numero} · fonte indisponível, vinculada ou fora do limite")
                continue
            examinar(nome, numero, "disco", data)
    for oid, data in objetos(proj.root, set(blobs)):
        for nome, numero, origem in blobs[oid]:
            examinar(nome, numero, origem, data)
    return dict(
        caminhos=len(nomes),
        verificados=len(conferidos),
        fora_da_cobertura=fora,
        revisar=sorted(revisar),
        detalhes=sorted(detalhes),
        **({"locais": caminhos} if locais else {}),
        pendencias=erros,
    )
