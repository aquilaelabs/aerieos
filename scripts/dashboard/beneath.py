"""A write held inside a folder its caller names.

A space's tree is written by more than its owner: a node's sync, a job's
upload, a checkout. Any of them can leave a link where a folder was, and a
writer that checks a path and then opens it by that path writes wherever
the link leads by the time it opens. Here a path is walked a name at a
time from the folder's own open descriptor, no link followed by the
system: a link met on the way is read and walked the same way, so one
that stays inside the folder works as it always did and one that climbs
out of it, or names an absolute place, is refused (Outside). The file is
then made and renamed in the folder that walk ended in, by its descriptor,
so nothing that happens to the path meanwhile moves the write.
"""
import contextlib
import os
import threading


class Outside(OSError):
    """A path that leads out of the folder it was to stay in."""


# How many links one path may lead through: past it the path is a loop.
HOPS = 40
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _names(path):
    return [p for p in str(path).split("/") if p not in ("", ".")]


def folder(root, rel="", make=False, never=()):
    """An open descriptor of the folder `rel` under `root`, for the caller
    to close: `root` itself for "". Each folder on the way is made when
    `make` is set and it is missing. Raises Outside for a path that leaves
    `root` by a link or by .., or passes through a name in `never`, and the
    OSError of the walk otherwise (a file where a folder is wanted, a
    folder that is not there)."""
    stack = [os.open(root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0))]
    todo, hops = _names(rel), 0
    try:
        while todo:
            name = todo.pop(0)
            if name == "..":
                if len(stack) == 1:
                    raise Outside(f"{rel} leads out of {root}")
                os.close(stack.pop())
                continue
            if name in never:
                raise Outside(f"{rel} passes through {name}")
            try:
                fd = os.open(name, _DIR, dir_fd=stack[-1])
            except FileNotFoundError:
                if not make:
                    raise
                with contextlib.suppress(FileExistsError):
                    os.mkdir(name, dir_fd=stack[-1])
                fd = os.open(name, _DIR, dir_fd=stack[-1])
            except OSError as e:
                # Not a folder: a link is read and walked from here, and
                # anything else is the error it was.
                try:
                    target = os.readlink(name, dir_fd=stack[-1])
                except OSError:
                    raise e from None
                hops += 1
                if hops > HOPS or os.path.isabs(target):
                    raise Outside(f"{rel} leads out of {root}") from None
                todo[:0] = _names(target)
                continue
            stack.append(fd)
        return stack.pop()
    finally:
        for fd in stack:
            with contextlib.suppress(OSError):
                os.close(fd)


def _last(rel, never):
    head, _, name = str(rel).rpartition("/")
    if name in ("", ".", "..") or name in never:
        raise Outside(f"{rel} is not a file's name")
    return head, name


@contextlib.contextmanager
def replacing(root, rel, make=False, never=(), tmp=None, mode=None, keep_mode=False):
    """A file open for writing that takes the place of `rel` under `root`
    when the block ends, whole or not at all: written under the working
    name `tmp` in the same folder and renamed, both by the folder's
    descriptor (folder). Whatever is at the working name already goes
    first and is never written through. `mode` is the file's; with
    `keep_mode` it is the mode of the file being replaced, where there is
    one. A block that raises leaves nothing behind."""
    head, name = _last(rel, never)
    tmp = tmp or f".{name}.{os.getpid()}-{threading.get_ident()}.part"
    fd = folder(root, head, make=make, never=never)
    try:
        if keep_mode:
            with contextlib.suppress(OSError):
                mode = os.stat(name, dir_fd=fd).st_mode & 0o7777
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp, dir_fd=fd)
        out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), 0o666, dir_fd=fd)
        try:
            with os.fdopen(out, "wb") as f:
                yield f
                if mode is not None:
                    os.fchmod(f.fileno(), mode)
            os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp, dir_fd=fd)
            raise
    finally:
        os.close(fd)


def link(root, rel, target, make=False, never=()):
    """A link at `rel` under `root` that reads `target`, in place of the
    file or link there. Raises Outside for a target that names an absolute
    place or climbs out of `root` as the path reads, and IsADirectoryError
    where a folder is in its place."""
    head, name = _last(rel, never)
    climbs = os.path.normpath(os.path.join(head, str(target))).split("/")[0] == ".."
    if os.path.isabs(str(target)) or climbs:
        raise Outside(f"{rel} would lead out of {root}")
    fd = folder(root, head, make=make, never=never)
    try:
        # And as the folder really is: a link on the way to it (a/b/sub
        # that reads ../..) ends the walk higher than the path reads, and a
        # target counted from the path then climbed out from there.
        at = None
        with contextlib.suppress(OSError):
            at = os.path.relpath(os.readlink(f"/proc/self/fd/{fd}"), os.path.realpath(root))
        if at is not None and (at.split("/")[0] == ".." or os.path.normpath(os.path.join(at, str(target))).split("/")[0] == ".."):
            raise Outside(f"{rel} would lead out of {root}")
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=fd)
        os.symlink(target, name, dir_fd=fd)
    finally:
        os.close(fd)
