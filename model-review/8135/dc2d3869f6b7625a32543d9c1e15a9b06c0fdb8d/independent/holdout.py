"""Additional simulations at cache sizes distinct from those used to tune the vertex layout."""

from independent import base, rev, read, model, fetch, itertools

configs = [
    (post, line, cap, offset)
    for post, line, cap in itertools.product(
        [6, 12, 20, 24, 37, 48, 85], [32, 64, 128], [12, 24, 48, 96, 192]
    )
    for offset in range(0, line, 16)
]
print("Scenarios per model", len(configs))
for tower in [1, 2, 3]:
    name = f"skyscraper{tower}.mesh"
    old, new = [model(read(r, name))[1].tolist() for r in (base, rev)]
    stats = []
    for c in configs:
        a, b = [fetch(stream, *c)[1] for stream in [old, new]]
        stats.append((b - a, c, a, b))
    print(
        name,
        "improved, tied, worse",
        sum(r[0] < 0 for r in stats),
        sum(r[0] == 0 for r in stats),
        sum(r[0] > 0 for r in stats),
        "largest delta at post, line, capacity, offset and fills before, after",
        max(stats),
    )
