# Zura Face Capture 1.1 · Candidate checks

Run these tests before release. Use a disposable profile with a **pre-existing** config directory. Never run repository tests against a user's ordinary preferences. Keep private takes, textures, characters and Blender files outside this repository.

## Blender checks

From the source root, use a PowerShell window with Python 3.12 or newer. Adjust the executable path and repeat with the other Blender version.

~~~powershell
$blender = 'C:\Program Files\Blender Foundation\Blender 4.5\blender.exe'
$testRoot = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
foreach ($id in 'CONFIG','EXTENSIONS','SCRIPTS','DATAFILES','RESOURCES') {
    $folder = New-Item -ItemType Directory -Force -Path (Join-Path $testRoot $id)
    Set-Item -Path "Env:BLENDER_USER_$id" -Value $folder.FullName
}
python build.py
& $blender --background --factory-startup --disable-autoexec --command extension validate ./Zura-Face-Capture.zip
& $blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python ./tests/demo.py -- ./Zura-Face-Capture.zip
& $blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python ./tests/operators.py -- ./zura_face_capture/Example ./Zura-Face-Capture.zip
foreach ($test in 'transfer', 'head_motion', 'bone_map') {
    & $blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python "./tests/$test.py"
    if ($LASTEXITCODE) { throw "Failed $test" }
}
~~~

Close that PowerShell session after testing. The commands above create temporary directories and do not save preferences.

## Engine checks

Using the isolated capture environment with model files already installed, run `python -m unittest -v engine.test_engine` from the extension folder. Set `ZURA_TEST_CAPTURE=1` for a fresh solve and rebuild. Check that a missing optional speech measurement leaves direct channel mapping available.

## Character tests

1. Test a real CC5 HD export, an Extended CC rig with separate brows and teeth, a prepared MetaHuman, and an ARKit character. Record how the assets were prepared, including corrections to bind axes and materials. Test the sample and a separate speaking take. Use the same defaults across takes.
2. Check a blink, held smile, lip closure, pursed vowels, open jaw and combined expressions. Compare the original phone capture with the mesh and target at matching times. Keep a check on subtle speech and profile differences. The presence of animation curves alone does not establish good articulation.
3. Change expression strength to 0.5 and back to 1. Check the complete set of sampled values against the initial bake. Check that the original keys, rig, drivers, selection and scene timing remain usable. Scrub away from the first frame before testing Update result.
4. With a recognised head rig, enable head motion and test a frame with visible head rotation. Disable it on the copy, update, then enable it again. Inspect the actual evaluated mesh, not just the controller.
5. Try a mismatched rig, malformed map, non-finite values, missing files, shared data, and a reloaded .blend. Check that unsupported inputs do not change the original or leave new objects behind.
6. Test updating an installed previous version using [the repository procedure](UPDATES.md). Verify the archive size, hash, version and contents. Do not publish the preview or point the live update feed at a missing ZIP.
