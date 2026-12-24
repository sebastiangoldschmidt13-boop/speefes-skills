"""Closed parts whose surface faces inward. -- tag folder name name ..."""
import bpy,sys,os,numpy as np
a=sys.argv[sys.argv.index("--")+1:]; tag,D=a[:2]
for n in a[2:]:
    f=os.path.join(D,n+".fbx")
    if not os.path.exists(f): print("F",tag,n,"missing"); continue
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.fbx(filepath=f); parts=closed=0; bad=[]; opn=0
    for o in bpy.data.objects:
        if o.type!="MESH" or o.name.startswith(("UCX","UBX","UCP")): continue
        me=o.data; me.calc_loop_triangles(); V=np.array([o.matrix_world@v.co for v in me.vertices]); T=np.array([t.vertices for t in me.loop_triangles])
        _,w=np.unique((V*1e6).round().astype(np.int64),axis=0,return_inverse=True); w=w.ravel(); W=w[T]; p=np.arange(w.max()+1)
        while True:                                              # connected parts by smallest label
            m=p[W].min(1); q=p.copy(); [np.minimum.at(q,W[:,k],m) for k in range(3)]; q=q[q]
            if (q==p).all(): break
            p=q
        lab=p[W[:,0]]; vol=np.einsum('ij,ij->i',V[T[:,0]],np.cross(V[T[:,1]],V[T[:,2]]))/6*1e6
        for l in np.unique(lab):
            k=lab==l; E=np.sort(np.concatenate([W[k][:,[0,1]],W[k][:,[1,2]],W[k][:,[2,0]]]),1); _,c=np.unique(E,axis=0,return_counts=True); parts+=1
            if (c==2).all():
                closed+=1
                if vol[k].sum()<0: bad.append((int(k.sum()),round(float(vol[k].sum()),2)))
            else: opn+=1
    bad.sort(key=lambda x:x[1]); print("F %s %-22s parts %d closed %d open %d inward %d %s"%(tag,n,parts,closed,opn,len(bad),bad[:4]))
