"""face_compare.py : landmark comparison of a render with a reference picture (reusable, only numpy + PIL)

  python face_compare.py <reference.png> <render.png> <points.json> <out.jpg> [--box x0,y0,x1,y1] [--limit 3] [--table out.md] [--no-align]

points.json   {"eyes": ["pupil R", "pupil L"],                      two names that define the unit (the eye distance, 100 %)
               "unit": 117.0,                                        optional: unit in reference pixels when the eyes are foreshortened (three-quarter view)
               "reference": {"pupil R": [x, y], ...},                pixels in the full reference picture
               "render":    {"pupil R": [x, y], ...}}                pixels in the render; same names
--box         part of the reference to show (the render is scaled to the same height)
Alignment     the render points are moved, turned and scaled (least squares, 4 numbers) onto the reference, so camera framing does not count, only shape.
Output        table: dx (+ = right), dy (+ = down), distance, all in % of the eye distance; picture: reference | render, reference points green, render points red, error x3 as a line."""
import sys, json, argparse, numpy as np
from PIL import Image, ImageDraw
def align(a,b):
    """similarity a -> b"""
    ma,mb=a.mean(0),b.mean(0); u,v=a-ma,b-mb; z=(u[:,0]+1j*u[:,1]); w=(v[:,0]+1j*v[:,1]); s=(np.conj(z)*w).sum()/(abs(z)**2).sum(); f=lambda p: (lambda c: np.stack([c.real,c.imag],-1)+mb)(((p-ma)[...,0]+1j*(p-ma)[...,1])*s); return f,s
def compare(points,do_align=True):
    R,M=points["reference"],points["render"]; n=[k for k in R if k in M]; b=np.array([R[k] for k in n],float); a=np.array([M[k] for k in n],float); unit=points.get("unit") or float(np.linalg.norm(np.subtract(R[points["eyes"][0]],R[points["eyes"][1]]))); f,s=align(a,b) if do_align else ((lambda p:p),1.); d=(f(a)-b)/unit*100; return n,a,b,f(a),d,unit,s
def main():
    p=argparse.ArgumentParser(); p.add_argument("ref"); p.add_argument("render"); p.add_argument("points"); p.add_argument("out"); p.add_argument("--box"); p.add_argument("--limit",type=float,default=3.); p.add_argument("--table"); p.add_argument("--no-align",action="store_true"); o=p.parse_args()
    n,a,b,fa,d,unit,s=compare(json.load(open(o.points)),not o.no_align); e=np.hypot(*d.T); L=["| point | dx % | dy % | distance % | |","|---|---|---|---|---|"]+["| %s | %+.1f | %+.1f | %.1f | %s |"%(k,*v,q,"" if q<=o.limit else "over") for k,v,q in zip(n,d,e)]+["| **mean / worst** | | | **%.1f / %.1f** | %d of %d within %.0f %% |"%(e.mean(),e.max(),(e<=o.limit).sum(),len(e),o.limit)]; print("\n".join(L))
    if o.table: open(o.table,"w").write("\n".join(L)+"\n")
    A=Image.open(o.ref).convert("RGB"); B=Image.open(o.render).convert("RGB"); x0,y0,x1,y1=[int(v) for v in o.box.split(",")] if o.box else (0,0,*A.size); H=1100; k=H/(y1-y0); A=A.crop((x0,y0,x1,y1)).resize((int((x1-x0)*k),H),Image.LANCZOS); kb=H/B.height; B=B.resize((int(B.width*kb),H),Image.LANCZOS); W=Image.new("RGB",(A.width+B.width,H)); W.paste(A,(0,0)); W.paste(B,(A.width,0)); D=ImageDraw.Draw(W); r=4
    for q,g,m,q1 in zip(a,b,fa,e):
        X,Y=(g-[x0,y0])*k; U,V=(g+(m-g)*3-[x0,y0])*k; D.line((X,Y,U,V),fill=(255,60,60) if q1>o.limit else (255,220,0),width=2); D.ellipse((X-r,Y-r,X+r,Y+r),outline=(0,255,0),width=2); X,Y=q*kb; X+=A.width; D.ellipse((X-r,Y-r,X+r,Y+r),outline=(255,60,60),width=2)
    W.save(o.out,quality=92)
if __name__=="__main__": main()
