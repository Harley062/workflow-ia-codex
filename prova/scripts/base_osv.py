"""Distribuição fixa do OSV-Scanner e cópias locais dos alertas públicos por ecossistema."""

import hashlib
import http.client
import json
import os
import platform
import re
import stat
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urljoin, urlsplit

VERSAO = "2.8.1"
VALIDADE = 24 * 60 * 60
ECOSSISTEMAS = frozenset("PyPI npm Go Maven Packagist crates.io RubyGems NuGet Pub".split())
_RELEASE = f"https://github.com/google/osv-scanner/releases/download/v{VERSAO}/"
_BUCKET = "https://storage.googleapis.com/osv-vulnerabilities/"
# Conferidos com osv-scanner_SHA256SUMS e os digests da publicação oficial v2.8.1.
_SHA = {
    "osv-scanner_darwin_amd64": "a4c9f489224ef5e0696fb7bb4d85bacdf24b668107af0c072f91298d68662c45",
    "osv-scanner_darwin_arm64": "93c32a5854767fe0d99a5065ee082d9d9f62a20499b3dae2d0d7d21e62d84fe5",
    "osv-scanner_linux_amd64": "57f5f728d1d2e5fe74c38e9e900d3ce707316b206360cfc3a798eb997d183b1f",
    "osv-scanner_linux_arm64": "883a9bd165b837e92a745ec87d7a307d663420009f553d1a78415a399a7d63fc",
    "osv-scanner_windows_amd64.exe": "aa70d283726977941ff7a0f227601f763b359b68d81f24e8514e7fe7b90809af",
    "osv-scanner_windows_arm64.exe": "b69ad6146847a06e01047dd1f67512745fd725289b67394235608943f6a087d9",
}
_MIB = 1024 * 1024
_MAX_EXE = 100 * _MIB
_MAX_ZIP = 512 * _MIB
_ETAG = re.compile(r'"[a-fA-F0-9]{32}"')


class ErroOSV(ValueError):
    """Falha na preparação. Nunca apresentar o endereço ou a resposta do servidor."""


def _nome():
    sistema = platform.system().lower()
    arq = platform.machine().lower()
    arq = {"x86_64": "amd64", "aarch64": "arm64"}.get(arq, arq)
    nome = f"osv-scanner_{sistema}_{arq}" + (".exe" if sistema == "windows" else "")
    if nome not in _SHA:
        raise ErroOSV("Não há distribuição aprovada do OSV-Scanner para esta plataforma.")
    return nome


def _info(caminho, pasta=False):
    try:
        meta = caminho.lstat()
    except FileNotFoundError:
        return None
    if (
        stat.S_ISLNK(meta.st_mode)
        or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (
            not stat.S_ISDIR(meta.st_mode)
            if pasta
            else not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1
        )
    ):
        raise ErroOSV("Caminho de cache vinculado ou inválido. Confira as permissões locais.")
    return meta


def _diretorio(destino, offline):
    for atual in [*reversed(destino.parents), destino]:
        if not _info(atual, pasta=True):
            if offline:
                raise ErroOSV("Cache OSV ausente. Atualize as bases com acesso à rede.")
            atual.mkdir(mode=0o700, exist_ok=True)
            _info(atual, pasta=True)


def _hash(caminho, limite):
    meta = _info(caminho)
    if not meta or not 0 < meta.st_size <= limite:
        return None
    sha = hashlib.sha256()
    with caminho.open("rb") as f:
        if not os.path.samestat(meta, os.fstat(f.fileno())):
            raise ErroOSV("Cache OSV alterado durante a leitura.")
        total = 0
        while bloco := f.read(_MIB):
            total += len(bloco)
            if total > meta.st_size:
                return None
            sha.update(bloco)
    return sha.hexdigest() if total == meta.st_size else None


def _baixar(url, destino, limite, etag=None):
    # Nenhum proxy, cookie, credencial de ambiente ou redirecionamento implícito.
    # O bucket é acessado diretamente. Só os artefatos oficiais do GitHub redirecionam.
    origem = url
    fim = time.monotonic() + 240
    cabecalhos = {"User-Agent": "osv-publico/1"}
    if etag and _ETAG.fullmatch(etag):
        cabecalhos["If-None-Match"] = etag
    for _ in range(4):
        alvo = urlsplit(url)
        if alvo.scheme != "https" or not (
            (origem.startswith(_BUCKET) and url == origem and alvo.netloc == "storage.googleapis.com")
            or (
                origem.startswith(_RELEASE)
                and alvo.netloc
                in {
                    "github.com",
                    "release-assets.githubusercontent.com",
                    "objects.githubusercontent.com",
                }
            )
        ):
            raise ErroOSV("O destino do download OSV não é permitido.")
        cliente = http.client.HTTPSConnection(alvo.netloc, timeout=30)
        try:
            cliente.request(
                "GET", alvo.path + ("?" + alvo.query if alvo.query else ""), headers=cabecalhos
            )
            r = cliente.getresponse()
            if r.status in {301, 302, 303, 307, 308} and r.getheader("Location"):
                url = urljoin(url, r.getheader("Location"))
                continue
            if r.status == 304 and "If-None-Match" in cabecalhos:
                return None
            if r.status != 200:
                raise ErroOSV("Servidor OSV indisponível. Tente atualizar novamente.")
            tamanho = int(r.getheader("Content-Length", "0"))
            if not 0 < tamanho <= limite:
                raise ErroOSV("Tamanho do download OSV fora do limite.")
            total = 0
            with destino.open("xb") as f:
                while bloco := r.read1(_MIB):
                    total += len(bloco)
                    if total > tamanho or time.monotonic() > fim:
                        raise ErroOSV("Limite de tempo ou tamanho do download OSV excedido.")
                    f.write(bloco)
            if total != tamanho:
                raise ErroOSV("Download OSV incompleto. Tente atualizar novamente.")
            marca = r.getheader("ETag", "")
            return marca if _ETAG.fullmatch(marca) else ""
        finally:
            cliente.close()
    raise ErroOSV("Redirecionamentos demais ao baixar o OSV-Scanner.")


def _validar_zip(caminho):
    # Sem extração. Validar uma entrada por vez, inclusive em ZIP64.
    with zipfile.ZipFile(caminho) as arquivo:
        entradas = arquivo.infolist()
        if not 0 < len(entradas) <= 500_000:
            raise ErroOSV("Quantidade inválida de alertas na base OSV.")
        total = 0
        for item in entradas:
            total += item.file_size
            if (
                not re.fullmatch(r"[\w.:-]{1,240}\.json", item.filename)
                or item.orig_filename != item.filename
                or stat.S_ISLNK(item.external_attr >> 16)
                or item.flag_bits & 1
                or item.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                or not 0 < item.file_size <= 32 * _MIB
                or total > 2048 * _MIB
            ):
                raise ErroOSV("Estrutura inválida no arquivo de alertas OSV.")
            registro = json.loads(arquivo.read(item))
            if (
                not isinstance(registro, dict)
                or not isinstance(registro.get("id"), str)
                or not registro["id"]
            ):
                raise ErroOSV("Registro inválido na base de alertas OSV.")


def _scanner(cache, offline):
    nome = _nome()
    exe = cache / ("v" + VERSAO) / nome
    _diretorio(exe.parent, offline)
    if _hash(exe, _MAX_EXE) != _SHA[nome]:
        if offline:
            raise ErroOSV("OSV-Scanner ausente ou corrompido. Atualize com acesso à rede.")
        with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
            novo = Path(tmp) / nome
            _baixar(_RELEASE + nome, novo, _MAX_EXE)
            if _hash(novo, _MAX_EXE) != _SHA[nome]:
                raise ErroOSV("SHA-256 divergente. OSV-Scanner recusado.")
            novo.chmod(0o700)
            _info(exe)
            novo.replace(exe)
    return exe


def _registro(recibo, arquivo, eco):
    meta = _info(recibo)
    _info(arquivo)
    if meta and 0 < meta.st_size <= 2048:
        try:
            dados = json.loads(recibo.read_bytes())
        except ValueError:
            return None
        if (
            isinstance(dados, dict)
            and dados.get("ecossistema") == eco
            and type(dados.get("consulta")) is int
            and 0 < dados["consulta"] <= int(time.time())
            and isinstance(dados.get("sha256"), str)
            and isinstance(dados.get("etag"), str)
            and dados["sha256"] == _hash(arquivo, _MAX_ZIP)
        ):
            return dados
    return None


def _base(cache, eco, offline, atualizar):
    pasta = cache / "osv-scalibr" / eco
    _diretorio(pasta, offline)
    arquivo = pasta / "all.zip"
    recibo = pasta / "all.json"
    anterior = _registro(recibo, arquivo, eco)
    if anterior and not atualizar and anterior["consulta"] + VALIDADE > time.time():
        return anterior["consulta"] + VALIDADE
    if offline:
        raise ErroOSV(f"Base {eco} ausente, vencida ou corrompida. Atualize com acesso à rede.")
    with tempfile.TemporaryDirectory(dir=pasta) as tmp:
        novo = Path(tmp) / "all.zip"
        controle = Path(tmp) / "all.json"
        etag = _baixar(_BUCKET + eco + "/all.zip", novo, _MAX_ZIP, anterior and anterior["etag"])
        if etag is None:
            if not anterior or anterior["sha256"] != _hash(arquivo, _MAX_ZIP):
                raise ErroOSV("O cache OSV mudou durante a revalidação.")
            dados = anterior
        else:
            _validar_zip(novo)
            sha = _hash(novo, _MAX_ZIP)
            if not sha:
                raise ErroOSV("A base OSV mudou durante a leitura.")
            dados = dict(ecossistema=eco, etag=etag, sha256=sha)
        dados["consulta"] = int(time.time())
        controle.write_bytes(json.dumps(dados, sort_keys=True).encode())
        _info(recibo)
        # Grave os dois temporários antes de publicar. Se houver uma interrupção
        # entre as trocas, a divergência do hash invalida o par na próxima leitura.
        if etag is not None:
            _info(arquivo)
            novo.replace(arquivo)
        controle.replace(recibo)
        return dados["consulta"] + VALIDADE


def preparar(
    ecossistemas: set[str],
    *,
    offline=False,
    atualizar=False,
    cache: Path | None = None,
    projeto: Path | None = None,
) -> tuple[Path, Path, int]:
    """Retorna executável verificado, pasta de dados e primeira expiração UTC (Unix)."""
    if offline and atualizar:
        raise ErroOSV("Escolha entre o modo offline e a atualização.")
    if not ecossistemas or not ECOSSISTEMAS.issuperset(ecossistemas):
        raise ErroOSV("Indique ecossistemas OSV suportados.")
    try:
        raiz = (cache if cache is not None else Path.home() / ".cache" / "osv-publico").absolute()
        if ".." in raiz.parts or raiz.drive.startswith("\\\\"):
            raise ErroOSV("Use uma pasta de cache OSV local.")
        if projeto and (
            raiz.is_relative_to(projeto.resolve()) or projeto.resolve().is_relative_to(raiz)
        ):
            raise ErroOSV("Mantenha o cache OSV fora do projeto.")
        exe = _scanner(raiz, offline)
        validade = min(_base(raiz, eco, offline, atualizar) for eco in sorted(ecossistemas))
        if validade <= time.time():
            raise ErroOSV("A base OSV expirou durante a preparação. Atualize novamente.")
        return exe, raiz, validade
    except ErroOSV:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, RuntimeError):
        raise ErroOSV("Base OSV inválida ou incompleta. Confira a atualização.") from None
    except (OSError, http.client.HTTPException):
        raise ErroOSV("Não foi possível preparar o OSV. Confira a rede e o cache local.") from None
