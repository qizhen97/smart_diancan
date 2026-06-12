import uvicorn
import logging
from api.main import app


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def main():
    try:
        uvicorn.run(app,host="127.0.0.1",port=8000,log_level="info")
        logger.info("启uvicor成功")
    except Exception as e:
        logger.error("启动uvicor失败")

if __name__ == '__main__':
    main()