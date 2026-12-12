# Data Definition Language (DDL) Generation

## Source lines 3 to 3

Open Liberty includes a utility for generating Data Definition Language (DDL) scripts. This utility, called `ddlGen`, simplifies the process of creating or replicating database schemas for applications running on Open Liberty servers.

## Source lines 8 to 8

A *databaseStore* is a configuration element in Open Liberty that defines a persistence store that server features use, including Jakarta Data repositories that are not configured to use a Persistence Unit reference. It specifies how and where data is stored and accessed, providing a central definition for database usage.

## Source lines 15 to 15

Open Liberty includes the `ddlGen` utility and locates it in the `wlp/bin/` directory as `ddlGen` (for Unix-like systems) and `ddlGen.bat` (for Windows). It generates DDL files for `databaseStore` elements you define or the system generates in the server configuration, enabling database administrators to create or replicate schemas required by applications. The `ddlGen` utility does not generate DDL for Persistence Units that the application defines. If you are using a Persistence Unit, use the mechanisms defined by the Jakarta Persistence specification for DDL generation instead of `ddlGen`.
