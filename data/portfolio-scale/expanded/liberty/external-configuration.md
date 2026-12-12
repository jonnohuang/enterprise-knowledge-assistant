# External configuration of microservices

## Source lines 15 to 16

Microservices are deployed in multiple environments.
Externalizing the configuration with MicroProfile Config helps microservices to run in different environments without code changes.

## Source lines 18 to 21

During their lifecycle, microservices are deployed repeatedly across development, test, and production environments.
Each environment requires different configuration data.
For example, backing services might require changes in connection details for databases, messaging services, and API accessible consumer services.
Your application needs to be able to swap between local and external services without needing you to rewrite the code.

## Source lines 45 to 51

MicroProfile Config can configure other MicroProfile capabilities.
It externalizes the configuration of keystores when microservices are secured.
For example, in feature:mpJwt[display=MicroProfile JSON Web Token], the public key location and verification can be set in properties files.
If the location of the key repository changes, you can easily update the information.
MicroProfile Config is also used in the configuration of channel attributes. In feature:mpReactiveMessaging[display=MicroProfile Reactive Messaging], it can set the connection details of messaging channels, connectors, and the topic names that the application uses to produce messages.
Additionally, MicroProfile Config helps override values in fault tolerance.
In feature:mpFaultTolerance[display=MicroProfile Fault Tolerance], it can set the value of an annotation so that you can change the value if the tolerance is too low or too high.
