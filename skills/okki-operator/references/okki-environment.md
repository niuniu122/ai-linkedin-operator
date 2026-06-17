# OKKI Environment

Observed Windows installation:

- App id: `git.xiaoman.co.Irelia`
- Desktop shortcut: `C:\Users\Administrator\Desktop\OKKI.lnk`
- Executable: `D:\OKKI\OKKI.exe`
- App data: `D:\OKKI\appData`
- Cookie database: `D:\OKKI\appData\Network\Cookies`
- API base: `https://crm.xiaoman.cn/api/`

Useful read endpoints observed from the logged-in desktop session:

- `mailRead/conversationList?type=unread&page=1&tag_id=0&folder_id=&todo_completed_flag=0&page_size=100&unread=1`
- `mailRead/info?mail_id=<id>`

Desktop automation notes:

- OKKI is an Electron/Chromium desktop app.
- Computer Use can launch the app with app id `git.xiaoman.co.Irelia`.
- Visual screenshot capture may fail on some Windows sessions with `SetIsBorderRequired failed: unsupported interface`.
- Accessibility output may expose only a generic tree, so local session/API reads are more reliable for mail metadata and details.
- Coordinate clicks should be used only when the current OKKI screen is visually confirmed.

Session/API notes:

- The OKKI desktop app stores Chromium cookies under `Network\Cookies`.
- On the observed machine, `.xiaoman.cn` cookies include the values needed for authenticated CRM API reads.
- Do not print cookie values. Use them only inside the local process to call OKKI APIs.
- If cookie values are encrypted or absent, open OKKI manually, confirm the account is logged in, and retry.
