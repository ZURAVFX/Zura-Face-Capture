# Retarget a facial control rig

Use this workflow when a character’s expressions depend on pose bones or float controls. For a mesh with named shape keys, select the mesh directly instead.

1. Set the rig to a neutral pose. In **Zura > Retarget**, choose your **Source** and select the armature object as **Target**.
2. For named float controls, try automatic matching first. To specify axes and custom properties yourself, save a UTF-8 JSON file using the example below. Replace the example names with exact names from your rig and remove unused entries.
3. Under **Advanced > Key map**, choose the JSON file and click **Retarget** in Object Mode. Scrub the animated copy and compare a blink, smile and open jaw with your capture.

## Example

This example opens the jaw, moves a mouth control in both directions along one axis, drives a property on a brow bone and drives a property on the armature object. For a first test, keep just the jaw entry.

```json
{
  "bones": [
    {"bone": "jaw", "channel": "jaw_drop", "path": "rotation_euler", "axis": "X", "scale": 0.47},
    {"bone": "mouth", "channel": "mouth_left", "path": "location", "axis": "X", "scale": 0.01},
    {"bone": "mouth", "channel": "mouth_right", "path": "location", "axis": "X", "scale": -0.01},
    {"bone": "brow.L", "channel": "inner_brow_raiser_l", "path": "property", "property": "Raise"},
    {"channel": "eyes_closed_r", "path": "property", "property": "Blink.R"}
  ]
}
```

## Choosing values

- **channel** must match a source expression name in the take’s `OpenXR.csv`. Left and right refer to the performer.
- **bone** is a pose bone’s exact name. Omit it for a custom property on the armature object. The rig’s data block has a separate set of properties.
- **path** accepts `location`, `rotation_euler`, `scale` or `property`. For transforms, specify the bone’s local **axis** as `X`, `Y` or `Z`. For a property, give the name of an existing float in **property**. Map the input of a driver if the output already has a driver.
- **scale** is the change at a full-strength input. It defaults to 1. Use local units for translation and radians for rotation. The example’s 0.47 radians is about 27°. Change the sign if the control moves backwards. A scale change of -0.25 on a bone starting at 1 brings it to 0.75. Multiple channels aimed at the same axis add together.

The bake starts from each control’s current pose value. It applies the intensity, clamps each input to 0–1, multiplies by its scale and adds the result to that starting value. Euler bones keep their rotation order. Quaternion and axis-angle bones receive a local XYZ rotation offset converted to their original rotation mode.

Only the copy receives a new action. Its mapped curves replace earlier keys on those controls, including keys outside the new take. Untouched curves stay in place. Quaternion and axis-angle rotations use all four components. Constraints and NLA tracks can still influence the visible pose. If the expected motion is missing, check the input controls and local axes before changing the gain.
