-- 0049: the Tailscale door is no longer one Enroll node sets up or a node's
-- row switches, so a node enrolled with one keeps no door on its record:
-- the row offers no switch it could not answer. Tailscale stays on the
-- machine as it is, logged in to the tailnet, and `tailscale down` there
-- shuts it. A node enrolled through a WireGuard tunnel keeps its record as
-- it is: it goes on dialing in through the tunnel, answered on the agent's
-- API alone from its address there, and enrolls again over the LAN or a
-- public hostname. Idempotent: a second run finds no such door.

UPDATE nodes SET config = json_remove(config, '$.door')
 WHERE kind = 'agent' AND json_extract(config, '$.door.kind') = 'tailscale';
