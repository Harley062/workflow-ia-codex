"""Planejamento explícito de atribuições e detecção local de dependências entre arquivos."""

import argparse
import re
from graphlib import CycleError, TopologicalSorter
from pathlib import PurePosixPath, PureWindowsPath

from contexto import anexar, fonte, resumo


def caminho(valor):
    bruto = valor.replace("\\", "/")
    if (
        not bruto
        or PureWindowsPath(bruto).anchor
        or any(x in {"", ".", ".."} or x.endswith((" ", ".")) for x in bruto.split("/"))
        or any(c in bruto for c in ':*?"<>|')
        or bruto.strip() != bruto
        or not fonte(bruto)
    ):
        raise ValueError("Indique um arquivo elegível relativo à raiz do repositório.")
    return resumo(PurePosixPath(bruto).as_posix())


def validar_caminho(valor):
    try:
        return caminho(valor)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "Indique arquivo elegível relativo à raiz, sem dados privados."
        ) from None


def comandos(choices, identificador, texto):
    cmd = choices.add_parser("plano", help="distribuir frentes e antecipar disputas por arquivos")
    cmd.add_argument("id", type=identificador, metavar="ENTREGA")
    op = cmd.add_mutually_exclusive_group()
    op.add_argument("--pergunta", type=texto, help="registrar uma decisão necessária")
    op.add_argument("--frente", type=identificador)
    op.add_argument("--retirar", type=identificador, metavar="FRENTE")
    cmd.add_argument("--missao", type=texto, help="trabalho desta frente")
    cmd.add_argument(
        "--criterio", type=texto, action="append", default=[], help="resultado observável esperado"
    )
    cmd.add_argument("--responsavel", type=identificador, help="papel técnico, sem nomes pessoais")
    cmd.add_argument("--editar", action="append", type=validar_caminho, default=[], metavar="ARQUIVO")
    cmd.add_argument("--ler", action="append", type=validar_caminho, default=[], metavar="ARQUIVO")
    cmd.add_argument("--depende", action="append", type=identificador, default=[], metavar="FRENTE")
    cmd.add_argument(
        "--locais", action="store_true", help="incluir os caminhos declarados no terminal privado"
    )
    cmd.set_defaults(listar=False, exigir=False)


def aplicar(e, item):
    op = item["tipo"]
    if op == "planejada":
        e["plano"][item["nome"]] = item
    if op == "desplanejada":
        e["plano"].pop(item["nome"], None)
    if op == "pergunta":
        e["pergunta"] = item["resumo"]
    if op == "decisao":
        e["pergunta"] = None


def salvar(db, grupo, e, a):
    if not a.frente and any((a.missao, a.responsavel, a.criterio, a.editar, a.ler, a.depende)):
        raise ValueError("Informe --frente com os dados da atribuição.")
    if not any((a.frente, a.pergunta, a.retirar)):
        return
    if e["arquivada"]:
        raise ValueError("Reabra a entrega antes de planejar.")
    plano = e["plano"]
    if a.pergunta:
        if a.pergunta != e["pergunta"]:
            anexar(db, grupo, a.id, "pergunta", resumo=a.pergunta)
    elif a.retirar:
        if a.retirar not in plano:
            raise ValueError("Frente ausente do plano.")
        if any(a.retirar in item["depende"] for item in plano.values()):
            raise ValueError("Ajuste as dependências desta frente antes de retirar do plano.")
        anexar(db, grupo, a.id, "desplanejada", nome=a.retirar)
    else:
        if a.frente == "integracao" or not a.missao or not a.responsavel:
            raise ValueError("Informe uma frente de trabalho com --missao e --responsavel.")
        if a.frente in a.depende or not set(a.depende).issubset(plano):
            raise ValueError("Declare primeiro as outras frentes das quais esta depende.")
        dados = dict(
            nome=a.frente,
            missao=a.missao,
            criterios=a.criterio,
            responsavel=a.responsavel,
            editar=sorted(set(a.editar)),
            ler=sorted(set(a.ler)),
            depende=sorted(set(a.depende)),
        )
        anterior = plano.get(a.frente, {})
        if any(anterior.get(k) != v for k, v in dados.items()):
            anexar(db, grupo, a.id, "planejada", **dados)


def duvida(objetivo):
    s = objetivo.casefold()
    if re.search(r"\b(export\w*|csv)\b", s) and not re.search(
        r"\b(página|pagina|tod[ao]s?|visíveis|visiveis)\b", s
    ):
        return "A exportação inclui todos os resultados filtrados ou só a página atual?"
    if re.search(r"\b(aceler\w*|lent[oa]|desempenho|r[áa]pid[oa]|otimiz\w*)\b", s) and not re.search(
        r"\d", s
    ):
        return "Qual operação vamos medir e qual é o tempo aceitável?"
    if re.search(r"\b(melhorar|evoluir|aprimorar)\b", s):
        return "Qual diferença observável indicará que a mudança valeu a pena?"
    return None


def aguarda_validacao(motivo):
    return motivo in {
        "revisao pendente",
        "uso pendente",
        "revisao de outra revisão",
        "uso de outra revisão",
    }


def aguarda_retorno(frente):
    if frente.get("aceite") == "recusado" or frente.get("situacao") == "indisponível":
        return True
    faltam = frente.get("pendencias", [])
    return bool(faltam) and all(aguarda_validacao(x) for x in faltam)


def analisar(e, frentes, locais=False):
    plano = e["plano"]
    status = {f["nome"]: f for f in frentes}
    divergentes = {
        nome
        for nome in plano.keys() & status.keys()
        if set(plano[nome].get("criterios", [])) - set(status[nome].get("criterios", []))
    }
    escritores = {}
    for nome, d in plano.items():
        for caminho in d["editar"]:
            escritores.setdefault(caminho.casefold(), set()).add(nome)
    grafo = {}
    disputas = {nome: set() for nome in plano}
    for nome, d in plano.items():
        for caminho in d["editar"]:
            disputas[nome].update(escritores[caminho.casefold()] - {nome})
        grafo[nome] = set(d["depende"])
        for caminho in d["ler"]:
            grafo[nome].update(escritores.get(caminho.casefold(), set()) - {nome})

    ordem = TopologicalSorter(grafo)
    ciclos = False
    try:
        ordem.prepare()
    except CycleError:
        ciclos = True
    resolvidas = set()
    while ordem.is_active():
        lote = ordem.get_ready()
        if not lote:
            break
        for nome in lote:
            if (
                not disputas[nome]
                and grafo[nome].issubset(resolvidas)
                and nome in status
                and nome not in divergentes
                and not status[nome]["pendencias"]
            ):
                resolvidas.add(nome)
            ordem.done(nome)
    pendencias = []
    if e["pergunta"]:
        pendencias.append("decisão necessária · " + e["pergunta"])
    if ciclos:
        pendencias.append("há um ciclo entre as frentes. Revise a ordem das dependências")
    conflitos = []
    for caminho, donos in sorted(escritores.items()):
        if len(donos) > 1:
            item = dict(frentes=sorted(donos))
            if locais:
                item["arquivo"] = caminho
            conflitos.append(item)
    for disputa in sorted({tuple(item["frentes"]) for item in conflitos}):
        pendencias.append(
            "defina um único editor para o arquivo compartilhado por " + " e ".join(disputa)
        )
    atribuicoes = []
    prontas = []
    for nome, dados in plano.items():
        espera = sorted(grafo[nome] - resolvidas)
        concluida = nome in resolvidas
        bloqueada = bool(
            e["arquivada"]
            or e["pergunta"]
            or disputas[nome]
            or espera
            or aguarda_retorno(status.get(nome, {}))
        )
        if not bloqueada and not concluida:
            prontas.append(nome)
        if nome not in status:
            pendencias.append(f"{nome} · vincule a tarefa planejada")
        elif nome in divergentes:
            pendencias.append(f"{nome} · faltam critérios planejados na tarefa vinculada")
        item = dict(
            nome=nome,
            missao=dados["missao"],
            responsavel=dados["responsavel"],
            criterios=dados.get("criterios") or status.get(nome, {}).get("criterios", []),
            depende=sorted(grafo[nome]),
            aguarda=espera,
            situacao="aguardando" if bloqueada else "verificada" if concluida else "disponível",
            edicoes=len(dados["editar"]),
            consultas=len(dados["ler"]),
        )
        if locais:
            item.update(editar=dados["editar"], ler=dados["ler"])
        atribuicoes.append(item)
    return dict(
        pergunta=e["pergunta"],
        sugestao=None if e["decisao"] or e["pergunta"] else duvida(e["objetivo"]),
        conflitos=conflitos,
        atribuicoes=atribuicoes,
        disponiveis=prontas,
        pendencias=pendencias,
    )


def exibir(plano):
    if plano["sugestao"]:
        print("Pergunta sugerida ·", plano["sugestao"])
    for item in plano["atribuicoes"]:
        print(item["nome"], "·", item["responsavel"], "·", item["situacao"], "·", item["missao"])
        for criterio in item["criterios"]:
            print("  Critério previsto ·", criterio)
        if item["aguarda"]:
            print("  Aguarda ·", ", ".join(item["aguarda"]))
        if item.get("editar"):
            print("  Edita ·", ", ".join(item["editar"]))
        if item.get("ler"):
            print("  Consulta ·", ", ".join(item["ler"]))
    for disputa in plano["conflitos"]:
        if "arquivo" in disputa:
            print("  Em disputa ·", disputa["arquivo"])
    for motivo in plano["pendencias"]:
        print("Plano ·", motivo)
    if plano["disponiveis"]:
        print("Pode avançar ·", ", ".join(plano["disponiveis"]))
