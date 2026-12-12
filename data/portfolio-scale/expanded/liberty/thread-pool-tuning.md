# Thread pool tuning

## Source lines 19 to 20

Open Liberty provides a self-tuning algorithm that controls the size of its thread pool.
Although you do not need to manually tune the thread pool for most applications, in rare cases you might need to configure thread pool settings in your `server.xml` file.

## Source lines 22 to 26

All the application code in Open Liberty runs in a single thread pool that is called the default executor.
The size of this pool is set by a self-tuning controller, which can manage a wide range of workloads.
The default executor pool is the set of threads where your application code runs.
Open Liberty uses other threads for tasks like serving the OSGi framework, collecting JVM garbage, and providing Java NIO transport functions.
However, these threads are not directly relevant to application performance and most of them are not configurable.

## Source lines 54 to 56

Various factors other than the thread pool size can affect throughput in the Open Liberty server.
The relationship between pool size and observed throughput is not perfectly smooth or continuous.
Therefore, to improve the predictions that are derived from the historical throughput data, the controller considers not just the closest larger and smaller pool size, but also several increments in each direction.
