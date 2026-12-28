"""A CLI deve funcionar quando a instalação é acessada por um atalho de diretório."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AtalhoTeste(unittest.TestCase):
    def test_cli_instalada_por_atalho_com_espaco_e_acento(self):
        with tempfile.TemporaryDirectory(prefix="teste de instalação ") as tmp:
            base = Path(tmp)
            perfil = base / "perfil isolado"
            repo = base / "projeto de exemplo"
            repo.mkdir()
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper() in {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC"}
            }
            env.update(
                HOME=tmp,
                USERPROFILE=tmp,
                CODEX_HOME=str(perfil),
                TEMP=tmp,
                TMP=tmp,
                TMPDIR=tmp,
                GIT_CONFIG_NOSYSTEM="1",
                GIT_TERMINAL_PROMPT="0",
            )

            def executar(*cmd):
                result = subprocess.run(
                    cmd, cwd=repo, env=env, capture_output=True, encoding="utf-8", timeout=30
                )
                self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
                return result.stdout.strip()

            executar("git", "init", "-q", "-b", "main")
            (repo / "ação.py").write_text("pass\n", encoding="utf-8")
            python = (sys.executable, "-I", "-B", "-X", "utf8")
            executar(*python, ROOT / "instalar.py", "--codex-home", perfil)
            instalado = perfil / "skills" / "prova"
            atalho = base / "acesso à instalação"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(instalado), str(atalho))
            else:
                atalho.symlink_to(instalado, target_is_directory=True)

            cli = atalho / "scripts" / "fluxo.py"
            self.assertTrue(cli.samefile(instalado / "scripts" / "fluxo.py"))
            versao = executar(*python, cli, "--version")
            self.assertRegex(versao, r"^\d+\.\d+\.\d+")
            dados = json.loads(executar(*python, cli, "--json", "diagnostico"))
            self.assertEqual(dados["versao"], versao)
            self.assertEqual(dados["fontes"], 1)
            (repo / "guia.md").write_text("[ação](a%C3%A7%C3%A3o.py)", encoding="utf-8")
            report = json.loads(executar(*python, cli, "--json", "docs"))
            self.assertEqual(report, {"documentos": 1, "links": 1, "pendencias": []})
