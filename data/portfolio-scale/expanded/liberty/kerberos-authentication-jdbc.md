# Kerberos authentication for JDBC data sources

## Source lines 16 to 16

Kerberos is a network authentication protocol through which a client and server can authenticate one another by communicating with a trusted third-party Key Distribution Center (KDC). You can configure your Open Liberty server to use Kerberos credentials to authenticate to a database that is backed by a Java Database Connectivity (JDBC) data source.

## Source lines 18 to 18

Applications that run on an Open Liberty server might need to access protected resources in a database, such as user account information or sales transaction records. In cases where such a database is protected by Kerberos authentication, your Open Liberty server can  supply the necessary credentials to access protected resources and confirm the authenticity of the database.

## Source lines 55 to 55

You aren't required to configure the `containerAuthDataRef` or `recoveryAuthDataRef` attributes on your `datasource` element to use SPNEGO authentication with a JDBC data source. However, if you use an XA-capable data source with SPNEGO authentication, you must configure a non-SPNEGO `recoveryAuthDataRef` value on the data source because SPNEGO authentication cannot be used for automatic XA recovery.
