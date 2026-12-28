"""Síntese verificável de uma entrega e comparação de medições declaradas."""

import argparse
import re
from decimal import Decimal
from types import SimpleNamespace

from contexto import anexar, ler
from entregas import GRUPO, estado, retomar

CANAL = "PR"


def numero(valor):
    if not re.fullmatch(r"-?\d{1,12}(?:[.,]\d{1,8})?", valor, re.ASCII):
        raise argparse.ArgumentTypeError("Informe um decimal finito com até 12 inteiros e 8 casas.")
    return valor.replace(",", ".")


def comandos(choices, identificador, texto):
    cmd = choices.add_parser("painel", help="ver decisões, pendências e resultados das entregas")
    cmd.add_argument("id", type=identificador, nargs="?")
    modo = cmd.add_mutually_exclusive_group()
    modo.add_argument("--todas", action="store_true", help="conferir todas as entregas ativas")
    modo.add_argument("--rascunho", action="store_true", help="preparar texto local para " + CANAL)
    cmd = choices.add_parser(
        "resultado", help="registrar duas medições comparáveis e a meta de uma entrega"
    )
    cmd.add_argument("id", type=identificador)
    op = cmd.add_mutually_exclusive_group(required=True)
    op.add_argument("--antes", type=numero)
    op.add_argument("--depois", type=numero)
    op.add_argument("--historico", action="store_true")
    cmd.add_argument("--indicador", type=texto)
    cmd.add_argument("--unidade", type=identificador)
    cmd.add_argument("--amostra", type=identificador)
    cmd.add_argument("--ambiente", choices=("sintetico", "local", "homologacao", "producao"))
    cmd.add_argument("--fonte", type=texto)
    cmd.add_argument("--meta", type=numero)
    cmd.add_argument("--direcao", choices=("maior", "menor"))
    cmd.add_argument("--serie", type=int)


def consultar(db, p, id_):
    return retomar(db, p, SimpleNamespace(id=id_, listar=False, locais=False))


def revisoes(r):
    grupo = r["frentes"] + ([r["integracao"]] if r["integracao"] else [])
    return {f["nome"]: f["revisao"]["sha256"] for f in grupo if "revisao" in f}


def salvar(db, p, a):
    serial = db.execute("PRAGMA data_version").fetchone()
    eventos = ler(db, GRUPO, a.id)
    e = estado(eventos)
    definicao = [a.indicador, a.unidade, a.meta, a.direcao]
    if a.historico:
        if any(x is not None for x in [*definicao, a.amostra, a.ambiente, a.serie, a.fonte]):
            raise ValueError("Consulte o histórico sem dados de uma nova medição.")
        return {"medicoes": [i for i in eventos if i["tipo"] in ("base", "resultado")]}
    if e["arquivada"] or e["pergunta"]:
        raise ValueError("A entrega precisa estar ativa e com a decisão resolvida.")
    if not a.amostra or not a.ambiente or not a.fonte:
        raise ValueError("Informe --amostra, --ambiente e --fonte da medição.")
    comuns = dict(amostra=a.amostra, ambiente=a.ambiente, fonte=a.fonte)
    if a.antes is not None:
        if a.serie is not None or any(x is None for x in definicao):
            raise ValueError("Defina --indicador, --unidade, --meta e --direcao para abrir a série.")
        tipo = "base"
        dados = dict(
            indicador=a.indicador,
            unidade=a.unidade,
            meta=a.meta,
            direcao=a.direcao,
            valor=a.antes,
            **comuns,
        )
    else:
        base = next((ev for ev in reversed(eventos) if ev["tipo"] == "base"), None)
        if not base or a.serie != base["seq"] or any(x is not None for x in definicao):
            raise ValueError("Use --serie com o número da base atual, sem redefinir a meta.")
        if base["seq"] < e["desde"]:
            raise ValueError("A decisão mudou. Registre uma nova base comparável.")
        if (a.amostra, a.ambiente) != (base["amostra"], base["ambiente"]):
            raise ValueError("Para comparar, repita a mesma amostra no mesmo ambiente.")
        r = consultar(db, p, a.id)
        if r["pendencias"]:
            raise ValueError("Confira o painel e conclua a verificação antes de comparar resultados.")
        tipo = "resultado"
        dados = dict(serie=a.serie, valor=a.depois, revisoes=revisoes(r), versao=e["versao"], **comuns)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA data_version").fetchone() != serial:
            raise ValueError("O diário mudou. Confira a entrega antes de registrar o valor.")
        seq = anexar(db, GRUPO, a.id, tipo, **dados)
    return dict(
        entrega=a.id, serie=seq if tipo == "base" else a.serie, registro=tipo, proxima="painel " + a.id
    )


def comparar(eventos, e, r):
    base = next((i for i in reversed(eventos) if i["tipo"] == "base"), None)
    if not base:
        return {"estado": "sem medição"}
    atual = next(
        (i for i in reversed(eventos) if i["tipo"] == "resultado" and i["serie"] == base["seq"]), None
    )
    info = dict(
        serie=base["seq"],
        indicador=base["indicador"],
        unidade=base["unidade"],
        meta=base["meta"],
        direcao=base["direcao"],
        amostra=base["amostra"],
        ambiente=base["ambiente"],
        antes=base["valor"],
        base=base["fonte"],
    )
    if e["desde"] > base["seq"]:
        return dict(info, estado="decisão alterada. Registre uma nova base")
    if not atual:
        return dict(info, estado="aguardando medição final")
    if r["pendencias"] or atual["versao"] != e["versao"] or revisoes(r) != atual["revisoes"]:
        return dict(info, estado="medição anterior sem confirmação na revisão atual")
    medido = Decimal(atual["valor"])
    meta = Decimal(base["meta"])
    atingiu = medido >= meta if base["direcao"] == "maior" else medido <= meta
    return dict(
        info,
        estado="meta atingida" if atingiu else "meta não atingida",
        depois=atual["valor"],
        fonte=atual["fonte"],
        atingiu=atingiu,
        diferenca=format(medido - Decimal(base["valor"]), "f"),
    )


def rascunho(r, medida, grupo):
    texto = [CANAL + " · " + r["objetivo"]]
    if r["decisao"]:
        texto.extend(["", "Decisão de escopo", r["decisao"]])
    if CANAL == "MR":
        texto.extend(["", "Repasse para a equipe"])
        for item in r["plano"]["atribuicoes"]:
            espera = ", ".join(item["aguarda"]) or "nenhuma frente"
            depende = ", ".join(item["depende"]) or "nenhuma declarada"
            texto.append(
                f"- {item['nome']} · {item['responsavel']} · plano {item['situacao']} · "
                f"dependências {depende} · aguarda {espera}"
            )
        if not r["plano"]["atribuicoes"]:
            texto.append("Responsabilidades ainda não declaradas no plano.")
    else:
        texto.extend(["", "Como conferir"])
        for f in grupo:
            for i, criterio in enumerate(f.get("criterios", []), 1):
                suites = ", ".join(f.get("cobertura", {}).get(str(i), [])) or "sem prova atual"
                texto.append(f"- {f['nome']} · {criterio} · {suites}")
    texto.extend(["", "Verificações locais"])
    for f in grupo:
        rev = f.get("revisao")
        ref = "revisão indisponível"
        if rev:
            ref = f"HEAD {rev['commit'][:12]} · disco {rev['sha256'][:12]}"
            if f["indice_alterado"] or f["disco_difere_do_indice"]:
                ref += " · alterações locais"
        texto.append(f"- {f['nome']} · {ref} · {f['situacao']}")
        for tipo, estado_etapa in f.get("etapas", {}).items():
            if tipo == "aceite":
                continue
            texto.append(f"  {tipo} · {estado_etapa}")
    texto.extend(["", "Pendências"])
    texto.extend(["- " + x for x in r["pendencias"]] or ["Nenhuma pendência técnica registrada."])
    texto.extend(
        [
            "",
            "Resultado informado",
            resumir_medida(medida),
            "",
            "Rascunho local. Revise o conteúdo antes de compartilhar. Sem envio ou autorização de publicação.",
        ]
    )
    return "\n".join(texto)


def resumir_medida(m):
    if "serie" not in m:
        return m["estado"]
    unidade = m["unidade"]
    fim = " → " + m["depois"] + " " + unidade if "depois" in m else ""
    operador = "≤" if m["direcao"] == "menor" else "≥"
    return (
        f"{m['indicador']} · {m['antes']} {unidade}{fim} · meta {operador} {m['meta']} {unidade} · "
        f"{m['estado']} · {m['ambiente']} · amostra {m['amostra']} · série {m['serie']}"
    )


def quadro(r):
    """Uma prova da tarefa só fecha a frente se o plano vigente também a considerar pronta."""
    em_aberto = {x["nome"] for x in r["plano"]["atribuicoes"] if x["situacao"] != "verificada"}
    grupo = r["frentes"] + ([r["integracao"]] if r["integracao"] else [])
    if r["integracao"] and (em_aberto or not r["frentes"] or any(f["pendencias"] for f in r["frentes"])):
        em_aberto.add(r["integracao"]["nome"])
    verificadas = []
    linhas = []
    for f in grupo:
        if not f["pendencias"]:
            if f["nome"] in em_aberto:
                f = dict(f, situacao="aguardando o plano da entrega")
            else:
                verificadas.append(f["nome"])
        linhas.append(f)
    return linhas, verificadas


def sintetizar(db, p, id_, texto=False):
    serial = db.execute("PRAGMA data_version").fetchone()
    r = consultar(db, p, id_)
    eventos = ler(db, GRUPO, id_)
    if db.execute("PRAGMA data_version").fetchone() != serial:
        raise ValueError("O diário mudou. Atualize o painel.")
    e = estado(eventos)
    m = comparar(eventos, e, r)
    grupo, ok = quadro(r)
    decisoes = [e["pergunta"]] if e["pergunta"] else []
    terceiros = []
    esperas = set()
    for f in grupo:
        if f.get("aceite") == "recusado":
            decisoes.append(f["nome"] + " · aceite recusado. Reavalie o escopo com o responsável")
        for etapa, motivo in f.get("validacoes_pendentes", {}).items():
            esperas.add(f["nome"] + " · " + motivo)
            terceiros.append(
                f["nome"]
                + " · "
                + ("revisão independente" if etapa == "revisao" else "validação de uso")
            )
    if e["arquivada"]:
        fase = "arquivada"
    elif decisoes:
        fase = "decisão pendente"
    elif not grupo:
        fase = "planejamento"
    elif r["pendencias"]:
        fase = "em revisão" if set(r["pendencias"]).issubset(esperas) else "em andamento"
    elif m.get("atingiu") is False:
        fase = "meta não atingida"
    elif m.get("atingiu") is True:
        fase = "meta atingida"
    elif "serie" in m:
        fase = "medição pendente"
    else:
        fase = "verificação local concluída"
    proxima = r["proxima"]
    if not r["pendencias"]:
        if fase == "medição pendente":
            proxima = (
                "refazer a base após a decisão"
                if m["estado"].startswith("decisão")
                else "medir a revisão atual na mesma amostra"
            )
        elif fase == "meta não atingida":
            proxima = "investigar a diferença e planejar a próxima experiência"
    elif e["pergunta"] and not e["arquivada"]:
        proxima = "resolver a pergunta registrada, sem presumir a resposta"
    elif decisoes and not e["arquivada"]:
        proxima = decisoes[0]
    out = dict(
        entrega=id_,
        objetivo=e["objetivo"],
        fase=fase,
        decisao=e["decisao"],
        verificadas=ok,
        pendencias=r["pendencias"],
        decisoes=decisoes,
        validacoes=terceiros,
        disponiveis=r["plano"]["disponiveis"],
        resultado=m,
        proxima=proxima,
    )
    if texto:
        out["rascunho"] = rascunho(r, m, grupo)
    return out


def painel(db, p, a):
    if a.todas and a.id:
        raise ValueError("Escolha uma entrega ou --todas.")
    if a.id:
        ids = [a.id]
    else:
        from entregas import selecionar

        ids = [x["id"] for x in selecionar(db, None, True)["entregas"] if not x["arquivada"]]
    if a.rascunho and len(ids) != 1:
        raise ValueError("Informe a entrega para preparar um único rascunho.")
    if len(ids) > 1 and not a.todas:
        return {"painel": [], "opcoes": ids, "proxima": "escolha painel ID ou use painel --todas"}
    itens = [sintetizar(db, p, id_, a.rascunho) for id_ in ids]
    return {
        "painel": itens,
        "opcoes": [],
        "proxima": itens[0]["proxima"]
        if itens
        else "nenhuma entrega ativa. Consulte listar ou retomar --listar",
    }


def exibir(obj):
    if "medicoes" in obj:
        for m in obj["medicoes"]:
            print(
                m["hora"],
                m["tipo"],
                m.get("serie", m["seq"]),
                m["valor"],
                m["ambiente"],
                m["amostra"],
                m["fonte"],
            )
        if not obj["medicoes"]:
            print("Nenhuma medição registrada.")
        return
    if obj["opcoes"]:
        print("Entregas ·", ", ".join(obj["opcoes"]))
    if not obj["painel"]:
        print("Próxima ação ·", obj["proxima"])
    for i, item in enumerate(obj["painel"]):
        if i:
            print()
        if item.get("rascunho"):
            print(item["rascunho"])
            continue
        print(item["entrega"], "·", item["fase"], "·", item["objetivo"])
        if item["decisao"]:
            print("Decidido ·", item["decisao"])
        print("Verificado ·", ", ".join(item["verificadas"]) or "nenhuma frente confirmada")
        if item["disponiveis"]:
            print("Pode avançar ·", ", ".join(item["disponiveis"]))
        print("Decisão necessária ·", " | ".join(item["decisoes"]) or "nenhuma registrada")
        if item["validacoes"]:
            print("Validação pendente ·", ", ".join(item["validacoes"]))
        if item["pendencias"]:
            print("Falta ·", item["pendencias"][0])
            if len(item["pendencias"]) > 1:
                print(
                    "Outras pendências ·", len(item["pendencias"]) - 1, "· veja retomar", item["entrega"]
                )
        print("Resultado informado ·", resumir_medida(item["resultado"]))
        print("Próxima ação ·", item["proxima"])
