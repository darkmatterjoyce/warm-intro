"""See the app on a real phone. No Claude key needed.    modal deploy phone_preview.py
Open the link it prints and add /#0 for Asha's phone or /#1 for Ben's.
This is demo.py: made-up people and pre-written text. Do not present it as real agent output."""
import modal

app = modal.App("warm-intro-preview")
image = (modal.Image.debian_slim(python_version="3.12")
         .pip_install("fastapi", "httpx", "networkx", "segno", "tzdata", "icalendar", "recurring-ical-events")
         .add_local_python_source("quest", "game", "plan", "diary", "demo")
         .add_local_file("sample_people.json", "/root/sample_people.json")
         .add_local_dir("web", "/web"))


@app.function(image=image, max_containers=1, scaledown_window=1200)   # one copy, because it keeps everything in memory
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def preview():
    import demo
    return demo.build("/web")
