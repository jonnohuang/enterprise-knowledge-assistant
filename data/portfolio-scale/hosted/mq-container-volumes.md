# IBM MQ container persistence and read-only root

## Persistent queue manager storage

The default IBM MQ container can lose its queue-manager configuration and messages when the container is replaced. Mount a persistent volume at `/mnt/mqm` to retain that data across container instances. The container makes the MQ data available under `/var/mqm`.

## Read-only container root

IBM MQ supports a read-only container root starting at version 9.3.4.0. Specify the read-only container option and supply writable volumes at `/mnt/mqm` for queue-manager data, `/run` for runtime files, and `/tmp` for diagnostic data.
