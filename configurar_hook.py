"""Registro opcional do PreToolUse no perfil local. A confiança é decisão do usuário."""

import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

NOME = "prova"
SCRIPTS = Path(__file__).resolve().parent / NOME / "scripts"
sys.path.insert(0, str(SCRIPTS))
from contexto import git_local  # noqa: E402
from gancho import chave, repositorio  # noqa: E402

MARCA = f"{NOME} · segurança local"
MATCHER = "^(Bash|apply_patch)$"


def conferir(p):
    try:
        info = p.lstat()
    except FileNotFoundError:
        return
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)
    ):
        raise ValueError("Caminho vinculado. Confira o perfil.")


def preparar(args, parent):
    exe = Path(sys.executable).resolve(strict=True)
    git = git_local(os.environ.get("PATH", os.defpath))
    git = str(Path(git).resolve(strict=True))
    repos = set()
    pastas = set()
    grupos = set()
    for path in args.projeto:
        remote = repositorio(git, path.resolve(strict=True))
        if not remote:
            raise ValueError("O projeto precisa de origin SSH ou HTTPS reconhecido.")
        repos.add(chave(remote))
    for path in args.pasta_exata:
        path = path.resolve(strict=True)
        if not path.is_dir() or (path / ".git").exists():
            raise ValueError("Use --projeto para uma raiz Git.")
        pastas.add(chave(os.path.normcase(str(path))))

    if not (repos or pastas or grupos):
        raise ValueError("Selecione o escopo explicitamente. Nenhum projeto incluído por padrão.")
    config = dict(git=git, repositorios=sorted(repos), pastas=sorted(pastas), grupos=sorted(grupos))
    files = {n: (SCRIPTS / n).read_bytes() for n in ("gancho.py", "sinais.py")}
    files["escopo.json"] = json.dumps(config, sort_keys=True).encode()
    key = chave("\n".join(v.hex() for v in files.values()))
    directory = parent / key
    conferir(directory)
    directory.mkdir(exist_ok=True, mode=0o700)
    for name, data in files.items():
        target = directory / name
        conferir(target)
        if not target.exists():
            with target.open("xb") as out:
                out.write(data)
        if target.read_bytes() != data:
            raise ValueError("Cópia local do hook alterada. Confira antes de continuar.")
    argv = [str(exe), "-I", "-B", "-S", str(directory / "gancho.py")]
    if os.name == "nt":
        if any(re.search(r"""["'\x00-\x1f%$;&|<>!\x60()]""", x) for x in argv):
            raise ValueError("Use caminhos simples para o Python e o perfil do hook.")
        command = subprocess.list2cmdline(argv)
    else:
        command = shlex.join(argv)
    handler = dict(type="command", command=command, timeout=8, statusMessage=MARCA)
    return dict(matcher=MATCHER, hooks=[handler])


def pares(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Há campos duplicados no JSON. Confira o perfil.")
        out[key] = value
    return out


def registrar(args):
    home = args.codex_home.expanduser().resolve()
    target = home / "hooks.json"
    parent = home / "workflow-hooks" / NOME
    for path in (target, parent.parent, parent):
        conferir(path)
    original = target.read_bytes() if target.exists() else None
    profile = json.loads(original, object_pairs_hook=pares) if original is not None else {}
    if not isinstance(profile, dict) or not isinstance(profile.setdefault("hooks", {}), dict):
        raise ValueError("Formato de hooks.json inválido.")
    groups = profile["hooks"].setdefault("PreToolUse", [])
    if not isinstance(groups, list):
        raise ValueError("Formato de PreToolUse inválido.")
    old = None
    for i, group in enumerate(groups):
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            raise ValueError("Formato de grupo inválido.")
        for hook in group["hooks"]:
            if not isinstance(hook, dict):
                raise ValueError("Formato de ação inválido.")
            if hook.get("statusMessage") != MARCA:
                continue
            command = hook.get("command", "")
            if (
                old is not None
                or group.get("matcher") != MATCHER
                or len(group["hooks"]) != 1
                or not isinstance(command, str)
                or str(parent / "") + os.sep not in command
                or set(group) != {"matcher", "hooks"}
            ):
                raise ValueError("Conflito com outro hook. Confira o perfil.")
            # Só uma entrada gravada por este instalador pode ser substituída.
            receipt = parent / (chave(json.dumps(group, sort_keys=True)) + ".json")
            conferir(receipt)
            if not receipt.exists() or json.loads(receipt.read_bytes()) != group:
                raise ValueError("Hook alterado manualmente. Nenhuma mudança no perfil.")
            old = i

    if args.remover:
        if old is None:
            print("Hook já ausente.")
            return
        groups.pop(old)
        if not groups:
            del profile["hooks"]["PreToolUse"]
    else:
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        new = preparar(args, parent)
        data = json.dumps(new, sort_keys=True)
        receipt = parent / (chave(data) + ".json")
        conferir(receipt)
        if not receipt.exists():
            with receipt.open("xb") as dest:
                dest.write(data.encode())
        if receipt.read_bytes() != data.encode():
            raise ValueError("Registro local alterado.")
        if old is None:
            groups.append(new)
        elif groups[old] == new:
            print("Hook já configurado. Confira a confiança no Codex.")
            return
        else:
            groups[old] = new
    if original is not None:
        with (parent / ("anterior-" + uuid4().hex + ".json")).open("xb") as backup:
            backup.write(original)
    with tempfile.TemporaryDirectory(dir=home, prefix=".hook-") as staging:
        tmp = Path(staging) / "novo.json"
        tmp.write_bytes(
            (json.dumps(profile, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
        )
        tmp.chmod(0o600)
        conferir(target)
        if original != (target.read_bytes() if target.exists() else None):
            raise ValueError("O perfil mudou durante a instalação.")
        tmp.replace(target)
    print(
        "Hook removido. Cópias preservadas."
        if args.remover
        else "Hook configurado. Revise e autorize no Codex antes de usar."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    )
    parser.add_argument("--remover", action="store_true")
    parser.add_argument("--projeto", type=Path, action="append", default=[])
    parser.add_argument("--pasta-exata", type=Path, action="append", default=[])

    try:
        registrar(parser.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        sys.exit(
            "Não foi possível validar o escopo ou o perfil. Confira os projetos, o Git e o hooks.json existente."
        )
