"""Regras de qualificação do trabalho local. Sem autorização de publicação."""

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from contexto import Projeto, digest, fonte
from mutation import mutate, run_command

RISCO = ("rapida", "normal", "critica")


def risco(texto):
    if re.search(
        r"\b(saldo|estoque|pagamento\w*|financ\w*|dinheiro|fatura\w*|autentica\w*|login|permiss\w*|tenant\w*|lgpd|dados pessoais|produ[cç][aã]o|deploy|migr\w*|exclu\w*|apagar|credencia\w*|vulnerabili\w*|depend[eê]ncias?|autoriza\w*|seguran[cç]a|webhook\w*|certificado\w*)\b",
        texto,
        re.I,
    ):
        return "critica"
    if re.search(r"\b(cor|r[oó]tulo|ortografia|typo|acentua[cç][aã]o|readme)\b", texto, re.I):
        return "rapida"
    return "normal"


def contagem(saida):
    s = re.sub(r"\x1b\[[0-9;]*[mK]", "", saida)
    if re.search(
        r"\b[1-9]\d*\s+(?:failed|errors?|failures?)\b|^(?:FAILED|FAIL |not ok )|^(?:#|ℹ)\s+(?:fail|cancelled)\s+[1-9]",
        s,
        re.M | re.I,
    ):
        return None
    uni = re.findall(r"^Ran (\d+) tests? in [^\n]+\n\s*OK(?: \(skipped=(\d+)\))?\s*$", s, re.M)
    if uni:
        return max(0, int(uni[-1][0]) - int(uni[-1][1] or 0))
    for pattern in (
        r"^(?:#|ℹ)\s+pass\s+(\d+)\s*$",
        r"^\s*Tests:\s+\d+ skipped,\s+(\d+) passed",
        r"^\s*(?:Tests?:?\s+|=+\s*)?(\d+) passed\b",
        r"^OK \((\d+) tests?, \d+ assertions?\)",
        r"^Passed!\s+-\s+Failed:\s+0,\s+Passed:\s+(\d+)",
    ):
        matches = re.findall(pattern, s, re.M)
        if matches:
            return int(matches[-1])
    return None


def ambiente(tmp):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "SYSTEMDRIVE", "LANG", "LC_ALL"}
    }
    env.update(
        {
            key: tmp
            for key in (
                "HOME",
                "USERPROFILE",
                "TEMP",
                "TMP",
                "TMPDIR",
                "APPDATA",
                "LOCALAPPDATA",
                "XDG_CONFIG_HOME",
                "XDG_CACHE_HOME",
            )
        }
    )
    env.update(
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        NODE_ENV="test",
        NO_COLOR="1",
        CI="1",
        GIT_TERMINAL_PROMPT="0",
    )
    return env


def executar(root, command, timeout, tipo):
    with tempfile.TemporaryDirectory(prefix="prova-") as tmp:
        try:
            code, output = run_command(command, root, ambiente(tmp), timeout)
        except subprocess.TimeoutExpired:
            return dict(status="inconclusiva", motivo="tempo esgotado")
        except OSError:
            return dict(status="inconclusiva", motivo="executor indisponível")
    result = dict(saida=code, log_sha256=digest(output.encode()))
    if code != 0:
        return dict(
            result,
            status="inconclusiva" if code in (125, 126, 127) or code < 0 else "falhou",
            motivo="processo sem sucesso",
        )
    if tipo == "teste":
        n = contagem(output)
        if not n:
            return dict(result, status="inconclusiva", motivo="nenhum teste aprovado reconhecido")
        result["aprovados"] = n
    return dict(result, status="passou", motivo="execução concluída")


def rodar(proj, args, snap):
    cmd = args.comando
    if cmd[:1] == ["--"]:
        cmd = cmd[1:]
    if not cmd or not 1 <= args.tempo <= 7200:
        raise ValueError("Indique um comando após -- e um prazo entre 1 e 7200 segundos.")
    start = time.monotonic()
    if args.acao == "mutar":
        if any(not n or not Path(n).parts or not fonte(n) for n in [args.alvo, *args.arquivo]):
            raise ValueError("Use apenas código ou testes elegíveis na mutação.")
        files = set(proj.paths())
        if any(Path(n).as_posix() not in files for n in [args.alvo, *args.arquivo]):
            raise ValueError("Arquivos da mutação precisam estar no escopo Git.")
        result = mutate(
            proj.root,
            args.arquivo,
            args.alvo,
            args.linha,
            args.antes,
            args.depois,
            cmd,
            args.espera,
            args.tempo,
        )
        result.update(
            linha=args.linha,
            mutacao_sha256=digest(
                b"\0".join(
                    os.fsencode(x)
                    for x in [
                        args.alvo,
                        str(args.linha),
                        args.antes,
                        args.depois,
                        args.espera,
                        *args.arquivo,
                    ]
                )
            ),
        )
    else:
        result = executar(proj.root, cmd, args.tempo, args.tipo)
    result.update(
        segundos=round(time.monotonic() - start, 2),
        comando_sha256=digest(b"\0".join(os.fsencode(c) for c in cmd)),
    )
    try:
        now = Projeto(proj.root).snapshot()
        if now != snap:
            result.update(status="inconclusiva", motivo="o código ou a revisão mudou durante a execução")
    except (ValueError, OSError, subprocess.SubprocessError):
        result.update(status="inconclusiva", motivo="não foi possível conferir a revisão final")
    return result


def avaliar(events, snap, exige_revisao=False):
    task = events[0]
    if exige_revisao:
        task = {**task, "risco": "critica"}
    pend = []
    last = {}
    # Um evento iniciado e interrompido também invalida o resultado anterior.
    for e in events[1:]:
        if e["tipo"] == "elevar":
            if RISCO.index(e["risco"]) > RISCO.index(task["risco"]):
                task = {**task, "risco": e["risco"]}
        if e["tipo"] == "inicio":
            key = e["etapa"] + "/" + e["suite"]
            last[key] = e
        elif e["tipo"] in ("teste", "checagem", "mutacao", "revisao", "uso", "aceite"):
            key = e["tipo"] + ("/" + e["suite"] if "suite" in e else "")
            if "inicio" not in e or last.get(key, {}).get("seq") == e["inicio"]:
                last[key] = e
    kind = "checagem" if task["risco"] == "rapida" else "teste"
    if kind == "checagem" and any(k.startswith("teste/") for k in last):
        kind = "teste"
    required = [kind]
    if task["mutar"]:
        required.append("mutacao")
    if task["risco"] == "critica":
        required.append("revisao")
    if task["uso"]:
        required.append("uso")
    ok = {
        "teste": "passou",
        "checagem": "passou",
        "mutacao": "detectada",
        "revisao": "aprovada",
        "uso": "validado",
        "aceite": "aceito",
    }
    required = [k for k in required if not any(x.split("/")[0] == k for x in last)]
    stages = {}
    validacoes = {}
    for k in sorted([*required, *last], key=lambda k: list(ok).index(k.split("/")[0])):
        e = last.get(k)
        if not e:
            pend.append(f"{k} pendente")
        elif e.get("foto") != snap:
            stages[k] = "desatualizada"
            pend.append(f"{k} de outra revisão")
        elif e.get("status") != ok[k.split("/")[0]]:
            pend.append(
                f"{k} {e.get('status', 'sem resultado')} · {e.get('motivo', 'repetir ou revisar')}"
            )
        if k in ("revisao", "uso") and (not e or stages.get(k) == "desatualizada"):
            validacoes[k] = pend[-1]
        if e and k not in stages:
            stages[k] = e.get("status", "sem resultado")
    coverage = {}
    for key, entry in last.items():
        if stages[key] == "passou":
            for n in entry.get("cobre", []):
                coverage.setdefault(str(n), []).append(key)
    if any(v == "passou" for v in stages.values()):
        for i in range(1, len(task["criterios"]) + 1):
            if str(i) not in coverage:
                pend.append(f"critério {i} sem prova vinculada")
    return dict(
        nota=next((e["resumo"] for e in reversed(events[1:]) if e["tipo"] == "nota"), None),
        cobertura=coverage,
        id=task["id"],
        objetivo=task["objetivo"],
        criterios=task["criterios"],
        risco=task["risco"],
        revisao=snap,
        pendencias=pend,
        validacoes_pendentes=validacoes,
        etapas=stages,
        situacao="pendente" if pend else "verificação local concluída",
        proxima=pend[0] if pend else "apresentar evidências e limites ao responsável",
        aceite=stages.get("aceite", "não registrado"),
    )
