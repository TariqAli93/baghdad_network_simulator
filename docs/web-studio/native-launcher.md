# Native launcher — CustomTkinter review candidate

The native launcher only checks/prepares the environment and controls the local browser server.
Vue, FastAPI, SQLite, scientific workers, maps and research files stay in the existing project.
The BAT entry point remains available for support and recovery. No PowerShell is required by the
new GUI or BAT runtime.

## Build on Windows x64

Run these commands from the repository root in Command Prompt. The developer needs Python 3.13
with working Tk/Tcl, and uv. These commands use a separate virtual environment; do not install
launcher-only libraries into the scientific environment.

~~~bat
uv venv --python 3.13 .launcher-venv
uv pip install --python .launcher-venv\Scripts\python.exe -r scripts\launcher-gui-requirements.txt
.launcher-venv\Scripts\python.exe scripts\build_launcher.py
~~~

For source preview:

~~~bat
.launcher-venv\Scripts\python.exe scripts\launcher_gui.py
~~~

Build output:
dist/native-launcher/Baghdad Network Simulator/Baghdad Network Simulator.exe

Copy the **entire** Baghdad Network Simulator output folder into the extracted project root.
The bundle's _internal directory must stay beside the EXE. Alternatively run the built executable
with --project followed by the project root, or select the extracted project in the folder picker.
The executable includes its own Python and CustomTkinter assets. It does not install the simulation
runtime until the user explicitly approves missing requirements. No MSI is built in this phase.
The requirements file pins the two direct build dependencies, not all their transitive dependencies;
a fully locked and signed delivery bundle is a later release task.

## Behavior

- On open: asynchronous environment inspection and real readiness statuses.
- Missing mandatory requirements: review the repair plan and explicitly approve. No automatic downloads
  on a ready or declined path. A changed pre-repair plan requires renewed approval.
- After repair: revalidate. If still missing or blocked, show the error and do not start the app.
- Ready: Start application launches the existing Studio lifecycle and opens the default browser
  after the server answers the health probe. An existing Studio at the selected port is reused.
- Port conflicts: refuse to take over the port. Recheck after choosing a different port.
- Diagnostics: quick environment/SQLite checks with their output in the activity log.
- Stop server: send a private control message to the process started by this launcher, requesting
  graceful shutdown through its existing signal handling. No forced termination. A server owned by
  another launcher can be opened but is not stopped by this window. Closing the GUI can leave the
  server running with explicit confirmation.
- Optional maps and GPU never trigger unattended downloads.
- Installer subprocess output is shown in the activity log; server output is written locally under
  outputs/launcher/. Indeterminate progress is shown only while an operation is running, then hidden
  on completion; installer percentage is not known.

The current interface is dark and English-only. Bilingual RTL/LTR and a light theme need a separate
visual acceptance pass. The full GUI cannot be accepted until built and exercised on Windows.

## Acceptance checklist (not executed in this change)

1. Build the bundle on Windows 10/11 x64 and open it from an extracted project on a machine
   without system Python/uv. Confirm that the window opens without a console.
2. Decline installation. No tool installer or build should run. Approve, observe actual logs, test
   an installer failure and verify the application is not started. Check PATH refresh and restart behavior.
3. Verify a fully prepared project launches offline without reinstalling or rebuilding.
4. Check ready, missing, blocked, and optional requirements; stale frontend and custom static root.
5. Check invalid/occupied ports, existing Studio, second GUI launch, health failure and successful startup.
6. Stop the owned server and check graceful shutdown, job recovery, and persisted data. Confirm closing
   the GUI does not unexpectedly kill a running simulation. Confirm a different server is not terminated.
7. Use diagnostics, then run the existing scientific, backend and frontend suites. Verify no scientific
   changes and no data loss. Retain the BAT fallback until Windows acceptance is complete.

The release archive still uses the existing source distribution workflow; the EXE bundle is built
separately and may be included after acceptance. It is not claimed to be compiled or code-signed yet.
