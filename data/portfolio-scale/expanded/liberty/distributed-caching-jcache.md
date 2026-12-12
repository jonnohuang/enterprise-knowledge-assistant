# Distributed caching with JCache

## Source lines 16 to 16

JCache is a standard Java API for caching data. Open Liberty supports the use of JCache for various application functions, including HTTP session caching, distributed authentication caching, and distributed logged-out cookie caching.

## Source lines 30 to 31

cache::
The `cache` element configures a single `javax.cache.Cache` instance, which is a map-like data structure that provides temporary storage of application data. If no cache with the value of the `name` attribute exists for the specified `javax.cache.CacheManager` instance, Open Liberty attempts to create one. For more information, see config:cache[].

## Source lines 50 to 50

In this example, the `library` element specifies the location of JCache provider file. The `cacheManager` element specifies the `cachingProvider` element, which references the configured library. The `cache` element encloses the `cacheManager` element and provides name and ID values that the configuration can be referenced from application components that use the JCache cache.
