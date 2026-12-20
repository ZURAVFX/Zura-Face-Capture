# Prepare a MetaHuman for Blender

This optional path makes a local, standalone shape-key copy of an assembled MetaHuman face. Use it when your Blender FBX contains hundreds of corrective morphs and facial joints instead of named expression shapes. You need the matching Unreal project with its assembled face mesh, skeleton, RigLogic data and face post-process blueprint. A loose FBX alone is insufficient.

Unreal evaluates the neutral face and 77 separate expression controls. Blender combines the evaluated facial joints with each control's corrective morphs and stores the results as relative shape keys. This approximates combined expressions. A native MetaHuman also evaluates multi-control correctives, material effects and pose-dependent behaviour. Use the regular Unreal import for those and for head motion. No Unreal assets, animation takes or Python packages are bundled here.

## Prepare the files

1. Work on a copy of the Unreal project. Enable **Python Editor Script Plugin**, **Editor Scripting Utilities** and **RigLogic**. Assemble the character at full resolution. In the Content Browser locate the character's face skeletal mesh, usually under Content > MetaHumans > YourCharacter > Face. Close the editor after saving.
2. Open PowerShell in the directory containing this guide, both Python scripts and controls.json. Set the paths below to your project and installations. Use the asset path starting with /Game/, omit the file extension and change both occurrences of YourCharacter. Choose a new, empty local folder. The example uses a fresh folder each time.
3. Run the commands in the same PowerShell window. The Unreal step must be able to initialise rendering. Avoid -nullrhi and -NoShaderCompile. First use can take several minutes as shaders compile.

~~~powershell
$ue = 'C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
$blender = 'C:\Program Files\Blender Foundation\Blender 4.5\blender.exe'
$project = 'D:\MyProject\MyProject.uproject'
$env:ZURA_MH_MESH = '/Game/MetaHumans/YourCharacter/Face/SKM_YourCharacter_FaceMesh'
$env:ZURA_MH_OUTPUT = Join-Path $HOME ('ZuraMH-' + (Get-Date -Format yyyyMMdd-HHmmss))
$script = (Resolve-Path -LiteralPath .\export_poses.py).Path
& $ue $project -run=pythonscript "-script=$script" -AllowCommandletRendering -RenderOffscreen -unattended -NoSplash -NoSound -NoP4 -NoPythonPipInstall -NoLiveCoding -stdout
if ($LASTEXITCODE -ne 0) { throw 'Unreal export failed. Check the project log under Saved\Logs.' }
& $blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python .\build_target.py
if ($LASTEXITCODE -ne 0) { throw 'Blender target preparation failed. Check the last error.' }
Write-Output $env:ZURA_MH_OUTPUT
~~~

## Use the result

Open **Zura MetaHuman.blend**. The head includes the LOD 0 mesh and UVs, eyes, teeth and tongue. In Object Data Properties, try the CTRL_expressions_jawOpen and CTRL_expressions_eyeBlinkL sliders. Return them to zero. In the Zura panel select the take folder, choose this face mesh as the target and animate a copy. The Blender mesh has no live Unreal dependency. Materials may need setting up, particularly transparent cornea, eye occlusion, tear film and eyelash surfaces. This prepares the face only, without hair grooms, body controls or an animation rig.

The helper also writes **motion_mm.json**, the maximum displacement of any vertex in millimetres per control. Inspect the report for unexpected zeros. A control can have almost no visible movement in isolation. On the test head, both eyeLidPress controls moved less than 0.01 mm. Jaw opening, blinking and smiling all produced measurable shape changes.

Keep **source.fbx**, **xforms.f32**, **xforms.json** and the resulting Blender file private and follow the licence terms of your character. The Unreal commandlet creates a temporary animation in memory. It never saves it to the project. The converter checks the neutral bone positions, skin weights and pose data before writing the Blender file. Do not mix export folders or change FBX axes. Retry failures in a new output directory.

Tested on Windows with Unreal Engine 5.8.3, an assembled MetaHuman face and Blender 4.5.0 and 5.3.0. Their motion reports matched. Other Unreal versions, stripped rigs and custom skeletons may need adjustments.
