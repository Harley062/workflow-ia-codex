"""Respostas HTTPS sintéticas. Estes testes não consultam a rede nem executam binários."""

import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "prova" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import base_osv as osv  # noqa: E402


def pacote(arquivo="OSV-TESTE-1.json", conteudo=b'{"id":"OSV-TESTE-1"}'):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
        if arquivo:
            z.writestr(arquivo, conteudo)
    return stream.getvalue()


class Resposta(io.BytesIO):
    def __init__(self, dados=b"", status=200, **headers):
        super().__init__(dados)
        self.status = status
        self.headers = {"Content-Length": str(len(dados)), **headers}

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class CacheOSV(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="cache público ")
        self.addCleanup(pasta.cleanup)
        self.cache = Path(pasta.name) / "bases"
        self.repo = self.cache.parent / "projeto exclusivo"
        self.repo.mkdir()
        self.item = self.cache / "osv-scalibr" / "PyPI" / "all.zip"
        self.meta = self.item.with_suffix(".json")
        self.exe = b"BINARY_FOR_TESTS"
        self.nome = "osv-scanner_windows_amd64.exe"
        self.binario = self.cache / ("v" + osv.VERSAO) / self.nome
        self.etag = '"' + "a" * 32 + '"'
        self.rede = self.substituir(osv.http.client, "HTTPSConnection")
        self.hora = self.substituir(osv.time, "time", return_value=1_800_000_000)
        self.substituir(osv.platform, "system", return_value="Windows")
        self.substituir(osv.platform, "machine", return_value="AMD64")
        original = patch.dict(osv._SHA, {self.nome: hashlib.sha256(self.exe).hexdigest()})
        original.start()
        self.addCleanup(original.stop)

    def substituir(self, origem, campo, **kw):
        troca = patch.object(origem, campo, **kw)
        self.addCleanup(troca.stop)
        return troca.start()

    def fila(self, *respostas):
        self.conexoes = []
        for resposta in respostas:
            conexao = Mock()
            if isinstance(resposta, Exception):
                conexao.getresponse.side_effect = resposta
            else:
                conexao.getresponse.return_value = resposta
            self.conexoes.append(conexao)
        self.rede.reset_mock()
        self.rede.side_effect = list(self.conexoes)

    def preparar(self, ecos=None, **kwargs):
        return osv.preparar(
            ecos if ecos is not None else {"PyPI"}, cache=self.cache, projeto=self.repo, **kwargs
        )

    def popular(self):
        self.fila(Resposta(self.exe), Resposta(pacote(), ETag=self.etag))
        return self.preparar()

    def test_enderecos_publicos_sem_dados_do_projeto(self):
        self.fila(
            Resposta(status=302, Location="https://release-assets.githubusercontent.com/binario"),
            Resposta(self.exe),
            Resposta(pacote()),
            Resposta(pacote()),
        )
        exe, base, fim = self.preparar({"PyPI", "npm"})
        self.assertEqual(exe, self.binario)
        self.assertEqual(base, self.cache)
        self.assertEqual(fim, self.hora.return_value + 86400)
        self.assertEqual(exe.read_bytes(), self.exe)
        self.assertEqual(len(self.rede.call_args_list), 4)
        for i, (host, caminho) in enumerate(
            [
                ("github.com", "/google/osv-scanner/releases/download/v" + osv.VERSAO + "/" + self.nome),
                ("release-assets.githubusercontent.com", "/binario"),
                ("storage.googleapis.com", "/osv-vulnerabilities/PyPI/all.zip"),
                ("storage.googleapis.com", "/osv-vulnerabilities/npm/all.zip"),
            ]
        ):
            self.assertEqual(self.rede.call_args_list[i].args, (host,))
            self.assertGreater(self.rede.call_args_list[i].kwargs["timeout"], 0)
            requisicao = self.conexoes[i].request.call_args
            self.assertEqual(requisicao.args, ("GET", caminho))
            self.assertEqual(set(requisicao.kwargs["headers"]), {"User-Agent"})
            self.conexoes[i].close.assert_called_once()
        self.assertNotIn("projeto", self.meta.read_text())
        self.assertFalse(list(self.repo.iterdir()))

    def test_offline_preserva_validade_e_nunca_busca(self):
        self.fila()
        with self.assertRaises(osv.ErroOSV):
            self.preparar(offline=True)
        self.assertFalse(self.cache.exists())
        esperado = self.popular()
        self.fila()
        self.hora.return_value += 3600
        self.assertEqual(self.preparar(offline=True), esperado)
        self.assertEqual(self.preparar(), esperado)
        self.hora.return_value = esperado[2]
        with self.assertRaises(osv.ErroOSV):
            self.preparar(offline=True)
        self.rede.assert_not_called()

    def test_atualizacao_condicional_e_primeira_expiracao(self):
        consulta = self.popular()
        dados = self.item.read_bytes()
        self.hora.return_value += 1
        self.fila(Resposta(pacote()))
        self.assertEqual(self.preparar({"PyPI", "npm"}), consulta)
        self.hora.return_value += 1
        self.fila(Resposta(status=304))
        _, _, fim = self.preparar(atualizar=True)
        self.assertEqual(
            self.conexoes[0].request.call_args.kwargs["headers"]["If-None-Match"], self.etag
        )
        self.assertEqual(fim, consulta[2] + 2)
        self.assertEqual(dados, self.item.read_bytes())
        self.fila()
        self.assertEqual(self.preparar({"PyPI", "npm"}, offline=True)[2], fim - 1)

    def test_erro_de_gravacao_preserva_arquivos_anteriores(self):
        self.popular()
        antes = self.item.read_bytes(), self.meta.read_bytes()
        self.fila(Resposta(pacote(conteudo=b'{"id":"OUTRO"}')))
        with (
            patch.object(Path, "write_bytes", side_effect=OSError("espaco")),
            self.assertRaises(osv.ErroOSV),
        ):
            self.preparar(atualizar=True)
        self.assertEqual(antes, (self.item.read_bytes(), self.meta.read_bytes()))

    def test_lentidao_nao_atualiza_validade(self):
        self.popular()
        antes = self.meta.read_bytes()
        self.fila(Resposta(pacote()))
        with patch.object(osv.time, "monotonic", side_effect=[100, 400]), self.assertRaises(osv.ErroOSV):
            self.preparar(atualizar=True)
        self.assertEqual(antes, self.meta.read_bytes())

    def test_cache_corrompido_exige_nova_copia(self):
        self.popular()
        self.item.write_bytes(b"rompido")
        self.fila()
        with self.assertRaises(osv.ErroOSV):
            self.preparar(offline=True)
        self.rede.assert_not_called()
        self.fila(Resposta(status=304))
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.assertNotIn("If-None-Match", self.conexoes[0].request.call_args.kwargs["headers"])
        self.fila(Resposta(pacote()))
        self.preparar()
        self.binario.write_bytes(b"alterado")
        with self.assertRaises(osv.ErroOSV):
            self.preparar(offline=True)
        self.fila(Resposta(self.exe))
        self.preparar()
        self.assertEqual(self.binario.read_bytes(), self.exe)

    def test_bases_invalidas_preservam_versao_integra(self):
        self.popular()
        antes = self.item.read_bytes(), self.meta.read_bytes()
        link = zipfile.ZipInfo("atalho.json")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for dados in (
            b"incompleto",
            pacote(None),
            pacote("../fora.json"),
            pacote("script.exe"),
            pacote(link),
            pacote(conteudo=b"[]"),
            pacote(conteudo=b"{}"),
            pacote(conteudo=b"erro"),
        ):
            self.fila(Resposta(dados))
            with self.assertRaises(osv.ErroOSV):
                self.preparar(atualizar=True)
            self.assertEqual(antes, (self.item.read_bytes(), self.meta.read_bytes()))
        self.assertFalse((self.item.parent.parent / "fora.json").exists())

    def test_recibo_invalido_ou_data_futura(self):
        self.popular()
        original = json.loads(self.meta.read_bytes())
        self.fila()
        for dados in (
            b"{",
            b"[]",
            b"z" * 3000,
            json.dumps(dict(original, ecossistema="npm")).encode(),
            json.dumps(dict(original, consulta=self.hora.return_value + 1)).encode(),
        ):
            self.meta.write_bytes(dados)
            with self.assertRaises(osv.ErroOSV):
                self.preparar(offline=True)
        self.rede.assert_not_called()

    def test_interrupcao_sem_dados_externos_ou_substituicao(self):
        _, _, fim = self.popular()
        antes = self.item.read_bytes(), self.meta.read_bytes()
        self.hora.return_value = fim
        for resposta in (
            TimeoutError("CONTEUDO_EXTERNO"),
            Resposta(status=500),
            Resposta(pacote(), **{"Content-Length": str(osv._MAX_ZIP + 1)}),
            Resposta(pacote(), **{"Content-Length": str(len(pacote()) + 1000)}),
            Resposta(status=302, Location="https://github.com/CONTEUDO_EXTERNO"),
        ):
            self.fila(resposta)
            with self.assertRaises(osv.ErroOSV) as erro:
                self.preparar()
            self.assertNotIn("CONTEUDO_EXTERNO", str(erro.exception))
            self.assertNotIn(str(self.cache), str(erro.exception))
            self.assertEqual(antes, (self.item.read_bytes(), self.meta.read_bytes()))

    def test_recusa_de_redirecionamentos_e_de_binario_adulterado(self):
        for host in (
            "http://github.com",
            "https://github.com.example.invalid",
            "https://outro@github.com",
            "//storage.googleapis.com",
        ):
            self.fila(Resposta(status=302, Location=host + "/destino"))
            with self.assertRaises(osv.ErroOSV):
                self.preparar()
            self.assertEqual(self.rede.call_count, 1)
        self.fila(*(Resposta(status=302, Location="/ciclo") for _ in range(4)))
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.fila(Resposta(b"nao instalar"))
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.assertFalse(self.binario.exists())

    def test_sem_rede_em_escopo_invalido(self):
        self.fila()
        for eco in (set(), {"../PyPI"}, {"Outro"}, {"npm", "PyPI/externo"}):
            with self.assertRaises(osv.ErroOSV):
                self.preparar(eco)
        with self.assertRaises(osv.ErroOSV):
            self.preparar(atualizar=True, offline=True)
        with self.assertRaises(osv.ErroOSV):
            osv.preparar({"npm"}, cache=self.repo / "cache", projeto=self.repo)
        self.assertFalse(list(self.repo.iterdir()))
        self.substituir(osv.platform, "machine", return_value="plataforma-nao-suportada")
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.rede.assert_not_called()

    def test_rejeita_arquivo_com_vinculo_fisico(self):
        self.popular()
        self.fila()
        externo = self.cache.parent / "atalho"
        externo.hardlink_to(self.item)
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.rede.assert_not_called()

    def test_rejeita_juncao_para_pasta_externa(self):
        destino = self.cache.parent / "destino"
        destino.mkdir()
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(destino), str(self.cache))
        else:
            self.cache.symlink_to(destino, target_is_directory=True)
        self.fila()
        with self.assertRaises(osv.ErroOSV):
            self.preparar()
        self.rede.assert_not_called()
        self.assertFalse(list(destino.iterdir()))
