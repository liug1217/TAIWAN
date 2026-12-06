import bpy, numpy as np, sys, glob, os
d=sys.argv[sys.argv.index("--")+1]
k=np.exp(-0.5*(np.arange(-6,7)/2.5)**2); k/=k.sum()
for p in glob.glob(os.path.join(d,"*_ao.png")):
    im=bpy.data.images.load(p); w,h=im.size
    a=np.array(im.pixels[:],dtype=np.float32).reshape(h,w,4)
    c=a[:,:,0]
    for ax in (0,1):
        c=np.apply_along_axis(lambda m: np.convolve(np.pad(m,6,mode="edge"),k,"valid"),ax,c)
    a[:,:,0]=a[:,:,1]=a[:,:,2]=c
    im.pixels=a.ravel(); im.filepath_raw=p; im.file_format="PNG"; im.save(); print("blur",os.path.basename(p))
