"""Prova de mutação em duas cópias de fontes sintéticas. Não isola código hostil."""

import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path, PureWindowsPath

_TRUNCATED = "[saída truncada]\n"
_LIMIT = 512 * 1024
_SOURCE = {".py", ".js", ".jsx", ".cjs", ".mjs", ".ts", ".tsx", ".mts", ".cts"}
_SENSITIVE = re.compile(
    r"(^|[._-])(data|dados|private|privado|secrets?|segredos?|env|certs?|certificates?|"
    r"credentials?|credenciais|passwords?|senhas?|tokens?|keys?|chaves?|node_modules|venv)([._-]|$)",
    re.I,
)
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)
_SECRET = re.compile(
    rb"-----BEGIN [^\r\n]*PRIVATE KEY-----|"
    rb"\b(?:password|passwd|senha|api[_-]?key|access[_-]?token|secret)\s*[:=]\s*['\"][^'\"]+",
    re.I,
)
_ASSERT = re.compile(r"^[ \t]*(?:[E#][ \t]+)?AssertionError(?: \[ERR_ASSERTION\])?:[ \t]*(.*)$", re.M)
_TRACE = re.compile(
    r"^Traceback \(most recent call last\):|^E[ \t]+AssertionError:|^(?:# )?[ \t]+at .+",
    re.M,
)
_OTHER = re.compile(
    r"^[ \t]*(?:[E#][ \t]+)?(?:(?!AssertionError)[\w.]+(?:Error|Exception|TimeoutExpired)\b"
    r"|ERROR\b|FAILED \(.*errors=|fatal:|Segmentation fault|Traceback.*during handling)",
    re.M,
)


def _windows_worker(argv: list[str]) -> int:
    """O próprio worker entra no job ANTES do teste. Fechar o worker encerra a árvore."""
    import ctypes as c
    from ctypes import wintypes as w

    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Os seis primeiros campos agregados
    # representam JOBOBJECT_BASIC_LIMIT_INFORMATION até SchedulingClass.
    class Limits(c.Structure):
        _fields_ = [
            ("times", c.c_longlong * 2),
            ("flags", w.DWORD),
            ("sizes", c.c_size_t * 2),
            ("processes", w.DWORD),
            ("affinity", c.c_size_t),
            ("priorities", w.DWORD * 2),
            ("io_counters", c.c_ulonglong * 6),
            ("memory", c.c_size_t * 4),
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    limits = Limits()
    limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not job or not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)):
        return 125
    if not kernel.AssignProcessToJobObject(job, w.HANDLE(-1)):  # GetCurrentProcess()
        return 125
    # O único handle do job fica aberto até este processo terminar, inclusive
    # em timeout. Nenhum filho precisa herdar ou conhecer o handle.
    try:
        return subprocess.call(argv, stdin=subprocess.DEVNULL, shell=False)
    except OSError:
        return 125


def run_command(argv: list[str], cwd: Path, env: dict[str, str], timeout: int) -> tuple[int, str]:
    """Comando confiável, sem shell. Retorna código e final da saída para triagem local.

    O chamador fornece o ambiente e deve manter argumentos e saída fora de logs.
    Propaga TimeoutExpired e OSError. Não muda a configuração da máquina.
    """
    if not argv or not argv[0]:
        raise OSError("Falta o executável.")
    if os.path.dirname(argv[0]):
        executable = shutil.which(str((cwd / argv[0]).absolute()))
    else:
        # Windows pode procurar o nome simples primeiro na pasta do projeto.
        # Restrinja a busca implícita a diretórios absolutos do PATH fornecido.
        dirs = (Path(p.strip('"')) for p in env.get("PATH", os.defpath).split(os.pathsep))
        executable = next(
            (found for d in dirs if d.is_absolute() and (found := shutil.which(str(d / argv[0])))),
            None,
        )
    if not executable or (os.name == "nt" and Path(executable).suffix.lower() != ".exe"):
        raise OSError("Executável indisponível ou não suportado.")
    args = [str(Path(executable).absolute()), *argv[1:]]
    if os.name == "nt":
        # Python em modo isolado não procura módulos no diretório do projeto.
        # Evita o redirecionador de um venv, que deixaria um worker órfão ao
        # interromper apenas o redirecionador.
        python = getattr(sys, "_base_executable", None) or sys.executable
        args = [python, "-I", "-B", "-S", str(Path(__file__).resolve()), "--worker", *args]
    # Drene a saída enquanto o processo roda. Retenha apenas o resumo final,
    # sem criar arquivos de log ou crescer indefinidamente em memória.
    tail = bytearray()
    drained = threading.Event()

    def drain(stream):
        try:
            while block := stream.read(65536):
                tail.extend(block)
                del tail[: -(_LIMIT + 1)]
            drained.set()
        except OSError:
            pass  # O chamador descarta a prova sem saída confiável.

    with subprocess.Popen(
        args,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        shell=False,
        env=env,
        bufsize=0,
        start_new_session=os.name != "nt",
    ) as proc:
        reader = threading.Thread(target=drain, args=(proc.stdout,), daemon=True)
        try:
            reader.start()
            status = proc.wait(timeout=timeout)
        finally:
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if reader.ident is not None:
                reader.join(timeout=2)
        if not drained.is_set():
            raise OSError("Não foi possível concluir a leitura da saída.")
    prefix = _TRUNCATED if len(tail) > _LIMIT else ""
    return status, prefix + tail[-_LIMIT:].decode("utf-8", errors="replace")


def _relative(name: str) -> Path:
    parts = name.replace("\\", "/").split("/")
    if any(
        not p
        or p.startswith(".")
        or p.endswith((".", " "))
        or ":" in p
        or "~" in p
        or _RESERVED.match(p)
        or _SENSITIVE.search(p)
        or any(ord(ch) < 32 for ch in p)
        for p in parts
    ):
        raise ValueError
    path = Path(*parts)
    if path.suffix.lower() not in _SOURCE:
        raise ValueError
    return path


def _ordinary(path: Path) -> os.stat_result:
    info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError
    return info


def _read(root: Path, path: Path) -> bytes:
    current = root
    for part in path.parts:
        current /= part
        info = _ordinary(current)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024 * 1024:
        raise ValueError
    with current.open("rb") as file:
        if not os.path.samestat(info, os.fstat(file.fileno())):
            raise ValueError
        data = file.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024 or b"\x00" in data or _SECRET.search(data):
        raise ValueError
    data.decode("utf-8")
    return data


def _substitute(original: bytes, line: int, before: str, after: str) -> bytes:
    if not before or before == after or "\n" in before + after or "\r" in before + after:
        raise ValueError
    lines = original.decode("utf-8").splitlines(keepends=True)
    if not 1 <= line <= len(lines):
        raise ValueError
    text = lines[line - 1]
    if before not in text or text.index(before) != text.rindex(before):
        raise ValueError
    lines[line - 1] = text.replace(before, after, 1)
    result = "".join(lines).encode("utf-8")
    if b"\x00" in result or _SECRET.search(result):
        raise ValueError
    return result


def _trial(base: Path, sources: dict[Path, bytes], command: list[str], timeout: int) -> tuple[int, str]:
    work, home = base / "work", base / "home"
    home.mkdir(parents=True)
    for path, content in sources.items():
        dest = work / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as file:
            file.write(content)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "SYSTEMDRIVE") if k in os.environ}
    env.update(
        {
            k: str(home)
            for k in ("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA")
        }
    )
    env.update(
        PYTHONNOUSERSITE="1",
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        NO_COLOR="1",
        NODE_DISABLE_COLORS="1",
    )
    code, output = run_command(command, work, env, timeout)
    if output.startswith(_TRUNCATED) or any(_read(work, p) != b for p, b in sources.items()):
        raise ValueError
    return code, output


def _pending(reason: str) -> dict:
    return {"status": "inconclusiva", "motivo": reason}


def mutate(
    root: Path,
    files: list[str],
    target: str,
    line: int,
    before: str,
    after: str,
    command: list[str],
    expected: str,
    timeout: int,
) -> dict:
    """Troca literal única na linha indicada (a partir de 1).

    Use uma mensagem exclusiva, ex. assert aceita(5, 5), 'LIMITE_SALDO'.
    A detecção exige baseline limpa e uma única AssertionError com a mensagem
    exata na mutante. Código confiável e sintético apenas. Não é sandbox.
    """
    if not expected.strip() or not expected.isprintable() or len(expected) > 200 or timeout <= 0:
        return _pending("Informe uma mensagem de asserção específica e prazo positivo.")
    if not command or not re.fullmatch(
        r"(?:python(?:\d+(?:\.\d+)?)?|node(?:js)?)(?:\.exe)?", PureWindowsPath(command[0]).name, re.I
    ):
        return _pending("Use Python ou Node diretamente, sem shell.")
    if any(
        PureWindowsPath(arg).anchor
        or ".." in PureWindowsPath(arg).parts
        or arg in {"-c", "-e", "--eval", "--print"}
        for arg in command[1:]
    ):
        return _pending("Execute o teste por caminhos relativos da cópia.")
    try:
        if not stat.S_ISDIR(_ordinary(root).st_mode) or len(files) > 100:
            raise ValueError
        root = root.resolve(strict=True)
        if Path(tempfile.gettempdir()).resolve().is_relative_to(root):
            raise ValueError
        path = _relative(target)
        sources = {}
        total = 0
        for name in [target, *files]:
            rel = _relative(name)
            if rel not in sources:
                sources[rel] = _read(root, rel)
                total += len(sources[rel])
                if total > 4 * 1024 * 1024:
                    raise ValueError
        changed = _substitute(sources[path], line, before, after)
        with tempfile.TemporaryDirectory(prefix="prova-mut-") as tmp:
            code, out = _trial(Path(tmp) / "original", sources, command, timeout)
            if code != 0 or expected in out or _ASSERT.search(out) or _OTHER.search(out):
                return _pending("O teste original falhou ou já apresentou sinal de erro.")
            code, out = _trial(Path(tmp) / "mutante", {**sources, path: changed}, command, timeout)
            if any(_read(root, p) != b for p, b in sources.items()):
                return _pending("As fontes mudaram durante a prova.")
            if _OTHER.search(out):
                return _pending("O teste apresentou outro erro além da regra avaliada.")
            failures = _ASSERT.findall(out)
            if code == 0 and not failures:
                return {"status": "sobreviveu", "motivo": "O teste continuou verde após a troca."}
            if code == 1 and _TRACE.search(out) and [m.strip() for m in failures] == [expected]:
                return {
                    "status": "detectada",
                    "motivo": "A asserção prevista falhou apenas na cópia alterada.",
                }
            return _pending("A falha não corresponde a uma única asserção esperada.")
    except subprocess.TimeoutExpired:
        return _pending("Tempo esgotado durante a prova.")
    except (OSError, ValueError, OverflowError):
        return _pending("Confira fontes, caminhos, trecho único, comando e integridade das cópias.")


if __name__ == "__main__" and sys.argv[1:2] == ["--worker"] and os.name == "nt":
    raise SystemExit(_windows_worker(sys.argv[2:]))
