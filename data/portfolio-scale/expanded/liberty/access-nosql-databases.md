# Access NoSQL databases with CDI

## Source lines 16 to 17

You can create a CDI producer to provide access to a NoSQL database, such as MongoDB or CouchDB.
With a CDI producer, you are not restricted to certain versions of NoSQL databases to provide a database for your application.

## Source lines 74 to 75

Enable the feature:passwordUtilities[display=Password Utilities] feature in the `server.xml` file to include authentication in your CDI producer.
In the following example, the CDI producer is enhanced to provide a username and an encoded password for the database connection.
