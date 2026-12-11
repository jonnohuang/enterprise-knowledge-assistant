# IBM Technote swg21982458 · EKA summary

## Identify the affected Atlas document

In an authorized IBM Atlas database session, check the Oracle text-index error view ctx_user_index_errors. Use the failing entry’s ERR_TEXTKEY as a ROWID lookup in documentlibrary to identify the document.
