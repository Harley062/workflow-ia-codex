"""Mesmas regras de conferência para a tarefa individual e cada frente de uma entrega."""

import vulnerabilidades as osv
from documentos import conferir_docs
from provas import avaliar
from seguranca import analisar


class Conferencia:
    def __init__(self, projeto, locais=False):
        self.projeto = projeto
        self.locais = locais
        self.triagens = {}
        self.paginas = {}

    def seguranca(self, events):
        base = events[0].get("commit", "inicial")
        if base not in self.triagens:
            self.triagens[base] = analisar(self.projeto, base, self.locais)
        return self.triagens[base]

    def verificar(self, events, snap, paginas=()):
        sec = self.seguranca(events)
        result = avaliar(events, snap, exige_revisao=bool(sec["revisar"]))
        result["seguranca"] = sec
        result["pendencias"][:0] = sec["pendencias"]
        osv.integrar(result, osv.estado_osv(events, snap, "dependências" in sec["revisar"]))
        base = events[0].get("commit", "inicial")
        key = (base, tuple(paginas))
        if key not in self.paginas:
            self.paginas[key] = conferir_docs(self.projeto, paginas, base)
        docs = self.paginas[key]
        result.update(documentos=docs["documentos"], links=docs["links"])
        result["pendencias"].extend(docs["pendencias"])
        if result["pendencias"]:
            result.update(situacao="pendente", proxima=result["pendencias"][0])
        return result
