# Open Liberty InstantOn System Calls

## Source lines 16 to 16

The `criuRequiredSysCalls.json` file grants access to all the Linux system calls that are required by Checkpoint/Restore In Userspace (CRIU) to restore an InstantOn application process. You can assign this file to specify the policy for the container by using the Podman or Docker command options.

## Source lines 20 to 20

The following example shows a `criuRequiredSysCalls.json` file that grants the necessary access to restore an InstantOn application process.
