"""One key read by name from a file of NAME=value lines, such as .env.evals (git-ignored). The runner reads it in its own
process, once, when the run asks for it. A key's value is never in a message, an answer or a kept file."""
from pathlib import Path


def read(name: str, path: Path | str) -> str:
    """The value of the line NAME=value. A KeyError names the file or the line that is missing, never a value."""
    path = Path(path)
    if not path.is_file():
        raise KeyError(f"{path.name} is not there: the runs read their keys from it")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith(name + "="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if value:
                return value
    raise KeyError(f"{name} is not in {path.name}, or it is empty")
