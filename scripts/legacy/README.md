# Legacy launchers — rollback / parity review only

These previously root-level CMD and PowerShell launchers have been relocated, not discarded.
They are excluded from the student delivery and are not part of the graphical/BAT startup path.
Use the root BAT or the built CustomTkinter EXE for ordinary use.

For explicit Streamlit parity review on a prepared environment only, from the repository root:

```powershell
.\scripts\legacy\run-legacy.ps1
```

The other relocated scripts retain their original responsibilities, with project-root resolution
adjusted for the new location. Their Windows behavior has not been retested after relocation.
Historical documents may refer to their former root paths; the corresponding files now live here.
The old application, scientific files and data are unchanged. Delete the archive only after the
new launcher and functional/scientific parity have passed Windows acceptance.
