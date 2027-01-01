import hashlib
from importlib.metadata import distribution,PackageNotFoundError
import os
from pathlib import Path

root=Path(os.environ['MT_MODELS']).resolve() if os.environ.get('MT_MODELS') else None
datas=[]
for name,expected in (() if root is None else (
    ('face_detection_yunet','8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'),
    ('face_recognition_sface','0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79'))):
    model=root/(name+'.onnx')
    with model.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=expected:
            raise ValueError('Invalid photo model '+name)
    datas.extend([(str(model),'models70'),(str(root/(name+'-LICENSE.txt')),'models70')])
for package in ('numpy','opencv-python-headless'):
    try:dist=distribution(package)
    except PackageNotFoundError:continue
    datas.extend((str(dist.locate_file(f)),'models70/'+package)
                 for f in dist.files if f.name.startswith('LICENSE') and '.dist-info' in str(f))
