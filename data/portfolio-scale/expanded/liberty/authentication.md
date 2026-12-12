# Authentication

## Source lines 16 to 16

For an application to be secure, it must be able to determine who its users are. Authentication is the process of confirming a user’s identity.

## Source lines 47 to 47

A user registry is a data source that contains security information about a set of users. When a user requests a protected resource in an application, the user's credentials are checked against the information in one or more user registries. Open Liberty provides an easy-to-use basic user registry for developers to use in test environments. Typically, applications in production are configured to use an external user registry, such as a Lightweight Directory Access Protocol (LDAP) user registry.

## Source lines 49 to 49

If your application needs to reference a user registry other than a basic or LDAP user registry, you can configure a custom user registry by implementing the `UserRegistry` API. This API enables support for virtually any type of account repository.
