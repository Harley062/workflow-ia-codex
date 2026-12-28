"""Continuidade em processos independentes, com Git e diário temporários."""

import json
from contextlib import contextmanager

import test_fluxo


class Entregas(test_fluxo.ProjetoBase):
    def setUp(self):
        super().setUp()
        self.git("config", "user.name", "Exemplo")
        self.git("config", "user.email", "exemplo@example.invalid")
        self.commit()
        self.cmd("entrega", "pedido", "--objetivo", "Conferir os pedidos selecionados")

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Exemplo local")

    @contextmanager
    def pasta(self, nome, criar=True):
        anterior = self.repo
        destino = self.home / ("pasta de " + nome)
        if criar:
            self.git("worktree", "add", "-q", "-b", nome, str(destino), "main")
        self.repo = destino
        try:
            yield destino
        finally:
            self.repo = anterior

    def verificar(self):
        self.cmd("provar", "ex", "--", "python", "-m", "unittest")

    def test_vinculo_anterior_e_arquivamento(self):
        self.nova()
        self.cmd("nota", "ex", "--resumo", "Conferir o total")
        self.cmd("vincular", "ex", "--entrega", "pedido", "--frente", "api")
        report = self.cmd("retomar")
        self.assertEqual(report["frentes"][0]["nota"], "Conferir o total")
        self.assertEqual(report["frentes"][0]["nome"], "api")
        self.assertTrue(report["frentes"][0]["atual"])
        self.cmd("entrega", "outra", "--objetivo", "Outra alteração")
        opcoes = self.cmd("retomar")
        self.assertEqual({e["id"] for e in opcoes["entregas"]}, {"pedido", "outra"})
        self.assertNotIn("frentes", opcoes)
        self.cmd("entrega", "pedido", "--arquivar")
        self.assertEqual(self.cmd("retomar")["entrega"], "outra")
        self.cmd("retomar", "pedido", "--exigir", code=2)
        self.cmd("entrega", "pedido", "--decisao", "Guardar esta decisão", code=1)
        self.cmd("entrega", "pedido", "--reabrir")
        self.assertEqual(len(self.cmd("retomar", "pedido")["frentes"]), 1)

    def test_escopo_concorrente_e_vinculo_atomico(self):
        self.nova("--entrega", "pedido", "--frente", "api")
        self.cmd("vincular", "ex", "--entrega", "pedido", "--frente", "repetida", code=1)
        with self.pasta("tela"):
            self.nova("--entrega", "pedido", "--frente", "api", code=1)
            self.assertEqual(self.cmd("listar"), [])
            self.nova("--entrega", "pedido", "--frente", "tela")
            self.cmd("nota", "ex", "--resumo", "Continuar na tela")
        report = self.cmd("retomar", "pedido")
        self.assertEqual([f["nome"] for f in report["frentes"]], ["api", "tela"])
        self.assertIsNone(report["frentes"][0]["nota"])
        self.assertEqual(report["frentes"][1]["nota"], "Continuar na tela")
        self.assertNotIn(str(self.home), json.dumps(report, ensure_ascii=False))
        self.assertNotIn("pasta de tela", json.dumps(report))
        self.cmd("entrega", "pedido", "--retirar", "tela")
        self.assertEqual(len(self.cmd("retomar")["frentes"]), 1)
        with self.pasta("tela", criar=False):
            self.assertEqual(self.cmd("status", "ex")["nota"], "Continuar na tela")

    def test_tres_frentes_e_nova_revisao(self):
        self.cmd("entrega", "pedido", "--decisao", "Considerar todos os filtrados")
        for frente in ("api", "tela"):
            with self.pasta(frente):
                self.nova("--entrega", "pedido", "--frente", frente)
                (self.repo / (frente + ".py")).write_text("itens = [1, 2]\n")
                self.commit()
                self.verificar()
        parcial = self.cmd("retomar", "--exigir", code=2)
        self.assertIn("integra", parcial["proxima"].lower())
        self.assertTrue(all(not f["pendencias"] for f in parcial["frentes"]))
        self.nova("--entrega", "pedido", "--integracao")
        self.verificar()
        incompleta = self.cmd("retomar", "--exigir", code=2)
        self.assertTrue(any("incorpor" in x for x in incompleta["pendencias"]))
        for nome in ("api", "tela"):
            self.git("merge", "--no-edit", nome)
        (self.repo / "test_juntas.py").write_text(
            "import unittest, api, tela\nclass Tela(unittest.TestCase):\n"
            "    def test_total(self): self.assertEqual(api.itens, tela.itens)\n"
        )
        self.commit()
        self.verificar()
        final = self.cmd("retomar", "pedido", "--exigir")
        self.assertEqual(final["decisao"], "Considerar todos os filtrados")
        self.assertEqual(final["pendencias"], [])
        self.assertTrue(final["integracao"]["atual"])
        with self.pasta("api", criar=False):
            (self.repo / "api.py").write_text("itens = [1, 2, 3]\n")
            self.commit()
        alterado = self.cmd("retomar", "--exigir", code=2)
        self.assertIn("outra revisão", str(alterado["frentes"][0]["pendencias"]))
        self.assertFalse(alterado["frentes"][1]["pendencias"])
        self.assertTrue(alterado["integracao"]["pendencias"])

    def test_frente_indisponivel_ou_em_outra_branch(self):
        with self.pasta("api") as destino:
            self.nova("--entrega", "pedido")
            self.git("switch", "-c", "diferente")
        report = self.cmd("retomar", "--exigir", code=2)
        self.assertEqual(report["frentes"][0]["situacao"], "indisponível")
        self.git("worktree", "remove", str(destino))
        self.assertEqual(self.cmd("retomar")["frentes"][0]["situacao"], "indisponível")

    def test_mudanca_de_decisao_e_indice(self):
        self.nova("--entrega", "pedido")
        self.verificar()
        self.cmd("retomar", "--exigir")
        self.cmd("entrega", "pedido", "--decisao", "Considerar apenas os ativos")
        self.assertIn("decisão", self.cmd("retomar", "--exigir", code=2)["proxima"])
        self.verificar()
        self.cmd("retomar", "--exigir")
        arquivo = self.repo / "regra.py"
        anterior = arquivo.read_bytes()
        arquivo.write_text("def aceita(q, n): return False\n")
        self.git("add", "regra.py")
        arquivo.write_bytes(anterior)
        self.verificar()
        report = self.cmd("retomar", "--exigir", code=2)
        self.assertIn("índice", report["proxima"])
        self.assertIn("disco", report["proxima"])

    def test_decisao_nova_nao_herda_parecer_uso_ou_aceite(self):
        self.nova("--entrega", "pedido", "--risco", "critica", "--uso")
        self.verificar()
        codigo = self.cmd("status", "ex")["revisao"]["sha256"]
        for tipo, resultado in (("revisao", "aprovada"), ("uso", "validado"), ("aceite", "aceito")):
            self.cmd(
                tipo,
                "ex",
                resultado,
                "--codigo",
                codigo,
                "--fonte",
                "cenario de teste",
                "--resumo",
                "Exemplo fictício da regra inicial",
            )
        self.cmd("retomar", "--exigir")
        self.cmd("entrega", "pedido", "--decisao", "Considerar apenas os ativos")
        self.verificar()
        f = self.cmd("retomar", "--exigir", code=2)["frentes"][0]
        self.assertEqual(f["aceite"], "desatualizada")
        self.assertEqual(f["etapas"]["teste/principal"], "passou")
        for campo in ("revisao", "uso", "aceite"):
            self.assertEqual(f["etapas"][campo], "desatualizada")
        self.assertEqual(self.cmd("status", "ex")["aceite"], "aceito")
        for tipo, resultado in (("revisao", "aprovada"), ("uso", "validado")):
            self.cmd(
                tipo,
                "ex",
                resultado,
                "--codigo",
                codigo,
                "--fonte",
                "cenario de teste",
                "--resumo",
                "Exemplo fictício da decisão atual",
            )
        atual = self.cmd("retomar", "--exigir")["frentes"][0]
        self.assertEqual(atual["aceite"], "desatualizada")
        self.cmd("entrega", "pedido", "--decisao", "Mostrar o total na tela")
        (self.repo / "tela.py").write_text("total = 2\n")
        self.verificar()
        codigo = self.cmd("status", "ex")["revisao"]["sha256"]
        parecer = ["--codigo", codigo, "--fonte", "exemplo", "--resumo", "Cenário de teste"]
        self.cmd("revisao", "ex", "aprovada", *parecer)
        self.cmd("uso", "ex", "validado", *parecer)
        self.assertEqual(self.cmd("retomar", "--exigir")["frentes"][0]["aceite"], "desatualizada")
        self.cmd("aceite", "ex", "recusado", *parecer)
        recusada = self.cmd("retomar", "--exigir", code=2)["frentes"][0]
        self.assertEqual(recusada["aceite"], "recusado")

    def test_validacao_e_isolamento(self):
        self.cmd("entrega", "pedido", "--decisao", "senha: exemplo", code=2)
        self.cmd("entrega", "pedido", "--decisao", "Dois\nparágrafos", code=2)
        self.cmd("entrega", "pedido", "--decisao", "Apenas ativos")
        self.nova("--entrega", "ausente", code=1)
        self.assertEqual(self.cmd("listar"), [])
        self.git("remote", "set-url", "origin", "https://example.invalid/outro")
        outro = self.cmd("retomar")
        self.assertEqual(outro["entregas"], [])
        self.assertNotIn("Apenas ativos", str(outro))
