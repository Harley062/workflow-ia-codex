"""Mapeamento estático com arquivos sintéticos. Nenhum módulo do exemplo é executado."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_fluxo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prova" / "scripts"))
import impacto  # noqa: E402


class Mapa(unittest.TestCase):
    def test_caminho_python_dinamico_apenas_se_unico(self):
        arquivos = {"app/lib/regra.py", "tests/test_tela.py"}

        def consultar():
            return set(
                impacto.referencias(
                    "tests/test_tela.py",
                    "from regra import aceita",
                    arquivos,
                    impacto.indice_python(arquivos),
                )
            )

        self.assertEqual(consultar(), {"app/lib/regra.py"})
        arquivos.add("outro/regra.py")
        self.assertFalse(consultar())

    def test_ciclo(self):
        self.assertEqual(impacto.propagar({"a": {"b"}, "b": {"a", "c"}}, {"a"}), {"b", "c"})

    def test_resolver_por_linguagem(self):
        for usuario, fonte, origem in [
            ("src/modulo/uso.py", "from . import *", "src/modulo/__init__.py"),
            ("lib/uso.mts", 'import "./modelo.mjs"', "lib/modelo.mts"),
            ("lib/uso.cts", 'import "./modelo.cjs"', "lib/modelo.cts"),
            ("src/pacote/tela.py", "from . import regra", "src/pacote/regra.py"),
            ("botao.py", "from pacote.util import total", "src/pacote/util.py"),
            ("src/modulo/index.ts", "export * from '../dados'", "src/dados/index.tsx"),
            ("src/painel.ts", "import('./dados.js')", "src/dados.ts"),
            ("src/tela.jsx", "const x = require('./regra')", "src/regra.js"),
            ("src/tela.dart", "import 'regra.dart';", "src/regra.dart"),
            ("tela.php", "require_once __DIR__ . '/regra.php';", "regra.php"),
            ("app/uso.rb", "require_relative 'lib/regra'", "app/lib/regra.rb"),
        ]:
            with self.subTest(usuario=usuario):
                self.assertIn(origem, set(impacto.referencias(usuario, fonte, {usuario, origem})))

    def test_sem_leitura_de_privados_e_limite(self):
        repo = SimpleNamespace(
            root=Path("."),
            paths=lambda: ["tela.js", "data/real.py", "credentials.py", "enorme.js", "vinculo.ts"],
        )
        with (
            patch.object(
                impacto, "local", return_value=SimpleNamespace(st_size=impacto.MAX_UNIDADE + 1)
            ),
            patch.object(impacto, "ler_fonte") as leitura,
        ):
            r = impacto.mapear(repo, {"tela.js"})
            leitura.assert_not_called()
        self.assertEqual(r["fora_da_leitura"], 3)
        self.assertEqual(r["outros_caminhos"], 2)
        self.assertTrue(r["observacoes"])
        self.assertNotIn("real.py", str(r))

    def test_cobertura_parcial(self):
        repo = SimpleNamespace(root=Path("."), paths=lambda: ["regra.py", "tela.ts", "ciclo.py"])
        with (
            patch.object(impacto, "local", return_value=SimpleNamespace(st_size=1)),
            patch.object(
                impacto,
                "ler_fonte",
                side_effect=[(None, b"if *:"), OSError("caminho privado"), (None, b"pass")],
            ),
        ):
            r = impacto.mapear(repo, set(), mapa=True)
        self.assertEqual(r["fora_da_leitura"], 2)
        self.assertNotIn("privado", str(r))


class Impacto(test_fluxo.ProjetoBase):
    def test_consumidores_e_plano(self):
        (self.repo / "pedido.py").write_text(
            "from regra import aceita\nraise RuntimeError('nao importar')\n"
        )
        (self.repo / "test_tela.py").write_text("import pedido\n")
        (self.repo / "dados.ts").write_text("export const total = 1\n")
        (self.repo / "painel.ts").write_text("import {total} from './dados'\n")
        (self.repo / "painel.spec.ts").write_text("import './painel'\n")
        publico = self.cmd("impacto", "--arquivo", "regra.py")
        self.assertNotIn("regra.py", str(publico))
        self.assertNotIn("test_tela.py", str(publico))
        self.assertGreaterEqual(publico["indiretos"], 1)
        self.assertGreaterEqual(publico["testes_sugeridos"], 2)
        self.cmd("entrega", "lista", "--objetivo", "Conferir o painel")
        self.cmd(
            "plano",
            "lista",
            "--frente",
            "api",
            "--missao",
            "Gerar total",
            "--responsavel",
            "backend",
            "--editar",
            "dados.ts",
        )
        dados = self.cmd("impacto", "--entrega", "lista", "--locais")
        self.assertEqual(dados["locais"]["diretos"], ["painel.ts"])
        self.assertEqual(dados["locais"]["testes"], ["painel.spec.ts"])
        self.assertIn("linguagens", self.cmd("impacto", "--mapa"))
        self.nova()
        self.assertGreater(self.cmd("impacto", "--tarefa", "ex")["alvos"], 0)
        self.cmd("impacto", "--arquivo", "../invalido.py", code=2)
        self.cmd("impacto", "--arquivo", ".env", code=2)
