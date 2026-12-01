"""A folder of this user's own at a path that is known in advance.

A path under the shared temporary folder that anybody can guess is a path
anybody can put something at first: a link to a file of this user's, or a
folder of their own whose files this user would then read. What AerieOS
keeps at such a path it keeps in a folder made 0700, and it refuses one
that is a link, is not a folder, or belongs to another user. In a sticky
folder nobody else can swap a folder this user owns, so the check holds
for as long as the folder does.

    own_dir(path)     the folder, made where it is not there; PermissionError
                      where it is not this user's own
"""
import os
import stat


def own_dir(path):
    """`path` as a folder only this user writes: made 0700 (its parents as
    they come) where it is not there, closed to others where it is this
    user's and was open, and refused with PermissionError where it is a
    link, not a folder, or another user's. Returns the path."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid():
        raise PermissionError(f"{path} is not this user's own folder (a link, a file, or another user's): remove it and try again")
    if st.st_mode & 0o077:
        # By the folder itself, never by its name: O_NOFOLLOW refuses a link
        # put there since the look above.
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if os.fstat(fd).st_uid != os.geteuid():
                raise PermissionError(f"{path} is not this user's own folder: remove it and try again")
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
    return path
