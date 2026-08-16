import logging

from fastapi import FastAPI

from app.errors import ApiError, api_error_handler
from app.routes import router

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Distributed File Storage API",
    version="1.0.0",
    description=(
        "Stateless file storage API. File bytes are transferred directly between clients "
        "and S3 via presigned URLs; metadata lives in DynamoDB."
    ),
)
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(router)
