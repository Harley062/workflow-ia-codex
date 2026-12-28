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


class ProjetoBase(unittest.TestCase):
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

    def nova(self, *args, code=0):
        return self.cmd(
            "nova",
            "ex",
            "--objetivo",
            "Corrigir regra",
            "--criterio",
            "Aceitar limite",
            *args,
            code=code,
        )


class ProjetoTeste(ProjetoBase):
    def test_sem_remoto(self):
        self.git("remote", "remove", "origin")
        self.nova()
        self.assertEqual(len(self.cmd("listar")), 1)

    def test_intervalos_e_renomeados(self):
        d = self.repo / "tela inicial"
        d.mkdir()
        (d / "ação.ts").write_bytes(b"a\r\nb\r\n")
        (d / "zero.ts").write_bytes(b"")
        self.git("add", ".")
        (self.repo / "regra.py").rename(self.repo / "nova.py")
        self.nova("--risco", "rapida")
        self.cmd("provar", "ex", "--tipo", "checagem", "--", "git", "diff", "--check")
        self.cmd(
            "conferir",
            "ex",
            "--referencia",
            r"tela inicial\ação.ts:1-2",
            "--referencia",
            "tela inicial/ação.ts:2-2",
            "--referencia",
            "nova.py:1",
        )
        refs = [
            "regra.py:1",
            "tela inicial/ação.ts:1-3",
            "tela inicial/ação.ts:0",
            "tela inicial/ação.ts:2-1",
            "tela inicial/zero.ts:1",
            r"..\fora.py:1",
            "nova.py:0-1",
        ]
        errors = self.cmd("conferir", "ex", *(a for ref in refs for a in ("--referencia", ref)), code=2)
        self.assertEqual(len(errors["pendencias"]), len(refs))

    def test_documentos(self):
        d = self.repo / "docs"
        d.mkdir()
        for name in ("Ação #1.md", "100%.md", "(teste).md"):
            (d / name).write_text("ok")
        guia = d / "manual.md"
        original = "\n".join(
            [
                "[ação](A%C3%A7%C3%A3o%20%231.md#abc) [taxa](100%.md)",
                "[exemplo](<Ação %231.md>) [regra](../regra.py?x=2#topo) [par]((teste).md)",
                "[url](https://example.invalid) [externo](//example.invalid/x) [a](#abc)",
                "![ausente](faltou.png) [erro](%FF.md) [mais](outro.md)",
                "~F~ [fora](../../fora.md) [erro](%2fetc) [exemplo](%5C%5Cserver)",
                "    [indentado](ignorar.md)",
                "~~~md",
                "[ex](ignorar.md)",
                "~~~~",
                "``[ex](ignorar.md)``",
                "```md",
                "[não](ignorar.md)",
                "```",
                "~~~",
                "[sem fechamento](ignorar.md)",
            ]
        )
        guia.write_bytes(original.replace("\n", "\r\n").encode())
        antes = guia.read_bytes()
        resultado = self.cmd("docs", "docs/manual.md", code=2)
        self.assertEqual(len(resultado["pendencias"]), 6, resultado)
        self.assertEqual(resultado["documentos"], 1)
        self.assertEqual(guia.read_bytes(), antes)
        self.assertFalse(self.data.exists())
        self.cmd("docs", "../fora.md", code=2)

    def test_docs_movidos_e_privados(self):
        (self.repo / "data").mkdir()
        (self.repo / "data/privado.md").write_text("[privado](inexistente.md)")
        (self.repo / "anterior.md").write_text("ok")
        (self.repo / "guia.md").write_text("[a](anterior.md)\n[b](nova.md)\n[c](%00.md)")
        self.git("add", "-A")
        (self.repo / "anterior.md").rename(self.repo / "nova.md")
        result = self.cmd("docs", code=2)
        self.assertEqual(result["documentos"], 2)
        self.assertEqual(result["links"], 3)
        self.assertEqual(len(result["pendencias"]), 2)
        self.assertIn("guia.md:1", result["pendencias"][0])
        self.assertIn("guia.md:3", result["pendencias"][1])
        self.cmd("docs", "data/privado.md", code=2)
        self.assertFalse(self.data.exists())

    def test_docs_automaticos_no_commit(self):
        def commit():
            self.git("add", "-A")
            self.git(
                "-c",
                "user.name=Teste",
                "-c",
                "user.email=teste@example.invalid",
                "commit",
                "-qm",
                "teste",
            )

        (self.repo / "anterior.md").write_text("[arquivo](antigo.md)")
        commit()
        self.nova("--risco", "rapida")
        md = self.repo / "novo.md"
        md.write_text("[quebrado](falta.md)")
        commit()
        self.cmd("provar", "ex", "--tipo", "checagem", "--", "git", "diff", "--check")
        r = self.cmd("conferir", "ex", code=2)
        self.assertEqual(len(r["pendencias"]), 1)
        self.assertEqual(self.cmd("status", "ex")["pendencias"], r["pendencias"])
        self.assertEqual(self.cmd("listar")[0]["pendencias"], r["pendencias"])
        self.assertIn("novo.md:1", r["proxima"])
        md.write_text("[corrigido](regra.py)")
        self.cmd("provar", "ex", "--tipo", "checagem", "--", "git", "diff", "--check")
        self.cmd("conferir", "ex")
        self.cmd("conferir", "ex", "--documento", "anterior.md", code=2)
        self.cmd("docs", code=2)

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
        (self.repo / "teste.py").write_text(code)
        r = self.cmd("provar", "ex", "--tipo", "checagem", "--", sys.executable, "teste.py", code=2)
        self.assertEqual(r["status"], "inconclusiva")
        self.cmd("conferir", "ex", code=2)
        self.assertNotIn("aviso-privado", str(self.cmd("historico", "ex")))
        self.assertNotIn(b"aviso-privado", next(self.data.rglob("*.sqlite3")).read_bytes())

    def test_suites(self):
        self.nova()
        self.cmd(
            "provar",
            "ex",
            "--suite",
            "integracao",
            "--",
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-p",
            "vazio.py",
            code=2,
        )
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

    def test_id_e_suite_sem_credencial(self):
        valor = "sk-" + "x" * 24
        err = self.cmd("nova", valor, "--objetivo", "Checar", "--criterio", "Seguro", code=2)
        self.assertNotIn(valor, str(err))
        self.assertFalse(self.data.exists())
        self.nova()
        err = self.cmd("provar", "ex", "--suite", valor, "--", sys.executable, "-m", "unittest", code=2)
        self.assertNotIn(valor, str(err))
        self.assertNotIn(valor.encode(), next(self.data.rglob("*.sqlite3")).read_bytes())
        self.assertEqual(len(self.cmd("historico", "ex")), 1)

    def test_campo_sem_aspas_so_em_configuracao(self):
        (self.repo / "form.ts").write_text("token: string\npassword = password\n")
        (self.repo / "conta.py").write_text("access_token = refresh_token\ntoken = False\n")
        self.cmd("seguranca")
        (self.repo / "app.yml").write_text("DB_PASS" + "WORD: valor_ficticio\n")
        r = self.cmd("seguranca", code=2)
        self.assertEqual(len(r["pendencias"]), 1)
        self.assertNotIn("valor_ficticio", str(r))

    def test_seguranca_sem_diario(self):
        for name in (".env.local", "cofre.pfx", "id_rsa", "credenciais.json"):
            (self.repo / name).write_bytes(b"\xff\x00")
        report = self.cmd("seguranca", code=2)
        self.assertEqual(len(report["pendencias"]), 4)
        self.assertEqual(report["verificados"], 3)
        self.assertNotIn("cofre", str(report))
        self.assertFalse(self.data.exists())

    def test_segredo_interrompe_antes_da_execucao(self):
        self.nova()
        self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        marker = self.repo / "executou.txt"
        case = self.repo / "test_regra.py"
        case.write_text(case.read_text() + "\nfrom pathlib import Path\nPath('executou.txt').touch()\n")
        self.assertFalse(marker.exists())
        private = "NAO_EXIBIR_O_VALOR"
        (self.repo / "local.py").write_text("api_" + "key = '" + private + "'\n")
        result = self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest", code=2)
        self.assertEqual(result["status"], "bloqueada")
        self.assertFalse(marker.exists())
        out = self.cmd("conferir", "ex", code=2)
        self.assertEqual(out["etapas"]["teste/principal"], "bloqueada")
        self.assertIn("credencial", out["proxima"])
        self.assertNotIn(private, str(out) + str(result) + str(self.cmd("historico", "ex")))
        self.assertNotIn(private.encode(), next(self.data.rglob("*.sqlite3")).read_bytes())

    def test_comando_recusado_invalida_prova_da_mesma_suite(self):
        self.nova()
        self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        self.cmd("conferir", "ex")
        code = "from pathlib import Path; Path('sentinela.txt').touch()"
        r = self.cmd("provar", "ex", "--", sys.executable, "-c", code, code=2)
        self.assertEqual(r["status"], "bloqueada")
        self.assertFalse((self.repo / "sentinela.txt").exists())
        self.assertNotIn("sentinela", str(r) + str(self.cmd("historico", "ex")))
        self.assertIn("bloqueada", self.cmd("conferir", "ex", code=2)["proxima"])
        r = self.cmd(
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
            "--espera",
            "LIMITE",
            "--",
            "git",
            "push",
            code=2,
        )
        self.assertEqual(r["status"], "bloqueada")

    def test_versao_preparada_diverge_do_disco(self):
        self.nova()
        f = self.repo / "opcoes.py"
        f.write_text('valor = "' + "gh" + "p_" + "X" * 35 + '"')
        self.git("add", "opcoes.py")
        f.write_text("valor = None")
        r = self.cmd("seguranca", "ex", code=2)
        self.assertIn("índice", str(r["pendencias"]))
        self.assertNotIn("XXXX", str(r))
        self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest", code=2)
        self.git("add", "opcoes.py")
        self.cmd("seguranca", "ex")
        self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        self.cmd("conferir", "ex")
        self.git("add", "regra.py")
        self.assertIn("outra revisão", self.cmd("conferir", "ex", code=2)["proxima"])

    def test_critica_automatica_e_parecer_vencido(self):
        self.nova("--risco", "rapida")
        f = self.repo / "requirements-dev.txt"
        f.write_text("ficticio==1.0\n")
        r = self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        state = self.cmd("conferir", "ex", "--offline", code=2)
        self.assertEqual(state["risco"], "critica")
        self.assertIn("dependências", state["seguranca"]["revisar"])
        self.assertIn("revisao pendente", state["pendencias"])
        self.assertEqual(state["vulnerabilidades"]["estado"], "inconclusiva")
        self.cmd(
            "revisao",
            "ex",
            "aprovada",
            "--codigo",
            r["codigo"],
            "--fonte",
            "Teste local",
            "--resumo",
            "Parecer fictício",
        )
        pendente = self.cmd("conferir", "ex", "--offline", code=2)
        self.assertEqual(pendente["etapas"]["revisao"], "aprovada")
        self.assertEqual(pendente["etapas"]["osv"], "inconclusiva")
        f.write_text("ficticio==2.0\n")
        self.assertEqual(self.cmd("status", "ex")["etapas"]["revisao"], "desatualizada")
        self.cmd("conferir", "ex", "--offline", code=2)

    def test_sem_versao_nao_dispara_rede(self):
        (self.repo / "requirements.txt").write_text("ficticio>=3.0\n")
        resultado = self.cmd("vulnerabilidades", code=2)
        self.assertEqual(resultado["estado"], "inconclusiva")
        self.assertEqual(resultado["pacotes"], 0)
        self.assertFalse(self.data.exists())
        self.assertFalse((self.home / ".cache/osv-publico").exists())

    def test_consulta_sem_alteracao_e_sem_diario(self):
        self.assertEqual(self.cmd("vulnerabilidades", "--offline")["estado"], "sem_arquivos")
        self.assertFalse(self.data.exists())
        self.cmd("vulnerabilidades", "--offline", "--atualizar", code=2)
        self.nova()
        self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest")
        self.assertNotIn("vulnerabilidades", self.cmd("conferir", "ex"))

    def test_excluir_exposicao_do_historico(self):
        self.nova()
        (self.repo / "requirements.txt").write_text("minha-biblioteca-privada==1.2.3\n")
        self.assertEqual(self.cmd("status", "ex")["etapas"]["osv"], "pendente")
        self.assertEqual(self.cmd("listar")[0]["etapas"]["osv"], "pendente")
        self.assertFalse((self.home / ".cache/osv-publico").exists())
        self.cmd("vulnerabilidades", "ex", "--locais", "--offline", code=2)
        self.assertNotIn("minha-biblioteca-privada", str(self.cmd("historico", "ex")))
        self.assertNotIn(b"minha-biblioteca-privada", next(self.data.rglob("*.sqlite3")).read_bytes())
        (self.repo / "regra.py").write_text("pass")
        self.assertEqual(self.cmd("status", "ex")["etapas"]["osv"], "desatualizada")

    def test_base_e_alteracoes_commitadas(self):
        def commit():
            self.git("add", "-A")
            self.git(
                "-c",
                "user.name=Teste",
                "-c",
                "user.email=teste@example.invalid",
                "commit",
                "-qm",
                "teste",
            )

        commit()
        self.nova("--risco", "rapida")
        base = self.cmd("diagnostico")["commit"]
        (self.repo / "auth.ts").write_text("export const active = false")
        (self.repo / ".gitlab-ci.yml").write_text("stages: []\n")
        (self.repo / "regra.py").write_text("valor = " + "eval" + "(texto)")
        commit()
        self.assertEqual(self.cmd("seguranca")["verificados"], 0)
        report = self.cmd("seguranca", "ex")
        self.assertEqual(report, self.cmd("seguranca", "--base", base))
        self.assertEqual(
            set(report["revisar"]),
            {"controle de acesso", "publicação e automação", "execução de código"},
        )
        self.assertEqual(self.cmd("listar")[0]["risco"], "critica")
        self.cmd("seguranca", "--base", "-HEAD", code=2)
        self.cmd("seguranca", "--base", "f" * 40, code=1)
        self.cmd("seguranca", "ex", "--base", base, code=1)

    def test_credencial_no_commit_mas_corrigida_no_disco(self):
        self.nova()
        f = self.repo / "config.py"
        f.write_text("client_sec" + "ret = 'VALOR_FICTICIO'")
        self.git("add", "-A")
        self.git(
            "-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "teste"
        )
        f.write_text("pass")
        self.git("add", "-A")
        report = self.cmd("seguranca", "ex", code=2)
        self.assertIn("HEAD", str(report["pendencias"]))
        self.assertNotIn("VALOR_FICTICIO", str(report))

    def test_geracao_de_arquivo_sensivel_invalida_execucao(self):
        self.nova()
        case = self.repo / "test_regra.py"
        case.write_text(case.read_text() + "\nfrom pathlib import Path\nPath('nova.pem').touch()\n")
        result = self.cmd("provar", "ex", "--", sys.executable, "-m", "unittest", code=2)
        self.assertEqual(result["status"], "inconclusiva")
        state = self.cmd("conferir", "ex", code=2)
        self.assertIn("nome sensível", state["proxima"])

    def test_bloqueio_nao_pode_ser_resolvido_por_parecer(self):
        self.nova()
        (self.repo / "config.py").write_text("senha" + " = 'VALOR_FICTICIO'\\n")
        state = self.cmd("status", "ex")
        codigo = state["revisao"]["sha256"][:12]
        self.cmd(
            "revisao",
            "ex",
            "aprovada",
            "--codigo",
            codigo,
            "--fonte",
            "Teste",
            "--resumo",
            "Teste sintético",
            code=1,
        )
        self.assertNotIn("aprovada", str(self.cmd("historico", "ex")))
        self.assertNotIn("config.py", str(self.cmd("seguranca", "ex", code=2)))
        details = self.cmd("seguranca", "ex", "--locais", code=2)
        self.assertIn("config.py", str(details["locais"]))
        self.assertNotIn("VALOR_FICTICIO", str(details))

    def test_recusa_vinculo_fisico_antes_de_ler(self):
        path = self.home / "externo"
        path.write_text("pass")
        (self.repo / "alias.py").hardlink_to(path)
        report = self.cmd("seguranca", code=2)
        self.assertIn("indisponível", str(report["pendencias"]))
        self.nova()
        self.cmd("status", "ex", code=1)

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
