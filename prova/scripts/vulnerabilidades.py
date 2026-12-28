"""Consulta defensiva de versões, sem revelar o inventário aos serviços externos."""

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from base_osv import VERSAO, ErroOSV, preparar
from contexto import Projeto, resumo
from inventario import inventario, normalizar_pypi
from sinais import credencial

MOTOR = f"OSV-Scanner {VERSAO}"
LIMITE_SAIDA = 48 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{1,99}")
VERSAO_PACOTE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._+!-]{0,119}")


def executar(exe, pasta, args, env):
    # Apenas um processo fixo, sem shell, plugins de projeto ou arquivo de log.
    with subprocess.Popen(
        [str(exe), *args],
        cwd=pasta,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        shell=False,
    ) as proc:
        timer = threading.Timer(180, proc.kill)
        timer.start()
        try:
            data = proc.stdout.read(LIMITE_SAIDA + 1)
            if len(data) > LIMITE_SAIDA:
                raise ErroOSV("Resultado OSV acima do limite. Revise o escopo.")
            code = proc.wait(timeout=5)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if code not in (0, 1):
        raise ErroOSV("OSV-Scanner não concluiu a consulta. Confira os arquivos e as bases locais.")
    return code, json.loads(data)


def indices(entrada, pacote, locais):
    info = dict(arquivo=entrada.numero, origem=entrada.origem, ecossistema=entrada.eco)
    if locais:
        nome = pacote["name"]
        if re.fullmatch(r"@?[\w][\w./:@+-]{0,160}", nome) and not credencial(nome) and ".." not in nome:
            info.update(pacote=nome, versao=pacote["version"])
    return info


def correcoes(registros, pacote):
    # Eventos fixed são referências publicadas, não uma recomendação de downgrade.
    values = set()
    for reg in registros:
        for a in reg.get("affected", []):
            p = a.get("package", {})
            if p.get("ecosystem") != pacote["ecosystem"] or p.get("name") != pacote["name"]:
                continue
            for r in a.get("ranges", []):
                if r.get("type") not in ("ECOSYSTEM", "SEMVER"):
                    continue
                for ev in r.get("events", []):
                    item = ev.get("fixed")
                    if isinstance(item, str) and VERSAO_PACOTE.fullmatch(item) and not credencial(item):
                        values.add(item)
    return sorted(values)[:12]


def grupos(item, origem):
    detalhes = {}
    for registro in item.get("vulnerabilities", []):
        ident = registro["id"]
        if not ID.fullmatch(ident) or credencial(ident):
            raise ValueError
        detalhes[ident] = registro
    usados = set()
    for grupo in item.get("groups", []):
        ids = grupo["ids"]
        if (
            not isinstance(ids, list)
            or not ids
            or not all(k in detalhes and k not in usados for k in ids)
        ):
            raise ValueError
        usados.update(ids)
        nota = grupo.get("max_severity")
        if nota not in ("", None):
            nota = float(nota)
            if not 0 <= nota <= 10:
                raise ValueError
        else:
            nota = None
        cves = sorted({i for i in grupo.get("aliases", []) if re.fullmatch(r"CVE-\d{4}-\d{4,12}", i)})
        yield dict(
            origem,
            id=ids[0],
            cves=cves[:10],
            pontuacao=nota,
            correcoes=correcoes([detalhes[k] for k in ids], item["package"]),
        )
    # Se o scanner não enviou grupos, preserve todos os avisos restantes.
    for k in sorted(detalhes.keys() - usados):
        yield dict(
            origem, id=k, cves=[], pontuacao=None, correcoes=correcoes([detalhes[k]], item["package"])
        )


def interpretar(code, data, arquivos, locais):
    pendentes = arquivos.copy()
    total = 0
    avisos = []
    for result in data["results"]:
        src = result["source"]
        if src["type"] != "lockfile":
            raise ValueError
        entrada = pendentes.pop(os.path.normcase(os.path.normpath(src["path"])))
        encontrados = set()
        for item in result["packages"]:
            pacote = item["package"]
            nome, versao = pacote["name"], pacote["version"]
            if (
                not isinstance(nome, str)
                or not nome.strip()
                or pacote["ecosystem"] != entrada.eco
                or not VERSAO_PACOTE.fullmatch(versao)
                or credencial(versao)
            ):
                raise ValueError
            encontrados.add((normalizar_pypi(nome) if entrada.eco == "PyPI" else nome, versao))
            avisos.extend(grupos(item, indices(entrada, pacote, locais)))
        if (
            not encontrados
            or not entrada.esperados.issubset(encontrados)
            or not entrada.declarados.issubset({p[0] for p in encontrados})
        ):
            raise ErroOSV("O scanner não confirmou todas as versões esperadas. Confira a resolução.")
        total += len(encontrados)
    if pendentes or not total or (code == 1 and not avisos):
        raise ErroOSV("Cobertura OSV incompleta. Confira os arquivos e o formato das versões.")
    avisos.sort(key=lambda v: (-(v["pontuacao"] or 0), v["id"], v["arquivo"]))
    return total, avisos


def avaliar_versoes(exe, cache, entradas, locais, raiz):
    if Path(tempfile.gettempdir()).resolve().is_relative_to(raiz):
        raise ErroOSV("Use uma pasta temporária fora do projeto.")
    with tempfile.TemporaryDirectory(prefix="osv-") as tmp:
        pasta = Path(tmp).resolve()
        (pasta / "config.toml").write_bytes(b"")
        # A cópia contém só inventários conhecidos. Nem o repositório nem
        # seu arquivo de exceções do OSV são acessíveis por caminhos do comando.
        arquivos = {}
        args = [
            "scan",
            "source",
            "--offline",
            "--no-resolve",
            "--config",
            "config.toml",
            "--format",
            "json",
            "--all-packages",
            "--verbosity",
            "error",
        ]
        for i, entrada in enumerate(entradas, 1):
            caminho = pasta / str(i) / entrada.formato
            caminho.parent.mkdir(mode=0o700)
            caminho.write_bytes(entrada.dados)
            arquivos[os.path.normcase(str(caminho))] = entrada
            args.extend(["--lockfile", str(caminho.relative_to(pasta))])
        env = {
            k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE"}
        }
        env.update(
            dict.fromkeys(
                (
                    "HOME",
                    "USERPROFILE",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "XDG_CONFIG_HOME",
                    "XDG_CACHE_HOME",
                ),
                tmp,
            )
        )
        env.update(OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=str(cache), NO_COLOR="1", GOMAXPROCS="4")
        code, data = executar(exe, pasta, args, env)
        return interpretar(code, data, arquivos, locais)


def consultar(proj, base=None, *, offline=False, atualizar=False, locais=False):
    r = dict(
        motor=MOTOR,
        estado="inconclusiva",
        arquivos=0,
        pacotes=0,
        alertas=0,
        ecossistemas=[],
        avisos=[],
        pendencias=[],
        consultado_em=int(time.time()),
        valido_ate=None,
    )
    try:
        entradas, erros = inventario(proj, base)
        r["pendencias"].extend(erros)
        if not entradas:
            if not erros:
                r["estado"] = "sem_arquivos"
            return r
        if locais:
            r["locais"] = {}
            for entrada in entradas:
                try:
                    r["locais"][str(entrada.numero)] = resumo(entrada.nome)
                except ValueError:
                    continue
        ecos = {entrada.eco for entrada in entradas}
        r.update(arquivos=len(entradas), ecossistemas=sorted(ecos))
        exe, cache, validade = preparar(ecos, offline=offline, atualizar=atualizar, projeto=proj.root)
        n, avisos = avaliar_versoes(exe, cache, entradas, locais, proj.root)
        if base is None and not erros and inventario(Projeto(proj.root)) != (entradas, erros):
            raise ErroOSV("O inventário mudou durante a consulta. Confira as alterações e repita.")
        if validade <= time.time():
            raise ErroOSV("As bases venceram durante a consulta. Atualize e repita.")
        r.update(pacotes=n, alertas=len(avisos), avisos=avisos, valido_ate=validade)
        if avisos:
            r["pendencias"].append(
                "Há alertas de dependências. Confira os identificadores, corrija e repita a consulta."
            )
        if not erros:
            r["estado"] = "alertas" if avisos else "sem_alertas"
    except ErroOSV as e:
        r["pendencias"].append(str(e))
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        AttributeError,
        TypeError,
        OverflowError,
        subprocess.SubprocessError,
    ):
        r["pendencias"].append("Consulta OSV não confirmada. Confira as fontes, o scanner e as bases.")
    return r


def estado_osv(events, snap, mudou):
    inicio = next((e for e in reversed(events) if e["tipo"] == "inicio_osv"), None)
    if not inicio:
        return dict(estado="pendente", tudo=False) if mudou else None
    tudo = inicio["tudo"]
    if not tudo and not mudou:
        return None
    if inicio["foto"] != snap:
        return dict(estado="desatualizada", tudo=tudo)
    final = next(
        (e for e in reversed(events) if e["tipo"] == "osv" and e["inicio"] == inicio["seq"]), None
    )
    if not final:
        return dict(estado="interrompida", tudo=tudo)
    prova = final["resultado"]
    if (
        prova["motor"] != MOTOR
        or prova["consultado_em"] > time.time()
        or (prova["valido_ate"] is not None and prova["valido_ate"] <= time.time())
    ):
        return dict(estado="vencida", tudo=tudo)
    return dict(prova, tudo=tudo)


def comprovante(relatorio):
    # Nada de caminhos, nomes de bibliotecas, versões de pacotes ou saídas brutas no diário.
    return {k: v for k, v in relatorio.items() if k not in {"avisos", "locais"}}


def realizar(proj, events, snap, add, *, tudo, offline, atualizar, locais=False):
    tarefa = events[0].get("commit", "inicial")
    inicio = add("inicio_osv", foto=snap, tudo=tudo)
    r = consultar(proj, None if tudo else tarefa, offline=offline, atualizar=atualizar, locais=locais)
    if Projeto(proj.root).snapshot() != snap:
        raise ValueError("A revisão mudou durante a consulta OSV. Confira as alterações e repita.")
    add("osv", inicio=inicio, status=r["estado"], resultado=comprovante(r))
    return r


def integrar(result, prova):
    if prova is None:
        return
    result["vulnerabilidades"] = prova
    estado = prova["estado"]
    result["etapas"]["osv"] = estado
    if estado in {"sem_alertas", "sem_arquivos"}:
        return
    if prova.get("pendencias"):
        result["pendencias"].extend(prova["pendencias"])
    else:
        result["pendencias"].append(
            f"Consulta OSV {estado}. Rode conferir ou vulnerabilidades para esta tarefa."
        )


def exibir(r):
    print(f"{r.get('motor', MOTOR)} · {r['estado'].replace('_', ' ')}")
    if "pacotes" in r:
        print(f"{r['arquivos']} inventário(s) · {r['pacotes']} pacote(s) · {r['alertas']} alerta(s)")
    if r.get("ecossistemas"):
        print("Bases OSV ·", ", ".join(r["ecossistemas"]))
    if r.get("valido_ate"):
        print("Base válida até", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(r["valido_ate"])))
    for n, caminho in r.get("locais", {}).items():
        print(f"arquivo {n} · {caminho}")
    for aviso in r.get("avisos", [])[:100]:
        nota = aviso["pontuacao"]
        texto = f"arquivo {aviso['arquivo']} · {aviso['origem']} · {aviso['ecossistema']}"
        if "pacote" in aviso:
            texto += f" · {aviso['pacote']} {aviso['versao']}"
        print(texto, "·", aviso["id"], "·", f"CVSS {nota:g}" if nota is not None else "sem pontuação")
        if aviso["cves"]:
            print("  ", ", ".join(aviso["cves"]))
        if aviso["correcoes"]:
            print("   Correções citadas ·", ", ".join(aviso["correcoes"]))
        print("   https://osv.dev/vulnerability/" + aviso["id"])
    if r.get("alertas", 0) > len(r.get("avisos", [])):
        print("Rode vulnerabilidades com --locais no terminal privado para conferir os pacotes.")
    elif len(r.get("avisos", [])) > 100:
        print(
            "Exibindo os primeiros 100 alertas. Use --json antes de vulnerabilidades para a lista completa."
        )
