class B(System.TimeProvider time) { System.DateTimeOffset N() => time.GetUtcNow(); }
