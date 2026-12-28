"""Indícios locais. Nunca retorne o valor, a linha completa ou os argumentos."""

import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit


def origem(url):
    if re.fullmatch(r"git@[\w.-]+:[^\s?#]+", url):
        url = "ssh://" + url.replace(":", "/", 1)
    try:
        u = urlsplit(url)
        if u.scheme not in ("ssh", "https") or u.port not in (None, 22, 443) or not u.hostname:
            return None
        partes = u.path.strip("/").lower().removesuffix(".git").split("/")
        if len(partes) < 2 or any(not re.fullmatch(r"[\w.-]+", p) or p in (".", "..") for p in partes):
            return None
        return u.hostname.lower() + "/" + "/".join(partes)
    except ValueError:
        return None


# Nada é validado com provedores. Não confunda uma referência explícita
# a uma variável com uma credencial literal.
CREDENCIAL = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]{1,32} )?PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_|github_pat_|glpat-|sk-(?:proj-|live-|test-)?|xox[baprs]-)[\w-]{16,}|"
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"\bBearer[ \t]+[A-Za-z0-9._~+/-]{16,}|"
    r"\b[a-z][a-z0-9+.-]{1,25}://[^\s/@:'\"<>]{1,128}:[^\s/@'\"<>]{1,512}@|"
    r"""(?<![a-z0-9])(?:api[_-]?key|(?:access|private|refresh|auth)[_-]?token|token|"""
    r"""(?:client[_-]?)?secret(?:[_-]?key)?|senha|password|passwd|pwd)["']?[ \t]*[:=][ \t]*"""
    r"""["'](?!\$|\{\{|<)[^'"\r\n]+["']""",
    re.I,
)
CAMPO = re.compile(
    r"^[ \t-]*(?:[A-Z0-9]+[_-]){0,5}(?:API[_-]?KEY|TOKEN|SECRET|SENHA|PASSWORD|PASSWD|PWD)"
    r"[ \t]*[:=][ \t]*([^\s#'\"$<>{}\[\](),;]{5,})[ \t]*(?:#.*)?\r?$",
    re.I | re.M,
)


def configuracao(nome):
    arquivo = PurePosixPath(nome.lower())
    return arquivo.suffix in {
        ".yml",
        ".yaml",
        ".toml",
        ".ini",
        ".cfg",
        ".properties",
        ".env",
    } or arquivo.name.startswith((".env", "dockerfile"))


def credencial(texto, *, campos=True):
    if CREDENCIAL.search(texto):
        return True
    return campos and any(
        not m[1]
        .lower()
        .startswith(("process.env.", "os.environ", "settings.", "config.", "env.", "self."))
        for m in CAMPO.finditer(texto)
    )


SIGILO = re.compile(
    r"(?:^|/)(?:\.env(?:$|[._-])|\.npmrc$|\.pypirc$|\.docker/config\.json$|\.netrc$|\.git-credentials$|\.pgpass$|"
    r"\.ssh/|\.aws/|\.gnupg/|id_(?:rsa|dsa|ecdsa|ed25519)$|(?:credentials?|credenciais|"
    r"secrets?|segredos?|service[_-]?account)(?:[./_-]|$))|"
    r"\.(?:pfx|p12|pkcs12|key|pem|jks|keystore|kdbx|ppk|der|crt|cer)$"
)
MODELO = re.compile(r"(?:^|/)\.env\.(?:example|sample|template|exemplo)$")
PACOTES = set(
    "package.json package-lock.json npm-shrinkwrap.json yarn.lock pnpm-lock.yaml bun.lock bun.lockb "
    "pyproject.toml poetry.lock uv.lock pipfile pipfile.lock setup.py setup.cfg pdm.lock "
    "cargo.toml cargo.lock go.mod go.sum composer.json composer.lock gemfile gemfile.lock "
    "pom.xml build.gradle build.gradle.kts packages.lock.json directory.packages.props "
    "pubspec.yaml pubspec.lock mix.lock deno.json deno.lock package.swift package.resolved "
    "gradle.lockfile buildscript-gradle.lockfile pylock.toml gems.locked".split()
)
ACESSO = re.compile(
    r"(?:^|[/_.-])(?:auth(?:entication|orization|z|n)?|login|roles?|oauth\d*|jwt|rbac|acl|"
    r"permissions?|permiss\w*|autentica\w*|autoriza\w*|tenants?|sessions?|sessao|policy|policies|"
    r"security|seguranca|middleware|cors|csrf|tokens?)(?:[/_.-]|$)"
)
OPERACAO = re.compile(
    r"(?:^|/)(?:\.github/(?:workflows|actions)/|\.gitlab(?:-ci|/)|\.circleci/|\.codex/|\.agents/|"
    r"agents(?:\.override)?\.md$|skill\.md$|\.gitmodules$|dockerfile|(?:docker-)?compose[.-]|"
    r"jenkinsfile|makefile|deploy(?:ment)?[./_-]|infra/|k8s/|terraform/)|\.(?:tf|bicep)$"
)


def protegido(nome):
    nome = nome.lower()
    return bool(SIGILO.search(nome) and not MODELO.search(nome))


def temas(nome):
    segmentado = re.sub(r"(?<=[a-z])(?=[A-Z])", "-", nome).lower()
    nome = nome.lower()
    arquivo = PurePosixPath(nome).name
    if (
        arquivo in PACOTES
        or arquivo.endswith((".csproj", ".fsproj", ".vbproj"))
        or re.fullmatch(r"(?:requirements|constraints)[\w.-]*\.(?:txt|in)", arquivo)
        or re.search(r"(?:^|/)requirements/.*\.(?:txt|in)$", nome)
    ):
        yield "dependências"
    if ACESSO.search(nome) or ACESSO.search(segmentado):
        yield "controle de acesso"
    if OPERACAO.search(nome):
        yield "publicação e automação"
    if re.search(r"(?:^|/)(?:migrations?|migracoes|schema)/|\.(?:sql|prisma)$", nome):
        yield "dados e migrações"
    if MODELO.search(nome):
        yield "modelo de configuração"


CODIGO = {
    "execução de código": re.compile(
        r"\b(?:eval|exec|os\.system|child_process\.exec|execSync|Invoke-Expression)\s*\(|"
        r"\bshell\s*=\s*True\b|\b(?:pickle|dill|yaml)\.loads?\s*\("
    ),
    "validação de transporte": re.compile(
        r"\b(?:verify|rejectUnauthorized|check_hostname)\s*[:=]\s*false\b|"
        r"\bCERT_NONE\b|\bInsecureSkipVerify\s*:\s*true\b",
        re.I,
    ),
    "consulta dinâmica": re.compile(
        r"\b(?:execute|executemany|query|raw)\s*\(\s*(?:f['\"]|\x60[^;\n]{0,400}\$\{|"
        r"""['"][^;\n]{0,400}['"]\s*(?:\+|%|\.format\())""",
        re.I,
    ),
    "renderização de HTML": re.compile(r"\bdangerouslySetInnerHTML\b|\.innerHTML\s*=|\bv-html\s*="),
}
