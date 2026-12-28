"""Planejamento e distribuição de trabalho com registros locais fictícios."""

import sys
import unittest
from pathlib import Path

import test_fluxo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prova" / "scripts"))
from planejamento import analisar, caminho, duvida  # noqa: E402


def item(editar=(), ler=(), depende=()):
    return dict(missao="Conferir a tela", responsavel="autor", editar=editar, ler=ler, depende=depende)


def dados(plano):
    return dict(
        plano=plano, arquivada=False, pergunta=None, decisao=None, objetivo="Exportar relatórios"
    )


class Planejamento(unittest.TestCase):
    def test_escopo_dos_arquivos(self):
        for entrada in (
            "../fora.py",
            r"C:\teste.py",
            "segredos/regra.py",
            ".env",
            ".git/config.py",
            "/etc/arquivo.py",
            r"\\servidor\pasta\fonte.py",
            "*.py",
            "a//b.py",
            "data/info.md",
        ):
            with self.subTest(entrada=entrada), self.assertRaises(ValueError):
                caminho(entrada)
        self.assertEqual(caminho(r"lib\tela nova.ts"), "lib/tela nova.ts")

    def test_sugestoes_nao_bloqueiam(self):
        self.assertIn("página", duvida("Exportar CSV"))
        self.assertIsNone(duvida("Exportar todas as linhas em CSV"))
        self.assertIn("tempo", duvida("Acelerar a busca"))
        self.assertIsNone(duvida("Acelerar a busca para 1 segundo"))
        self.assertIsNone(duvida("Ajustar os botões"))

    def test_conflito_nao_para_frente_independente(self):
        e = dados(dict(api=item(["doc.md"]), tela=item(["Doc.md"]), manual=item(["outro.md"])))
        r = analisar(e, [])
        self.assertEqual(r["disponiveis"], ["manual"])
        self.assertEqual(r["conflitos"], [dict(frentes=["api", "tela"])])
        self.assertNotIn("doc.md", str(r))
        self.assertIn("doc.md", str(analisar(e, [], True)))
        e["plano"]["tela"] = item(ler=["doc.md"])
        r = analisar(e, [])
        self.assertEqual(r["conflitos"], [])
        self.assertEqual(r["disponiveis"], ["api", "manual"])
        r = analisar(e, [dict(nome="api", pendencias=[])])
        self.assertEqual(r["disponiveis"], ["tela", "manual"])

    def test_ciclo_e_dependencia_indireta(self):
        e = dados(
            dict(
                api=item(depende=["tela"]),
                tela=item(depende=["api"]),
                portal=item(depende=["api"]),
                livre=item(),
            )
        )
        self.assertIn("ciclo", str(analisar(e, [])["pendencias"]))
        self.assertEqual(analisar(e, [])["disponiveis"], ["livre"])
        e["plano"]["api"] = item()
        self.assertEqual(
            analisar(e, [dict(nome="tela", pendencias=[])])["disponiveis"], ["api", "livre"]
        )
        e["pergunta"] = "Quem pode consultar?"
        self.assertEqual(analisar(e, [])["disponiveis"], [])


class FluxoPlano(test_fluxo.ProjetoBase):
    def test_criar_tarefa_do_plano(self):
        self.cmd("entrega", "filtro", "--objetivo", "Mostrar o total")
        plano = [
            "plano",
            "filtro",
            "--frente",
            "api",
            "--missao",
            "Filtrar pedidos",
            "--responsavel",
            "dados",
            "--criterio",
            "Respeitar a página",
        ]
        anterior = self.cmd(*plano)["plano"]
        for op in ([], ["--retirar", "api"], ["--pergunta", "Alterar a página?"]):
            self.cmd("plano", "filtro", *op, "--criterio", "Texto sem frente", code=1)
        self.assertEqual(self.cmd("plano", "filtro")["plano"], anterior)
        nova = ["nova", "api", "--entrega", "filtro", "--do-plano"]
        self.cmd("plano", "filtro", "--pergunta", "Qual página?")
        self.cmd(*nova, code=1)
        self.assertEqual(self.cmd("listar"), [])
        self.cmd("entrega", "filtro", "--decisao", "Página atual")
        self.cmd(*nova)
        tarefa = self.cmd("status", "api")
        self.assertEqual(tarefa["criterios"], ["Respeitar a página"])
        self.assertEqual(tarefa["objetivo"], "Filtrar pedidos")
        self.assertIn(
            "faltam critérios", str(self.cmd(*plano, "--criterio", "Manter a ordem")["pendencias"])
        )

    def test_entre_conversas(self):
        self.cmd("entrega", "catalogo", "--objetivo", "Exportar relatórios")
        plano = self.cmd(
            "plano",
            "catalogo",
            "--frente",
            "dados",
            "--missao",
            "Gerar CSV",
            "--responsavel",
            "backend",
            "--editar",
            "lib/arquivo.py",
        )
        self.assertEqual(plano["plano"]["disponiveis"], ["dados"])
        self.assertIn("página", plano["plano"]["sugestao"])
        self.cmd("plano", "catalogo", "--pergunta", "Qual página devo exportar?")
        self.assertEqual(self.cmd("retomar")["plano"]["disponiveis"], [])
        self.cmd("entrega", "catalogo", "--decisao", "Apenas a página atual")
        self.assertIsNone(self.cmd("retomar")["plano"]["sugestao"])
        self.nova("--entrega", "catalogo", "--frente", "dados")
        self.cmd("provar", "ex", "--", "python", "-m", "unittest")
        self.cmd("retomar", "catalogo", "--exigir")
        self.cmd(
            "plano",
            "catalogo",
            "--frente",
            "tela",
            "--missao",
            "Baixar CSV",
            "--responsavel",
            "web",
            "--ler",
            "lib/arquivo.py",
        )
        report = self.cmd("retomar", "--exigir", code=2)
        self.assertEqual(report["plano"]["disponiveis"], ["tela"])
        self.cmd("plano", "catalogo", "--retirar", "tela")
        self.cmd("retomar", "--exigir")
