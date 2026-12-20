# Updating Zura Face Capture

## If you installed the ZIP

Blender keeps extensions installed from disk in a local repository. Your existing copy will continue to work, but it cannot check GitHub for new releases.

For a one-off update, save your work, finish any running capture and keep your takes outside the add-on folder. Download **Zura-Face-Capture.zip** from [the latest release](https://github.com/ZURAVFX/Zura-Face-Capture/releases/latest). In Blender, use **Edit > Preferences > Get Extensions > menu > Install from Disk** and select the unopened ZIP. Check the version afterwards and restart Blender before capturing again.

## Opt in to updates through Blender

This route is available once a published release has **both** the installable ZIP and an **index.json** attachment. If the latest release is missing the index, use the ZIP instructions above.

1. Enable **Allow Online Access** in **Edit > Preferences > System**.
2. Open **Get Extensions > Repositories > + > Add Remote Repository**. Use the following URL and name the repository **ZURAVFX**.

   ```text
   https://github.com/ZURAVFX/Zura-Face-Capture/releases/latest/download/index.json
   ```

3. Refresh the remote repositories and confirm Zura Face Capture appears under ZURAVFX. If you installed it from disk, disable the old local copy before installing the repository copy. Never enable both copies together.
4. Install **Zura Face Capture** from **ZURAVFX**, enable it and restart Blender. Run **Play sample take** to verify the installation. The local copy can stay disabled as a fallback.
5. In the ZURAVFX repository settings, enable **Check for Updates on Startup** if you want notifications. You can also use **Refresh Remote**. Review the available version in Get Extensions and choose **Update** to install it.

Blender handles the checks and installation. Zura Face Capture does not silently replace itself. Adding a third-party repository means trusting its publisher to provide code that will run inside Blender.

[Blender’s installation and update guide](https://docs.blender.org/manual/en/latest/editors/preferences/extensions.html)

## Preparing a release

Use Python 3.11 or later and Blender 4.5 or later. From the repository root, bump the manifest version and build the ZIP once. The staging command validates it, calls Blender’s native repository generator and checks the archive size and SHA-256. It stages two files and never uploads them.

```powershell
python build.py
python tools/build_update_index.py --blender "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe" --output-dir ..\release-assets
```

Use a GitHub release tag equal to the manifest version prefixed with `v`, for example `v1.1.0`. Attach **Zura-Face-Capture.zip** and **index.json** from the staging folder to the same **draft** release. The index points to the ZIP on that exact tag so cached indexes keep their matching downloads. Keep previous tags and assets intact. Every future latest release needs both assets.

Before publishing, repeat the staging command with `--local` and a **different** output folder. Add the printed `file://` URL as a remote repository in a disposable Blender profile. Install the previous ZIP through this test repository first, then stage the new ZIP in the same local folder. Refresh, update and verify the new version and sample. Use `--archive path/to/previous.zip` to stage an earlier release. Do not publish this local test index.

After publishing, verify the latest index resolves and Blender can install the versioned ZIP. Confirm the repository copy appears as up to date. If updates fail, keep the installed version and check that the tag, ZIP and index match before attempting a fix.

[Blender’s static repository guide](https://docs.blender.org/manual/en/latest/advanced/extensions/creating_repository/static_repository.html)

## Official Blender Extensions listing

The full capture build downloads external executables, a separate Python runtime, packages and models. Sections 3.6 and 5 of [Blender Extensions’ terms](https://extensions.blender.org/terms-of-service/) require a self-contained extension, including optional features. The [moderation guidelines](https://developer.blender.org/docs/features/extensions/moderation/guidelines/) also flag custom updaters and direct pip installs.

A potential listing would be a separate, self-contained importer and retargeter with its own ID, bundled example and no external engine installer. It would need review before publication. Keep the complete capture build available through ZURAVFX.
