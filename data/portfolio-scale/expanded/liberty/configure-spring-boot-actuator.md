# Configuring non-default settings for the Spring Boot Actuator

## Source lines 15 to 15

You can change the HTTP endpoint, virtual host, and other settings for the Spring Boot Actuator so that it uses values other than the Open Liberty defaults. When you are not using the default HTTP endpoint and default virtual host, Open Liberty provides a set of configuration IDs to configure a web server for a Spring Boot application.

## Source lines 17 to 17

Open Liberty defines the main web server for a Spring Boot application as the first server that is created for the root Spring Boot `ApplicationContext` class. By default, the main web server uses the Open Liberty default HTTP endpoint and the virtual host when the Spring Boot application is deployed to Open Liberty.

## Source lines 21 to 21

You can override the use of the Open Liberty default HTTP endpoint and default virtual host for the main web server by setting the `server.liberty.use-default-host` application property to `false` in the `applicationArgument` element.
