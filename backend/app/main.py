from fastapi import FastAPI
from routers.prompts import router as prompts_router

app = FastAPI(title="Prompt Service")
app.include_router(prompts_router)