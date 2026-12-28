"""Só valida listas sintéticas de argumentos. Nenhum exemplo abre um processo."""

import sys
import unittest

from prova.scripts.comandos import conferir_comando


class ComandosTests(unittest.TestCase):
    def aceitos(self, tipo, exemplos):
        for argv in exemplos:
            with self.subTest(tipo=tipo, argv=argv):
                original = argv.copy()
                self.assertIsNone(conferir_comando(argv, tipo))
                self.assertEqual(argv, original)

    def recusados(self, exemplos, tipos=("teste", "checagem", "mutacao")):
        for argv in exemplos:
            for tipo in tipos:
                with self.subTest(tipo=tipo, argv=argv):
                    motivo = conferir_comando(argv, tipo)
                    self.assertIsInstance(motivo, str)
                    self.assertTrue(motivo.strip())
                    self.assertNotIn("VALOR_SINTETICO", motivo)

    def test_formas_da_demo_e_suites_python(self):
        self.aceitos(
            "teste",
            [
                [sys.executable, "-m", "unittest"],
                ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                ["python3", "-m", "unittest", "tests.test_regra.Limite.test_conta"],
                ["python3.12", "-m", "pytest", "tests/test_regra.py::test_limite", "-q"],
                [r".venv\Scripts\python.exe", "-B", "-m", "pytest"],
                [".venv/bin/python", "-m", "unittest", "discover", "-p", "test_*.py"],
                ["pytest", "-k", "limite and not lento", "--maxfail=1"],
                ["pytest", "./tests/test_regra.py::test_limite"],
                ["python", "testes/teste_regra.py"],
            ],
        )
        self.aceitos(
            "mutacao",
            [
                [sys.executable, "caso.py"],
                ["python", "-B", "teste.py"],
                ["python", "caso_limite.py"],
                ["node", "tests/regra.test.mjs"],
                ["node", "--test"],
            ],
        )

    def test_suites_javascript_diretas(self):
        self.aceitos(
            "teste",
            [
                ["node", "--test", "--test-reporter=tap", "tests/*.test.js"],
                ["node", "tests/regra.spec.js"],
                ["jest", "--ci", "--runInBand", "tests"],
                ["vitest", "run", "tests"],
            ],
        )
        self.recusados([["jest"], ["vitest", "run"]], tipos=("mutacao",))

    def test_checagens_nao_substituem_testes(self):
        exemplos = [
            ["git", "diff", "--check"],
            ["git", "diff", "--cached", "--check"],
            ["ruff", "check", "--no-cache", "."],
            ["python", "-m", "ruff", "format", "--check", "tests"],
            ["node", "--check", "src/regra.js"],
        ]
        self.aceitos("checagem", exemplos + [[sys.executable, "teste.py"]])
        self.recusados(exemplos, tipos=("teste", "mutacao"))

    def test_recusa_entradas_malformadas(self):
        self.recusados([[], [""], [None], ["python"], ["python", "-m"], ["pytest", "-k"]])
        self.assertTrue(conferir_comando(["pytest"], "qualquer"))

    def test_recusa_shell_codigo_em_linha_e_programas_arbitrarios(self):
        self.recusados(
            [
                ["sh", "-c", "VALOR_SINTETICO"],
                ["cmd.exe", "/c", "VALOR_SINTETICO"],
                ["pwsh", "-Command", "VALOR_SINTETICO"],
                [sys.executable, "-B", "-c", "VALOR_SINTETICO"],
                ["python", "-m", "modulo"],
                ["python", "rotina.py"],
                ["python", "teste.py", "VALOR_SINTETICO"],
                ["node", "-e", "VALOR_SINTETICO"],
                ["node", "--eval=VALOR_SINTETICO"],
                ["node", "rotina.js"],
                ["pytest.cmd"],
                ["jest.bat"],
                ["./git", "diff", "--check"],
                ["/simulado/python3", "-m", "pytest"],
                [r"C:\simulado\python.exe", "-m", "pytest"],
            ]
        )
        for operador in (";", "&&", "|", ">", "<", "\n", "\x00", "$", "\x60"):
            self.recusados([["pytest", "-k", "limite" + operador + "VALOR_SINTETICO"]])

    def test_recusa_caminhos_externos_ocultos_e_opcoes_de_configuracao(self):
        self.recusados(
            [
                ["pytest", "../outra-pasta"],
                ["pytest", r"tests\..\fora"],
                ["pytest", "tests/.. /fora"],
                ["pytest", "@opcoes.txt"],
                ["pytest", "..::test_externo"],
                ["pytest", "tests/..::test_externo"],
                ["ruff", "check", ".git/config"],
                ["python", "-m", "unittest", "discover", "-s", "/outra-pasta"],
                ["python", "C:/outra-pasta/teste.py"],
                ["python", "../teste.py"],
                ["node", "--test", r"\\servidor\pasta"],
                ["pytest", "-p", "plugin"],
                ["pytest", "--override-ini=VALOR_SINTETICO"],
                ["node", "--test", "--require", "outra.js"],
                ["node", "--test", "--test-reporter=outro.js"],
                ["jest", "--config", "outra.js"],
                ["vitest", "run", "--setupFiles", "outra.js"],
            ]
        )

    def test_recusa_credenciais_sem_eco(self):
        self.recusados(
            [
                ["pytest", "--password", "VALOR_SINTETICO"],
                ["pytest", "-k", "Bearer VALOR_SINTETICO"],
                ["pytest", "TOKEN=VALOR_SINTETICO"],
                ["pytest", "https://VALOR_SINTETICO@example.invalid"],
                ["ruff", "check", "tests/.env.local"],
                ["pytest", "-k", "api_key:VALOR_SINTETICO"],
            ]
        )

    def test_recusa_publicacao_escrita_e_scripts_indiretos(self):
        self.recusados(
            [
                ["git", "push"],
                ["git", "commit"],
                ["git", "diff", "--check", "--output=saída"],
                ["ruff", "check", "--fix"],
                ["ruff", "format"],
                ["npm", "test"],
                ["npm", "run", "test"],
                ["npm", "publish"],
                ["npm", "run", "deploy"],
                ["npx", "jest"],
                ["pytest", "tests/producao"],
                ["pytest", "tests/production"],
                ["python", "teste_deploy.py"],
                ["node", "publish.test.js"],
                ["python", "-m", "pytest", "-m", "prod"],
            ]
        )
