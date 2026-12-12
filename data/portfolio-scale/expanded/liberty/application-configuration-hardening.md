# Application configuration security hardening

## Source lines 16 to 17

Before you can run an application in production, carefully harden its configuration by following best practices.
If your application isn't properly secured, external users might derive or inherit unauthorized privileges when they run it and gain access to sensitive information.

## Source lines 19 to 20

This sensitive information might contain information about your application and other users.
By hardening your application configuration, you can prevent unauthorized exposure of sensitive information.

## Source lines 28 to 29

If you don’t configure roles in the `server.xml` file, by default, Open Liberty uses the group names that a user is attached to as the role names for the user.
For conflicts in the role mapping of a servlet between the `web.xml` file and annotations in the application, the configuration in the `web.xml` file takes precedence.
