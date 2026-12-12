# Kerberos authentication for Open Liberty

## Source lines 16 to 16

Kerberos is a network authentication protocol through which a client and server can authenticate one another by communicating with a trusted third-party Key Distribution Center (KDC). You can configure your Open Liberty server to use Kerberos credentials to authenticate to protected resources, such as Java Database Connectivity (JDBC) data sources, Lightweight Directory Access Protocol (LDAP) servers, and more.

## Source lines 40 to 40

The `krb5TicketCache` attribute can be optionally specified for any feature that uses Kerberos credentials. If specified, this attribute takes precedence over any `keytab` and `configFile` values, Java SDK defaults, or operating system defaults. You might specify this attribute to configure credentials for a specific feature that are different from the configured values in the `kerberos` element.

## Source lines 42 to 42

On the Windows operating system, the default Kerberos configuration file name is `krb5.ini`. On other operating systems, the file name is `krb5.conf`, as shown in the value for the `configFile` attribute in the previous example.
