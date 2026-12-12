# Choose your own monitoring tools with MicroProfile Metrics

## Source lines 20 to 20

By default, the MicroProfile Metrics 5.0 feature can send data to the Prometheus monitoring tool through the `/metrics` endpoint without requiring extra configuration. If you want to integrate Open Liberty with one or more other monitoring systems that work with Micrometer, complete the following steps. The <<#example,Micrometer configuration example>> demonstrates the configuration that the steps describe.

## Source lines 25 to 25

You can integrate Open Liberty with one or more of the monitoring systems that work with Micrometer by completing the following steps. The <<#example,Micrometer configuration example>> demonstrates the configuration that the steps describe.

## Source lines 65 to 65

The Micrometer documentation for each Micrometer registry lists  example properties in a format that is compliant with the Spring Boot ingestion of these properties. These example properties follow the `management.metrics.export.<registry>.<property>` syntax. The `<registry>` and `<property>` values correspond to the `<registry>` and `<property>` values that are used for the previously described MicroProfile Config properties. Certain properties that are listed might contain dashes. The underlying Micrometer library reads the properties in camel case format. For example, the Micrometer Influx registry documentation lists an `auto-create-db` property that is consumed by Spring Boot. The Micrometer library accepts it as `autoCreateDb`. The corresponding MicroProfile Config property is `mp.metrics.influx.autoCreateDb`.
