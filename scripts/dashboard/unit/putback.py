"""A module configured for the length of one test: `configure(case, module,
**kw)` calls the module's own configure() and puts every name it set back as
the test ends, whichever those are. A file that configured devapp with a
fake job queue and put nothing back left that queue for every file run
after it in the same worker, which then failed on a queue with no
jobs_for and passed alone."""


def configure(case, module, **kw):
    was = dict(vars(module))
    module.configure(**kw)
    moved = [k for k, v in vars(module).items() if k not in was or was[k] is not v]

    def back():
        for k in moved:
            if k in was:
                setattr(module, k, was[k])
            elif hasattr(module, k):
                delattr(module, k)
    case.addCleanup(back)
