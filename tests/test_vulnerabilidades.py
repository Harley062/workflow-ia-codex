"""Relatórios inventados e executável simulado, sem rede nem dependências instaladas."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "prova" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import vulnerabilidades as osv  # noqa: E402
from contexto import Projeto  # noqa: E402
from inventario import Entrada, fixados, formato, inventario  # noqa: E402


def pacote():
    return {
        "package": {"name": "exemplo", "version": "1.2.3", "ecosystem": "PyPI"},
        "groups": [
            {
                "ids": ["PYSEC-2024-10", "GHSA-1111-2222-3333"],
                "aliases": ["CVE-2024-12345", "GHSA-1111-2222-3333"],
                "max_severity": "8.3",
            }
        ],
        "vulnerabilities": [
            {
                "id": "PYSEC-2024-10",
                "details": "TEXTO_EXTERNO_IGNORADO",
                "affected": [
                    {
                        "package": {"ecosystem": "PyPI", "name": "exemplo"},
                        "ranges": [
                            {"type": "GIT", "events": [{"fixed": "aaaaaaa"}]},
                            {"type": "ECOSYSTEM", "events": [{"fixed": "1.2.4"}]},
                        ],
                    }
                ],
            },
            {"id": "GHSA-1111-2222-3333"},
        ],
    }


def relatorio(path, *items):
    return {"results": [{"source": {"path": str(path), "type": "lockfile"}, "packages": list(items)}]}


class Formatos(unittest.TestCase):
    def test_formatos_dos_nove_ecossistemas(self):
        expected = {
            "sub/package-lock.json": "npm",
            "pnpm-lock.yaml": "npm",
            "yarn.lock": "npm",
            "Pipfile.lock": "PyPI",
            "pylock.toml": "PyPI",
            "requirements/testes.txt": "PyPI",
            "requirements-dev.txt": "PyPI",
            "uv.lock": "PyPI",
            "poetry.lock": "PyPI",
            "go.mod": "Go",
            "Cargo.lock": "crates.io",
            "packages.lock.json": "NuGet",
            "composer.lock": "Packagist",
            "Gemfile.lock": "RubyGems",
            "gradle.lockfile": "Maven",
            "pubspec.lock": "Pub",
        }
        for nome, eco in expected.items():
            self.assertEqual(formato(nome)[0], eco)
        self.assertIsNone(formato("package.json"))
        self.assertIsNone(formato("qualquer.txt"))

    def test_pinagem_sem_resolver_referencias(self):
        raw = "ex_emplo[web]==1.2.3 ; python_version > '3'\r\noutro==2.3.4 \\\n  --hash=sha256:abcf\n"
        raw += "-r ../externo.txt\nnao>=1.0\nnao==1.*\n-c constraints.txt\nrepo @ file:///exemplo\n"
        data, pares, n = fixados(raw)
        self.assertEqual(n, 5)
        self.assertEqual(pares, {("ex-emplo", "1.2.3"), ("outro", "2.3.4")})
        self.assertEqual(data, b"ex_emplo==1.2.3\noutro==2.3.4\n")


class Retorno(unittest.TestCase):
    def setUp(self):
        self.fonte = Entrada(
            1, "requirements.txt", "disco", "PyPI", "requirements.txt", b"exemplo==1.2.3"
        )
        self.arquivos = {"controle": self.fonte}

    def test_agrupar_avisos_de_duas_fontes(self):
        n, avisos = osv.interpretar(1, relatorio("controle", pacote()), self.arquivos, False)
        self.assertEqual((n, len(avisos)), (1, 1))
        self.assertEqual(avisos[0]["pontuacao"], 8.3)
        self.assertEqual(avisos[0]["cves"], ["CVE-2024-12345"])
        self.assertEqual(avisos[0]["correcoes"], ["1.2.4"])
        self.assertNotIn("TEXTO_EXTERNO", str(avisos))
        self.assertNotIn("exemplo", str(avisos))
        self.assertNotIn("1.2.3", str(avisos))
        _, aberto = osv.interpretar(1, relatorio("controle", pacote()), self.arquivos, True)
        self.assertEqual(aberto[0]["pacote"], "exemplo")
        self.assertEqual(aberto[0]["versao"], "1.2.3")

    def test_ausencia_de_grupo_ou_nota_nao_apaga_avisos(self):
        item = pacote()
        item.pop("groups")
        _, avisos = osv.interpretar(1, relatorio("controle", item), self.arquivos, False)
        self.assertEqual(len(avisos), 2)
        self.assertIsNone(avisos[0]["pontuacao"])

    def test_ausencia_parcial_e_versoes_nao_confirmadas(self):
        for saida in ({"results": []}, relatorio("controle"), relatorio("incorreto", pacote())):
            with self.assertRaises((ValueError, KeyError)):
                osv.interpretar(0, saida, self.arquivos, False)
        self.fonte.esperados = {("exemplo", "9.8.7")}
        with self.assertRaises(osv.ErroOSV):
            osv.interpretar(1, relatorio("controle", pacote()), self.arquivos, False)

    def test_rejeita_retorno_invalido_ou_ambiguo(self):
        for field, bad in (("version", ""), ("version", ">=1.0"), ("ecosystem", "npm")):
            item = pacote()
            item["package"][field] = bad
            with self.assertRaises(ValueError):
                osv.interpretar(1, relatorio("controle", item), self.arquivos, False)
        item = pacote()
        item["groups"][0]["max_severity"] = "nan"
        with self.assertRaises(ValueError):
            osv.interpretar(1, relatorio("controle", item), self.arquivos, False)
        item = pacote()
        item["vulnerabilities"][0]["id"] = "\\ntexto externo"
        with self.assertRaises(ValueError):
            osv.interpretar(1, relatorio("controle", item), self.arquivos, False)

    def test_prova_expira_e_muda_junto_com_codigo(self):
        foto = {"sha256": "teste"}
        inicio = dict(tipo="inicio_osv", seq=1, foto=foto, tudo=False)
        ok = dict(
            tipo="osv",
            inicio=1,
            resultado=dict(motor=osv.MOTOR, estado="sem_alertas", consultado_em=1, valido_ate=10),
        )
        with patch.object(osv.time, "time", return_value=9):
            self.assertIsNone(osv.estado_osv([], foto, False))
            self.assertEqual(osv.estado_osv([], foto, True)["estado"], "pendente")
            self.assertEqual(osv.estado_osv([inicio], foto, True)["estado"], "interrompida")
            self.assertEqual(osv.estado_osv([inicio, ok], foto, True)["estado"], "sem_alertas")
            self.assertEqual(osv.estado_osv([inicio, ok], {}, True)["estado"], "desatualizada")
            self.assertEqual(
                osv.estado_osv([inicio, dict(inicio, seq=2), ok], foto, True)["estado"], "interrompida"
            )
        self.assertEqual(osv.estado_osv([inicio, ok], foto, True)["estado"], "vencida")


class Integracao(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "app"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.fonte = self.repo / "requirements.txt"
        self.fonte.write_text("exemplo==1.2.3\n")
        self.projeto = Projeto(self.repo)

    def git(self, *args):
        env = {
            n: v
            for n, v in os.environ.items()
            if n.upper()
            in {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "SYSTEMDRIVE", "TEMP", "TMP"}
        }
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(
            ["git", *args], env=env, cwd=self.repo, check=True, timeout=15, capture_output=True
        )

    def preparar(self):
        return self.home / "osv-scanner", self.home / "db", int(time.time() + 86400)

    def test_copia_temporaria_e_resumo_do_diario(self):
        (self.repo / "osv-scanner.toml").write_text("ignorar")

        def fake(exe, root, args, env):
            self.assertNotIn("SENTINELA", env)
            self.assertNotIn("PATH", env)
            self.assertNotIn(str(self.repo), str(args))
            for opcao in ("--offline", "--no-resolve", "--all-packages", "--config"):
                self.assertIn(opcao, args)
            self.assertNotIn("--download-offline-databases", args)
            self.assertEqual((root / "config.toml").read_bytes(), b"")
            self.assertFalse((root / "osv-scanner.toml").exists())
            controle = root / "1" / "requirements.txt"
            self.assertEqual(controle.read_bytes(), b"exemplo==1.2.3\n")
            self.tmp = root
            return 1, relatorio(controle, pacote())

        with (
            patch.dict(os.environ, SENTINELA="NAO_LEVAR"),
            patch.object(osv, "preparar", return_value=self.preparar()) as banco,
            patch.object(osv, "executar", side_effect=fake),
        ):
            r = osv.consultar(self.projeto, locais=True)
        self.assertFalse(self.tmp.exists())
        self.assertEqual(r["estado"], "alertas")
        self.assertEqual(r["alertas"], 1)
        self.assertEqual(banco.call_args.args, ({"PyPI"},))
        self.assertNotIn("exemplo", str(osv.comprovante(r)))
        self.assertNotIn("requirements.txt", str(osv.comprovante(r)))

    def test_rede_fora_do_ar_nao_garante_sucesso(self):
        with (
            patch.object(osv, "preparar", side_effect=osv.ErroOSV("Base indisponível.")),
            patch.object(osv, "executar") as exe,
        ):
            r = osv.consultar(self.projeto)
        exe.assert_not_called()
        self.assertEqual(r["estado"], "inconclusiva")
        self.assertTrue(r["pendencias"])

    def test_dados_incompletos_ou_saida_invalida(self):
        for problem in (
            OSError("NAO_COPIAR"),
            ValueError("NAO_COPIAR"),
            subprocess.TimeoutExpired(["NAO_COPIAR"], 1),
        ):
            with (
                patch.object(osv, "preparar", return_value=self.preparar()),
                patch.object(osv, "executar", side_effect=problem),
            ):
                r = osv.consultar(self.projeto)
            self.assertEqual(r["estado"], "inconclusiva")
            self.assertNotIn("NAO_COPIAR", str(r))
            self.assertTrue(r["pendencias"])

    def test_versoes_divergentes_no_indice(self):
        self.git("add", "requirements.txt")
        self.fonte.write_text("exemplo==1.2.4\n")
        entradas, erros = inventario(self.projeto)
        self.assertFalse(erros)
        self.assertEqual(
            [(f.origem, f.dados) for f in entradas],
            [("disco", b"exemplo==1.2.4\n"), ("índice", b"exemplo==1.2.3\n")],
        )
        self.git("add", "requirements.txt")
        self.assertEqual(len(inventario(self.projeto)[0]), 1)

    def test_manifesto_sem_trava_ou_parcial(self):
        (self.repo / "package.json").write_text("{}")
        entradas, erros = inventario(self.projeto)
        self.assertEqual(len(entradas), 1)
        self.assertIn("manifesto", erros[0])
        self.fonte.write_text("exemplo>=1.2.3\n")
        with patch.object(osv, "preparar") as banco:
            self.assertEqual(osv.consultar(self.projeto)["estado"], "inconclusiva")
            banco.assert_not_called()

    def test_mudanca_no_meio_da_consulta(self):
        foto = self.projeto.snapshot()
        registrados = []

        def add(kind, **fields):
            registrados.append(kind)
            return 1

        def fake(*args, **kwargs):
            self.fonte.write_text("outro==1.0")
            return dict(estado="sem_alertas")

        with patch.object(osv, "consultar", side_effect=fake), self.assertRaises(ValueError):
            osv.realizar(
                self.projeto,
                [{"commit": "inicial"}],
                foto,
                add,
                tudo=True,
                offline=True,
                atualizar=False,
            )
        self.assertEqual(registrados, ["inicio_osv"])

    def test_manifesto_npm_divergente_nao_pode_validar_trava_antiga(self):
        path = self.repo / "package.json"
        path.write_text('{"dependencies":{"exemplo":"2.0.0"}}')
        lock = self.repo / "package-lock.json"
        lock.write_text(
            '{"lockfileVersion":3,"packages":{"":{"dependencies":{"exemplo":"1.0.0"}},"node_modules/exemplo":{"version":"1.0.0"}}}'
        )
        _, erros = inventario(self.projeto)
        self.assertIn("diverge", str(erros))
        path.write_text('{"dependencies":{"exemplo":"1.0.0"}}')
        self.assertFalse(inventario(self.projeto)[1])
        self.git("add", "-A")
        path.write_text('{"dependencies":{"exemplo":"2.0.0"}}')
        self.git("add", "package.json")
        path.write_text('{"dependencies":{"exemplo":"1.0.0"}}')
        self.assertIn("índice", str(inventario(self.projeto)[1]))

    def test_remocao_da_unica_trava_exige_atencao(self):
        (self.repo / "package.json").write_text('{"dependencies":{"exemplo":"1.0.0"}}')
        trava = self.repo / "package-lock.json"
        trava.write_text(
            '{"lockfileVersion":3,"packages":{"":{"dependencies":{"exemplo":"1.0.0"}},"node_modules/exemplo":{"version":"1.0.0"}}}'
        )
        self.git("add", "-A")
        self.git(
            "-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "base"
        )
        proj = Projeto(self.repo)
        trava.rename(self.repo / "antigo.txt")
        _, erros = inventario(proj, proj.head)
        self.assertTrue(erros)

    def test_npm_nao_aceita_resultado_parcial(self):
        (self.repo / "package-lock.json").write_text(
            '{"lockfileVersion":3,"packages":{"node_modules/a":{"version":"1.0.0"},"node_modules/b":{"version":"2.0.0"}}}'
        )
        alvos, _ = inventario(self.projeto)
        lock = next(a for a in alvos if a.eco == "npm")
        self.assertEqual(lock.esperados, {("a", "1.0.0"), ("b", "2.0.0")})
        item = {"package": dict(ecosystem="npm", name="a", version="1.0.0")}
        with self.assertRaises(osv.ErroOSV):
            osv.interpretar(0, relatorio("controle", item), {"controle": lock}, False)

    def test_manifesto_preparado_sem_trava_no_indice(self):
        manifesto = self.repo / "package.json"
        manifesto.write_text('{"dependencies":{"lib":"1.0.0"}}')
        self.git("add", "package.json")
        trava = self.repo / "package-lock.json"
        antigo = '{"lockfileVersion":3,"packages":{"":{"dependencies":{"lib":"1.0.0"}},"node_modules/lib":{"version":"1.0.0"}}}'
        trava.write_text(antigo)
        self.assertIn("manifesto", str(inventario(self.projeto)[1]))
        self.git("add", "package-lock.json", "requirements.txt")
        self.git(
            "-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "base"
        )
        manifesto.write_text('{"dependencies":{"lib":"2.0.0"}}')
        self.git("add", "package.json")
        trava.write_text(antigo.replace("1.0.0", "2.0.0"))
        p = Projeto(self.repo)
        entradas, erros = inventario(p, p.head)
        self.assertEqual([x.origem for x in entradas], ["disco", "índice"])
        self.assertIn("diverge", str(erros))
        self.git("add", "package-lock.json")
        self.assertFalse(inventario(p, p.head)[1])

    def test_trava_npm_sem_pacote_direto_ou_com_outra_versao(self):
        (self.repo / "package.json").write_text('{"dependencies":{"lib":"1.0.0"}}')
        trava = self.repo / "package-lock.json"
        for nome, versao in (("lib", "2.0.0"), ("outra", "1.0.0")):
            trava.write_text(
                '{"lockfileVersion":3,"packages":{"":{"dependencies":{"lib":"1.0.0"}},"node_modules/'
                + nome
                + '":{"version":"'
                + versao
                + '"}}}'
            )
            self.assertIn("diverge", str(inventario(self.projeto)[1]))

    def test_avulsa_nao_confirma_se_inventario_mudar(self):
        def fake(*args):
            self.fonte.write_text("exemplo==1.2.4\n")
            return 1, []

        with (
            patch.object(osv, "preparar", return_value=self.preparar()),
            patch.object(osv, "avaliar_versoes", side_effect=fake),
        ):
            resultado = osv.consultar(self.projeto)
        self.assertEqual(resultado["estado"], "inconclusiva")
        self.assertIn("mudou", str(resultado["pendencias"]))

    def test_indice_igual_ao_head_tambem_precisa_ser_consultado(self):
        self.git("add", "requirements.txt")
        self.git(
            "-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "pacotes"
        )
        p = Projeto(self.repo)
        self.fonte.write_text("exemplo==2.0.0\n")
        for base in (None, "inicial", p.head):
            entradas, erros = inventario(p, base)
            self.assertFalse(erros)
            self.assertEqual(
                [(x.origem, x.dados) for x in entradas],
                [("disco", b"exemplo==2.0.0\n"), ("índice", b"exemplo==1.2.3\n")],
            )
        self.fonte.rename(self.repo / "antiga.txt")
        for base in (None, "inicial", p.head):
            entradas, erros = inventario(p, base)
            self.assertFalse(erros)
            self.assertEqual([(x.origem, x.dados) for x in entradas], [("índice", b"exemplo==1.2.3\n")])
        self.git("add", "--update")
        self.assertEqual(inventario(p, p.head), ([], []))

    def test_manifesto_python_nao_pode_usar_inventario_de_desenvolvimento(self):
        projeto = self.repo / "pyproject.toml"
        projeto.write_text('[project]\ndependencies = ["producao==1.0.0"]\n')
        for nome in (
            "requirements-dev.txt",
            "constraints.txt",
            "requirements.in",
            "requirements-tests.txt",
        ):
            alvo = self.repo / nome
            self.fonte.rename(alvo)
            entradas, erros = inventario(self.projeto)
            self.assertTrue(entradas)
            self.assertIn("manifesto", str(erros))
            alvo.rename(self.fonte)

    @unittest.skipIf(sys.version_info < (3, 11), "a conferência de TOML usa tomllib")
    def test_declaracoes_do_pyproject_e_do_indice(self):
        projeto = self.repo / "pyproject.toml"
        projeto.write_text('[project]\ndependencies = ["exemplo[extra]==1.2.3"]\n')
        self.git("add", "-A")
        self.assertFalse(inventario(self.projeto)[1])
        projeto.write_text('[project]\ndependencies = ["outro>=2.0"]\n')
        _, erros = inventario(self.projeto)
        self.assertIn("diverge", str(erros))
        self.git("add", "-A")
        projeto.write_text('[project]\ndependencies = ["exemplo==1.2.3"]\n')
        _, erros = inventario(self.projeto)
        self.assertIn("índice", str(erros))
        self.git("add", "-A")
        projeto.write_text('[project]\ndependencies = ["exemplo==2.0.0"]\n')
        self.assertIn("diverge", str(inventario(self.projeto)[1]))

    @unittest.skipIf(sys.version_info < (3, 11), "a conferência de TOML usa tomllib")
    def test_pyproject_com_trava_exige_as_declaracoes_no_retorno(self):
        self.fonte.rename(self.repo / "anotacao.txt")
        (self.repo / "pyproject.toml").write_text(
            '[project]\ndependencies = ["producao>=1.0","outro==1.2.3"]\n'
        )
        (self.repo / "uv.lock").write_text("version = 1\n")
        entradas, erros = inventario(self.projeto)
        self.assertFalse(erros)
        self.assertEqual(entradas[0].declarados, {"producao", "outro"})
        self.assertEqual(entradas[0].esperados, {("outro", "1.2.3")})
        with self.assertRaises(osv.ErroOSV):
            osv.interpretar(1, relatorio("controle", pacote()), {"controle": entradas[0]}, False)

    def test_indice_com_manifesto_npm_divergente_mesmo_que_o_disco_esteja_correto(self):
        p = self.repo / "package.json"
        p.write_text('{"dependencies":{"lib":"2.0.0"}}')
        (self.repo / "package-lock.json").write_text(
            '{"lockfileVersion":3,"packages":{"":{"dependencies":{"lib":"1.0.0"}},"node_modules/lib":{"version":"1.0.0"}}}'
        )
        self.git("add", "-A")
        self.git(
            "-c", "user.name=Teste", "-c", "user.email=teste@example.invalid", "commit", "-qm", "base"
        )
        p.write_text('{"dependencies":{"lib":"1.0.0"}}')
        projeto = Projeto(self.repo)
        _, erros = inventario(projeto, projeto.head)
        self.assertIn("índice", str(erros))

    def test_leitura_do_indice_em_lote_so_dos_arquivos_elegiveis(self):
        from inventario import objetos

        for i in range(6):
            (self.repo / f"requirements-{i}.txt").write_text(f"exemplo==1.0.{i}\n")
        (self.repo / "outra.py").write_text("exemplo = 0\n")
        self.git("add", "-A")
        with patch("inventario.objetos", wraps=objetos) as leitura:
            itens, erros = inventario(self.projeto)
        self.assertFalse(erros)
        self.assertEqual(len(itens), 7)
        leitura.assert_called_once()
        self.assertEqual(len(leitura.call_args.args[1]), 7)

    def test_manifesto_python_dinamico_ou_invalido(self):
        path = self.repo / "pyproject.toml"
        for raw in (
            '[project]\ndynamic = ["dependencies"]\n',
            '[project]\ndependencies = ["exemplo @ file:///externo"]\n',
            "[tool.poetry.dependencies",
        ):
            path.write_text(raw)
            _, erros = inventario(self.projeto)
            self.assertTrue(erros)
