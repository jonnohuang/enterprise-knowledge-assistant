# Configuration of the Built-in Jakarta Data Provider

## Source lines 3 to 3

You configure the built-in Jakarta Data Provider using the `<data>` element in `server.xml` when you enable the `data-1.0` feature.

## Source lines 14 to 14

By default, the built-in Jakarta Data provider does not log the parameters you pass to repository interface methods. This default behavior ensures the system does not store sensitive user data in clear text in the logs, maintaining a secure operational environment.

## Source lines 16 to 16

However, to assist with debugging during development, developers can enable detailed logging for specific packages, repository interfaces, or individual repository methods.
