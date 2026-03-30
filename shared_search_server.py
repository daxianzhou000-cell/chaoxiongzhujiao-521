import os

import uvicorn

from question_bank.api import app


HOST = os.environ.get("PUDDING_API_HOST", "0.0.0.0")
PORT = int(os.environ.get("PUDDING_API_PORT", "8765"))


def main():
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
