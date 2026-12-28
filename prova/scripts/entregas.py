"""Retomada local por entrega. Não troca de branch nem executa testes ou acessos remotos."""

import os
import subprocess
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import aprendizado
import planejamento
from conferencia import Conferencia
from contexto import Projeto, anexar, digest, fonte, git, ler, resumo
from seguranca import versoes

GRUPO = "entregas"
INTEGRACAO = "integracao"


def opcoes_vinculo(cmd, identificador, obrigatorio=False):
    cmd.add_argument("--entrega", required=obrigatorio, type=identificador, metavar="ID")
    modo = cmd.add_mutually_exclusive_group()
    modo.add_argument("--frente", type=identificador, metavar="NOME", help="padrão igual à tarefa")
    modo.add_argument("--integracao", action="store_true", help="reservar a validação do conjunto")


def comandos(choices, identificador, texto):
    planejamento.comandos(choices, identificador, texto)
    cmd = choices.add_parser("entrega", help="criar ou atualizar uma entrega do repositório local")
    cmd.add_argument("id", type=identificador)
    op = cmd.add_mutually_exclusive_group(required=True)
    op.add_argument("--objetivo", type=texto, metavar="TEXTO", help="criar entrega")
    op.add_argument("--decisao", type=texto, metavar="TEXTO", help="definir a decisão vigente")
    op.add_argument(
        "--retirar", type=identificador, metavar="FRENTE", help="desvincular sem apagar a tarefa"
    )
    op.add_argument("--arquivar", action="store_true", help="retirar da lista ativa, sem dar aceite")
    op.add_argument("--reabrir", action="store_true")
    op.add_argument("--historico", action="store_true")
    cmd = choices.add_parser("vincular", help="associar uma tarefa existente da branch e pasta atuais")
    cmd.add_argument("id", type=identificador, metavar="TAREFA")
    opcoes_vinculo(cmd, identificador, True)
    cmd = choices.add_parser(
        "retomar", help="reconstruir uma entrega a partir das pastas Git disponíveis"
    )
    cmd.add_argument("id", type=identificador, nargs="?")
    cmd.add_argument("--listar", action="store_true", help="somente o catálogo, incluindo arquivadas")
    cmd.add_argument("--exigir", action="store_true", help="retornar 2 se faltar uma verificação")
    cmd.add_argument(
        "--locais", action="store_true", help="mostrar nomes das branches no terminal privado"
    )


def estado(events):
    if not events:
        raise ValueError("Entrega ausente neste repositório. Consulte retomar --listar.")
    e = dict(
        id=events[0]["id"],
        objetivo=events[0]["objetivo"],
        arquivada=False,
        decisao=None,
        desde=0,
        vinculos={},
        plano={},
        pergunta=None,
        versao=0,
    )
    for item in events:
        planejamento.aplicar(e, item)
        op = item["tipo"]
        if op == "decisao":
            e.update(decisao=item["resumo"], desde=item["seq"])
        elif op == "vinculo":
            e["vinculos"][item["nome"]] = item
        elif op == "retirada":
            e["vinculos"].pop(item["nome"])
        elif op in ("arquivada", "reaberta"):
            e["arquivada"] = op == "arquivada"
        if op in ("decisao", "vinculo", "retirada", "planejada", "desplanejada"):
            e["versao"] = item["seq"]
    return e


def planejar(db, a):
    with db:
        db.execute("BEGIN IMMEDIATE")
        planejamento.salvar(db, GRUPO, estado(ler(db, GRUPO, a.id)), a)


def editar(db, a):
    if a.historico:
        events = ler(db, GRUPO, a.id)
        estado(events)
        return [{k: v for k, v in event.items() if k not in ("editar", "ler")} for event in events]
    with db:
        db.execute("BEGIN IMMEDIATE")
        events = ler(db, GRUPO, a.id)
        if a.objetivo:
            if events:
                raise ValueError("Entrega já cadastrada. Consulte retomar.")
            anexar(db, GRUPO, a.id, "nova", objetivo=a.objetivo)
            return dict(entrega=a.id, objetivo=a.objetivo, proxima="vincular a primeira tarefa")
        e = estado(events)
        if a.reabrir:
            if not e["arquivada"]:
                raise ValueError("A entrega já está ativa.")
            anexar(db, GRUPO, a.id, "reaberta")
        elif e["arquivada"]:
            raise ValueError("Entrega arquivada. Reabra antes de alterar.")
        elif a.decisao:
            if e["decisao"] != a.decisao or e["pergunta"]:
                anexar(db, GRUPO, a.id, "decisao", resumo=a.decisao)
        elif a.retirar:
            if a.retirar not in e["vinculos"]:
                raise ValueError("Frente ausente nesta entrega.")
            anexar(db, GRUPO, a.id, "retirada", nome=a.retirar)
        elif a.arquivar:
            anexar(db, GRUPO, a.id, "arquivada")
    return dict(entrega=a.id, proxima="retomar " + a.id)


def preparar_nova(db, p, a):
    if not a.do_plano:
        if not a.objetivo or not a.criterio:
            raise ValueError("Informe --objetivo e --criterio ou use --do-plano.")
        return
    if not a.entrega or a.integracao or a.objetivo or a.criterio:
        raise ValueError("Use --do-plano com --entrega e a frente, sem duplicar objetivo e critérios.")
    nome = a.frente or a.id
    a.versao_plano = db.execute("PRAGMA data_version").fetchone()
    consulta = SimpleNamespace(id=a.entrega, listar=False, locais=False)
    plano = retomar(db, p, consulta)["plano"]
    if nome not in plano["disponiveis"]:
        raise ValueError("Frente indisponível. Confira o plano antes de começar.")
    dados = next(item for item in plano["atribuicoes"] if item["nome"] == nome)
    if not dados["criterios"]:
        raise ValueError("Inclua pelo menos um --criterio na atribuição antes de iniciar pelo plano.")
    a.objetivo = dados["missao"]
    a.criterio = dados["criterios"]


def vincular(db, p, a, nova=None):
    if not a.entrega and (a.frente or a.integracao):
        raise ValueError("Informe --entrega para indicar a frente ou a integração.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if nova is not None:
            if a.do_plano and a.versao_plano != db.execute("PRAGMA data_version").fetchone():
                raise ValueError("O plano ou uma tarefa mudou durante a consulta. Confira novamente.")
            anexar(db, p.scope, a.id, "nova", **nova)
        elif not ler(db, p.scope, a.id):
            raise ValueError("Tarefa ausente nesta branch e pasta.")
        if not a.entrega:
            return {}
        e = estado(ler(db, GRUPO, a.entrega))
        if e["arquivada"]:
            raise ValueError("Entrega arquivada. Reabra antes de vincular.")
        nome = INTEGRACAO if a.integracao else a.frente or a.id
        if nome == INTEGRACAO and not a.integracao:
            raise ValueError(
                "Use --integracao para a validação conjunta ou escolha outro nome de frente."
            )
        if nome in e["vinculos"]:
            raise ValueError("Nome de frente ocupado. Confira a entrega antes de substituir o vínculo.")
        if any(v["escopo"] == p.scope and v["tarefa"] == a.id for v in e["vinculos"].values()):
            raise ValueError("Tarefa já vinculada nesta entrega.")
        anexar(db, GRUPO, a.entrega, "vinculo", escopo=p.scope, tarefa=a.id, nome=nome)
    return dict(entrega=a.entrega, frente=nome)


def selecionar(db, entrega, listar=False):
    if entrega:
        if listar:
            raise ValueError("Use --listar sem indicar a entrega.")
        return estado(ler(db, GRUPO, entrega))
    grupos = defaultdict(list)
    for event in ler(db, GRUPO):
        grupos[event["id"]].append(event)
    opcoes = [estado(g) for g in grupos.values()]
    if not listar:
        opcoes = [e for e in opcoes if not e["arquivada"]]
        if len(opcoes) == 1:
            return opcoes[0]
    resumo = [dict(id=e["id"], objetivo=e["objetivo"], arquivada=e["arquivada"]) for e in opcoes]
    return dict(
        entregas=resumo,
        proxima="escolher uma entrega com retomar ID"
        if resumo
        else "nenhuma entrega ativa. Consulte listar para as tarefas desta branch",
    )


def pastas(p, escopos):
    """Só resolve uma pasta registrada pelo Git cujo caminho e branch já foram vinculados."""
    encontrados = {p.scope: p}
    if not escopos - encontrados.keys():
        return encontrados
    for bloco in git(p.root, "worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        linhas = bloco.split(b"\0")
        if not linhas[0].startswith(b"worktree ") or b"bare" in linhas:
            continue
        caminho = Path(os.fsdecode(linhas[0][9:]))
        if not caminho.is_absolute() or caminho.as_posix().startswith("//"):
            continue
        branch = next((x[7:] for x in linhas if x.startswith(b"branch ")), b"HEAD")
        # Não aceite caminhos do diário nem abra pastas que não fazem parte do pedido.
        chave = digest(os.fsencode(os.path.normcase(str(caminho))))
        contexto = digest(chave.encode() + branch)
        if contexto not in escopos or contexto in encontrados:
            continue
        try:
            if caminho.resolve(strict=True) != caminho:
                continue
            outro = Projeto(caminho)
            if outro.scope == contexto and outro.repo == p.repo and outro.root == caminho:
                encontrados[contexto] = outro
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            continue
    return encontrados


def alteracoes(p):
    preparadas = bool(versoes(p.root, "--cached"))
    locais = git(p.root, "ls-files", "--modified", "--others", "--exclude-standard", "-z")
    disco = any(fonte(os.fsdecode(x)) for x in locais.split(b"\0") if x)
    return dict(indice_alterado=preparadas, disco_difere_do_indice=disco)


def evidencias(events):
    """Guarda o início, não a chegada tardia do resultado de outra execução."""
    suites = {}
    for event in events:
        if event["tipo"] == "inicio":
            suites[event["etapa"] + "/" + event["suite"]] = dict(
                inicio=event["seq"], revisao=event["foto"], hora=event["hora"]
            )
    return suites


def pendente(f, motivo):
    f["pendencias"].append(motivo)
    f["situacao"] = "pendente"


def verificar_tarefa(conferencia, events, foto):
    """Um aceite positivo antigo não exige aceite novo para relatar evidência técnica."""
    ultimo = next((i for i in reversed(events) if i["tipo"] == "aceite"), None)
    if ultimo and ultimo["status"] == "aceito" and ultimo["foto"] != foto:
        rel = conferencia.verificar([i for i in events if i["tipo"] != "aceite"], foto)
        rel["aceite"] = rel["etapas"]["aceite"] = "desatualizada"
        return rel
    return conferencia.verificar(events, foto)


def inicio_vigencia(entrega, nome):
    if nome == INTEGRACAO:
        return entrega["versao"]
    return max(entrega["desde"], entrega["plano"].get(nome, {}).get("seq", 0))


def vigencia(f, entrega, events):
    """Uma prova anterior à decisão continua no histórico da tarefa, sem valer para o pedido novo."""
    conjunta = f["nome"] == INTEGRACAO
    limite = inicio_vigencia(entrega, f["nome"])
    ultimas = {nome: prova["inicio"] for nome, prova in f["provas"].items()}
    for event in events:
        if event["tipo"] in ("revisao", "uso", "aceite"):
            ultimas[event["tipo"]] = event["seq"]
    antigas = [nome for nome, seq in ultimas.items() if seq < limite]
    if antigas:
        motivo = "a decisão mudou" if min(ultimas.values()) < entrega["desde"] else "as frentes mudaram"
        for nome in antigas:
            f["etapas"][nome] = "desatualizada"
        if "aceite" in antigas:
            f["aceite"] = "desatualizada"
        for cobertas in f["cobertura"].values():
            cobertas[:] = [suite for suite in cobertas if suite not in antigas]
        for nome in antigas:
            if nome == "aceite" or nome in f["validacoes_pendentes"]:
                continue
            aviso = motivo + ". Reavalie as evidências anteriores · " + nome
            if nome in ("revisao", "uso"):
                f["validacoes_pendentes"][nome] = aviso
            pendente(f, aviso)
    if conjunta:
        for i in range(1, len(f["criterios"]) + 1):
            if not any(k.startswith("teste/") for k in f["cobertura"].get(str(i), [])):
                pendente(f, f"critério {i} da integração precisa de teste na composição atual")


def avaliar_frente(db, v, e, p, projetos, cache, locais):
    scope = v["escopo"]
    events = ler(db, scope, v["tarefa"])
    f = dict(
        nome=v["nome"],
        tarefa=v["tarefa"],
        contexto=scope[:12],
        atual=scope == p.scope,
        pendencias=[],
        situacao="indisponível",
    )
    if not events:
        f["pendencias"].append("tarefa ausente no diário local")
        return f
    provas = evidencias(events)
    f.update(
        objetivo=events[0]["objetivo"],
        provas=provas,
        nota=next((item["resumo"] for item in reversed(events) if item["tipo"] == "nota"), None),
    )
    outro = projetos.get(scope)
    if not outro:
        f["pendencias"].append(
            "pasta ou branch indisponível. Reabra a pasta de origem ou revise o vínculo"
        )
        return f
    if locais:
        try:
            f["branch"] = resumo(outro.branch.removeprefix(b"refs/heads/").decode())
        except ValueError:
            pass
    try:
        if scope not in cache:
            cache[scope] = (Conferencia(outro), outro.snapshot(), alteracoes(outro))
        conferencia, foto, mudancas = cache[scope]
        rel = verificar_tarefa(conferencia, events, foto)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        f["pendencias"].append("não foi possível conferir a revisão. Consulte status na pasta de origem")
        return f
    f.update(
        {
            k: rel[k]
            for k in (
                "revisao",
                "pendencias",
                "validacoes_pendentes",
                "situacao",
                "aceite",
                "etapas",
                "cobertura",
                "risco",
                "criterios",
            )
        }
    )
    f.update(mudancas)
    if f["indice_alterado"] and f["disco_difere_do_indice"]:
        pendente(f, "o índice difere do disco testado. Confira o que vai entrar no commit")
    vigencia(f, e, events)
    return f


def conferir_integracao(frentes, integrada, projetos, vinculos):
    if not integrada or "revisao" not in integrada:
        return
    alvo = projetos[vinculos[INTEGRACAO]["escopo"]]
    for f in frentes:
        nome = f["nome"]
        if "revisao" not in f:
            pendente(integrada, f"{nome} sem revisão disponível para comparar")
            continue
        origem = projetos[vinculos[nome]["escopo"]]
        if origem.scope == alvo.scope:
            continue
        if origem.head == "inicial" or f["indice_alterado"] or f["disco_difere_do_indice"]:
            pendente(integrada, f"há alterações locais em {nome} sem incorporação verificável")
        elif (
            alvo.head == "inicial"
            or git(alvo.root, "merge-base", origem.head, alvo.head, optional=True)
            != origem.head.encode()
        ):
            pendente(
                integrada,
                f"a revisão de {nome} não foi incorporada à integração ou não pôde ser confirmada",
            )


def atual(p, foto):
    try:
        agora = Projeto(p.root)
        return agora.scope == p.scope and agora.repo == p.repo and agora.snapshot() == foto
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False


def retomar(db, p, a):
    versao = db.execute("PRAGMA data_version").fetchone()
    e = selecionar(db, a.id, a.listar)
    if "entregas" in e:
        return e
    vinculos = e["vinculos"]
    projetos = pastas(p, {x["escopo"] for x in vinculos.values()})
    cache = {}
    itens = {
        nome: avaliar_frente(db, v, e, p, projetos, cache, a.locais) for nome, v in vinculos.items()
    }
    integrada = itens.pop(INTEGRACAO, None)
    frentes = list(itens.values())
    conferir_integracao(frentes, integrada, projetos, vinculos)
    pendencias = []
    if e["arquivada"]:
        pendencias.append("entrega arquivada. Reabra para continuar")
    plano = planejamento.analisar(e, frentes, a.locais)
    pendencias.extend(plano["pendencias"])
    if not frentes and not plano["atribuicoes"]:
        pendencias.append("vincule uma tarefa à entrega")
    for f in frentes + ([integrada] if integrada else []):
        pendencias.extend(f"{f['nome']} · {motivo}" for motivo in f["pendencias"])
    if len(frentes) > 1 and not integrada:
        pendencias.append("vincule uma tarefa de integração com --integracao e teste o conjunto")
    if any(not atual(projetos[scope], dados[1]) for scope, dados in cache.items()):
        raise ValueError("Uma revisão mudou durante a consulta. Repita retomar.")
    sugestoes = aprendizado.sugerir(
        db, " ".join([e["objetivo"], e["decisao"] or "", *[f.get("objetivo", "") for f in frentes]])
    )
    if db.execute("PRAGMA data_version").fetchone() != versao:
        raise ValueError("Outra sessão atualizou o diário durante a consulta. Repita retomar.")
    return dict(
        entrega=e["id"],
        objetivo=e["objetivo"],
        decisao=e["decisao"],
        arquivada=e["arquivada"],
        plano=plano,
        sugestoes=sugestoes,
        frentes=frentes,
        integracao=integrada,
        situacao="pendente" if pendencias else "verificação local concluída",
        pendencias=pendencias,
        proxima=pendencias[0]
        if pendencias
        else "apresentar as evidências e os limites. A verificação não concede aceite ou publicação",
    )


def exibir(rel):
    if "entregas" in rel:
        for e in rel["entregas"]:
            print(e["id"], "· arquivada ·" if e["arquivada"] else "· ativa ·", e["objetivo"])
    else:
        print(rel["entrega"], "·", rel["situacao"], "·", rel["objetivo"])
        if rel["decisao"]:
            print("Decisão vigente ·", rel["decisao"])
        planejamento.exibir(rel["plano"])
        for sugestao in rel["sugestoes"]:
            print("Prática sugerida ·", sugestao)
        grupo = rel["frentes"] + ([rel["integracao"]] if rel["integracao"] else [])
        for f in grupo:
            local = "nesta pasta" if f["atual"] else "contexto " + f["contexto"]
            if "branch" in f:
                local += " · " + f["branch"]
            print(f"{f['nome']} · {f['tarefa']} · {local} · {f['situacao']}")
            print("  ", f.get("objetivo", "tarefa indisponível"))
            if "revisao" in f:
                rev = f["revisao"]
                print(
                    "  HEAD",
                    rev["commit"][:12],
                    "· disco",
                    rev["sha256"][:12],
                    "· difere do índice" if f["disco_difere_do_indice"] else "",
                )
            for suite, prova in f.get("provas", {}).items():
                print(
                    "  ",
                    suite,
                    "·",
                    prova["revisao"]["sha256"][:12],
                    "·",
                    f.get("etapas", {}).get(suite, "sem conferência atual"),
                )
            if f.get("nota"):
                print("  Nota ·", f["nota"])
            if "aceite" in f:
                print("  Aceite humano ·", f["aceite"])
            for motivo in f["pendencias"]:
                print("  Falta ·", motivo)
    print("Próxima ação ·", rel["proxima"])
