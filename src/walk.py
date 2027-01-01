"""Walking distance along streets and paths, from any point. Used by the build and by the app."""
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from config import FT_PER_MILE, OUT, WALK_MPH

FT_PER_MINUTE = WALK_MPH * FT_PER_MILE / 60


class Streets:
    def __init__(self):
        with np.load(OUT / "streets.npz") as z:
            self.xy = np.column_stack([z["x"], z["y"]])
            u, v, w = z["u"], z["v"], z["feet"].astype("float32")
        n = len(self.xy)
        self.graph = csr_matrix((np.r_[w, w], (np.r_[u, v], np.r_[v, u])), (n, n))
        self.tree = cKDTree(self.xy, balanced_tree=False, compact_nodes=False)

    def snap(self, x, y):
        """Nearest street point to each x, y, and the feet to reach it."""
        gap, node = self.tree.query(np.column_stack([x, y]))
        return node, gap

    def minutes_from(self, x, y):
        """Walking minutes from one spot to every street point."""
        node, gap = self.snap([x], [y])
        return (dijkstra(self.graph, indices=int(node[0])) + gap[0]) / FT_PER_MINUTE

    def minutes_to(self, x, y, points):
        """Walking minutes from one spot to each of `points`, a (node, gap) pair from snap()."""
        node, gap = points
        return self.minutes_from(x, y)[node] + gap / FT_PER_MINUTE


def table():
    """Minutes from every tract to the nearest place of each kind: geoid, type, run_by; for walk and transit the average,
    the share of addresses that are close, and the nearest place's name."""
    return pd.read_parquet(OUT / "travel.parquet")


def homes():
    """The starting addresses, STARTS_PER_TRACT for each tract in the order of tracts.parquet, with minutes on foot to each kind."""
    return pd.read_parquet(OUT / "homes.parquet")


def between():
    """Half minutes on foot from the central address of every tract (rows) to all starting addresses (columns). 255: over five miles."""
    with np.load(OUT / "between.npz") as z:
        return z["halves"]
