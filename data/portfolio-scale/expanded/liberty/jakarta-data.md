# Jakarta Data

## Source lines 5 to 5

Jakarta Data standardizes a programming model for accessing relational and non-relational data. You define simple Java objects to represent data. You define interfaces that represent operations on data. You inject these interfaces into your application, using them to insert, modify, delete, and query your data. A Jakarta Data provider supplies the data access implementation for you.

## Source lines 14 to 14

You inject the repository into your application via CDI (Contexts and Dependency Injection), and the repository implementation is supplied by a Jakarta Data provider.

## Source lines 54 to 54

An entity can optionally have a static metamodel, which development tooling might generate from the entity class. The static metamodel is also simple enough for a developer to write and understand, with uppercase constants for entity attribute names and lowercase constants representing additional detail about each respective entity attribute. The static metamodel can be used by the repository interface as well as the application in defining and invoking data access operations in a more type-safe manner.
