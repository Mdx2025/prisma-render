"""Rejected carton experiment: a coherent RGB transition can just be print.

Only the prospective follow-up compares this hypothesis. Not exposed by
Studio, product or MCP. Use measured depth or the side view in practice.
"""
import math
from statistics import median

from model import require


def top_seam(ref, rows, sin):
    """Estimate D/W from a top/front crease on a level, raised camera.

    Under orthographic projection the top face occupies D*sin(pitch)
    rows. A printed stripe can fool the estimator, so reject weak and
    competing boundaries and never label the result as measured depth.
    """
    require(sin >= math.sin(math.radians(5)), "estimate depth with a known elevation of 5 to 40 degrees")
    n = len(rows)
    left = round(median(a for a, _ in rows[n//4:3*n//4]))
    right = round(median(b for _, b in rows[n//4:3*n//4]))
    width = right-left+1
    require(n >= 16 and width >= 20, "carton too small to locate the top edge")
    margin = max(2, width//10)
    step = max(1, width//160)
    # A channel median suppresses graphics covering less than half the
    # width. The lower quartile favours a change that spans the whole box.
    def strength(k):
        y = ref.box[1] + k
        deltas = []
        for x in range(left+margin, right-margin+1, step):
            i = y*ref.w+x
            if ref.mask[i] and ref.mask[i-ref.w]:
                deltas.append(tuple(ref.rgb[i*3+c]-ref.rgb[(i-ref.w)*3+c] for c in range(3)))
        if len(deltas)*step < .60*width:
            return 0
        def support(column):
            mid = median(column)
            direction = 1 if mid > 0 else -1
            return max(0, sorted(v*direction for v in column)[len(column)//4])
        return max(support(col) for col in zip(*deltas))

    scores = [(strength(k), k) for k in range(2, min(round(.82*n), round(width*1.5*sin)+1))]
    best, row = max(scores, default=(0, 0))
    runner = max((v for v, k in scores if abs(k-row) > max(2, n//100)), default=0)
    require(best >= 10 and best >= runner*1.4, "ambiguous top edge; supply --side or --depth-ratio")
    return row / (width*sin), ref.box[1]+row
