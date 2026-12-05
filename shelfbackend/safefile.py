"""Saving files so that a power cut or crash never leaves a half-written one"""

import os


def write_atomically(path: str, text: str):
    """Write text to path through a temporary file next to it, which replaces path once it is
    on disk. path is then either the old file or the new one, never a mix of them."""
    temporary = f"{path}.tmp"
    with open(temporary, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, path)
    # The rename itself is on disk once the folder is
    try:
        folder = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(folder)
    except OSError:
        pass
    finally:
        os.close(folder)
