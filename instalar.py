"""Instala somente a skill Prova no perfil Codex escolhido."""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

SRC = Path(__file__).resolve().parent / "prova"
FILES = (
    "SKILL.md",
    "agents/openai.yaml",
    "references/operacao.md",
    "references/seguranca.md",
    "references/vulnerabilidades.md",
    "scripts/contexto.py",
    "scripts/conferencia.py",
    "scripts/entregas.py",
    "scripts/planejamento.py",
    "scripts/aprendizado.py",
    "scripts/impacto.py",
    "scripts/gestao.py",
    "scripts/comandos.py",
    "scripts/base_osv.py",
    "scripts/inventario.py",
    "scripts/vulnerabilidades.py",
    "scripts/seguranca.py",
    "scripts/sinais.py",
    "scripts/documentos.py",
    "scripts/fluxo.py",
    "scripts/mutation.py",
    "scripts/provas.py",
)


def hashes(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file() and p != root / "manifesto.json" and "__pycache__" not in p.parts
    }


def validar(p):
    if p.is_symlink() or (p.exists() and getattr(p.lstat(), "st_file_attributes", 0) & 1024):
        raise SystemExit("O destino usa um link. Confira o diretório do perfil.")


def instalar(home, remover):
    home = home.expanduser().resolve()
    skills = home / "skills"
    atual = skills / "prova"
    backups = home / "prova-backups"
    for p in (skills, atual, backups):
        validar(p)
    if atual.exists():
        for p in atual.rglob("*"):
            validar(p)
        manifesto = atual / "manifesto.json"
        if not manifesto.is_file() or json.loads(manifesto.read_text(encoding="utf8")) != hashes(atual):
            raise SystemExit(
                "A pasta existente é de outra origem ou possui edições locais. Instalação cancelada."
            )
    elif remover:
        print("A skill já está ausente.")
        return
    skills.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home, prefix=".prova-") as temp:
        novo = Path(temp) / "prova"
        if not remover:
            for name in FILES:
                arquivo = novo / name
                arquivo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SRC / name, arquivo)
            assinatura = hashes(novo)
            (novo / "manifesto.json").write_text(json.dumps(assinatura, sort_keys=True), encoding="utf8")
            if atual.exists() and hashes(atual) == assinatura:
                print("Prova já está atualizada.")
                return
        copia = backups / uuid4().hex
        if atual.exists():
            backups.mkdir(exist_ok=True)
            atual.rename(copia)
            print(f"Versão anterior preservada em {copia}")
        if not remover:
            try:
                novo.rename(atual)
            except BaseException:
                if copia.exists() and not atual.exists():
                    copia.rename(atual)
                raise
        print(
            "Skill removida. Diário preservado."
            if remover
            else f"Instalada em {atual}. Use $prova em uma nova conversa."
        )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    )
    cli.add_argument("--remover", action="store_true")
    opts = cli.parse_args()
    instalar(opts.codex_home, opts.remover)
