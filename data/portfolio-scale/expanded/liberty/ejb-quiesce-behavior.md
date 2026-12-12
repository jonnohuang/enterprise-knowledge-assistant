# Configuring Enterprise Beans Quiesce Behavior

## Source lines 20 to 20

By default, a singleton bean is destroyed during application stop, which occurs after the server quiesce period. Configuring an application to be notified of the beginning of the quiesce period can be useful to allow the application to begin shutting down before being stopped and to avoid starting new work while the server is stopping. A Boolean environment entry can be added for a singleton bean to force its destruction prior to the server quiesce period.

## Source lines 36 to 36

When this environment entry is not configured, or is configured with the value `false`, the singleton bean is destroyed during application stop after the server quiesce period. When the configured value is `true`, singleton bean destruction occurs at the beginning of the server quiesce period.

## Source lines 38 to 38

Since `io.openliberty.ejb.destroyOnQuiesce` is a custom environment property, defining the environment entry with `@Resource` or `<env-entry>` in `ejb-jar.xml` is not required. Providing the environment entry binding in `ibm-ejb-jar-bnd.xml` or in `<ejb-jar-bnd>` in `server.xml` overrides the default value of the property.
