# SPDX-License-Identifier: GPL-3.0-or-later
"""Align the solved head to the footage with one focal length and rigid poses."""
import os
import numpy as np
import cv2
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares
from .media import FrameStream

def align(model, vertices, video, motion, valid, progress, measurements=None):
    from gnm.prediction.models import catalog
    from gnm.prediction.predictors import landmarks
    from gnm.prediction.predictors.backends.tflite import TFLiteOptions
    from gnm.shape import gnm_numpy as g
    lm=landmarks.LandmarkModel.from_remote(version=g.GNMMajorVersion.V4,variant=g.GNMVariant.HEAD,
        preset=catalog.LandmarkModelPreset.EDGE_XXS,
        backend_options=TFLiteOptions(num_threads=min(os.cpu_count() or 4,8)))
    idx=np.asarray(lm.decoder.metadata.landmark_indices)
    mouth = None
    if measurements is not None:
        from . import speech
        try:
            mouth = speech.tracker(idx)
        except (ValueError, OSError, RuntimeError, ImportError) as e:
            print("Speech landmarks unavailable:", e, flush=True)
    k=motion["K"].astype(np.float64)
    xyz=vertices[:,idx].astype(np.float64)
    initial=xyz@k.T
    projected=initial[:,:,:2]/np.maximum(initial[:,:,2:],1e-6)
    def group(*names):
        return np.isin(idx,np.concatenate([model.vertex_group_indices(n) for n in names]))
    eyes=group("left_orbital_region","right_orbital_region")
    lips=group("upper_lip","lower_lip")
    nose=group("nose_region")
    face=group("hockey_mask","left_cheek_region","right_cheek_region","chin_region")
    use=(face|eyes|lips|nose)&(np.arange(len(face))%5!=0)
    centre=xyz[:,face].mean(axis=1)
    valid=set(map(int,valid))
    matches={}
    for i,image in enumerate(FrameStream(video,None)):
        if i not in valid: continue
        if i%10==0: progress(88+int(4*i/len(xyz)), "Aligning the camera to the footage")
        try:
            roi=lm.roi_from_points(projected[i].astype('f4'), image_size=video.size,clip_to_image=lm.crop_to_image)
            r=lm.predict_from_image(image,roi=roi,refinement_steps=1)
        except (ValueError,cv2.error):
            continue
        target=r.image_coordinates[0]
        noise=r.image_sigmas[0].mean(axis=-1)
        scale=float(np.ptp(target[face,0]))/200
        if (not np.isfinite(target).all() or not np.isfinite(noise).all() or scale<.08
            or np.median(np.linalg.norm(projected[i,face]-target[face],axis=1)) > 70*scale):
            continue
        weight=(1+1.1*eyes+1.3*lips+1.5*nose)/np.maximum(1,noise/scale)
        matches[i]=target,weight,scale
        if mouth is not None:
            try:
                measured = mouth.measure(image, target)
                if measured is not None:
                    measurements[i] = measured
            except (ValueError, RuntimeError, cv2.error) as e:
                print("Speech landmarks unavailable:", e, flush=True)
                mouth = None
    if len(matches)<.75*len(xyz): return k
    def transform(i,p):
        rot=cv2.Rodrigues(p[:3])[0]
        return rot,centre[i]-rot@centre[i]+p[3:6]
    def fit(i,fixed=None):
        target,weight,scale=matches[i]
        def residual(p):
            if fixed is not None: p=np.r_[p,fixed]
            rot,t=transform(i,p)
            points=xyz[i,use]@rot.T+t
            pred=points[:,:2]/np.maximum(points[:,2:],1e-5)*k[0,0]*np.exp(p[6])+k[:2,2]
            error=(pred-target[use])*weight[use,None]/scale
            return np.r_[error.ravel(),p[:3]*14,p[3:6]*45,p[6]*6]
        bounds=np.array([.24,.24,.25,.08,.08,.16,.6])
        if fixed is not None: bounds=bounds[:6]
        return least_squares(residual,np.zeros_like(bounds),bounds=(-bounds,bounds),
                             loss="soft_l1",f_scale=2,max_nfev=22).x
    keys=np.array(sorted(matches))
    sample=keys[np.unique(np.linspace(0,len(keys)-1,min(20,len(keys)),dtype=int))]
    focal=np.median([fit(i)[6] for i in sample])
    estimates=np.array([fit(i,focal) for i in keys])
    p=np.column_stack([np.interp(np.arange(len(xyz)),keys,col) for col in estimates.T])
    p=gaussian_filter1d(p,min(.8,float(video.fps)*.023),axis=0,mode="nearest")
    # Fall back to the original solve for unstable or near-plane solutions.
    transforms=[transform(i,row) for i,row in enumerate(p)]
    for i,(rot,t) in enumerate(transforms):
        if np.min(vertices[i]@rot[2]+t[2])<=.01: return k
    for i,(rot,t) in enumerate(transforms):
        vertices[i]=vertices[i]@rot.T+t
    k[0,0]*=np.exp(focal)
    k[1,1]*=np.exp(focal)
    return k.astype('f4')
