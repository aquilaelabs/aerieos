-- State 49 to 50: the editor extension no longer signs in, so its devices
-- (kind editor) are taken off every account's Signed in as you list, their
-- tokens with them: nothing answers one any more.
DELETE FROM devices WHERE kind = 'editor';
