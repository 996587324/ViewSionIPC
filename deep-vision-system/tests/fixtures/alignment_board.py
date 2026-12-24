"""浏览器验收素材：独立固定特征、三行实际线号、固定输出 ONNX。"""
from pathlib import Path
import cv2
import numpy as np
import onnx
from onnx import helper, TensorProto
from core import store


def prepare_board_fixture():
    reference=np.full((960,1280,3),235,np.uint8)
    rng=np.random.default_rng(77)
    for x,y,w,h in [(60,60,320,260),(840,80,320,280)]:
        for _ in range(160):
            point=(int(rng.integers(x+15,x+w-15)),int(rng.integers(y+15,y+h-15)))
            cv2.circle(reference,point,int(rng.integers(3,10)),tuple(int(v) for v in rng.integers(0,200,3)),-1)
    cv2.putText(reference,'MODULE-123',(75,180),cv2.FONT_HERSHEY_SIMPLEX,1.2,(0,0,0),3)
    for index,label in enumerate(['IPM1-U','IPM1-V','IPM1-W']):
        cv2.putText(reference,label,(410,540+100*index),cv2.FONT_HERSHEY_SIMPLEX,1.4,(0,0,0),3)
    affine=cv2.getRotationMatrix2D((640,480),17,1.05);affine[:,2]+=[180,180]
    current=cv2.warpAffine(reference,affine,(1800,1500),borderValue=(255,255,255))
    bad=reference.copy();bad[60:320,60:380]=255
    cv2.imwrite('board-reference.jpg',reference);cv2.imwrite('board-photo.jpg',current)
    cv2.imwrite('board-bad.jpg',cv2.warpAffine(bad,affine,(1800,1500),borderValue=(255,255,255)))
    values=np.zeros((7,3),np.float32)
    for index in range(3):
        values[:,index]=[200*64/600,(70+100*index)*64/600+10,320*64/600,60*64/600,.01,.01,.01]
        values[4+index,index]=.95
    tensor=helper.make_tensor('data',TensorProto.FLOAT,[1,7,3],values.ravel().tolist())
    graph=helper.make_graph([helper.make_node('Constant',[],['output'],value=tensor)],'group-fixture',
        [helper.make_tensor_value_info('images',TensorProto.FLOAT,[1,3,64,64])],
        [helper.make_tensor_value_info('output',TensorProto.FLOAT,[1,7,3])])
    model=helper.make_model(graph,opset_imports=[helper.make_opsetid('',17)],ir_version=9)
    helper.set_model_props(model,{'task':'detect','names':"{0:'IPM1-U',1:'IPM1-V',2:'IPM1-W'}"})
    onnx.save(model,'exports/group.onnx')
    store.create_task('group-fixture','export',{});store.update_task('group-fixture','completed')
    store.save_resource('export:group-fixture','export',{'path':str(Path('exports/group.onnx').resolve())})
