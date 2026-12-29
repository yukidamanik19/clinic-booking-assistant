# Clinic Booking Assistant

A localhost-only appointment sandbox with an Indonesian web interface. Try scheduling and cancelling appointments without entering a phone number or any patient information. Uses Python 3.9+ and SQLite from the standard library.

![The local assistant shows available hours and asks for confirmation before booking a fictional appointment](docs/confirmation.png)

*Demo session.* A visitor checks available slots and selects 10:00. The proposed appointment stays pending until the visitor chooses **Konfirmasi**.

<details>
<summary><strong>See the confirmed appointment</strong></summary>

After confirmation, the appointment appears in the session history. The confirmation code shown here is a fixed illustration from a disposable demo database.

![A confirmed one-hour appointment with a synthetic reference in the session history](docs/appointment.png)

</details>

## System architecture

![An anonymous browser session sends commands to Python. Confirmed changes go through availability and ownership checks in SQLite](docs/architecture.svg)

The parser handles structured commands directly. An optional local language model can translate free text into a command. Both routes use the same validation and confirmation steps before a booking changes.

## Quick start

    python3 -m unittest -v
    python3 web_app.py

Open http://127.0.0.1:8769 and choose **Mulai sesi anonim**. No API key, external database, or package installation is required. Stop with Ctrl+C.

| Command | Effect |
| --- | --- |
| layanan | List two fictional appointment types. |
| slot besok | Find tomorrow's free slots in the server's local time. |
| pesan A besok 09:00 | Propose a consultation. Confirm or skip in the UI. |
| batal BK-XXXXXXXXXX | Replace the example code with the one returned on confirmation. |

An explicit future YYYY-MM-DD also works. The synthetic calendar has one resource, open daily for hour-long appointments starting at 09:00 through 16:00. A separate private browser window gets a different session. Try booking an occupied slot there.

## Design

1. **web_app.py** serves **web_booking.html** on loopback and binds each anonymous session to a server-generated owner ID.
2. **agent.py** parses a limited command set. Reads run immediately. Changes produce a one-use proposal held on the server until explicit confirmation.
3. **booking.py** rechecks availability inside an immediate SQLite transaction. A partial unique index prevents overlapping active reservations on the hourly grid. Cancellation checks both owner and active booking code.

### Optional local language model

If Ollama is already running with a downloaded local model, run `python3 web_app.py --model YOUR_LOCAL_MODEL`. Use only an offline model with cloud features disabled. Unrecognized commands are sent to the local Ollama endpoint on port 11434 for conversion to a single command. The same validation and confirmation apply. The unit tests mock inference. Default mode never calls a model.

## Privacy and limitations

This is a single-machine demo, not a patient management system. Do not enter personal, contact or health information. Sessions are anonymous and in memory. Restarting the server or losing the cookie loses access to prior appointments, but reserved slots remain in the local sandbox.sqlite3 file. To start over, stop the server and move that demo file out of the directory. It is excluded from Git.

No real patient authentication, multi-site scheduling, external notifications or medical decisions. Do not expose the development server to a network.
