"""Decida sobre um PreToolUse local. Nunca execute ou reproduza a entrada do agente."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sinais import configuracao, credencial, origem, protegido  # noqa: E402


def chave(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def repositorio(git, cwd):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "PATHEXT",
            "SYSTEMROOT",
            "WINDIR",
            "SYSTEMDRIVE",
            "HOME",
            "USERPROFILE",
            "LANG",
            "LC_ALL",
        }
    }
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")
    r = subprocess.run(
        [git, "-c", "core.fsmonitor=false", "-C", str(cwd), "remote", "get-url", "origin"],
        cwd=HERE,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=3,
        shell=False,
    )
    if r.returncode:
        return None
    return origem(r.stdout.decode("utf-8", "replace").strip())


def selecionado(config, folder):
    if os.name == "nt" and isinstance(folder, str) and re.match(r"^\\\\\?\\[A-Za-z]:\\", folder):
        folder = folder[4:]
    if not isinstance(folder, str) or not folder or folder.startswith(("\\\\", "//")):
        return False
    cwd = Path(folder)
    if not cwd.is_absolute():
        return False
    if chave(os.path.normcase(str(cwd.resolve()))) in config["pastas"] and not (cwd / ".git").exists():
        return True
    remote = repositorio(config["git"], cwd)
    if not remote:
        return False
    return (
        chave(remote) in config["repositorios"]
        or chave("/".join(remote.split("/")[:2])) in config["grupos"]
    )


PRIVADO = re.compile(
    r"(?:^|[/\\\s'\"=:])(?:\.env(?:$|[._\s'\";/\\-])|\.npmrc\b|\.netrc\b|\.pypirc\b|"
    r"\.git-credentials\b|\.ssh[/\\]|\.aws[/\\]|\.gnupg[/\\]|id_(?:rsa|ed25519|ecdsa)\b)|"
    r"\.(?:pem|key|pfx|p12|jks|kdbx|ppk)\b|"
    r"\bgit\s+credential\s+fill\b|\bprintenv\b|\b(?:dir|ls|gci|get-childitem)\s+env:|"
    r"\b(?:gh|glab)\s+auth\s+token\b",
    re.I,
)
DESTRUTIVO = re.compile(
    r"\bgit\b[^\n;&|]{0,300}\b(?:reset\s+--hard\b|clean\s+[^\n;&|]{0,80}-(?:\w*f\w*|-force)\b|"
    r"push\b[^\n;&|]{0,240}(?:\s-(?:\w*f\w*|-force(?:-with-lease)?|-mirror|-delete)\b|\s\+))|"
    r"(?:^|[\s;&|])(?:rm|rmdir|rd|del|remove-item)\b[^\n;&|]{0,300}(?:\s-(?:[fiv]*r[fiv]*|recurse|-recursive)\b|\s/s\b)|"
    r"\b(?:terraform\s+destroy|kubectl\s+delete|docker\s+(?:system|volume)\s+prune)\b|"
    r"\b(?:drop\s+(?:table|database|schema)|truncate\s+table)\s+",
    re.I,
)
INDIRETO = re.compile(
    r"\b(?:curl|wget|invoke-webrequest|invoke-restmethod|irm|iwr)\b[^\n;&|]{0,800}\|"
    r"\s*(?:sudo\s+)?(?:sh|bash|zsh|pwsh|powershell|iex|invoke-expression)\b|"
    r"\b(?:powershell|pwsh)(?:\.exe)?\b[^\n;&|]{0,128}\s-(?:enc|encodedcommand)\b|"
    r"--dangerously-bypass-(?:hook-trust|approvals-and-sandbox)\b",
    re.I,
)
PUBLICAR = re.compile(
    r"\b(?:git\s+push|(?:npm|pnpm|cargo)\s+publish|(?:gh\s+pr|glab\s+mr)\s+merge|"
    r"kubectl\s+apply|terraform\s+apply|docker\s+push|deploy)\b",
    re.I,
)
ARQUIVO = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", re.M)


def analisar(tool, command):
    if not isinstance(command, str) or not command.strip():
        return "Entrada de ferramenta inválida. Confira a operação.", None
    if tool == "apply_patch":
        campos = False
        for line in command.splitlines():
            header = ARQUIVO.fullmatch(line)
            if header:
                name = header[1].strip().replace("\\", "/")
                if protegido(name):
                    return (
                        "O patch aponta para um arquivo sensível. Use o canal de configuração do projeto.",
                        None,
                    )
                campos = configuracao(name)
            # Trechos de contexto e remoções não devem impedir a correção.
            elif line.startswith("+") and credencial(line[1:], campos=campos):
                return (
                    "Possível credencial nas linhas adicionadas. Retire o valor antes de editar.",
                    None,
                )
    elif tool == "Bash":
        if (
            PRIVADO.search(command)
            or credencial(command, campos=False)
            or any(protegido(p.replace("\\", "/")) for p in re.split(r"[\s'\"=:;|&()<>]+", command) if p)
            or re.search(
                r"(?:^|[\s._-])(?:token|password|api[_-]?key|secret|senha|passwd)(?:=|\s+)[\w-]{6,}",
                command,
                re.I,
            )
        ):
            return "Possível exposição de credencial ou de arquivo privado. Use dados sintéticos.", None
        if DESTRUTIVO.search(command):
            return (
                "Operação destrutiva protegida. Preserve o estado e encaminhe a decisão ao responsável.",
                None,
            )
        if INDIRETO.search(command):
            return "Execução indireta ou desativação de proteção recusada. Revise a origem.", None
        if PUBLICAR.search(command):
            return (
                None,
                "Confira autorização, destino e revisão antes do efeito externo. O hook não concede autorização.",
            )
    return None, None


def decidir(config, event):
    if not isinstance(event, dict) or event.get("hook_event_name") != "PreToolUse":
        return None
    tool = event.get("tool_name")
    if tool not in ("Bash", "apply_patch") or not selecionado(config, event.get("cwd")):
        return None
    payload = event.get("tool_input")
    motivo, aviso = analisar(tool, payload.get("command") if isinstance(payload, dict) else None)
    if not motivo and not aviso:
        return None
    saida = dict(hookEventName="PreToolUse")
    if motivo:
        saida.update(permissionDecision="deny", permissionDecisionReason=motivo)
    else:
        saida["additionalContext"] = aviso
    return {"hookSpecificOutput": saida}


if __name__ == "__main__":
    try:
        dados = [(HERE / name).read_bytes() for name in ("gancho.py", "sinais.py", "escopo.json")]
        if HERE.name != chave("\n".join(v.hex() for v in dados)):
            raise ValueError("Cópia local alterada.")
        config = json.loads(dados[-1])
        event = json.load(sys.stdin.buffer)
        result = decidir(config, event)
        if result:
            print(json.dumps(result, ensure_ascii=True))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        # Uma falha de escopo não deve bloquear projetos de terceiros nem ecoar dados.
        print(
            json.dumps(
                {"systemMessage": "Não foi possível avaliar o hook local. Confira o escopo."},
                ensure_ascii=True,
            )
        )
