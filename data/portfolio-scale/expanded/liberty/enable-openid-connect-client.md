# Enable an OpenID Connect client for an application

## Source lines 17 to 17

You can use the `OpenIdAuthenticationMechanismDefinition` annotation in a web or RESTful Web Services (JAX-RS) application to enable an OpenID Connect client for that application. Annotations can simplify the process of enabling OpenID Connect authentication in a web or JAX-RS application by eliminating the need for manual protocol implementation.

## Source lines 23 to 23

To use the `OpenIdAuthenticationMechanismDefinition` annotation in your application, you must enable the `appSecurity-5.0` feature in the `server.xml` file. The following example shows a servlet with a minimal `OpenIdAuthenticationMechanismDefinition` annotation.

## Source lines 42 to 42

The OpenID Connect client receives the authentication response, verifies it and retrieves the `access`, `identity`, and `userinfo` tokens by using the authorization code. These tokens are then verified and used to establish an authenticated subject before the request is dispatched to the callback servlet. The feature:transportSecurity[display=default TLS configuration] that is specified by the server is used by the OpenID Connect client when it sends requests to the OP `token` and `userinfo` endpoints. As a result, the signer certificates of the OP must be imported into the default truststore that is configured for the default TLS configuration.
