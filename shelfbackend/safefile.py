"""Saving files so that a power cut or crash never leaves a half-written one"""

import os
import tempfile


def write_atomically(path: str, text: str):
    """Write text to path through a temporary file next to it, which replaces path once it is
    on disk. path is then either the old file or the new one, never a mix of them. Each save has a
    temporary file of its own, so saves at the same time do not mix: the last one wins."""
    folder: str = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        # mkstemp makes it readable by the owner only, which a new file keeps. One that replaces
        # a file keeps the mode of that file.
        try:
            os.chmod(temporary, os.stat(path).st_mode & 0o777)
        except FileNotFoundError:
            pass
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    # The rename itself is on disk once the folder is
    try:
        folder_fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(folder_fd)
    except OSError:
        pass
    finally:
        os.close(folder_fd)

