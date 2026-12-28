"""Práticas locais de projeto, versionadas e referenciadas a resultados de teste."""

import re
import unicodedata
from types import SimpleNamespace

from contexto import anexar, ler

GRUPO = "praticas"


def comandos(choices, identificador, texto):
    lista = choices.add_parser("praticas", help="consultar sugestões aprovadas neste repositório")
    lista.add_argument("--tema", type=identificador)
    lista.add_argument("--pendentes", action="store_true", help="ver propostas que aguardam decisão")
    cmd = choices.add_parser("pratica", help="propor uma prática ou registrar uma decisão humana")
    cmd.add_argument("id", type=identificador)
    op = cmd.add_mutually_exclusive_group()
    for nome in ("propor", "aprovar", "recusar", "retirar", "historico"):
        op.add_argument("--" + nome, dest="operacao", action="store_const", const=nome)
    for nome in ("tema", "entrega", "frente", "suite"):
        cmd.add_argument("--" + nome, type=identificador)
    for nome in ("caso", "sugestao", "fonte"):
        cmd.add_argument("--" + nome, type=texto)
    cmd.add_argument("--versao", type=int)


def atual(events):
    if not events:
        raise ValueError("Prática ausente neste repositório.")
    proposta = next(ev for ev in reversed(events) if ev["tipo"] == "proposta")
    ultima = events[-1]
    return dict(
        id=proposta["id"],
        versao=proposta["seq"],
        estado=ultima["tipo"],
        tema=proposta["tema"],
        caso=proposta["caso"],
        sugestao=proposta["sugestao"],
        entrega=proposta["entrega"],
        frente=proposta["frente"],
        suite=proposta["suite"],
        origem=proposta["origem"],
        fonte=ultima.get("fonte"),
    )


def catalogo(db, tema=None, pendentes=False):
    grupos = {}
    for evento in ler(db, GRUPO):
        grupos.setdefault(evento["id"], []).append(evento)
    tipo = "proposta" if pendentes else "aprovada"
    return [
        p
        for grupo in grupos.values()
        if (p := atual(grupo))["estado"] == tipo and (not tema or tema == p["tema"])
    ]


def sugerir(db, texto):
    limpo = unicodedata.normalize("NFKD", texto.casefold()).encode("ascii", "ignore").decode()
    termos = "-".join(re.findall(r"[a-z0-9]+", limpo))
    return [
        f"{p['id']} v{p['versao']} · {p['sugestao']}"
        for p in catalogo(db)
        if "-" + p["tema"] + "-" in "-" + termos + "-"
    ][-5:]


def par(events, suite, inicio, desde=0):
    """Só compara tentativas encerradas da mesma suíte com critério em comum."""
    testes = [e for e in events if e["tipo"] == "teste" and e["suite"] == suite]
    sucesso = next(
        (t for t in reversed(testes) if t.get("inicio") == inicio and t["status"] == "passou"), None
    )
    if sucesso:
        for falha in reversed(testes):
            if (
                desde < falha.get("inicio", 0) < falha["seq"] < inicio
                and falha["status"] == "falhou"
                and sucesso.get("comando_sha256")
                and falha.get("comando_sha256") == sucesso["comando_sha256"]
                and set(falha.get("cobre", [])) & set(sucesso.get("cobre", []))
            ):
                return falha, sucesso
    raise ValueError(
        "Com o plano vigente, demonstre falha e sucesso na mesma suíte, comando e critério."
    )


def evidenciar(db, p, entrega, frente, suite):
    from entregas import GRUPO as ENTREGAS
    from entregas import estado, inicio_vigencia, retomar

    e = estado(ler(db, ENTREGAS, entrega))
    if e["arquivada"] or e["pergunta"] or frente not in e["vinculos"]:
        raise ValueError("Selecione uma frente da entrega ativa com a decisão resolvida.")
    v = e["vinculos"][frente]
    r = retomar(db, p, SimpleNamespace(id=entrega, listar=False, locais=False))
    grupo = r["frentes"] + ([r["integracao"]] if r["integracao"] else [])
    f = next(i for i in grupo if i["nome"] == frente)
    if any(pl["nome"] == frente and pl["situacao"] != "verificada" for pl in r["plano"]["atribuicoes"]):
        raise ValueError("Confira a atribuição e as dependências antes de registrar a prática.")
    key = "teste/" + suite
    if f["pendencias"] or f["etapas"].get(key) != "passou":
        raise ValueError("A frente precisa de evidências vigentes e de um teste aprovado nesta suíte.")
    events = ler(db, v["escopo"], v["tarefa"])
    falha, sucesso = par(events, suite, f["provas"][key]["inicio"], inicio_vigencia(e, frente))
    return dict(
        vinculo=v["seq"],
        falha=falha["seq"],
        teste=sucesso["seq"],
        revisao=sucesso["foto"]["sha256"],
        commit=sucesso["foto"]["commit"],
        criterios=sorted(set(falha["cobre"]) & set(sucesso["cobre"])),
    )


def salvar(db, p, a):
    op = a.operacao
    campos = [a.tema, a.entrega, a.frente, a.suite, a.caso, a.sugestao]
    serial = db.execute("PRAGMA data_version").fetchone()
    eventos = ler(db, GRUPO, a.id)
    if op == "propor":
        if not all(campos) or a.versao is not None or a.fonte:
            raise ValueError(
                "Informe somente --tema, --entrega, --frente, --suite, --caso e --sugestao."
            )
        if eventos and eventos[-1]["tipo"] == "aprovada":
            raise ValueError("Retire a prática vigente antes de propor uma substituição.")
        origem = evidenciar(db, p, a.entrega, a.frente, a.suite)
        tipo = "proposta"
        dados = dict(
            tema=a.tema,
            entrega=a.entrega,
            frente=a.frente,
            suite=a.suite,
            caso=a.caso,
            sugestao=a.sugestao,
            origem=origem,
        )
    else:
        if any(campos):
            raise ValueError("Use os campos de proposta apenas com --propor.")
        if op in (None, "historico"):
            if a.versao is not None or a.fonte:
                raise ValueError("Informe qual decisão real foi recebida.")
            item = atual(eventos)
            return {"aprendizado": item, "historico": eventos if op else []}
        item = atual(eventos)
        if not a.fonte or item["versao"] != a.versao:
            raise ValueError("Confira a versão atual e informe --versao e --fonte da decisão real.")
        if item["estado"] != ("aprovada" if op == "retirar" else "proposta"):
            raise ValueError("A decisão não corresponde ao estado atual da prática.")
        if op == "aprovar":
            origem = evidenciar(db, p, item["entrega"], item["frente"], item["suite"])
            if origem != item["origem"]:
                raise ValueError("A evidência mudou. Revise e refaça a proposta.")
        tipo = {"aprovar": "aprovada", "recusar": "recusada", "retirar": "retirada"}[op]
        dados = dict(fonte=a.fonte, versao=a.versao)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("PRAGMA data_version").fetchone() != serial:
            raise ValueError("O diário mudou durante a decisão. Confira a prática novamente.")
        anexar(db, GRUPO, a.id, tipo, **dados)
        return dict(aprendizado=atual(ler(db, GRUPO, a.id)))


def exibir(obj):
    itens = obj["praticas"] if "praticas" in obj else [obj["aprendizado"]]
    if not itens:
        print("Nenhuma prática para esta consulta.")
    for item in itens:
        print(f"{item['id']} v{item['versao']} · {item['estado']} · {item['tema']}")
        print("  Caso ·", item["caso"])
        print("  Sugestão ·", item["sugestao"])
        origem = item["origem"]
        print(
            "  Origem ·",
            item["entrega"],
            "·",
            item["frente"],
            "·",
            item["suite"],
            "· falha",
            origem["falha"],
            "· aprovação técnica",
            origem["teste"],
            "·",
            origem["revisao"][:12],
        )
        if item["fonte"]:
            print("  Decisão informada ·", item["fonte"])
    for ev in obj.get("historico", []):
        print(
            ev["hora"],
            ev["tipo"],
            "·",
            ev.get("versao", ev["seq"]),
            "·",
            ev.get("fonte", ev.get("sugestao")),
        )
