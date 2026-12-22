-- State 57 to 58: a node's Disable is folded into Pause new work. A node
-- could be drained (handed no new job) or disabled (off every picker,
-- handed no work or session): one intent under two names. A node stored
-- as disabled is paused, the state stored as draining, which now holds
-- new sessions off as well as new jobs; it is listed in the pickers again,
-- marked paused, and Take work again on its row puts it back.
UPDATE nodes SET state = 'draining' WHERE state = 'disabled';
