# Secure communication with Transport Layer Security (TLS)

## Source lines 19 to 20

You can enable TLS on your Open Liberty server to protect communications to and from applications on the server.
TLS helps ensure that sensitive data such as user passwords, credit card numbers, and other personal information can be transmitted securely between a client and server. It is also an important protocol for authenticated access to websites. Securing the transmission of authentication tokens such as JSON Web Tokens with TLS helps ensure that user credentials are not exposed as they are passed among different applications and services.

## Source lines 24 to 28

TLS provides end-to-end authentication, confidentiality, and data integrity for internet communications.
Before any data is sent between a client and server, TLS confirms that each party is who they claim to be through the exchange of asymmetrically encrypted keys and digitally signed certificates.
During the TLS handshake, the client and server agree on an encryption algorithm and a shared secret key that are used for that session only.
Any data that is transmitted is encrypted by using that algorithm and key, which only the communicating parties can access.
Furthermore, TLS-secured messages establish data integrity by creating a digital signature that the receiver uses to verify that a message was not tampered with during transmission.

## Source lines 32 to 35

The TLS handshake is a process by which a client and server set the terms for secure communications during a connection.
The handshake occurs before any data is exchanged.
Through this process, the client and server agree on a version of the TLS protocol, select cryptographic algorithms that are called cipher suites, and authenticate one another by exchanging and verifying digital certificates.
These digital certificates are data files that contain cryptographic keys and other identifying information about a client or server. TLS certificates are digitally signed by a certificate authority, which acts as a trusted third party that can verify the identity of the parties that are exchanging information.
