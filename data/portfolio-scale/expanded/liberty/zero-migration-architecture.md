# Zero-migration architecture

## Source lines 16 to 17

Zero-migration architecture is a core design principle of Open Liberty, which supports full compatibility between runtime versions.
With zero-migration architecture, you can move to the latest version of Open Liberty with minimal impact to your current applications and configurations.

## Source lines 19 to 21

One of the major challenges for teams that work with runtime servers is the need to continually update to the latest release of the runtime. These updates are often required to resolve security vulnerabilities or bugs that can cause outages. Updating the runtime version can be difficult because new releases also introduce API or behavior changes, sometimes for functions that are not critical for your particular applications. Both the Open Liberty runtime and Open Liberty features are released in numbered versions. Changes in behavior and API support are delivered in new feature versions, which you can decide whether to adopt according to your needs. With zero migration,
your existing APIs and behaviors are supported in new runtime versions, and new APIs and behaviors are added in new features and feature versions.
Your existing, unmodified configuration and application files work with an updated version of Open Liberty, without unexpected changes in application behavior.

## Source lines 25 to 27

If all the configured features are installed, a single set of configuration files works across multiple versions of Open Liberty without modifications.
User configuration files do not require modification when the runtime is updated to a new version.
Open Liberty ignores any configuration settings that do not apply to the active version of the runtime.
