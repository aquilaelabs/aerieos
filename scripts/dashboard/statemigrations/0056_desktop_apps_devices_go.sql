-- State 49 to 50: the editor extension and the Windows companion no longer
-- sign in, so their devices (kinds editor and pc) are taken off every
-- account's Signed in as you list, their tokens with them: nothing answers
-- their sync, and the app that held a PC's token is gone.
DELETE FROM devices WHERE kind IN ('editor', 'pc');
