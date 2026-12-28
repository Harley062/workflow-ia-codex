"""O painel separa evidência, decisão, comparação e comunicação."""

import argparse
import sys
import unittest
from pathlib import Path

import test_fluxo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prova" / "scripts"))
from gestao import comparar, numero, rascunho  # noqa: E402


class Medidas(unittest.TestCase):
    def setUp(self):
        self.e = dict(desde=1, versao=4)
        self.base = dict(
            tipo="base",
            seq=2,
            indicador="Tempo",
            valor="0.30",
            meta="0.20",
            direcao="menor",
            unidade="s",
            ambiente="sintetico",
            amostra="lote",
            fonte="controle",
        )
        self.depois = dict(
            tipo="resultado",
            serie=2,
            versao=4,
            revisoes={"tela": "foto"},
            valor="0.20",
            fonte="resultado",
        )
        self.r = dict(
            frentes=[dict(nome="tela", revisao={"sha256": "foto"})], integracao=None, pendencias=[]
        )

    def test_medicao_decimal(self):
        self.assertEqual(numero("0,2"), "0.2")
        for s in ["NaN", "Infinity", "1e-6", "9.123456789", "--4", "0.2;"]:
            with self.assertRaises(argparse.ArgumentTypeError):
                numero(s)
        m = comparar([self.base, self.depois], self.e, self.r)
        self.assertTrue(m["atingiu"])
        self.assertEqual(m["diferenca"], "-0.10")
        self.depois["valor"] = "0.21"
        self.assertFalse(comparar([self.base, self.depois], self.e, self.r)["atingiu"])
        self.base["direcao"] = "maior"
        self.assertTrue(comparar([self.base, self.depois], self.e, self.r)["atingiu"])

    def test_serie_vencida(self):
        for e, r in [
            (dict(self.e, versao=5), self.r),
            (dict(self.e, desde=3), self.r),
            (self.e, dict(self.r, pendencias=["revisar"])),
            (self.e, dict(self.r, frentes=[])),
        ]:
            self.assertNotIn("atingiu", comparar([self.base, self.depois], e, r))
        self.assertNotIn(
            "atingiu", comparar([self.base, self.depois, dict(self.base, seq=8)], self.e, self.r)
        )

    def test_rascunho_alinhado_ao_perfil(self):
        r = dict(
            objetivo="Checar", decisao=None, plano=dict(atribuicoes=[]), pendencias=["teste pendente"]
        )
        texto = rascunho(
            r, dict(estado="sem medição"), [dict(nome="web", situacao="pendente", nota="NOTA_INTERNA")]
        )
        self.assertTrue(texto.startswith("PR ·"))
        self.assertIn("Como conferir", texto)
        self.assertNotIn("NOTA_INTERNA", texto)
        self.assertIn("teste pendente", texto)


class EntregaFinal(test_fluxo.ProjetoBase):
    def test_painel_distingue_trabalho_revisao_e_recusa(self):
        self.cmd("entrega", "exemplo", "--objetivo", "Conferir o limite")
        self.cmd(
            "plano",
            "exemplo",
            "--frente",
            "web",
            "--responsavel",
            "interface",
            "--missao",
            "Corrigir regra",
            "--criterio",
            "Aceitar limite",
            "--editar",
            "regra.py",
        )
        self.nova("--entrega", "exemplo", "--frente", "web", "--risco", "critica")
        inicial = self.cmd("painel")["painel"][0]
        self.assertEqual(inicial["fase"], "em andamento")
        self.assertEqual(inicial["disponiveis"], ["web"])
        self.cmd("provar", "ex", "--", "python", "-m", "unittest")
        painel = self.cmd("painel", "--rascunho")["painel"][0]
        self.assertEqual(painel["disponiveis"], [])
        self.assertEqual(painel["fase"], "em revisão")
        self.assertIn("revisao pendente", painel["proxima"])
        foto = self.cmd("status", "ex")["revisao"]["sha256"]
        self.assertIn("disco " + foto[:12], painel["rascunho"])
        self.assertIn("alterações locais", painel["rascunho"])
        self.assertEqual(self.cmd("retomar")["plano"]["disponiveis"], [])
        self.cmd(
            "revisao",
            "ex",
            "ajustes",
            "--codigo",
            foto,
            "--fonte",
            "exemplo",
            "--resumo",
            "Revisão fictícia pediu outro teste",
        )
        ajustes = self.cmd("painel")["painel"][0]
        self.assertEqual(ajustes["disponiveis"], ["web"])
        self.assertEqual(ajustes["fase"], "em andamento")
        self.assertEqual(ajustes["validacoes"], [])
        self.cmd(
            "aceite",
            "ex",
            "recusado",
            "--codigo",
            foto,
            "--fonte",
            "exemplo",
            "--resumo",
            "Recusa simulada no teste",
        )
        pausa = self.cmd("painel")["painel"][0]
        self.assertEqual(pausa["disponiveis"], [])
        self.assertEqual(pausa["fase"], "decisão pendente")
        self.assertIn("recusado", pausa["proxima"])

    def test_resultados_vinculados(self):
        self.cmd("entrega", "busca", "--objetivo", "Acelerar a busca")
        self.cmd("plano", "busca", "--pergunta", "Quanto tempo pode levar?")
        painel = self.cmd("painel")["painel"][0]
        self.assertEqual(painel["fase"], "decisão pendente")
        self.cmd("entrega", "busca", "--decisao", "No máximo um segundo")
        args = ["resultado", "busca", "--ambiente", "sintetico", "--fonte", "ensaio local"]
        base = self.cmd(
            *args,
            "--antes",
            "1.4",
            "--amostra",
            "fixa",
            "--indicador",
            "Busca",
            "--unidade",
            "s",
            "--meta",
            "1",
            "--direcao",
            "menor",
        )

        def medir(amostra="fixa", code=0):
            return self.cmd(
                *args, "--amostra", amostra, "--depois", "0,98", "--serie", str(base["serie"]), code=code
            )

        medir(code=1)
        self.nova("--entrega", "busca")
        self.cmd("provar", "ex", "--", "python", "-m", "unittest")
        medir("outra", 1)
        medir()
        final = self.cmd("painel", "busca", "--rascunho")["painel"][0]
        self.assertEqual(final["fase"], "meta atingida")
        self.assertEqual(final["resultado"]["diferenca"], "-0.42")
        self.assertIn("sintetico", final["rascunho"])
        (self.repo / "tela.py").write_text("tela = 'outra'\n")
        self.assertNotIn("atingiu", self.cmd("painel", "busca")["painel"][0]["resultado"])
        self.assertEqual(len(self.cmd("resultado", "busca", "--historico")["medicoes"]), 2)
        self.cmd("entrega", "outra", "--objetivo", "Outra experiência")
        self.assertEqual(len(self.cmd("painel")["opcoes"]), 2)
        self.cmd("painel", "--rascunho", code=1)
        self.assertEqual(len(self.cmd("painel", "--todas")["painel"]), 2)
