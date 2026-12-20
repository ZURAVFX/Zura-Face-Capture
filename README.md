# Zura Face Capture

Turn one video into an animated head in Blender. Scrub the motion, adjust smoothing and transfer expressions to a character with compatible shape keys. Free and open source from [ZURAVFX](https://zuravfx.com/).

**[Download Zura-Face-Capture.zip](https://github.com/ZURAVFX/Zura-Face-Capture/releases/latest/download/Zura-Face-Capture.zip)** · [Release notes](https://github.com/ZURAVFX/Zura-Face-Capture/releases/latest) · [Report an issue](https://github.com/ZURAVFX/Zura-Face-Capture/issues)

Windows x64 · Blender 4.5 and later · CPU processing · No account or subscription

![The Zura Face Capture 1.1 preview in Blender, showing its Capture, Retarget and Export tabs](retarget-panel.png)

*Preview of the upcoming 1.1 interface. The public download and instructions below are for the current 1.0.0 release.*

## Install and try it

1. Download **Zura-Face-Capture.zip** above. Keep it zipped. GitHub's auto-generated source archives have a different folder structure.
2. In Blender open **Edit > Preferences > Add-ons**. Use the top-right menu, choose **Install from Disk**, select the ZIP and enable **Zura Face Capture**.
3. In the 3D Viewport press **N** and open the **Zura** tab in Object Mode.
4. Select **Play sample take** and press **Space**. The included 100-frame performance opens in a new scene without downloading any models. Use Blender's scene selector to return to your original scene.

## Capture your own footage

1. In Blender Preferences > System enable **Allow Online Access** for setup. Select **Set up capture engine** and confirm. The Windows installer downloads a separate Python environment, FFmpeg tools if needed and about 2 GB of Google models. It leaves Blender's own Python environment alone. Wait for **Ready for capture**. You can disable online access again afterwards.
2. Choose a video with a single well-lit performer. Start with a 3 to 5 second test. **Start** and **Length** are measured in seconds. A length of zero runs to the end of the clip.
3. Click **Capture performance** and keep Blender open. Processing runs locally. The solver uses the CPU and can take longer than the footage. Once it finishes, press **Space** in the new scene.
4. Try **Smoothing** around 0.5 to 1 frame and **Expression** at 1. Leave **Stabilise identity** on to hold one head shape across the shot. **Rebuild as new take** uses the saved predictions without tracking again.
5. Choose **Open take folder** for the trimmed source, 68 OpenXR curves and MetaHuman files. Captures are stored in your home folder under **Videos > Zura Face Capture**. They contain your footage and performance data. Only share takes you have permission to distribute.

The head estimates motion and facial shape. Expect differences around the eyes, teeth, lips and silhouette. It is not a scan. Avoid cuts, occlusion, fast camera movement and faces near the edge. Short tracking gaps are interpolated and recorded in capture.json. The solver stops on unreliable shots. Maximum input is 4,096 pixels on either side, 1 to 120 fps and 3,600 frames per take. Variable frame rate footage is converted to constant frame rate. Large captures use substantial memory and disk space.

## Animate a character

In your character scene, choose the saved **Take folder**. Select a mesh with relative shape keys, choose it under **Character**, set the first frame and click **Animate character copy**. The original stays intact. OpenXR names and common ARKit equivalents are matched automatically. Expressions are approximate. Bone-only rigs need their own mapping.

For custom names, supply a JSON file mapping each character key to an exact OpenXR.csv column, for example `{"Smile.R":"lip_corner_puller_r","OpenJaw":"jaw_drop"}`. Use **Import animated head** to bring the captured mesh into your existing scene. Leave scene timing unchecked to preserve the existing frame rate.

## Export

- **Export BLEND, ABC and FBX** writes the saved take to the Blender subfolder using a separate Blender process. Save your own scene separately to keep manual edits. FBX uses sampled morph targets. When bringing it back into Blender, use zero animation offset. For fractional rates prefer BLEND or Alembic.
- **MetaHuman** exports accompany fresh captures. Follow the README in your take's MetaHuman folder. Tested in Unreal Editor 5.8.3 with a user-supplied assembled face. The 77 mapped face curves drive facial deformation. Body or post-process animation can override head rotation, as seen on the test rig. No Epic assets are included.
- The mesh and OpenXR controls contain animation. Add audio from source.mp4 separately.

## System and troubleshooting

Tested on Windows x64 in Blender 4.5.0 and 5.3.0. No NVIDIA hardware is required for the solve. We recommend 16 GB of RAM and at least 8 GB free disk space plus room for your takes. Leave Blender open during setup. If downloads fail, check GitHub, Hugging Face and PyPI access, then run setup again. **View log** shows the last operation. Remove private paths from logs before sharing them.

If the camera view looks empty, check the active scene and press Numpad 0. If a long clip runs out of memory, split it into shorter takes. The add-on can read existing captures without the solver. Windows ARM, Linux and macOS have not been verified. Automatic installation is for Windows Intel/AMD x64 only.

For an experimental manual setup on Linux or macOS, use the source folder containing capture.py. Install FFmpeg and ffprobe on PATH and create a Python 3.12 environment at `~/.local/share/ZURAVFX/FaceCapture/runtime-v1/.venv`. From the add-on folder use that environment's Python to run `-m pip install --no-deps -r engine/runtime.txt` then `compliance/verify_models.py --fetch`. The pinned dependencies target Windows and compatible wheels may be unavailable on your platform.

To uninstall, remove the extension in Preferences. Windows runtime files live in `%LOCALAPPDATA%\ZURAVFX\FaceCapture\runtime-v1`. The default shared model cache is `~/.cache/gnm`. Keep that cache if other GNM tools need it. Removing the extension leaves saved takes intact.

## Credits and licence

Zura Face Capture by ZURAVFX is released under GPL-3.0-or-later. Built on [Google GNM](https://github.com/google/GNM). Google LLC (GNM Team) provided the synthetic Veo portrait under Apache 2.0. ZURAVFX created the animated demo and renders. See the [third-party notices](https://github.com/ZURAVFX/Zura-Face-Capture/blob/main/zura_face_capture/THIRD_PARTY_NOTICES.md) and [upstream licence](https://github.com/ZURAVFX/Zura-Face-Capture/blob/main/zura_face_capture/Apache-2.0.txt).

