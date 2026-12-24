"""python sheet.py <folder with NN_i.png> <out.jpg>: pictures of grip_view.py as one sheet, then removes them"""
import sys, glob, cv2, numpy as np, os
d, o = sys.argv[1:3]; f = sorted(glob.glob(d + "/??_?.png")); r = sorted({os.path.basename(x)[:2] for x in f}); cv2.imwrite(o, np.vstack([np.hstack([cv2.imread(x)[:, :, :3] for x in f if os.path.basename(x)[:2] == k]) for k in r]), [1, 88]); [os.remove(x) for x in f]; os.rmdir(d); print(o)
