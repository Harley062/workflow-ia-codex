"""Confere links Markdown relativos sem rede, alterações em disco ou leitura dos destinos."""

import os
import posixpath
import re
import stat
from pathlib import Path
from urllib.parse import unquote

from contexto import fonte, git

CERCA = re.compile(r"^ {0,3}([~]{3,}|[\x60]{3,})(.*)$")
TRECHO = re.compile(r"(?<!\x60)(\x60+)(?!\x60).*?(?<!\x60)\1(?!\x60)")
LINK = re.compile(
    r"""\]\(\s*(?:<([^>\n]+)>|((?:[^\s()<>]|\([^()\n]*\))+))(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)"""
)
EXTERNO = re.compile(r"^[a-zA-Z][a-zA-Z0-9.+-]*:")


def links(texto):
    cerca = ""
    for linha, s in enumerate(texto.splitlines(), 1):
        marca = CERCA.match(s)
        if cerca:
            if marca and marca[1].startswith(cerca) and not marca[2].strip():
                cerca = ""
            continue
        if marca and not (marca[1][0] == chr(96) and chr(96) in marca[2]):
            cerca = marca[1]
            continue
        if s.startswith(("    ", "\t")):
            continue
        for m in LINK.finditer(TRECHO.sub(" ", s)):
            alvo = (m[1] or m[2]).replace("\\", "/")
            if EXTERNO.match(alvo) or alvo.startswith("//"):
                continue
            caminho = alvo.partition("#")[0].partition("?")[0]
            if caminho:
                yield linha, caminho


def destino(page, raw):
    if re.search(r"%(?:2f|5c|00)", raw, re.I):
        raise ValueError("separador ou caractere inválido no link")
    try:
        path = unquote(raw, errors="strict")
    except UnicodeDecodeError:
        raise ValueError("codificação inválida no link") from None
    if ":" in path or any(ord(c) < 32 for c in path):
        raise ValueError("caminho inválido no link")
    base = "" if path.startswith("/") else posixpath.dirname(page)
    name = posixpath.normpath(posixpath.join(base, path.lstrip("/")))
    if name == ".." or name.startswith("../"):
        raise ValueError("link fora do projeto")
    return name


def alterados(proj, base):
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
        return None
    try:
        data = git(
            proj.root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--name-only",
            "-z",
            base,
            "--",
        )
    except ValueError:
        # A base pode ter saído do histórico. Reconfira todas as páginas elegíveis.
        return None
    data += git(proj.root, "ls-files", "--others", "--exclude-standard", "-z")
    return {os.fsdecode(x) for x in data.split(b"\0") if x}


def local(root, name):
    # Confere cada componente antes de entrar nele, sem seguir links ou junções.
    p = root
    info = root.lstat()
    for part in Path(name).parts:
        p = p / part
        info = p.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Caminho redirecionado")
    return info


def conferir_docs(proj, explicit=(), base=None):
    files = set(proj.paths())
    docs = {n for n in files if n.lower().endswith((".md", ".mdx")) and fonte(n)}
    wanted = {posixpath.normpath(n.replace("\\", "/")) for n in explicit}
    errors = []
    for i, n in enumerate(sorted(wanted), 1):
        if n not in docs:
            errors.append(f"documento {i} ausente ou fora da cobertura")
    changes = alterados(proj, base) if base is not None else None
    pages = docs if changes is None else docs & changes
    if base is None and wanted:
        pages = set()
    pages |= wanted & docs
    count = checked = 0
    directories = None
    for page in sorted(pages):
        p = proj.root / page
        try:
            info = local(proj.root, page)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 32 * 1024 * 1024:
                errors.append(f"{page} · documento indisponível ou fora do limite")
                continue
            text = p.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            if page in wanted:
                errors.append(f"{page} · página não encontrada")
            continue  # removida, mas ainda no índice
        except (UnicodeError, OSError, RuntimeError):
            errors.append(f"{page} · não foi possível ler como UTF-8")
            continue
        count += 1
        for line, raw in links(text):
            checked += 1
            try:
                name = destino(page, raw)
            except ValueError as e:
                errors.append(f"{page}:{line} · {e}")
                continue
            if name not in files:
                if directories is None:
                    directories = {parent.as_posix() for f in files for parent in Path(f).parents}
                if name not in directories:
                    errors.append(f"{page}:{line} · destino local ausente ou ignorado pelo Git")
                    continue
            try:
                mode = local(proj.root, name).st_mode
                ok = stat.S_ISREG(mode) or stat.S_ISDIR(mode)
            except (OSError, RuntimeError):
                ok = False
            if not ok:
                errors.append(f"{page}:{line} · destino indisponível ou vinculado a outro caminho")
    return dict(documentos=count, links=checked, pendencias=errors)
