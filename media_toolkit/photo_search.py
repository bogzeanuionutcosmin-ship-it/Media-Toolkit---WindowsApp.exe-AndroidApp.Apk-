"""Read-only local photo similarity. Face vectors live only in this job."""
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import cv2
import numpy as np
from .catalog import Catalog
from .engine import ffmpeg,MediaError
from .files import digest,identity
from .duplicate_plan import init_plan,report_plan


class Vectors:
    """Compare normalized vectors in blocks, retaining only the best hits."""
    def __init__(self):
        self.blocks=[]
        self.size=0

    def add(self,item,vector):
        if self.size%2048==0:
            self.blocks.append((np.empty((2048,len(vector)),np.float32),[]))
        data,ids=self.blocks[-1]
        data[len(ids)]=vector
        ids.append(item)
        self.size+=1

    def nearest(self,vector,threshold,ctx,limit=12):
        hits=[]
        for data,ids in self.blocks:
            ctx.check()
            scores=np.einsum('ij,j->i',data[:len(ids)],vector)
            indices=np.flatnonzero(scores>=threshold)
            if len(indices)>limit:
                indices=indices[np.argpartition(scores[indices],-limit)[-limit:]]
            hits.extend((float(scores[i]),ids[i]) for i in indices)
        return sorted(hits,reverse=True)[:limit]


def unit(x):
    return x/max(float(np.linalg.norm(x)),1e-6)


class Faces:
    def __init__(self):
        root=Path(sys._MEIPASS)/'models70' if getattr(sys,'frozen',False) else Path(os.environ.get('MT_MODELS','models70'))
        self.detector=cv2.FaceDetectorYN.create(str(root/'face_detection_yunet.onnx'),'',(480,480),0.85)
        self.encoder=cv2.FaceRecognizerSF.create(str(root/'face_recognition_sface.onnx'),'')

    def vectors(self,image,ctx):
        self.detector.setInputSize((image.shape[1],image.shape[0]))
        _,boxes=self.detector.detect(image)
        if boxes is None:return []
        result=[]
        for box in boxes[:8]:
            ctx.check()
            if min(box[2:4])>=32:
                crop=self.encoder.alignCrop(image,box)
                result.append(unit(self.encoder.feature(crop).flatten()))
        return result


def read_image(path,ctx):
    data=ffmpeg(['-i',path,'-map','0:v:0','-frames:v','1','-vf',
        'scale=480:480:force_original_aspect_ratio=decrease:flags=area',
        '-threads','1','-c:v','ppm','-f','image2pipe','-'],ctx,timeout=25)
    if not data:raise ValueError('Imagine indisponibilă')
    image=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
    if image is None:raise ValueError('Imagine incompletă')
    return image


def scene(image):
    small=cv2.resize(image,(10,10),interpolation=cv2.INTER_AREA).astype(np.float32)
    layout=unit((small-small.mean(axis=(0,1))).flatten())
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    hist=cv2.calcHist([hsv],[0,1,2],None,[8,3,4],[0,180,0,256,0,256])
    return np.concatenate((layout,unit(np.sqrt(hist.flatten()))))*np.float32(0.70710678)


def local_features(orb,image):
    points,des=orb.detectAndCompute(image,None)
    if des is None:return b''
    return np.column_stack((np.float32([p.pt for p in points]),des.view(np.float32))).tobytes()


def same_view(a,b):
    if not a or not b:return False
    x,y=[np.frombuffer(raw,np.float32).reshape(-1,10) for raw in (a,b)]
    descriptors=[np.ascontiguousarray(v[:,2:]).view(np.uint8) for v in (x,y)]
    matches=cv2.BFMatcher(cv2.NORM_HAMMING,crossCheck=True).match(*descriptors)
    pairs=[(m.queryIdx,m.trainIdx) for m in matches if m.distance<48]
    if len(pairs)<12:return False
    i,j=zip(*pairs)
    _,mask=cv2.estimateAffinePartial2D(x[list(i),:2],y[list(j),:2],ransacReprojThreshold=4)
    return mask is not None and mask.sum()>=max(12,len(pairs)*0.45)


def probable_photos(root,state,recursive,ctx,faces=False):
    root=Path(root).absolute()
    state=Path(state)
    state.mkdir(parents=True,exist_ok=True)
    model=Faces() if faces else None
    scenes,people=Vectors(),Vectors()
    orb=cv2.ORB_create(nfeatures=300)
    fd,name=tempfile.mkstemp(prefix='duplicate-plan-',suffix='.sqlite3',dir=state)
    os.close(fd)
    plan=sqlite3.connect(name)
    try:
        init_plan(plan,root,'photo')
        with Catalog(state) as index:
            total=index.scan(root,ctx,recursive,'photo')
            plan.executemany('INSERT INTO scan_errors VALUES(?,?)',index.db.execute('SELECT path,error FROM errors'))
            index.db.execute('CREATE TABLE features(id INTEGER PRIMARY KEY,data BLOB)')
            seen=set()
            count=0
            for done,(item,path,size,mtime,_,_) in enumerate(index.rows('photo'),1):
                ctx.check()
                ctx.progress(done-1,total,f'{Path(path).name} · {count} perechi de revizuit')
                try:
                    before=identity(path)
                    if before[2:]!=[size,mtime]:raise ValueError('Fișier schimbat')
                    key=digest(path,ctx)
                    if key in seen:continue
                    image=read_image(path,ctx)
                    vector=scene(image)
                    features=local_features(orb,image)
                    portraits=model.vectors(image,ctx) if model else []
                    if identity(path)!=before:raise ValueError('Fișier schimbat')
                    reasons={}
                    for score,other in scenes.nearest(vector,0.48,ctx):
                        if score>=0.89:
                            reasons[other]='compoziție și culori'
                        else:
                            other_data=index.db.execute('SELECT data FROM features WHERE id=?',(other,)).fetchone()[0]
                            if same_view(features,other_data):reasons[other]='detalii comune de scenă'
                    for face in portraits:
                        for score,other in people.nearest(face,0.47,ctx):
                            reasons[other]='chipuri asemănătoare'
                    plan.execute("INSERT INTO moves(id,src,status,category,content_hash) VALUES(?,?,'held','held',?)",(item,path,key))
                    for other,why in reasons.items():
                        plan.execute("INSERT INTO candidates SELECT src,?,0,? FROM moves WHERE id=?",(path,'manual:'+why,other))
                    count+=len(reasons)
                    index.db.execute('INSERT INTO features VALUES(?,?)',(item,features))
                    scenes.add(item,vector)
                    for face in portraits:people.add(item,face)
                    seen.add(key)
                except (OSError,ValueError,MediaError,cv2.error) as error:
                    plan.execute('INSERT INTO scan_errors VALUES(?,?)',(path,str(error)))
            ctx.check()
            ctx.progress(total,total,f'{count} perechi de revizuit')
        plan.execute("UPDATE run SET value='finished' WHERE key='status'")
        plan.commit()
        return report_plan(plan,name,False)
    finally:
        plan.close()
