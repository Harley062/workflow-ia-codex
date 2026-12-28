"""Provas sintéticas, sem acesso a qualquer repositório de cliente."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from prova.scripts.mutation import mutate, run_command


class MutationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="prova com espaços ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "raiz"
        self.root.mkdir()
        self.target = self.root / "regra.py"
        self.target.write_bytes(b"def aceita(q, saldo):\r\n    return q <= saldo\r\n")
        self.test = self.root / "teste.py"
        self.test.write_text(
            "from regra import aceita\nassert aceita(5, 5), 'LIMITE_SALDO'\n", encoding="utf-8"
        )
        self.options = dict(
            root=self.root,
            files=["teste.py"],
            target="regra.py",
            line=2,
            before="<=",
            after="<",
            command=[sys.executable, "teste.py"],
            expected="LIMITE_SALDO",
            timeout=10,
        )

    def check(self, status, **options):
        result = mutate(**{**self.options, **options})
        self.assertEqual(result["status"], status, result)
        self.assertNotIn("NAO_PUBLICAR", str(result))
        return result

    def test_limite_detectado_preserva_bytes_e_nao_mistura_ambientes(self):
        self.test.write_text(
            "import os\nfrom pathlib import Path\nfrom regra import aceita\n"
            "assert 'NAO_PUBLICAR' not in os.environ\n"
            "assert not Path('fora.py').exists() and not Path('temporario.txt').exists()\n"
            "Path('temporario.txt').write_text('x')\n"
            "assert aceita(5, 5), 'LIMITE_SALDO'\n",
            encoding="utf-8",
        )
        (self.root / "fora.py").write_text("NAO_PUBLICAR", encoding="utf-8")
        initial = {p: p.read_bytes() for p in self.root.iterdir()}
        with patch.dict(os.environ, {"NAO_PUBLICAR": "NAO_PUBLICAR"}):
            self.check("detectada", files=["regra.py", "teste.py"])
        self.assertEqual(initial, {p: p.read_bytes() for p in self.root.iterdir()})

    @unittest.skipUnless(shutil.which("node"), "Node ausente")
    def test_limite_detectado_em_node(self):
        (self.root / "regra.cjs").write_text("module.exports = (q, s) => q <= s;\n", encoding="utf-8")
        (self.root / "teste.cjs").write_text(
            "const aceita = require('./regra.cjs');\nrequire('node:assert')(aceita(5,5), 'LIMITE_SALDO');",
            encoding="utf-8",
        )
        self.check(
            "detectada", files=["teste.cjs"], target="regra.cjs", line=1, command=["node", "teste.cjs"]
        )

    def test_sobrevivente_ou_regra_incorreta(self):
        self.check("sobreviveu", after=">=")
        self.check("inconclusiva", expected="OUTRA_REGRA")
        self.check("inconclusiva", after="<>")  # erro de sintaxe
        self.check("inconclusiva", after="+ nao_definido +")  # erro de execução
        self.check("inconclusiva", command=[sys.executable, "ausente.py"])

    def test_baseline_vermelha_ou_ambigua(self):
        for source in ("assert False, 'LIMITE_SALDO'\n", "print('LIMITE_SALDO')\n"):
            self.test.write_text(source, encoding="utf-8")
            self.check("inconclusiva")

    def test_falha_mista_sem_assercao_ou_com_mais_de_uma(self):
        for description, body in (
            ("mensagem isolada", "print('AssertionError: LIMITE_SALDO'); raise SystemExit(1)"),
            ("erro adicional", "print('SyntaxError: NAO_PUBLICAR'); assert False, 'LIMITE_SALDO'"),
            ("duas falhas", "print('AssertionError: OUTRA'); assert False, 'LIMITE_SALDO'"),
            ("aborto", "print('AssertionError: LIMITE_SALDO'); raise SystemExit(2)"),
        ):
            with self.subTest(description):
                self.test.write_text(
                    "from regra import aceita\nif not aceita(5,5):\n    " + body + "\n",
                    encoding="utf-8",
                )
                self.check("inconclusiva")

    def test_timeout_da_mutante_nao_conta_como_deteccao(self):
        self.test.write_text(
            "import time\nfrom regra import aceita\nif not aceita(5,5): time.sleep(30)\n",
            encoding="utf-8",
        )
        self.assertIn("Tempo", self.check("inconclusiva", timeout=2)["motivo"])

    def test_fonte_alterada_pelo_teste_invalida_prova(self):
        self.test.write_text(
            "from regra import aceita\nfrom pathlib import Path\n"
            "Path('regra.py').write_text('alterada')\nassert aceita(5,5), 'LIMITE_SALDO'\n",
            encoding="utf-8",
        )
        original = self.target.read_bytes()
        self.check("inconclusiva")
        self.assertEqual(original, self.target.read_bytes())

    def test_rejeita_alteracoes_ambiguas_e_comandos_externos(self):
        for changes in (
            {"line": 0},
            {"line": 100},
            {"before": ""},
            {"before": " "},
            {"after": "<="},
            {"after": "<\n"},
            {"expected": ""},
            {"timeout": 0},
            {"command": ["cmd", "/c", "exit"]},
            {"command": [sys.executable, str(self.test)]},
            {"command": [sys.executable, "../teste.py"]},
        ):
            with self.subTest(changes), patch("prova.scripts.mutation.run_command") as runner:
                self.check("inconclusiva", **changes)
                runner.assert_not_called()

    def test_rejeita_caminhos_e_fontes_sensiveis(self):
        (self.base / "fora.py").write_text("# externo", encoding="utf-8")
        (self.root / "data").mkdir()
        for name in ("data/exemplo.py", ".env.py", "secrets.py", "nota.xml", "senha.py", "conta.py"):
            (self.root / name).write_text("pass" + "word = 'NAO_PUBLICAR'", encoding="utf-8")
        for name in (
            "../fora.py",
            r"..\fora.py",
            str(self.test),
            "C:teste.py",
            r"\\fora\teste.py",
            "data/exemplo.py",
            ".env.py",
            "secrets.py",
            "nota.xml",
            "senha.py",
            "conta.py",
            "arquivo:teste.py",
        ):
            with self.subTest(name), patch("prova.scripts.mutation.run_command") as runner:
                self.check("inconclusiva", files=[name])
                runner.assert_not_called()

    def test_rejeita_hardlink(self):
        (self.root / "atalho.py").hardlink_to(self.target)
        self.check("inconclusiva")

    def test_rejeita_pasta_com_link_ou_junction(self):
        outside = self.base / "externo"
        outside.mkdir()
        (outside / "extra.py").write_text("x = True", encoding="utf-8")
        link = self.root / "atalho"
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.check("inconclusiva", files=["teste.py", "atalho/extra.py"])

    def test_executor_sem_path_nao_busca_no_projeto(self):
        local = self.root / Path(sys.executable).name
        local.write_text("arquivo comum", encoding="utf-8")
        with self.assertRaises(OSError):
            run_command([local.name], self.root, {"PATH": "."}, 5)

    def test_executor_preserva_resumo_na_cauda(self):
        code, output = run_command(
            [sys.executable, "-c", "print('x' * 550000); print('7 passed')"],
            self.root,
            self.min_env(),
            5,
        )
        self.assertEqual(code, 0)
        self.assertLess(len(output), 530000)
        self.assertTrue(output.startswith("[saída truncada]"))
        self.assertTrue(output.rstrip().endswith("7 passed"))

    @staticmethod
    def min_env():
        return {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}

    def test_executor_encerra_filhos_ao_exceder_prazo(self):
        child = (
            "import time; from pathlib import Path; Path('inicio').touch(); "
            "time.sleep(2.5); Path('vazou').touch()"
        )
        parent = f"import sys,subprocess,time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(20)"
        with self.assertRaises(subprocess.TimeoutExpired):
            run_command([sys.executable, "-c", parent], self.root, self.min_env(), 2)
        self.assertTrue((self.root / "inicio").exists())
        time.sleep(1.5)
        self.assertFalse((self.root / "vazou").exists())


if __name__ == "__main__":
    unittest.main()
