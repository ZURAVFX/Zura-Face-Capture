# Zura Face Capture

Capture a performance from video or transfer an animated face to another character in Blender. Free and open source from [ZURAVFX](https://zuravfx.com/).

**[Download Zura Face Capture 1.1.1 ZIP](https://github.com/ZURAVFX/Zura-Face-Capture/releases/download/v1.1.1/Zura-Face-Capture.zip)** · [1.1.1 release notes](https://github.com/ZURAVFX/Zura-Face-Capture/releases/tag/v1.1.1) · [Report an issue](https://github.com/ZURAVFX/Zura-Face-Capture/issues)

Windows x64 · Blender 4.5 and later · CPU processing · No account or subscription

![Zura Face Capture 1.1 in Blender, showing its Capture, Retarget and Export tabs](retarget-panel.png)

*Zura Face Capture 1.1 in Blender, with the Retarget tab open.*

**Supported face rigs:** Character Creator (CC3+ Standard and Extended, CC5 HD), prepared MetaHumans, and compatible OpenXR or ARKit shape keys (including Faceit). Other rigs need a compatible [custom map](BONE_MAPS.md). See [supported targets](#supported-targets) for setup requirements.

## Install and try it

1. Download **Zura-Face-Capture.zip** above. Keep it zipped. GitHub's auto-generated source archives have a different folder structure.
2. In Blender open **Edit > Preferences > Get Extensions**. Use the top-right menu, choose **Install from Disk**, select the ZIP and enable **Zura Face Capture**.
3. In the 3D Viewport press **N** and open the **Zura** tab in Object Mode.
4. On the **Capture** tab, select **Play sample take** and press **Space**. The included 100-frame performance opens in a new scene without downloading any models. Use Blender's scene selector to return to your original scene.

## Capture your own footage

1. In Blender Preferences > System enable **Allow Online Access** for setup. Select **Set up capture engine** and confirm. The Windows installer downloads a separate Python environment, FFmpeg tools if needed and about 2 GB of Google models. It leaves Blender's own Python environment alone. Wait for **Ready for capture**. You can disable online access again afterwards.
2. In **Zura > Capture**, click **Set up capture engine** and wait for **Ready to capture**. This is a one-time download of about 2 GB.
3. Choose a video with a single well-lit performer. Start with a 3 to 5 second test. **Start** and **Length** are measured in seconds. A length of zero runs to the end of the clip.
4. Click **Capture performance** and keep Blender open. Processing runs locally. The solver uses the CPU and can take longer than the footage. Once it finishes, press **Space** in the new scene.
5. Try **Smoothing** around 0.5 to 1 frame and **Expression** at 1. Leave **Stabilise identity** on to hold one head shape across the shot. **Rebuild as new take** uses the saved predictions without tracking again.
6. Choose **Export > Open take folder** for the trimmed source, 68 OpenXR curves and MetaHuman files. Captures are stored in your home folder under **Videos > Zura Face Capture**. They contain your footage and performance data. Only share takes you have permission to distribute.

The head estimates motion and facial shape. Expect differences around the eyes, teeth, lips and silhouette. It is not a scan. Avoid cuts, occlusion, fast camera movement and faces near the edge. Short tracking gaps are interpolated and recorded in capture.json. The solver stops on unreliable shots. Maximum input is 4,096 pixels on either side, 1 to 120 fps and 3,600 frames per take. Variable frame rate footage is converted to constant frame rate. Large captures use substantial memory and disk space.

## Retarget a performance

1. In Object Mode open **N > Zura > Retarget**. Set **Source** to the animated face and **Target** to the second character. With both fields empty, you can also select the source first, then Shift-select the target last.
2. Leave **Head motion** off for facial expressions alone. Turn it on for the rotation from a Zura capture. The first frame is the reference. The character stays in place. A compatible neck and head rig or a prepared MetaHuman head is required.
3. Click **Retarget**. Scrub the timeline and inspect the animated copy. The original keeps its geometry, actions and drivers. The copy gets new facial animation. Keep the target at its neutral expression before you start.

For a take on disk, clear **Source** and set **Take** to its folder, or click **Sample**. To animate from an older Zura head, choose its take folder. New Zura heads reference their original take, so keep that folder. Animation from other faces uses their relative shape keys. Direct actions use their frame range. Drivers and NLA use the scene range. Set a timeline preview range to limit sampling to part of a shot, up to 3,600 frames.

### Adjust the copy

Select the generated result, open **Adjust expressions**, change a control and choose **Update result**. It rebuilds the copy's animation from the source each time. Keep a separate version before editing the curves by hand. Changing a character, rig, map or profile needs a new retarget.

- **Expression** sets overall emphasis. 1 is full strength.
- **Brow smoothing** damps jitter without smoothing lips or blinks. Set it to zero for the raw brow curves.
- **Eye aim**, **Blink** and **Jaw opening** give separate control. **Calibrate captured eyes** recentres gaze and scales clear blinks in longer takes.
- **Match mouth to video** measures the opening between the lips and estimates how far the target jaw moves. It needs a matching speech.csv from a new or rebuilt take and recognisable shapes. For unsupported topology, missing measurements or a custom map the add-on uses direct expression mapping.
- To add head motion to a result that was built without it, enable it and retarget a new copy. You can turn it off and back on for a copy built with it. A custom head bone can be selected in **Advanced**. Check for conflicts with constraints on complex rigs.

### Supported targets

- **Character Creator** recognises common Standard, Extended, numbered ARKit and CC5 HD expression names. Prefer the body mesh with facial expressions enabled on export. Keep the native CC_Base armature and the eyes, brows, teeth and tongue together. The copied armature drives jaw and eye rotation where available. A mismatched jaw bind needs correction before use. Disable joint animation if another rig already controls those bones.
- **MetaHuman** accepts prepared CTRL_expressions shapes and compatible ARKit keys. Raw Unreal corrective shapes alone do not provide those controls. Open **Advanced > Prepare a MetaHuman** for the included conversion guide. This optional step needs an assembled character. Once prepared, retarget and play back in Blender. Single-control shapes approximate combinations and can differ from full RigLogic.
- **OpenXR / ARKit** matches standard names, Faceit shapes, some VRM and DAZ aliases and shared custom shape names. Topology can differ. A character needs actual deforming shapes or mapped controls. Unrigged faces, arbitrary bone hierarchies and viseme-only rigs do not have a universal mapping.
- **Custom controls** use **Advanced > Key map**. Example shape-key JSON: `{"Smile.R":"lip_corner_puller_r","OpenJaw":"jaw_drop"}`. For a control rig select its armature. The add-on can match named float properties. See [bone and custom property maps](BONE_MAPS.md) for custom transforms. Only select source and destination rigs you trust.

### Upgrading from 1.0

Install the replacement ZIP once. Run **Verify or repair setup** in Capture for the new Google speech landmark model. Existing v1 takes still open. Use **Rebuild as new take** with the original footage and raw predictions for speech measurements. Capture and retarget are separate, and adjusting the copy never starts another video solve. See [Blender-managed updates](UPDATES.md) for optional future updates.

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
