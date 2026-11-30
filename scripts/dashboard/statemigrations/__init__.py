"""The numbered migrations of /config: NNNN_name.py with run(ctx) for its
files, NNNN_name.sql for the database's schema, one sequence, run by
stateversion.py as an install's state moves.

Empty of them while every supported install is already at the floor
(stateversion.SUPPORTED_FROM): the next one is the floor's number plus one.
"""
