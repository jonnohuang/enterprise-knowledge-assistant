# Network security hardening

## Source lines 62 to 65

TLS uses key pairs and signed X.509 certificates to protect HTTP, IIOP, LDAP, IBM MQ, JDBC, and messaging traffic among Open Liberty messaging engines, J2C, and SOAP traffic.
The default TLS configuration is simple to configure, but it is not suitable for use in production because it generates a self-signed certificate.
The automatically generated certificate is convenient for development purposes, but a certificate that's used in production must be signed by a trusted authority, such as Verisign.
If you use SSO for user authentication, all SSO endpoint URLs must use the HTTPS protocol, and the client must check the TLS server certificate.

## Source lines 109 to 112

The `trusted` attribute on the `webContainer` configuration element enables the application server to use inbound private headers from the web server plug-in.
By default, the `trustedHeaderOrigin` attribute on the `httpDispatcher` configuration element is set to the value of `*` so that all non-sensitive private headers are trusted from any host.
However, when the `trusted` attribute on the `webContainer` configuration element is set to the value of `false`, the configurations of the `trustedHeaderOrigin` attribute and the `trustedSensitiveHeaderOrigin` attribute are overridden.
These configurations are overridden so that no inbound private headers are processed, which secures the network against attackers that can connect directly to the application server and bypass the web server.

## Source lines 135 to 138

As a best practice, replace LTPA keys regularly.
Replacing LTPA keys regularly reduces the risk vector in which a bad actor is able to access a copy of a file and decrypt its contents.
To replace the keys, delete the `ltpa.keys` file and wait for the server to automatically regenerate them.
Then, copy the new keys file to the file systems for other servers that share the keys.
