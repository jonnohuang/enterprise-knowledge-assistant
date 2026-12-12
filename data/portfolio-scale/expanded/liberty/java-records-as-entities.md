# Java Records as Entities

## Source lines 132 to 134

Jakarta Persistence does not allow Java records to be entities. The built-in Jakarta Data provider makes this possible by substituting a generated Jakarta Persistence entity class for the record. The generated Jakarta Persistence entity class has a name that begins with the name of the record, followed by `Entity`.
For example, if the Java record entity is named `Product`, the system generates a Jakarta Persistence entity named `ProductEntity` and uses it internally.
The application must not define an entity of its own that collides with the generated name.
