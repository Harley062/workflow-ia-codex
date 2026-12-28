"""Casos sintéticos de reaproveitamento de conhecimento local."""

import sqlite3
import sys
import unittest
from pathlib import Path

import test_fluxo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prova" / "scripts"))
from aprendizado import GRUPO, catalogo, par, sugerir  # noqa: E402
from contexto import registrar  # noqa: E402


class Praticas(unittest.TestCase):
    def test_criterio_compartilhado(self):
        a = dict(
            tipo="teste", status="falhou", suite="api", cobre=[1], seq=2, inicio=1, comando_sha256="x"
        )
        b = dict(
            tipo="teste", status="passou", suite="api", cobre=[2], seq=4, inicio=3, comando_sha256="x"
        )
        for invalida in (
            a,
            dict(a, cobre=[2], suite="outra"),
            dict(a, cobre=[2], seq=5),
            dict(a, cobre=[2], status="inconclusiva"),
            dict(a, cobre=[2], comando_sha256="y"),
        ):
            with self.assertRaises(ValueError):
                par([invalida, b], "api", 3)
        self.assertEqual(par([dict(a, cobre=[1, 2]), b], "api", 3)[1], b)
        with self.assertRaises(ValueError):
            par([dict(a, cobre=[2]), b], "api", 3, desde=2)
        with self.assertRaises(ValueError):
            par([dict(a, cobre=[2], inicio=1, seq=3), dict(b, inicio=4, seq=5)], "api", 4, desde=2)

    def test_sugestao_e_retirada(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE eventos(seq INTEGER PRIMARY KEY,escopo,tarefa,hora,tipo,dados)")

        def propor():
            return registrar(
                db,
                GRUPO,
                "ordenar",
                "proposta",
                tema="busca-rapida",
                caso="Busca fora de ordem",
                sugestao="Testar duas respostas",
                entrega="ordem",
                frente="tela",
                suite="ui",
                origem={},
            )

        v = propor()
        self.assertFalse(catalogo(db))
        self.assertTrue(catalogo(db, pendentes=True))
        registrar(db, GRUPO, "ordenar", "aprovada", fonte="exemplo", versao=v)
        self.assertTrue(sugerir(db, "Criar BUSCA rápida"))
        self.assertFalse(sugerir(db, "Outra rebusca rápida"))
        registrar(db, GRUPO, "ordenar", "retirada", fonte="exemplo", versao=v)
        self.assertFalse(sugerir(db, "Busca rápida"))
        self.assertGreater(propor(), v)
        self.assertFalse(catalogo(db))


class Revisao(test_fluxo.ProjetoBase):
    def test_apenas_apos_prova_e_decisao_real_registrada(self):
        self.cmd("entrega", "saldo", "--objetivo", "Conferir o limite")
        self.nova("--entrega", "saldo")
        args = [
            "pratica",
            "igualdade",
            "--propor",
            "--entrega",
            "saldo",
            "--frente",
            "ex",
            "--suite",
            "principal",
            "--tema",
            "limite",
            "--caso",
            "Falha na igualdade",
            "--sugestao",
            "Conferir o valor exato",
        ]
        self.cmd(*args, code=1)
        teste = ["provar", "ex", "--", "python", "-m", "unittest"]
        arquivo = self.repo / "regra.py"
        arquivo.write_text("def aceita(q,n): return q < n\n")
        self.cmd(*teste, code=2)
        arquivo.write_text("def aceita(q,n): return q <= n\n")
        self.cmd(*teste)
        p = self.cmd(*args)["aprendizado"]
        self.assertEqual(p["estado"], "proposta")
        self.assertEqual(self.cmd("retomar")["sugestoes"], [])

        def decidir(acao, versao, code=0):
            return self.cmd(
                "pratica",
                "igualdade",
                "--" + acao,
                "--versao",
                str(versao),
                "--fonte",
                "parecer ficticio",
                code=code,
            )

        v = p["versao"]
        decidir("aprovar", v + 1, 1)
        self.cmd(*teste)
        decidir("aprovar", v, 1)
        v2 = self.cmd(*args)["aprendizado"]["versao"]
        self.assertGreater(v2, v)
        decidir("aprovar", v2)
        self.assertIn("Conferir o valor exato", str(self.cmd("retomar")["sugestoes"]))
        self.cmd(*args, code=1)
        nova = self.cmd(
            "nova", "outro", "--objetivo", "Validar limite", "--criterio", "Aceitar igualdade"
        )
        self.assertIn("igualdade", str(nova["sugestoes"]))
        decidir("retirar", v2)
        self.assertEqual(self.cmd("praticas")["praticas"], [])
        v3 = self.cmd(*args)["aprendizado"]["versao"]
        decidir("recusar", v3)
        self.assertFalse(self.cmd("praticas", "--pendentes")["praticas"])
        self.assertEqual(len(self.cmd("pratica", "igualdade", "--historico")["historico"]), 6)
