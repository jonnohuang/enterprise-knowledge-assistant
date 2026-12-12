# JSON-P and JSON-B

## Source lines 20 to 20

In Open Liberty, you can use the JSON APIs by enabling either the feature:jsonp[display=Jakarta JSON Processing feature], for JSON-P, or the feature:jsonb[display=Jakarta JSON Binding feature], for JSON-B.

## Source lines 47 to 47

JSON-P is also useful in rare cases where an application needs to parse an arbitrary set of JSON data and the schema is not known ahead of time. With JSON-B, the developer must know the schema of the JSON in advance.

## Source lines 85 to 85

The next code example shows how the default mappings of JSON-B marshal and unmarshal a data object. The main JSON-B entry point is the `jakarta.json.bind.Jsonb` class. It provides all the necessary methods to serialize and deserialize Java objects. Instances of the `Jsonb` interface are thread-safe, which means they can be cached and reused whenever possible.
