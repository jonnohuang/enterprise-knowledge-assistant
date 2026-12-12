# Bring your own AES-256 key for Liberty passwords

## Source lines 17 to 17

Liberty now allows you to provide a Base64-encoded 256-bit AES key for password encryption. This feature removes the need for Liberty to derive a key during startup, resulting in faster and more efficient password encryption.

## Source lines 21 to 21

Previously, Liberty supported the `wlp.password.encryption.key` property, which accepted a password and derived an AES key through a computationally intensive process. This derivation involved repeated hashing with a salt over many iterations, which added overhead during server startup.

## Source lines 23 to 23

Now, you can supply a pre-generated AES key directly. This eliminates the derivation step, resulting in faster startup times and improved runtime performance when encrypting and decrypting passwords.
