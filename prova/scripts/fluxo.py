"""Entrada da skill Prova. Python 3.10+, sem pacotes externos."""

import argparse
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import aprendizado  # noqa: E402
import entregas  # noqa: E402
import gestao  # noqa: E402
import impacto  # noqa: E402
import vulnerabilidades as osv  # noqa: E402
from comandos import conferir_comando  # noqa: E402
from conferencia import Conferencia  # noqa: E402
from contexto import Projeto, diario, fonte, ler, registrar, resumo  # noqa: E402
from documentos import conferir_docs  # noqa: E402
from provas import RISCO, avaliar, risco, rodar  # noqa: E402
from seguranca import analisar  # noqa: E402
from sinais import credencial  # noqa: E402

VERSION = "2.0.0"


def opcoes_osv(cmd):
    modo = cmd.add_mutually_exclusive_group()
    modo.add_argument("--offline", action="store_true", help="usar exclusivamente bases locais válidas")
    modo.add_argument(
        "--atualizar", action="store_true", help="revalidar as bases públicas antes da consulta"
    )


def texto(value):
    try:
        return resumo(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def parser():
    p = argparse.ArgumentParser(description="Prova · condução e prova local de mudanças")
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--projeto", type=Path, default=Path.cwd())
    p.add_argument("--estado", type=Path, default=Path.home() / ".prova" / "workflow")
    p.add_argument("--json", action="store_true")
    choices = p.add_subparsers(dest="acao", required=True)
    choices.add_parser("diagnostico", help="consultar cobertura e instruções sem escrever")
    vulns = choices.add_parser(
        "vulnerabilidades", help="confrontar versões com os alertas públicos do OSV"
    )
    vulns.add_argument("id", type=identificador, nargs="?")
    vulns.add_argument("--tudo", action="store_true", help="incluir todo o inventário na tarefa")
    vulns.add_argument(
        "--locais", action="store_true", help="mostrar nomes e versões afetados no terminal privado"
    )
    opcoes_osv(vulns)
    sec = choices.add_parser("seguranca", help="conferir indícios de credenciais e pontos de revisão")
    sec.add_argument("id", type=identificador, nargs="?")
    sec.add_argument(
        "--locais", action="store_true", help="mostrar nomes relativos das fontes elegíveis no terminal"
    )
    base = sec.add_mutually_exclusive_group()
    base.add_argument("--base", metavar="HASH", help="comparar com este commit local")
    base.add_argument("--tudo", action="store_true", help="incluir todo o código elegível")
    docs = choices.add_parser("docs", help="conferir links locais de páginas Markdown sem rede")
    docs.add_argument("paginas", nargs="*", metavar="ARQUIVO")
    entregas.comandos(choices, identificador, texto)
    aprendizado.comandos(choices, identificador, texto)
    impacto.comandos(choices, identificador)
    gestao.comandos(choices, identificador, texto)
    choices.add_parser("listar", help="ver tarefas da branch atual")
    choices.add_parser("metricas", help="ver execuções e falhas desta branch")
    m = choices.add_parser("decisoes", help="consultar decisões técnicas deste repositório")
    m.add_argument("--registrar", type=texto, metavar="RESUMO")
    for name, label in [
        ("nova", "abrir trabalho com critérios observáveis"),
        ("elevar", "aumentar risco identificado"),
        ("provar", "rodar um comando depois de --"),
        ("mutar", "testar uma mutação em cópia temporária"),
        ("revisao", "registrar parecer independente recebido"),
        ("uso", "registrar validação funcional"),
        ("aceite", "registrar decisão humana já recebida"),
        ("nota", "registrar pendência ou retomada"),
        ("status", "conferir revisão atual e próxima ação"),
        ("conferir", "retornar 2 se houver pendência"),
        ("historico", "consultar eventos da tarefa"),
    ]:
        cmd = choices.add_parser(name, help=label)
        cmd.add_argument("id", type=identificador)
        if name == "conferir":
            opcoes_osv(cmd)
            cmd.add_argument("--referencia", action="append", default=[], metavar="CAMINHO:INICIO[-FIM]")
            cmd.add_argument("--documento", action="append", default=[], metavar="ARQUIVO")
            cmd.add_argument("--commit", metavar="HASH")
        if name == "nova":
            entregas.opcoes_vinculo(cmd, identificador)
            cmd.add_argument("--do-plano", action="store_true", help="usar missão e critérios da frente")
            cmd.add_argument("--objetivo", type=texto)
            cmd.add_argument("--criterio", type=texto, action="append")
            cmd.add_argument("--risco", choices=RISCO)
            cmd.add_argument("--mutacao", action="store_true")
            cmd.add_argument("--uso", action="store_true")
        if name == "elevar":
            cmd.add_argument("risco", choices=RISCO)
        if name in ("provar", "mutar"):
            cmd.add_argument("--suite", type=identificador, default="principal")
            cmd.add_argument("--tempo", type=int, default=300)
            if name == "provar":
                cmd.add_argument("--cobre", type=int, action="append", metavar="NUMERO")
                cmd.add_argument("--tipo", choices=["teste", "checagem"], default="teste")
            else:
                for opt in ("alvo", "antes", "depois", "espera"):
                    cmd.add_argument("--" + opt, required=True)
                cmd.add_argument("--linha", type=int, required=True)
                cmd.add_argument("--arquivo", action="append", default=[])
        if name in ("revisao", "uso", "aceite"):
            cmd.add_argument(
                "status",
                choices={
                    "revisao": ["aprovada", "ajustes"],
                    "uso": ["validado", "reprovado"],
                    "aceite": ["aceito", "recusado"],
                }[name],
            )
            cmd.add_argument(
                "--codigo", required=True, help="identificador da foto revisada, 12 a 64 caracteres"
            )
            cmd.add_argument(
                "--fonte", type=texto, required=True, help="referência ao parecer ou à resposta real"
            )
        if name in ("nota", "revisao", "uso", "aceite", "elevar"):
            cmd.add_argument("--resumo", type=texto, required=True)
    return p


def identificador(s):
    if credencial(s):
        raise argparse.ArgumentTypeError("Use um identificador técnico sem credenciais.")
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,59}", s):
        raise argparse.ArgumentTypeError("Use até 60 letras minúsculas, dígitos e hífens.")
    return s


def apresentar(obj, formato):
    if formato:
        print(json.dumps(obj, ensure_ascii=False))
    elif isinstance(obj, list):
        if not obj:
            print("Nenhum registro neste contexto.")
        for event in obj:
            if "situacao" in event:
                print(f"{event['id']} · {event['situacao']} · {event['proxima']}")
            else:
                print(
                    " · ".join(
                        str(event[k])
                        for k in (
                            "hora",
                            "tipo",
                            "suite",
                            "objetivo",
                            "nome",
                            "tarefa",
                            "status",
                            "fonte",
                            "resumo",
                            "motivo",
                        )
                        if k in event
                    ),
                    f"· {event['aprovados']} aprovado(s)" if "aprovados" in event else "",
                )
    elif "painel" in obj or "medicoes" in obj:
        gestao.exibir(obj)
    elif "mapa" in obj:
        impacto.exibir(obj)
    elif "praticas" in obj or "aprendizado" in obj:
        aprendizado.exibir(obj)
    elif "frentes" in obj or "entregas" in obj:
        entregas.exibir(obj)
    elif "motor" in obj:
        osv.exibir(obj)
        for aviso in obj["pendencias"]:
            print("Pendência ·", aviso)
    elif "verificados" in obj:
        print(
            f"Segurança · {obj['caminhos']} caminho(s), {obj['verificados']} arquivo(s) verificado(s), {obj['fora_da_cobertura']} fora da cobertura"
        )
        for detalhe in obj.get("locais", []):
            print(detalhe)
        for item in obj["pendencias"]:
            print("Bloqueio ·", item)
        for item in obj["detalhes"]:
            print("Revisar ·", item)
        if obj["revisar"]:
            print("Revisão independente ·", ", ".join(obj["revisar"]))
        if not obj["pendencias"]:
            print("Sem bloqueios automáticos no escopo analisado.")
    elif "situacao" in obj:
        print(f"{obj['id']} · {obj['risco']} · {obj['situacao']} · {obj['revisao']['sha256'][:12]}")
        print(obj["objetivo"])
        for i, c in enumerate(obj["criterios"], 1):
            suits = obj["cobertura"].get(str(i), [])
            print(f"  {i}. {c} · {', '.join(suits) or 'sem prova vinculada'}")
        for k, v in obj["etapas"].items():
            if k not in {"aceite", "osv"}:
                print(f"{k} · {v}")
        if "documentos" in obj:
            print(f"Documentação · {obj['documentos']} página(s), {obj['links']} link(s) local(is)")
        report = obj["seguranca"]
        print(
            f"Segurança · {report['verificados']} arquivo(s) verificado(s), {report['fora_da_cobertura']} fora da cobertura"
        )
        if report["revisar"]:
            print("Revisão independente ·", ", ".join(report["revisar"]))
        if "vulnerabilidades" in obj:
            osv.exibir(obj["vulnerabilidades"])
        print("Aceite humano ·", obj["aceite"])
        if obj["nota"]:
            print("Última nota ·", obj["nota"])
        print("Próxima ação ·", obj["proxima"])
        for missing in obj["pendencias"][1:]:
            print("Também falta ·", missing)
    else:
        for name, v in obj.items():
            if isinstance(v, dict):
                v = ", ".join(f"{k} ({n})" for k, n in v.items()) or "nenhuma"
            if isinstance(v, list):
                v = ", ".join(v) or "nenhum"
            print(name.replace("_", " ").capitalize(), "·", v)


def main():
    argv = sys.argv[1:]
    i = argv.index("--") if "--" in argv else len(argv)
    a = parser().parse_args(argv[:i])
    a.comando = argv[i + 1 :]
    p = Projeto(a.projeto)
    scope = p.scope
    op = a.acao

    def show(obj):
        apresentar(obj, a.json)

    if op == "vulnerabilidades" and not a.id:
        report = osv.consultar(p, offline=a.offline, atualizar=a.atualizar, locais=a.locais)
        show(report)
        return 2 if report["pendencias"] else 0
    if op == "seguranca":
        if a.id and (a.base is not None or a.tudo):
            raise ValueError(
                "A tarefa sempre usa a própria base. Para uma análise separada, omita o ID."
            )
        if not a.id:
            if a.base is not None and not re.fullmatch("[0-9a-f]{7,64}", a.base):
                raise ValueError("Informe o hash de um commit local.")
            report = analisar(p, "inicial" if a.tudo else (a.base or p.head), a.locais)
            show(report)
            return 2 if report["pendencias"] else 0
    if op == "impacto" and not a.entrega and not a.tarefa:
        show(impacto.mapear(p, impacto.alvos(p, None, a), a.locais, a.mapa))
        return 0
    if op == "docs":
        report = conferir_docs(p, a.paginas)
        show(report)
        return 2 if report["pendencias"] else 0
    if op == "diagnostico":
        paths = p.paths()
        show(
            dict(
                versao=VERSION,
                projeto=p.repo[:12],
                contexto=scope[:12],
                commit=p.head,
                fontes=sum(fonte(n) for n in paths),
                outros_caminhos=sum(not fonte(n) for n in paths),
                instrucoes=[
                    n
                    for n in (
                        "AGENTS.md",
                        "AGENTS.override.md",
                        "docs/ai/SESSION_STATE.md",
                        "CONTRIBUTING.md",
                    )
                    if n in paths
                ],
                indicadores=[
                    n
                    for n in (
                        "pyproject.toml",
                        "package.json",
                        "composer.json",
                        "Cargo.toml",
                        "go.mod",
                        "requirements.txt",
                        ".gitlab-ci.yml",
                    )
                    if n in paths
                ],
            )
        )
        return 0
    conferencia = Conferencia(p, getattr(a, "locais", False))
    verificar = conferencia.verificar
    verificar_seguranca = conferencia.seguranca

    with closing(diario(p, a.estado.expanduser())) as db:
        if op == "impacto":
            show(impacto.mapear(p, impacto.alvos(p, db, a), a.locais, a.mapa))
            return 0
        if op == "painel":
            show(gestao.painel(db, p, a))
            return 0
        if op == "resultado":
            show(gestao.salvar(db, p, a))
            return 0
        if op == "praticas":
            show(dict(praticas=aprendizado.catalogo(db, a.tema, a.pendentes)))
            return 0
        if op == "pratica":
            show(aprendizado.salvar(db, p, a))
            return 0
        if op == "entrega":
            show(entregas.editar(db, a))
            return 0
        if op == "vincular":
            show(entregas.vincular(db, p, a))
            return 0
        if op in ("retomar", "plano"):
            if op == "plano":
                entregas.planejar(db, a)
            report = entregas.retomar(db, p, a)
            show(report)
            return 2 if a.exigir and ("entregas" in report or report["pendencias"]) else 0
        if op == "decisoes":
            if a.registrar:
                registrar(db, "repositorio", "-", "decisao", resumo=a.registrar)
            show(ler(db, "repositorio")[-20:])
            return 0
        if op in ("listar", "metricas"):
            events = ler(db, scope)
            if op == "metricas":
                show(
                    dict(
                        tarefas=sum(e["tipo"] == "nova" for e in events),
                        execucoes=Counter(
                            e["tipo"] + " " + e["status"] for e in events if "status" in e
                        ),
                        segundos=round(sum(e.get("segundos", 0) for e in events), 2),
                    )
                )
            else:
                grouped = {}
                for e in events:
                    grouped.setdefault(e["id"], []).append(e)
                snap = p.snapshot() if grouped else None
                show([verificar(group, snap) for group in grouped.values()])
            return 0
        events = ler(db, scope, a.id)

        def add(event_type, **fields):
            return registrar(db, scope, a.id, event_type, **fields)

        if op == "nova":
            entregas.preparar_nova(db, p, a)
            auto = risco(" ".join([a.objetivo, *a.criterio]))
            level = a.risco or auto
            if auto == "critica":
                level = auto
            nova = dict(
                objetivo=a.objetivo,
                criterios=a.criterio,
                risco=level,
                mutar=a.mutacao,
                uso=a.uso,
                commit=p.head,
            )
            sugestoes = aprendizado.sugerir(db, " ".join([a.objetivo, *a.criterio]))
            vinculo = entregas.vincular(db, p, a, nova)
            if sugestoes:
                vinculo["sugestoes"] = sugestoes
            show(
                dict(tarefa=a.id, risco=level, proxima="implementar e verificar os critérios", **vinculo)
            )
            return 0
        if not events:
            raise ValueError("Tarefa ausente nesta branch e pasta. Consulte listar ou use nova.")
        if op == "seguranca":
            report = verificar_seguranca(events)
            show(report)
            return 2 if report["pendencias"] else 0
        if op == "historico":
            show(events)
            return 0
        if op == "nota":
            add("nota", resumo=a.resumo)
            show(dict(nota=a.resumo))
            return 0
        snap = p.snapshot()
        ultima_consulta = None
        if op in ("vulnerabilidades", "conferir"):
            sec = verificar_seguranca(events)
            previa = osv.estado_osv(events, snap, "dependências" in sec["revisar"])
            explicito = op == "vulnerabilidades"
            if explicito and sec["pendencias"]:
                show(sec)
                return 2
            precisa = previa and (
                a.atualizar
                or a.offline
                or previa["estado"] not in {"sem_alertas", "alertas", "sem_arquivos"}
            )
            if not sec["pendencias"] and (explicito or precisa):
                tudo = bool(getattr(a, "tudo", False) or (previa and previa["tudo"]))
                ultima_consulta = osv.realizar(
                    p,
                    events,
                    snap,
                    add,
                    tudo=tudo,
                    offline=a.offline,
                    atualizar=a.atualizar,
                    locais=getattr(a, "locais", False),
                )
                if explicito:
                    show(ultima_consulta)
                    return 2 if ultima_consulta["pendencias"] else 0
        state = avaliar(events, snap)
        if op == "elevar":
            if RISCO.index(a.risco) <= RISCO.index(state["risco"]):
                raise ValueError("O risco só pode subir.")
            add("elevar", risco=a.risco, resumo=a.resumo)
        if op in ("provar", "mutar"):
            etapa = "mutacao" if op == "mutar" else a.tipo
            if not a.comando:
                raise ValueError("Informe o comando após --.")
            covered = []
            if op == "provar":
                count = len(events[0]["criterios"])
                covered = sorted(set(a.cobre or ([1] if count == 1 else [])))
                if not covered or min(covered) < 1 or max(covered) > count:
                    raise ValueError(
                        "Associe esta suíte aos critérios com --cobre 1 --cobre 2, conforme o caso."
                    )
            run = add("inicio", etapa=etapa, suite=a.suite, foto=snap)
            motivo = conferir_comando(a.comando, etapa)
            if not motivo and any(credencial(arg) for arg in a.comando):
                motivo = "Retire as credenciais do comando."
            if not motivo and verificar_seguranca(events)["pendencias"]:
                motivo = "Resolva as pendências de segurança antes da execução."
            if motivo:
                result = dict(status="bloqueada", motivo=motivo)
            else:
                result = rodar(p, a, snap)
            add(etapa, foto=snap, suite=a.suite, inicio=run, cobre=covered, **result)
            show(dict(etapa=etapa, codigo=snap["sha256"][:12], **result))
            return 0 if result["status"] in ("passou", "detectada") else 2
        if op in ("revisao", "uso", "aceite"):
            if (
                a.status in ("aprovada", "validado", "aceito")
                and verificar_seguranca(events)["pendencias"]
            ):
                raise ValueError(
                    "Resolva as pendências de segurança antes de registrar um resultado positivo."
                )
            if not re.fullmatch("[0-9a-f]{12,64}", a.codigo) or not snap["sha256"].startswith(a.codigo):
                raise ValueError("O parecer não corresponde à revisão atual.")
            add(op, foto=snap, status=a.status, fonte=a.fonte, resumo=a.resumo)
        current = verificar(ler(db, scope, a.id), snap, getattr(a, "documento", ()))
        if op == "conferir":
            if (
                ultima_consulta
                and current.get("vulnerabilidades", {}).get("consultado_em")
                == ultima_consulta["consultado_em"]
            ):
                current["vulnerabilidades"]["avisos"] = ultima_consulta["avisos"]
            from contexto import referencias

            current["pendencias"].extend(referencias(p, a.referencia, a.commit))
            if current["pendencias"]:
                current.update(situacao="pendente", proxima=current["pendencias"][0])
        show(current)
        return 2 if op == "conferir" and current["pendencias"] else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except sqlite3.IntegrityError:
        sys.exit("Tarefa já cadastrada. Consulte status.")
    except ValueError as e:
        sys.exit(str(e))
    except (OSError, sqlite3.Error, subprocess.SubprocessError):
        sys.exit("Não foi possível consultar o Git, executar a verificação ou acessar o diário local.")
