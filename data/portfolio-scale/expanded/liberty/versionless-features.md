# Simplify feature selection with versionless features

## Source lines 18 to 18

Versionless features provide a generic way to specify Open Liberty features without having to specify a feature version. These features automate version selection, so you can focus on application development without worrying about feature compatibility issues.

## Source lines 20 to 20

Versionless features are available for the MicroProfile, Jakarta EE, and Java EE platforms. They are supported only in server environments, not in client environments.

## Source lines 33 to 33

You can declare a platform version by specifying a `platform` element inside the `featureManager` element of your `server.xml` file. This method is the simplest way to configure and manage your versionless features.
