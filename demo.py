"""Demonstração sintética local. Não altera a instalação do Codex."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(__file__).resolve().parent / "prova" / "scripts" / "fluxo.py"


def demo():
    with tempfile.TemporaryDirectory(prefix="demo-prova-") as folder:
        base = Path(folder)
        app = base / "app"
        app.mkdir()
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "WINDIR",
                "SYSTEMROOT",
                "COMSPEC",
                "SYSTEMDRIVE",
                "PATHEXT",
                "TEMP",
                "TMP",
                "LANG",
            }
        }
        env.update(HOME=folder, USERPROFILE=folder, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        subprocess.run(["git", "init", "-q"], cwd=app, env=env, check=True)

        def fluxo(*args, code=0):
            r = subprocess.run(
                [sys.executable, "-I", "-B", CLI, "--estado", base / "estado", "--json", *args],
                cwd=app,
                env=env,
                encoding="utf8",
                capture_output=True,
                timeout=45,
            )
            if r.returncode != code:
                raise SystemExit(f"Verifique a etapa {args[0]} · {r.stderr or r.stdout}")
            return json.loads(r.stdout)

        source = app / "limite.py"
        source.write_text("def cabe(n, vagas):\n    return n < vagas\n", encoding="utf8")
        (app / "test_limite.py").write_text(
            "from unittest import TestCase\nfrom limite import cabe\n"
            "class Teste(TestCase):\n"
            "    def test_exato(self): self.assertTrue(cabe(5,5))\n"
            "    def test_acima(self): self.assertFalse(cabe(6,5))\n",
            encoding="utf8",
        )
        (app / "caso.py").write_text(
            "from limite import cabe\nassert cabe(5,5), 'LIMITE'\n", encoding="utf8"
        )
        fluxo(
            "nova",
            "vagas",
            "--objetivo",
            "Permitir reservar todas as vagas",
            "--criterio",
            "Aceitar o limite",
            "--criterio",
            "Impedir excesso",
            "--mutacao",
        )
        teste = [
            "provar",
            "vagas",
            "--cobre",
            "1",
            "--cobre",
            "2",
            "--",
            sys.executable,
            "-m",
            "unittest",
        ]
        red = fluxo(*teste, code=2)
        if red["status"] != "falhou":
            raise SystemExit("Não consegui reproduzir a falha inicial.")
        print("1/4 · Falha reproduzida. A última vaga era recusada.")
        source.write_text("def cabe(n, vagas):\n    return n <= vagas\n", encoding="utf8")
        green = fluxo(*teste)
        print(f"2/4 · Correção verificada. {green['aprovados']} testes passaram.")
        fluxo(
            "mutar",
            "vagas",
            "--alvo",
            "limite.py",
            "--linha",
            "2",
            "--antes",
            "<=",
            "--depois",
            "<",
            "--arquivo",
            "caso.py",
            "--espera",
            "LIMITE",
            "--",
            sys.executable,
            "caso.py",
        )
        fluxo("conferir", "vagas", "--referencia", "limite.py:2")
        print("3/4 · A asserção LIMITE detectou a regressão na cópia temporária.")
        source.write_text("def cabe(n, vagas):\n    return True\n", encoding="utf8")
        expired = fluxo("conferir", "vagas", code=2)
        if set(expired["etapas"].values()) != {"desatualizada"}:
            raise SystemExit("Uma prova antiga ainda aparece como válida.")
        print("4/4 · Código alterado. As duas provas venceram e precisam ser refeitas.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    demo()
