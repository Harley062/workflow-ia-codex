"""Exemplos inventados para o filtro local e a revisão de código."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "prova" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from contexto import fonte, resumo  # noqa: E402
from seguranca import analisar  # noqa: E402
from sinais import CODIGO, credencial, protegido, temas  # noqa: E402


class SinaisTests(unittest.TestCase):
    def test_dados_de_conexao_e_campos(self):
        for valor in (
            "api" + "_key = 'abc123'",
            '{"access_to' + 'ken": "EXEMPLO"}',
            "DB_PASS" + "WORD: nao_publicar",
            "postgresql:" + "//exemplo:valor@db.invalid",
            "Bearer " + "F" * 26,
            "glpat-" + "W" * 23,
            "sk-" + "F" * 35,
            "-----BEGIN " + "RSA PRIVATE KEY-----",
            "AKIA" + "E" * 16,
        ):
            self.assertTrue(credencial(valor))
            with self.assertRaises(ValueError):
                resumo(valor)

    def test_campos_multiplataforma(self):
        for fim in ("\n", "\r\n"):
            texto = "    DB_PASS" + "WORD: valor_ficticio" + fim
            self.assertTrue(credencial(texto, campos=True))
            self.assertFalse(credencial(texto, campos=False))
            self.assertTrue(credencial("token" + " = 'abc'" + fim, campos=False))

    def test_referencias_comuns(self):
        for exemplo in (
            "token = os.environ['EXEMPLO']",
            "password: process.env.TESTE",
            'API_KEY = "$EXEMPLO"',
            'senha: "{{ cofre.exemplo }}"',
            "api_key = settings.chave",
            "Texto sem valores sensíveis",
        ):
            self.assertFalse(credencial(exemplo), exemplo)

    def test_padroes_de_revisao(self):
        for snippet, grupo in (
            ("verify" + "=False", "validação de transporte"),
            ("client.query(" + "f'comando {item}')", "consulta dinâmica"),
            ("node.inner" + "HTML = valor", "renderização de HTML"),
            ("shell" + "=True", "execução de código"),
        ):
            self.assertRegex(snippet, CODIGO[grupo])
        for arquivo, grupo in (
            ("src/userPermissions.ts", "controle de acesso"),
            ("auth/service.py", "controle de acesso"),
            ("api/migrations/adicao.sql", "dados e migrações"),
            ("package-lock.json", "dependências"),
            ("poetry.lock", "dependências"),
            ("pom.xml", "dependências"),
            ("requirements/qa.txt", "dependências"),
            (".github/workflows/tests.yml", "publicação e automação"),
            (".codex/config.toml", "publicação e automação"),
            ("AGENTS.md", "publicação e automação"),
        ):
            self.assertIn(grupo, list(temas(arquivo)))
            self.assertTrue(fonte(arquivo))

    def test_nao_abre_dados_privados(self):
        class Projeto:
            root = Path.cwd()

        nomes = [
            ".env.test",
            ".npmrc",
            ".aws/credentials",
            "config/id_rsa",
            "privado.pem",
            "cliente.pfx",
        ]
        outros = ["data/arquivo.py", "cliente.xml", ".env.example", "dados/config.py", "private/guia.md"]
        for name in nomes:
            self.assertTrue(protegido(name))
        for name in nomes + outros:
            self.assertFalse(fonte(name))
        staged = {name: (b"100644", b"nunca_ler") for name in nomes + outros}
        with (
            patch("seguranca.escopo", return_value=({}, staged, set())),
            patch("seguranca.ler_fonte") as ler,
            patch("seguranca.git") as git,
        ):
            report = analisar(Projeto(), "inicial", locais=True)
        ler.assert_not_called()
        git.assert_not_called()
        self.assertEqual(report["verificados"], 0)
        self.assertEqual(len(report["pendencias"]), len(nomes))
        self.assertEqual(report["locais"], [])
        self.assertIn("modelo de configuração", report["revisar"])
        for name in nomes + outros:
            self.assertNotIn(name, str(report))

    def test_nome_fora_da_cobertura(self):
        self.assertFalse(fonte("data/requirements.txt"))
        self.assertFalse(fonte("secrets/package.json"))
        self.assertFalse(fonte("arquivo.xml"))
        self.assertFalse(fonte(".env.py"))
