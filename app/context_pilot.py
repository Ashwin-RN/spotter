"""How a guide's file is read, and where the plateau review's is."""
from pathlib import Path


_CONTRACT = Path(__file__).resolve().parent.parent / "playbooks" / "plateau.md"


def guide_bytes(path: Path) -> bytes:
    """A guide file's bytes with every line ending as LF: the one way a guide file is read (the plateau review here,
    guide's topics in mcp_server, the guide's version in services/progress). A checkout can give the same file CRLF
    line endings (git on Windows): the guide's text and its version are the file's, never the checkout's. Only a line
    ending is changed; a carriage return that ends no line stays."""
    return path.read_bytes().replace(b"\r\n", b"\n")
