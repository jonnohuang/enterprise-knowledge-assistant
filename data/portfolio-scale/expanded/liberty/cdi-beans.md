# Context and Dependency Injection (CDI)

## Source lines 15 to 15

Contexts and Dependency Injection (CDI) is a framework that makes it easier to integrate Jakarta EE components of different types. CDI enables Java object dependencies to be automatically injected and helps manage the lifecycle of those dependencies.

## Source lines 24 to 24

You can use CDI with your Open Liberty applications by enabling the feature:cdi[display=Jakarta Contexts and Dependency Injection] feature.

## Source lines 55 to 55

In CDI 4.0 and later, the presence an empty `beans.xml` file causes an archive to be treated as an implicit bean archive, the equivalent of setting the `bean-discovery-mode="annotated"` attribute. Only objects with CDI bean-defining annotations are CDI beans. If necessary, you can set the config:cdi[]`emptyBeansXmlCDI3Compatibility` attribute to enable compatibility with previous versions. Setting this attribute to `true` in CDI 4.0 causes an empty `beans.xml` file to be treated as an explicit beans archive.
