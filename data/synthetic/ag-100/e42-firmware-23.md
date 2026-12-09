# E42 runbook for firmware 2.3

## Symptom
E42 means the active uplink template was compiled against an older port map. Confirm the fault appeared after a template or port role change.

## Resolution
In the support console, choose Validate under Uplink Templates. Review the port map diff and schedule activation of the newly validated template. Confirm the active revision matches the validated revision and E42 clears.

## Escalation
If validation fails, leave the active profile in place and send the validation reason and revision labels to the network owner.
