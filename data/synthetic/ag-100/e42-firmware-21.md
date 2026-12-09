# E42 runbook for firmware 2.1

## Symptom
E42 indicates the uplink profile references a disabled heartbeat lane. The active profile can remain loaded while the lane is disabled.

## Resolution
Check the heartbeat lane assignment under Uplink Diagnostics. Ask the network owner to approve assigning an enabled lane and reapply the uplink profile in the maintenance window. Confirm two successful heartbeat intervals before resolving the incident.
