# OKKI Environment

Observed Windows installation on the original workstation:

- App id: `git.xiaoman.co.Irelia`
- Desktop shortcut: `C:\Users\Administrator\Desktop\OKKI.lnk`
- Start menu shortcut: `C:\Users\Administrator\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\OKKI.lnk`
- Executable: `D:\OKKI\OKKI.exe`
- App data: `D:\OKKI\appData`
- Cookie database: `D:\OKKI\appData\Network\Cookies`
- API base: `https://crm.xiaoman.cn/api/`

Do not assume those paths exist on other machines. Use `okki_cli.py discover` before launch.

Discovery checks:

- Current user's desktop and public desktop for `OKKI.lnk`
- Current user and system Start Menu program folders for `*OKKI*.lnk`
- Known executable paths such as `D:\OKKI\OKKI.exe`, `C:\OKKI\OKKI.exe`, and `%LOCALAPPDATA%\Programs\OKKI\OKKI.exe`
- Common install roots including `%LOCALAPPDATA%`, `%LOCALAPPDATA%\Programs`, `%ProgramFiles%`, `%ProgramFiles(x86)%`, `C:\OKKI`, `D:\OKKI`, and `E:\OKKI`
- `PATH` entries for `OKKI.exe`

Useful read endpoints observed from the logged-in desktop session:

- `mailRead/conversationList?type=unread&page=1&tag_id=0&folder_id=&todo_completed_flag=0&page_size=100&unread=1`
- `mailRead/info?mail_id=<id>`

Desktop automation notes:

- OKKI is an Electron/Chromium desktop app.
- Computer Use can launch or verify the app with app id `git.xiaoman.co.Irelia` when the plugin is available.
- Visual screenshot capture may fail on some Windows sessions with `SetIsBorderRequired failed: unsupported interface`.
- When screenshot capture fails, verify launch through Computer Use `list_apps()`/window title or the helper script's `tasklist` process output.
- Accessibility output may expose only a generic tree, so local session/API reads are more reliable for mail metadata and details.
- Coordinate clicks should be used only when the current OKKI screen is visually confirmed.

Session/API notes:

- The OKKI desktop app stores Chromium cookies under `Network\Cookies`.
- On the observed machine, `.xiaoman.cn` cookies include the values needed for authenticated CRM API reads.
- Do not print cookie values. Use them only inside the local process to call OKKI APIs.
- If cookie values are encrypted or absent, open OKKI, confirm the account is logged in, and retry.
