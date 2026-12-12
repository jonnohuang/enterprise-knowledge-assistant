# Password encryption limitations

## Source lines 13 to 14

Open Liberty supports Advanced Encryption Standard (AES) encryption for passwords that are stored in the `server.xml` file.
When you use this option for protecting passwords in the Open Liberty configuration, understand the limitations of the protection that AES encryption provides.

## Source lines 16 to 17

The Open Liberty `securityUtility encode` command uses AES-256 encryption when the `--encoding` option is set to `aes`. The default value for this option is `xor`. For AES decryption, Open Liberty supports AES-128 and AES-256.
Use `--encoding=aes-128` to encrypt with AES-128 for compatibility with server versions before 25.0.0.2.

## Source lines 19 to 21

Starting in version 26.0.0.3, the `securityUtility encode --encoding=aes` command no longer uses a default encryption key.
One of the following arguments must now be specified: `--key`, `--base64Key`, `--aesConfigFile`, or `--keyring`.
Previous versions allowed AES encoding without an explicit key, falling back to a built-in default.
