# Zura Face Capture | MetaHuman

Import a take into your own Unreal Engine project. This folder contains animation data and an editor script. You supply the assembled MetaHuman and its face rig. No Epic assets or capture footage are included.

## Import in Unreal Editor 5.8

1. Open a project with an assembled MetaHuman. Enable **Python Editor Script Plugin**, **Editor Scripting Utilities** and **RigLogic** under Edit > Plugins. Restart the editor if prompted.
2. In the Content Browser select the character's **face skeletal mesh**, usually named SKM_*_FaceMesh. The shared Face_Archetype_Skeleton also works. Select only one asset.
3. Keep Performance.json beside Import_Zura.py. Review the script, then choose **File > Execute Python Script** and open Import_Zura.py. The script saves new assets under **Content > Zura > FaceCapture**. Existing names receive a unique suffix.
4. Open the **_Face** Animation Sequence. If necessary choose your face mesh as the preview mesh. Scrub through the shot with the MetaHuman face post-process blueprint enabled. The Curves panel contains the editable CTRL_expressions controls.
5. In a Level Sequence, bind the MetaHuman, add an Animation track on its **Face** skeletal mesh component and choose the sequence. Mute conflicting face Control Rig tracks or Live Link sources. Align the first frame with the source clip. Add audio separately.

## Choosing a take

- **_Face** contains 77 facial controls mapped from 68 OpenXR channels. Use this when body animation supplies the head motion.
- **_FaceHead** adds rotation relative to the first frame. It keys the head bone and, where supported, HeadControlSwitch, HeadPitch, HeadYaw and HeadRoll. Check the result on your specific assembled character. The body, copy-pose and post-process setups can override head rotation. If the head stays still or the neck separates, use _Face with a separate body or neck animation. No camera-space translation is applied.
- Both variants use the project's default animation sampling rate. The importer resamples by elapsed time and holds the last pose to the next whole frame boundary. Performance.json keeps the source rate and full resolution curves.

## Scope and troubleshooting

Zura maps expressions semantically. Some OpenXR channels drive several related MetaHuman controls. This estimates the performance and can need adjustment, particularly around the lips, gaze and eyelids. For a new take, adjust the smoothing and intensity in Zura, export and import again.

If the importer reports missing controls, check that you selected a standard MetaHuman face mesh with its original skeleton. A body skeleton, a MetaHuman Character asset or a Blueprint actor is not a face mesh. If the face stays neutral, check the post-process blueprint, RigLogic and face LOD. Test the standalone Animation Sequence first.

Tested with Unreal Editor 5.8.3 on Windows using an assembled MetaHuman face. The native sequences and facial deformation were checked programmatically. Head motion in a complete character Blueprint depends on the project's animation setup. Python runs inside the editor only. This export does not require a network connection.

[ZURAVFX](https://zuravfx.com/) | [Epic editor scripting](https://dev.epicgames.com/documentation/en-us/unreal-engine/scripting-the-unreal-editor-using-python) | [Animation API](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/AnimationLibrary?application_version=5.8) | [MetaHuman animation](https://dev.epicgames.com/documentation/en-us/metahuman/animating-metahumans-with-control-rig-in-unreal-engine)
