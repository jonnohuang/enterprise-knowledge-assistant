# Data Store Configuration

## Source lines 25 to 25

When using JNDI names or resource reference names that are scoped to a namespace like `java:comp` or `java:module`, you must ensure that the repository interface can access the scope within the application. For example, a repository interface can never access a DataSource in the `java:comp` scope of an EJB because although a repository interface might exist in an EJB module, the repository interface is not part of any specific EJB.

## Source lines 27 to 27

A good practice when using scoped names is to use `java:app` to allow the repository interface to be defined in any module of the application.

## Source lines 99 to 99

This example shows a repository interface that points to a resource reference to a `<dataSource>` in server configuration.
