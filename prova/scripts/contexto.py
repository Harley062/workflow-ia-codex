"""Identidade local, fotografia do código e diário de eventos."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from sinais import credencial, protegido, temas


def digest(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=1)
def git_local(path):
    dirs = (Path(p.strip('"')) for p in path.split(os.pathsep))
    binary = next(
        (
            found
            for d in dirs
            if d.is_absolute()
            and (found := shutil.which(str(d / ("git.exe" if os.name == "nt" else "git"))))
        ),
        None,
    )
    if not binary:
        raise ValueError("Git indisponível no caminho de executáveis.")
    return binary


def git(folder, *args, optional=False, entrada=None):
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
            "TMP",
            "TEMP",
            "TMPDIR",
            "XDG_CONFIG_HOME",
            "APPDATA",
            "LOCALAPPDATA",
        }
    }
    binary = git_local(env.get("PATH", os.defpath))
    env.update(
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    r = subprocess.run(
        [binary, "-c", "core.fsmonitor=false", "-C", str(folder), *args],
        capture_output=True,
        env=env,
        timeout=45,
        stdin=subprocess.DEVNULL if entrada is None else None,
        input=entrada,
    )
    if r.returncode and not optional:
        raise ValueError("Use uma pasta Git local acessível. Não foi possível consultar o repositório.")
    if r.returncode:
        return b""
    return r.stdout if entrada is not None else r.stdout.rstrip(b"\r\n")


def local(root, name):
    # Confere cada componente antes de entrar nele, sem seguir links ou junções.
    p = root
    info = root.lstat()
    if Path(name).anchor or ".." in Path(name).parts:
        raise OSError("Caminho fora da raiz.")
    for part in Path(name).parts:
        p = p / part
        info = p.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise OSError("Caminho redirecionado")
    return info


LIMITE = 32 * 1024 * 1024


def ler_fonte(root, name):
    info = local(root, name)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMITE:
        raise OSError("Fonte indisponível ou fora do limite.")
    with (root / name).open("rb") as f:
        if not os.path.samestat(info, os.fstat(f.fileno())):
            raise OSError("A fonte mudou.")
        data = f.read(info.st_size + 1)
    if len(data) != info.st_size:
        raise OSError("A fonte mudou de tamanho.")
    return info, data


def chave(path):
    return digest(os.fsencode(os.path.normcase(str(path.resolve()))))


class Projeto:
    def __init__(self, cwd):
        self.root = Path(os.fsdecode(git(cwd, "rev-parse", "--show-toplevel"))).resolve()
        common = git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir")
        self.repo = chave(Path(os.fsdecode(common)))
        self.tree = chave(self.root)
        self.branch = git(self.root, "symbolic-ref", "-q", "HEAD", optional=True) or b"HEAD"
        # Um diretório reaproveitado para outro remoto não herda o diário.
        remote = git(self.root, "remote", "get-url", "origin", optional=True)
        if remote:
            clean = remote.split(b"?", 1)[0].rsplit(b"@", 1)[-1]
            self.repo = digest(self.repo.encode() + clean)
        self.scope = digest(self.tree.encode() + self.branch)
        self.head = git(self.root, "rev-parse", "--verify", "HEAD", optional=True).decode() or "inicial"

    def paths(self):
        found = git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        return sorted(set(os.fsdecode(f) for f in found.split(b"\0") if f))

    def snapshot(self):
        h = hashlib.sha256()
        h.update(self.repo.encode() + self.scope.encode() + self.head.encode())
        # O índice pode divergir do que será testado no disco. Uma alteração
        # nele também invalida os pareceres, sem ler o conteúdo de arquivos privados.
        h.update(hashlib.sha256(git(self.root, "ls-files", "--stage", "-z")).digest())
        count = 0
        for name in self.paths():
            if not fonte(name):
                # Arquivos protegidos e formatos especiais nunca são abertos.
                # Somente os metadados dos que exigem revisão entram na foto.
                if protegido(name) or any(temas(name)):
                    try:
                        info = local(self.root, name)
                    except FileNotFoundError:
                        continue
                    except (OSError, RuntimeError):
                        raise ValueError("Caminho sensível indisponível ou vinculado.") from None
                    h.update(
                        os.fsencode(name)
                        + b"\0"
                        + str((info.st_mode, info.st_size, info.st_mtime_ns)).encode()
                    )
                continue
            try:
                meta, data = ler_fonte(self.root, name)
            except FileNotFoundError:
                continue
            except (OSError, RuntimeError):
                raise ValueError("Fonte indisponível, vinculada ou fora do limite de 32 MiB.") from None
            h.update(os.fsencode(name) + b"\0" + str(meta.st_mode).encode() + b"\0")
            h.update(hashlib.sha256(data).digest())
            count += 1
        if not count:
            raise ValueError("Nenhum arquivo de código ou documentação elegível no Git.")
        return {"sha256": h.hexdigest(), "arquivos": count, "commit": self.head}


SKIP = set(
    "data dados private secrets segredo segredos certs certificates certificados uploads backup backups .venv venv node_modules .git .ssh .aws .gnupg .env dist build coverage vendor .next".split()
)
EXT = set(
    "py pyi js jsx mjs cjs ts tsx mts cts php java kt kts groovy cs csproj fs sln go rs rb swift dart c cpp cc h hpp lua sql sh bat cmd ps1 psm1 psd1 vue svelte astro html htm css scss sass less md mdx rst toml yaml yml gradle proto graphql prisma tf bicep razor cshtml lock mod sum ex exs scala r".split()
)
MANIFEST = set(
    "package.json package-lock.json tsconfig.json jsconfig.json composer.json angular.json turbo.json deno.json global.json requirements.txt cmakelists.txt dockerfile makefile gemfile .gitignore .gitattributes".split()
)


def fonte(name):
    parts = Path(name.lower()).parts
    if (
        not parts
        or protegido(name)
        or any(
            x in SKIP
            or x.startswith(".env")
            or re.search(r"credential|password|secret|senha|token[_-]?priv|private[_-]?key", x)
            for x in parts
        )
    ):
        return False
    return (
        parts[-1] in MANIFEST
        or Path(parts[-1]).suffix[1:] in EXT
        or ("dependências" in temas(name) and parts[-1] != "bun.lockb")
        or parts[-1] in {".gitmodules", "jenkinsfile"}
        or parts[-1].startswith("dockerfile.")
    )


def resumo(s):
    s = s.strip()
    if (
        not 3 <= len(s) <= 400
        or credencial(s)
        or re.search(
            r"[\x00-\x1f\x7f]|https?://\S+@\S+|[\w.+-]+@[\w.-]+\.\w+|(?:\d[ .:/-]?){11}|-----BEGIN|<\?xml|(?:senha|secret|bearer|api[_-]?key|password|token)\s*[:= ]\s*\S+|(?:gh[pousr]_|github_pat_|sk-)[\w-]{12,}",
            s,
            re.I,
        )
    ):
        raise ValueError(
            "Use resumo técnico de 3 a 400 caracteres em uma linha, sem dados pessoais, XML ou credenciais."
        )
    return s


def diario(project, base):
    folder = (base / project.repo).resolve()
    if folder.is_relative_to(project.root):
        raise ValueError("Escolha uma pasta de estado fora do projeto.")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(folder / "eventos.sqlite3", timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS eventos(
        seq INTEGER PRIMARY KEY, escopo TEXT NOT NULL, tarefa TEXT NOT NULL,
        hora TEXT NOT NULL, tipo TEXT NOT NULL, dados TEXT NOT NULL)""")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS unico ON eventos(escopo,tarefa) WHERE tipo='nova'")
    return db


def anexar(db, scope, ticket, kind, **data):
    """Acrescenta um evento dentro da transação do chamador."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return db.execute(
        "INSERT INTO eventos(escopo,tarefa,hora,tipo,dados) VALUES(?,?,?,?,?)",
        (scope, ticket, now, kind, json.dumps(data, ensure_ascii=False)),
    ).lastrowid


def registrar(db, scope, ticket, kind, **data):
    with db:
        return anexar(db, scope, ticket, kind, **data)


def ler(db, scope, ticket=None):
    sql = "SELECT seq,tarefa,hora,tipo,dados FROM eventos WHERE escopo=?"
    params = [scope]
    if ticket:
        sql += " AND tarefa=?"
        params.append(ticket)
    return [
        dict(seq=n, id=t, hora=h, tipo=k, **json.loads(d))
        for n, t, h, k, d in db.execute(sql + " ORDER BY seq", params)
    ]


def referencias(proj, refs, commit):
    erros = []
    if commit and (not re.fullmatch("[0-9a-f]{7,40}", commit) or not proj.head.startswith(commit)):
        erros.append("commit citado não corresponde ao HEAD atual")
    files = set(proj.paths()) if refs else set()
    for i, ref in enumerate(refs, 1):
        name, _, line = ref.rpartition(":")
        name = Path(name.replace("\\", "/")).as_posix()
        match = re.fullmatch(r"([1-9][0-9]{0,8})(?:-([1-9][0-9]{0,8}))?", line)
        if name not in files or not fonte(name) or not match:
            erros.append(f"referência {i} inválida ou fora da cobertura")
            continue
        start, end = int(match[1]), int(match[2] or match[1])
        if end < start:
            erros.append(f"referência {i} com intervalo invertido")
            continue
        try:
            total = len(ler_fonte(proj.root, name)[1].splitlines())
        except (OSError, RuntimeError):
            erros.append(f"referência {i} indisponível")
            continue
        if end > total:
            erros.append(f"referência {i} termina na linha {end}, mas o arquivo tem {total}")
    return erros
