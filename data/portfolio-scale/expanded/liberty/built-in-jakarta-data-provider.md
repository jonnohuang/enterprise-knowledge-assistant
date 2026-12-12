# Built-in Jakarta Data Provider

## Source lines 8 to 9

You can access the built-in Jakarta Data provider when you enable the `data-1.0` feature alongside the `persistence-3.2` feature or the `jdbc-4.3` feature or the `jdbc-4.2` feature.
Alternatively, you can use the `data-1.0` feature alongside the `persistenceContainer-3.2` feature if you prefer to use the built-in Jakarta Data provider with Hibernate as a third-party Jakarta Persistence provider.

## Source lines 37 to 37

If you do not specify otherwise, you end up with the Jakarta EE Default DataSource, which is `java:comp/DefaultDataSource`, as the data store for your repository. Liberty does not configure the Jakarta EE Default DataSource by default. To configure it, include configuration of a `<dataSource>` with id of `DefaultDataSource` in your server configuration.
