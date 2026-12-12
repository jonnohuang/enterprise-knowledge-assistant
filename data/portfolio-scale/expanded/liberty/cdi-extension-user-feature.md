# Creating a CDI extension inside an Open Liberty user feature

## Source lines 16 to 16

Contexts and Dependency Injection (CDI) provides powerful extensions to augment, extend, or override the behavior of CDI. To enable CDI to find the extensions inside an Open Liberty user feature, you must implement an Open Liberty-specific SPI: `io.openliberty.cdi.spi.CDIExtensionMetadata`.

## Source lines 23 to 24

getBeanClasses::
The `CDIBean` class becomes a CDI bean that can be injected with `@Inject CDIBean cdiBean`. If it does not have a scope, the scope defaults to `@Dependent`.

## Source lines 33 to 33

The following example shows an implementation of the `CDIExtensionMetadata` class. Each of the three methods has a default implementation that returns an empty set, so you can implement only the ones that are relevant to your needs.
