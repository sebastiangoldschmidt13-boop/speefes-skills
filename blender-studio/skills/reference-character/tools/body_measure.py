"""Girths before and after, in cm. python body_measure.py field.npz [joints.json]
The last column is a rough guide for a lean, muscular man of 1.80 m (house values, not a study): judge against reference photos too.
joints.json: {"sh": [x,y,z], "el", "wr", "hip", "kn", "an"} of the left side in the rest pose; default is a 1.80 m rig."""
import sys, json, numpy as np
from scipy.spatial import ConvexHull
z = np.load(sys.argv[1]); P, D, G = z["P"], z["D"], z["G"]
J = dict(sh=(.18, .004, 1.445), el=(.376, .01, 1.194), wr=(.433, -.034, .943), hip=(.095, 0, .915), kn=(.1, -.012, .497), an=(.1, .012, .085))
if len(sys.argv) > 2: J = json.load(open(sys.argv[2]))
per = lambda q: ConvexHull(q).area * 100          # 2D hull: area = perimeter, what a tape measures
def limb(X, a, b, t, m, w=.014):
    a, b = np.array(J[a]), np.array(J[b]); d = (b - a) / np.linalg.norm(b - a); c = a + (b - a) * t; k = m & (X[:, 0] > 0) & (abs((X - c) @ d) < w) & (np.linalg.norm(X - c, axis=1) < .16); u = np.cross(d, (0, 1, 0)); u /= np.linalg.norm(u); v = np.cross(d, u); q = X[k] - c; return per(np.stack([q @ u, q @ v], 1))
def ring(X, h, m): k = m & (abs(X[:, 2] - h) < .011); return per(X[k][:, :2])
arm, leg = G[:, 0] > .5, G[:, 1] > .5; tor = (G[:, 0] < .35)
print("%-26s %7s %7s   lean athletic man, 1.80 m" % ("cm", "before", "after"))
for n, f, r in (("shoulder breadth (delts)", lambda X: 200 * X[(X[:, 2] > 1.43) & (X[:, 2] < 1.50), 0].max(), "48-53"),
                ("chest", lambda X: max(ring(X, h, tor) for h in np.arange(1.26, 1.36, .01)), "102-110"), ("waist", lambda X: min(ring(X, h, tor) for h in np.arange(1.03, 1.16, .01)), "76-82"), ("hips", lambda X: max(ring(X, h, tor) for h in np.arange(.86, .96, .01)), "94-100"),
                ("upper arm", lambda X: max(limb(X, "sh", "el", t, arm) for t in np.arange(.45, .75, .05)), "35-39"), ("forearm", lambda X: max(limb(X, "el", "wr", t, arm) for t in np.arange(.1, .4, .05)), "29-32"),
                ("thigh", lambda X: max(limb(X, "hip", "kn", t, leg) for t in np.arange(.25, .5, .05)), "56-61"), ("calf", lambda X: max(limb(X, "kn", "an", t, leg) for t in np.arange(.2, .45, .05)), "37-40")): print("%-26s %7.1f %7.1f   %s" % (n, f(P), f(P + D), r))
