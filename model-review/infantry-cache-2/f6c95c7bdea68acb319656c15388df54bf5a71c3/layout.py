import numpy as np


def clusters(I, n, width):
    # Repeated nearby references in distinct runs make it worth sharing a cache line.
    a = I.astype(np.int64)
    pos = np.arange(len(a))
    rank = np.argsort(a, kind="stable")
    prev = np.full(n, -100000)
    fresh = np.ones(len(a), bool)
    b = rank[1:]
    c = rank[:-1]
    fresh[b] = (a[b] != a[c]) | (b - c > width)
    a = a[fresh]
    order = np.unique(a, return_index=True)[1]
    first = a[np.sort(order)]
    idx = np.zeros(n, int)
    idx[first] = np.arange(len(first))
    q = idx[a]
    edges = []
    for step in range(1, 5):
        x, y = q[step:], q[:-step]
        edges.append(np.minimum(x, y) * n + np.maximum(x, y))
    e, c = np.unique(np.concatenate(edges), return_counts=True)
    links = [{} for _ in range(len(first))]
    for v, w in zip(e[c > 1].tolist(), c[c > 1].tolist()):
        x, y = divmod(v, n)
        links[x][y] = links[y][x] = w
    used = set()
    result = []
    j = 0
    for i in range(len(first)):
        while j in used:
            j += 1
        if i % 4 == 0:
            k = j
        else:
            prev = result[-1]
            choices = [l for l in links[prev] if l not in used]
            k = (
                max(choices, key=lambda l: (links[prev][l], -abs(l - prev)))
                if choices
                else j
            )
        result.append(k)
        used.add(k)
    return first[result]
