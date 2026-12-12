# Configuring JMX connections

## Source lines 16 to 17

You can monitor and manage registered resources in your Open Liberty server by using Java Management Extensions (JMX) managed beans (MBeans).
You can access individual JMX MBeans through a secure connection to the Open Liberty REST connector.

## Source lines 21 to 23

You can configure a secure JMX connection by enabling the feature:restConnector[display=Admin REST connector] feature and configuring Transport Layer Security (TLS). You must also configure at least one user in either the administrator or reader management role.
By default, the Admin REST Connector feature enables the feature:transportSecurity[display=Transport Security] feature, which supports TLS connections.
Remote access with a JMX connection is protected by a single administrator or reader role through the HTTPS port that is defined by the default config:httpEndpoint[display=HTTP Endpoint] element. However, authentication mechanisms that are defined in the config:webAppSecurity[] element apply to user applications only and cannot be used with the Admin REST Connector feature.

## Source lines 25 to 28

You can access an Open Liberty REST connector from a Java client or directly through an HTTPS call to the JMX endpoints of the administrative REST APIs.
A Java client uses the client-side of the REST connector, which is in the `wlp/clients/restConnector.jar` file and implements the `javax.management.MBeanServerConnection` interface.
HTTPS calls use the server-side of the REST connector.
Any programming language that can make HTTPS calls can use the REST APIs.
