# Writing Pad

Turn a phone or tablet into a writing pad that mirrors live on a laptop. Built for online teachers.

## Features
- Pen types, colours, eraser, shapes and a laser pointer
- Multiple pages, graph sheets and other page templates
- Pictures, PDF import and simple charts
- Calculator, zoom and pan
- Lecture recording (video with voice) and class notes export
- View-only link for students

## Run on your own network
```
python writing_pad.py
```
Open the "Laptop" link on the laptop and the "Phone, Wi-Fi" link on the phone.
Both devices must be on the same network.

## Run online (separate classrooms)
```
python online.py
```
On Render: create a Python Web Service with build command `pip install -r requirements.txt`
and start command `python online.py`.

Online classrooms are held in memory, so a restart erases them.

## Notes
- PDF import needs an internet connection (it loads PDF.js).
- Recording needs `localhost` or HTTPS for microphone access.
