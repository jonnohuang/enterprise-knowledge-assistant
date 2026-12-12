# Data persistence with the Jakarta Persistence API

## Source lines 16 to 16

The Jakarta Persistence API (JPA) simplifies data persistence and object relational mapping for Java applications. With JPA, applications can efficiently create, read, update, and delete objects from a relational database.

## Source lines 18 to 18

JPA provides a standard for applications to interact with relational databases so that developers don't need to worry about vendor-specific differences among databases or writing time-consuming boilerplate code to persist data.

## Source lines 22 to 22

Enterprise applications require efficient access to relational databases. For example, an event calendar application needs to create, retrieve, update, and delete the events that users add to their calendars. The application itself can't efficiently store this data and must be able to quickly retrieve it from a database, complete the requested function, and if necessary, return it to persistent storage. In the past, configuring these tasks required developers to manage complex SQL operations and differences among vendor databases. JPA provides an extra level of abstraction between the application and the database, enabling developers to manage data persistence in a standardized way.
