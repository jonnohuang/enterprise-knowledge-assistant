# Troubleshoot IBM MQ container startup

## AMQ7017

If an IBM MQ container reports AMQ7017, check the filesystem backing `/mnt/mqm`. A filesystem that IBM MQ cannot use can make the transaction log unavailable. Put the data on a supported filesystem. The MQ container guide recommends a Docker-managed volume over a bind-mounted directory.

## Entry point missing on a Windows-built image

An IBM MQ container built from a Windows checkout can report that its startup command is missing if Git changed Unix LF line endings to CRLF. Restore LF in the build inputs and rebuild the image.
