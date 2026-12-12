# Automatic certificate management with ACME

## Source lines 15 to 15

The Automatic Certificate Management Environment (ACME) protocol automates the process of transport layer security (TLS) certificate issuance and verification. You can use the Open Liberty Automatic Certificate Management Environment (ACME) Support feature to automatically get a browser-trusted TLS certificate for domains on your server from an ACME certificate authority (CA).

## Source lines 17 to 17

Clients use TLS certificates to authenticate domain names on a server. These TLS certificates verify that the server legitimately controls a domain and protect clients from man-in-the-middle attacks. The TLS certificate is a record that server control over a domain is tested and verified by a CA. To get a TLS certificate, the server must generate a certificate signing request (CSR) and respond to several challenges from the CA. These challenges prove the server controls the domain that is being verified.

## Source lines 25 to 25

When an Open Liberty server starts with TLS enabled, a self-signed TLS certificate is created for the server. This certificate can be used for testing and development purposes. However, since the certificate isn't signed by a CA, clients that connect to the server over TLS don't trust it. Browsers then require clients to confirm whether they trust the server, which can cause problems for containerized environments and microservices, even during testing and development.
