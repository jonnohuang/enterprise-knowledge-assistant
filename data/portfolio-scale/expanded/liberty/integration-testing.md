# True-to-production integration testing

## Source lines 20 to 20

Testcontainers is a Java library that facilitates the creation of integration tests that closely resemble production environments. It enables developers to test their applications within the same container used in production, thus reducing discrepancies between development and deployment settings.

## Source lines 24 to 24

Unit tests focus on testing individual modules or components of an application and are quicker to run. Due to shorter development cycles and time constraints, developers often prioritize running unit tests. However, with Testcontainers, developers can efficiently write and run integration tests that closely resemble real-world production scenarios.

## Source lines 112 to 112

The `ServiceTest` class starts with a static field `libertyImage`, which represents the Docker image to be used for the test.
