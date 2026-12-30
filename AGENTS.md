# Transport Fever 3 Mod — Workspace Rules

## Protecting `staging_area` on Deploy

When deploying or updating `drone_logistics_1` in Steam TF3's `local\staging_area\drone_logistics_1\`:

1. **Always preserve `_metadata\mod.io_fileid.txt`**: Never delete, overwrite, or commit this file. TF3 uses it to bind the staged mod to its existing mod.io listing (currently `6628624`); wiping it causes an in-game update to create a brand-new duplicate mod ID.
2. **Always preserve manually placed cover images in `staging_area\_metadata\`**: Keep existing image files (`*.png`, `*.jpg`, `*.jpeg`, `*.webp`, e.g., `1.png`–`6.jpg`) intact unless the user explicitly asks to replace them.
3. **Never delete the entire `staging_area\drone_logistics_1\` folder blindly**: Always go through `deploy.ps1` (which backs up and restores `_metadata\mod.io_fileid.txt` and existing `_metadata\` images), and never put `mod.io_fileid.txt` inside the git repo or release zips under `dist/`.
4. **Before packaging or deploying**, check whether `staging_area\_metadata\` contains newer manual edits (`modinfo.json` or cover images) and warn the user instead of overwriting them silently.
