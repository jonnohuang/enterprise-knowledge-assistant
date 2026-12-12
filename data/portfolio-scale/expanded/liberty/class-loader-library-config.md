# Class loader configuration

## Source lines 18 to 18

By default, an application that is running on an Open Liberty server can access a set of provided APIs and its own bundled classes and Java libraries. You can configure class loading for an application to provide access to libraries and third-party APIs that are not provided by default.

## Source lines 20 to 20

Each Jakarta EE application has its own class loader, which dynamically loads Java classes into the Java virtual machine. Open Liberty assumes some default settings for all Jakarta EE applications so that they can access the supported specification APIs and the Open Liberty APIs. For example, the servlet APIs are available by default if the Jakarta Servlets feature is enabled. Each application can access these provided APIs and any internal classes and libraries that are packaged with the application. Often, if an application needs to reference an implementation of a library that is not provided by the default settings, you can bundle that library with the application itself.

## Source lines 22 to 22

However, if you need to provide a non-default library implementation without bundling the library with your application, you can configure class loading to make certain third-party APIs available to the application. You can also configure class loading so that an application can access library files that are in your server configuration.
