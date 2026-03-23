from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

app = FastAPI()

# Mount static folder for CSS
app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    data = {
        "name": "Vera",
        "description": "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Nulla volutpat, nunc at ultrices fermentum, arcu quam venenatis quam, in scelerisque justo urna non ligula.",
        "build": "1.0.3",
        "version": "0.9.7",
        "github_url": "https://github.com/example/project"
    }
    return templates.TemplateResponse("index.html", {"request": request, **data})