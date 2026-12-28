import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "prova" / "scripts"
sys.path.insert(0, str(SRC))
from contexto import fonte, resumo  # noqa: E402
from provas import avaliar, contagem, risco  # noqa: E402


class Regras(unittest.TestCase):
    def test_sensiveis(self):
        for s in [
            ".env.test",
            "data/exemplo.py",
            "segredos/arquivo.md",
            "private/x.toml",
            "config/credentials.yaml",
            "certs/t.py",
            "outro.xml",
        ]:
            self.assertFalse(fonte(s), s)
        for s in [
            "teste.py",
            "index.ts",
            "testes/app.spec.tsx",
            "README.md",
            "package.json",
            ".gitlab-ci.yml",
        ]:
            self.assertTrue(fonte(s), s)
        for s in [
            "token=exemplo",
            "senha: exemplo",
            "abc@example.invalid",
            "00000000000000",
            "uma\nlinha",
        ]:
            with self.assertRaises(ValueError):
                resumo(s)

    def test_resumos(self):
        for log, n in [
            ("Ran 2 tests in 0.01s\n\nOK\n", 2),
            ("Ran 1 test in 1s\n\nOK (skipped=1)", 0),
            ("=== 4 passed in 1s ===", 4),
            ("ℹ pass 3\nℹ fail 0", 3),
            ("# pass 0", 0),
            ("OK (5 tests, 6 assertions)", 5),
            ("Tests:  5 passed, 5 total", 5),
            ("Passed! - Failed: 0, Passed: 7", 7),
            ("# pass 1\n# fail 1", None),
            ("2 passed, 1 failed", None),
            ("Ran 4 tests in 1s\n\nFAILED (failures=1)", None),
            ("Tudo certo", None),
        ]:
            self.assertEqual(contagem(log), n, log)

    def test_risco(self):
        self.assertEqual(risco("cor do título"), "rapida")
        self.assertEqual(risco("cor da tela de login"), "critica")
        self.assertEqual(risco("edição de endereço"), "normal")

    def test_corrida(self):
        events = [
            dict(id="x", objetivo="abc", criterios=[], risco="normal", mutar=False, uso=False),
            dict(tipo="inicio", seq=10, etapa="teste", suite="api", foto={}),
            dict(tipo="inicio", seq=11, etapa="teste", suite="api", foto={}),
            dict(tipo="teste", inicio=11, seq=12, suite="api", foto={}, status="falhou"),
            dict(tipo="teste", inicio=10, seq=13, suite="api", foto={}, status="passou"),
        ]
        events[0]["mutar"] = True
        self.assertIn("teste/api falhou", avaliar(events, {})["proxima"])
        self.assertEqual(avaliar(events, {"nova": 1})["etapas"]["teste/api"], "desatualizada")
        events.append(dict(tipo="inicio", seq=14, etapa="teste", suite="api", foto={}))
        self.assertIn("sem resultado", avaliar(events, {})["proxima"])


class ProjetoTeste(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="prova projeto ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "app"
        self.repo.mkdir()
        self.data = self.home / "diario"
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP"}
        }
        self.env.update(
            HOME=tmp.name,
            USERPROFILE=tmp.name,
            GIT_CONFIG_NOSYSTEM="1",
            PYTHONUTF8="1",
            FICTICIO_PRIVADO="protegido",
        )
        self.git("init", "-b", "main")
        self.git("remote", "add", "origin", "https://example.invalid/equipe/projeto.git")
        (self.repo / "regra.py").write_text("def aceita(q, n):\n    return q <= n\n", encoding="utf8")
        (self.repo / "caso.py").write_text(
            "from regra import aceita\nassert aceita(3,3), 'LIMITE'\n", encoding="utf8"
        )
        (self.repo / "test_regra.py").write_text(
            "import unittest, os\nfrom regra import aceita\nclass Regra(unittest.TestCase):\n    def test_limite(self):\n        self.assertTrue(aceita(3,3))\n        self.assertNotIn('FICTICIO_PRIVADO',os.environ)\n",
            encoding="utf8",
        )

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, check=True)

    def cmd(self, *args, code=0):
        r = subprocess.run(
            [sys.executable, "-I", "-B", SRC / "fluxo.py", "--estado", self.data, "--json", *args],
            cwd=self.repo,
            capture_output=True,
            env=self.env,
            encoding="utf8",
            timeout=40,
        )
        self.assertEqual(r.returncode, code, (args, r.stderr, r.stdout))
        return json.loads(r.stdout) if r.stdout else r.stderr

    def nova(self, *args):
        return self.cmd(
            "nova", "ex", "--objetivo", "Corrigir regra", "--criterio", "Aceitar limite", *args
        )

    def test_sem_remoto(self):
        self.git("remote", "remove", "origin")
        self.nova()
        self.assertEqual(len(self.cmd("listar")), 1)

    def test_critica(self):
        self.nova("--risco", "critica", "--mutacao", "--uso")
        self.cmd("conferir", "ex", code=2)
        result = self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        self.assertEqual(result["aprovados"], 1)
        self.cmd(
            "mutar",
            "ex",
            "--alvo",
            "regra.py",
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
        record = ["--fonte", "Referencia sintetica", "--resumo", "Resultado de exemplo"]
        self.cmd("uso", "ex", "validado", "--codigo", "invalido", *record, code=1)
        for kind, status in [("uso", "validado"), ("revisao", "aprovada")]:
            self.cmd(kind, "ex", status, "--codigo", result["codigo"], *record)
        self.assertFalse(self.cmd("conferir", "ex")["pendencias"])
        self.cmd("aceite", "ex", "recusado", "--codigo", result["codigo"], *record)
        self.cmd("conferir", "ex", code=2)
        self.cmd("aceite", "ex", "aceito", "--codigo", result["codigo"], *record)
        self.cmd("conferir", "ex")
        (self.repo / "nova.py").write_text("pass")
        self.assertTrue(self.cmd("conferir", "ex", code=2)["pendencias"])
        self.assertEqual(self.cmd("metricas")["tarefas"], 1)

    def test_separacao(self):
        self.nova()
        self.cmd("nova", "ex", "--objetivo", "Alternativa", "--criterio", "Outro", code=1)
        self.cmd("decisoes", "--registrar", "Usar exemplos sintéticos")
        self.git("symbolic-ref", "HEAD", "refs/heads/outra")
        self.assertEqual(self.cmd("listar"), [])
        self.assertEqual(len(self.cmd("decisoes")), 1)
        self.repo = self.home / "outro"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("remote", "add", "origin", "https://example.invalid/equipe/projeto.git")
        self.assertEqual(self.cmd("decisoes"), [])
        self.assertEqual(self.cmd("listar"), [])

    def test_prova_alterada(self):
        self.nova("--risco", "rapida")
        self.cmd("provar", "ex", "--tipo", "checagem", "--", "git", "diff", "--check")
        self.cmd("conferir", "ex")
        self.cmd("conferir", "ex", "--referencia", "regra.py:2")
        self.cmd("conferir", "ex", "--referencia", "regra.py:3", code=2)
        self.cmd("conferir", "ex", "--commit", "f00a888", code=2)
        self.cmd("conferir", "ex", "--referencia", "../app/regra.py:2", code=2)
        code = "from pathlib import Path; Path('outro.py').write_text('pass'); print('aviso-privado')"
        r = self.cmd("provar", "ex", "--tipo", "checagem", "--", sys.executable, "-c", code, code=2)
        self.assertEqual(r["status"], "inconclusiva")
        self.cmd("conferir", "ex", code=2)
        self.assertNotIn("aviso-privado", str(self.cmd("historico", "ex")))
        self.assertNotIn(b"aviso-privado", next(self.data.rglob("*.sqlite3")).read_bytes())

    def test_suites(self):
        self.nova()
        self.cmd("provar", "ex", "--suite", "integracao", "--", sys.executable, "-c", "pass", code=2)
        self.cmd("provar", "ex", "--suite", "unidade", "--", sys.executable, "-m", "unittest")
        self.assertIn("integracao", self.cmd("conferir", "ex", code=2)["proxima"])
        self.cmd("provar", "ex", "--suite", "integracao", "--", sys.executable, "-m", "unittest")
        self.cmd("conferir", "ex")

    def test_criterios(self):
        self.nova("--criterio", "Bloquear excesso")
        cmd = ["--", sys.executable, "-m", "unittest"]
        self.cmd("provar", "ex", *cmd, code=1)
        self.cmd("provar", "ex", "--cobre", "1", *cmd)
        self.assertIn("critério 2", self.cmd("conferir", "ex", code=2)["proxima"])
        self.cmd("provar", "ex", "--suite", "extra", "--cobre", "2", *cmd)
        self.cmd("nota", "ex", "--resumo", "Roteiro de exemplo")
        self.assertEqual(self.cmd("conferir", "ex")["nota"], "Roteiro de exemplo")

    def test_mudanca_remoto(self):
        self.nova()
        self.git("remote", "set-url", "origin", "https://example.invalid/equipe/distinto.git")
        self.assertEqual(self.cmd("listar"), [])

    def test_instalacao(self):
        target = self.home / "codex"
        target.mkdir()
        previous = b"# Instrucoes\r\npreservar  \r\n"
        instructions = target / "AGENTS.md"
        instructions.write_bytes(previous)

        def run(*args, success=True):
            r = subprocess.run(
                [sys.executable, "-I", "-B", ROOT / "instalar.py", "--codex-home", target, *args],
                capture_output=True,
                env=self.env,
                timeout=20,
            )
            self.assertEqual(r.returncode == 0, success, r.stderr)

        run()
        run()
        self.assertEqual(instructions.read_bytes(), previous)
        path = target / "skills" / "prova" / "SKILL.md"
        saved = path.read_bytes()
        path.write_text("editado")
        run(success=False)
        self.assertEqual(path.read_text(), "editado")
        path.write_bytes(saved)
        run("--remover")
        self.assertEqual(instructions.read_bytes(), previous)
        self.assertFalse(path.exists())
