# Create a database table for session persistence

## Source lines 16 to 16

When session persistence is configured for Open Liberty, the server automatically creates tables to persist the data. However, if you want to customize a table to your needs, you can create one externally by using the data definition language (DDL) for your chosen database.

## Source lines 22 to 22

When you enable the feature:sessionDatabase[display=Database Session Persistence] feature, you can reference an externally created database table by configuring the `tableName` attribute for the config:httpSessionDatabase[] element. The following `server.xml` file example shows a data source configuration for a Db2 database. The `httpSessionDatabase` element references the configured data source and specifies the `sessionTable` table to store session data.
