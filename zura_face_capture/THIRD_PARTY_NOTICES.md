# Zura Face Capture for Blender
## Third-party notices

Copyright 2026 ZURAVFX. The original add-on and its included Zura capture engine source are free software under the GNU General Public License, version 3 or any later version. The full licence is in the accompanying LICENSE file. The software and sample use the components below. Each component keeps its own licence. References to other products describe their origin or compatibility and imply no endorsement.

### Google GNM

Copyright 2026 Google LLC. [Google GNM 3.0.0](https://github.com/google/GNM/tree/3bd4648d24dfc4a8ce4236d1b8ab3e7b50a91e84) and the following model releases are available under the [Apache License 2.0](Apache-2.0.txt).

| Component | Purpose | Publisher and model card |
| --- | --- | --- |
| GNM Head v4.0, including the OpenXR variant | Head geometry and facial control names | [Google GNM v4](https://huggingface.co/google/gnm-v4/tree/e79c193317f634d9d608118cd15035fe7ed69a03) |
| GLR v4.0, edge_xxs | Facial landmarks | [Google GLR v4](https://huggingface.co/google/glr-v4/tree/e7139c988ea7c1c6f0fc481fc0a5d7198f0f217a) |
| GMR v4.0, vit_large | Head pose, identity and expressions | [Google GMR v4](https://huggingface.co/google/gmr-v4/tree/d035e2875e132e7b82924862c5e05974b041364c) |
| GNM Expression Mapper v4.0 | Expression conversion to OpenXR controls | [Google Expression Mapper v4](https://huggingface.co/google/gnm-expression-mapper-v4/tree/90363294a9c1d3cefc2e983c6ab9e75ae34d178f) |

The tongue animation meshes incorporate work by Salvador Medina, copyright (c) 2022 Salvador Medina. The [complete upstream licence file](Apache-2.0.txt) includes the MIT permission notice and warranty disclaimer for this material.

The capture engine obtains models from Google’s repositories on Hugging Face. The supplied models.json records the revisions, sizes and SHA-256 digests. ZURAVFX processes the model outputs to animate, smooth, remap and present facial motion. The upstream model weights are unchanged. When sharing a capture that contains GNM mesh data, keep the upstream licence and this attribution with the asset.

### Demonstration media

Google LLC (GNM Team) supplied the [synthetic portrait video](https://github.com/google/GNM/tree/3bd4648d24dfc4a8ce4236d1b8ab3e7b50a91e84/gnm/prediction/fitter/sample_data) under Apache 2.0. Google generated it with Veo. The source is `video/set_01/clip_01.mp4`, used for the demonstration. ZURAVFX created the accompanying reconstruction and preview through the capture workflow. See [Google’s sample attribution](https://github.com/google/GNM/blob/3bd4648d24dfc4a8ce4236d1b8ab3e7b50a91e84/gnm/prediction/fitter/sample_data/README.md). The sample licence does not extend to footage you supply.

### External tools

Blender, Google GNM, Python, model weights and FFmpeg are separate installations or downloads with their own terms. Their copyright notices and licence files remain with those components. [FFmpeg’s licence](https://ffmpeg.org/legal.html) depends on how the binary was built. Builds with libx264 use GPL components. The capture engine runs FFmpeg and ffprobe as external processes.

The add-on includes no Epic character or Unreal Engine installation. Use your own project and characters under [Epic’s applicable terms](https://www.metahuman.com/license). The licence for the add-on does not give permission to distribute another person’s footage or likeness.


### MediaPipe Face Landmarker

The explicit engine setup downloads [Google’s Face Landmarker bundle](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) for local measurement of lip opening and width. The model is fetched from Google Storage, checked against a pinned SHA-256 digest, and kept outside this archive. No video frames are uploaded. The existing LiteRT runtime runs the face landmark detector. Original captures without this bundle can still use direct curve mapping.
