# Performance tuning for Open Liberty

## Source lines 5 to 6

Open Liberty supports various parameters and configuration options to influence application performance.
You can tune settings for the Java virtual machine (JVM), the transport channel services, and more to improve performance.

## Source lines 25 to 25

The following example specifies one JVM option per line to set maximum heap size to `1024m`, set an example system property, and enable verbose garbage collection.

## Source lines 34 to 35

For faster server startup in a development environment, consider setting the minimum heap size to a small value and the maximum heap size to whatever value is needed for your application.
For a production environment, setting the minimum heap size and maximum heap size to the same value can provide the best performance by avoiding heap expansion and contraction.
